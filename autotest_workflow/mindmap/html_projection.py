"""Single-file, offline HTML and coverage projections."""

from __future__ import annotations

import html
import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from autotest_workflow.io.hashes import sha256_bytes
from autotest_workflow.security.html_safe import (
    ensure_single_file_safe,
    safe_json_for_html_script,
)

from .group_model import projection_context

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_ROOT = PROJECT_ROOT / "templates" / "mindmap"

CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; "
    "script-src 'unsafe-inline'; img-src data:; "
    "connect-src 'none'; font-src 'none'; object-src 'none'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def build_html_data(
    design: Mapping[str, Any],
    *,
    generated_at: str,
) -> dict[str, Any]:
    context = projection_context(design)
    cases = deepcopy(design.get("test_cases") or [])
    counters: dict[str, dict[str, int]] = {
        "priority": {},
        "automation_status": {},
        "module": {},
        "layer": {},
    }
    for case in cases:
        for field, target in (
            ("priority", counters["priority"]),
            ("automation_status", counters["automation_status"]),
            ("module", counters["module"]),
            ("layer", counters["layer"]),
        ):
            value = str(case.get(field, "unknown"))
            target[value] = target.get(value, 0) + 1
    return {
        "schema_version": "1.0",
        **context,
        "project": deepcopy(design.get("project") or {}),
        "coverage_matrix": deepcopy(design.get("coverage_matrix") or []),
        "generator_version": "1.0",
        "generated_at": generated_at,
        "test_cases": cases,
        "statistics": {
            "case_count": len(cases),
            **counters,
        },
    }


def _load_template(name: str) -> str:
    return (TEMPLATE_ROOT / name).read_text(encoding="utf-8")


def render_html(data: Mapping[str, Any]) -> str:
    template = _load_template("index.html")
    styles = _load_template("projection.css")
    script = _load_template("projection.js")
    serialized = safe_json_for_html_script(data)
    rendered = (
        template.replace("{{CSP}}", CSP)
        .replace("{{TITLE}}", html.escape("Test case mind map"))
        .replace("{{STYLES}}", styles)
        .replace("{{DATA}}", serialized)
        .replace("{{SCRIPT}}", script)
    )
    ensure_single_file_safe(rendered)
    return rendered


def html_data_sha256(data: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256_bytes(encoded)


def _markdown_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def build_coverage_markdown(
    context: Mapping[str, Any],
    coverage_matrix: list[Mapping[str, Any]],
) -> str:
    context_json = json.dumps(
        dict(context),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    lines = [
        "# Coverage Matrix",
        "",
        "AUTOTEST_COVERAGE_CONTEXT_BEGIN",
        context_json,
        "AUTOTEST_COVERAGE_CONTEXT_END",
        "",
        "| Module | Layer | Target object | Dimensions | Cases | Excluded reason |",
        "|---|---|---|---|---|---|",
    ]
    for entry in coverage_matrix:
        lines.append(
            "| "
            + " | ".join(
                [
                    _markdown_cell(entry.get("module", "")),
                    _markdown_cell(entry.get("layer", "")),
                    _markdown_cell(entry.get("target_object", "")),
                    _markdown_cell(", ".join(entry.get("dimensions") or [])),
                    _markdown_cell(", ".join(entry.get("case_ids") or [])),
                    _markdown_cell(entry.get("exclusion_reason") or ""),
                ]
            )
            + " |"
        )
    return "\n".join(lines) + "\n"
