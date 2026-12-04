from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RELEASE_ROOT = PROJECT_ROOT / "release"
PLUGIN_ROOT = RELEASE_ROOT / "plugins" / "autotest-workflow"
SKILL_ROOT = PLUGIN_ROOT / "skills" / "autotest-workflow"

REQUIRED_REFERENCES = {
    "workflow-contract.md",
    "strategy/input-catalog.md",
    "strategy/reasoning-chain.md",
    "strategy/output-template.md",
    "strategy/self-check.md",
    "strategy/handoff-contract.md",
    "solution/template_schema.md",
    "solution/reasoning-chain.md",
    "solution/handoff-contract.md",
    "solution/domain-embedded.md",
    "case/repo-conventions.md",
    "case/case-intake.md",
    "case/handoff-contract.md",
    "case/pytest-template.md",
}

REQUIRED_SCRIPTS = {
    "errors.py",
    "hashes.py",
    "archives.py",
    "xmind_zen.py",
    "case_documents.py",
    "render_cases.py",
    "read_cases.py",
    "check_case_alignment.py",
    "check_requirement_coverage.py",
    "check_release.py",
}


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    assert match, f"{path} must start with YAML frontmatter"
    value = yaml.safe_load(match.group(1))
    assert isinstance(value, dict)
    return value


def test_marketplace_exposes_one_relative_local_plugin() -> None:
    marketplace = _json(RELEASE_ROOT / ".agents" / "plugins" / "marketplace.json")
    assert marketplace["name"] == "autotest-local"
    assert len(marketplace["plugins"]) == 1
    plugin = marketplace["plugins"][0]
    assert plugin["name"] == "autotest-workflow"
    assert plugin["source"]["source"] == "local"
    assert plugin["source"]["path"] == "./plugins/autotest-workflow"
    assert not Path(plugin["source"]["path"]).is_absolute()


def test_manifest_exposes_exactly_one_visible_skill() -> None:
    manifest = _json(PLUGIN_ROOT / ".codex-plugin" / "plugin.json")
    assert manifest["name"] == "autotest-workflow"
    assert manifest["version"] == "0.3.0"
    assert manifest["skills"] == "./skills/"
    skill_files = sorted((PLUGIN_ROOT / "skills").glob("*/SKILL.md"))
    assert skill_files == [SKILL_ROOT / "SKILL.md"]

    frontmatter = _frontmatter(SKILL_ROOT / "SKILL.md")
    assert frontmatter["name"] == "autotest-workflow"
    assert set(frontmatter) >= {"name", "description"}
    description = frontmatter["description"]
    assert "design" in description
    assert "implement" in description


def test_release_readme_documents_version_source_and_lifecycle() -> None:
    text = (PLUGIN_ROOT / "README.md").read_text(encoding="utf-8")
    for token in (
        "Current candidate version: `0.3.0`",
        "autotest-workflow/v0.3.0",
        "autotest-workflow/v0.2.0",
        "codex plugin remove autotest-workflow@autotest-local",
        "codex plugin marketplace remove autotest-local",
        "remove-and-reinstall",
        "1 passed",
        "NOT_RUN",
    ):
        assert token in text


def test_release_contains_only_declared_skill_assets() -> None:
    actual_references = {
        path.relative_to(SKILL_ROOT / "references").as_posix()
        for path in (SKILL_ROOT / "references").rglob("*")
        if path.is_file()
    }
    actual_scripts = {
        path.name
        for path in (SKILL_ROOT / "scripts").glob("*")
        if path.is_file()
    }
    assert actual_references == REQUIRED_REFERENCES
    assert actual_scripts == REQUIRED_SCRIPTS
    assert (SKILL_ROOT / "requirements.txt").is_file()
    assert {
        path.relative_to(PLUGIN_ROOT / "examples" / "h264").as_posix()
        for path in (PLUGIN_ROOT / "examples" / "h264").rglob("*")
        if path.is_file()
    } == {"README.md", "requirement.md"}


def test_release_contains_no_answers_development_tests_or_runtime_cache() -> None:
    forbidden_names = {
        ".git",
        "tests",
        "__pycache__",
        ".pytest_cache",
    }
    assert not [
        path
        for path in RELEASE_ROOT.rglob("*")
        if path.name in forbidden_names
    ]
    assert not [
        path
        for path in RELEASE_ROOT.rglob("*")
        if path.name.startswith("expected") or path.suffix in {".pyc", ".pyo"}
    ]
    assert not list(RELEASE_ROOT.rglob("*semantic*.json"))


def test_runtime_files_have_no_development_checkout_dependency() -> None:
    files = [
        RELEASE_ROOT / ".agents" / "plugins" / "marketplace.json",
        PLUGIN_ROOT / ".codex-plugin" / "plugin.json",
        SKILL_ROOT / "SKILL.md",
        *sorted(SKILL_ROOT.glob("scripts/*.py")),
        *sorted(SKILL_ROOT.glob("references/**/*.md")),
    ]
    forbidden = (
        "C:/Users/Administrator",
        "C:\\Users\\Administrator",
        ".hi-super-dev",
        "contract-implementation/autotest-agent-workflow",
        "autotest_workflow.",
    )
    hits: list[str] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in text:
                hits.append(f"{path.relative_to(RELEASE_ROOT)}: {token}")
    assert not hits


