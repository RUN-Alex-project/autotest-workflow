"""Implementation of the read_mindmap.py public CLI."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from autotest_workflow.contracts.errors import ContractError, SecurityViolation
from autotest_workflow.io.atomic import atomic_write_text
from autotest_workflow.io.hashes import sha256_file
from autotest_workflow.mindmap.xmind_legacy import read_legacy_xmind
from autotest_workflow.mindmap.xmind_zen import read_zen_xmind
from autotest_workflow.mindmap.group_model import fast_schema_errors
from autotest_workflow.security.archives import read_safe_zip_snapshot

from .common import (
    StructuredArgumentParser,
    duplicate_single_values,
    make_result,
    run_main,
    usage_error,
)

COMMAND = "read_mindmap.py"
SINGLE_FLAGS = {"--input", "--output", "--format", "--report"}


def build_parser() -> StructuredArgumentParser:
    parser = StructuredArgumentParser(
        prog=COMMAND,
        description="Read a Zen or legacy XMind archive into case_semantic_set 1.0.",
    )
    parser.add_argument("--input", required=True, help="Input XMind ZIP path.")
    parser.add_argument("--output", required=True, help="Output semantic YAML path.")
    parser.add_argument(
        "--format",
        choices=("auto", "zen", "legacy"),
        default="auto",
        help="Archive format; auto detects content.json or content.xml.",
    )
    parser.add_argument("--report", help="Optional cli_result JSON report path.")
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="Allow an explicitly approved draft archive.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing output or report.",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    raw = list(argv or [])
    duplicates = duplicate_single_values(raw, SINGLE_FLAGS)
    if duplicates:
        raise usage_error(
            "single-value arguments may appear only once: " + ", ".join(duplicates),
            flag=duplicates[0],
        )
    return build_parser().parse_args(raw)


def _resolve_output(
    value: str | None,
    *,
    force: bool,
    input_paths: Sequence[Path],
) -> Path | None:
    if value is None:
        return None
    raw = Path(value)
    if os.path.lexists(raw) and raw.is_symlink():
        raise SecurityViolation(
            "output file must not be a symbolic link",
            stage="READ",
            evidence=[
                {"path": str(raw), "resolved_path": str(raw.resolve(strict=False))}
            ],
        )
    output = raw.resolve(strict=False)
    if any(output == path.resolve(strict=False) for path in input_paths):
        raise ContractError(
            "input and output paths must be different",
            stage="READ",
            evidence=[{"path": str(output)}],
        )
    if not output.parent.exists() or not output.parent.is_dir():
        raise ContractError(
            "output parent directory does not exist",
            stage="READ",
            evidence=[{"path": str(output.parent)}],
        )
    if output.exists() and not force:
        raise ContractError(
            "output already exists; use --force to replace it",
            stage="READ",
            evidence=[{"path": str(output)}],
        )
    return output


def _detect_format(
    input_path: Path,
    *,
    members: Mapping[str, bytes] | None = None,
) -> str:
    if members is None:
        members = read_safe_zip_snapshot(input_path).members
    has_zen = "content.json" in members
    has_legacy = "content.xml" in members
    if has_zen and has_legacy:
        raise ContractError(
            "XMind archive contains both content.json and content.xml",
            stage="READ",
            evidence=[{"path": str(input_path)}],
        )
    if not has_zen and not has_legacy:
        raise ContractError(
            "XMind archive contains neither content.json nor content.xml",
            stage="READ",
            evidence=[{"path": str(input_path)}],
        )
    return "zen" if has_zen else "legacy"


def _read_source(
    input_path: Path,
    *,
    requested_format: str,
    allow_draft: bool,
) -> dict[str, Any]:
    snapshot = read_safe_zip_snapshot(input_path)
    detected = _detect_format(input_path, members=snapshot.members)
    if requested_format != "auto" and requested_format != detected:
        raise ContractError(
            f"requested format {requested_format} does not match archive content",
            stage="READ",
            evidence=[
                {"path": str(input_path)},
                {"detected_format": detected},
            ],
        )
    if detected == "zen":
        return read_zen_xmind(
            input_path,
            allow_draft=allow_draft,
            archive_snapshot=snapshot,
        )
    return read_legacy_xmind(
        input_path,
        allow_draft=allow_draft,
        archive_snapshot=snapshot,
    )


def _validate_semantic_set(document: dict[str, Any]) -> None:
    errors = fast_schema_errors(
        "case-semantic-set-1.0.schema.json",
        document,
    )
    if errors:
        raise ContractError(
            "read_mindmap output does not satisfy case_semantic_set 1.0",
            stage="READ",
            evidence=[
                {
                    "path": "/" + "/".join(str(part) for part in error.absolute_path),
                    "message": error.message,
                }
                for error in errors
            ],
        )


def action(options: argparse.Namespace, started_at: str) -> dict[str, Any]:
    input_path = Path(options.input).resolve(strict=False)
    output_path = _resolve_output(
        options.output,
        force=bool(options.force),
        input_paths=[input_path],
    )
    assert output_path is not None
    report_path = _resolve_output(
        options.report,
        force=bool(options.force),
        input_paths=[input_path, output_path],
    )
    if report_path is not None and report_path == output_path:
        raise ContractError(
            "--report and --output must be different files",
            stage="READ",
            evidence=[{"path": str(output_path)}],
        )
    semantic_set = _read_source(
        input_path,
        requested_format=options.format,
        allow_draft=bool(options.allow_draft),
    )
    _validate_semantic_set(semantic_set)
    yaml_text = yaml.safe_dump(
        semantic_set,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
    )
    atomic_write_text(output_path, yaml_text, ensure_trailing_newline=True)
    output_sha = sha256_file(output_path)
    result = make_result(
        command=COMMAND,
        argv=[
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--format",
            options.format,
            *(["--report", str(report_path)] if report_path else []),
            *(["--allow-draft"] if options.allow_draft else []),
            *(["--force"] if options.force else []),
        ],
        status="ok",
        exit_code=0,
        started_at=started_at,
        details={
            "source_path": str(input_path),
            "source_sha256": semantic_set["source"]["sha256"],
            "source_format": semantic_set["source"]["format"],
            "root_title": semantic_set["root_title"],
            "case_count": len(semantic_set["cases"]),
            "recovered_fields": semantic_set["recovered_fields"],
            "warnings": semantic_set["warnings"],
            "document_status": semantic_set["document_status"],
            "validation_mode": semantic_set["validation_mode"],
            "acceptance_eligible": semantic_set["acceptance_eligible"],
            "release_gate_eligible": semantic_set["release_gate_eligible"],
            "assumptions": semantic_set["assumptions"],
            "open_items": semantic_set["open_items"],
        },
        outputs=[
            {
                "kind": "case_semantic_set",
                "path": str(output_path),
                "sha256": output_sha,
            }
        ],
        errors=[],
    )
    if report_path is not None:
        atomic_write_text(
            report_path,
            json.dumps(result, ensure_ascii=False, indent=2),
            ensure_trailing_newline=True,
        )
    return result


def main(argv: Sequence[str] | None = None) -> int:
    return run_main(
        command=COMMAND,
        argv=argv,
        parse=parse_args,
        action=action,
    )
