"""Contract loading, validation, versioning, and normalization."""

from __future__ import annotations

from .errors import (
    AutotestError,
    ContractError,
    ExternalActionRequired,
    InputBlocker,
    SecurityViolation,
    VerificationNotPassed,
)
from .loader import load_document

__all__ = [
    "AutotestError",
    "ContractError",
    "ExternalActionRequired",
    "InputBlocker",
    "SecurityViolation",
    "VerificationNotPassed",
    "derive_legacy_context",
    "load_document",
    "normalize_solution",
    "validate_document",
]


def __getattr__(name: str):
    if name == "derive_legacy_context":
        from .validation import derive_legacy_context

        return derive_legacy_context
    if name == "validate_document":
        from .validation import validate_document

        return validate_document
    if name == "normalize_solution":
        from .solution_normalize import normalize_solution

        return normalize_solution
    raise AttributeError(name)
