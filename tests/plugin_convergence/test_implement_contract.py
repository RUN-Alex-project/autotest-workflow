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
