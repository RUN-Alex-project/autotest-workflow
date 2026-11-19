"""Stable error records used by every public CLI."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from .constants import (
    EXIT_CONTRACT_ERROR,
    EXIT_EXTERNAL_ACTION_REQUIRED,
    EXIT_INPUT_BLOCKER,
    EXIT_SECURITY_VIOLATION,
    EXIT_VERIFICATION_NOT_PASSED,
)


def _canonical(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def stable_error_id(
    *,
    stage: str,
    case_id: str | None,
    error_type: str,
    message: str,
    evidence: list[Any] | None = None,
) -> str:
    stage_token = re.sub(r"[^A-Z0-9_-]+", "_", stage.upper()).strip("_") or "GLOBAL"
    case_token = case_id or "global"
    digest = hashlib.sha256(
        _canonical(
            {
                "stage": stage_token,
                "case_id": case_id,
                "type": error_type,
                "message": message,
                "evidence": evidence or [],
            }
        ).encode("utf-8")
    ).hexdigest()[:8]
    return f"ERR-{stage_token}-{case_token}-{digest}"


@dataclass
class AutotestError(Exception):
    message: str
    error_type: str
    exit_code: int
    stage: str = "GLOBAL"
    case_id: str | None = None
    evidence: list[Any] = field(default_factory=list)
    required_action: str = "Correct the input and retry"
    retryable: bool = False
    owner: str = "tester"
    disposition: str = "open"
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(self.message)

    @property
    def exit_name(self) -> str:
        from .constants import EXIT_NAMES

        return EXIT_NAMES.get(self.exit_code, "internal_error")

    def to_record(self) -> dict[str, Any]:
        return {
            "error_id": stable_error_id(
                stage=self.stage,
                case_id=self.case_id,
                error_type=self.error_type,
                message=self.message,
                evidence=self.evidence,
            ),
            "type": self.error_type,
            "stage": self.stage,
            "case_id": self.case_id,
            "message": self.message,
            "evidence": self.evidence,
            "required_action": self.required_action,
            "retryable": self.retryable,
            "owner": self.owner,
            "disposition": self.disposition,
        }


class ContractError(AutotestError):
    def __init__(
        self,
        message: str,
        *,
        stage: str = "CONTRACT",
        case_id: str | None = None,
        evidence: list[Any] | None = None,
        required_action: str = "Correct the contract and retry",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            error_type="contract_error",
            exit_code=EXIT_CONTRACT_ERROR,
            stage=stage,
            case_id=case_id,
            evidence=list(evidence or []),
            required_action=required_action,
            owner="developer",
            details=dict(details or {}),
        )


class InputBlocker(AutotestError):
    def __init__(
        self,
        message: str,
        *,
        stage: str = "VALIDATE",
        case_id: str | None = None,
        evidence: list[Any] | None = None,
        required_action: str = "Provide the missing business input",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            error_type="input_blocker",
            exit_code=EXIT_INPUT_BLOCKER,
            stage=stage,
            case_id=case_id,
            evidence=list(evidence or []),
            required_action=required_action,
            owner="user",
            details=dict(details or {}),
        )


class SecurityViolation(AutotestError):
    def __init__(
        self,
        message: str,
        *,
        stage: str = "SECURITY",
        case_id: str | None = None,
        evidence: list[Any] | None = None,
        required_action: str = "Use a path and content that remain inside the approved root",
        details: dict[str, Any] | None = None,
        error_type: str = "contract_error",
    ) -> None:
        super().__init__(
            message=message,
            error_type=error_type,
            exit_code=EXIT_SECURITY_VIOLATION,
            stage=stage,
            case_id=case_id,
            evidence=list(evidence or []),
            required_action=required_action,
            owner="user",
            details=dict(details or {}),
        )


class ExternalActionRequired(AutotestError):
    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(
            message=message,
            error_type="external_action_required",
            exit_code=EXIT_EXTERNAL_ACTION_REQUIRED,
            required_action="Obtain an explicit authorization for this action",
            owner="user",
            **kwargs,
        )


class VerificationNotPassed(AutotestError):
    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(
            message=message,
            error_type="verification_error",
            exit_code=EXIT_VERIFICATION_NOT_PASSED,
            required_action="Resolve failed verification results and rerun",
            owner="tester",
            **kwargs,
        )
