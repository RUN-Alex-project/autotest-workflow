"""Shared structured CLI behavior."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from autotest_workflow.contracts.constants import EXIT_NAMES
from autotest_workflow.contracts.errors import (
    AutotestError,
    ContractError,
    stable_error_id,
)
from autotest_workflow.io.redaction import redact_data
from autotest_workflow.security.redaction import mask_argv, redact_text


class CliUsageError(Exception):
    """An argparse-style error that must become a cli_result."""


class StructuredArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CliUsageError(message)


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def invoked_argv(argv: Sequence[object]) -> list[str]:
    return mask_argv([Path(sys.argv[0]).name, *argv])


def make_result(
    *,
    command: str,
    argv: Sequence[object],
    status: str,
    exit_code: int,
    started_at: str,
    details: dict[str, Any] | None = None,
    outputs: list[dict[str, Any]] | None = None,
    errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "command": command,
        "invoked_argv_masked": invoked_argv(argv),
        "status": status,
        "exit_code": exit_code,
        "outputs": outputs or [],
        "details": redact_data(details or {}),
        "errors": redact_data(errors or []),
        "started_at": started_at,
        "finished_at": utc_now(),
        "exit_name": EXIT_NAMES.get(exit_code, "internal_error"),
    }
    if status != "error":
        result.pop("exit_name", None)
    return redact_data(result)


def error_result(
    *,
    command: str,
    argv: Sequence[object],
    started_at: str,
    error: AutotestError,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    merged_details = dict(error.details)
    if details:
        merged_details.update(details)
    return make_result(
        command=command,
        argv=argv,
        status="error",
        exit_code=error.exit_code,
        started_at=started_at,
        details=merged_details,
        outputs=[],
        errors=[error.to_record()],
    )


def unexpected_error(
    exc: Exception,
    *,
    stage: str,
    command: str,
) -> AutotestError:
    message = (
        f"unexpected internal error in {command}: "
        f"{type(exc).__name__}: {redact_text(str(exc))}"
    )
    evidence = [
        {
            "exception_type": type(exc).__name__,
            "exception_message": redact_text(str(exc)),
            "error_id": stable_error_id(
                stage=stage,
                case_id=None,
                error_type="implementation_error",
                message=message,
                evidence=[{"exception_type": type(exc).__name__, "message": str(exc)}],
            ),
        }
    ]
    return AutotestError(
        message=message,
        error_type="implementation_error",
        exit_code=1,
        stage=stage,
        evidence=evidence,
        required_action="Inspect stderr and the internal error ID",
        owner="developer",
    )


def emit_result(result: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def duplicate_single_values(
    argv: Sequence[str],
    flags: set[str],
) -> list[str]:
    counts: dict[str, int] = {}
    for value in argv:
        flag, separator, _rest = value.partition("=")
        if flag in flags:
            counts[flag] = counts.get(flag, 0) + 1
    return sorted(flag for flag, count in counts.items() if count > 1)


def usage_error(message: str, *, flag: str | None = None) -> ContractError:
    return ContractError(
        f"argument error: {message}",
        stage="CLI",
        evidence=[{"path": "/argv"}] if flag is None else [{"path": "/argv", "argument": flag}],
        required_action="Correct the command-line arguments",
    )


def run_main(
    *,
    command: str,
    argv: Sequence[str] | None,
    parse: Callable[[Sequence[str] | None], argparse.Namespace],
    action: Callable[[argparse.Namespace, str], dict[str, Any]],
) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    started_at = utc_now()
    try:
        options = parse(raw_argv)
        result = action(options, started_at)
    except SystemExit:
        raise
    except CliUsageError as exc:
        result = error_result(
            command=command,
            argv=raw_argv,
            started_at=started_at,
            error=usage_error(str(exc)),
        )
    except AutotestError as exc:
        result = error_result(
            command=command,
            argv=raw_argv,
            started_at=started_at,
            error=exc,
        )
    except Exception as exc:
        result = error_result(
            command=command,
            argv=raw_argv,
            started_at=started_at,
            error=unexpected_error(exc, stage=command.split(".", 1)[0].upper(), command=command),
        )
    emit_result(result)
    return int(result["exit_code"])
