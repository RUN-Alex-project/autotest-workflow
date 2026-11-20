from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tests.mindmap.conftest import (
    MinimalInput,
    assert_projection_context,
    render_bundle,
)


pytestmark = pytest.mark.mindmap


def test_html_is_a_single_escaped_projection_with_csp_and_no_external_resources(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output_dir = tmp_path / "render-html"
    render_bundle(
        run_cli,
        minimal_input,
        output_dir,
        contract_helpers,
        formats="html",
    )
    html_path = output_dir / "test_cases.html"
    assert html_path.is_file()
    assert not (output_dir / "test_cases.xmind").exists()
    assert not (output_dir / "test_cases-legacy.xmind").exists()

    html = html_path.read_text(encoding="utf-8")
    data = contract_helpers.extract_html_data(html_path)
    assert_projection_context(data, minimal_input.design)
    assert {case["id"] for case in data["test_cases"]} == {
        case["id"] for case in minimal_input.design["test_cases"]
    }
    assert isinstance(data["statistics"], dict)
    assert data["document_status"] == "draft"
    assert data["acceptance_eligible"] is False
    assert data["release_gate_eligible"] is False

    expected_csp = (
        "default-src 'none'; style-src 'unsafe-inline'; "
        "script-src 'unsafe-inline'; img-src data:; "
        "connect-src 'none'; font-src 'none'; object-src 'none'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    assert expected_csp in html
    raw_data = re.search(
        r"<script\b(?=[^>]*\bid=[\"']autotest-data[\"'])[^>]*>(.*?)</script>",
        html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    assert raw_data is not None
    serialized = raw_data.group(1)
    assert "<" not in serialized
    assert ">" not in serialized
    assert "&" not in serialized
    assert "\u2028" not in serialized
    assert "\u2029" not in serialized
    for forbidden in (
        "src=\"http:",
        "src='http:",
        "href=\"http:",
        "href='http:",
        "url(http:",
        "fetch(",
        "XMLHttpRequest",
        "WebSocket",
        "EventSource",
        "<iframe",
        "<object",
        "<link",
    ):
        assert forbidden not in html

    hostile = next(
        case
        for case in data["test_cases"]
        if case["id"] == "TC-MIND-002"
    )
    assert "</script><script>window.__mindmapXss=1</script>" in hostile["title"]
    assert "<img src=x onerror=alert(1)>" in "\n".join(hostile["actions"])
    assert "\u2028" in "\n".join(hostile["actions"])
    assert "\u2029" in "\n".join(hostile["actions"])
