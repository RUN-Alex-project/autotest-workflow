"""Strict in-memory ZIP handling for untrusted XMind archives."""

from __future__ import annotations

import io
import os
import re
import stat
import zipfile
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Mapping

from autotest_workflow.contracts.errors import ContractError, SecurityViolation
from autotest_workflow.io.hashes import sha256_bytes

MAX_ARCHIVE_CONTAINER_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 2_000
MAX_MEMBER_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
MAX_MEMBER_NAME_BYTES = 512
MAX_COMPRESSION_RATIO = 100
READ_CHUNK_BYTES = 1024 * 1024
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)

_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:")


@dataclass(frozen=True)
class SafeZipSnapshot:
    members: dict[str, bytes]
    entries: tuple[str, ...]
    source_sha256: str


def _archive_contract_error(message: str, *, path: Path | None = None) -> ContractError:
    evidence = [] if path is None else [{"path": str(path)}]
    return ContractError(
        message,
        stage="ARCHIVE",
        evidence=evidence,
        required_action="Provide a complete, unmodified XMind ZIP archive",
    )


def _archive_security_error(
    message: str,
    *,
    member: str | None = None,
    path: Path | None = None,
) -> SecurityViolation:
    evidence: list[dict[str, object]] = []
    if path is not None:
        evidence.append({"path": str(path)})
    if member is not None:
        evidence.append({"member": member})
    return SecurityViolation(
        message,
        stage="ARCHIVE",
        evidence=evidence,
    )


def _validated_member_name(info: zipfile.ZipInfo) -> str:
    name = info.orig_filename
    if "\x00" in name:
        raise _archive_security_error(
            "ZIP member name contains a NUL byte",
            member=repr(name),
        )
    if len(name.encode("utf-8", errors="surrogatepass")) > MAX_MEMBER_NAME_BYTES:
        raise _archive_security_error(
            "ZIP member name exceeds the supported length",
            member=name,
        )
    normalized = name.replace("\\", "/")
    if normalized.startswith(("/", "//")) or _DRIVE_PATH_RE.match(normalized):
        raise _archive_security_error(
            "ZIP member uses an absolute path",
            member=name,
        )
    parts = normalized.split("/")
    if any(part == ".." for part in parts):
        raise _archive_security_error(
            "ZIP member contains parent-directory traversal",
            member=name,
        )
    if any(part in {"", "."} for part in parts):
        raise _archive_security_error(
            "ZIP member path is not a canonical relative file path",
            member=name,
        )
    return normalized


def _read_bounded_stream(
    stream: BinaryIO,
    *,
    source_path: Path | None,
) -> bytes:
    content = bytearray()
    read_limit = MAX_ARCHIVE_CONTAINER_BYTES + 1
    while len(content) < read_limit:
        chunk = stream.read(min(READ_CHUNK_BYTES, read_limit - len(content)))
        if not chunk:
            break
        content.extend(chunk)
    if len(content) > MAX_ARCHIVE_CONTAINER_BYTES:
        raise _archive_security_error(
            "XMind archive exceeds the compressed-container size limit",
            path=source_path,
        )
    return bytes(content)


def _read_source_snapshot(source: Path | bytes) -> bytes:
    if not isinstance(source, Path):
        if len(source) > MAX_ARCHIVE_CONTAINER_BYTES:
            raise _archive_security_error(
                "XMind archive exceeds the compressed-container size limit",
            )
        return bytes(source)

    try:
        path_metadata = source.stat()
        if not stat.S_ISREG(path_metadata.st_mode):
            raise _archive_contract_error(
                "XMind input is not a regular file",
                path=source,
            )
        with source.open("rb") as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode):
                raise _archive_contract_error(
                    "XMind input is not a regular file",
                    path=source,
                )
            if metadata.st_size > MAX_ARCHIVE_CONTAINER_BYTES:
                raise _archive_security_error(
                    "XMind archive exceeds the compressed-container size limit",
                    path=source,
                )
            content = _read_bounded_stream(stream, source_path=source)
            final_metadata = os.fstat(stream.fileno())
    except SecurityViolation:
        raise
    except ContractError:
        raise
    except OSError as exc:
        raise _archive_contract_error(
            "XMind input does not exist or cannot be read",
            path=source,
        ) from exc

    if (
        final_metadata.st_size != metadata.st_size
        or len(content) != metadata.st_size
    ):
        raise _archive_security_error(
            "XMind input changed while its archive snapshot was being read",
            path=source,
        )
    return content


def _validate_member_metadata(
    info: zipfile.ZipInfo,
    *,
    source_path: Path | None,
) -> str:
    if info.is_dir() or info.external_attr & 0x10:
        raise _archive_security_error(
            "XMind archive contains a directory entry",
            member=info.orig_filename,
            path=source_path,
        )
    if info.flag_bits & 0x1:
        raise _archive_security_error(
            "encrypted XMind archive members are not allowed",
            member=info.orig_filename,
            path=source_path,
        )

    unix_mode = info.external_attr >> 16
    file_type = stat.S_IFMT(unix_mode)
    if file_type == stat.S_IFLNK:
        raise _archive_security_error(
            "symbolic-link XMind archive members are not allowed",
            member=info.orig_filename,
            path=source_path,
        )
    if file_type not in {0, stat.S_IFREG}:
        raise _archive_security_error(
            "XMind archive contains an unsupported special-file member",
            member=info.orig_filename,
            path=source_path,
        )
    return _validated_member_name(info)


