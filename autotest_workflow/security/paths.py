"""Filesystem path confinement and safe path construction."""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Iterable

from autotest_workflow.contracts.errors import ContractError, SecurityViolation


def _has_parent_reference(path: Path) -> bool:
    return any(part == ".." for part in path.parts)


def _is_absolute_any(path: Path) -> bool:
    return (
        path.is_absolute()
        or PureWindowsPath(str(path)).is_absolute()
        or PurePosixPath(str(path)).is_absolute()
    )


def resolve_within_root(root: Path, candidate: Path) -> Path:
    """Resolve a candidate and require it to remain under ``root``."""

    root_resolved = Path(root).resolve()
    candidate_path = Path(candidate)
    if _has_parent_reference(candidate_path):
        raise SecurityViolation(
            "path contains a parent-directory traversal",
            evidence=[{"path": str(candidate_path)}],
        )
    combined = candidate_path if candidate_path.is_absolute() else root_resolved / candidate_path
    resolved = combined.resolve(strict=False)
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise SecurityViolation(
            "path resolves outside the approved root",
            evidence=[
                {
                    "path": str(candidate_path),
                    "resolved_path": str(resolved),
                    "root": str(root_resolved),
                }
            ],
        ) from exc
    return resolved


def resolve_contract_artifact(root: Path, relative: object) -> Path:
    """Resolve an artifact path while rejecting absolute paths and traversal."""

    if not isinstance(relative, str) or not relative.strip():
        raise ContractError(
            "contract artifact path must be a non-empty relative string",
            evidence=[{"path": "/source_test_cases_path"}],
        )
    candidate = Path(relative)
    if _is_absolute_any(candidate) or _has_parent_reference(candidate):
        raise SecurityViolation(
            "contract artifact path must remain inside the design directory",
            evidence=[{"path": str(relative)}],
        )
    return resolve_within_root(Path(root), candidate)


def ensure_output_path(path: Path, *, input_paths: Iterable[Path] = ()) -> Path:
    """Validate an explicitly supplied output path without creating a parent."""

    resolved = Path(path).resolve(strict=False)
    for input_path in input_paths:
        if resolved == Path(input_path).resolve(strict=False):
            raise ContractError(
                "input and output paths must be different",
                evidence=[{"path": str(resolved)}],
            )
    parent = resolved.parent
    if not parent.exists() or not parent.is_dir():
        raise ContractError(
            "output parent directory does not exist",
            evidence=[{"path": str(parent)}],
        )
    if parent.is_symlink() and parent.resolve() != parent:
        return resolved
    return resolved


def reject_symlink_escape(root: Path, candidate: Path) -> Path:
    """Resolve a possibly existing path and reject symlink escapes."""

    resolved = resolve_within_root(root, candidate)
    try:
        resolved.relative_to(Path(root).resolve())
    except ValueError as exc:
        raise SecurityViolation(
            "symbolic link escapes the approved root",
            evidence=[
                {
                    "path": str(candidate),
                    "resolved_path": str(resolved),
                    "root": str(Path(root).resolve()),
                }
            ],
        ) from exc
    return resolved
