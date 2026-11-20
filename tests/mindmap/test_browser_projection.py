from __future__ import annotations

import importlib.util
import math
import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.mindmap.conftest import MinimalInput, render_bundle


pytestmark = [pytest.mark.mindmap, pytest.mark.playwright]


def _configured_browser_executable() -> Path | None:
    value = os.environ.get("AUTOTEST_BROWSER_EXECUTABLE", "").strip()
    return Path(value).expanduser() if value else None


def _browser_dependency_message(project_root: Path) -> str:
    missing: list[str] = []
    renderer = project_root / "scripts" / "render_mindmap.py"
    if not renderer.is_file():
        missing.append(f"production renderer {renderer}")
    if importlib.util.find_spec("playwright") is None:
        missing.append("Python package playwright")
        chromium_ready = False
    else:
        from playwright.sync_api import sync_playwright

        executable = _configured_browser_executable()
        if executable is None:
            with sync_playwright() as playwright:
                executable = Path(playwright.chromium.executable_path)
        chromium_ready = executable.is_absolute() and executable.is_file()
        if not chromium_ready:
            missing.append(f"Chromium-compatible browser executable {executable}")
    if missing:
        chromium_text = "installed" if chromium_ready else "missing"
        return (
            "RED: browser verification dependency missing: "
            + ", ".join(missing)
            + f"; Chromium={chromium_text}"
        )
    return ""


def _boxes_do_not_overlap(boxes: list[dict[str, float]]) -> bool:
    for index, first in enumerate(boxes):
        for second in boxes[index + 1 :]:
            overlap_width = min(
                first["x"] + first["width"],
                second["x"] + second["width"],
            ) - max(first["x"], second["x"])
            overlap_height = min(
                first["y"] + first["height"],
                second["y"] + second["height"],
            ) - max(first["y"], second["y"])
            if overlap_width > 1 and overlap_height > 1:
                return False
    return True


