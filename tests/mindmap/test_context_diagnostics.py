from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import pytest

from tests.mindmap.conftest import MinimalInput, projection_context


pytestmark = pytest.mark.mindmap


def _semantic_candidate(
    minimal_input: MinimalInput,
    cases: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        **copy.deepcopy(dict(projection_context(minimal_input.design))),
        "cases": copy.deepcopy(list(cases)),
    }


def _compare(
    run_cli: Callable[..., Any],
    contract_helpers: Any,
    source: Path,
    candidate: Path,
    output: Path,
    *,
    expected_exit: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    result = run_cli(
        "compare_case_semantics.py",
        [
            "--source",
            str(source),
            "--candidate",
            str(candidate),
            "--output",
            str(output),
            "--allow-draft",
        ],
    )
    if expected_exit == 0:
        payload = contract_helpers.assert_cli_json(result)
        assert result.returncode == 0, (
            f"unexpected comparator exit: stdout={result.stdout_text!r}; "
            f"stderr={result.stderr_text!r}"
        )
    else:
        payload = contract_helpers.assert_cli_error(
            result,
            expected_exit,
            "input_blocker",
        )
    assert output.is_file(), (
        f"semantic diff was not written: stdout={result.stdout_text!r}; "
        f"stderr={result.stderr_text!r}"
    )
    diff = json.loads(output.read_text(encoding="utf-8"))
    contract_helpers.get_schema_repository().validate(
        "semantic-diff-1.0.schema.json",
        diff,
    )
    return payload, diff


def _context_evidence(payload: Mapping[str, Any]) -> dict[str, Any]:
    records = [
        evidence
        for error in payload["errors"]
        for evidence in error.get("evidence", [])
        if isinstance(evidence, dict) and "context_equal" in evidence
    ]
    assert len(records) == 1, (
        f"expected exactly one contextual drift evidence record, got {records!r}"
    )
    return records[0]


def _context_error(diff: Mapping[str, Any]) -> dict[str, Any]:
    records = [
        error
        for error in diff["errors"]
        if error.get("type") == "document_context_drift"
    ]
    assert len(records) == 1, (
        f"expected exactly one context drift record, got {diff['errors']!r}"
    )
    return records[0]


def _case_result(
    diff: Mapping[str, Any],
    case_id: str,
) -> dict[str, Any]:
    records = [
        record for record in diff["cases"] if record["case_id"] == case_id
    ]
    assert len(records) == 1, (
        f"expected one diff record for {case_id!r}, got {records!r}"
    )
    return records[0]


def _mutate_case(
    cases: list[dict[str, Any]],
    mutation: str,
) -> tuple[list[dict[str, Any]], str, str, str | None, str]:
    changed = copy.deepcopy(cases)
    if mutation == "actions":
        case_id = str(changed[0]["id"])
        changed[0]["actions"][0] = (
            str(changed[0]["actions"][0]) + " with a changed action"
        )
        return (
            changed,
            case_id,
            "changed",
            "actions[0]",
            "changed_cases",
        )
    if mutation == "criteria":
        case_id = str(changed[0]["id"])
        changed[0]["success_criteria"][0] = (
            str(changed[0]["success_criteria"][0]) + " with changed criteria"
        )
        return (
            changed,
            case_id,
            "changed",
            "success_criteria[0]",
            "changed_cases",
        )
    if mutation == "added":
        added = copy.deepcopy(changed[0])
        added["id"] = "TC-MIND-004"
        added["requirement_ids"] = ["SR-MIND-004"]
        added["input_order"] = max(
            int(case.get("input_order", 0)) for case in changed
        ) + 1
        changed.append(added)
        return (
            changed,
            str(added["id"]),
            "added",
            None,
            "missing_in_source",
        )
    if mutation == "removed":
        removed = changed.pop(0)
        return (
            changed,
            str(removed["id"]),
            "removed",
            None,
            "missing_in_candidate",
        )
    raise AssertionError(f"unknown mutation: {mutation}")


@pytest.mark.parametrize(
    ("mutation", "expected_status", "expected_path", "summary_key"),
    [
        pytest.param(
            "actions",
            "changed",
            "actions[0]",
            "changed_cases",
            id="actions-only",
        ),
        pytest.param(
            "criteria",
            "changed",
            "success_criteria[0]",
            "changed_cases",
            id="criteria-only",
        ),
        pytest.param(
            "added",
            "added",
            None,
            "missing_in_source",
            id="case-added",
        ),
        pytest.param(
            "removed",
            "removed",
            None,
            "missing_in_candidate",
            id="case-removed",
        ),
    ],
)
def test_case_only_drift_preserves_context_equality_and_reports_exact_ids(
    mutation: str,
    expected_status: str,
    expected_path: str | None,
    summary_key: str,
    run_cli: Callable[..., Any],
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    cases, case_id, status, changed_path, _unused_summary_key = _mutate_case(
        copy.deepcopy(list(minimal_input.design["test_cases"])),
        mutation,
    )
    assert status == expected_status
    assert _unused_summary_key == summary_key

    candidate_path = tmp_path / f"{mutation}-candidate.yaml"
    contract_helpers.write_yaml(
        candidate_path,
        _semantic_candidate(minimal_input, cases),
    )
    payload, diff = _compare(
        run_cli,
        contract_helpers,
        minimal_input.design_path,
        candidate_path,
        tmp_path / f"{mutation}-diff.json",
        expected_exit=3,
    )

    evidence = _context_evidence(payload)
    assert evidence["context_equal"] is True
    assert evidence["case_ids"] == [case_id]
    assert evidence["summary"] == diff["summary"]
    assert diff["equal"] is False
    assert diff["errors"] == []
    assert diff["summary"][summary_key] == 1
    assert diff["summary"]["changed_cases"] == (
        1 if expected_status == "changed" else 0
    )

    case_result = _case_result(diff, case_id)
    assert case_result["status"] == expected_status
    if changed_path is not None:
        assert [
            field["path"] for field in case_result["changed_fields"]
        ] == [changed_path]
    else:
        assert case_result["changed_fields"] == []


def test_context_only_drift_is_explicit_and_leaves_all_cases_unchanged(
    run_cli: Callable[..., Any],
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    cases = copy.deepcopy(list(minimal_input.design["test_cases"]))
    candidate = _semantic_candidate(minimal_input, cases)
    candidate["assumptions"] = ["Context changed by an independent reviewer"]
    candidate["open_items"] = ["Resolve the changed context before routing"]
    candidate_path = tmp_path / "context-only-candidate.yaml"
    contract_helpers.write_yaml(candidate_path, candidate)

    payload, diff = _compare(
        run_cli,
        contract_helpers,
        minimal_input.design_path,
        candidate_path,
        tmp_path / "context-only-diff.json",
        expected_exit=3,
    )

    evidence = _context_evidence(payload)
    assert evidence["context_equal"] is False
    assert evidence["case_ids"] == []
    assert diff["equal"] is False
    assert diff["summary"] == {
        "source_cases": len(cases),
        "candidate_cases": len(cases),
        "missing_in_source": 0,
        "missing_in_candidate": 0,
        "changed_cases": 0,
        "added_fields": 0,
        "removed_fields": 0,
    }
    assert {case["status"] for case in diff["cases"]} == {"unchanged"}

    context_error = _context_error(diff)
    changed_paths = {
        field["path"] for field in context_error["changed_fields"]
    }
    assert {"assumptions[0]", "open_items[0]"} <= changed_paths
    assert context_error["added_fields"] == []
    assert context_error["removed_fields"] == []


def test_context_and_case_drift_are_both_reported(
    run_cli: Callable[..., Any],
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    cases = copy.deepcopy(list(minimal_input.design["test_cases"]))
    case_id = str(cases[0]["id"])
    cases[0]["success_criteria"][0] = (
        str(cases[0]["success_criteria"][0]) + " after context drift"
    )
    candidate = _semantic_candidate(minimal_input, cases)
    candidate["assumptions"] = ["Context and case changed together"]
    candidate_path = tmp_path / "context-and-case-candidate.yaml"
    contract_helpers.write_yaml(candidate_path, candidate)

    payload, diff = _compare(
        run_cli,
        contract_helpers,
        minimal_input.design_path,
        candidate_path,
        tmp_path / "context-and-case-diff.json",
        expected_exit=3,
    )

    evidence = _context_evidence(payload)
    assert evidence["context_equal"] is False
    assert evidence["case_ids"] == [case_id]
    assert diff["summary"]["changed_cases"] == 1
    assert _case_result(diff, case_id)["status"] == "changed"
    context_error = _context_error(diff)
    assert [
        field["path"] for field in context_error["changed_fields"]
    ] == ["assumptions[0]"]


def test_context_normalization_uses_existing_nfc_lf_and_trailing_space_rules(
    run_cli: Callable[..., Any],
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    normalized_source = copy.deepcopy(dict(minimal_input.source))
    normalized_design = copy.deepcopy(dict(minimal_input.design))
    source_assumptions = ["Cafe\u0301\r\nnext   "]
    source_open_items = ["Tail\rline\t"]
    for document in (normalized_source, normalized_design):
        document["assumptions"] = copy.deepcopy(source_assumptions)
        document["open_items"] = copy.deepcopy(source_open_items)
    normalized_design["artifacts"][0]["assumptions"] = copy.deepcopy(
        source_assumptions
    )
    normalized_design["artifacts"][0]["open_items"] = copy.deepcopy(
        source_open_items
    )
    contract_helpers.write_yaml(minimal_input.source_path, normalized_source)
    contract_helpers.write_yaml(minimal_input.design_path, normalized_design)
    contract_helpers.sync_design_source_hashes(
        minimal_input.design_path,
        minimal_input.source_path,
    )

    synchronized_design = contract_helpers.load_yaml(minimal_input.design_path)
    candidate = _semantic_candidate(
        MinimalInput(
            design_path=minimal_input.design_path,
            source_path=minimal_input.source_path,
            design=synchronized_design,
            source=normalized_source,
        ),
        normalized_source["test_cases"],
    )
    candidate["assumptions"] = ["Caf\u00e9\nnext"]
    candidate["open_items"] = ["Tail\nline"]
    candidate_path = tmp_path / "normalized-context-candidate.yaml"
    contract_helpers.write_yaml(candidate_path, candidate)

    payload, diff = _compare(
        run_cli,
        contract_helpers,
        minimal_input.design_path,
        candidate_path,
        tmp_path / "normalized-context-diff.json",
        expected_exit=0,
    )

    assert payload["status"] == "ok"
    assert diff["equal"] is True
    assert diff["errors"] == []
    assert {case["status"] for case in diff["cases"]} == {"unchanged"}
    assert diff["source"]["assumptions"] != diff["candidate"]["assumptions"]
    assert diff["source"]["open_items"] != diff["candidate"]["open_items"]
