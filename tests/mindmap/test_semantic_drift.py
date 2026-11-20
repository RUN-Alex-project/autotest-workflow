from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.mindmap.conftest import (
    MinimalInput,
    compare_semantics,
    duplicate_case_topic,
    mutate_case_priority,
    mutate_document_context,
    mutate_human_priority_only,
    read_mindmap,
    render_bundle,
)


pytestmark = pytest.mark.mindmap


def _rendered_xmind(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> Path:
    output_dir = tmp_path / "render"
    render_bundle(
        run_cli,
        minimal_input,
        output_dir,
        contract_helpers,
    )
    path = output_dir / "test_cases.xmind"
    assert path.is_file()
    return path


def test_human_and_machine_priority_conflict_fails_without_choosing_a_side(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    archive = _rendered_xmind(
        run_cli,
        minimal_input,
        tmp_path,
        contract_helpers,
    )
    mutate_human_priority_only(archive, "TC-MIND-001", "P2")
    output = tmp_path / "readback.yaml"
    result = run_cli(
        "read_mindmap.py",
        [
            "--input",
            str(archive),
            "--output",
            str(output),
            "--allow-draft",
        ],
    )
    payload = contract_helpers.assert_cli_error(
        result,
        3,
        "input_blocker",
    )
    contract_helpers.assert_error_mentions(payload, "TC-MIND-001")
    assert not output.exists()


def test_duplicate_case_id_in_native_xmind_is_contract_error(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    archive = _rendered_xmind(
        run_cli,
        minimal_input,
        tmp_path,
        contract_helpers,
    )
    duplicate_case_topic(archive, "TC-MIND-001")
    output = tmp_path / "readback.yaml"
    result = run_cli(
        "read_mindmap.py",
        [
            "--input",
            str(archive),
            "--output",
            str(output),
            "--allow-draft",
        ],
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(payload, "TC-MIND-001")
    assert not output.exists()


def test_priority_edit_reports_the_exact_semantic_path(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    archive = _rendered_xmind(
        run_cli,
        minimal_input,
        tmp_path,
        contract_helpers,
    )
    mutate_case_priority(archive, "TC-MIND-001", "P2")
    readback_path = tmp_path / "priority-readback.yaml"
    read_mindmap(
        run_cli,
        archive,
        readback_path,
        contract_helpers,
    )
    diff = compare_semantics(
        run_cli,
        minimal_input.design_path,
        readback_path,
        tmp_path / "priority-diff.json",
        contract_helpers,
        expected_exit=3,
    )
    assert diff["equal"] is False
    changed_case = next(
        case for case in diff["cases"] if case["case_id"] == "TC-MIND-001"
    )
    assert any(
        str(field["path"]).rstrip("/").split("/")[-1] == "priority"
        for field in changed_case["changed_fields"]
    )
    assert diff["summary"]["changed_cases"] >= 1


def test_context_edit_is_not_silently_treated_as_layout(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    archive = _rendered_xmind(
        run_cli,
        minimal_input,
        tmp_path,
        contract_helpers,
    )
    changed_context = mutate_document_context(archive)
    readback_path = tmp_path / "context-readback.yaml"
    read_mindmap(
        run_cli,
        archive,
        readback_path,
        contract_helpers,
    )
    readback = contract_helpers.load_yaml(readback_path)
    assert readback["open_items"] == changed_context["open_items"]
    assert readback["assumptions"] == changed_context["assumptions"]

    diff = compare_semantics(
        run_cli,
        minimal_input.design_path,
        readback_path,
        tmp_path / "context-diff.json",
        contract_helpers,
        expected_exit=3,
    )
    assert diff["equal"] is False
    assert diff["source"]["open_items"] != diff["candidate"]["open_items"]
    assert diff["source"]["assumptions"] != diff["candidate"]["assumptions"]


def test_machine_block_is_authoritative_only_when_human_notes_agree(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    archive = _rendered_xmind(
        run_cli,
        minimal_input,
        tmp_path,
        contract_helpers,
    )
    mutate_case_priority(archive, "TC-MIND-002", "P3")
    output = tmp_path / "agreed-readback.yaml"
    payload = read_mindmap(
        run_cli,
        archive,
        output,
        contract_helpers,
    )
    changed = next(
        case
        for case in contract_helpers.load_yaml(output)["cases"]
        if case["id"] == "TC-MIND-002"
    )
    assert changed["priority"] == "P3"
    assert changed["recovered_fields"] == []
    assert payload["status"] == "ok"
    assert json.loads(
        (tmp_path / "render" / "mindmap-render-manifest.json").read_text(
            encoding="utf-8"
        )
    )["document_status"] == "draft"
