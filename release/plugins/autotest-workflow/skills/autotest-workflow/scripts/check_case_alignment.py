#!/usr/bin/env python3
"""Check ID and field alignment between case YAML and Zen XMind."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from case_documents import load_case_document
from errors import ContractError, PluginError, emit_error
from read_cases import recover_semantic


def _diff_value(
    source: Any,
    candidate: Any,
    *,
    relative_path: str,
) -> list[str]:
    if type(source) is not type(candidate):
        return [relative_path]
    if isinstance(source, dict):
        differences: list[str] = []
        for key in sorted(set(source) | set(candidate)):
            child = f"{relative_path}.{key}" if relative_path else key
            if key not in source or key not in candidate:
                differences.append(child)
            else:
                differences.extend(
                    _diff_value(source[key], candidate[key], relative_path=child)
                )
        return differences
    if isinstance(source, list):
        differences = []
        if len(source) != len(candidate):
            differences.append(f"{relative_path}.length")
        for index, (left, right) in enumerate(zip(source, candidate)):
            differences.extend(
                _diff_value(
                    left,
                    right,
                    relative_path=f"{relative_path}[{index}]",
                )
            )
        return differences
    return [] if source == candidate else [relative_path]


def align_documents(
    source_document: dict[str, Any],
    recovered: dict[str, Any],
) -> dict[str, Any]:
    context_differences: list[tuple[str, str, str]] = []
    for field in (
        "schema_version",
        "document_status",
        "project",
        "assumptions",
        "open_items",
    ):
        for difference in _diff_value(
            source_document.get(field),
            recovered.get(field),
            relative_path=field,
        ):
            context_differences.append((difference, difference, difference))

    source_cases = source_document["test_cases"]
    candidate_cases = recovered["cases"]
    source_by_id = {case["id"]: (index, case) for index, case in enumerate(source_cases)}
    candidate_by_id = {
        case["id"]: (index, case) for index, case in enumerate(candidate_cases)
    }
    missing_in_zen = sorted(set(source_by_id) - set(candidate_by_id))
    missing_in_yaml = sorted(set(candidate_by_id) - set(source_by_id))
    if missing_in_zen or missing_in_yaml:
        evidence: list[dict[str, Any]] = []
        evidence.extend(
            {"path": f"test_cases[{source_by_id[case_id][0]}].id", "case_id": case_id}
            for case_id in missing_in_zen
        )
        evidence.extend(
            {"path": f"zen.cases[{candidate_by_id[case_id][0]}].id", "case_id": case_id}
            for case_id in missing_in_yaml
        )
        raise ContractError(
            "case IDs are not one-to-one between YAML and Zen",
            stage="ALIGN",
            evidence=evidence,
        )

    differences: list[dict[str, Any]] = []
    for case_id, (source_index, source_case) in source_by_id.items():
        candidate_index, candidate_case = candidate_by_id[case_id]
        for relative in _diff_value(
            source_case,
            candidate_case,
            relative_path="",
        ):
            differences.append(
                {
                    "case_id": case_id,
                    "field": relative,
                    "yaml_path": f"test_cases[{source_index}].{relative}",
                    "zen_path": f"zen.cases[{candidate_index}].{relative}",
                }
            )
    if context_differences:
        differences.extend(
            {
                "case_id": None,
                "field": field,
                "yaml_path": yaml_path,
                "zen_path": zen_path,
            }
            for field, yaml_path, zen_path in context_differences
        )
    if differences:
        first = differences[0]
        case_label = f" for {first['case_id']}" if first["case_id"] else ""
        raise ContractError(
            f"YAML and Zen differ{case_label} at {first['field']}",
            stage="ALIGN",
            case_id=first["case_id"],
            evidence=[
                {"path": item["yaml_path"], **item}
                for item in differences
            ],
            required_action="Correct the named field in one source; do not silently normalize it",
        )
    return {
        "status": "ok",
        "equal": True,
        "case_count": len(source_cases),
        "case_ids": [case["id"] for case in source_cases],
        "source_sha256": recovered["source"]["sha256"],
        "conflicts": [],
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare case YAML and Zen XMind by case ID and field."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--xmind", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        source = load_case_document(args.input)
        recovered = recover_semantic(args.xmind)
        summary = align_documents(source, recovered)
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
                stage="ALIGN",
            )
        )


if __name__ == "__main__":
    sys.exit(main())
