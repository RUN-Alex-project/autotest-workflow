"""Implementation of the probe_repository.py public CLI."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Sequence

from autotest_workflow.adapters.registry import (
    ADAPTER_REGISTRY_VERSION,
    ADAPTERS_BY_ID,
    BUILTIN_ADAPTER_IDS,
    adapter_versions_for,
    ordered_adapter_ids,
)
from autotest_workflow.contracts.errors import (
    AutotestError,
    ContractError,
    InputBlocker,
    SecurityViolation,
)
from autotest_workflow.contracts.loader import load_document
from autotest_workflow.contracts.validation import (
    get_schema_repository,
    validate_document,
)
from autotest_workflow.io.atomic import atomic_write_text
from autotest_workflow.io.hashes import sha256_file
from autotest_workflow.io.paths import normalized_path
from autotest_workflow.probe.repository import (
    _resolve_repository_root,
    design_adapter_ids,
    preferred_test_node_ids,
    probe_repository,
)
from autotest_workflow.security.paths import resolve_contract_artifact

from .common import (
    StructuredArgumentParser,
    duplicate_single_values,
    make_result,
    run_main,
    usage_error,
)


COMMAND = "probe_repository.py"
SINGLE_FLAGS = {
    "--repository",
    "--output",
    "--design",
    "--max-files",
    "--max-file-bytes",
    "--timeout-seconds",
}
DEFAULT_MAX_FILES = 5000
DEFAULT_MAX_FILE_BYTES = 2 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 60


def _decimal_between(
    value: str,
    *,
    minimum: int,
    maximum: int,
    label: str,
) -> int:
    if re.fullmatch(r"(?:0|[1-9][0-9]*)", value) is None:
        raise argparse.ArgumentTypeError(
            f"{label} must be a decimal integer without a sign, fraction, or prefix"
        )
    number = int(value)
    if number < minimum or number > maximum:
        raise argparse.ArgumentTypeError(
            f"{label} must be in [{minimum}, {maximum}]"
        )
    return number


def build_parser() -> StructuredArgumentParser:
    parser = StructuredArgumentParser(
        prog=COMMAND,
        description="Create a bounded, read-only repository_probe 1.0 snapshot.",
    )
    parser.add_argument("--repository", required=True, help="Explicit repository root.")
    parser.add_argument("--output", required=True, help="Probe JSON output path outside the repository.")
    parser.add_argument("--design", help="Optional design_interface 1.0 file.")
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="Allow an explicitly supplied draft design.",
    )
    parser.add_argument(
        "--adapter",
        action="append",
        default=[],
        help="Adapter ID to probe; may be repeated.",
    )
    parser.add_argument(
        "--max-files",
        default=DEFAULT_MAX_FILES,
        type=lambda value: _decimal_between(
            value,
            minimum=1,
            maximum=50000,
            label="--max-files",
        ),
        help="Maximum eligible files to collect (1..50000).",
    )
    parser.add_argument(
        "--max-file-bytes",
        default=DEFAULT_MAX_FILE_BYTES,
        type=lambda value: _decimal_between(
            value,
            minimum=1024,
            maximum=16777216,
            label="--max-file-bytes",
        ),
        help="Maximum bytes per text file (1024..16777216).",
    )
    parser.add_argument(
        "--timeout-seconds",
        default=DEFAULT_TIMEOUT_SECONDS,
        type=lambda value: _decimal_between(
            value,
            minimum=1,
            maximum=300,
            label="--timeout-seconds",
        ),
        help="Global probe deadline in seconds (1..300).",
    )
    parser.add_argument("--force", action="store_true", help="Replace an existing regular output file.")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    raw = list(argv or [])
    duplicates = duplicate_single_values(raw, SINGLE_FLAGS)
    if duplicates:
        raise usage_error(
            "single-value arguments may appear only once: "
            + ", ".join(duplicates),
            flag=duplicates[0],
        )
    options = build_parser().parse_args(raw)
    unknown = [
        adapter_id
        for adapter_id in options.adapter
        if adapter_id not in ADAPTERS_BY_ID
    ]
    if unknown:
        raise usage_error(
            "unknown adapter ID: " + ", ".join(sorted(set(unknown))),
            flag="--adapter",
        )
    return options


def _is_link_component(path: Path) -> bool:
    candidate = Path(path)
    components = [candidate, *candidate.parents]
    for component in components:
        try:
            if component.is_symlink() or (
                hasattr(component, "is_junction") and component.is_junction()
            ):
                return True
        except OSError:
            return True
    return False


def _check_output_parent(path: Path) -> Path:
    resolved = path.resolve(strict=False)
    parent = resolved.parent
    if _is_link_component(parent):
        raise SecurityViolation(
            "output parent contains a symbolic link or junction",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": str(parent)}],
        )
    if not parent.exists() or not parent.is_dir():
        raise ContractError(
            "output parent directory does not exist",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": str(parent)}],
        )
    if _is_link_component(path):
        raise SecurityViolation(
            "output path must not be a symbolic link or junction",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": str(path)}],
        )
    return resolved


def _check_output(
    *,
    output: Path,
    repository: Path,
    design: Path | None,
    force: bool,
) -> Path:
    resolved = _check_output_parent(output)
    repository_resolved = repository.resolve(strict=False)
    try:
        inside = resolved.is_relative_to(repository_resolved)
    except ValueError:
        inside = False
    if inside:
        raise SecurityViolation(
            "probe output must be outside the target repository",
            stage="REPOSITORY_PROBE",
            evidence=[
                {"path": str(resolved), "repository": str(repository_resolved)}
            ],
        )
    if design is not None and resolved == design.resolve(strict=False):
        raise SecurityViolation(
            "probe output must not overwrite the design input",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": str(resolved)}],
        )
    if resolved.exists() and not resolved.is_file():
        raise ContractError(
            "output path is not a regular file",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": str(resolved)}],
        )
    if resolved.exists() and not force:
        raise ContractError(
            "output already exists; provide --force to replace it",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": str(resolved)}],
        )
    return resolved


def _design_inputs(
    design_path: Path,
    *,
    allow_draft: bool,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    Path,
    str,
    str,
    list[str],
]:
    document = load_document(design_path)
    validation = validate_document(
        "design",
        document,
        design_path,
        allow_draft=allow_draft,
    )
    artifacts = document.get("artifacts")
    artifact = artifacts[0] if isinstance(artifacts, list) and artifacts else None
    if not isinstance(artifact, dict):
        raise ContractError(
            "design artifacts[0] is required for source binding",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": "/artifacts"}],
        )
    source_path = resolve_contract_artifact(
        design_path.parent,
        artifact.get("source_test_cases_path"),
    )
    if not source_path.is_file():
        raise ContractError(
            "design source test_cases file does not exist",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": str(source_path)}],
        )
    cases = document.get("test_cases")
    if not isinstance(cases, list):
        cases = []
    preferred = preferred_test_node_ids(cases)
    source_hash_value = artifact.get("source_test_cases_sha256")
    source_hash = (
        str(source_hash_value)
        if isinstance(source_hash_value, str)
        else sha256_file(source_path)
    )
    return (
        document,
        {
            "document_status": validation.get(
                "document_status",
                document.get("document_status"),
            ),
            "validation_mode": validation.get(
                "validation_mode",
                document.get("validation_mode"),
            ),
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "assumptions": list(document.get("assumptions") or []),
            "open_items": list(document.get("open_items") or []),
        },
        source_path,
        str(design_path.resolve()),
        source_hash,
        preferred,
    )


def _schema_evidence(errors: list[Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for error in errors[:20]:
        records.append(
            {
                "path": "/" + "/".join(str(part) for part in error.absolute_path),
                "validator": str(error.validator),
                "message": str(error.message),
            }
        )
    return records


def _probe_context(
    *,
    design: dict[str, Any] | None,
    design_path: Path | None,
    source_path: Path | None,
    source_hash: str | None,
) -> dict[str, Any]:
    if design is None:
        return {
            "source_design_path": None,
            "source_design_sha256": None,
            "source_test_cases_path": None,
            "source_test_cases_sha256": None,
            "document_status": "final",
            "validation_mode": "formal",
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "assumptions": [],
            "open_items": [],
        }
    assert design_path is not None
    return {
        "source_design_path": normalized_path(design_path),
        "source_design_sha256": sha256_file(design_path),
        "source_test_cases_path": (
            str((design.get("artifacts") or [{}])[0].get("source_test_cases_path"))
            if design.get("artifacts")
            else None
        ),
        "source_test_cases_sha256": source_hash,
        "document_status": design.get("document_status"),
        "validation_mode": design.get("validation_mode"),
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "assumptions": list(design.get("assumptions") or []),
        "open_items": list(design.get("open_items") or []),
    }


def action(options: argparse.Namespace, started_at: str) -> dict[str, Any]:
    repository_input = Path(options.repository)
    output_input = Path(options.output)
    design_input = Path(options.design) if options.design else None
    requested_output = _check_output_parent(output_input)

    repository_root = _resolve_repository_root(repository_input)
    output_path = _check_output(
        output=requested_output,
        repository=repository_root,
        design=design_input,
        force=bool(options.force),
    )

    design_document: dict[str, Any] | None = None
    source_path: Path | None = None
    source_hash: str | None = None
    preferred_nodes: list[str] = []
    design_path: Path | None = None
    if design_input is not None:
        design_path = design_input.resolve(strict=False)
        (
            design_document,
            _design_context,
            source_path,
            source_design_path,
            source_hash,
            preferred_nodes,
        ) = _design_inputs(
            design_path,
            allow_draft=bool(options.allow_draft),
        )
        design_path = Path(source_design_path)
        if output_path == source_path.resolve(strict=False):
            raise SecurityViolation(
                "probe output must not overwrite the design test_cases source",
                stage="REPOSITORY_PROBE",
                evidence=[{"path": str(output_path)}],
            )
        design_domains = design_adapter_ids(
            design_document.get("test_cases") or []
        )
    else:
        design_domains = set()

    explicit_adapters = set(options.adapter)
    if design_document is None:
        selected = explicit_adapters or set(BUILTIN_ADAPTER_IDS)
    else:
        selected = (
            design_domains & explicit_adapters
            if explicit_adapters
            else design_domains
        )
        if not selected:
            raise InputBlocker(
                "design routing domains and --adapter have an empty intersection",
                stage="REPOSITORY_PROBE",
                evidence=[
                    {
                        "design_domains": sorted(design_domains),
                        "requested_adapters": sorted(explicit_adapters),
                    }
                ],
                required_action="Provide an adapter that matches the design routing domains",
            )
    selected_ordered = ordered_adapter_ids(selected)
    if not selected_ordered:
        raise InputBlocker(
            "design does not identify a probeable adapter domain",
            stage="REPOSITORY_PROBE",
            evidence=[{"path": "/test_cases"}],
        )

    probe = probe_repository(
        repository_root,
        selected_ordered,
        requested_path=str(repository_input.absolute()),
        max_files=options.max_files,
        max_file_bytes=options.max_file_bytes,
        timeout_seconds=options.timeout_seconds,
        preferred_nodes=preferred_nodes,
    )
    probe.pop("_git_evidence_refs", None)
    context = _probe_context(
        design=design_document,
        design_path=design_path,
        source_path=source_path,
        source_hash=source_hash,
    )
    probe.update(context)
    probe["adapter_registry_version"] = ADAPTER_REGISTRY_VERSION
    probe["adapter_versions"] = adapter_versions_for(selected_ordered)

    output_probe = probe
    schema_errors = get_schema_repository().errors(
        "repository-probe-1.0.schema.json",
        output_probe,
    )
    if schema_errors:
        raise ContractError(
            "repository_probe 1.0 schema validation failed",
            stage="REPOSITORY_PROBE",
            evidence=_schema_evidence(schema_errors),
        )

    serialized = json.dumps(
        output_probe,
        ensure_ascii=False,
        indent=2,
        sort_keys=False,
    ) + "\n"

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".probe-repository-",
        suffix=".json",
        dir=output_path.parent,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(serialized.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        temporary_readback = json.loads(temporary_path.read_text(encoding="utf-8"))
        validate_document(
            "probe",
            temporary_readback,
            temporary_path,
            allow_draft=bool(options.allow_draft),
        )
    finally:
        if temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                pass

    atomic_write_text(output_path, serialized)
    output_hash = hashlib.sha256(output_path.read_bytes()).hexdigest()
    readback = json.loads(output_path.read_text(encoding="utf-8"))

    statuses = {
        item["adapter_id"]: item["support_status"]
        for item in readback["capabilities"]
    }
    details = {
        "repository": str(repository_root),
        "adapter_ids": list(selected_ordered),
        "support_statuses": statuses,
        "source_design_path": context["source_design_path"],
        "source_design_sha256": context["source_design_sha256"],
        "source_test_cases_path": context["source_test_cases_path"],
        "source_test_cases_sha256": context["source_test_cases_sha256"],
        "document_status": context["document_status"],
        "validation_mode": context["validation_mode"],
        "acceptance_eligible": context["acceptance_eligible"],
        "release_gate_eligible": context["release_gate_eligible"],
        "scan": readback.get("scan"),
    }
    result = make_result(
        command=COMMAND,
        argv=_render_argv(options),
        status="ok",
        exit_code=0,
        started_at=started_at,
        details=details,
        outputs=[
            {
                "kind": "repository_probe",
                "path": str(output_path),
                "sha256": output_hash,
            }
        ],
        errors=[],
    )
    return result


def _render_argv(options: argparse.Namespace) -> list[object]:
    values: list[object] = [
        "--repository",
        options.repository,
        "--output",
        options.output,
    ]
    if options.design:
        values.extend(["--design", options.design])
    if options.allow_draft:
        values.append("--allow-draft")
    for adapter_id in options.adapter:
        values.extend(["--adapter", adapter_id])
    if options.max_files != DEFAULT_MAX_FILES:
        values.extend(["--max-files", options.max_files])
    if options.max_file_bytes != DEFAULT_MAX_FILE_BYTES:
        values.extend(["--max-file-bytes", options.max_file_bytes])
    if options.timeout_seconds != DEFAULT_TIMEOUT_SECONDS:
        values.extend(["--timeout-seconds", options.timeout_seconds])
    if options.force:
        values.append("--force")
    return values


def main(argv: Sequence[str] | None = None) -> int:
    return run_main(
        command=COMMAND,
        argv=argv,
        parse=parse_args,
        action=action,
    )
