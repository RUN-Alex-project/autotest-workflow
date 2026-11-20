from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tests.mindmap.conftest import (
    MinimalInput,
    assert_projection_context,
    compare_semantics,
    expected_case_order,
    mutate_layout_only,
    read_mindmap,
    render_bundle,
)


pytestmark = pytest.mark.mindmap


@pytest.mark.parametrize(
    ("artifact", "format_name", "required_members"),
    [
        pytest.param(
            "test_cases.xmind",
            "zen",
            {"content.json", "metadata.json", "manifest.json"},
            id="zen",
        ),
        pytest.param(
            "test_cases-legacy.xmind",
            "legacy",
            {"content.xml", "meta.xml", "META-INF/manifest.xml"},
            id="legacy",
        ),
    ],
)
def test_roundtrip_preserves_each_machine_field_for_zen_and_legacy(
    artifact: str,
    format_name: str,
    required_members: set[str],
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output_dir = tmp_path / "render"
    render_bundle(
        run_cli,
        minimal_input,
        output_dir,
        contract_helpers,
    )
    archive_path = output_dir / artifact
    assert archive_path.is_file()
    assert zipfile.is_zipfile(archive_path)
    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
    assert required_members <= names

    readback_path = tmp_path / f"{format_name}-readback.yaml"
    read_mindmap(
        run_cli,
        archive_path,
        readback_path,
        contract_helpers,
    )
    readback = contract_helpers.load_yaml(readback_path)
    assert readback["schema_version"] == "1.0"
    assert readback["source"]["format"] == format_name
    assert readback["source"]["sha256"] == contract_helpers.sha256_file(
        archive_path
    )
    assert_projection_context(readback, minimal_input.design)

    source_cases = minimal_input.design["test_cases"]
    expected_order = expected_case_order(source_cases)
    assert [case["id"] for case in readback["cases"]] == expected_order
    readback_by_id = {case["id"]: case for case in readback["cases"]}
    for expected in source_cases:
        actual = readback_by_id[expected["id"]]
        for field in (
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
            "routing",
            "automation_status",
            "required_verification_level",
            "automation_blockers",
            "assumptions",
            "input_order",
        ):
            assert actual[field] == expected[field], (
                f"{format_name} changed {expected['id']}.{field}"
            )
        assert actual["recovered_fields"] == []

    diff = compare_semantics(
        run_cli,
        minimal_input.design_path,
        readback_path,
        tmp_path / f"{format_name}-diff.json",
        contract_helpers,
        expected_exit=0,
    )
    assert diff["equal"] is True
    assert diff["summary"]["changed_cases"] == 0
    assert diff["summary"]["missing_in_source"] == 0
    assert diff["summary"]["missing_in_candidate"] == 0


def test_layout_and_theme_edits_do_not_change_case_semantics(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output_dir = tmp_path / "render"
    render_bundle(
        run_cli,
        minimal_input,
        output_dir,
        contract_helpers,
    )
    archive_path = output_dir / "test_cases.xmind"
    mutate_layout_only(archive_path)
    readback_path = tmp_path / "layout-readback.yaml"
    read_mindmap(
        run_cli,
        archive_path,
        readback_path,
        contract_helpers,
    )
    diff = compare_semantics(
        run_cli,
        minimal_input.design_path,
        readback_path,
        tmp_path / "layout-diff.json",
        contract_helpers,
        expected_exit=0,
    )
    assert diff["equal"] is True
    assert json.loads(
        (output_dir / "mindmap-render-manifest.json").read_text(encoding="utf-8")
    )["semantic_case_count"] == len(minimal_input.design["test_cases"])
