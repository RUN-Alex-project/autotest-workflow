#!/usr/bin/env python3
"""Check independent requirement IDs against actual case associations."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from case_documents import load_case_document
from errors import ContractError, PluginError, emit_error


MAX_BASELINE_BYTES = 1024 * 1024


def load_required_ids(path: Path) -> list[str]:
    raw = path.read_bytes()
    if len(raw) > MAX_BASELINE_BYTES:
        raise ContractError(
            "requirements JSON exceeds the 1 MiB limit",
            stage="COVERAGE",
            evidence=[{"path": str(path), "bytes": len(raw)}],
        )
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ContractError(
            "requirements JSON must be UTF-8",
            stage="COVERAGE",
            evidence=[{"path": str(path)}],
        ) from exc
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ContractError(
            f"invalid requirements JSON: {exc}",
            stage="COVERAGE",
            evidence=[{"path": str(path)}],
        ) from exc
    if not isinstance(value, list):
        raise ContractError(
            "requirements baseline must be a JSON array",
            stage="COVERAGE",
            evidence=[{"path": "requirements", "field": "requirements"}],
        )
    if not value:
        raise ContractError(
            "requirements baseline must be a non-empty JSON array",
            stage="COVERAGE",
            evidence=[{"path": "requirements", "field": "requirements"}],
        )

    required: list[str] = []
    seen: dict[str, int] = {}
    for index, item in enumerate(value):
        location = f"requirements[{index}]"
        if not isinstance(item, str) or not item.strip():
            raise ContractError(
                "each required automation requirement must be a non-empty string",
                stage="COVERAGE",
                evidence=[{"path": location}],
            )
        if item in seen:
            raise ContractError(
                f"duplicate required automation requirement {item}",
                stage="COVERAGE",
                evidence=[
                    {
                        "path": f"requirements[{seen[item]}]",
                        "requirement_id": item,
                    },
                    {"path": location, "requirement_id": item},
                ],
            )
        seen[item] = index
        required.append(item)
    return required


def actual_covered_ids(document: dict[str, Any]) -> list[str]:
    covered: list[str] = []
    seen: set[str] = set()
    for case in document["test_cases"]:
        for requirement_id in case["requirement_ids"]:
            if requirement_id not in seen:
                seen.add(requirement_id)
                covered.append(requirement_id)
    return covered


def check_coverage(
    requirements_path: Path,
    input_path: Path,
) -> dict[str, Any]:
    required_ids = load_required_ids(requirements_path)
    document = load_case_document(input_path)
    covered_ids = actual_covered_ids(document)
    covered_set = set(covered_ids)
    missing_ids = [
        requirement_id
        for requirement_id in required_ids
        if requirement_id not in covered_set
    ]
    if missing_ids:
        raise ContractError(
            "required automation requirements are not associated with any case: "
            + ", ".join(missing_ids),
            stage="COVERAGE",
            evidence=[
                {
                    "path": "test_cases[].requirement_ids",
                    "missing_id": requirement_id,
                }
                for requirement_id in missing_ids
            ],
            required_action=(
                "Block design handoff; associate every missing requirement ID "
                "with at least one test case requirement_ids array."
            ),
        )
    return {
        "status": "ok",
        "requirements": str(requirements_path),
        "input": str(input_path),
        "required_count": len(required_ids),
        "required_ids": required_ids,
        "covered_count": len(covered_ids),
        "covered_ids": covered_ids,
        "missing_ids": [],
        "check_location": "test_cases[].requirement_ids",
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Verify that an independent JSON array of required requirement IDs "
            "is associated with actual test case requirement_ids."
        )
    )
    parser.add_argument("--requirements", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        summary = check_coverage(args.requirements, args.input)
        print(
            json.dumps(
                summary,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 0
    except PluginError as exc:
        return emit_error(exc)
    except OSError as exc:
        return emit_error(
            ContractError(
                f"file operation failed: {exc}",
                stage="COVERAGE",
            )
        )


if __name__ == "__main__":
    sys.exit(main())
