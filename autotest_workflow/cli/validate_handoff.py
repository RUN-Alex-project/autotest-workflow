"""Implementation of the validate_handoff.py public CLI."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

from autotest_workflow.contracts.constants import KIND_SCHEMAS
from autotest_workflow.contracts.errors import ContractError
from autotest_workflow.contracts.loader import load_document
from autotest_workflow.contracts.validation import validate_document
from autotest_workflow.io.atomic import atomic_write_text
from autotest_workflow.security.paths import ensure_output_path

from .common import (
    StructuredArgumentParser,
    duplicate_single_values,
    make_result,
    run_main,
    usage_error,
)

COMMAND = "validate_handoff.py"
SINGLE_FLAGS = {"--kind", "--input", "--output", "--run"}


def build_parser() -> StructuredArgumentParser:
    parser = StructuredArgumentParser(
        prog=COMMAND,
        description="Validate one autotest workflow handoff contract.",
    )
    parser.add_argument(
        "--kind",
        required=True,
        choices=sorted(KIND_SCHEMAS),
        help="Contract kind to validate.",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Input YAML or JSON contract path.",
    )
    parser.add_argument(
        "--output",
        help="Optional cli_result report path.",
    )
    parser.add_argument(
        "--run",
        help="Optional workflow-run path for repair cross-run validation.",
    )
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="Allow an explicitly approved draft pilot.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow replacement of an existing report.",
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


def _check_output(
    output: Path | None,
    input_path: Path,
    *,
    force: bool,
) -> None:
    if output is None:
        return
    ensure_output_path(output, input_paths=[input_path])
    if output.exists() and not force:
        raise ContractError(
            "validation report already exists; use --force to replace it",
            stage="VALIDATE",
            evidence=[{"path": str(output)}],
            required_action="Choose a new report path or provide --force",
        )


def action(options: argparse.Namespace, started_at: str) -> dict[str, Any]:
    input_path = Path(options.input)
    output_path = Path(options.output) if options.output else None
    run_path = Path(options.run) if options.run else None
    _check_output(output_path, input_path, force=bool(options.force))
    document = load_document(input_path)
    details = validate_document(
        options.kind,
        document,
        input_path,
        allow_draft=bool(options.allow_draft),
        run_path=run_path,
    )
    result = make_result(
        command=COMMAND,
        argv=[
            "--kind",
            options.kind,
            "--input",
            str(input_path),
            *(["--output", str(output_path)] if output_path else []),
            *(["--run", str(run_path)] if run_path else []),
            *(["--allow-draft"] if options.allow_draft else []),
            *(["--force"] if options.force else []),
        ],
        status="ok",
        exit_code=0,
        started_at=started_at,
        details=details,
        outputs=[],
        errors=[],
    )
    if output_path is not None:
        atomic_write_text(
            output_path,
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
                sort_keys=False,
            ),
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
