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


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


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


def load_case_requirements(path: Path) -> dict[str, list[str]]:
    raw = path.read_bytes()
    if len(raw) > MAX_BASELINE_BYTES:
        raise ContractError(
            "case requirements JSON exceeds the 1 MiB limit",
            stage="COVERAGE",
            evidence=[{"path": str(path), "bytes": len(raw)}],
        )
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ContractError(
            "case requirements JSON must be UTF-8",
            stage="COVERAGE",
            evidence=[{"path": str(path)}],
        ) from exc
    try:
        value = json.loads(text, object_pairs_hook=_unique_json_object)
    except json.JSONDecodeError as exc:
        raise ContractError(
            f"invalid case requirements JSON: {exc}",
            stage="COVERAGE",
            evidence=[{"path": str(path)}],
        ) from exc
    except ValueError as exc:
        raise ContractError(
            f"invalid case requirements JSON: {exc}",
            stage="COVERAGE",
            evidence=[{"path": str(path)}],
        ) from exc
    if not isinstance(value, dict):
        raise ContractError(
            "case requirements baseline must be a JSON object",
            stage="COVERAGE",
            evidence=[{"path": "case_requirements", "field": "case_requirements"}],
        )
    if not value:
        raise ContractError(
            "case requirements baseline must be a non-empty JSON object",
            stage="COVERAGE",
            evidence=[{"path": "case_requirements", "field": "case_requirements"}],
        )

    associations: dict[str, list[str]] = {}
    for case_id, requirement_value in value.items():
        case_location = f"case_requirements[{case_id!r}]"
        if not case_id.strip():
            raise ContractError(
                "case requirement keys must be non-empty case IDs",
                stage="COVERAGE",
                evidence=[{"path": case_location, "field": "case_id"}],
            )
        if not isinstance(requirement_value, list):
            raise ContractError(
                "each case requirement association must be a JSON array",
                stage="COVERAGE",
                case_id=case_id,
                evidence=[{"path": case_location}],
            )
        if not requirement_value:
            raise ContractError(
                "each case requirement association must be a non-empty JSON array",
                stage="COVERAGE",
                case_id=case_id,
                evidence=[{"path": case_location}],
            )

        requirement_ids: list[str] = []
        seen: dict[str, int] = {}
        for index, requirement_id in enumerate(requirement_value):
            location = f"{case_location}[{index}]"
            if not isinstance(requirement_id, str) or not requirement_id.strip():
                raise ContractError(
                    "each case requirement ID must be a non-empty string",
                    stage="COVERAGE",
                    case_id=case_id,
                    evidence=[{"path": location}],
                )
            if requirement_id in seen:
                raise ContractError(
                    f"duplicate case requirement ID {requirement_id} for {case_id}",
                    stage="COVERAGE",
                    case_id=case_id,
                    evidence=[
                        {
                            "path": f"{case_location}[{seen[requirement_id]}]",
                            "requirement_id": requirement_id,
                        },
                        {
                            "path": location,
                            "requirement_id": requirement_id,
                        },
                    ],
                )
            seen[requirement_id] = index
            requirement_ids.append(requirement_id)
        associations[case_id] = requirement_ids
    return associations


def actual_covered_ids(document: dict[str, Any]) -> list[str]:
    covered: list[str] = []
    seen: set[str] = set()
    for case in document["test_cases"]:
        for requirement_id in case["requirement_ids"]:
            if requirement_id not in seen:
                seen.add(requirement_id)
                covered.append(requirement_id)
    return covered


def check_case_associations(
    document: dict[str, Any],
    case_requirements: dict[str, list[str]],
) -> None:
    case_locations = {
        case["id"]: (index, case)
        for index, case in enumerate(document["test_cases"])
    }
    problems: list[dict[str, Any]] = []
    for case_id, expected_ids in case_requirements.items():
        located = case_locations.get(case_id)
        if located is None:
            problems.append(
                {
                    "case_id": case_id,
                    "path": "test_cases[].id",
                    "fact": "case_missing",
                    "missing_ids": expected_ids,
                    "unexpected_ids": [],
                    "expected_requirement_ids": expected_ids,
                    "actual_requirement_ids": [],
                }
            )
            continue

        index, case = located
        actual_ids = case["requirement_ids"]
        expected_set = set(expected_ids)
        actual_set = set(actual_ids)
        missing_ids = sorted(expected_set - actual_set)
        unexpected_ids = sorted(actual_set - expected_set)
        if missing_ids or unexpected_ids:
            problems.append(
                {
                    "case_id": case_id,
                    "path": f"test_cases[{index}].requirement_ids",
                    "case_index": index,
                    "missing_ids": missing_ids,
                    "unexpected_ids": unexpected_ids,
                    "expected_requirement_ids": expected_ids,
                    "actual_requirement_ids": actual_ids,
                }
            )

    if not problems:
        return

    labels: list[str] = []
    for problem in problems:
        if problem.get("fact") == "case_missing":
            labels.append(f"{problem['case_id']} (case missing)")
        else:
            labels.append(
                f"{problem['case_id']} "
                f"(missing: {', '.join(problem['missing_ids']) or 'none'}; "
                f"unexpected: {', '.join(problem['unexpected_ids']) or 'none'})"
            )
    raise ContractError(
        "case requirement associations do not match the independent mapping: "
        + "; ".join(labels),
        stage="COVERAGE",
        case_id=problems[0]["case_id"] if len(problems) == 1 else None,
        evidence=problems,
        required_action=(
            "Block design handoff; reconcile each listed case's requirement_ids "
            "with the independent per-case mapping."
        ),
    )


def check_coverage(
    requirements_path: Path,
    input_path: Path,
    case_requirements_path: Path | None = None,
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
    case_requirements: dict[str, list[str]] | None = None
    if case_requirements_path is not None:
        case_requirements = load_case_requirements(case_requirements_path)
        check_case_associations(document, case_requirements)

    summary = {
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
    if case_requirements is not None:
        summary.update(
            {
                "case_requirements": str(case_requirements_path),
                "checked_case_count": len(case_requirements),
                "checked_case_ids": list(case_requirements),
            }
        )
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Verify that an independent JSON array of required requirement IDs "
            "is associated with actual test case requirement_ids."
        )
    )
    parser.add_argument("--requirements", required=True, type=Path)
    parser.add_argument(
        "--case-requirements",
        type=Path,
        help=(
            "Optional JSON object mapping case IDs to their complete "
            "requirement_ids arrays."
        ),
    )
    parser.add_argument("--input", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        summary = check_coverage(
            args.requirements,
            args.input,
            args.case_requirements,
        )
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
