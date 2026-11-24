"""Controlled evidence helpers for the C13 Hypium adapter."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
import re
import signal
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException


_C13_BUILD_SCRIPT_SHA256 = (
    "510f780f85f68d105292d054791c4fbb"
    "854ab55bd6d9c67481eeb5e83401f04f"
)
_APPROVED_BUILD_TIMEOUT_SECONDS = 3600
_C13_SOURCE_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/"
    "UitestUiWindow.test.ets"
)
_C13_CASE_NODE = "uitestUiWindowTest#testApi9_UiWindow_getBundleName"
_C13_APP_BUNDLE = "com.uitest.acts"
_C13_MODULE_NAME = "entry_test"
_BUILD_TARGET = "ActsUiTest"
_REPORT_RESULT_REL = "result/entry_test.xml"
_STAGED_SOURCE_REL = "source-root"
_BUILD_LOG_REL = "logs/build.log"
_BUILD_RECEIPT_REL = "artifacts/build-execution.json"
_BUILD_MANIFEST_REL = "artifacts/build-manifest.json"
_HAP_MANIFEST_REL = "artifacts/hap-manifest.json"
_STAGE_MANIFEST_REL = "artifacts/stage-manifest.json"
_TASK_LOG_REL = "log/task_log.log"
_DUMP_LAYOUT_REL = "captures/dumpLayout.raw.json"
_CAPTURE_MANIFEST_REL = "captures/dumpLayout.capture.json"
_HAP_NAMES = (
    "ActsUiTest.hap",
    "ActsUiTestScene.hap",
    "ActsUiTestEntry.hap",
)
_REQUIRED_SOURCE_PATHS = (
    ".gn",
    "build.sh",
    "build/hb/main.py",
    "build/scripts/tools_checker.py",
)
_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_PRODUCT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_SAFE_LABEL_RE = re.compile(r"^[A-Za-z0-9*_.:-]{1,128}$")
_RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
_XDEVICE_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?$"
)
_TASK_TIMESTAMP_RE = re.compile(
    r"\[(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)\]"
)
_TASK_TIMESTAMP_CANDIDATE_RE = re.compile(
    r"\[(\d{4}-\d{2}-\d{2}[^\]\r\n]*)\]"
)
_NAIVE_OFFSET_RE = re.compile(r"^(?:Z|[+-]\d{2}:\d{2})$")
_WINDOWS_CREATE_SUSPENDED = 0x00000004
_WINDOWS_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_WINDOWS_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_WINDOWS_JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
_WINDOWS_TH32CS_SNAPTHREAD = 0x00000004
_WINDOWS_THREAD_SUSPEND_RESUME = 0x0002
_TREE_REAP_TIMEOUT_SECONDS = 10.0


class _WindowsJobBasicAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", ctypes.c_uint32),
        ("TotalProcesses", ctypes.c_uint32),
        ("ActiveProcesses", ctypes.c_uint32),
        ("TotalTerminatedProcesses", ctypes.c_uint32),
    ]


class _WindowsJobBasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _WindowsJobIoCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _WindowsJobExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _WindowsJobBasicLimit),
        ("IoInfo", _WindowsJobIoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _WindowsThreadEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ThreadID", ctypes.c_uint32),
        ("th32OwnerProcessID", ctypes.c_uint32),
        ("tpBasePri", ctypes.c_long),
        ("tpDeltaPri", ctypes.c_long),
        ("dwFlags", ctypes.c_uint32),
    ]


class EvidenceError(RuntimeError):
    """A deterministic evidence-helper failure."""


def _is_link_like(path: Path) -> bool:
    try:
        metadata = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(metadata.st_mode):
        return True
    if os.name == "nt" and (
        getattr(metadata, "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        return True
    try:
        predicate = getattr(path, "is_junction", None)
        return bool(predicate()) if callable(predicate) else False
    except (OSError, RuntimeError):
        return True


def _run_directory(run_root: str | Path) -> Path:
    raw = Path(run_root)
    if _is_link_like(raw):
        raise EvidenceError("run root must not be a symlink or junction")
    run = _resolved_directory(str(raw), "run root")
    if _is_link_like(run):
        raise EvidenceError("run root must not be a symlink or junction")
    return run


def _relative_output_parts(relative: object, label: str) -> tuple[str, ...]:
    if not isinstance(relative, str) or not relative:
        raise EvidenceError(f"{label} path is missing")
    normalized = relative.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if (
        pure.is_absolute()
        or not pure.parts
        or ".." in pure.parts
        or re.fullmatch(r"[A-Za-z]:", pure.parts[0]) is not None
    ):
        raise EvidenceError(f"{label} path is invalid: {relative}")
    return tuple(part for part in pure.parts if part not in {"", "."})


def _contained_output_path(
    run_root: Path,
    relative: object,
    label: str,
    *,
    create_parents: bool,
    must_exist: bool,
    directory: bool = False,
) -> Path:
    raw_run = Path(run_root)
    if _is_link_like(raw_run):
        raise EvidenceError("run root must not be a symlink or junction")
    try:
        resolved_run = raw_run.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise EvidenceError(f"run root is missing: {raw_run}") from exc
    if not resolved_run.is_dir():
        raise EvidenceError(f"run root is not a directory: {raw_run}")

    parts = _relative_output_parts(relative, label)
    current = resolved_run
    for index, part in enumerate(parts):
        current = current / part
        final = index == len(parts) - 1
        exists = current.exists()
        linked = _is_link_like(current)
        if linked:
            raise EvidenceError(
                f"{label} uses a symlink or junction and is outside the "
                "allowed output contract"
            )
        if exists:
            if (directory or not final) and not current.is_dir():
                raise EvidenceError(f"{label} parent is not a directory: {current}")
            if final and not directory and current.is_dir():
                raise EvidenceError(f"{label} final path is a directory: {current}")
            continue
        if not final and create_parents:
            current.mkdir()
            if _is_link_like(current) or not current.is_dir():
                raise EvidenceError(
                    f"{label} parent is not a contained directory: {current}"
                )
            continue
        break

    final_path = resolved_run.joinpath(*parts)
    try:
        resolved_final = final_path.resolve(strict=must_exist)
    except (OSError, RuntimeError) as exc:
        raise EvidenceError(f"{label} is missing: {final_path}") from exc
    if not resolved_final.is_relative_to(resolved_run):
        raise EvidenceError(f"{label} escapes the run root: {final_path}")
    if _is_link_like(final_path):
        raise EvidenceError(
            f"{label} final path must not be a symlink or junction"
        )
    if must_exist:
        if directory and not resolved_final.is_dir():
            raise EvidenceError(f"{label} is not a directory: {final_path}")
        if not directory and not resolved_final.is_file():
            raise EvidenceError(f"{label} is not a file: {final_path}")
    return final_path


def _prepare_output_file(
    run_root: Path,
    relative: object,
    label: str,
) -> Path:
    return _contained_output_path(
        run_root,
        relative,
        label,
        create_parents=True,
        must_exist=False,
    )


def _preflight_output_file(
    run_root: Path,
    relative: object,
    label: str,
) -> Path:
    return _contained_output_path(
        run_root,
        relative,
        label,
        create_parents=False,
        must_exist=False,
    )


def _contained_existing_file(
    run_root: Path,
    relative: object,
    label: str,
) -> Path:
    return _contained_output_path(
        run_root,
        relative,
        label,
        create_parents=False,
        must_exist=True,
    )


def _contained_directory(
    run_root: Path,
    relative: object,
    label: str,
    *,
    must_exist: bool,
) -> Path:
    return _contained_output_path(
        run_root,
        relative,
        label,
        create_parents=False,
        must_exist=must_exist,
        directory=True,
    )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _valid_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    )


def _valid_non_boolean_count(value: object) -> bool:
    return type(value) is int and value >= 0


def _valid_timeout_seconds(value: object) -> bool:
    return (
        type(value) in {int, float}
        and math.isfinite(float(value))
        and float(value) > 0
    )


def _canonical_tree_digest(
    root: Path,
    *,
    exclude_top_level_out: bool = False,
) -> tuple[str, int]:
    resolved_root = root.resolve(strict=True)
    records: list[tuple[str, Path]] = []
    for current, directory_names, file_names in os.walk(
        resolved_root,
        topdown=True,
        followlinks=False,
    ):
        current_path = Path(current)
        kept_directories: list[str] = []
        for name in sorted(directory_names):
            if name == ".git":
                continue
            path = current_path / name
            if _is_link_like(path):
                raise EvidenceError(
                    f"source tree uses a symlink or junction: {path}"
                )
            if (
                exclude_top_level_out
                and current_path == resolved_root
                and name == "out"
            ):
                continue
            kept_directories.append(name)
        directory_names[:] = kept_directories
        for name in sorted(file_names):
            if name == ".git":
                continue
            if (
                exclude_top_level_out
                and current_path == resolved_root
                and name == "out"
            ):
                continue
            path = current_path / name
            if _is_link_like(path):
                raise EvidenceError(
                    f"source tree uses a symlink or junction: {path}"
                )
            if not path.is_file():
                raise EvidenceError(
                    f"source tree entry is not a regular file: {path}"
                )
            records.append(
                (path.relative_to(resolved_root).as_posix(), path)
            )

    records.sort(key=lambda item: item[0].encode("utf-8"))
    digest = hashlib.sha256()
    for relative_path, path in records:
        digest.update(relative_path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(path.stat().st_size).encode("ascii"))
        digest.update(b"\0")
        digest.update(_sha256_file(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest(), len(records)


def _validate_expected_tree_digest(value: str) -> str:
    if not _valid_sha256(value):
        raise EvidenceError(
            "expected-tree-sha256 must be a lowercase SHA-256 digest"
        )
    return value


def _timezone_for_offset(value: str) -> timezone:
    if not isinstance(value, str) or _NAIVE_OFFSET_RE.fullmatch(value) is None:
        raise EvidenceError(
            "naive-timestamp-offset must be Z or RFC3339 +HH:MM/-HH:MM"
        )
    if value == "Z":
        return timezone.utc
    hours = int(value[1:3])
    minutes = int(value[4:6])
    if hours > 23 or minutes > 59:
        raise EvidenceError(
            "naive-timestamp-offset must be Z or RFC3339 +HH:MM/-HH:MM"
        )
    delta = timedelta(hours=hours, minutes=minutes)
    if value.startswith("-"):
        delta = -delta
    try:
        return timezone(delta)
    except ValueError as exc:
        raise EvidenceError(
            "naive-timestamp-offset must be Z or RFC3339 +HH:MM/-HH:MM"
        ) from exc


def _resolved_directory(value: str, label: str) -> Path:
    try:
        path = Path(value).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise EvidenceError(f"{label} is missing or inaccessible: {value}") from exc
    if not path.is_dir():
        raise EvidenceError(f"{label} is not a directory: {value}")
    return path


def _safe_file(root: Path, relative: object, label: str) -> Path:
    if not isinstance(relative, str) or not relative:
        raise EvidenceError(f"{label} path is missing")
    pure = PurePosixPath(relative.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts or not pure.parts:
        raise EvidenceError(f"{label} path is invalid: {relative}")
    try:
        resolved_root = root.resolve(strict=True)
        resolved = (resolved_root / pure.as_posix()).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise EvidenceError(f"{label} is missing: {relative}") from exc
    if not resolved.is_relative_to(resolved_root) or not resolved.is_file():
        raise EvidenceError(f"{label} escapes its root: {relative}")
    return resolved


def _validate_run_id(value: str) -> str:
    if _RUN_ID_RE.fullmatch(value) is None:
        raise EvidenceError(
            "run-id must be one safe path component matching "
            "^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$"
        )
    return value


def _validate_product(value: str) -> str:
    if _PRODUCT_RE.fullmatch(value) is None:
        raise EvidenceError("product-name is not a safe path component")
    return value


def _validate_source_layout(root: Path) -> None:
    for relative in _REQUIRED_SOURCE_PATHS:
        path = _safe_file(root, relative, f"source root {relative}")
        if _is_link_like(path):
            raise EvidenceError(
                f"source root {relative} must not be a symlink"
            )
    build_script = _safe_file(root, "build.sh", "source root build.sh")
    if _sha256_file(build_script) != _C13_BUILD_SCRIPT_SHA256:
        raise EvidenceError(
            "source root build.sh does not match the approved C13 bytes"
        )


def _validate_staged_structure(root: Path) -> None:
    for relative in _REQUIRED_SOURCE_PATHS:
        path = _safe_file(root, relative, f"staged source {relative}")
        if _is_link_like(path):
            raise EvidenceError(
                f"staged source {relative} must not be a symlink or junction"
            )


def _validate_source_links(source_root: Path) -> None:
    _canonical_tree_digest(source_root)


def _assert_absent_output_root(
    run_root: Path,
    relative: object,
    label: str,
) -> Path:
    path = _contained_directory(
        run_root,
        relative,
        label,
        must_exist=False,
    )
    if path.exists() or _is_link_like(path):
        raise EvidenceError(
            f"{label} already exists or is prepopulated: {path}"
        )
    return path


def _remove_final_output_link(
    run_root: Path,
    relative: object,
    label: str,
) -> bool:
    parts = _relative_output_parts(relative, label)
    try:
        current = run_root.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise EvidenceError(f"run root is missing: {run_root}") from exc
    for part in parts[:-1]:
        current = current / part
        if _is_link_like(current):
            raise EvidenceError(
                f"{label} uses a symlink or junction outside the allowed "
                "output contract"
            )
        if not current.exists():
            return False
        if not current.is_dir():
            raise EvidenceError(f"{label} parent is not a directory: {current}")
    final = current / parts[-1]
    if not _is_link_like(final):
        return False
    try:
        if final.is_dir() and not final.is_symlink():
            final.rmdir()
        else:
            final.unlink()
    except OSError as exc:
        raise EvidenceError(
            f"{label} symlink or junction could not be removed safely: {final}"
        ) from exc
    return True


def _reject_reused_success_manifests(run_root: Path) -> None:
    reused: list[str] = []
    for relative, label in (
        (_HAP_MANIFEST_REL, "hap manifest"),
        (_BUILD_MANIFEST_REL, "build manifest"),
    ):
        path = _preflight_output_file(run_root, relative, label)
        if not path.exists() and not _is_link_like(path):
            continue
        if not path.is_file() or _is_link_like(path):
            raise EvidenceError(
                f"reused success {label} is not a removable regular file: {path}"
            )
        try:
            path.unlink()
        except OSError as exc:
            raise EvidenceError(
                f"reused success {label} could not be removed safely: {path}"
            ) from exc
        reused.append(relative)
    if reused:
        raise EvidenceError(
            "reused run contained successful manifest paths; removed them "
            "before process launch: "
            + ", ".join(reused)
        )


def _atomic_json(
    run_root: Path,
    relative: object,
    label: str,
    value: Mapping[str, Any],
) -> Path:
    path = _prepare_output_file(run_root, relative, label)
    payload = (
        json.dumps(
            value,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        path = _prepare_output_file(run_root, relative, label)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return path


def _atomic_bytes(
    run_root: Path,
    relative: object,
    label: str,
    payload: bytes,
) -> Path:
    path = _prepare_output_file(run_root, relative, label)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
        path = _prepare_output_file(run_root, relative, label)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return path


def _load_json_file(path: Path, label: str) -> Mapping[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        RecursionError,
    ) as exc:
        raise EvidenceError(f"{label} is not valid JSON: {path}") from exc
    if not isinstance(value, Mapping):
        raise EvidenceError(f"{label} JSON must be an object: {path}")
    return value


def stage_source(
    source_root: str,
    run_root: str,
    expected_tree_sha256: str,
) -> Mapping[str, Any]:
    expected_tree_sha256 = _validate_expected_tree_digest(
        expected_tree_sha256
    )
    raw_source = Path(source_root)
    if _is_link_like(raw_source):
        raise EvidenceError("source root itself must not be a symlink or junction")
    source = _resolved_directory(source_root, "source root")
    _validate_source_layout(source)
    source_output = source / "out"
    if source_output.exists() or _is_link_like(source_output):
        raise EvidenceError(
            "approved source root contains a pre-existing top-level out "
            "directory or link"
        )
    original_digest, original_file_count = _canonical_tree_digest(source)
    if original_digest != expected_tree_sha256:
        raise EvidenceError(
            "source tree digest differs from the independently approved "
            "expected-tree-sha256"
        )

    raw_run = Path(run_root)
    if _is_link_like(raw_run):
        raise EvidenceError("run root itself must not be a symlink or junction")
    run = raw_run.resolve(strict=False)
    if run == source or run.is_relative_to(source):
        raise EvidenceError("run root must be outside the source root")
    run.mkdir(parents=True, exist_ok=True)
    if _is_link_like(run) or not run.is_dir():
        raise EvidenceError(f"run root is not a directory: {run}")
    run = run.resolve(strict=True)

    staged = run / _STAGED_SOURCE_REL
    _preflight_output_file(run, _STAGED_SOURCE_REL, "staged source root")
    if staged.exists() or _is_link_like(staged):
        raise EvidenceError(f"staged source root already exists: {staged}")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".source-root.",
        suffix=".tmp",
        dir=run,
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    temporary.unlink()
    try:
        shutil.copytree(
            source,
            temporary,
            symlinks=False,
            ignore=shutil.ignore_patterns(".git"),
        )
        staged_digest, staged_file_count = _canonical_tree_digest(
            temporary
        )
        if (
            staged_digest != expected_tree_sha256
            or staged_file_count != original_file_count
        ):
            raise EvidenceError(
                "staged source tree digest differs from the approved source tree"
            )
        os.replace(temporary, staged)
    except Exception:
        if temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)
        raise

    build_script = _safe_file(
        staged,
        "build.sh",
        "staged build script",
    )
    manifest = {
        "schema_version": "1.0",
        "manifest_kind": "c13_staged_openharmony_source",
        "source_root": str(source),
        "staged_source_root": _STAGED_SOURCE_REL,
        "source_tree_sha256": expected_tree_sha256,
        "file_count": original_file_count,
        "build_script_sha256": _C13_BUILD_SCRIPT_SHA256,
    }
    if _sha256_file(build_script) != _C13_BUILD_SCRIPT_SHA256:
        raise EvidenceError(
            "staged build.sh does not match the approved C13 bytes"
        )
    _atomic_json(
        run,
        _STAGE_MANIFEST_REL,
        "stage manifest",
        manifest,
    )
    return manifest


def _stage_manifest(
    run: Path,
    *,
    verify_tree_digest: bool,
) -> tuple[Path, Mapping[str, Any]]:
    staged = _contained_directory(
        run,
        _STAGED_SOURCE_REL,
        "staged source root",
        must_exist=True,
    )
    _validate_staged_structure(staged)
    manifest_path = _contained_existing_file(
        run,
        _STAGE_MANIFEST_REL,
        "stage manifest",
    )
    manifest = _load_json_file(manifest_path, "stage manifest")
    source_root = manifest.get("source_root")
    source_tree_sha256 = manifest.get("source_tree_sha256")
    file_count = manifest.get("file_count")
    if (
        set(manifest)
        != {
            "schema_version",
            "manifest_kind",
            "source_root",
            "staged_source_root",
            "source_tree_sha256",
            "file_count",
            "build_script_sha256",
        }
        or
        manifest.get("schema_version") != "1.0"
        or manifest.get("manifest_kind")
        != "c13_staged_openharmony_source"
        or manifest.get("staged_source_root") != _STAGED_SOURCE_REL
        or manifest.get("build_script_sha256") != _C13_BUILD_SCRIPT_SHA256
        or not isinstance(source_root, str)
        or not source_root
        or not _valid_sha256(source_tree_sha256)
        or not _valid_non_boolean_count(file_count)
    ):
        raise EvidenceError("stage manifest is stale or malformed")
    source = _resolved_directory(source_root, "approved source root")
    source_output = source / "out"
    if source_output.exists() or _is_link_like(source_output):
        raise EvidenceError(
            "approved source root contains a top-level out directory or link"
        )
    actual_source_digest, actual_source_count = _canonical_tree_digest(
        source
    )
    if (
        actual_source_digest != source_tree_sha256
        or actual_source_count != file_count
    ):
        raise EvidenceError(
            "approved source tree digest no longer matches the stage manifest"
        )
    if _sha256_file(_safe_file(source, "build.sh", "approved build.sh")) != (
        _C13_BUILD_SCRIPT_SHA256
    ):
        raise EvidenceError("approved source build.sh hash is stale")
    if _sha256_file(
        _contained_existing_file(
            run,
            f"{_STAGED_SOURCE_REL}/build.sh",
            "staged build script",
        )
    ) != _C13_BUILD_SCRIPT_SHA256:
        raise EvidenceError("staged build.sh hash is stale")
    if verify_tree_digest:
        actual_digest, actual_file_count = _canonical_tree_digest(
            staged,
            exclude_top_level_out=True,
        )
        if (
            actual_digest != source_tree_sha256
            or actual_file_count != file_count
        ):
            raise EvidenceError(
                "staged source tree digest no longer matches the stage manifest"
            )
    return staged, manifest


def _logical_build_argv(
    product_name: str,
    build_target: str,
) -> list[str]:
    return [
        "./build.sh",
        "--product-name",
        product_name,
        "--build-target",
        build_target,
    ]


def _process_build_argv(logical_argv: Sequence[str]) -> list[str]:
    if os.name != "nt":
        return list(logical_argv)
    shell = shutil.which("sh")
    if shell is None:
        raise EvidenceError(
            "staged build.sh requires an available POSIX shell"
        )
    return [shell, *logical_argv]


class _WindowsJobOwner:
    def __init__(self) -> None:
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateJobObjectW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_wchar_p,
        ]
        self._kernel32.CreateJobObjectW.restype = ctypes.c_void_p
        self._kernel32.SetInformationJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        self._kernel32.SetInformationJobObject.restype = ctypes.c_int
        self._kernel32.AssignProcessToJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        self._kernel32.AssignProcessToJobObject.restype = ctypes.c_int
        self._kernel32.QueryInformationJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        self._kernel32.QueryInformationJobObject.restype = ctypes.c_int
        self._kernel32.TerminateJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        self._kernel32.TerminateJobObject.restype = ctypes.c_int
        self._kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        self._kernel32.CloseHandle.restype = ctypes.c_int
        self._handle = self._kernel32.CreateJobObjectW(None, None)
        if not self._handle:
            raise self._error("CreateJobObjectW")
        try:
            information = _WindowsJobExtendedLimit()
            information.BasicLimitInformation.LimitFlags = (
                _WINDOWS_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            )
            if not self._kernel32.SetInformationJobObject(
                self._handle,
                _WINDOWS_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(information),
                ctypes.sizeof(information),
            ):
                raise self._error("SetInformationJobObject")
        except Exception:
            self.close()
            raise

    def _error(self, operation: str) -> EvidenceError:
        return EvidenceError(
            f"{operation} failed: {ctypes.WinError(ctypes.get_last_error())}"
        )

    def assign(self, process_handle: int) -> None:
        if not self._kernel32.AssignProcessToJobObject(
            self._handle,
            ctypes.c_void_p(process_handle),
        ):
            raise self._error("AssignProcessToJobObject")

    def active_processes(self) -> int:
        accounting = _WindowsJobBasicAccounting()
        returned = ctypes.c_uint32()
        if not self._kernel32.QueryInformationJobObject(
            self._handle,
            _WINDOWS_JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(accounting),
            ctypes.sizeof(accounting),
            ctypes.byref(returned),
        ):
            raise self._error("QueryInformationJobObject")
        return int(accounting.ActiveProcesses)

    def terminate(self, exit_code: int) -> None:
        if not self._kernel32.TerminateJobObject(
            self._handle,
            exit_code,
        ):
            raise self._error("TerminateJobObject")

    def close(self) -> None:
        handle = getattr(self, "_handle", None)
        if handle:
            if not self._kernel32.CloseHandle(handle):
                raise self._error("CloseHandle(job)")
            self._handle = None


def _windows_process_handle(process: subprocess.Popen[Any]) -> int:
    handle = getattr(process, "_handle", None)
    if handle is None:
        raise EvidenceError("Windows direct build process has no process handle")
    return int(handle)


def _windows_thread_entry() -> tuple[Any, Any, Any]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [
        ctypes.c_uint32,
        ctypes.c_uint32,
    ]
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.Thread32First.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_WindowsThreadEntry),
    ]
    kernel32.Thread32First.restype = ctypes.c_int
    kernel32.Thread32Next.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_WindowsThreadEntry),
    ]
    kernel32.Thread32Next.restype = ctypes.c_int
    kernel32.OpenThread.argtypes = [
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_uint32,
    ]
    kernel32.OpenThread.restype = ctypes.c_void_p
    kernel32.ResumeThread.argtypes = [ctypes.c_void_p]
    kernel32.ResumeThread.restype = ctypes.c_uint32
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    return kernel32, _WindowsThreadEntry, ctypes


def _resume_windows_primary_thread(process_id: int) -> None:
    kernel32, entry_type, ctypes_module = _windows_thread_entry()
    invalid_handle = ctypes_module.c_void_p(-1).value
    deadline = time.monotonic() + 2.0
    while True:
        snapshot = kernel32.CreateToolhelp32Snapshot(
            _WINDOWS_TH32CS_SNAPTHREAD,
            0,
        )
        if not snapshot or int(snapshot) == invalid_handle:
            raise EvidenceError(
                "CreateToolhelp32Snapshot failed: "
                f"{ctypes_module.WinError(ctypes_module.get_last_error())}"
            )
        thread_ids: list[int] = []
        try:
            entry = entry_type()
            entry.dwSize = ctypes_module.sizeof(entry_type)
            present = kernel32.Thread32First(snapshot, ctypes_module.byref(entry))
            while present:
                if entry.th32OwnerProcessID == process_id:
                    thread_ids.append(int(entry.th32ThreadID))
                present = kernel32.Thread32Next(
                    snapshot,
                    ctypes_module.byref(entry),
                )
        finally:
            kernel32.CloseHandle(snapshot)
        if thread_ids:
            if len(thread_ids) != 1:
                raise EvidenceError(
                    "suspended direct build process has an unexpected "
                    "number of initial threads"
                )
            thread = kernel32.OpenThread(
                _WINDOWS_THREAD_SUSPEND_RESUME,
                False,
                thread_ids[0],
            )
            if not thread:
                raise EvidenceError(
                    "OpenThread failed: "
                    f"{ctypes_module.WinError(ctypes_module.get_last_error())}"
                )
            try:
                previous = kernel32.ResumeThread(thread)
                if previous == 0xFFFFFFFF:
                    raise EvidenceError(
                        "ResumeThread failed: "
                        f"{ctypes_module.WinError(ctypes_module.get_last_error())}"
                    )
                if previous != 1:
                    raise EvidenceError(
                        "direct build primary thread was not initially suspended"
                    )
            finally:
                kernel32.CloseHandle(thread)
            return
        if time.monotonic() >= deadline:
            raise EvidenceError(
                "direct build process primary thread did not become available"
            )
        time.sleep(0.02)


def _wait_for_process_exit(
    process: subprocess.Popen[Any],
    timeout_seconds: float,
) -> int:
    try:
        return int(process.wait(timeout=max(0.0, timeout_seconds)))
    except subprocess.TimeoutExpired as exc:
        raise EvidenceError(
            "direct build process did not exit after tree kill"
        ) from exc


def _terminate_direct_process(process: subprocess.Popen[Any]) -> None:
    try:
        if process.poll() is None:
            process.kill()
        _wait_for_process_exit(process, _TREE_REAP_TIMEOUT_SECONDS)
    except (OSError, EvidenceError) as exc:
        raise EvidenceError("direct build process could not be reaped") from exc


def _wait_for_windows_job_empty(
    job: _WindowsJobOwner,
    timeout_seconds: float,
) -> bool:
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    while True:
        if job.active_processes() == 0:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def _run_windows_build_process(
    process_argv: Sequence[str],
    cwd: Path,
    log_handle: Any,
    timeout_seconds: float,
) -> tuple[int, bool]:
    deadline = time.monotonic() + timeout_seconds
    process = subprocess.Popen(
        list(process_argv),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        creationflags=_WINDOWS_CREATE_SUSPENDED,
    )
    job: _WindowsJobOwner | None = None
    assigned = False
    try:
        process_handle = _windows_process_handle(process)
        job = _WindowsJobOwner()
        job.assign(process_handle)
        assigned = True
        _resume_windows_primary_thread(process.pid)
    except Exception as exc:
        if job is not None:
            try:
                job.close()
            except EvidenceError:
                pass
        if not assigned:
            try:
                _terminate_direct_process(process)
            except EvidenceError:
                pass
        elif process.poll() is None:
            try:
                _wait_for_process_exit(process, _TREE_REAP_TIMEOUT_SECONDS)
            except EvidenceError:
                pass
        raise EvidenceError(
            f"build process-tree ownership initialization failed: {exc}"
        ) from exc
    assert job is not None

    timed_out = False
    exit_code: int | None = None
    try:
        try:
            exit_code = int(
                process.wait(timeout=max(0.0, deadline - time.monotonic()))
            )
        except subprocess.TimeoutExpired:
            timed_out = True
            job.terminate(124)
            exit_code = _wait_for_process_exit(
                process,
                _TREE_REAP_TIMEOUT_SECONDS,
            )
        if timed_out:
            if not _wait_for_windows_job_empty(
                job,
                _TREE_REAP_TIMEOUT_SECONDS,
            ):
                raise EvidenceError(
                    "Windows Job Object still owned processes after termination"
                )
        else:
            if not _wait_for_windows_job_empty(
                job,
                max(0.0, deadline - time.monotonic()),
            ):
                timed_out = True
                job.terminate(124)
                _wait_for_process_exit(
                    process,
                    _TREE_REAP_TIMEOUT_SECONDS,
                )
                if not _wait_for_windows_job_empty(
                    job,
                    _TREE_REAP_TIMEOUT_SECONDS,
                ):
                    raise EvidenceError(
                        "Windows Job Object still owned processes after drain timeout"
                    )
    finally:
        job.close()
    if timed_out:
        return 124, True
    assert exit_code is not None
    return exit_code, False


def _posix_process_group_active(process_group: int) -> bool:
    try:
        os.killpg(process_group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _wait_for_posix_group_empty(
    process_group: int,
    timeout_seconds: float,
) -> bool:
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    while True:
        if not _posix_process_group_active(process_group):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def _kill_posix_process_group(process_group: int) -> None:
    try:
        os.killpg(process_group, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError as exc:
        raise EvidenceError(
            f"POSIX build process-group termination failed: {exc}"
        ) from exc


def _run_posix_build_process(
    process_argv: Sequence[str],
    cwd: Path,
    log_handle: Any,
    timeout_seconds: float,
) -> tuple[int, bool]:
    deadline = time.monotonic() + timeout_seconds
    process = subprocess.Popen(
        list(process_argv),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    process_group = int(process.pid)
    if process_group <= 0 or process_group == os.getpgrp():
        _kill_posix_process_group(process_group)
        _terminate_direct_process(process)
        raise EvidenceError(
            "POSIX direct build process did not establish a dedicated group"
        )
    timed_out = False
    exit_code: int | None = None
    try:
        try:
            exit_code = int(
                process.wait(timeout=max(0.0, deadline - time.monotonic()))
            )
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_posix_process_group(process_group)
            exit_code = _wait_for_process_exit(
                process,
                _TREE_REAP_TIMEOUT_SECONDS,
            )
        if timed_out:
            if not _wait_for_posix_group_empty(
                process_group,
                _TREE_REAP_TIMEOUT_SECONDS,
            ):
                raise EvidenceError(
                    "POSIX build process group still had members after kill"
                )
        else:
            if not _wait_for_posix_group_empty(
                process_group,
                max(0.0, deadline - time.monotonic()),
            ):
                timed_out = True
                _kill_posix_process_group(process_group)
                if not _wait_for_posix_group_empty(
                    process_group,
                    _TREE_REAP_TIMEOUT_SECONDS,
                ):
                    raise EvidenceError(
                        "POSIX build process group did not drain after kill"
                    )
    finally:
        if process.poll() is None:
            _kill_posix_process_group(process_group)
            _terminate_direct_process(process)
    if timed_out:
        return 124, True
    assert exit_code is not None
    return exit_code, False


def _run_owned_build_process(
    process_argv: Sequence[str],
    cwd: Path,
    log_handle: Any,
    timeout_seconds: float,
) -> tuple[int, bool]:
    if os.name == "nt":
        return _run_windows_build_process(
            process_argv,
            cwd,
            log_handle,
            timeout_seconds,
        )
    return _run_posix_build_process(
        process_argv,
        cwd,
        log_handle,
        timeout_seconds,
    )


def _load_build_receipt(
    run: Path,
    run_id: str,
    product_name: str,
    build_target: str,
    staged: Path,
    stage_manifest_path: Path,
    stage_manifest: Mapping[str, Any],
) -> tuple[Mapping[str, Any], Path, Mapping[str, Any]]:
    build_log = _contained_existing_file(
        run,
        _BUILD_LOG_REL,
        "real build log",
    )
    receipt_path = _contained_existing_file(
        run,
        _BUILD_RECEIPT_REL,
        "build execution receipt",
    )
    receipt = _load_json_file(receipt_path, "build execution receipt")
    expected_argv = _logical_build_argv(product_name, build_target)
    expected_output_root = (
        staged / "out" / product_name / "packages" / "phone"
    )
    actual_output_root = _contained_directory(
        run,
        f"{_STAGED_SOURCE_REL}/out/{product_name}/packages/phone",
        "build output root",
        must_exist=True,
    )
    staged_build_script = _contained_existing_file(
        run,
        f"{_STAGED_SOURCE_REL}/build.sh",
        "staged build script",
    )
    hap_manifest_path = _contained_existing_file(
        run,
        _HAP_MANIFEST_REL,
        "hap manifest",
    )
    stage_manifest_hash = _sha256_file(stage_manifest_path)
    hap_manifest_hash = _sha256_file(hap_manifest_path)
    hap_manifest = _load_json_file(hap_manifest_path, "hap manifest")
    if (
        set(receipt)
        != {
            "schema_version",
            "receipt_kind",
            "run_id",
            "product_name",
            "build_target",
            "build_argv",
            "build_cwd",
            "source_root",
            "staged_source_root",
            "stage_manifest_path",
            "stage_manifest_sha256",
            "source_tree_sha256",
            "build_script_sha256",
            "build_log_path",
            "build_log_sha256",
            "hap_manifest_path",
            "hap_manifest_sha256",
            "output_root",
            "exit_code",
            "completed",
            "timed_out",
            "timeout_seconds",
        }
        or receipt.get("schema_version") != "1.0"
        or receipt.get("receipt_kind") != "c13_build_execution"
        or receipt.get("run_id") != run_id
        or receipt.get("product_name") != product_name
        or receipt.get("build_target") != build_target
        or receipt.get("build_argv") != expected_argv
        or receipt.get("build_cwd") != str(staged)
        or receipt.get("source_root") != stage_manifest.get("source_root")
        or receipt.get("staged_source_root") != _STAGED_SOURCE_REL
        or receipt.get("stage_manifest_path") != _STAGE_MANIFEST_REL
        or receipt.get("stage_manifest_sha256") != stage_manifest_hash
        or receipt.get("source_tree_sha256")
        != stage_manifest.get("source_tree_sha256")
        or receipt.get("build_script_sha256")
        != _C13_BUILD_SCRIPT_SHA256
        or _sha256_file(staged_build_script) != _C13_BUILD_SCRIPT_SHA256
        or receipt.get("build_log_path") != _BUILD_LOG_REL
        or not _valid_sha256(receipt.get("build_log_sha256"))
        or receipt.get("hap_manifest_path") != _HAP_MANIFEST_REL
        or receipt.get("hap_manifest_sha256") != hap_manifest_hash
        or receipt.get("output_root") != str(expected_output_root.resolve())
        or actual_output_root != expected_output_root.resolve(strict=True)
        or receipt.get("exit_code") != 0
        or receipt.get("completed") is not True
        or receipt.get("timed_out") is not False
        or not _valid_timeout_seconds(receipt.get("timeout_seconds"))
        or receipt.get("timeout_seconds")
        != _APPROVED_BUILD_TIMEOUT_SECONDS
    ):
        raise EvidenceError(
            "build execution receipt is stale, failed, or malformed"
        )
    if receipt.get("build_log_sha256") != _sha256_file(build_log):
        raise EvidenceError("build execution receipt log hash is stale")
    return receipt, build_log, hap_manifest


def _current_hap_records(
    run: Path,
    output_root: Path,
    product_name: str,
    build_target: str,
    run_id: str,
) -> list[dict[str, Any]]:
    output_relative = (
        f"{_STAGED_SOURCE_REL}/out/{product_name}/packages/phone"
    )
    expected_output_root = _contained_directory(
        run,
        output_relative,
        "build output root",
        must_exist=True,
    )
    if expected_output_root != output_root:
        raise EvidenceError("build output root is stale or uncontained")
    records: list[dict[str, Any]] = []
    for name in _HAP_NAMES:
        hap = _contained_existing_file(
            run,
            f"{output_relative}/{name}",
            f"post-build HAP {name}",
        )
        if hap.parent.resolve(strict=True) != output_root:
            raise EvidenceError(f"post-build HAP parent is stale: {hap}")
        records.append(
            {
                "name": name,
                "path": hap.relative_to(run).as_posix(),
                "sha256": _sha256_file(hap),
                "size_bytes": hap.stat().st_size,
                "run_id": run_id,
            }
        )
    return records


def write_build_manifest(
    run_root: str,
    run_id: str,
    product_name: str,
    build_target: str = _BUILD_TARGET,
) -> Mapping[str, Any]:
    run = _run_directory(run_root)
    run_id = _validate_run_id(run_id)
    product_name = _validate_product(product_name)
    if build_target != _BUILD_TARGET:
        raise EvidenceError("build target is not the approved C13 target")
    staged, stage_manifest = _stage_manifest(
        run,
        verify_tree_digest=True,
    )
    source_root = str(stage_manifest["source_root"])
    stage_manifest_path = _contained_existing_file(
        run,
        _STAGE_MANIFEST_REL,
        "stage manifest",
    )
    receipt, build_log, hap_manifest = _load_build_receipt(
        run,
        run_id,
        product_name,
        build_target,
        staged,
        stage_manifest_path,
        stage_manifest,
    )

    output_relative = (
        f"{_STAGED_SOURCE_REL}/out/{product_name}/packages/phone"
    )
    output_root = _contained_directory(
        run,
        output_relative,
        "build output root",
        must_exist=True,
    )
    if str(output_root) != receipt.get("output_root"):
        raise EvidenceError("build output root is stale or uncontained")

    _preflight_output_file(run, _BUILD_MANIFEST_REL, "build manifest")
    hap_records = _current_hap_records(
        run,
        output_root,
        product_name,
        build_target,
        run_id,
    )
    if (
        set(hap_manifest)
        != {
            "schema_version",
            "manifest_kind",
            "run_id",
            "product_name",
            "build_target",
            "output_root",
            "hap_artifacts",
        }
        or hap_manifest.get("schema_version") != "1.0"
        or hap_manifest.get("manifest_kind")
        != "openharmony_hap_artifacts"
        or hap_manifest.get("run_id") != run_id
        or hap_manifest.get("product_name") != product_name
        or hap_manifest.get("build_target") != build_target
        or hap_manifest.get("output_root") != str(output_root)
        or hap_manifest.get("hap_artifacts") != hap_records
    ):
        raise EvidenceError(
            "build execution receipt is stale versus the hap manifest"
        )

    manifest = {
        "schema_version": "1.0",
        "manifest_kind": "openharmony_hap_build",
        "run_id": run_id,
        "product_name": product_name,
        "build_target": build_target,
        "source_root": source_root,
        "staged_source_root": _STAGED_SOURCE_REL,
        "build_argv": _logical_build_argv(product_name, build_target),
        "build_cwd": str(staged),
        "output_root": str(output_root),
        "stage_manifest_path": _STAGE_MANIFEST_REL,
        "stage_manifest_sha256": _sha256_file(stage_manifest_path),
        "source_tree_sha256": stage_manifest["source_tree_sha256"],
        "source_file_count": stage_manifest["file_count"],
        "build_script_sha256": _C13_BUILD_SCRIPT_SHA256,
        "build_receipt_path": _BUILD_RECEIPT_REL,
        "build_receipt_sha256": _sha256_file(
            _contained_existing_file(
                run,
                _BUILD_RECEIPT_REL,
                "build execution receipt",
            )
        ),
        "build_log_path": _BUILD_LOG_REL,
        "build_log_sha256": _sha256_file(build_log),
        "hap_manifest_path": _HAP_MANIFEST_REL,
        "hap_manifest_sha256": receipt["hap_manifest_sha256"],
        "hap_artifacts": hap_records,
        "completed": True,
        "exit_code": 0,
        "timeout_seconds": receipt["timeout_seconds"],
    }
    _atomic_json(
        run,
        _BUILD_MANIFEST_REL,
        "build manifest",
        manifest,
    )
    return manifest


def execute_build(
    run_root: str,
    run_id: str,
    product_name: str,
    build_target: str = _BUILD_TARGET,
    timeout_seconds: float | int = 3600,
) -> tuple[int, Mapping[str, Any] | None]:
    run = _run_directory(run_root)
    run_id = _validate_run_id(run_id)
    product_name = _validate_product(product_name)
    if build_target != _BUILD_TARGET:
        raise EvidenceError("build target is not the approved C13 target")
    if not _valid_timeout_seconds(timeout_seconds):
        raise EvidenceError("timeout-seconds must be a positive finite number")
    staged, stage_manifest = _stage_manifest(
        run,
        verify_tree_digest=True,
    )
    source_root = str(stage_manifest["source_root"])
    output_relative = (
        f"{_STAGED_SOURCE_REL}/out/{product_name}/packages/phone"
    )

    linked_outputs = [
        label
        for relative, label in (
            (_BUILD_LOG_REL, "build log"),
            (_BUILD_RECEIPT_REL, "build execution receipt"),
            (_HAP_MANIFEST_REL, "hap manifest"),
            (_BUILD_MANIFEST_REL, "build manifest"),
        )
        if _remove_final_output_link(run, relative, label)
    ]
    if linked_outputs:
        raise EvidenceError(
            "build output path used a symlink or junction and was rejected: "
            + ", ".join(linked_outputs)
        )
    log_path = _preflight_output_file(run, _BUILD_LOG_REL, "build log")
    _preflight_output_file(
        run,
        _BUILD_RECEIPT_REL,
        "build execution receipt",
    )
    _preflight_output_file(run, _HAP_MANIFEST_REL, "hap manifest")
    _preflight_output_file(run, _BUILD_MANIFEST_REL, "build manifest")
    _reject_reused_success_manifests(run)
    output_root = _assert_absent_output_root(
        run,
        output_relative,
        "build output root",
    )
    expected_output_root = (
        staged / "out" / product_name / "packages" / "phone"
    ).resolve(strict=False)
    if output_root.resolve(strict=False) != expected_output_root:
        raise EvidenceError("build output root is not the approved staged path")
    for name in _HAP_NAMES:
        _preflight_output_file(
            run,
            f"{output_relative}/{name}",
            f"post-build HAP {name}",
        )
    build_script = _contained_existing_file(
        run,
        f"{_STAGED_SOURCE_REL}/build.sh",
        "staged build script",
    )
    if _sha256_file(build_script) != _C13_BUILD_SCRIPT_SHA256:
        raise EvidenceError(
            "staged build.sh changed before process launch; script digest "
            "does not match the approved hash"
        )
    logical_argv = _logical_build_argv(product_name, build_target)
    process_argv = _process_build_argv(logical_argv)
    log_path = _prepare_output_file(run, _BUILD_LOG_REL, "build log")
    timed_out = False
    with log_path.open("wb") as log_handle:
        try:
            exit_code, timed_out = _run_owned_build_process(
                process_argv,
                staged,
                log_handle,
                float(timeout_seconds),
            )
        except OSError as exc:
            log_handle.write(
                f"build process launch failed: {exc}\n".encode(
                    "utf-8",
                    errors="replace",
                )
            )
            raise EvidenceError(f"staged build could not run: {exc}") from exc
        if timed_out:
            log_handle.write(
                (
                    f"build timed out after {timeout_seconds} seconds; "
                    "exit 124\n"
                ).encode("utf-8")
            )
            log_handle.flush()

    if timed_out:
        stage_manifest_path = _contained_existing_file(
            run,
            _STAGE_MANIFEST_REL,
            "stage manifest",
        )
        failed_receipt = {
            "schema_version": "1.0",
            "receipt_kind": "c13_build_execution",
            "run_id": run_id,
            "product_name": product_name,
            "build_target": build_target,
            "build_argv": logical_argv,
            "build_cwd": str(staged),
            "source_root": source_root,
            "staged_source_root": _STAGED_SOURCE_REL,
            "stage_manifest_path": _STAGE_MANIFEST_REL,
            "stage_manifest_sha256": _sha256_file(stage_manifest_path),
            "source_tree_sha256": stage_manifest["source_tree_sha256"],
            "build_script_sha256": _C13_BUILD_SCRIPT_SHA256,
            "build_log_path": _BUILD_LOG_REL,
            "build_log_sha256": _sha256_file(log_path),
            "output_root": str(
                (
                    staged / "out" / product_name / "packages" / "phone"
                ).resolve(strict=False)
            ),
            "exit_code": 124,
            "completed": False,
            "timed_out": True,
            "timeout_seconds": timeout_seconds,
        }
        _atomic_json(
            run,
            _BUILD_RECEIPT_REL,
            "build execution receipt",
            failed_receipt,
        )
        return 124, None
    if (
        exit_code == 0
        and float(timeout_seconds) != _APPROVED_BUILD_TIMEOUT_SECONDS
    ):
        raise EvidenceError(
            "successful build timeout does not match the approved 3600 seconds"
        )
    if exit_code != 0:
        return exit_code, None
    timeout_seconds = _APPROVED_BUILD_TIMEOUT_SECONDS
    staged, stage_manifest = _stage_manifest(
        run,
        verify_tree_digest=True,
    )
    source_root = str(stage_manifest["source_root"])
    if _sha256_file(build_script) != _C13_BUILD_SCRIPT_SHA256:
        raise EvidenceError(
            "staged build.sh changed during the build; script digest does "
            "not match the approved hash"
        )
    output_root = _contained_directory(
        run,
        output_relative,
        "build output root",
        must_exist=True,
    )
    hap_records = _current_hap_records(
        run,
        output_root,
        product_name,
        build_target,
        run_id,
    )
    hap_manifest = {
        "schema_version": "1.0",
        "manifest_kind": "openharmony_hap_artifacts",
        "run_id": run_id,
        "product_name": product_name,
        "build_target": build_target,
        "output_root": str(output_root),
        "hap_artifacts": hap_records,
    }
    hap_manifest_path = _atomic_json(
        run,
        _HAP_MANIFEST_REL,
        "hap manifest",
        hap_manifest,
    )
    stage_manifest_path = _contained_existing_file(
        run,
        _STAGE_MANIFEST_REL,
        "stage manifest",
    )
    receipt = {
        "schema_version": "1.0",
        "receipt_kind": "c13_build_execution",
        "run_id": run_id,
        "product_name": product_name,
        "build_target": build_target,
        "build_argv": logical_argv,
        "build_cwd": str(staged),
        "source_root": source_root,
        "staged_source_root": _STAGED_SOURCE_REL,
        "stage_manifest_path": _STAGE_MANIFEST_REL,
        "stage_manifest_sha256": _sha256_file(stage_manifest_path),
        "source_tree_sha256": stage_manifest["source_tree_sha256"],
        "build_script_sha256": _C13_BUILD_SCRIPT_SHA256,
        "build_log_path": _BUILD_LOG_REL,
        "build_log_sha256": _sha256_file(log_path),
        "hap_manifest_path": _HAP_MANIFEST_REL,
        "hap_manifest_sha256": _sha256_file(hap_manifest_path),
        "output_root": str(output_root),
        "exit_code": 0,
        "completed": True,
        "timed_out": False,
        "timeout_seconds": timeout_seconds,
    }
    _atomic_json(
        run,
        _BUILD_RECEIPT_REL,
        "build execution receipt",
        receipt,
    )
    manifest = write_build_manifest(
        str(run),
        run_id,
        product_name,
        build_target,
    )
    return 0, manifest


def _parse_rfc3339(value: str, label: str) -> datetime:
    if _RFC3339_RE.fullmatch(value) is None:
        raise EvidenceError(f"{label} is not a valid RFC3339 timestamp")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise EvidenceError(f"{label} is not a valid timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise EvidenceError(f"{label} must include a timezone")
    return parsed


def _parse_xml_timestamp(
    value: str,
    label: str,
    naive_timestamp_offset: str,
) -> datetime:
    naive_timezone = _timezone_for_offset(naive_timestamp_offset)
    if _XDEVICE_TIMESTAMP_RE.fullmatch(value) is None:
        raise EvidenceError(
            f"{label} is not a full date-time timestamp: {value}"
        )
    candidate = value.replace(" ", "T", 1)
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise EvidenceError(
            f"{label} is not a valid timestamp: {value}"
        ) from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=naive_timezone)
    return parsed


def _xml_run_interval(
    run_root: Path,
    run_id: str,
    naive_timestamp_offset: str,
) -> tuple[datetime, datetime]:
    result_rel = f"reports/{run_id}/{_REPORT_RESULT_REL}"
    result_path = _safe_file(run_root, result_rel, "run result XML")
    try:
        data = result_path.read_bytes()
        upper = data.upper()
        if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
            raise EvidenceError("run result XML contains a forbidden declaration")
        root = DefusedET.fromstring(data)
    except EvidenceError:
        raise
    except (
        DefusedXmlException,
        ParseError,
        LookupError,
        OSError,
        ValueError,
    ) as exc:
        raise EvidenceError("run result XML is malformed") from exc
    start = root.attrib.get("starttime")
    end = root.attrib.get("endtime")
    if not start or not end:
        raise EvidenceError(
            "run interval is missing; pass started-at and finished-at"
        )
    started = _parse_xml_timestamp(
        start,
        "run starttime",
        naive_timestamp_offset,
    )
    finished = _parse_xml_timestamp(
        end,
        "run endtime",
        naive_timestamp_offset,
    )
    if finished <= started:
        raise EvidenceError("run interval timestamps are not increasing")
    return started, finished


def _normalise_utc(value: datetime) -> str:
    normalized = value.astimezone(timezone.utc)
    if normalized.microsecond:
        return normalized.isoformat(timespec="microseconds").replace(
            "+00:00",
            "Z",
        )
    return normalized.isoformat(timespec="seconds").replace("+00:00", "Z")


def _task_timestamp(
    task_text: str,
    marker_index: int,
    naive_timestamp_offset: str,
) -> datetime:
    line_start = task_text.rfind("\n", 0, marker_index) + 1
    marker_prefix = task_text[line_start:marker_index]
    candidates = list(_TASK_TIMESTAMP_CANDIDATE_RE.finditer(marker_prefix))
    if len(candidates) != 1:
        raise EvidenceError(
            "task log dumpLayout marker line must contain exactly one "
            "full timestamp for captured_at"
        )
    candidate = candidates[0].group(1)
    if _TASK_TIMESTAMP_RE.fullmatch(f"[{candidate}]") is None:
        raise EvidenceError(
            "task log dumpLayout marker-line timestamp is malformed: "
            f"cannot bind captured_at from {candidate}"
        )
    return _parse_xml_timestamp(
        candidate,
        "task-log captured_at marker timestamp",
        naive_timestamp_offset,
    )


def _extract_json_object(text: str, start: int) -> str | None:
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        character = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
            if depth < 0:
                return None
    return None


def _valid_dump_node(value: object) -> bool:
    try:
        return _valid_dump_node_recursive(value)
    except RecursionError:
        return False


def _valid_dump_node_recursive(value: object) -> bool:
    if not isinstance(value, Mapping):
        return False
    attributes = value.get("attributes")
    children = value.get("children")
    return (
        isinstance(attributes, Mapping)
        and isinstance(children, list)
        and all(_valid_dump_node_recursive(child) for child in children)
    )


def _bundle_names(value: Mapping[str, Any]) -> list[str]:
    result: list[str] = []
    attributes = value.get("attributes")
    if isinstance(attributes, Mapping):
        bundle = attributes.get("bundleName")
        if isinstance(bundle, str) and bundle:
            result.append(bundle)
    children = value.get("children")
    if isinstance(children, list):
        for child in children:
            if isinstance(child, Mapping):
                result.extend(_bundle_names(child))
    return result


def _extract_dump_layout(task_text: str, task_log_rel: str) -> Mapping[str, Any]:
    marker = re.search(r"uitest\s+dumpLayout", task_text, re.IGNORECASE)
    if marker is None:
        raise EvidenceError(
            f"task log {task_log_rel} does not contain uitest dumpLayout"
        )
    malformed = False
    for match in re.finditer(r"\{", task_text[marker.end() :]):
        start = marker.end() + match.start()
        candidate = _extract_json_object(task_text, start)
        if candidate is None:
            malformed = True
            continue
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            malformed = True
            continue
        except RecursionError:
            malformed = True
            break
        if (
            isinstance(value, Mapping)
            and set(value) == {"attributes", "children"}
            and _valid_dump_node(value)
        ):
            return value
    suffix = " with malformed JSON" if malformed else ""
    raise EvidenceError(
        f"task log {task_log_rel} does not contain a valid dumpLayout JSON object"
        f"{suffix}"
    )


def capture_dump_layout(
    run_root: str,
    run_id: str,
    device_id_masked: str,
    case_node: str,
    bundle_name: str,
    module_name: str,
    started_at: str | None,
    finished_at: str | None,
    naive_timestamp_offset: str,
) -> Mapping[str, Any]:
    run = _run_directory(run_root)
    run_id = _validate_run_id(run_id)
    _timezone_for_offset(naive_timestamp_offset)
    if _SAFE_LABEL_RE.fullmatch(device_id_masked) is None:
        raise EvidenceError("device-id-masked is not a safe label")
    if case_node != _C13_CASE_NODE:
        raise EvidenceError("case-node is not the approved C13 case")
    if module_name != _C13_MODULE_NAME:
        raise EvidenceError("module-name is not the approved C13 module")
    if _SAFE_LABEL_RE.fullmatch(bundle_name) is None:
        raise EvidenceError("bundle-name is not a safe bundle identifier")
    task_log_rel = f"reports/{run_id}/{_TASK_LOG_REL}"
    task_log = _safe_file(run, task_log_rel, "task log")
    try:
        task_text = task_log.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EvidenceError(f"task log is unreadable: {task_log_rel}") from exc

    marker = re.search(r"uitest\s+dumpLayout", task_text, re.IGNORECASE)
    if marker is None:
        raise EvidenceError(
            f"task log {task_log_rel} does not contain uitest dumpLayout"
        )
    captured = _task_timestamp(
        task_text,
        marker.start(),
        naive_timestamp_offset,
    )
    if (started_at is None) != (finished_at is None):
        raise EvidenceError("started-at and finished-at must be supplied together")
    if started_at is None and finished_at is None:
        started, finished = _xml_run_interval(
            run,
            run_id,
            naive_timestamp_offset,
        )
    else:
        assert started_at is not None and finished_at is not None
        started = _parse_rfc3339(started_at, "started-at")
        finished = _parse_rfc3339(finished_at, "finished-at")
    if finished <= started or not started <= captured <= finished:
        raise EvidenceError(
            "task-log captured_at timestamp is outside the current run interval"
        )

    payload = _extract_dump_layout(task_text, task_log_rel)
    observed_names = _bundle_names(payload)
    if not observed_names:
        raise EvidenceError("dumpLayout JSON has no observable bundleName")
    observed = (
        bundle_name
        if bundle_name in observed_names
        else observed_names[0]
    )
    _preflight_output_file(run, _DUMP_LAYOUT_REL, "raw dump layout")
    _preflight_output_file(run, _CAPTURE_MANIFEST_REL, "capture manifest")
    raw_path = run / _DUMP_LAYOUT_REL
    capture_path = run / _CAPTURE_MANIFEST_REL
    raw_payload = (
        json.dumps(
            payload,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    raw_path = _atomic_bytes(
        run,
        _DUMP_LAYOUT_REL,
        "raw dump layout",
        raw_payload.encode("utf-8"),
    )
    capture_manifest = {
        "schema_version": "1.0",
        "manifest_kind": "uitest_dump_layout_capture",
        "tool": "uitest dumpLayout",
        "run_id": run_id,
        "device_id_masked": device_id_masked,
        "bundle_name": _C13_APP_BUNDLE,
        "module_name": module_name,
        "case_node": case_node,
        "task_log_path": task_log_rel,
        "task_log_sha256": _sha256_file(task_log),
        "raw_path": _DUMP_LAYOUT_REL,
        "raw_sha256": _sha256_file(raw_path),
        "captured_at": _normalise_utc(captured),
        "naive_timestamp_offset": naive_timestamp_offset,
        "query": {
            "operation": "findWindow",
            "bundle_name": bundle_name,
        },
        "observation": {
            "bundle_name": observed,
        },
        "assertion": {
            "expected": bundle_name,
            "actual": observed,
            "passed": observed == bundle_name,
        },
    }
    _atomic_json(
        run,
        _CAPTURE_MANIFEST_REL,
        "capture manifest",
        capture_manifest,
    )
    return capture_manifest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m autotest_workflow.adapters.hypium_evidence",
        description="Controlled C13 evidence helpers.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True)

    stage = commands.add_parser(
        "stage",
        help="Validate and copy an approved source tree.",
        allow_abbrev=False,
    )
    stage.add_argument("--source-root", required=True)
    stage.add_argument("--run-root", required=True)
    stage.add_argument("--expected-tree-sha256", required=True)

    build = commands.add_parser(
        "build",
        help="Run the staged build, capture logs, and gate manifests on exit/HAPs.",
        allow_abbrev=False,
    )
    build.add_argument("--run-root", required=True)
    build.add_argument("--run-id", required=True)
    build.add_argument("--product-name", required=True)
    build.add_argument("--build-target", default=_BUILD_TARGET)
    build.add_argument(
        "--timeout-seconds",
        type=float,
        default=3600,
    )

    manifest = commands.add_parser(
        "build-manifest",
        help="Hash post-build HAPs and write build manifests.",
        allow_abbrev=False,
    )
    manifest.add_argument("--run-root", required=True)
    manifest.add_argument("--run-id", required=True)
    manifest.add_argument("--product-name", required=True)
    manifest.add_argument("--build-target", default=_BUILD_TARGET)

    capture = commands.add_parser(
        "capture",
        help="Extract the UI tree from a completed task log.",
        allow_abbrev=False,
    )
    capture.add_argument("--run-root", required=True)
    capture.add_argument("--run-id", required=True)
    capture.add_argument("--device-id-masked", required=True)
    capture.add_argument("--case-node", required=True)
    capture.add_argument("--bundle-name", required=True)
    capture.add_argument("--module-name", required=True)
    capture.add_argument("--started-at")
    capture.add_argument("--finished-at")
    capture.add_argument("--naive-timestamp-offset", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "stage":
            value = stage_source(
                arguments.source_root,
                arguments.run_root,
                arguments.expected_tree_sha256,
            )
        elif arguments.command == "build":
            return_code, value = execute_build(
                arguments.run_root,
                arguments.run_id,
                arguments.product_name,
                arguments.build_target,
                arguments.timeout_seconds,
            )
            if return_code != 0:
                print(
                    f"error: staged build exited with code {return_code}",
                    file=sys.stderr,
                )
                return return_code
        elif arguments.command == "build-manifest":
            value = write_build_manifest(
                arguments.run_root,
                arguments.run_id,
                arguments.product_name,
                arguments.build_target,
            )
        elif arguments.command == "capture":
            value = capture_dump_layout(
                arguments.run_root,
                arguments.run_id,
                arguments.device_id_masked,
                arguments.case_node,
                arguments.bundle_name,
                arguments.module_name,
                arguments.started_at,
                arguments.finished_at,
                arguments.naive_timestamp_offset,
            )
        else:
            parser.error("a controlled command is required")
            return 2
    except ParseError:
        print("error: malformed XML input", file=sys.stderr)
        return 2
    except (
        EvidenceError,
        LookupError,
        OSError,
        RecursionError,
        ValueError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(value, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "capture_dump_layout",
    "execute_build",
    "main",
    "stage_source",
    "write_build_manifest",
]
