"""Redaction for command lines, messages, and structured records."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Iterable, Sequence

_SECRET_KEY_RE = re.compile(
    r"(?i)^(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|credential|credentials|authorization)$"
)
_SECRET_FLAG_RE = re.compile(
    r"(?i)^--(?:password|passwd|secret|token|api-key|api_key|private-key|credential|authorization)(?:=|$)"
)
_INLINE_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|secret|token|api[_-]?key|private[_-]?key|authorization)"
    r"(\s*[:=]\s*)([^\s,;]+)"
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")

REDACTED = "<redacted>"


def redact_text(value: str) -> str:
    text = _BEARER_RE.sub("Bearer " + REDACTED, value)
    return _INLINE_SECRET_RE.sub(
        lambda match: f"{match.group(1)}{match.group(2)}{REDACTED}",
        text,
    )


def mask_argv(argv: Sequence[object]) -> list[str]:
    masked: list[str] = []
    hide_next = False
    for raw in argv:
        value = str(raw)
        if hide_next:
            masked.append(REDACTED)
            hide_next = False
            continue
        if _SECRET_FLAG_RE.match(value):
            if "=" in value:
                flag = value.split("=", 1)[0]
                masked.append(f"{flag}={REDACTED}")
            else:
                masked.append(value)
                hide_next = True
            continue
        masked.append(redact_text(value))
    return masked


def redact_data(value: Any) -> Any:
    """Recursively redact secret-like mapping keys."""

    if isinstance(value, dict):
        result: dict[Any, Any] = {}
        for key, child in value.items():
            if isinstance(key, str) and _SECRET_KEY_RE.search(key):
                result[key] = REDACTED if child not in ("", None, []) else child
            else:
                result[key] = redact_data(child)
        return result
    if isinstance(value, list):
        return [redact_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_data(item) for item in value)
    if isinstance(value, str):
        return redact_text(value)
    return deepcopy(value)


def redact_mapping_fields(
    value: dict[str, Any],
    secret_fields: Iterable[str],
) -> dict[str, Any]:
    result = deepcopy(value)
    for field in secret_fields:
        if field in result:
            result[field] = REDACTED
    return result
