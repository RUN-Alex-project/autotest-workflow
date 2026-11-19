"""Implementation of the normalize_solution.py public CLI."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

import yaml

from autotest_workflow.contracts.constants import CONTEXT_FIELDS
from autotest_workflow.contracts.errors import ContractError
from autotest_workflow.contracts.loader import load_document
from autotest_workflow.contracts.solution_normalize import (
    _normalize_solution_with_details,
)
from autotest_workflow.contracts.validation import validate_document
from autotest_workflow.io.atomic import atomic_write_text
from autotest_workflow.io.hashes import sha256_file
from autotest_workflow.security.paths import ensure_output_path

from .common import (
    StructuredArgumentParser,
    duplicate_single_values,
    make_result,
    run_main,
    usage_error,
)

COMMAND = "normalize_solution.py"
SINGLE_FLAGS = {"--input", "--output", "--report"}


def build_parser() -> StructuredArgumentParser:
    parser = StructuredArgumentParser(
        prog=COMMAND,
        description="Normalize solution_interface 1.0 or 1.1 to 1.1.",
    )
    parser.add_argument("--input", required=True, help="Input solution YAML or JSON.")
    parser.add_argument("--output", required=True, help="Normalized solution output path.")
    parser.add_argument("--report", help="Optional cli_result report path.")
    parser.add_argument("--allow-draft", action="store_true", help="Allow a draft pilot.")
    parser.add_argument("--force", action="store_true", help="Replace existing outputs.")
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


def _check_outputs(options: argparse.Namespace) -> tuple[Path, Path | None]:
    input_path = Path(options.input)
    output_path = Path(options.output)
    report_path = Path(options.report) if options.report else None
    ensure_output_path(output_path, input_paths=[input_path, *([report_path] if report_path else [])])
    if report_path is not None:
        ensure_output_path(report_path, input_paths=[input_path, output_path])
    for path in [output_path, report_path]:
        if path is not None and path.exists() and not options.force:
            raise ContractError(
                f"output already exists: {path}",
                stage="NORMALIZE",
                evidence=[{"path": str(path)}],
                required_action="Choose a new path or provide --force",
            )
    return output_path, report_path


def action(options: argparse.Namespace, started_at: str) -> dict[str, Any]:
    input_path = Path(options.input)
    output_path, report_path = _check_outputs(options)
    document = load_document(input_path)
    input_sha = sha256_file(input_path)
    normalized = _normalize_solution_with_details(
        document,
        source_sha256=input_sha,
        source_path=str(input_path),
        allow_draft=bool(options.allow_draft),
    )
    output_document = normalized["document"]
    yaml_text = yaml.safe_dump(
        output_document,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
    )
    atomic_write_text(output_path, yaml_text, ensure_trailing_newline=True)
    readback = load_document(output_path)
    validate_document(
        "solution",
        readback,
        output_path,
        allow_draft=bool(options.allow_draft),
    )
    payload = readback["solution_interface"]
    output_sha = sha256_file(output_path)
    details = {
        "input_path": str(input_path.resolve()),
        "input_sha256": input_sha,
        "source_schema_version": normalized["source_schema_version"],
        "target_schema_version": normalized["target_schema_version"],
        "document_status": payload.get("document_status"),
        "validation_mode": payload.get("validation_mode"),
        "acceptance_eligible": payload.get("acceptance_eligible"),
        "release_gate_eligible": payload.get("release_gate_eligible"),
        "assumptions": payload.get("assumptions", []),
        "open_items": payload.get("open_items", []),
        "derived_fields": normalized["derived_fields"],
        "normalizer_version": payload.get("normalization_metadata", {}).get(
            "normalizer_version",
            "1.0",
        ),
        "output_path": str(output_path.resolve()),
        "output_sha256": output_sha,
        **normalized["stats"],
    }
    argv = [
        "--input",
        str(input_path),
        "--output",
        str(output_path),
        *(["--report", str(report_path)] if report_path else []),
        *(["--allow-draft"] if options.allow_draft else []),
        *(["--force"] if options.force else []),
    ]
    result = make_result(
        command=COMMAND,
        argv=argv,
        status="ok",
        exit_code=0,
        started_at=started_at,
        details=details,
        outputs=[
            {
                "kind": "solution_interface",
                "path": str(output_path.resolve()),
                "sha256": output_sha,
            }
        ],
        errors=[],
    )
    if report_path is not None:
        atomic_write_text(
            report_path,
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=False),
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
