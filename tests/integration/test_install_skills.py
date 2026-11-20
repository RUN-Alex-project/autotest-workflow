from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, Mapping

import pytest


pytestmark = pytest.mark.integration

EXPECTED_SKILLS = (
    "autotest-workflow",
    "autotest-strategy",
    "autotest-solution",
    "autotest-case-design",
    "autotest-case",
)


def _stage_repository_skills(
    project_root: Path,
    tmp_path: Path,
) -> tuple[Path, Path]:
    copy_root = tmp_path / "colleague repo copy with spaces"
    source = copy_root / "skills"
    source.parent.mkdir(parents=True)
    project_skills = project_root / "skills"
    if project_skills.is_dir():
        shutil.copytree(project_skills, source)
    else:
        source.mkdir()
    return copy_root, source


def _install(
    run_cli: Any,
    source: Path,
    target: Path,
    *args: str,
    cwd: Path,
) -> Any:
    return run_cli(
        "install_skills.py",
        [
            "--source",
            str(source),
            "--target",
            str(target),
            *args,
        ],
        cwd=cwd,
    )


def _verify_installed(
    run_cli: Any,
    target: Path,
    source: Path,
    *,
    cwd: Path,
) -> Any:
    return run_cli(
        "verify_installed_skills.py",
        [
            "--root",
            str(target),
            "--expected-source",
            str(source),
        ],
        cwd=cwd,
    )


def _text_documents(root: Path) -> list[tuple[Path, str]]:
    documents: list[tuple[Path, str]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        documents.append((path, text))
    return documents


def _assert_backup_metadata(
    backup_dir: Path,
) -> None:
    assert backup_dir.is_dir()
    documents = _text_documents(backup_dir)
    assert documents
    combined = "\n".join(text for _, text in documents)
    for skill in EXPECTED_SKILLS:
        assert skill in combined
    assert re.search(r"\b[0-9a-f]{64}\b", combined)


def test_install_defaults_to_dry_run_with_space_separated_repo_copy(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    copy_root, source = _stage_repository_skills(project_root, tmp_path)
    target = tmp_path / "separate target root with spaces" / "skills root"
    target.parent.mkdir(parents=True)
    source_before = contract_helpers.tree_hashes(source)

    result = _install(
        run_cli,
        source,
        target,
        cwd=copy_root,
    )
    payload = contract_helpers.assert_cli_json(result)
    assert result.returncode == 0
    assert payload["status"] == "ok"
    assert payload["details"]["mode"] == "dry_run"
    assert not target.exists()
    assert contract_helpers.tree_hashes(source) == source_before


def test_apply_backup_and_verify_five_skills_from_repo_copy(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    copy_root, source = _stage_repository_skills(project_root, tmp_path)
    target = tmp_path / "colleague target root with spaces" / "skills"
    backup = tmp_path / "backup root with spaces" / "skills backup"
    target.parent.mkdir(parents=True)
    backup.parent.mkdir(parents=True)
    source_before = contract_helpers.tree_hashes(source)

    result = _install(
        run_cli,
        source,
        target,
        "--backup-dir",
        str(backup),
        "--apply",
        cwd=copy_root,
    )
    payload = contract_helpers.assert_cli_json(result)
    assert result.returncode == 0
    assert payload["status"] == "ok"
    assert contract_helpers.tree_hashes(source) == source_before

    installed: dict[str, str] = {}
    for skill in EXPECTED_SKILLS:
        source_skill = source / skill
        target_skill = target / skill
        assert source_skill.is_dir()
        assert (target_skill / "SKILL.md").is_file()
        for source_file in source_skill.rglob("*"):
            if not source_file.is_file():
                continue
            relative = source_file.relative_to(source_skill)
            target_file = target_skill / relative
            assert target_file.is_file()
            assert contract_helpers.sha256_file(target_file) == (
                contract_helpers.sha256_file(source_file)
            )
        installed[skill] = contract_helpers.sha256_file(
            target_skill / "SKILL.md"
        )

    _assert_backup_metadata(backup)

    verify_result = _verify_installed(
        run_cli,
        target,
        source,
        cwd=copy_root,
    )
    verify_payload = contract_helpers.assert_cli_json(verify_result)
    assert verify_result.returncode == 0
    assert verify_payload["status"] == "ok"
    details = verify_payload["details"]
    assert details["expected_skills"] == 5
    assert details["discovered_skills"] == 5
    skills = {entry["name"]: entry for entry in details["skills"]}
    assert set(skills) == set(EXPECTED_SKILLS)
    for skill, source_hash in installed.items():
        entry = skills[skill]
        assert entry["present"] is True
        assert entry["status"] == "valid"
        assert re.fullmatch(r"[0-9a-f]{64}", entry["skill_sha256"])
        installed_hash = contract_helpers.sha256_file(
            target / skill / "SKILL.md"
        )
        assert installed_hash == source_hash


def test_apply_refuses_unknown_target_change_without_mutation(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    copy_root, source = _stage_repository_skills(project_root, tmp_path)
    target = tmp_path / "modified target with spaces" / "skills"
    backup = tmp_path / "modified target backup with spaces"
    target.parent.mkdir(parents=True)
    initial = _install(
        run_cli,
        source,
        target,
        "--apply",
        cwd=copy_root,
    )
    contract_helpers.assert_cli_json(initial)
    assert initial.returncode == 0

    unknown = target / "autotest-workflow" / "unknown-local.txt"
    unknown.write_text(
        "This local file is not declared by the source package.\n",
        encoding="utf-8",
    )
    before = contract_helpers.tree_hashes(target)

    result = _install(
        run_cli,
        source,
        target,
        "--backup-dir",
        str(backup),
        "--apply",
        cwd=copy_root,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        3,
        "input_blocker",
    )
    contract_helpers.assert_error_mentions(
        payload,
        "unknown-local.txt",
        any_of=("local change", "modified", "conflict", "本地修改"),
    )
    assert contract_helpers.tree_hashes(target) == before
    assert unknown.read_text(encoding="utf-8") == (
        "This local file is not declared by the source package.\n"
    )
