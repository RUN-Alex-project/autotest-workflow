from __future__ import annotations

import builtins
import io
import json
import os
import subprocess
from pathlib import Path
from typing import Any


_ORIGINAL_BUILTIN_OPEN = builtins.open
_ORIGINAL_IO_OPEN = io.open
_ORIGINAL_OS_OPEN = os.open
_ORIGINAL_PATH_OPEN = Path.open
_ORIGINAL_READ_TEXT = Path.read_text
_ORIGINAL_READ_BYTES = Path.read_bytes
_ORIGINAL_POPEN = subprocess.Popen
_LOG_PATH = os.environ.get("READ_PROBE_LOG")


if _LOG_PATH:
    try:
        with _ORIGINAL_BUILTIN_OPEN(
            _LOG_PATH,
            "a",
            encoding="utf-8",
        ):
            pass
    except OSError:
        pass


def _path_record(file: Any) -> tuple[str, str] | None:
    if isinstance(file, int):
        return None
    try:
        raw_path = os.fsdecode(os.fspath(file))
    except TypeError:
        return None
    absolute = os.path.abspath(raw_path)
    resolved = os.path.realpath(absolute)
    return absolute, resolved


def _mode_reads(mode: str) -> bool:
    return "r" in mode or "+" in mode


def _record(operation: str, path_record: tuple[str, str] | None) -> None:
    if not _LOG_PATH or path_record is None:
        return
    absolute, resolved = path_record
    record = {
        "operation": operation,
        "path": absolute,
        "resolved_path": resolved,
        "pid": os.getpid(),
    }
    try:
        with _ORIGINAL_BUILTIN_OPEN(
            _LOG_PATH,
            "a",
            encoding="utf-8",
        ) as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except OSError:
        pass


def _argv_list(command: Any) -> list[str]:
    if isinstance(command, (str, bytes, os.PathLike)):
        return [os.fsdecode(os.fspath(command))]
    try:
        return [os.fsdecode(os.fspath(part)) for part in command]
    except TypeError:
        return [str(command)]


def _record_process(
    operation: str,
    command: Any,
    *,
    executable: Any = None,
    cwd: Any = None,
    shell: Any = None,
) -> None:
    if not _LOG_PATH:
        return
    record = {
        "event_type": "process",
        "operation": operation,
        "argv": _argv_list(command),
        "executable": (
            os.fsdecode(os.fspath(executable))
            if executable is not None
            else None
        ),
        "cwd": (
            os.fsdecode(os.fspath(cwd))
            if cwd is not None
            else None
        ),
        "shell": shell,
        "pid": os.getpid(),
    }
    try:
        with _ORIGINAL_BUILTIN_OPEN(
            _LOG_PATH,
            "a",
            encoding="utf-8",
        ) as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except OSError:
        pass


def _wrapped_open(original: Any, operation: str) -> Any:
    def wrapper(file: Any, *args: Any, **kwargs: Any) -> Any:
        mode = kwargs.get("mode", args[0] if args else "r")
        if isinstance(mode, str) and _mode_reads(mode):
            _record(operation, _path_record(file))
        return original(file, *args, **kwargs)

    return wrapper


def _wrapped_path_open(
    self: Path,
    mode: str = "r",
    buffering: int = -1,
    encoding: str | None = None,
    errors: str | None = None,
    newline: str | None = None,
) -> Any:
    if _mode_reads(mode):
        _record("pathlib.Path.open", _path_record(self))
    return _ORIGINAL_PATH_OPEN(
        self,
        mode,
        buffering,
        encoding,
        errors,
        newline,
    )


def _wrapped_read_text(self: Path, *args: Any, **kwargs: Any) -> str:
    _record("pathlib.Path.read_text", _path_record(self))
    return _ORIGINAL_READ_TEXT(self, *args, **kwargs)


def _wrapped_read_bytes(self: Path) -> bytes:
    _record("pathlib.Path.read_bytes", _path_record(self))
    return _ORIGINAL_READ_BYTES(self)


def _wrapped_os_open(
    path: Any,
    flags: int,
    mode: int = 0o777,
    *,
    dir_fd: int | None = None,
) -> int:
    access_mode = getattr(os, "O_ACCMODE", None)
    reads = (
        (flags & access_mode) != os.O_WRONLY
        if access_mode is not None
        else not (
            flags & os.O_WRONLY
            and not flags & getattr(os, "O_RDWR", 0)
        )
    )
    if reads:
        _record("os.open", _path_record(path))
    if dir_fd is None:
        return _ORIGINAL_OS_OPEN(path, flags, mode)
    return _ORIGINAL_OS_OPEN(path, flags, mode, dir_fd=dir_fd)


class _RecordingPopen(_ORIGINAL_POPEN):
    def __init__(self, args: Any, *popen_args: Any, **popen_kwargs: Any) -> None:
        _record_process(
            "subprocess.Popen",
            args,
            executable=popen_kwargs.get("executable"),
            cwd=popen_kwargs.get("cwd"),
            shell=popen_kwargs.get("shell"),
        )
        super().__init__(args, *popen_args, **popen_kwargs)


def _wrapped_spawn(original: Any, operation: str) -> Any:
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        command = args[2] if len(args) > 2 else args
        executable = args[1] if len(args) > 1 else kwargs.get("path")
        _record_process(
            operation,
            command,
            executable=executable,
        )
        return original(*args, **kwargs)

    return wrapper


def _wrapped_system(command: str) -> int:
    _record_process("os.system", command, shell=True)
    return _ORIGINAL_OS_SYSTEM(command)


def _wrapped_posix_spawn(original: Any, operation: str) -> Any:
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        path = args[1] if len(args) > 1 else kwargs.get("path")
        command = args[3] if len(args) > 3 else kwargs.get("argv")
        _record_process(
            operation,
            command if command is not None else path,
            executable=path,
        )
        return original(*args, **kwargs)

    return wrapper


builtins.open = _wrapped_open(_ORIGINAL_BUILTIN_OPEN, "builtins.open")
io.open = _wrapped_open(_ORIGINAL_IO_OPEN, "io.open")
Path.open = _wrapped_path_open
Path.read_text = _wrapped_read_text
Path.read_bytes = _wrapped_read_bytes
os.open = _wrapped_os_open

_ORIGINAL_OS_SYSTEM = os.system
os.system = _wrapped_system

for _name in (
    "spawnv",
    "spawnve",
    "spawnl",
    "spawnle",
    "spawnvp",
    "spawnvpe",
):
    if hasattr(os, _name):
        setattr(
            os,
            _name,
            _wrapped_spawn(getattr(os, _name), f"os.{_name}"),
        )

for _name in ("posix_spawn", "posix_spawnp"):
    if hasattr(os, _name):
        setattr(
            os,
            _name,
            _wrapped_posix_spawn(getattr(os, _name), f"os.{_name}"),
        )

if hasattr(os, "startfile"):
    _ORIGINAL_STARTFILE = os.startfile

    def _wrapped_startfile(path: Any, *args: Any, **kwargs: Any) -> Any:
        _record_process("os.startfile", path)
        return _ORIGINAL_STARTFILE(path, *args, **kwargs)

    os.startfile = _wrapped_startfile

subprocess.Popen = _RecordingPopen
