"""Case semantic normalization and deterministic comparisons."""

from __future__ import annotations

from copy import deepcopy
from typing import Any
import unicodedata

from autotest_workflow.io.hashes import semantic_sha256

SEMANTIC_FIELDS = (
    "id",
    "requirement_ids",
    "title",
    "module",
    "layer",
    "priority",
    "target_object",
    "preconditions",
    "actions",
    "success_criteria",
    "test_data",
    "cleanup",
    "dimensions",
    "automation_status",
    "automation_blockers",
    "assumptions",
    "traceability_exclusion_reason",
)


def normalize_case_semantics(case: dict[str, Any]) -> dict[str, Any]:
    return {
        field: normalize_semantic_value(case[field], field)
        for field in SEMANTIC_FIELDS
        if field in case and case[field] is not None
    }


def normalize_semantic_value(value: Any, field: str | None = None) -> Any:
    if isinstance(value, str):
        return unicodedata.normalize(
            "NFC",
            value.replace("\r\n", "\n").replace("\r", "\n"),
        ).rstrip()
    if isinstance(value, list):
        items = [normalize_semantic_value(item) for item in value]
        if field in {"requirement_ids", "dimensions"}:
            return sorted(items, key=lambda item: str(item).casefold())
        return items
    if isinstance(value, dict):
        return {
            key: normalize_semantic_value(child, key)
            for key, child in value.items()
            if child is not None
        }
    return value


def normalize_cases(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = [normalize_case_semantics(case) for case in cases]
    return sorted(
        normalized,
        key=lambda case: (
            str(case.get("id", "")),
            int(case.get("input_order", 0) or 0),
        ),
    )


def cases_semantic_sha256(cases: list[dict[str, Any]]) -> str:
    return semantic_sha256(normalize_cases(cases))


def first_case_difference(
    source_cases: list[dict[str, Any]],
    candidate_cases: list[dict[str, Any]],
) -> tuple[str, int | None]:
    source_by_id = {
        str(case.get("id")): normalize_case_semantics(case)
        for case in source_cases
        if isinstance(case, dict) and case.get("id") is not None
    }
    candidate_by_id = {
        str(case.get("id")): normalize_case_semantics(case)
        for case in candidate_cases
        if isinstance(case, dict) and case.get("id") is not None
    }
    for index, candidate in enumerate(candidate_cases):
        if not isinstance(candidate, dict):
            return "", index
        case_id = str(candidate.get("id"))
        source = source_by_id.get(case_id)
        normalized = candidate_by_id.get(case_id)
        if source is None:
            return "", index
        if source != normalized:
            for field in SEMANTIC_FIELDS:
                if source.get(field) != normalized.get(field):
                    return field, index
            return "", index
    return "", None
