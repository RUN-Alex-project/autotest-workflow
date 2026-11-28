"""Stable error records shared by the plugin CLIs."""

from __future__ import annotations

import json
from typing import Any


class PluginError(Exception):
    exit_code = 2
    error_type = "contract_error"

    def __init__(
        self,
        message: str,
        *,
        stage: str = "CONTRACT",
        case_id: str | None = None,
        evidence: list[Any] | None = None,
        required_action: str = "Correct the input and retry",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.stage = stage
        self.case_id = case_id
        self.evidence = list(evidence or [])
        self.required_action = required_action

    def to_record(self) -> dict[str, Any]:
        return {
            "type": self.error_type,
            "stage": self.stage,
            "case_id": self.case_id,
            "message": self.message,
            "evidence": self.evidence,
            "required_action": self.required_action,
        }


class ContractError(PluginError):
    pass


class InputBlocker(PluginError):
    error_type = "input_blocker"
    exit_code = 4


class SecurityViolation(PluginError):
    error_type = "security_violation"
    exit_code = 3


def emit_error(exc: PluginError) -> int:
    print(
        json.dumps(
            {"status": "error", "error": exc.to_record()},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ),
        file=__import__("sys").stderr,
    )
    return exc.exit_code
