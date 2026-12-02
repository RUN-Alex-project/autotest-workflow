from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = (
    PROJECT_ROOT
    / "release"
    / "plugins"
    / "autotest-workflow"
    / "skills"
    / "autotest-workflow"
    / "scripts"
)
EXPECTED = (
    PROJECT_ROOT
    / "tests"
    / "plugin_convergence"
    / "expected"
    / "h264"
    / "test_cases.yaml"
)
CASE_ASSOCIATION = (
    PROJECT_ROOT
    / "tests"
    / "plugin_convergence"
    / "expected"
    / "case-association"
)
CASE_ASSOCIATION_BASELINE = CASE_ASSOCIATION / "requirements.json"
CASE_ASSOCIATION_INPUT = CASE_ASSOCIATION / "test_cases.yaml"
CASE_ASSOCIATION_BY_CASE = CASE_ASSOCIATION / "case-requirements.json"

IR = "IR20260323001595"
SR = "HiAIoT_SolutionV100R001C00_SR_008"
AR003 = "SR008_AR003"
AR001 = "SR008_AR001"


def _run(
    script: str,
    args: list[str],
    *,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / script), *args],
        cwd=cwd,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def _load_yaml(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _write_yaml(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        yaml.safe_dump(value, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _coverage(
    baseline: Path,
    cases: Path,
    *,
    cwd: Path,
    case_requirements: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    args = ["--requirements", str(baseline), "--input", str(cases)]
    if case_requirements is not None:
        args.extend(["--case-requirements", str(case_requirements)])
    return _run(
        "check_requirement_coverage.py",
        args,
        cwd=cwd,
    )


def _error(
    result: subprocess.CompletedProcess[str],
) -> dict[str, Any]:
    assert result.stderr.strip()
    return json.loads(result.stderr)["error"]


def test_complete_requirement_baseline_passes_for_first_version_case(
    tmp_path: Path,
) -> None:
    source = copy.deepcopy(_load_yaml(EXPECTED))
    source["test_cases"][0]["requirement_ids"] = [IR, SR, AR003]
    cases = tmp_path / "test_cases.yaml"
    baseline = tmp_path / "requirements.json"
    _write_yaml(cases, source)
    _write_json(baseline, [IR, SR, AR003])

    result = _coverage(baseline, cases, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["status"] == "ok"
    assert summary["required_ids"] == [IR, SR, AR003]
    assert summary["covered_ids"] == [IR, SR, AR003]
    assert summary["missing_ids"] == []


def test_missing_requirement_fails_while_yaml_zen_alignment_stays_equal(
    tmp_path: Path,
) -> None:
    source = _load_yaml(EXPECTED)
    source["test_cases"][0]["requirement_ids"] = [SR]
    cases = tmp_path / "test_cases.yaml"
    baseline = tmp_path / "requirements.json"
    xmind = tmp_path / "test_cases.xmind"
    _write_yaml(cases, source)
    _write_json(baseline, [SR, AR003])

    coverage = _coverage(baseline, cases, cwd=tmp_path)

    assert coverage.returncode != 0
    error = _error(coverage)
    assert AR003 in error["message"]
    assert error["evidence"][0]["path"] == "test_cases[].requirement_ids"
    assert "block design handoff" in error["required_action"].lower()

    rendered = _run(
        "render_cases.py",
        ["--input", str(cases), "--output", str(xmind)],
        cwd=tmp_path,
    )
    assert rendered.returncode == 0, rendered.stderr
    aligned = _run(
        "check_case_alignment.py",
        ["--input", str(cases), "--xmind", str(xmind)],
        cwd=tmp_path,
    )
    assert aligned.returncode == 0, aligned.stderr
    assert json.loads(aligned.stdout)["equal"] is True


def test_second_pilot_baseline_checks_complete_case_document(
    tmp_path: Path,
) -> None:
    source = copy.deepcopy(_load_yaml(EXPECTED))
    source["project"]["name"] = "SPC003B010 H.264 resource requirement"
    source["project"]["requirement_baseline"] = (
        f"{IR} / {SR} / {AR001} / SPC003B010 5.30 Beta"
    )
    source["test_cases"][0]["id"] = "TC_H264_RESOURCE"
    source["test_cases"][0]["requirement_ids"] = [IR, SR, AR001]
    cases = tmp_path / "test_cases.yaml"
    baseline = tmp_path / "requirements.json"
    _write_yaml(cases, source)
    _write_json(baseline, [IR, SR, AR001])

    result = _coverage(baseline, cases, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["covered_ids"] == [IR, SR, AR001]
    assert summary["missing_ids"] == []


def test_requirement_can_be_covered_by_any_actual_case(
    tmp_path: Path,
) -> None:
    source = copy.deepcopy(_load_yaml(EXPECTED))
    first = source["test_cases"][0]
    first["requirement_ids"] = [SR]
    second = copy.deepcopy(first)
    second["id"] = "TC_GUI_044"
    second["requirement_ids"] = [AR003]
    source["test_cases"].append(second)
    cases = tmp_path / "test_cases.yaml"
    baseline = tmp_path / "requirements.json"
    _write_yaml(cases, source)
    _write_json(baseline, [SR, AR003])

    result = _coverage(baseline, cases, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["covered_ids"] == [SR, AR003]
    assert summary["missing_ids"] == []


@pytest.mark.parametrize(
    ("content", "expected_fragment"),
    [
        ("[]\n", "non-empty JSON array"),
        ("{\"id\": \"SR-1\"}\n", "JSON array"),
        ("[\n", "invalid requirements JSON"),
    ],
)
def test_invalid_or_empty_requirement_baseline_fails_clearly(
    tmp_path: Path,
    content: str,
    expected_fragment: str,
) -> None:
    baseline = tmp_path / "requirements.json"
    baseline.write_text(content, encoding="utf-8")

    result = _coverage(baseline, EXPECTED, cwd=tmp_path)

    assert result.returncode != 0
    assert expected_fragment in _error(result)["message"]


def test_missing_requirement_ids_field_fails_at_case_path(
    tmp_path: Path,
) -> None:
    source = _load_yaml(EXPECTED)
    del source["test_cases"][0]["requirement_ids"]
    cases = tmp_path / "test_cases.yaml"
    baseline = tmp_path / "requirements.json"
    _write_yaml(cases, source)
    _write_json(baseline, [SR, AR003])

    result = _coverage(baseline, cases, cwd=tmp_path)

    assert result.returncode != 0
    error = _error(result)
    assert error["evidence"][0]["path"] == "test_cases[0].requirement_ids"


def test_case_requirement_mapping_passes_with_complete_parent_chains(
    tmp_path: Path,
) -> None:
    result = _coverage(
        CASE_ASSOCIATION_BASELINE,
        CASE_ASSOCIATION_INPUT,
        cwd=tmp_path,
        case_requirements=CASE_ASSOCIATION_BY_CASE,
    )

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["status"] == "ok"
    assert summary["checked_case_count"] == 2
    assert summary["checked_case_ids"] == ["TC_GUI_043", "TC_GUI_045"]


def test_swapped_ars_fail_case_check_while_global_and_alignment_pass(
    tmp_path: Path,
) -> None:
    source = copy.deepcopy(_load_yaml(CASE_ASSOCIATION_INPUT))
    source["test_cases"][0]["requirement_ids"] = [IR, SR, AR001]
    source["test_cases"][1]["requirement_ids"] = [IR, SR, AR003]
    cases = tmp_path / "test_cases.yaml"
    xmind = tmp_path / "test_cases.xmind"
    _write_yaml(cases, source)

    global_coverage = _coverage(
        CASE_ASSOCIATION_BASELINE,
        cases,
        cwd=tmp_path,
    )
    assert global_coverage.returncode == 0, global_coverage.stderr

    rendered = _run(
        "render_cases.py",
        ["--input", str(cases), "--output", str(xmind)],
        cwd=tmp_path,
    )
    assert rendered.returncode == 0, rendered.stderr
    aligned = _run(
        "check_case_alignment.py",
        ["--input", str(cases), "--xmind", str(xmind)],
        cwd=tmp_path,
    )
    assert aligned.returncode == 0, aligned.stderr
    assert json.loads(aligned.stdout)["equal"] is True

    case_coverage = _coverage(
        CASE_ASSOCIATION_BASELINE,
        cases,
        cwd=tmp_path,
        case_requirements=CASE_ASSOCIATION_BY_CASE,
    )
    assert case_coverage.returncode == 2
    error = _error(case_coverage)
    assert "TC_GUI_043" in error["message"]
    assert "TC_GUI_045" in error["message"]
    assert "block design handoff" in error["required_action"].lower()
    evidence = {
        item["case_id"]: item
        for item in error["evidence"]
    }
    assert set(evidence) == {"TC_GUI_043", "TC_GUI_045"}
    assert evidence["TC_GUI_043"]["path"] == (
        "test_cases[0].requirement_ids"
    )
    assert evidence["TC_GUI_043"]["missing_ids"] == [AR003]
    assert evidence["TC_GUI_043"]["unexpected_ids"] == [AR001]
    assert evidence["TC_GUI_045"]["path"] == (
        "test_cases[1].requirement_ids"
    )
    assert evidence["TC_GUI_045"]["missing_ids"] == [AR001]
    assert evidence["TC_GUI_045"]["unexpected_ids"] == [AR003]


def test_missing_case_from_case_requirement_mapping_fails_clearly(
    tmp_path: Path,
) -> None:
    source = copy.deepcopy(_load_yaml(CASE_ASSOCIATION_INPUT))
    source["test_cases"] = source["test_cases"][:1]
    cases = tmp_path / "test_cases.yaml"
    baseline = tmp_path / "requirements.json"
    _write_yaml(cases, source)
    _write_json(baseline, [IR, SR, AR003])

    result = _coverage(
        baseline,
        cases,
        cwd=tmp_path,
        case_requirements=CASE_ASSOCIATION_BY_CASE,
    )

    assert result.returncode == 2
    error = _error(result)
    assert "TC_GUI_045" in error["message"]
    assert "case missing" in error["message"]
    evidence = error["evidence"][0]
    assert evidence["case_id"] == "TC_GUI_045"
    assert evidence["fact"] == "case_missing"
    assert evidence["path"] == "test_cases[].id"
    assert evidence["missing_ids"] == [IR, SR, AR001]


def test_legacy_cli_without_case_requirements_remains_compatible(
    tmp_path: Path,
) -> None:
    result = _coverage(
        CASE_ASSOCIATION_BASELINE,
        CASE_ASSOCIATION_INPUT,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["status"] == "ok"
    assert "case_requirements" not in summary
    assert "checked_case_ids" not in summary


def test_cases_not_listed_in_mapping_are_not_checked(
    tmp_path: Path,
) -> None:
    source = copy.deepcopy(_load_yaml(CASE_ASSOCIATION_INPUT))
    extra = copy.deepcopy(source["test_cases"][0])
    extra["id"] = "TC_GUI_UNLISTED"
    extra["requirement_ids"] = ["UNLISTED_REQUIREMENT"]
    source["test_cases"].append(extra)
    cases = tmp_path / "test_cases.yaml"
    _write_yaml(cases, source)

    result = _coverage(
        CASE_ASSOCIATION_BASELINE,
        cases,
        cwd=tmp_path,
        case_requirements=CASE_ASSOCIATION_BY_CASE,
    )

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["checked_case_ids"] == ["TC_GUI_043", "TC_GUI_045"]


@pytest.mark.parametrize(
    ("content", "expected_fragment"),
    [
        ("[]\n", "JSON object"),
        ("{}\n", "non-empty JSON object"),
        ('{"TC_GUI_043": "not-an-array"}\n', "JSON array"),
        ('{"TC_GUI_043": []}\n', "non-empty JSON array"),
        ('{"TC_GUI_043": ["ID", ""]}\n', "non-empty string"),
        ('{"": ["ID"]}\n', "non-empty case IDs"),
        ('{"TC_GUI_043": ["ID", "ID"]}\n', "duplicate case requirement ID"),
        (
            '{"TC_GUI_043": ["A"], "TC_GUI_043": ["B"]}\n',
            "duplicate JSON object key",
        ),
        ("{\n", "invalid case requirements JSON"),
    ],
)
def test_invalid_case_requirement_mapping_fails_clearly(
    tmp_path: Path,
    content: str,
    expected_fragment: str,
) -> None:
    case_requirements = tmp_path / "case-requirements.json"
    case_requirements.write_text(content, encoding="utf-8")

    result = _coverage(
        CASE_ASSOCIATION_BASELINE,
        CASE_ASSOCIATION_INPUT,
        cwd=tmp_path,
        case_requirements=case_requirements,
    )

    assert result.returncode == 2
    assert expected_fragment in _error(result)["message"]


def test_coverage_cli_has_no_pilot_ids_or_fixed_paths() -> None:
    source = (SCRIPTS / "check_requirement_coverage.py").read_text(
        encoding="utf-8"
    )
    forbidden = (
        IR,
        SR,
        AR003,
        AR001,
        "v02-source-coverage",
        "C:/Users/",
        "C:\\Users\\",
    )
    assert not [token for token in forbidden if token in source]
