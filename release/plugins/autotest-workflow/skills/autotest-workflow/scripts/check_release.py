#!/usr/bin/env python3
"""Validate the self-contained plugin release structure."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from errors import ContractError, PluginError, emit_error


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

FORBIDDEN_RUNTIME_TEXT = (
    "C:/" + "Users/Administrator",
    "C:\\" + "Users\\Administrator",
    ".hi-" + "super-dev",
    "contract-implementation/" + "autotest-agent-workflow",
    "autotest_" + "workflow.",
)


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractError(
            f"release JSON is unreadable: {exc}",
            stage="RELEASE",
            evidence=[{"path": str(path)}],
        ) from exc
    if not isinstance(value, dict):
        raise ContractError(
            "release JSON root must be an object",
            stage="RELEASE",
            evidence=[{"path": str(path)}],
        )
    return value


def _frontmatter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    if not match:
        raise ContractError(
            "SKILL.md is missing YAML frontmatter",
            stage="RELEASE",
            evidence=[{"path": str(path)}],
        )
    try:
        value = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise ContractError(
            f"SKILL.md frontmatter is invalid: {exc}",
            stage="RELEASE",
            evidence=[{"path": str(path)}],
        ) from exc
    if not isinstance(value, dict):
        raise ContractError(
            "SKILL.md frontmatter must be an object",
            stage="RELEASE",
            evidence=[{"path": str(path)}],
        )
    return value


def check_release(root: Path) -> dict[str, Any]:
    release = root.resolve()
    if not release.is_dir():
        raise ContractError(
            "release root is not a directory",
            stage="RELEASE",
            evidence=[{"path": str(release)}],
        )
    marketplace_path = release / ".agents" / "plugins" / "marketplace.json"
    plugin = release / "plugins" / "autotest-workflow"
    skill = plugin / "skills" / "autotest-workflow"
    marketplace = _load_json(marketplace_path)
    manifest = _load_json(plugin / ".codex-plugin" / "plugin.json")

    if marketplace.get("name") != "autotest-local":
        raise ContractError(
            "marketplace name must be autotest-local",
            stage="RELEASE",
            evidence=[{"path": str(marketplace_path), "field": "name"}],
        )
    listed = marketplace.get("plugins")
    if not isinstance(listed, list) or len(listed) != 1:
        raise ContractError(
            "marketplace must list exactly one plugin",
            stage="RELEASE",
            evidence=[{"path": str(marketplace_path), "field": "plugins"}],
        )
    plugin_entry = listed[0]
    if not isinstance(plugin_entry, dict) or plugin_entry.get("name") != "autotest-workflow":
        raise ContractError(
            "marketplace plugin name must be autotest-workflow",
            stage="RELEASE",
            evidence=[{"path": str(marketplace_path), "field": "plugins[0].name"}],
        )
    source = plugin_entry.get("source")
    if source != {"source": "local", "path": "./plugins/autotest-workflow"}:
        raise ContractError(
            "marketplace source must be the relative local plugin path",
            stage="RELEASE",
            evidence=[{"path": str(marketplace_path), "field": "plugins[0].source"}],
        )
    if (
        manifest.get("name") != "autotest-workflow"
        or manifest.get("version") != "0.2.0"
        or manifest.get("skills") != "./skills/"
    ):
        raise ContractError(
            "plugin manifest identity is invalid",
            stage="RELEASE",
            evidence=[{"path": str(plugin / ".codex-plugin" / "plugin.json")}],
        )
    skill_files = sorted((plugin / "skills").glob("*/SKILL.md"))
    if skill_files != [skill / "SKILL.md"]:
        raise ContractError(
            "release must expose exactly one skill",
            stage="RELEASE",
            evidence=[{"skills": [str(path) for path in skill_files]}],
        )
    frontmatter = _frontmatter(skill / "SKILL.md")
    if frontmatter.get("name") != "autotest-workflow":
        raise ContractError(
            "SKILL frontmatter name must be autotest-workflow",
            stage="RELEASE",
            evidence=[{"path": str(skill / "SKILL.md")}],
        )
    if not isinstance(frontmatter.get("description"), str) or not frontmatter["description"]:
        raise ContractError(
            "SKILL frontmatter description is missing",
            stage="RELEASE",
            evidence=[{"path": str(skill / "SKILL.md")}],
        )

    references = {
        path.relative_to(skill / "references").as_posix()
        for path in (skill / "references").rglob("*")
        if path.is_file()
    }
    scripts = {
        path.name
        for path in (skill / "scripts").glob("*")
        if path.is_file()
    }
    if references != REQUIRED_REFERENCES:
        raise ContractError(
            "release references do not match the declared asset set",
            stage="RELEASE",
            evidence=[
                {"missing": sorted(REQUIRED_REFERENCES - references)},
                {"extra": sorted(references - REQUIRED_REFERENCES)},
            ],
        )
    if scripts != REQUIRED_SCRIPTS:
        raise ContractError(
            "release scripts do not match the declared asset set",
            stage="RELEASE",
            evidence=[
                {"missing": sorted(REQUIRED_SCRIPTS - scripts)},
                {"extra": sorted(scripts - REQUIRED_SCRIPTS)},
            ],
        )
    if not (skill / "requirements.txt").is_file():
        raise ContractError(
            "skill requirements.txt is missing",
            stage="RELEASE",
            evidence=[{"path": str(skill / "requirements.txt")}],
        )
    examples = {
        path.relative_to(plugin / "examples" / "h264").as_posix()
        for path in (plugin / "examples" / "h264").rglob("*")
        if path.is_file()
    }
    if examples != {"README.md", "requirement.md"}:
        raise ContractError(
            "H.264 example must contain inputs only",
            stage="RELEASE",
            evidence=[{"files": sorted(examples)}],
        )

    forbidden = [
        path
        for path in release.rglob("*")
        if path.name in {".git", "tests", "__pycache__", ".pytest_cache"}
        or path.suffix in {".pyc", ".pyo"}
    ]
    if forbidden:
        raise ContractError(
            "release contains development or cache artifacts",
            stage="RELEASE",
            evidence=[{"path": str(path)} for path in forbidden],
        )
    runtime_files = [
        marketplace_path,
        plugin / ".codex-plugin" / "plugin.json",
        skill / "SKILL.md",
        *sorted((skill / "scripts").glob("*.py")),
        *sorted((skill / "references").rglob("*.md")),
    ]
    for path in runtime_files:
        text = path.read_text(encoding="utf-8")
        for token in FORBIDDEN_RUNTIME_TEXT:
            if token in text:
                raise ContractError(
                    f"runtime asset contains development path or old module dependency: {token}",
                    stage="RELEASE",
                    evidence=[{"path": str(path)}],
                )

    files = [path for path in release.rglob("*") if path.is_file()]
    return {
        "status": "ok",
        "release_root": str(release),
        "plugin_count": 1,
        "skill_count": 1,
        "reference_count": len(references),
        "script_count": len(scripts),
        "file_count": len(files),
        "bytes": sum(path.stat().st_size for path in files),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate the plugin release tree.")
    parser.add_argument("--release-root", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        result = check_release(args.release_root)
        print(
            json.dumps(
                result,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 0
    except PluginError as exc:
        return emit_error(exc)


if __name__ == "__main__":
    sys.exit(main())
