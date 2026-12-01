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
) -> subprocess.CompletedProcess[str]:
    return _run(
        "check_requirement_coverage.py",
        ["--requirements", str(baseline), "--input", str(cases)],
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
