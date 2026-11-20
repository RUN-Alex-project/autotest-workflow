"""Implementation of the compare_case_semantics.py public CLI."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any, Sequence

from autotest_workflow.contracts.errors import (
    ContractError,
    InputBlocker,
    SecurityViolation,
)
from autotest_workflow.io.atomic import atomic_write_text
from autotest_workflow.io.hashes import sha256_file
from autotest_workflow.mindmap.group_model import (
    compare_semantic_documents,
    fast_schema_errors,
    load_document_for_mindmap,
    normalize_context_for_compare,
    semantic_context,
    semantic_document_from_design,
    semantic_document_sha256,
    validate_design_for_mindmap,
)
from autotest_workflow.mindmap.notes import (
    validate_case,
    validate_document_context,
)
from autotest_workflow.mindmap.xmind_legacy import read_legacy_xmind
from autotest_workflow.mindmap.xmind_zen import read_zen_xmind
from autotest_workflow.security.archives import read_safe_zip

from .common import (
    StructuredArgumentParser,
    duplicate_single_values,
    make_result,
    run_main,
    usage_error,
)

COMMAND = "compare_case_semantics.py"
SINGLE_FLAGS = {"--source", "--candidate", "--output", "--max-cases"}


def build_parser() -> StructuredArgumentParser:
    parser = StructuredArgumentParser(
        prog=COMMAND,
        description="Compare normalized test case semantics and emit semantic_diff 1.0.",
    )
    parser.add_argument("--source", required=True, help="Source design or semantic YAML/JSON.")
    parser.add_argument(
        "--candidate",
        required=True,
        help="Candidate design, semantic YAML/JSON, or XMind archive.",
    )
    parser.add_argument("--output", required=True, help="Output semantic diff JSON.")
    parser.add_argument(
        "--max-cases",
        default="20000",
        help="Strict decimal case limit in [1,20000].",
    )
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="Allow draft source and/or candidate.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing diff output.",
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


def _parse_max_cases(value: str) -> int:
    if re.fullmatch(r"[0-9]+", value) is None:
        raise ContractError(
            "--max-cases must be a strict decimal integer",
            stage="COMPARE",
            evidence=[{"path": "/argv/--max-cases", "value": value}],
        )
    number = int(value)
    if number < 1 or number > 20_000:
        raise ContractError(
            "--max-cases must be in the closed interval [1,20000]",
            stage="COMPARE",
            evidence=[{"path": "/argv/--max-cases", "value": value}],
        )
    return number


def _resolve_output_path(
    value: str,
    *,
    force: bool,
    input_paths: Sequence[Path],
) -> Path:
    raw = Path(value)
    if os.path.lexists(raw) and raw.is_symlink():
        raise SecurityViolation(
            "semantic diff output must not be a symbolic link",
            stage="COMPARE",
            evidence=[
                {"path": str(raw), "resolved_path": str(raw.resolve(strict=False))}
            ],
        )
    output = raw.resolve(strict=False)
    if any(output == path.resolve(strict=False) for path in input_paths):
        raise ContractError(
            "input and output paths must be different",
            stage="COMPARE",
            evidence=[{"path": str(output)}],
        )
    if not output.parent.exists() or not output.parent.is_dir():
        raise ContractError(
            "semantic diff output parent directory does not exist",
            stage="COMPARE",
            evidence=[{"path": str(output.parent)}],
        )
    if output.exists() and not force:
        raise ContractError(
            "semantic diff output already exists; use --force to replace it",
            stage="COMPARE",
            evidence=[{"path": str(output)}],
        )
    return output


def _is_zip(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(4) == b"PK\x03\x04"
    except OSError as exc:
        raise ContractError(
            "semantic input cannot be read",
            stage="COMPARE",
            evidence=[{"path": str(path)}],
        ) from exc


def _detect_xmind_format(path: Path) -> str:
    members, _entries = read_safe_zip(path)
    has_zen = "content.json" in members
    has_legacy = "content.xml" in members
    if has_zen == has_legacy:
        raise ContractError(
            "XMind candidate must contain exactly one supported content member",
            stage="COMPARE",
            evidence=[{"path": str(path)}],
        )
    return "zen" if has_zen else "legacy"


def _validate_semantic_set(
    document: dict[str, Any],
    *,
    allow_draft: bool,
) -> dict[str, Any]:
    validate_document_context(
        semantic_context(document),
        allow_draft=allow_draft,
        stage="COMPARE",
    )
    cases = document.get("cases")
    if not isinstance(cases, list):
        raise InputBlocker(
            "case semantic set cases must be an array",
            stage="COMPARE",
            evidence=[{"path": "/cases"}],
        )
    seen: set[str] = set()
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            raise ContractError(
                "case semantic item must be an object",
                stage="COMPARE",
                evidence=[{"path": f"/cases/{index}"}],
            )
        case_id = case.get("id")
        if isinstance(case_id, str):
            if case_id in seen:
                raise ContractError(
                    f"duplicate case id: {case_id}",
                    stage="COMPARE",
                    case_id=case_id,
                    evidence=[{"path": f"/cases/{index}/id"}],
                )
            seen.add(case_id)
        validate_case(
            case,
            case_id=str(case_id) if case_id is not None else None,
            validate_schema=False,
        )
    schema_errors = fast_schema_errors(
        "case-semantic-set-1.0.schema.json",
        document,
    )
    if schema_errors:
        raise ContractError(
            "input does not satisfy case_semantic_set 1.0",
            stage="COMPARE",
            evidence=[
                {
                    "path": "/" + "/".join(str(part) for part in error.absolute_path),
                    "message": error.message,
                }
                for error in schema_errors
            ],
        )
    return document


def _load_semantic_input(
    path: Path,
    *,
    allow_draft: bool,
) -> dict[str, Any]:
    if _is_zip(path):
        detached = read_zen_xmind if _detect_xmind_format(path) == "zen" else read_legacy_xmind
        recovered = detached(path, allow_draft=allow_draft)
        return _validate_semantic_set(recovered, allow_draft=allow_draft)
    document = load_document_for_mindmap(path)
    if "test_cases" in document and "artifacts" in document:
        validate_design_for_mindmap(
            document,
            path,
            allow_draft=allow_draft,
        )
        return semantic_document_from_design(document)
    if "cases" in document:
        return _validate_semantic_set(document, allow_draft=allow_draft)
    raise ContractError(
        "semantic input is neither design_interface nor case_semantic_set",
        stage="COMPARE",
        evidence=[{"path": str(path)}],
    )


def _descriptor(
    document: dict[str, Any],
    *,
    path: Path,
) -> dict[str, Any]:
    context = semantic_context(document)
    return {
        "path": str(path.resolve()),
        "sha256": sha256_file(path),
        "semantic_sha256": semantic_document_sha256(document),
        **context,
    }


def _build_diff(
    source: dict[str, Any],
    candidate: dict[str, Any],
    *,
    source_path: Path,
    candidate_path: Path,
) -> dict[str, Any]:
    comparison = compare_semantic_documents(source, candidate)
    source_context = semantic_context(source)
    return {
        "schema_version": "1.0",
        **source_context,
        "source": _descriptor(source, path=source_path),
        "candidate": _descriptor(candidate, path=candidate_path),
        "equal": comparison["equal"],
        "summary": comparison["summary"],
        "cases": comparison["cases"],
        "errors": comparison["errors"],
    }


def action(options: argparse.Namespace, started_at: str) -> dict[str, Any]:
    max_cases = _parse_max_cases(str(options.max_cases))
    source_path = Path(options.source).resolve(strict=False)
    candidate_path = Path(options.candidate).resolve(strict=False)
    output_path = _resolve_output_path(
        options.output,
        force=bool(options.force),
        input_paths=[source_path, candidate_path],
    )
    source = _load_semantic_input(
        source_path,
        allow_draft=bool(options.allow_draft),
    )
    candidate = _load_semantic_input(
        candidate_path,
        allow_draft=bool(options.allow_draft),
    )
    source_count = len(source.get("cases") or [])
    candidate_count = len(candidate.get("cases") or [])
    if source_count > max_cases or candidate_count > max_cases:
        raise ContractError(
            "semantic comparison exceeds --max-cases",
            stage="COMPARE",
            evidence=[
                {
                    "path": "/argv/--max-cases",
                    "source_cases": source_count,
                    "candidate_cases": candidate_count,
                    "max_cases": max_cases,
                }
            ],
        )

    diff = _build_diff(
        source,
        candidate,
        source_path=source_path,
        candidate_path=candidate_path,
    )
    schema_errors = fast_schema_errors(
        "semantic-diff-1.0.schema.json",
        diff,
    )
    if schema_errors:
        raise ContractError(
            "generated semantic diff does not satisfy semantic_diff 1.0",
            stage="COMPARE",
            evidence=[
                {
                    "path": "/" + "/".join(str(part) for part in error.absolute_path),
                    "message": error.message,
                }
                for error in schema_errors
            ],
        )
    atomic_write_text(
        output_path,
        json.dumps(diff, ensure_ascii=False, indent=2),
        ensure_trailing_newline=True,
    )
    output_sha = sha256_file(output_path)
    argv = [
        "--source",
        str(source_path),
        "--candidate",
        str(candidate_path),
        "--output",
        str(output_path),
        "--max-cases",
        str(max_cases),
        *(["--allow-draft"] if options.allow_draft else []),
        *(["--force"] if options.force else []),
    ]
    details = {
        "equal": diff["equal"],
        "summary": diff["summary"],
        "document_status": diff["document_status"],
        "validation_mode": diff["validation_mode"],
        "acceptance_eligible": diff["acceptance_eligible"],
        "release_gate_eligible": diff["release_gate_eligible"],
        "assumptions": diff["assumptions"],
        "open_items": diff["open_items"],
    }
    outputs = [
        {
            "kind": "semantic_diff",
            "path": str(output_path),
            "sha256": output_sha,
        }
    ]
    if diff["equal"]:
        return make_result(
            command=COMMAND,
            argv=argv,
            status="ok",
            exit_code=0,
            started_at=started_at,
            details=details,
            outputs=outputs,
            errors=[],
        )
    changed_ids = [
        case["case_id"]
        for case in diff["cases"]
        if case["status"] != "unchanged"
    ]
    context_equal = (
        normalize_context_for_compare(source)
        == normalize_context_for_compare(candidate)
    )
    blocker = InputBlocker(
        "semantic drift detected between source and candidate",
        stage="COMPARE",
        evidence=[
            {
                "case_ids": changed_ids,
                "summary": diff["summary"],
                "context_equal": context_equal,
            }
        ],
        required_action="Review the written semantic diff and resolve every drift",
    )
    return make_result(
        command=COMMAND,
        argv=argv,
        status="error",
        exit_code=blocker.exit_code,
        started_at=started_at,
        details=details,
        outputs=outputs,
        errors=[blocker.to_record()],
    )


def main(argv: Sequence[str] | None = None) -> int:
    return run_main(
        command=COMMAND,
        argv=argv,
        parse=parse_args,
        action=action,
    )
