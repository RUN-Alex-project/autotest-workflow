"""Strict decimal major/minor version handling."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import ContractError

_VERSION_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


@dataclass(frozen=True, order=True)
class ContractVersion:
    major: int
    minor: int

    @classmethod
    def parse(cls, value: object, *, location: str = "schema_version") -> "ContractVersion":
        if not isinstance(value, str):
            raise ContractError(
                f"{location} must be a decimal major.minor string",
                evidence=[{"path": f"/{location}" if not location.startswith("/") else location}],
            )
        match = _VERSION_RE.fullmatch(value)
        if match is None:
            raise ContractError(
                f"{location} is not a supported decimal version: {value!r}",
                evidence=[{"path": location if location.startswith("/") else f"/{location}"}],
            )
        return cls(int(match.group(1)), int(match.group(2)))

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}"


def require_minor_version(
    value: object,
    *,
    major: int,
    allowed_minors: set[int],
    location: str,
) -> ContractVersion:
    version = ContractVersion.parse(value, location=location)
    if version.major != major or version.minor not in allowed_minors:
        allowed = ", ".join(f"{major}.{minor}" for minor in sorted(allowed_minors))
        raise ContractError(
            f"unsupported contract version {version}; expected one of {allowed}",
            evidence=[{"path": f"/{location}"}],
        )
    return version