def _read_member_bytes(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    member: str,
    source_path: Path | None,
) -> bytes:
    content = bytearray()
    try:
        with archive.open(info, "r") as handle:
            while True:
                remaining = info.file_size - len(content)
                chunk = handle.read(min(READ_CHUNK_BYTES, remaining + 1))
                if not chunk:
                    break
                content.extend(chunk)
                if len(content) > info.file_size:
                    raise _archive_security_error(
                        "XMind archive member expands beyond its declared size",
                        member=member,
                        path=source_path,
                    )
    except (
        NotImplementedError,
        RuntimeError,
        zipfile.BadZipFile,
        zlib.error,
    ) as exc:
        raise _archive_contract_error(
            f"XMind archive member cannot be decoded: {exc}",
            path=source_path,
        ) from exc

    if len(content) != info.file_size:
        raise _archive_contract_error(
            "XMind archive member is truncated or has an invalid size",
            path=source_path,
        )
    return bytes(content)


def read_safe_zip_snapshot(
    source: Path | bytes,
) -> SafeZipSnapshot:
    """Read one bounded immutable archive snapshot and validate every member."""

    source_path = Path(source) if isinstance(source, Path) else None
    snapshot = _read_source_snapshot(source)
    digest = sha256_bytes(snapshot)

    try:
        with io.BytesIO(snapshot) as stream:
            with zipfile.ZipFile(stream) as archive:
                infos = archive.infolist()
                if not infos:
                    raise _archive_contract_error(
                        "XMind archive is empty",
                        path=source_path,
                    )
                if len(infos) > MAX_ARCHIVE_MEMBERS:
                    raise _archive_security_error(
                        "XMind archive contains too many members",
                        path=source_path,
                    )

                names: list[str] = []
                seen_casefold: dict[str, str] = {}
                total_uncompressed = 0
                for info in infos:
                    normalized = _validate_member_metadata(
                        info,
                        source_path=source_path,
                    )
                    folded = normalized.casefold()
                    previous = seen_casefold.get(folded)
                    if previous is not None:
                        raise _archive_security_error(
                            "XMind archive contains case-colliding member names",
                            member=f"{previous} / {normalized}",
                            path=source_path,
                        )
                    seen_casefold[folded] = normalized
                    if (
                        info.file_size < 0
                        or info.file_size > MAX_MEMBER_UNCOMPRESSED_BYTES
                    ):
                        raise _archive_security_error(
                            "XMind archive member exceeds the uncompressed size limit",
                            member=normalized,
                            path=source_path,
                        )
                    if info.file_size > 0 and (
                        info.compress_size <= 0
                        or info.file_size > info.compress_size * MAX_COMPRESSION_RATIO
                    ):
                        raise _archive_security_error(
                            "XMind archive member exceeds the compression-ratio limit",
                            member=normalized,
                            path=source_path,
                        )
                    total_uncompressed += info.file_size
                    if total_uncompressed > MAX_TOTAL_UNCOMPRESSED_BYTES:
                        raise _archive_security_error(
                            "XMind archive exceeds the total uncompressed size limit",
                            path=source_path,
                        )
                    names.append(normalized)

                members: dict[str, bytes] = {}
                extracted_total = 0
                for info, normalized in zip(infos, names, strict=True):
                    content = _read_member_bytes(
                        archive,
                        info,
                        member=normalized,
                        source_path=source_path,
                    )
                    extracted_total += len(content)
                    if extracted_total > MAX_TOTAL_UNCOMPRESSED_BYTES:
                        raise _archive_security_error(
                            "XMind archive exceeds the total uncompressed size limit",
                            path=source_path,
                        )
                    members[normalized] = content
                return SafeZipSnapshot(
                    members=members,
                    entries=tuple(sorted(names, key=str.casefold)),
                    source_sha256=digest,
                )
    except SecurityViolation:
        raise
    except ContractError:
        raise
    except (zipfile.BadZipFile, EOFError, OSError, ValueError) as exc:
        raise _archive_contract_error(
            f"XMind input is not a valid ZIP archive: {exc}",
            path=source_path,
        ) from exc


def read_safe_zip(
    source: Path | bytes,
) -> tuple[dict[str, bytes], list[str]]:
    """Preserve the existing member-map API over the shared safe snapshot."""

    snapshot = read_safe_zip_snapshot(source)
    return snapshot.members, list(snapshot.entries)


def build_deterministic_zip(
    members: Mapping[str, bytes],
    *,
    compression: int = zipfile.ZIP_DEFLATED,
) -> bytes:
    """Build a deterministic ZIP without writing intermediate files."""

    ordered = OrderedDict(sorted(members.items(), key=lambda item: item[0].casefold()))
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in ordered.items():
            info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
            info.compress_type = compression
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return output.getvalue()
