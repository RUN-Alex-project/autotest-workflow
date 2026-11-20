"""Contract-bound routing engine for C08 single-entry decisions."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Iterable, Mapping, Sequence

from autotest_workflow.adapters.registry import (
    ADAPTER_REGISTRY_VERSION,
    ADAPTERS_BY_ID,
)
from autotest_workflow.contracts.constants import CONTEXT_FIELDS
from autotest_workflow.contracts.errors import ContractError
from autotest_workflow.contracts.loader import load_document
from autotest_workflow.contracts.validation import (
    get_schema_repository,
    validate_document,
)
from autotest_workflow.io.hashes import sha256_bytes, sha256_file
from autotest_workflow.probe.evidence import is_link_like
from autotest_workflow.security.paths import resolve_contract_artifact

from .rules import (
    MIN_CONFIDENCE,
    MIN_CONFIDENCE_LEAD,
    SINGLE_SURFACES,
    SUPPORT_PRIORITY,
    AdapterRule,
    confidence_for,
    exact_hint_matches,
    rules_for_surface,
)


_STAGE = "ROUTE_CASES"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_REVISION_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_FILE_EVIDENCE_KINDS = frozenset(
    {"config", "entrypoint", "file", "runtime", "sample"}
)
_LIVE_CLAIM = "routing_only_not_L2_or_L3"


@dataclass(frozen=True, slots=True)
class _Candidate:
    rule: AdapterRule
    capability: Mapping[str, Any]
    confidence: float
    support_status: str
    evidence_refs: tuple[str, ...]
    reason_codes: tuple[str, ...]
    required_inputs: tuple[dict[str, Any], ...]


@dataclass(frozen=True, slots=True)
class _GitSnapshot:
    head: str
    branch: str | None
    status_digest: str
    dirty: bool


def _now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _contract_error(
    message: str,
    *,
    evidence: list[Any] | None = None,
    case_id: str | None = None,
) -> ContractError:
    return ContractError(
        message,
        stage=_STAGE,
        case_id=case_id,
        evidence=evidence or [],
        required_action="Regenerate the design probe with matching C07 source and registry metadata",
    )


def _schema_evidence(errors: Sequence[Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for error in errors[:20]:
        pointer = "/" + "/".join(
            str(part).replace("~", "~0").replace("/", "~1")
            for part in error.absolute_path
        )
        records.append(
            {
                "path": pointer,
                "validator": str(error.validator),
                "message": str(error.message),
            }
        )
    return records


def _schema_guard(
    kind: str,
    schema_name: str,
    document: Mapping[str, Any],
) -> None:
    errors = get_schema_repository().errors(schema_name, document)
    if errors:
        raise ContractError(
            f"{kind} contract schema validation failed",
            stage=_STAGE,
            evidence=_schema_evidence(errors),
            required_action=f"Correct the {kind} document and retry",
        )


def _required_string(
    document: Mapping[str, Any],
    field: str,
    *,
    declaration: str,
) -> str:
    value = document.get(field)
    if not isinstance(value, str) or not value.strip():
        raise _contract_error(
            f"{declaration}.{field} must be a non-empty string",
            evidence=[{"path": f"/{field}", "field": field}],
        )
    return value.strip()


def _required_sha256(
    document: Mapping[str, Any],
    field: str,
    *,
    declaration: str,
) -> str:
    value = _required_string(document, field, declaration=declaration)
    if _SHA256_RE.fullmatch(value) is None:
        raise _contract_error(
            f"{declaration}.{field} must be a lowercase SHA-256",
            evidence=[{"path": f"/{field}", "value": value}],
        )
    return value


def _resolved_path(value: str, base: Path, *, label: str) -> Path:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = base / candidate
    try:
        return candidate.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise _contract_error(
            f"{label} cannot be resolved: {candidate}",
            evidence=[{"path": str(candidate), "error": str(exc)}],
        ) from exc


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(left.resolve(strict=False))) == os.path.normcase(
        str(right.resolve(strict=False))
    )


def _source_binding(
    design: Mapping[str, Any],
    design_path: Path,
) -> tuple[str, Path, str]:
    artifacts = design.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise _contract_error(
            "design artifacts[0] is required",
            evidence=[{"path": "/artifacts"}],
        )
    artifact = artifacts[0]
    if not isinstance(artifact, Mapping):
        raise _contract_error(
            "design artifacts[0] must be an object",
            evidence=[{"path": "/artifacts/0"}],
        )
    relative = artifact.get("source_test_cases_path")
    source_path = resolve_contract_artifact(design_path.parent, relative)
    if not source_path.is_file():
        raise _contract_error(
            "design source test_cases file does not exist",
            evidence=[{"path": str(source_path)}],
        )
    source_hash = _required_sha256(
        artifact,
        "source_test_cases_sha256",
        declaration="artifacts[0]",
    )
    return str(relative), source_path, source_hash


def _validate_probe_binding(
    *,
    design: Mapping[str, Any],
    probe: Mapping[str, Any],
    design_path: Path,
    probe_path: Path,
) -> dict[str, Any]:
    raw_source_path, source_path, source_hash = _source_binding(
        design,
        design_path,
    )
    probe_design_raw = _required_string(
        probe,
        "source_design_path",
        declaration="repository_probe",
    )
    probe_source_raw = _required_string(
        probe,
        "source_test_cases_path",
        declaration="repository_probe",
    )
    probe_design_hash = _required_sha256(
        probe,
        "source_design_sha256",
        declaration="repository_probe",
    )
    probe_source_hash = _required_sha256(
        probe,
        "source_test_cases_sha256",
        declaration="repository_probe",
    )

    resolved_design = design_path.resolve(strict=True)
    probe_design_path = _resolved_path(
        probe_design_raw,
        probe_path.parent,
        label="probe source_design_path",
    )
    if not _same_path(resolved_design, probe_design_path):
        raise _contract_error(
            "probe source_design_path does not identify the route design input",
            evidence=[
                {
                    "path": "/source_design_path",
                    "expected": str(resolved_design),
                    "actual": str(probe_design_path),
                }
            ],
        )

    actual_design_hash = sha256_file(resolved_design)
    if actual_design_hash != probe_design_hash:
        raise _contract_error(
            "probe source_design_sha256 does not match the actual design bytes",
            evidence=[
                {
                    "path": "/source_design_sha256",
                    "expected": actual_design_hash,
                    "actual": probe_design_hash,
                }
            ],
        )

    probe_source_path = _resolved_path(
        probe_source_raw,
        probe_design_path.parent,
        label="probe source_test_cases_path",
    )
    if not _same_path(source_path, probe_source_path):
        raise _contract_error(
            "probe source_test_cases_path does not identify the frozen design source",
            evidence=[
                {
                    "path": "/source_test_cases_path",
                    "expected": str(source_path.resolve(strict=True)),
                    "actual": str(probe_source_path),
                }
            ],
        )
    if probe_source_hash != source_hash:
        raise _contract_error(
            "probe source_test_cases_sha256 does not match the frozen design artifact",
            evidence=[
                {
                    "path": "/source_test_cases_sha256",
                    "expected": source_hash,
                    "actual": probe_source_hash,
                }
            ],
        )

    for field in CONTEXT_FIELDS:
        design_value = design.get(field)
        probe_value = probe.get(field)
        if design_value != probe_value:
            raise _contract_error(
                f"probe {field} conflicts with the design context",
                evidence=[
                    {
                        "path": f"/{field}",
                        "design": design_value,
                        "probe": probe_value,
                    }
                ],
            )

    return {
        "source_design_path": resolved_design,
        "source_design_sha256": actual_design_hash,
        "source_test_cases_path": raw_source_path,
        "source_test_cases_sha256": source_hash,
        "source_test_cases_resolved_path": source_path.resolve(strict=True),
    }


def _validate_registry(
    probe: Mapping[str, Any],
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Mapping[str, Any]]]:
    registry_version = probe.get("adapter_registry_version")
    if registry_version != ADAPTER_REGISTRY_VERSION:
        raise _contract_error(
            "probe adapter_registry_version does not match the built-in registry",
            evidence=[
                {
                    "path": "/adapter_registry_version",
                    "expected": ADAPTER_REGISTRY_VERSION,
                    "actual": registry_version,
                }
            ],
        )

    declared_versions = probe.get("adapter_versions")
    if not isinstance(declared_versions, list):
        raise _contract_error(
            "probe adapter_versions must be an array",
            evidence=[{"path": "/adapter_versions"}],
        )
    versions_by_id: dict[str, Mapping[str, Any]] = {}
    for index, item in enumerate(declared_versions):
        if not isinstance(item, Mapping):
            raise _contract_error(
                "probe adapter_versions entry must be an object",
                evidence=[{"path": f"/adapter_versions/{index}"}],
            )
        adapter_id = _required_string(
            item,
            "adapter_id",
            declaration=f"adapter_versions[{index}]",
        )
        adapter_version = _required_string(
            item,
            "adapter_version",
            declaration=f"adapter_versions[{index}]",
        )
        if adapter_id in versions_by_id:
            raise _contract_error(
                f"duplicate adapter version metadata for {adapter_id}",
                evidence=[
                    {
                        "path": f"/adapter_versions/{index}/adapter_id",
                        "adapter_id": adapter_id,
                    }
                ],
            )
        metadata = ADAPTERS_BY_ID.get(adapter_id)
        if metadata is None:
            raise _contract_error(
                f"unknown adapter ID in adapter_versions: {adapter_id}",
                evidence=[
                    {
                        "path": f"/adapter_versions/{index}/adapter_id",
                        "adapter_id": adapter_id,
                    }
                ],
            )
        if adapter_version != metadata.adapter_version:
            raise _contract_error(
                f"adapter version mismatch for {adapter_id}",
                evidence=[
                    {
                        "path": f"/adapter_versions/{index}/adapter_version",
                        "expected": metadata.adapter_version,
                        "actual": adapter_version,
                    }
                ],
            )
        versions_by_id[adapter_id] = item

    capabilities = probe.get("capabilities")
    if not isinstance(capabilities, list):
        raise _contract_error(
            "probe capabilities must be an array",
            evidence=[{"path": "/capabilities"}],
        )
    capabilities_by_id: dict[str, Mapping[str, Any]] = {}
    for index, item in enumerate(capabilities):
        if not isinstance(item, Mapping):
            raise _contract_error(
                "probe capability must be an object",
                evidence=[{"path": f"/capabilities/{index}"}],
            )
        adapter_id = _required_string(
            item,
            "adapter_id",
            declaration=f"capabilities[{index}]",
        )
        adapter_version = _required_string(
            item,
            "adapter_version",
            declaration=f"capabilities[{index}]",
        )
        if adapter_id in capabilities_by_id:
            raise _contract_error(
                f"duplicate adapter capability: {adapter_id}",
                evidence=[
                    {
                        "path": f"/capabilities/{index}/adapter_id",
                        "adapter_id": adapter_id,
                    }
                ],
            )
        metadata = ADAPTERS_BY_ID.get(adapter_id)
        if metadata is None:
            raise _contract_error(
                f"unknown adapter ID in capabilities: {adapter_id}",
                evidence=[
                    {
                        "path": f"/capabilities/{index}/adapter_id",
                        "adapter_id": adapter_id,
                    }
                ],
            )
        declared = versions_by_id.get(adapter_id)
        if declared is None:
            raise _contract_error(
                f"adapter_versions is missing capability {adapter_id}",
                evidence=[
                    {
                        "path": f"/capabilities/{index}/adapter_id",
                        "adapter_id": adapter_id,
                    }
                ],
            )
        expected_version = metadata.adapter_version
        if (
            adapter_version != expected_version
            or declared.get("adapter_version") != expected_version
        ):
            raise _contract_error(
                f"adapter version mismatch for {adapter_id}",
                evidence=[
                    {
                        "path": f"/capabilities/{index}/adapter_version",
                        "expected": expected_version,
                        "capability": adapter_version,
                        "adapter_versions": declared.get("adapter_version"),
                    }
                ],
            )
        capabilities_by_id[adapter_id] = item
    return versions_by_id, capabilities_by_id


def _run_git(root: Path, *arguments: str) -> bytes:
    environment = os.environ.copy()
    environment.update(
        {
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_PAGER": "cat",
            "LC_ALL": "C",
            "LANG": "C",
        }
    )
    try:
        completed = subprocess.run(
            ["git", *arguments],
            cwd=root,
            env=environment,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise _contract_error(
            f"live repository git command failed: {' '.join(arguments)}",
            evidence=[{"path": str(root), "error": str(exc)}],
        ) from exc
    if completed.returncode != 0:
        raise _contract_error(
            f"live repository git command failed: {' '.join(arguments)}",
            evidence=[
                {
                    "path": str(root),
                    "returncode": completed.returncode,
                    "stderr": completed.stderr.decode(
                        "utf-8",
                        errors="replace",
                    )[:500],
                }
            ],
        )
    return completed.stdout


def _decode_git_text(value: bytes) -> str | None:
    text = value.decode("utf-8", errors="strict").strip()
    return text or None


def _capture_git(root: Path) -> _GitSnapshot:
    head = _decode_git_text(_run_git(root, "rev-parse", "HEAD"))
    if head is None or _GIT_REVISION_RE.fullmatch(head) is None:
        raise _contract_error(
            "live repository HEAD is unavailable",
            evidence=[{"path": str(root), "field": "git_head"}],
        )
    status = _run_git(root, "status", "--porcelain=v1", "-z")
    records = sorted(item for item in status.split(b"\x00") if item)
    return _GitSnapshot(
        head=head,
        branch=_decode_git_text(_run_git(root, "branch", "--show-current")),
        status_digest=sha256_bytes(b"\x00".join(records)),
        dirty=bool(records),
    )


def _require_git_worktree_root(root: Path) -> None:
    top_level = _decode_git_text(
        _run_git(root, "rev-parse", "--show-toplevel")
    )
    if top_level is None:
        raise _contract_error(
            "live repository Git worktree root is unavailable",
            evidence=[{"path": str(root), "field": "git_root"}],
        )
    resolved_top_level = _resolved_path(
        top_level,
        root,
        label="live repository Git worktree root",
    )
    if not _same_path(root, resolved_top_level):
        raise _contract_error(
            "live probe repository path is not the Git worktree root",
            evidence=[
                {
                    "path": "/repository/resolved_path",
                    "expected": str(resolved_top_level),
                    "actual": str(root),
                }
            ],
        )


def _check_expected_snapshot(
    snapshot: _GitSnapshot,
    repository: Mapping[str, Any],
) -> None:
    expected_head = repository.get("git_head")
    if not isinstance(expected_head, str) or not _GIT_REVISION_RE.fullmatch(
        expected_head
    ):
        raise _contract_error(
            "live probe git_head is missing or malformed",
            evidence=[{"path": "/repository/git_head"}],
        )
    if snapshot.head != expected_head:
        raise _contract_error(
            "live repository HEAD changed after the probe",
            evidence=[
                {
                    "path": "/repository/git_head",
                    "expected": expected_head,
                    "actual": snapshot.head,
                }
            ],
        )
    expected_status = repository.get("status_digest")
    if (
        not isinstance(expected_status, str)
        or _SHA256_RE.fullmatch(expected_status) is None
    ):
        raise _contract_error(
            "live probe status_digest is missing or malformed",
            evidence=[{"path": "/repository/status_digest"}],
        )
    if snapshot.status_digest != expected_status:
        raise _contract_error(
            "live repository status changed after the probe",
            evidence=[
                {
                    "path": "/repository/status_digest",
                    "expected": expected_status,
                    "actual": snapshot.status_digest,
                }
            ],
        )
    if repository.get("dirty") is not snapshot.dirty:
        raise _contract_error(
            "live repository dirty flag conflicts with current status",
            evidence=[
                {
                    "path": "/repository/dirty",
                    "expected": repository.get("dirty"),
                    "actual": snapshot.dirty,
                }
            ],
        )
    if "branch" in repository and repository.get("branch") != snapshot.branch:
        raise _contract_error(
            "live repository branch changed after the probe",
            evidence=[
                {
                    "path": "/repository/branch",
                    "expected": repository.get("branch"),
                    "actual": snapshot.branch,
                }
            ],
        )


def _relative_evidence_path(raw: object) -> PurePosixPath:
    if not isinstance(raw, str) or not raw.strip():
        raise _contract_error(
            "live file evidence relative_path must be a non-empty string",
            evidence=[{"path": "/evidence/relative_path"}],
        )
    windows_path = PureWindowsPath(raw)
    if (
        PurePosixPath(raw).is_absolute()
        or windows_path.is_absolute()
        or bool(windows_path.drive)
    ):
        raise _contract_error(
            "live evidence path must be repository-relative",
            evidence=[{"path": "/evidence/relative_path", "value": raw}],
        )
    path = PurePosixPath(raw.replace("\\", "/"))
    if ".." in path.parts:
        raise _contract_error(
            "live evidence path contains parent traversal",
            evidence=[{"path": "/evidence/relative_path", "value": raw}],
        )
    return path


def _link_component(root: Path, candidate: Path) -> Path | None:
    current = candidate
    while True:
        if is_link_like(current):
            return current
        if current == root:
            return None
        if root not in current.parents:
            return current
        current = current.parent


def _validate_live_file_evidence(
    root: Path,
    evidence: Sequence[Mapping[str, Any]],
) -> tuple[int, int, int]:
    checked_files: dict[str, str] = {}
    checked_directories: set[str] = set()
    evidence_ids: set[str] = set()
    for index, record in enumerate(evidence):
        evidence_id = record.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            raise _contract_error(
                "live probe evidence_id is missing",
                evidence=[{"path": f"/evidence/{index}/evidence_id"}],
            )
        if evidence_id in evidence_ids:
            raise _contract_error(
                f"duplicate probe evidence_id: {evidence_id}",
                evidence=[
                    {
                        "path": f"/evidence/{index}/evidence_id",
                        "evidence_id": evidence_id,
                    }
                ],
            )
        evidence_ids.add(evidence_id)

        kind = record.get("kind")
        if kind in {"git", "error"}:
            continue
        relative_raw = record.get("relative_path")
        if relative_raw is None:
            if kind in _FILE_EVIDENCE_KINDS:
                raise _contract_error(
                    "live file evidence is missing relative_path",
                    evidence=[
                        {
                            "path": f"/evidence/{index}/relative_path",
                            "evidence_id": evidence_id,
                        }
                    ],
                )
            continue
        relative = _relative_evidence_path(relative_raw)
        relative_text = relative.as_posix()
        candidate = root.joinpath(*relative.parts)
        linked = _link_component(root, candidate)
        if linked is not None:
            raise _contract_error(
                "live evidence path contains a symbolic link or junction",
                evidence=[
                    {
                        "path": f"/evidence/{index}/relative_path",
                        "relative_path": relative_text,
                        "linked_component": str(linked),
                    }
                ],
            )

        if record.get("content_kind") == "directory":
            if not candidate.is_dir():
                raise _contract_error(
                    "live directory evidence no longer exists",
                    evidence=[
                        {
                            "path": f"/evidence/{index}/relative_path",
                            "relative_path": relative_text,
                        }
                    ],
                )
            checked_directories.add(relative_text)
            continue

        digest = record.get("sha256")
        if not isinstance(digest, str) or _SHA256_RE.fullmatch(digest) is None:
            raise _contract_error(
                "live file evidence sha256 is missing or malformed",
                evidence=[
                    {
                        "path": f"/evidence/{index}/sha256",
                        "relative_path": relative_text,
                    }
                ],
            )
        if not candidate.is_file():
            raise _contract_error(
                "live file evidence no longer exists",
                evidence=[
                    {
                        "path": f"/evidence/{index}/relative_path",
                        "relative_path": relative_text,
                    }
                ],
            )
        previous_digest = checked_files.get(relative_text)
        if previous_digest is not None and previous_digest != digest:
            raise _contract_error(
                "live evidence contains conflicting hashes for one file",
                evidence=[
                    {
                        "path": f"/evidence/{index}/sha256",
                        "relative_path": relative_text,
                        "previous": previous_digest,
                        "actual": digest,
                    }
                ],
            )
        actual_digest = sha256_file(candidate)
        if actual_digest != digest:
            raise _contract_error(
                "live evidence file hash changed after the probe",
                evidence=[
                    {
                        "path": f"/evidence/{index}/sha256",
                        "relative_path": relative_text,
                        "expected": digest,
                        "actual": actual_digest,
                    }
                ],
            )
        expected_size = record.get("size_bytes")
        if expected_size is not None:
            if (
                not isinstance(expected_size, int)
                or isinstance(expected_size, bool)
                or expected_size < 0
            ):
                raise _contract_error(
                    "live file evidence size_bytes is malformed",
                    evidence=[
                        {
                            "path": f"/evidence/{index}/size_bytes",
                            "relative_path": relative_text,
                        }
                    ],
                )
            actual_size = candidate.stat().st_size
            if actual_size != expected_size:
                raise _contract_error(
                    "live evidence file size changed after the probe",
                    evidence=[
                        {
                            "path": f"/evidence/{index}/size_bytes",
                            "relative_path": relative_text,
                            "expected": expected_size,
                            "actual": actual_size,
                        }
                    ],
                )
        checked_files[relative_text] = digest
    return len(checked_files), len(checked_directories), len(evidence_ids)


def _validate_scan_metadata(
    probe: Mapping[str, Any],
    *,
    checked_file_count: int,
    checked_directory_count: int,
) -> tuple[int, int]:
    scan = probe.get("scan")
    if not isinstance(scan, Mapping):
        raise _contract_error(
            "live probe is missing directory and scan metadata",
            evidence=[{"path": "/scan"}],
        )
    required_integer_fields = (
        "files_considered",
        "files_evidenced",
        "directories_considered",
        "skipped_links",
        "issue_count",
    )
    for field in required_integer_fields:
        value = scan.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise _contract_error(
                f"live probe scan.{field} is missing or malformed",
                evidence=[{"path": f"/scan/{field}"}],
            )
    if scan["files_evidenced"] != checked_file_count:
        raise _contract_error(
            "live probe scan.files_evidenced conflicts with checked file evidence",
            evidence=[
                {
                    "path": "/scan/files_evidenced",
                    "expected": scan["files_evidenced"],
                    "actual": checked_file_count,
                }
            ],
        )
    if scan["directories_considered"] < checked_directory_count:
        raise _contract_error(
            "live probe directory evidence exceeds directories_considered",
            evidence=[
                {
                    "path": "/scan/directories_considered",
                    "recorded": scan["directories_considered"],
                    "directory_evidence": checked_directory_count,
                }
            ],
        )
    errors = probe.get("errors")
    if not isinstance(errors, list):
        raise _contract_error(
            "probe errors must be an array",
            evidence=[{"path": "/errors"}],
        )
    if scan["issue_count"] != len(errors):
        raise _contract_error(
            "live probe scan.issue_count conflicts with errors",
            evidence=[
                {
                    "path": "/scan/issue_count",
                    "expected": len(errors),
                    "actual": scan["issue_count"],
                }
            ],
        )
    return int(scan["directories_considered"]), int(scan["files_considered"])


def _validate_repository(
    probe: Mapping[str, Any],
) -> dict[str, Any]:
    repository = probe.get("repository")
    if not isinstance(repository, Mapping):
        raise _contract_error(
            "probe repository metadata must be an object",
            evidence=[{"path": "/repository"}],
        )
    if repository.get("git_available") is not True:
        return {
            "mode": "supplied_snapshot",
            "checked_file_count": 0,
            "checked_directory_count": 0,
            "checked_evidence_count": 0,
            "scope": {
                "repository_root": False,
                "git_head": False,
                "git_status": False,
                "file_sha256": False,
                "file_size": False,
                "directory_metadata": False,
                "scan_metadata": False,
            },
            "claim_level": _LIVE_CLAIM,
            "not_l2_or_l3": True,
        }

    if repository.get("git_stable") is not True:
        raise _contract_error(
            "live probe did not complete with a stable git snapshot",
            evidence=[{"path": "/repository/git_stable"}],
        )
    resolved_value = repository.get("resolved_path")
    if not isinstance(resolved_value, str) or not resolved_value.strip():
        raise _contract_error(
            "live probe repository.resolved_path is missing",
            evidence=[{"path": "/repository/resolved_path"}],
        )
    root = _resolved_path(
        resolved_value,
        Path.cwd(),
        label="live repository root",
    )
    if not root.is_dir():
        raise _contract_error(
            "live repository root is no longer a directory",
            evidence=[{"path": str(root)}],
        )
    if not _same_path(root, Path(resolved_value)):
        raise _contract_error(
            "live repository root does not resolve to the recorded path",
            evidence=[
                {
                    "path": "/repository/resolved_path",
                    "expected": resolved_value,
                    "actual": str(root),
                }
            ],
        )

    _require_git_worktree_root(root)
    before = _capture_git(root)
    _check_expected_snapshot(before, repository)
    evidence_value = probe.get("evidence")
    if not isinstance(evidence_value, list):
        raise _contract_error(
            "probe evidence must be an array",
            evidence=[{"path": "/evidence"}],
        )
    evidence = [
        item if isinstance(item, Mapping) else {}
        for item in evidence_value
    ]
    for index, item in enumerate(evidence_value):
        if not isinstance(item, Mapping):
            raise _contract_error(
                "probe evidence entry must be an object",
                evidence=[{"path": f"/evidence/{index}"}],
            )
    checked_files, checked_directories, checked_evidence = (
        _validate_live_file_evidence(root, evidence)
    )
    directories_considered, files_considered = _validate_scan_metadata(
        probe,
        checked_file_count=checked_files,
        checked_directory_count=checked_directories,
    )
    after = _capture_git(root)
    if before != after:
        raise _contract_error(
            "live repository HEAD or status changed during route validation",
            evidence=[
                {
                    "path": str(root),
                    "before_head": before.head,
                    "after_head": after.head,
                    "before_status_digest": before.status_digest,
                    "after_status_digest": after.status_digest,
                }
            ],
        )
    _check_expected_snapshot(after, repository)
    return {
        "mode": "live_verified",
        "repository_root": str(root),
        "git_head": after.head,
        "branch": after.branch,
        "status_digest": after.status_digest,
        "dirty": after.dirty,
        "checked_file_count": checked_files,
        "checked_directory_count": checked_directories,
        "checked_evidence_count": checked_evidence,
        "directories_considered": directories_considered,
        "files_considered": files_considered,
        "scope": {
            "repository_root": True,
            "git_head": True,
            "git_status": True,
            "file_sha256": True,
            "file_size": True,
            "directory_metadata": True,
            "scan_metadata": True,
        },
        "claim_level": _LIVE_CLAIM,
        "not_l2_or_l3": True,
    }


def _nested_evidence_ids(value: object) -> Iterable[str]:
    if isinstance(value, Mapping):
        evidence_id = value.get("evidence_id")
        if isinstance(evidence_id, str) and evidence_id:
            yield evidence_id
        for nested in value.values():
            yield from _nested_evidence_ids(nested)
    elif isinstance(value, list):
        for item in value:
            yield from _nested_evidence_ids(item)


def _evidence_index(
    probe: Mapping[str, Any],
) -> tuple[list[Mapping[str, Any]], dict[str, Mapping[str, Any]]]:
    evidence_value = probe.get("evidence")
    if not isinstance(evidence_value, list):
        raise _contract_error(
            "probe evidence must be an array",
            evidence=[{"path": "/evidence"}],
        )
    records: list[Mapping[str, Any]] = []
    by_id: dict[str, Mapping[str, Any]] = {}
    for index, item in enumerate(evidence_value):
        if not isinstance(item, Mapping):
            raise _contract_error(
                "probe evidence entry must be an object",
                evidence=[{"path": f"/evidence/{index}"}],
            )
        evidence_id = item.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id.strip():
            raise _contract_error(
                "probe evidence_id must be a non-empty string",
                evidence=[{"path": f"/evidence/{index}/evidence_id"}],
            )
        if evidence_id in by_id:
            raise _contract_error(
                f"duplicate probe evidence_id: {evidence_id}",
                evidence=[
                    {
                        "path": f"/evidence/{index}/evidence_id",
                        "evidence_id": evidence_id,
                    }
                ],
            )
        records.append(item)
        by_id[evidence_id] = item
    return records, by_id


def _fallback_evidence_refs(
    adapter_id: str,
    evidence: Sequence[Mapping[str, Any]],
) -> tuple[str, ...]:
    matching: list[str] = []
    for record in evidence:
        evidence_id = record.get("evidence_id")
        excerpt = str(record.get("excerpt_masked") or "")
        if (
            isinstance(evidence_id, str)
            and (
                f"[adapter={adapter_id}]" in excerpt
                or adapter_id in excerpt
            )
        ):
            matching.append(evidence_id)
    if matching:
        return tuple(dict.fromkeys(matching))
    return ()


def _required_inputs_from_capability(
    capability: Mapping[str, Any],
    *,
    adapter_id: str,
    extra_problems: Sequence[str] = (),
    include_default: bool = False,
) -> tuple[dict[str, Any], ...]:
    records: list[dict[str, Any]] = []
    for field in ("missing", "conflicting"):
        values = capability.get(field)
        if not isinstance(values, list):
            continue
        for value in values:
            text = str(value).strip()
            if not text:
                continue
            records.append(
                {
                    "code": f"{field}_{text}",
                    "field": f"capability.{adapter_id}.{field}",
                    "message": text,
                    "blocking": True,
                }
            )
    for problem in extra_problems:
        records.append(
            {
                "code": problem,
                "field": f"capability.{adapter_id}",
                "message": (
                    f"{adapter_id} cannot be routed as ready: {problem}"
                ),
                "blocking": True,
            }
        )
    if not records and include_default:
        records.append(
            {
                "code": "capability_evidence_missing",
                "field": f"capability.{adapter_id}",
                "message": (
                    f"Provide execution, implementation, and golden-sample "
                    f"evidence for {adapter_id}"
                ),
                "blocking": True,
            }
        )
    return tuple(records)


def _execution_problem(capability: Mapping[str, Any]) -> str | None:
    entries = capability.get("execution_entries")
    if not isinstance(entries, list) or not entries:
        return "missing_execution_entry"
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        argv = entry.get("argv")
        if (
            isinstance(argv, list)
            and argv
            and all(isinstance(value, str) and value for value in argv)
        ):
            return None
    return "invalid_execution_entry"


def _entry_framework_conflicts(
    capability: Mapping[str, Any],
    rule: AdapterRule,
) -> bool:
    entries = capability.get("execution_entries")
    if not isinstance(entries, list):
        return False
    accepted = rule.hint_names() | {
        rule.adapter_id.casefold(),
        rule.framework.casefold(),
    }
    declared = [
        str(entry.get("framework")).strip().casefold()
        for entry in entries
        if isinstance(entry, Mapping)
        and isinstance(entry.get("framework"), str)
        and str(entry.get("framework")).strip()
    ]
    return bool(declared) and not any(value in accepted for value in declared)


def _candidate(
    *,
    rule: AdapterRule,
    capability: Mapping[str, Any],
    case: Mapping[str, Any],
    evidence: Sequence[Mapping[str, Any]],
    evidence_by_id: Mapping[str, Mapping[str, Any]],
) -> _Candidate | None:
    confidence = confidence_for(case, rule)
    if confidence < MIN_CONFIDENCE:
        return None
    routing = case.get("routing")
    routing_map = routing if isinstance(routing, Mapping) else {}
    support_status = str(capability.get("support_status") or "unknown")
    reason_codes = [
        "surface_match",
        (
            "execution_target_match"
            if routing_map.get("execution_target")
            in rule.execution_targets
            else "execution_target_unknown"
        ),
        (
            "runtime_match"
            if routing_map.get("runtime") in rule.runtimes
            else "runtime_unknown"
        ),
    ]
    if support_status == "ready":
        reason_codes.extend(("runner_evidence", "golden_sample"))
    else:
        reason_codes.append(f"support_{support_status}")

    problems: list[str] = []
    if support_status == "ready":
        if routing_map.get("execution_target") not in rule.execution_targets:
            problems.append("execution_target_unknown")
        if routing_map.get("runtime") not in rule.runtimes:
            problems.append("runtime_unknown")
        execution_problem = _execution_problem(capability)
        if execution_problem is not None:
            problems.append(execution_problem)
        if not capability.get("implementation_evidence"):
            problems.append("missing_implementation_evidence")
        if not capability.get("golden_samples"):
            problems.append("missing_golden_sample")
        if _entry_framework_conflicts(capability, rule):
            problems.append("framework_probe_conflict")
        if capability.get("missing"):
            problems.append("capability_reports_missing_evidence")
        if capability.get("conflicting"):
            problems.append("capability_reports_conflicting_evidence")

    refs = list(_nested_evidence_ids(capability))
    if not refs:
        refs.extend(_fallback_evidence_refs(rule.adapter_id, evidence))
    missing_refs = [
        evidence_id
        for evidence_id in refs
        if evidence_id not in evidence_by_id
    ]
    if not refs and support_status == "ready":
        problems.append("missing_evidence_reference")
    if missing_refs:
        problems.append("referenced_probe_evidence_missing")
    if problems:
        support_status = "unknown"
        reason_codes = [
            code for code in reason_codes if not code.startswith("support_")
        ]
        reason_codes.extend(
            list(dict.fromkeys(("support_unknown", *problems)))
        )

    unique_refs = tuple(dict.fromkeys(refs))
    required_inputs = _required_inputs_from_capability(
        capability,
        adapter_id=rule.adapter_id,
        extra_problems=tuple(problems),
        include_default=support_status == "unknown",
    )
    return _Candidate(
        rule=rule,
        capability=capability,
        confidence=confidence,
        support_status=support_status,
        evidence_refs=unique_refs,
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        required_inputs=required_inputs,
    )


def _select_candidate(
    candidates: Sequence[_Candidate],
    framework_hint: object,
) -> tuple[_Candidate | None, bool]:
    if not candidates:
        return None, False
    highest_priority = max(
        SUPPORT_PRIORITY.get(candidate.support_status, 0)
        for candidate in candidates
    )
    ranked = sorted(
        (
            candidate
            for candidate in candidates
            if SUPPORT_PRIORITY.get(candidate.support_status, 0)
            == highest_priority
        ),
        key=lambda candidate: (
            -candidate.confidence,
            candidate.rule.adapter_id,
        ),
    )
    if len(ranked) == 1:
        return ranked[0], False
    top_confidence = ranked[0].confidence
    if top_confidence - ranked[1].confidence >= MIN_CONFIDENCE_LEAD:
        return ranked[0], False
    contenders = [
        candidate
        for candidate in ranked
        if top_confidence - candidate.confidence < MIN_CONFIDENCE_LEAD
    ]
    hinted = [
        candidate
        for candidate in contenders
        if exact_hint_matches(candidate.rule, framework_hint)
    ]
    if len(hinted) == 1:
        selected = hinted[0]
        return (
            _Candidate(
                rule=selected.rule,
                capability=selected.capability,
                confidence=selected.confidence,
                support_status=selected.support_status,
                evidence_refs=selected.evidence_refs,
                reason_codes=tuple(
                    dict.fromkeys(
                        (*selected.reason_codes, "framework_hint_tiebreak")
                    )
                ),
                required_inputs=selected.required_inputs,
            ),
            False,
        )
    return None, True


def _base_case_result(case_id: str) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "decision": "blocked",
        "adapter_id": None,
        "route_kind": None,
        "route": None,
        "routes_by_side": None,
        "comparison": None,
        "support_status": "unknown",
        "evidence_refs": [],
        "reason_codes": [],
        "required_inputs": [],
        "errors": [],
    }


def _gap_case(
    case_id: str,
    *,
    adapter_id: str | None,
    support_status: str,
    reason_codes: Sequence[str],
    required_inputs: Sequence[Mapping[str, Any]] = (),
    errors: Sequence[Mapping[str, Any]] = (),
    evidence_refs: Sequence[str] = (),
) -> dict[str, Any]:
    result = _base_case_result(case_id)
    result.update(
        {
            "decision": "capability_gap",
            "adapter_id": adapter_id,
            "support_status": support_status,
            "reason_codes": list(dict.fromkeys(reason_codes)),
            "required_inputs": [dict(item) for item in required_inputs],
            "errors": [dict(item) for item in errors],
            "evidence_refs": list(dict.fromkeys(evidence_refs)),
        }
    )
    return result


def _manual_or_blocked_gap(case: Mapping[str, Any], case_id: str) -> dict[str, Any]:
    automation_status = str(case.get("automation_status") or "automatable")
    blockers = case.get("automation_blockers")
    blocker_values = (
        [str(item) for item in blockers if str(item).strip()]
        if isinstance(blockers, list)
        else []
    )
    primary_reason = (
        "manual_case"
        if automation_status == "manual"
        else "upstream_blocked"
    )
    errors: list[dict[str, Any]] = []
    required_inputs: list[dict[str, Any]] = []
    for blocker in blocker_values:
        errors.append(
            {
                "code": primary_reason,
                "message": blocker,
                "blocking": True,
            }
        )
        if automation_status == "blocked":
            required_inputs.append(
                {
                    "code": "upstream_blocker",
                    "field": "/automation_blockers",
                    "message": blocker,
                    "blocking": True,
                }
            )
    if not errors:
        errors.append(
            {
                "code": primary_reason,
                "message": (
                    "Case is explicitly manual"
                    if automation_status == "manual"
                    else "Case is blocked upstream"
                ),
                "blocking": True,
            }
        )
    return _gap_case(
        case_id,
        adapter_id=None,
        support_status="unsupported",
        reason_codes=(primary_reason, *blocker_values),
        required_inputs=required_inputs,
        errors=errors,
    )


def _unsupported_surface(case: Mapping[str, Any], case_id: str) -> dict[str, Any]:
    routing = case.get("routing")
    routing_map = routing if isinstance(routing, Mapping) else {}
    surface = str(routing_map.get("test_surface") or "unknown")
    if surface == "cross_contract":
        return _gap_case(
            case_id,
            adapter_id="cross_contract",
            support_status="unsupported",
            reason_codes=("cross_contract_deferred_c16",),
            required_inputs=[
                {
                    "code": "cross_contract_phase_gap",
                    "field": "/routing/test_surface",
                    "message": (
                        "Cross-entry contract routing and comparison are owned "
                        "by C16"
                    ),
                    "blocking": True,
                }
            ],
            errors=[
                {
                    "code": "cross_contract_deferred_c16",
                    "message": (
                        "C08 does not fabricate dual-entry routes; C16 consumes "
                        "independent JS and Native decisions"
                    ),
                    "blocking": True,
                }
            ],
        )
    return _gap_case(
        case_id,
        adapter_id=None,
        support_status="unsupported",
        reason_codes=("surface_not_supported", f"surface:{surface}"),
    )


def _ambiguous_case(
    case_id: str,
    candidates: Sequence[_Candidate],
) -> dict[str, Any]:
    evidence_refs = list(
        dict.fromkeys(
            evidence_id
            for candidate in candidates
            for evidence_id in candidate.evidence_refs
        )
    )
    candidate_records = [
        {
            "adapter_id": candidate.rule.adapter_id,
            "support_status": candidate.support_status,
            "confidence": candidate.confidence,
        }
        for candidate in candidates
    ]
    return {
        **_base_case_result(case_id),
        "decision": "blocked",
        "support_status": "unknown",
        "evidence_refs": evidence_refs,
        "reason_codes": ["ambiguous_route"],
        "required_inputs": [
            {
                "code": "framework_hint_disambiguation",
                "field": "/routing/framework_hint",
                "message": (
                    "Provide one exact framework hint for a near-tie candidate"
                ),
                "blocking": True,
            },
            {
                "code": "candidate_conflicts",
                "field": "/capabilities",
                "message": "Multiple adapter candidates remain in the tie window",
                "blocking": True,
                "candidates": candidate_records,
            },
        ],
        "errors": [
            {
                "code": "ambiguous_route",
                "message": "Multiple same-status candidates are within the confidence tie window",
                "candidates": candidate_records,
                "blocking": True,
            }
        ],
    }


def _route_case(
    *,
    case: Mapping[str, Any],
    capabilities: Mapping[str, Mapping[str, Any]],
    evidence: Sequence[Mapping[str, Any]],
    evidence_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    case_id = str(case.get("id") or "")
    automation_status = case.get("automation_status")
    if automation_status in {"manual", "blocked"}:
        return _manual_or_blocked_gap(case, case_id)

    routing = case.get("routing")
    routing_map = routing if isinstance(routing, Mapping) else {}
    surface = str(routing_map.get("test_surface") or "unknown")
    if surface not in SINGLE_SURFACES:
        return _unsupported_surface(case, case_id)

    candidates: list[_Candidate] = []
    for rule in rules_for_surface(surface):
        capability = capabilities.get(rule.adapter_id)
        if capability is None:
            continue
        candidate = _candidate(
            rule=rule,
            capability=capability,
            case=case,
            evidence=evidence,
            evidence_by_id=evidence_by_id,
        )
        if candidate is not None:
            candidates.append(candidate)
    if not candidates:
        return {
            **_base_case_result(case_id),
            "decision": "blocked",
            "support_status": "unknown",
            "reason_codes": ["no_candidate_above_confidence"],
            "required_inputs": [
                {
                    "code": "matching_adapter_evidence",
                    "field": "/capabilities",
                    "message": (
                        "Probe must contain matching adapter evidence with "
                        "confidence >= 0.60"
                    ),
                    "blocking": True,
                }
            ],
            "errors": [
                {
                    "code": "no_candidate_above_confidence",
                    "message": "No adapter candidate reached the routing threshold",
                    "blocking": True,
                }
            ],
        }

    selected, ambiguous = _select_candidate(
        candidates,
        routing_map.get("framework_hint"),
    )
    if ambiguous:
        comparable = sorted(
            candidates,
            key=lambda item: (
                -SUPPORT_PRIORITY.get(item.support_status, 0),
                -item.confidence,
                item.rule.adapter_id,
            ),
        )
        return _ambiguous_case(case_id, comparable)
    assert selected is not None
    common = {
        "adapter_id": selected.rule.adapter_id,
        "support_status": selected.support_status,
        "evidence_refs": list(selected.evidence_refs),
        "reason_codes": list(selected.reason_codes),
        "required_inputs": list(selected.required_inputs),
    }
    if selected.support_status == "ready":
        return {
            **_base_case_result(case_id),
            **common,
            "decision": "routed",
            "route_kind": "single",
            "route": {
                "test_surface": surface,
                "execution_target": routing_map.get("execution_target"),
                "runtime": routing_map.get("runtime"),
                "framework": selected.rule.framework,
                "runner": selected.rule.runner_for(
                    str(routing_map.get("execution_target"))
                ),
                "dependency_mode": selected.rule.dependency_mode_for(
                    str(routing_map.get("execution_target"))
                ),
                "support_status": "ready",
            },
        }
    if selected.support_status in {"skeleton", "unsupported"}:
        reason_codes = list(selected.reason_codes)
        if selected.support_status == "unsupported":
            reason_codes.append("explicit_unsupported")
        return {
            **_base_case_result(case_id),
            **common,
            "decision": "capability_gap",
            "reason_codes": list(dict.fromkeys(reason_codes)),
        }
    return {
        **_base_case_result(case_id),
        **common,
        "decision": "blocked",
        "support_status": "unknown",
        "errors": [
            {
                "code": code,
                "message": f"{selected.rule.adapter_id} routing evidence is incomplete",
                "blocking": True,
            }
            for code in selected.reason_codes
            if code.startswith(("missing_", "invalid_", "referenced_"))
        ],
    }


def build_route_decision(
    design_path: Path | str,
    probe_path: Path | str,
    *,
    allow_draft: bool = False,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Validate both inputs and produce a route_decision 1.0 document."""

    design_source = Path(design_path)
    probe_source = Path(probe_path)
    design = load_document(design_source)
    probe = load_document(probe_source)

    _schema_guard(
        "design",
        "design-interface-1.0.schema.json",
        design,
    )
    _schema_guard(
        "repository_probe",
        "repository-probe-1.0.schema.json",
        probe,
    )
    validate_document(
        "design",
        design,
        design_source,
        allow_draft=allow_draft,
    )
    validate_document(
        "probe",
        probe,
        probe_source,
        allow_draft=allow_draft,
    )

    binding = _validate_probe_binding(
        design=design,
        probe=probe,
        design_path=design_source,
        probe_path=probe_source,
    )
    _, capabilities = _validate_registry(probe)
    repository_validation = _validate_repository(probe)

    evidence_values, evidence_by_id = _evidence_index(probe)
    cases_value = design.get("test_cases")
    if not isinstance(cases_value, list) or not cases_value:
        raise _contract_error(
            "design test_cases must contain at least one case",
            evidence=[{"path": "/test_cases"}],
        )
    case_results: list[dict[str, Any]] = []
    for index, case in enumerate(cases_value):
        if not isinstance(case, Mapping):
            raise _contract_error(
                "design test case must be an object",
                evidence=[{"path": f"/test_cases/{index}"}],
            )
        case_results.append(
            _route_case(
                case=case,
                capabilities=capabilities,
                evidence=evidence_values,
                evidence_by_id=evidence_by_id,
            )
        )

    summary = {
        "total": len(case_results),
        "routed": sum(
            item["decision"] == "routed" for item in case_results
        ),
        "capability_gap": sum(
            item["decision"] == "capability_gap" for item in case_results
        ),
        "blocked": sum(
            item["decision"] == "blocked" for item in case_results
        ),
    }
    status = design.get("document_status")
    validation_mode = design.get("validation_mode")
    return {
        "schema_version": "1.0",
        "source_design_sha256": binding["source_design_sha256"],
        "source_test_cases_sha256": binding["source_test_cases_sha256"],
        "source_test_cases_path": binding["source_test_cases_path"],
        "source_probe_sha256": sha256_file(probe_source),
        "adapter_registry_version": ADAPTER_REGISTRY_VERSION,
        "document_status": status,
        "source_document_status": status,
        "validation_mode": validation_mode,
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "assumptions": list(design.get("assumptions") or []),
        "open_items": list(design.get("open_items") or []),
        "repository_validation": repository_validation,
        "cases": case_results,
        "summary": summary,
        "generated_at": generated_at or _now(),
    }


def route_cases(
    design_path: Path | str,
    probe_path: Path | str,
    *,
    allow_draft: bool = False,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Compatibility name for callers that import the routing operation."""

    return build_route_decision(
        design_path,
        probe_path,
        allow_draft=allow_draft,
        generated_at=generated_at,
    )


__all__ = ["build_route_decision", "route_cases"]
