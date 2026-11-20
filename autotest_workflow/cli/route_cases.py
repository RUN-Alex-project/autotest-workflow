"""Implementation of the route_cases.py public CLI."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Sequence

from autotest_workflow.contracts.errors import (
    AutotestError,
    ContractError,
    SecurityViolation,
)
from autotest_workflow.contracts.validation import validate_document
from autotest_workflow.io.atomic import atomic_write_text
from autotest_workflow.io.hashes import sha256_file
from autotest_workflow.routing.engine import build_route_decision
from autotest_workflow.security.paths import resolve_contract_artifact

from .common import (
    StructuredArgumentParser,
    duplicate_single_values,
    make_result,
    run_main,
    usage_error,
)


COMMAND = "route_cases.py"
SINGLE_FLAGS = {"--design", "--probe", "--output"}


def build_parser() -> StructuredArgumentParser:
    parser = StructuredArgumentParser(
        prog=COMMAND,
        description="Create a deterministic route_decision 1.0 document.",
    )
    parser.add_argument(
        "--design",
        required=True,
        help="Validated design_interface 1.0 YAML or JSON file.",
    )
    parser.add_argument(
        "--probe",
        required=True,
        help="Matching repository_probe 1.0 JSON or YAML file.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Route decision JSON output path.",
    )
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="Allow matching draft design and probe inputs.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing regular output file.",
    )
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
    return build_parser().parse_args(raw)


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
    unresolved = Path(os.path.abspath(path))
    unresolved_parent = unresolved.parent
    if _is_link_component(unresolved_parent):
        raise SecurityViolation(
            "output parent contains a symbolic link or junction",
            stage="ROUTE_CASES",
            evidence=[{"path": str(unresolved_parent)}],
        )
    if _is_link_component(unresolved):
        raise SecurityViolation(
            "output path must not be a symbolic link or junction",
            stage="ROUTE_CASES",
            evidence=[{"path": str(unresolved)}],
        )
    resolved = unresolved.resolve(strict=False)
    parent = resolved.parent
    if not parent.exists() or not parent.is_dir():
        raise ContractError(
            "output parent directory does not exist",
            stage="ROUTE_CASES",
            evidence=[{"path": str(parent)}],
        )
    if _is_link_component(resolved):
        raise SecurityViolation(
            "output path must not be a symbolic link or junction",
            stage="ROUTE_CASES",
            evidence=[{"path": str(resolved)}],
        )
    return resolved


def _check_output(
    *,
    output: Path,
    design: Path,
    probe: Path,
    force: bool,
) -> Path:
    resolved = _check_output_parent(output)
    for input_path in (design, probe):
        if resolved == input_path.resolve(strict=False):
            raise ContractError(
                "route output must not overwrite a design or probe input",
                stage="ROUTE_CASES",
                evidence=[
                    {
                        "path": str(resolved),
                        "input": str(input_path.resolve(strict=False)),
                    }
                ],
            )
    if resolved.exists() and not resolved.is_file():
        raise ContractError(
            "output path is not a regular file",
            stage="ROUTE_CASES",
            evidence=[{"path": str(resolved)}],
        )
    if resolved.exists() and not force:
        raise ContractError(
            "output already exists; provide --force to replace it",
            stage="ROUTE_CASES",
            evidence=[{"path": str(resolved)}],
        )
    return resolved


def _render_argv(options: argparse.Namespace) -> list[object]:
    values: list[object] = [
        "--design",
        options.design,
        "--probe",
        options.probe,
        "--output",
        options.output,
    ]
    if options.allow_draft:
        values.append("--allow-draft")
    if options.force:
        values.append("--force")
    return values


def _write_route(output_path: Path, route: dict[str, Any]) -> str:
    serialized = json.dumps(
        route,
        ensure_ascii=False,
        indent=2,
        sort_keys=False,
    ) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".route-cases-",
        suffix=".json",
        dir=output_path.parent,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(serialized.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        readback = json.loads(temporary_path.read_text(encoding="utf-8"))
        validate_document(
            "routes",
            readback,
            temporary_path,
            allow_draft=readback.get("validation_mode") == "draft",
        )
    finally:
        if temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                pass
    atomic_write_text(output_path, serialized)
    return sha256_file(output_path)


def _check_route_output_scope(
    *,
    output_path: Path,
    design_path: Path,
    route: dict[str, Any],
) -> None:
    source_path = resolve_contract_artifact(
        design_path.parent,
        route["source_test_cases_path"],
    )
    if output_path == source_path.resolve(strict=False):
        raise ContractError(
            "route output must not overwrite the design source test cases",
            stage="ROUTE_CASES",
            evidence=[
                {
                    "path": str(output_path),
                    "source_test_cases_path": str(source_path),
                }
            ],
        )

    validation = route.get("repository_validation")
    if not isinstance(validation, dict) or validation.get("mode") != "live_verified":
        return
    repository_root = validation.get("repository_root")
    if not isinstance(repository_root, str) or not repository_root:
        raise SecurityViolation(
            "live repository validation is missing its root",
            stage="ROUTE_CASES",
        )
    resolved_root = Path(repository_root).resolve(strict=False)
    if output_path == resolved_root or output_path.is_relative_to(resolved_root):
        raise SecurityViolation(
            "route output must not modify the live target repository",
            stage="ROUTE_CASES",
            evidence=[
                {
                    "path": str(output_path),
                    "repository_root": str(resolved_root),
                }
            ],
        )


def action(options: argparse.Namespace, started_at: str) -> dict[str, Any]:
    design_path = Path(options.design)
    probe_path = Path(options.probe)
    output_path = _check_output(
        output=Path(options.output),
        design=design_path,
        probe=probe_path,
        force=bool(options.force),
    )

    route = build_route_decision(
        design_path,
        probe_path,
        allow_draft=bool(options.allow_draft),
    )
    _check_route_output_scope(
        output_path=output_path,
        design_path=design_path,
        route=route,
    )
    output_hash = _write_route(output_path, route)
    summary = dict(route["summary"])
    details = {
        "case_count": summary["total"],
        "summary": summary,
        "source_design_sha256": route["source_design_sha256"],
        "source_test_cases_sha256": route["source_test_cases_sha256"],
        "source_probe_sha256": route["source_probe_sha256"],
        "adapter_registry_version": route["adapter_registry_version"],
        "repository_validation": route["repository_validation"],
    }
    outputs = [
        {
            "kind": "route_decision",
            "path": str(output_path),
            "sha256": output_hash,
        }
    ]
    if summary["blocked"]:
        gap = AutotestError(
            message=(
                f"{summary['blocked']} case(s) are blocked by insufficient "
                "repository evidence or adapter ambiguity"
            ),
            error_type="capability_gap",
            exit_code=4,
            stage="ROUTE_CASES",
            evidence=[
                {
                    "path": str(output_path),
                    "summary": summary,
                }
            ],
            required_action=(
                "Provide the required probe evidence or one exact framework "
                "hint, then rerun routing"
            ),
            owner="user",
        )
        return make_result(
            command=COMMAND,
            argv=_render_argv(options),
            status="error",
            exit_code=4,
            started_at=started_at,
            details=details,
            outputs=outputs,
            errors=[gap.to_record()],
        )
    return make_result(
        command=COMMAND,
        argv=_render_argv(options),
        status="ok",
        exit_code=0,
        started_at=started_at,
        details=details,
        outputs=outputs,
        errors=[],
    )


def main(argv: Sequence[str] | None = None) -> int:
    return run_main(
        command=COMMAND,
        argv=argv,
        parse=parse_args,
        action=action,
    )


__all__ = ["build_parser", "main", "parse_args"]
