from __future__ import annotations

import json
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RELEASE_ROOT = PROJECT_ROOT / "release"
SKILL_ROOT = (
    RELEASE_ROOT
    / "plugins"
    / "autotest-workflow"
    / "skills"
    / "autotest-workflow"
)
EXPECTED = PROJECT_ROOT / "tests" / "plugin_convergence" / "expected" / "h264"


def test_h264_expected_contract_keeps_stale_output_and_single_node() -> None:
    document = yaml.safe_load(
        (EXPECTED / "test_cases.yaml").read_text(encoding="utf-8")
    )
    assert len(document["test_cases"]) == 1
    case = document["test_cases"][0]
    assert case["id"] == "TC_GUI_043"
    assert set(case["requirement_ids"]) == {
        "HiAIoT_SolutionV100R001C00_SR_008",
        "SR008_AR003",
    }
    assert case["target_object"]["identifier"] == "sample_tinyh264_dec"
    assert case["test_data"]["node_id"] == (
        "cases_pytest/test_h264_decode.py::"
        "TestH264DecodeSample1::test_01_baseline_decode_ok"
    )
    assert case["timeout_seconds"] == 60
    assert any(
        "执行前确认 out_043.yuv 不存在" in item
        for item in case["success_criteria"]
    )
    assert case["required_verification_level"] == "L3"


def test_expected_semantic_artifact_carries_the_same_business_fields() -> None:
    semantic = json.loads(
        (EXPECTED / "semantic.json").read_text(encoding="utf-8")
    )
    assert semantic["document_status"] == "draft"
    assert semantic["case_count"] == 1
    case = semantic["cases"][0]
    assert case["id"] == "TC_GUI_043"
    assert case["requirement_ids"] == [
        "HiAIoT_SolutionV100R001C00_SR_008",
        "SR008_AR003",
    ]
    assert "T043_EXIT:0" in "\n".join(case["success_criteria"])
    assert "T043_YUV:OK" in "\n".join(case["success_criteria"])
    assert "NOT_RUN" in "\n".join(case["execution_boundaries"])


def test_implement_skill_requires_live_repo_and_preserves_single_node() -> None:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    required = (
        "git rev-parse HEAD",
        "git status",
        "pytest.ini",
        "conftest.py",
        "collect-only",
        "test_cases.yaml",
        "test_cases.xmind",
        "同一用例 ID 只保留一个可收集节点",
        "NOT_RUN",
    )
    for token in required:
        assert token in text, token
    assert "resume" in text
    assert "真实设备" in text


def test_workflow_contract_separates_design_and_implement() -> None:
    text = (SKILL_ROOT / "references" / "workflow-contract.md").read_text(
        encoding="utf-8"
    )
    for token in (
        "design",
        "implement",
        "test_cases.yaml",
        "TC_GUI_043",
        "SR008_AR003",
        "NOT_RUN",
        "不实现 `resume`",
        "不得静默修正",
    ):
        assert token in text, token


def test_implement_route_uses_only_case_and_pytest_references() -> None:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    implement_section = text.split("## implement", 1)[1]
    assert "references/workflow-contract.md" in implement_section
    assert "references/case/repo-conventions.md" in implement_section
    assert "references/case/case-intake.md" in implement_section
    assert "references/case/pytest-template.md" in implement_section
    assert "references/strategy/" not in implement_section
    assert "references/solution/" not in implement_section


def test_pytest_reference_keeps_repo_drift_and_device_boundaries() -> None:
    text = (
        SKILL_ROOT / "references" / "case" / "pytest-template.md"
    ).read_text(encoding="utf-8")
    assert "每次" in text
    assert "pytest.ini" in text
    assert "conftest.py" in text
    assert "serial_test" in text
    assert "device_reset" in text


def test_implement_selects_single_by_default_and_requires_explicit_batch_scope() -> None:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")

    for token in (
        "exactly one case in the handoff is the default selection",
        "more than one case requires explicit case IDs from the caller",
        "do not infer selection from a case title, order, priority, or filesystem",
        "unknown, missing, duplicated",
        "Unselected cases remain in the handoff",
        "does not block a selected case",
    ):
        assert token in text, token


def test_implement_plan_records_selection_and_repository_preflight() -> None:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")

    for token in (
        "input path(s)",
        "selected case ID and actual pytest node",
        "git rev-parse HEAD",
        "git status --porcelain",
        "fixture, helper, and configuration dependencies",
        "shared-node ownership and impact",
        "case ID and original field path",
        "implementation criterion or node availability",
    ):
        assert token in text, token


def test_implement_pre_edit_outcomes_preserve_zero_diff_boundaries() -> None:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")

    for token in (
        "READY_TO_EDIT",
        "ALREADY_SATISFIED",
        "BLOCKED",
        "target diff must be empty",
        "`CODE_GAP` rows may produce a source patch",
        "`PLAN_REPORT` rows",
    ):
        assert token in text, token


def test_shared_node_mapping_is_blocked_when_impact_is_ambiguous() -> None:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")

    for token in (
        "two different case IDs resolve to the same",
        "criteria differ",
        "unselected owner is not explicit",
        "return `BLOCKED` before editing",
        "required behavior is identical",
        "every case using that node is selected",
    ):
        assert token in text, token


def test_selection_contract_adds_no_schema_or_second_execution_path() -> None:
    implement = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    workflow = (
        SKILL_ROOT / "references" / "workflow-contract.md"
    ).read_text(encoding="utf-8")
    handoff = (
        SKILL_ROOT / "references" / "case" / "handoff-contract.md"
    ).read_text(encoding="utf-8")

    assert "not a new YAML/Zen field, CLI flag, schema, action, or executor" in implement
    assert "not a new handoff field or CLI" in workflow
    assert "do not\nadd a selector field to YAML, Zen, or another schema" in handoff
    assert "Do not add a new\nreport schema" in handoff


def test_implement_case_local_change_rejects_config_and_shared_expansion() -> None:
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    workflow = (
        SKILL_ROOT / "references" / "workflow-contract.md"
    ).read_text(encoding="utf-8")
    handoff = (
        SKILL_ROOT / "references" / "case" / "handoff-contract.md"
    ).read_text(encoding="utf-8")
    intake = (
        SKILL_ROOT / "references" / "case" / "case-intake.md"
    ).read_text(encoding="utf-8")
    pytest_reference = (
        SKILL_ROOT / "references" / "case" / "pytest-template.md"
    ).read_text(encoding="utf-8")

    canonical_evidence = (
        "Existing case-specific filenames, paths, markers, and other literals "
        "in the selected node are existing implementation evidence."
    )
    for text in (skill, workflow, handoff):
        flat = " ".join(text.split())
        assert canonical_evidence in flat

    flat_skill = " ".join(skill.split())
    for token in (
        "A case-local `CODE_GAP` must stay inside the selected pytest method body.",
        "Lack of a dedicated configuration key does not turn an existing "
        "case-specific literal into `CODE_GAP`.",
        "Reject preflight items whose only justification is configuration "
        "extraction, generic abstraction, shared refactoring, or unrelated "
        "consistency work.",
    ):
        assert token in flat_skill, token

    assert "不得仅因“可配置化”或“通用化”新增 config key" in intake
    assert "不得仅因配置化新增键或 fixture 必填字段" in pytest_reference
