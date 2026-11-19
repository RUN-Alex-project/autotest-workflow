"""I/O-facing redaction adapters."""

from __future__ import annotations

from typing import Any, Sequence

from autotest_workflow.security.redaction import mask_argv, redact_data, redact_text

__all__ = ["mask_argv", "redact_data", "redact_text"]


def redact_record(value: dict[str, Any]) -> dict[str, Any]:
    redacted = redact_data(value)
    assert isinstance(redacted, dict)
    return redacted


def redact_argv(argv: Sequence[object]) -> list[str]:
    return mask_argv(argv)
