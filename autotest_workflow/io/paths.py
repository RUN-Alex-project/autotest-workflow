"""Path and text helpers shared by CLI implementations."""

from __future__ import annotations

from pathlib import Path


def normalized_path(path: Path) -> str:
    return Path(path).resolve().as_posix()


def read_utf8(path: Path) -> str:
    return Path(path).read_bytes().decode("utf-8-sig", errors="strict")


def write_text_normalized(path: Path, text: str) -> None:
    from .atomic import atomic_write_text

    atomic_write_text(path, text, ensure_trailing_newline=True)