@pytest.mark.parametrize(
    ("viewport_name", "width", "height"),
    [
        pytest.param("desktop", 1440, 1000, id="desktop-1440x1000"),
        pytest.param("mobile", 390, 844, id="mobile-390x844"),
    ],
)
def test_desktop_and_mobile_interactions_are_safe_responsive_and_isolated(
    viewport_name: str,
    width: int,
    height: int,
    project_root: Path,
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
    record_property: Any,
) -> None:
    dependency_error = _browser_dependency_message(project_root)
    if dependency_error:
        pytest.fail(dependency_error, pytrace=False)

    from playwright.sync_api import expect, sync_playwright

    output_dir = tmp_path / f"render-{viewport_name}"
    render_bundle(
        run_cli,
        minimal_input,
        output_dir,
        contract_helpers,
        formats="html",
    )
    html_path = output_dir / "test_cases.html"
    assert html_path.is_file()

    external_requests: list[str] = []
    script_errors: list[str] = []
    dialogs: list[str] = []
    with sync_playwright() as playwright:
        launch_options: dict[str, Any] = {"headless": True}
        configured_executable = _configured_browser_executable()
        if configured_executable is not None:
            launch_options["executable_path"] = str(configured_executable)
        browser = playwright.chromium.launch(**launch_options)
        try:
            record_property("browser_version", browser.version)
            record_property(
                "browser_executable",
                str(configured_executable or playwright.chromium.executable_path),
            )
            context = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=1,
            )
            page = context.new_page()
            page.on(
                "request",
                lambda request: (
                    external_requests.append(request.url)
                    if not request.url.startswith(("file:", "data:"))
                    else None
                ),
            )
            page.on("pageerror", lambda error: script_errors.append(str(error)))
            page.on(
                "dialog",
                lambda dialog: (
                    dialogs.append(dialog.message),
                    dialog.dismiss(),
                ),
            )
            page.goto(html_path.as_uri(), wait_until="load")

            root = page.locator("#mindmap-root")
            expect(root).to_be_visible()
            expect(page.locator("[data-case-id='TC-MIND-001']")).to_have_count(1)
            assert page.evaluate(
                "document.documentElement.scrollWidth <= "
                "document.documentElement.clientWidth"
            )
            assert external_requests == []
            assert script_errors == []
            assert dialogs == []
            assert "draft" in page.locator("body").inner_text().lower()

            visible_cases = page.locator("[data-case-id]:visible")
            case_boxes = [
                visible_cases.nth(index).bounding_box()
                for index in range(visible_cases.count())
            ]
            normalized = [box for box in case_boxes if box is not None]
            assert normalized
            assert _boxes_do_not_overlap(normalized)
            root_box = root.bounding_box()
            assert root_box is not None
            for box in normalized:
                assert math.floor(box["x"]) >= math.floor(root_box["x"]) - 1
                assert math.floor(box["y"]) >= math.floor(root_box["y"]) - 1
                assert math.ceil(box["x"] + box["width"]) <= math.ceil(
                    root_box["x"] + root_box["width"]
                ) + 1
                assert math.ceil(box["y"] + box["height"]) <= math.ceil(
                    root_box["y"] + root_box["height"]
                ) + 1

            collapse = page.get_by_role(
                "button",
                name=re.compile(
                    r"(collapse all|\u5168\u90e8\u6536\u8d77)",
                    re.I,
                ),
            )
            expect(collapse.first).to_be_visible()
            collapse.first.click()
            expect(page.locator("[data-case-id='TC-MIND-001']")).to_be_hidden()
            expand = page.get_by_role(
                "button",
                name=re.compile(
                    r"(expand all|\u5168\u90e8\u5c55\u5f00)",
                    re.I,
                ),
            )
            expect(expand.first).to_be_visible()
            expand.first.click()
            expect(page.locator("[data-case-id='TC-MIND-001']")).to_be_visible()

            page.keyboard.press("/")
            search = page.locator("input:focus")
            expect(search).to_have_count(1)
            assert search.evaluate(
                "element => Boolean("
                "element.getAttribute('aria-label') || "
                "element.getAttribute('aria-labelledby') || "
                "(element.labels && element.labels.length) || "
                "element.getAttribute('placeholder'))"
            )
            search.fill("TC-MIND-001")
            expect(page.locator("[data-case-id='TC-MIND-001']")).to_be_visible()
            expect(page.locator("[data-case-id='TC-MIND-002']")).to_be_hidden()
            page.keyboard.press("Escape")
            expect(page.locator("[data-case-id='TC-MIND-002']")).to_be_visible()

            normal = page.locator("[data-case-id='TC-MIND-001']")
            normal.click()
            assert script_errors == []
            body_text = page.locator("body").inner_text()
            assert "Render both XMind projections" in body_text
            assert "The browser detail shows the full case" in body_text
            assert "#case=TC-MIND-001" in page.url

            detail_text = page.locator("#detail-panel").inner_text()
            page.reload(wait_until="load")
            expect(page.locator("#mindmap-root")).to_have_attribute(
                "data-ready",
                "true",
            )
            assert "#case=TC-MIND-001" in page.url
            assert page.locator("#detail-panel").inner_text() == detail_text
            expect(normal).to_have_class(re.compile(r"(?:^|\s)selected(?:\s|$)"))
            assert script_errors == []
            assert external_requests == []

            hostile = page.locator("[data-case-id='TC-MIND-002']")
            hostile.click()
            body_text = page.locator("body").inner_text()
            assert "</script><script>window.__mindmapXss=1</script>" in body_text
            assert "<img src=x onerror=alert(1)>" in body_text
            assert page.evaluate("typeof window.__mindmapXss") == "undefined"
            assert page.locator("img[src='x']").count() == 0
            assert dialogs == []
            assert external_requests == []
            assert script_errors == []
            assert page.evaluate(
                "document.documentElement.scrollWidth <= "
                "document.documentElement.clientWidth"
            )
        finally:
            browser.close()
