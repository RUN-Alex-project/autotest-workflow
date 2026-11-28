from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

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
SCRIPTS = SKILL_ROOT / "scripts"
EXPECTED = PROJECT_ROOT / "tests" / "plugin_convergence" / "expected" / "h264"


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


def _mutate_case_note(
    source: Path,
    destination: Path,
    *,
    field: str,
    value: str,
) -> None:
    with zipfile.ZipFile(source) as archive:
        members = {
            info.filename: archive.read(info.filename)
            for info in archive.infolist()
        }
    content = json.loads(members["content.json"].decode("utf-8"))

    def visit(topic: dict[str, Any]) -> bool:
        note = topic.get("notes", {}).get("plain", {}).get("content")
        if isinstance(note, str) and "AUTOTEST_CASE_JSON_BEGIN" in note:
            before, rest = note.split("AUTOTEST_CASE_JSON_BEGIN", 1)
            payload, after = rest.split("AUTOTEST_CASE_JSON_END", 1)
            case = json.loads(payload)
            case["case"][field] = value
            topic["notes"]["plain"]["content"] = (
                before.rstrip("\n")
                + "\n"
                + "AUTOTEST_CASE_JSON_BEGIN"
                + "\n"
                + json.dumps(
                    case,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n"
                + "AUTOTEST_CASE_JSON_END"
                + after
            )
            return True
        children = topic.get("children", {}).get("attached", [])
        return any(visit(child) for child in children)

    assert visit(content[0]["rootTopic"])
    members["content.json"] = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    with zipfile.ZipFile(destination, "w") as archive:
        for name, data in sorted(members.items()):
            archive.writestr(name, data)


def test_zen_roundtrip_preserves_case_fields_and_alignment(tmp_path: Path) -> None:
    source_yaml = EXPECTED / "test_cases.yaml"
    xmind = tmp_path / "test_cases.xmind"
    recovered = tmp_path / "recovered.json"

    rendered = _run(
        "render_cases.py",
        ["--input", str(source_yaml), "--output", str(xmind)],
        cwd=tmp_path,
    )
    assert rendered.returncode == 0, rendered.stderr
    assert json.loads(rendered.stdout)["status"] == "ok"
    with zipfile.ZipFile(xmind) as archive:
        assert set(archive.namelist()) == {
            "content.json",
            "manifest.json",
            "metadata.json",
        }

    readback = _run(
        "read_cases.py",
        ["--input", str(xmind), "--output", str(recovered)],
        cwd=tmp_path,
    )
    assert readback.returncode == 0, readback.stderr
    semantic = json.loads(recovered.read_text(encoding="utf-8"))
    assert semantic["source"]["format"] == "zen"
    assert semantic["source"]["sha256"] == hashlib.sha256(
        xmind.read_bytes()
    ).hexdigest()

    source = _load_yaml(source_yaml)
    assert len(semantic["cases"]) == len(source["test_cases"]) == 1
    source_case = source["test_cases"][0]
    actual_case = semantic["cases"][0]
    for field in (
        "id",
        "requirement_ids",
        "title",
        "module",
        "priority",
        "target_object",
        "preconditions",
        "actions",
        "success_criteria",
        "test_data",
        "timeout_seconds",
        "cleanup",
        "routing",
        "required_verification_level",
    ):
        assert actual_case[field] == source_case[field]
    assert actual_case["id"] == "TC_GUI_043"
    assert "SR008_AR003" in actual_case["requirement_ids"]
    assert "HiAIoT_SolutionV100R001C00_SR_008" in actual_case["requirement_ids"]
    assert any("out_043.yuv 不存在" in item for item in actual_case["success_criteria"])

    alignment = _run(
        "check_case_alignment.py",
        ["--input", str(source_yaml), "--xmind", str(xmind)],
        cwd=tmp_path,
    )
    assert alignment.returncode == 0, alignment.stderr
    summary = json.loads(alignment.stdout)
    assert summary["equal"] is True
    assert summary["case_count"] == 1


def test_render_is_deterministic(tmp_path: Path) -> None:
    source = EXPECTED / "test_cases.yaml"
    first = tmp_path / "first.xmind"
    second = tmp_path / "second.xmind"
    for destination in (first, second):
        result = _run(
            "render_cases.py",
            ["--input", str(source), "--output", str(destination)],
            cwd=tmp_path,
        )
        assert result.returncode == 0, result.stderr
    assert first.read_bytes() == second.read_bytes()


def test_duplicate_case_id_is_rejected_with_specific_path(
    tmp_path: Path,
) -> None:
    source = _load_yaml(EXPECTED / "test_cases.yaml")
    duplicate = json.loads(json.dumps(source["test_cases"][0]))
    source["test_cases"].append(duplicate)
    input_path = tmp_path / "duplicate.yaml"
    _write_yaml(input_path, source)

    result = _run(
        "render_cases.py",
        ["--input", str(input_path), "--output", str(tmp_path / "dup.xmind")],
        cwd=tmp_path,
    )
    assert result.returncode != 0
    assert "TC_GUI_043" in result.stderr
    assert "test_cases[1].id" in result.stderr


def test_missing_success_criteria_is_rejected_with_specific_path(
    tmp_path: Path,
) -> None:
    source = _load_yaml(EXPECTED / "test_cases.yaml")
    del source["test_cases"][0]["success_criteria"]
    input_path = tmp_path / "missing-criteria.yaml"
    _write_yaml(input_path, source)

    result = _run(
        "render_cases.py",
        ["--input", str(input_path), "--output", str(tmp_path / "missing.xmind")],
        cwd=tmp_path,
    )
    assert result.returncode != 0
    assert "test_cases[0].success_criteria" in result.stderr


def test_alignment_reports_yaml_and_zen_field_conflict(tmp_path: Path) -> None:
    source = EXPECTED / "test_cases.yaml"
    valid = tmp_path / "valid.xmind"
    conflict = tmp_path / "conflict.xmind"
    result = _run(
        "render_cases.py",
        ["--input", str(source), "--output", str(valid)],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    _mutate_case_note(
        valid,
        conflict,
        field="title",
        value="冲突标题",
    )

    compared = _run(
        "check_case_alignment.py",
        ["--input", str(source), "--xmind", str(conflict)],
        cwd=tmp_path,
    )
    assert compared.returncode != 0
    assert "TC_GUI_043" in compared.stderr
    assert "title" in compared.stderr
