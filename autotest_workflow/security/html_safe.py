"""Safe single-file HTML projection helpers."""

from __future__ import annotations

import json
import re
from typing import Any

from autotest_workflow.contracts.errors import SecurityViolation

_FORBIDDEN_HTML_PATTERNS = (
    re.compile(r"""(?is)\b(?:src|href)\s*=\s*["']\s*https?://"""),
    re.compile(r"(?i)\burl\s*\(\s*['\"]?https?://"),
    re.compile(r"(?i)\b(?:fetch|XMLHttpRequest|WebSocket|EventSource)\s*\("),
    re.compile(r"(?i)<\s*(?:iframe|object|link|script\b[^>]*\bsrc\s*=)"),
)


def safe_json_for_html_script(value: Any) -> str:
    serialized = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=False,
        separators=(",", ":"),
    )
    serialized = (
        serialized.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    if "</script" in serialized.casefold():
        raise SecurityViolation(
            "HTML JSON embedding still contains a closing script tag",
            stage="HTML",
        )
    return serialized


def ensure_single_file_safe(html: str) -> None:
    for pattern in _FORBIDDEN_HTML_PATTERNS:
        match = pattern.search(html)
        if match is not None:
            raise SecurityViolation(
                "generated HTML contains a forbidden external or executable resource",
                stage="HTML",
                evidence=[{"pattern": pattern.pattern, "match": match.group(0)[:256]}],
            )
