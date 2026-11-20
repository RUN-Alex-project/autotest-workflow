"""Evidence construction, masking, and single-read file hashing."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

from autotest_workflow.io.hashes import sha256_bytes
from autotest_workflow.security.redaction import REDACTED, redact_text


_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)(?P<prefix>[\"']?(?:password|passwd|secret|token|"
    r"access[_-]?token|refresh[_-]?token|api[_-]?key|private[_-]?key|"
    r"credential|credentials|authorization)[\"']?\s*[:=]\s*)"
    r"(?P<value>(?![|>][+-]?[ \t]*(?:\r?\n|$))[^\r\n]{1,2048})"
)
_SECRET_MULTILINE_RE = re.compile(
    r"(?im)(?P<prefix>[\"']?(?:password|passwd|secret|token|"
    r"access[_-]?token|refresh[_-]?token|api[_-]?key|private[_-]?key|"
    r"credential|credentials|authorization)[\"']?\s*[:=]\s*"
    r"[|>][+-]?[ \t]*(?:\r?\n|$))"
    r"(?P<block>(?:[ \t]+[^\r\n]*(?:\r?\n|$))*)"
)
_SECRET_QUOTED_MULTILINE_RE = re.compile(
    r"(?ims)^(?P<prefix>[\"']?(?:password|passwd|secret|token|"
    r"access[_-]?token|refresh[_-]?token|api[_-]?key|private[_-]?key|"
    r"credential|credentials|authorization)[\"']?[ \t]*[:=][ \t]*[\"'])"
    r"(?P<body>[^\r\n]*(?:\r?\n).*?)"
    r"(?:(?P<closing>[\"'])[ \t]*(?=\r?\n|$)|$)",
    re.DOTALL,
)
_URL_USERINFO_RE = re.compile(
    r"(?i)(?P<scheme>\b[a-z][a-z0-9+.-]*://)(?:[^/@\s]+@)"
)
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r".*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|$)",
    re.DOTALL,
)
_SCP_USERINFO_RE = re.compile(r"^[^/@\s]+@(?P<rest>[^:\s]+:.+)$")


@dataclass(frozen=True, slots=True)
class BoundedRead:
    status: str
    sha256: str | None
    size_bytes: int | None
    text: str | None
    excerpt_masked: str | None
    error: str | None = None


def stable_evidence_id(
    *,
    kind: str,
    relative_path: str | None,
    digest: str,
) -> str:
    value = "\0".join((kind, relative_path or "", digest))
    return "EV-" + sha256_bytes(value.encode("utf-8"))[:12]


def mask_config_excerpt(text: str, *, limit: int = 600) -> str:
    sample = text[:8192]
    sample = _PRIVATE_KEY_RE.sub("<redacted-private-key>", sample)
    sample = _URL_USERINFO_RE.sub(lambda match: match.group("scheme"), sample)
    sample = _SECRET_MULTILINE_RE.sub(
        lambda match: REDACTED + "\n",
        sample,
    )
    sample = _SECRET_QUOTED_MULTILINE_RE.sub(
        lambda match: (
            match.group("prefix")
            + REDACTED
            + (match.group("closing") or "\"")
            + "\n"
        ),
        sample,
    )
    sample = _SECRET_ASSIGNMENT_RE.sub(
        lambda match: match.group("prefix") + REDACTED,
        sample,
    )
    sample = redact_text(sample)
    sample = sample.replace("\x00", "")
    sample = sample.replace("\r\n", "\n").replace("\r", "\n")
    if len(sample) > limit:
        sample = sample[: limit - 3].rstrip() + "..."
    return sample


def mask_remote_url(value: str | None) -> str | None:
    if value is None:
        return None
    remote = value.strip()
    if not remote:
        return None

    if "://" in remote:
        try:
            parsed = urlsplit(remote)
        except ValueError:
            return _mask_fallback_remote(remote)
        host = parsed.hostname
        if host is None:
            return _mask_fallback_remote(remote)
        display_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
        try:
            port = parsed.port
        except ValueError:
            port = None
        netloc = display_host if port is None else f"{display_host}:{port}"
        return parsed._replace(netloc=netloc, query="", fragment="").geturl()

    scp_match = _SCP_USERINFO_RE.match(remote)
    if scp_match is not None:
        remote = scp_match.group("rest")
    return remote.split("?", 1)[0].split("#", 1)[0]


def _mask_fallback_remote(remote: str) -> str:
    without_query = remote.split("?", 1)[0].split("#", 1)[0]
    if "@" in without_query and "://" not in without_query:
        return without_query.rsplit("@", 1)[1]
    scheme, separator, remainder = without_query.partition("://")
    if separator:
        return scheme + "://" + remainder.rsplit("@", 1)[-1]
    return without_query


def is_link_like(path: Path) -> bool:
    candidate = Path(path)
    try:
        if candidate.is_symlink():
            return True
    except OSError:
        return True
    is_junction = getattr(candidate, "is_junction", None)
    if callable(is_junction):
        try:
            if is_junction():
                return True
        except OSError:
            return True
    return False


def read_bounded_text(path: Path, *, max_bytes: int) -> BoundedRead:
    """Read bytes once, then derive size, hash, text, and excerpt from that read."""

    candidate = Path(path)
    if is_link_like(candidate):
        return BoundedRead(
            status="link",
            sha256=None,
            size_bytes=None,
            text=None,
            excerpt_masked=None,
            error="linked files are not followed",
        )

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(candidate, flags)
    except OSError as exc:
        return BoundedRead(
            status="unreadable",
            sha256=None,
            size_bytes=None,
            text=None,
            excerpt_masked=None,
            error=str(exc),
        )

    try:
        with os.fdopen(descriptor, "rb", closefd=True) as handle:
            metadata = os.fstat(handle.fileno())
            if not stat.S_ISREG(metadata.st_mode):
                return BoundedRead(
                    status="not_regular",
                    sha256=None,
                    size_bytes=None,
                    text=None,
                    excerpt_masked=None,
                    error="entry is not a regular file",
                )
            if metadata.st_size > max_bytes:
                return BoundedRead(
                    status="too_large",
                    sha256=None,
                    size_bytes=metadata.st_size,
                    text=None,
                    excerpt_masked=None,
                    error=f"file exceeds {max_bytes} bytes",
                )
            content = handle.read(max_bytes + 1)
    except OSError as exc:
        return BoundedRead(
            status="unreadable",
            sha256=None,
            size_bytes=None,
            text=None,
            excerpt_masked=None,
            error=str(exc),
        )

    size_bytes = len(content)
    digest = hashlib.sha256(content).hexdigest()
    if size_bytes > max_bytes:
        return BoundedRead(
            status="too_large",
            sha256=None,
            size_bytes=size_bytes,
            text=None,
            excerpt_masked=None,
            error=f"file exceeds {max_bytes} bytes",
        )
    if b"\x00" in content:
        return BoundedRead(
            status="non_text",
            sha256=digest,
            size_bytes=size_bytes,
            text=None,
            excerpt_masked=None,
            error="file contains NUL bytes",
        )
    try:
        text = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        return BoundedRead(
            status="non_text",
            sha256=digest,
            size_bytes=size_bytes,
            text=None,
            excerpt_masked=None,
            error=f"file is not valid UTF-8 at byte {exc.start}",
        )
    return BoundedRead(
        status="readable",
        sha256=digest,
        size_bytes=size_bytes,
        text=text,
        excerpt_masked=mask_config_excerpt(text),
    )


def evidence_ref(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "evidence_id": record["evidence_id"],
        "relative_path": record.get("relative_path"),
        "sha256": record["sha256"],
    }


class EvidenceStore:
    def __init__(self) -> None:
        self._records: dict[str, dict[str, Any]] = {}

    def add_file(
        self,
        *,
        relative_path: str,
        read: BoundedRead,
        kind: str,
        roles: Iterable[str] = (),
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if read.status != "readable" or read.sha256 is None:
            raise ValueError("only readable files can become file evidence")
        evidence_id = stable_evidence_id(
            kind=kind,
            relative_path=relative_path,
            digest=read.sha256,
        )
        record = self._records.get(evidence_id)
        if record is None:
            record = {
                "evidence_id": evidence_id,
                "kind": kind,
                "relative_path": relative_path,
                "sha256": read.sha256,
                "size_bytes": read.size_bytes,
                "excerpt_masked": read.excerpt_masked,
                "roles": [],
            }
            self._records[evidence_id] = record
        self.add_roles(evidence_id, roles)
        if metadata:
            merged = dict(record.get("metadata") or {})
            merged.update(_json_safe(metadata))
            record["metadata"] = merged
        return evidence_ref(record)

    def add_roles(self, evidence_id: str, roles: Iterable[str]) -> None:
        record = self._records[evidence_id]
        current = set(record.get("roles") or [])
        current.update(str(role) for role in roles if role)
        record["roles"] = sorted(current)

    def get_ref(self, evidence_id: str) -> dict[str, Any]:
        return evidence_ref(self._records[evidence_id])

    def add_directory(
        self,
        relative_path: str,
        *,
        roles: Iterable[str] = (),
    ) -> dict[str, Any]:
        digest = sha256_bytes(f"directory\0{relative_path}".encode("utf-8"))
        evidence_id = stable_evidence_id(
            kind="file",
            relative_path=relative_path,
            digest=digest,
        )
        record = self._records.get(evidence_id)
        if record is None:
            record = {
                "evidence_id": evidence_id,
                "kind": "file",
                "relative_path": relative_path,
                "sha256": digest,
                "size_bytes": 0,
                "excerpt_masked": "[directory]",
                "content_kind": "directory",
                "roles": [],
            }
            self._records[evidence_id] = record
        self.add_roles(evidence_id, roles)
        return evidence_ref(record)

    def add_git(
        self,
        *,
        name: str,
        value: str | None,
        excerpt_masked: str | None,
    ) -> dict[str, Any]:
        digest = sha256_bytes(
            json.dumps(
                {"name": name, "value": value},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        evidence_id = stable_evidence_id(
            kind="git",
            relative_path=None,
            digest=digest,
        )
        record = self._records.get(evidence_id)
        if record is None:
            record = {
                "evidence_id": evidence_id,
                "kind": "git",
                "relative_path": None,
                "sha256": digest,
                "excerpt_masked": excerpt_masked,
                "roles": [name],
            }
            self._records[evidence_id] = record
        return evidence_ref(record)

    def add_error(
        self,
        *,
        code: str,
        message: str,
        relative_path: str | None = None,
        adapter_id: str | None = None,
    ) -> dict[str, Any]:
        payload = {
            "code": code,
            "message": message,
            "relative_path": relative_path,
            "adapter_id": adapter_id,
        }
        digest = sha256_bytes(
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        evidence_id = stable_evidence_id(
            kind="error",
            relative_path=relative_path,
            digest=digest,
        )
        record = self._records.get(evidence_id)
        if record is None:
            record = {
                "evidence_id": evidence_id,
                "kind": "error",
                "relative_path": relative_path,
                "sha256": digest,
                "excerpt_masked": mask_config_excerpt(message, limit=400),
                "roles": [code],
                "metadata": payload,
            }
            self._records[evidence_id] = record
        return evidence_ref(record)

    def records(self) -> list[dict[str, Any]]:
        records = [deepcopy(record) for record in self._records.values()]
        records.sort(
            key=lambda item: (
                str(item.get("relative_path") or ""),
                str(item.get("kind") or ""),
                str(item["evidence_id"]),
            )
        )
        return records


def _json_safe(value: Any) -> Any:
    return json.loads(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    )


__all__ = [
    "BoundedRead",
    "EvidenceStore",
    "evidence_ref",
    "is_link_like",
    "mask_config_excerpt",
    "mask_remote_url",
    "read_bounded_text",
    "stable_evidence_id",
]