def test_skill_routes_the_two_actions_without_default_loading_everything() -> None:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    assert "## design" in text
    assert "## implement" in text
    assert "references/strategy/" in text
    assert "references/solution/" in text
    assert "references/case/" in text
    assert "Do not load all references" in text or "不要默认加载全部" in text
    assert "NOT_RUN" in text
    assert "resume" in text


def test_design_contract_requires_explicit_coverage_dispositions() -> None:
    text = "\n".join(
        (
            (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8"),
            (
                SKILL_ROOT / "references" / "workflow-contract.md"
            ).read_text(encoding="utf-8"),
            (
                SKILL_ROOT
                / "references"
                / "solution"
                / "template_schema.md"
            ).read_text(encoding="utf-8"),
            (
                SKILL_ROOT
                / "references"
                / "case"
                / "handoff-contract.md"
            ).read_text(encoding="utf-8"),
        )
    )
    for disposition in (
        "AUTOMATED_CASE",
        "MANUAL_CHECK",
        "EXECUTION_PLAN",
        "CLARIFICATION_REQUIRED",
        "EXCLUDED",
    ):
        assert disposition in text
    assert "check_requirement_coverage.py" in text
    assert "design self-check" in text
    assert "test_cases[].requirement_ids" in text
    assert "check_case_alignment.py" in text


def test_design_cleanup_contract_is_source_limited() -> None:
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    workflow = (
        SKILL_ROOT / "references" / "workflow-contract.md"
    ).read_text(encoding="utf-8")

    for text in (skill, workflow):
        flat = " ".join(text.split())
        assert "cleanup` is source-limited" in flat
        assert "explicitly required by the original requirement" in flat
        assert "write `cleanup: []` when the source names none" in flat
        assert (
            "Routine resource release, device restoration, existing teardown, "
            "and plan-proposed additional recovery belong in `solution.md` or "
            "the execution plan"
        ) in flat
        assert (
            "not in the detailed case, coverage matrix, or Zen cleanup"
        ) in flat
        assert (
            "required exact-path absence check before a business action remains an "
            "explicit case action and success criterion; it is not cleanup"
        ) in flat


def test_design_contract_preserves_source_parent_chains() -> None:
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    workflow = (
        SKILL_ROOT / "references" / "workflow-contract.md"
    ).read_text(encoding="utf-8")
    reasoning = (
        SKILL_ROOT / "references" / "solution" / "reasoning-chain.md"
    ).read_text(encoding="utf-8")
    template = (
        SKILL_ROOT / "references" / "solution" / "template_schema.md"
    ).read_text(encoding="utf-8")
    handoff = (
        SKILL_ROOT / "references" / "solution" / "handoff-contract.md"
    ).read_text(encoding="utf-8")

    for text in (skill, workflow, reasoning):
        assert "IR -> SR -> AR" in text
        assert "requirement_ids" in text
        assert "cross-pair" in text or "交叉拼接" in text
        assert "infer" in text or "猜测" in text

    assert "before any case artifact" in skill
    assert "before writing case artifacts" in workflow
    assert "在生成 `coverage-and-case.md`" in reasoning
    assert "AR ID" in template
    assert "IR ID" in template
    assert "SR ID" in template
    assert "原文位置" in template
    assert "traceability[].requirement_ids" in handoff
    assert "case_candidates[].requirement_ids" in handoff


def test_release_checker_accepts_release_and_rejects_an_extra_skill(
    tmp_path: Path,
) -> None:
    script = SKILL_ROOT / "scripts" / "check_release.py"
    accepted = subprocess.run(
        [sys.executable, "-B", str(script), "--release-root", str(RELEASE_ROOT)],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert accepted.returncode == 0, accepted.stderr
    assert json.loads(accepted.stdout)["status"] == "ok"

    copied = tmp_path / "release"
    copied.mkdir()
    for child in RELEASE_ROOT.iterdir():
        if child.is_dir():
            import shutil

            shutil.copytree(child, copied / child.name)
        else:
            import shutil

            shutil.copy2(child, copied / child.name)
    extra = copied / "plugins" / "autotest-workflow" / "skills" / "extra"
    extra.mkdir()
    extra.joinpath("SKILL.md").write_text(
        "---\nname: extra\ndescription: extra\n---\n",
        encoding="utf-8",
    )
    rejected = subprocess.run(
        [sys.executable, "-B", str(script), "--release-root", str(copied)],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert rejected.returncode != 0
    assert "extra" in rejected.stderr


def test_requirements_declare_only_the_runtime_third_party_dependency() -> None:
    requirements = {
        line.strip()
        for line in (SKILL_ROOT / "requirements.txt").read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert requirements == {"PyYAML==6.0.3"}
