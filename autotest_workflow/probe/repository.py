"""Deterministic, bounded, read-only repository probing."""

from __future__ import annotations

import ast
import configparser
import hashlib
import json
import os
import re
import stat
import subprocess
import threading
import time
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping, Sequence
import tomllib

from autotest_workflow.adapters.registry import (
    ADAPTER_REGISTRY_VERSION,
    ADAPTERS_BY_ID,
    adapter_versions_for,
    ordered_adapter_ids,
)
from autotest_workflow.cli.common import utc_now
from autotest_workflow.contracts.errors import AutotestError, stable_error_id
from autotest_workflow.io.hashes import sha256_bytes
from autotest_workflow.routing.rules import ADAPTER_RULES_BY_ID
from autotest_workflow.security.redaction import redact_text

from .evidence import (
    BoundedRead,
    EvidenceStore,
    evidence_ref,
    is_link_like,
    mask_remote_url,
    read_bounded_text,
)


def _path_is_link_like(path: Path) -> bool:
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
        return is_link_like(path)
    except (OSError, RuntimeError):
        return True


_EXCLUDED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "vendor",
    "third_party",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "build",
    "out",
    "dist",
    "coverage",
    ".coverage",
    "reports",
    "test-results",
    "test_results",
    "allure-results",
    "htmlcov",
    "logs",
    "log",
}
_ALLOWED_HIDDEN_DIRECTORIES = {".github", ".gitlab"}
_LOCK_FILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "pipfile.lock",
    "cargo.lock",
    "gemfile.lock",
    "composer.lock",
}
_SENSITIVE_FILE_NAMES = {
    ".npmrc",
    ".netrc",
    ".pypirc",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "known_hosts",
}
_SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}
_GENERATED_RESULT_FILE_RE = re.compile(
    r"^(?:test[-_]results|allure[-_]results)(?:[._-].*)?\.(?:json|xml|html|txt)$",
    re.IGNORECASE,
)
_TEXT_SUFFIXES = {
    "",
    ".bat",
    ".c",
    ".cc",
    ".cfg",
    ".cmake",
    ".conf",
    ".cpp",
    ".cxx",
    ".ets",
    ".gn",
    ".gni",
    ".h",
    ".hpp",
    ".ini",
    ".java",
    ".js",
    ".json",
    ".json5",
    ".kt",
    ".md",
    ".mjs",
    ".mk",
    ".ps1",
    ".py",
    ".rst",
    ".sh",
    ".toml",
    ".ts",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
}
_SPECIAL_FILE_NAMES = {
    "cmakelists.txt",
    "makefile",
    "meson.build",
    "build.gn",
    "build.bazel",
    "workspace",
    "workspace.bazel",
    "jenkinsfile",
    "dockerfile",
    "hvigorw",
}
_CONFIG_FILE_TOKENS = {
    "package.json",
    "pytest.ini",
    "setup.cfg",
    "pyproject.toml",
    "tox.ini",
    "cmakelists.txt",
    "binding.gyp",
    "meson.build",
    "build.gn",
    "module.json5",
    "oh-package.json5",
    "build-profile.json5",
    "config.yaml",
    "config.yml",
}
_TEST_PYTHON_RE = re.compile(r"^(?:test_.*|.*_test)\.py$", re.IGNORECASE)
_GENERIC_PYTEST_TEST_RE = re.compile(
    r"(?m)^[ \t]*(?:async[ \t]+)?def[ \t]+(test[A-Za-z0-9_]*)[ \t]*\("
)
_GTEST_TEST_RE = re.compile(
    r"\b(TEST|TEST_F|TEST_P|TYPED_TEST)[ \t]*\([ \t]*"
    r"([A-Za-z_][A-Za-z0-9_]*)[ \t]*,[ \t]*([A-Za-z_][A-Za-z0-9_]*)[ \t]*\)"
)
_JS_TEST_RE = re.compile(
    r"(?m)^[ \t]*(?:test|it|specify)[ \t]*\([ \t]*"
    r"['\"]([^'\"\r\n]{1,180})['\"]"
)
_CPPTEST_TEST_RE = re.compile(
    r"\b(?:CPPTEST|HWTEST|OHOS_TEST)[A-Z_]*[ \t]*\([^)]*\)"
)
_HWTEST_F_NODE_RE = re.compile(
    r"\bHWTEST_F[ \t]*\([ \t]*"
    r"([A-Za-z_][A-Za-z0-9_]*)[ \t]*,[ \t]*"
    r"([A-Za-z_][A-Za-z0-9_]*)[ \t]*(?:,[^)]*)?\)"
)
_HCPPTEST_SUITE_RE = re.compile(
    r"\bhcpptest_suite[ \t]*\([ \t]*\"([^\"]+)\""
)
_HYPIUM_DESCRIBE_RE = re.compile(
    r"\bdescribe[ \t]*\([ \t]*['\"]([^'\"\r\n]{1,180})['\"]"
)
_HYPIUM_IT_RE = re.compile(
    r"\bit[ \t]*\([ \t]*['\"]([^'\"\r\n]{1,180})['\"]"
)
_HYPIUM_DEPENDENCY_RE = re.compile(
    r"[\"']@ohos/hypium[\"'][ \t]*:[ \t]*[\"']([^\"']+)[\"']"
)
_HYPIUM_MODULE_NAME_RE = re.compile(
    r"[\"']name[\"'][ \t]*:[ \t]*[\"']([^\"']+)[\"']"
)
_HYPIUM_TEST_ABILITY_RE = re.compile(
    r"[\"']mainElement[\"'][ \t]*:[ \t]*[\"']([^\"']+)[\"']"
)
_HYPIUM_JS_SUITE_TARGET_RE = re.compile(
    r"\bohos_js_app_suite[ \t]*\([ \t]*\"([^\"]+)\""
)
_REFERENCE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_GIT_REVISION_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_HYPIUM_VERSION = "1.0.11"
_HYPIUM_BUNDLE_NAME = "com.uitest.acts"
_HYPIUM_MODULE_NAME = "entry_test"
_HYPIUM_TEST_ABILITY = "TestAbility"
_HYPIUM_TEST_RUNNER = "OpenHarmonyTestRunner"
_HYPIUM_DRIVER_TYPE = "OHJSUnitTest"
_HYPIUM_BUILD_TARGET = "ActsUiTest"
_HYPIUM_REFERENCE_SOURCE_ROOT = (
    "/home/jiangsongrun/aiottest2/openharmony"
)
_HYPIUM_REFERENCE_SOURCE_HOST = "192.168.81.180"
_HYPIUM_CASE_NODE = (
    "uitestUiWindowTest#testApi9_UiWindow_getBundleName"
)
_HYPIUM_EXPECTED_BUNDLE = "com.uitestScene.acts"
_HYPIUM_SOURCE_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/"
    "UitestUiWindow.test.ets"
)
_HYPIUM_BUILD_SCRIPT_REL = "build.sh"
_HYPIUM_BUILD_SCRIPT_SHA256 = (
    "510f780f85f68d105292d054791c4fbb"
    "854ab55bd6d9c67481eeb5e83401f04f"
)
_HYPIUM_HAP_NAMES = (
    "ActsUiTest.hap",
    "ActsUiTestScene.hap",
    "ActsUiTestEntry.hap",
)
_HYPIUM_REFERENCE_MODULE = "test/xts/acts/testfwk/uitest"
_HYPIUM_REFERENCE_FILES = (
    _HYPIUM_BUILD_SCRIPT_REL,
    "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/"
    "oh_jsunit_driver.py",
    f"{_HYPIUM_REFERENCE_MODULE}/BUILD.gn",
    f"{_HYPIUM_REFERENCE_MODULE}/oh-package.json5",
    f"{_HYPIUM_REFERENCE_MODULE}/Test.json",
    f"{_HYPIUM_REFERENCE_MODULE}/entry/src/ohosTest/module.json5",
    f"{_HYPIUM_REFERENCE_MODULE}/entry/src/ohosTest/ets/"
    "testability/TestAbility.ets",
    f"{_HYPIUM_REFERENCE_MODULE}/entry/src/ohosTest/ets/"
    "testrunner/OpenHarmonyTestRunner.ts",
    _HYPIUM_SOURCE_REL,
)
_XDEVICE_README = "test/testfwk/xdevice/README_zh.md"
_UNKNOWN_REFERENCE_SOURCES_NO_GIT = "UNKNOWN-REFERENCE-SOURCES-NO-GIT"
_PROFILE_TOKENS: Mapping[str, tuple[str, ...]] = {
    "pytest": ("pytest", "conftest", "test_"),
    "gtest": ("gtest", "gmock", "googletest"),
    "uitest": ("uitest", "ui_test", "appium", "uiautomator", "selenium"),
    "hypium_ui": ("hypium_ui", "hypium", "uidriver", "uitest"),
    "node_js": ("node_js", "node.js", "jest", "mocha", "vitest"),
    "js_binding_host": ("js_binding", "binding_host", "napi", "n-api", "jsi"),
    "jsunit_lite": ("jsunit_lite", "jsunit", "xdevice"),
    "cpptestlite": ("cpptestlite", "cpp_test_lite", "xdevice"),
    "arkts": ("arkts", "arkxtest", "@ohos/hypium"),
    "cross_contract": ("cross_contract", "cross-contract", "contract_vector"),
}
_MAX_ISSUES = 100
_GIT_MAX_OUTPUT_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class PythonTestNode:
    node_id: str
    fixture_arguments: tuple[str, ...]
    decorators: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PythonMetadata:
    valid: bool
    test_nodes: tuple[PythonTestNode, ...] = ()
    fixtures: tuple[str, ...] = ()
    imports: tuple[str, ...] = ()
    has_code: bool = False


@dataclass(frozen=True, slots=True)
class TextFileRecord:
    path: Path
    relative_path: str
    text: str
    sha256: str
    size_bytes: int
    evidence_ref: dict[str, Any]
    roles: tuple[str, ...]
    python: PythonMetadata | None
    package_document: dict[str, Any] | None

    @property
    def name(self) -> str:
        return PurePosixPath(self.relative_path).name

    @property
    def suffix(self) -> str:
        return PurePosixPath(self.relative_path).suffix.lower()

    @property
    def lower_text(self) -> str:
        return self.text.casefold()


@dataclass(frozen=True, slots=True)
class GitSnapshot:
    head: str | None
    branch: str | None
    status_digest: str
    dirty: bool
    remote_masked: str | None
    head_error: str | None
    status_error: str | None
    explicit_reference: bool = False

    @property
    def has_head(self) -> bool:
        return self.head is not None

    @property
    def has_status(self) -> bool:
        return self.status_error is None


@dataclass(frozen=True, slots=True)
class ProbeIssue:
    sequence: int
    code: str
    message: str
    relative_path: str | None = None
    evidence_ref: dict[str, Any] | None = None


@dataclass(slots=True)
class ScanSnapshot:
    root: Path
    files: list[TextFileRecord] = field(default_factory=list)
    directories: list[str] = field(default_factory=list)
    issues: list[ProbeIssue] = field(default_factory=list)
    files_considered: int = 0
    directories_considered: int = 0
    skipped_links: int = 0
    limit_reached: bool = False
    timed_out: bool = False
    collection_complete: bool = True
    issue_count: int = 0
    issues_truncated: bool = False


@dataclass(frozen=True, slots=True)
class NodeCandidate:
    file: TextFileRecord
    node_id: str
    fixture_arguments: tuple[str, ...] = ()
    fixture_name: str | None = None
    suite_name: str | None = None
    execution_target: str | None = None


@dataclass(frozen=True, slots=True)
class HypiumCandidate:
    file: TextFileRecord
    describe: str
    it: str
    body: str
    ui_operation: str

    @property
    def node_id(self) -> str:
        return f"{self.describe}#{self.it}"


@dataclass(slots=True)
class Assessment:
    hint: str
    implementation: list[dict[str, Any]] = field(default_factory=list)
    samples: list[dict[str, Any]] = field(default_factory=list)
    execution: list[dict[str, Any]] = field(default_factory=list)
    runtime: list[dict[str, Any]] = field(default_factory=list)
    device: list[dict[str, Any]] = field(default_factory=list)
    evidence_refs: list[dict[str, Any]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    conflicting: list[str] = field(default_factory=list)
    declaration: list[dict[str, Any]] = field(default_factory=list)


def preferred_test_node_ids(cases: Iterable[Mapping[str, Any]]) -> list[str]:
    preferred: list[str] = []
    for case in cases:
        if not isinstance(case, Mapping):
            continue
        test_data = case.get("test_data")
        if not isinstance(test_data, Mapping):
            continue
        node_id = test_data.get("node_id")
        if not isinstance(node_id, str) or not node_id.strip():
            continue
        normalized = node_id.strip().replace("\\", "/")
        if normalized not in preferred:
            preferred.append(normalized)
    return preferred


def design_adapter_ids(cases: Iterable[Mapping[str, Any]]) -> set[str]:
    """Resolve the static adapter domains implicated by design routing hints."""

    selected: set[str] = set()
    for case in cases:
        if not isinstance(case, Mapping):
            continue
        routing = case.get("routing")
        if not isinstance(routing, Mapping):
            continue
        surface = str(routing.get("test_surface") or "unknown")
        target = str(routing.get("execution_target") or "unknown")
        runtime = str(routing.get("runtime") or "unknown")

        if surface in {"cli", "scenario"}:
            selected.add("pytest")
        elif surface == "native_api":
            if runtime == "openharmony_small":
                selected.add("cpptestlite")
            else:
                selected.add("gtest")
        elif surface == "js_api":
            if runtime == "openharmony_small":
                selected.add("jsunit_lite")
            elif runtime == "openharmony_standard":
                selected.add("arkts")
            elif target == "host":
                selected.update({"node_js", "js_binding_host"})
            elif target == "device" and runtime == "embedded_linux":
                selected.add("jsunit_lite")
        elif surface == "ui":
            if runtime == "openharmony_standard":
                selected.add("hypium_ui")
            else:
                selected.add("uitest")
        elif surface == "cross_contract":
            selected.update(
                {
                    "cross_contract",
                    "node_js",
                    "js_binding_host",
                    "jsunit_lite",
                    "gtest",
                    "cpptestlite",
                }
            )

        if (
            target == "device"
            and runtime == "embedded_linux"
            and surface in {"scenario", "cli", "unknown"}
        ):
            selected.add("pytest")
    return selected


def probe_repository(
    repository: Path,
    adapter_ids: Sequence[str],
    *,
    requested_path: str | None = None,
    max_files: int = 5000,
    max_file_bytes: int = 2 * 1024 * 1024,
    timeout_seconds: int = 60,
    preferred_nodes: Sequence[str] = (),
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Create the repository/document portion of a repository_probe record."""

    requested = requested_path or str(Path(repository).absolute())
    root = _resolve_repository_root(repository)
    selected = ordered_adapter_ids(adapter_ids)
    if not selected:
        raise _repository_gap(
            "no registered adapter was selected for repository probing",
            evidence=[{"path": "/adapter_ids"}],
        )

    deadline = time.monotonic() + timeout_seconds
    evidence_store = EvidenceStore()
    initial_git = _capture_git(
        root,
        deadline,
        include_branch_and_remote=True,
    )
    scan = _scan_repository(
        root,
        deadline=deadline,
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        evidence_store=evidence_store,
    )
    final_git = _capture_git(
        root,
        deadline,
        include_branch_and_remote=False,
    )

    issues = list(scan.issues)
    issue_sequence = len(issues)

    if not initial_git.has_head and not initial_git.explicit_reference:
        issues.append(
            ProbeIssue(
                sequence=issue_sequence,
                code="git_revision_unavailable",
                message=initial_git.head_error
                or "git HEAD is unavailable; a ready capability cannot be bound to a revision",
            )
        )
        issue_sequence += 1
    if not initial_git.has_status and not initial_git.explicit_reference:
        issues.append(
            ProbeIssue(
                sequence=issue_sequence,
                code="git_status_unavailable",
                message=initial_git.status_error
                or "git status is unavailable; repository state cannot be certified",
            )
        )
        issue_sequence += 1

    snapshot_changed = False
    if initial_git.has_head:
        if (
            final_git.head != initial_git.head
            or final_git.status_digest != initial_git.status_digest
            or not final_git.has_status
        ):
            snapshot_changed = True
            issues.append(
                ProbeIssue(
                    sequence=issue_sequence,
                    code="repository_changed_during_probe",
                    message=(
                        "git HEAD or working-tree status changed during the probe; "
                        "capability conclusions were downgraded"
                    ),
                )
            )
            issue_sequence += 1

    issue_refs: list[dict[str, Any]] = []
    for index, issue in enumerate(issues):
        ref = evidence_store.add_error(
            code=issue.code,
            message=issue.message,
            relative_path=issue.relative_path,
        )
        rendered = ProbeIssue(
            sequence=issue.sequence,
            code=issue.code,
            message=issue.message,
            relative_path=issue.relative_path,
            evidence_ref=ref,
        )
        if index < len(scan.issues):
            scan.issues[index] = rendered
        else:
            issues[index] = rendered
        issue_refs.append(ref)
    issues.sort(key=lambda item: item.sequence)

    head_ref = evidence_store.add_git(
        name="head",
        value=initial_git.head,
        excerpt_masked=initial_git.head,
    )
    status_ref = evidence_store.add_git(
        name="status_digest",
        value=initial_git.status_digest,
        excerpt_masked=initial_git.status_digest,
    )
    branch_ref = evidence_store.add_git(
        name="branch",
        value=initial_git.branch,
        excerpt_masked=initial_git.branch,
    )
    remote_ref = evidence_store.add_git(
        name="remote_masked",
        value=initial_git.remote_masked,
        excerpt_masked=initial_git.remote_masked,
    )

    analysis_context = _AnalysisContext(
        scan=scan,
        store=evidence_store,
        initial_git=initial_git,
        snapshot_changed=snapshot_changed,
        issue_refs=issue_refs,
        preferred_nodes=list(preferred_nodes),
    )
    capabilities = [
        _build_capability(
            adapter_id,
            analysis_context,
            ADAPTERS_BY_ID[adapter_id].adapter_version,
        )
        for adapter_id in selected
    ]

    error_records = [_issue_record(issue) for issue in issues]
    error_records.sort(key=lambda item: (item["stage"], item["message"], item["error_id"]))

    return {
        "schema_version": "1.0",
        "adapter_registry_version": ADAPTER_REGISTRY_VERSION,
        "adapter_versions": adapter_versions_for(selected),
        "repository": {
            "requested_path": requested,
            "resolved_path": str(root),
            "git_head": initial_git.head,
            "branch": initial_git.branch,
            "dirty": initial_git.dirty,
            "status_digest": initial_git.status_digest,
            "remote_masked": initial_git.remote_masked,
            "git_available": initial_git.has_head and initial_git.has_status,
            "git_stable": not snapshot_changed,
        },
        "scan": {
            "limits": {
                "max_files": max_files,
                "max_file_bytes": max_file_bytes,
                "timeout_seconds": timeout_seconds,
            },
            "files_considered": scan.files_considered,
            "files_evidenced": len(scan.files),
            "directories_considered": scan.directories_considered,
            "skipped_links": scan.skipped_links,
            "limit_reached": scan.limit_reached,
            "timed_out": scan.timed_out,
            "collection_complete": scan.collection_complete,
            "issue_count": len(issues),
            "issues_truncated": scan.issues_truncated,
        },
        "capabilities": capabilities,
        "evidence": evidence_store.records(),
        "errors": error_records,
        "generated_at": generated_at or utc_now(),
        "_git_evidence_refs": [head_ref, status_ref, branch_ref, remote_ref],
    }


@dataclass(slots=True)
class _AnalysisContext:
    scan: ScanSnapshot
    store: EvidenceStore
    initial_git: GitSnapshot
    snapshot_changed: bool
    issue_refs: list[dict[str, Any]]
    preferred_nodes: list[str]


def _resolve_repository_root(repository: Path) -> Path:
    candidate = Path(repository)
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise _repository_gap(
            f"repository root cannot be resolved: {candidate}",
            evidence=[{"path": str(candidate), "error": str(exc)}],
        ) from exc
    if not resolved.is_dir():
        raise _repository_gap(
            f"repository root is not a directory: {candidate}",
            evidence=[{"path": str(candidate)}],
        )
    try:
        with os.scandir(resolved) as entries:
            next(entries, None)
    except OSError as exc:
        raise _repository_gap(
            f"repository root is not readable: {candidate}",
            evidence=[{"path": str(candidate), "error": str(exc)}],
        ) from exc
    return resolved


def _repository_gap(message: str, *, evidence: list[Any]) -> AutotestError:
    return AutotestError(
        message=message,
        error_type="capability_gap",
        exit_code=4,
        stage="REPOSITORY_PROBE",
        evidence=evidence,
        required_action="Provide a readable repository directory and retry",
        owner="user",
    )


def _scan_repository(
    root: Path,
    *,
    deadline: float,
    max_files: int,
    max_file_bytes: int,
    evidence_store: EvidenceStore,
) -> ScanSnapshot:
    snapshot = ScanSnapshot(root=root)
    directory_stack: list[str] = [""]
    max_directories = min(max(max_files * 4 + 256, 1024), 200_000)

    while directory_stack:
        if _deadline_expired(deadline):
            _mark_timeout(snapshot)
            break
        directory_relative = directory_stack.pop()
        absolute_directory = root / Path(directory_relative) if directory_relative else root
        try:
            with os.scandir(absolute_directory) as iterator:
                entries = sorted(iterator, key=lambda item: (item.name.casefold(), item.name))
        except OSError as exc:
            snapshot.collection_complete = False
            _add_issue(
                snapshot,
                code="directory_unreadable",
                message=f"directory could not be read: {exc}",
                relative_path=directory_relative or None,
            )
            continue

        child_directories: list[str] = []
        for entry in entries:
            if _deadline_expired(deadline):
                _mark_timeout(snapshot)
                break

            relative_path = (
                f"{directory_relative}/{entry.name}"
                if directory_relative
                else entry.name
            )
            entry_path = Path(entry.path)

            if entry.name.startswith(".") and entry.name not in _ALLOWED_HIDDEN_DIRECTORIES:
                if entry.name == ".env" or entry.name.startswith(".env."):
                    continue
                if entry.name not in {".github", ".gitlab"}:
                    continue

            try:
                link_like = _path_is_link_like(entry_path)
            except OSError:
                link_like = True
            if link_like:
                snapshot.skipped_links += 1
                snapshot.collection_complete = False
                _add_issue(
                    snapshot,
                    code="symlink_or_junction_skipped",
                    message="symbolic link or junction was not followed",
                    relative_path=relative_path,
                )
                continue

            try:
                is_directory = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError as exc:
                snapshot.collection_complete = False
                _add_issue(
                    snapshot,
                    code="entry_unreadable",
                    message=f"filesystem entry could not be inspected: {exc}",
                    relative_path=relative_path,
                )
                continue

            if is_directory:
                if _excluded_directory(entry.name):
                    continue
                snapshot.directories_considered += 1
                snapshot.directories.append(relative_path)
                if snapshot.directories_considered > max_directories:
                    snapshot.collection_complete = False
                    _add_issue(
                        snapshot,
                        code="directory_limit_reached",
                        message="directory traversal limit was reached",
                        relative_path=relative_path,
                    )
                    directory_stack.clear()
                    child_directories.clear()
                    break
                child_directories.append(relative_path)
                continue

            if not is_file:
                continue
            if not _should_include_file(entry.name):
                continue

            snapshot.files_considered += 1
            if snapshot.files_considered > max_files:
                snapshot.limit_reached = True
                snapshot.collection_complete = False
                _add_issue(
                    snapshot,
                    code="file_limit_reached",
                    message=f"file collection limit of {max_files} was reached",
                    relative_path=relative_path,
                )
                break

            read = read_bounded_text(entry_path, max_bytes=max_file_bytes)
            if read.status == "readable":
                record = _make_text_file_record(
                    entry_path,
                    relative_path,
                    read,
                    evidence_store,
                )
                snapshot.files.append(record)
            elif read.status == "link":
                snapshot.collection_complete = False
                _add_issue(
                    snapshot,
                    code="linked_file_skipped",
                    message=read.error or "linked file was skipped",
                    relative_path=relative_path,
                )
            elif read.status in {"too_large", "unreadable", "not_regular"}:
                snapshot.collection_complete = False
                _add_issue(
                    snapshot,
                    code=f"file_{read.status}",
                    message=read.error or f"file read failed: {read.status}",
                    relative_path=relative_path,
                )
            # Non-text binary files are outside the static evidence domain.

        if snapshot.limit_reached or snapshot.timed_out:
            break
        for child in reversed(child_directories):
            directory_stack.append(child)

    snapshot.files.sort(key=lambda item: item.relative_path)
    snapshot.directories.sort()
    snapshot.issue_count = len(snapshot.issues)
    return snapshot


def _make_text_file_record(
    path: Path,
    relative_path: str,
    read: BoundedRead,
    evidence_store: EvidenceStore,
) -> TextFileRecord:
    assert read.text is not None
    assert read.sha256 is not None
    assert read.size_bytes is not None
    python_metadata = _parse_python(relative_path, read.text)
    package_document = _parse_package_json(relative_path, read.text)
    roles = _initial_roles(relative_path, python_metadata)
    kind = _evidence_kind(relative_path, roles)
    ref = evidence_store.add_file(
        relative_path=relative_path,
        read=read,
        kind=kind,
        roles=roles,
    )
    return TextFileRecord(
        path=path,
        relative_path=relative_path,
        text=read.text,
        sha256=read.sha256,
        size_bytes=read.size_bytes,
        evidence_ref=ref,
        roles=tuple(roles),
        python=python_metadata,
        package_document=package_document,
    )


def _initial_roles(
    relative_path: str,
    python_metadata: PythonMetadata | None,
) -> list[str]:
    name = PurePosixPath(relative_path).name.casefold()
    lower_path = relative_path.casefold()
    roles: list[str] = []
    if name.startswith("readme"):
        roles.append("documentation")
    if name in _CONFIG_FILE_TOKENS or Path(name).suffix in {
        ".ini",
        ".toml",
        ".cfg",
        ".yaml",
        ".yml",
        ".json",
        ".json5",
        ".xml",
    }:
        roles.append("configuration")
    if name == "requirements.txt" or name.startswith("requirements-"):
        roles.append("runtime_declaration")
    if name == "conftest.py":
        roles.append("fixture_module")
    if python_metadata is not None and python_metadata.fixtures:
        roles.append("fixture")
    if python_metadata is not None and python_metadata.test_nodes:
        roles.append("test")
    if _is_runner_path(lower_path):
        roles.append("runner_candidate")
    if not roles:
        roles.append("source")
    return sorted(set(roles))


def _evidence_kind(relative_path: str, roles: Sequence[str]) -> str:
    name = PurePosixPath(relative_path).name.casefold()
    if "test" in roles:
        return "sample"
    if "configuration" in roles:
        return "config"
    if "runner_candidate" in roles:
        return "entrypoint"
    if "runtime_declaration" in roles:
        return "runtime"
    if name.startswith("readme"):
        return "file"
    return "file"


def _parse_python(relative_path: str, text: str) -> PythonMetadata | None:
    if PurePosixPath(relative_path).suffix.lower() != ".py":
        return None
    try:
        module = ast.parse(text, filename=relative_path)
    except (SyntaxError, ValueError):
        return PythonMetadata(valid=False)

    imports: set[str] = set()
    fixtures: set[str] = set()
    nodes: list[PythonTestNode] = []
    multiple_tests = _is_python_test_filename(relative_path)

    for statement in module.body:
        if isinstance(statement, ast.Import):
            imports.update(alias.name for alias in statement.names)
        elif isinstance(statement, ast.ImportFrom) and statement.module:
            imports.add(statement.module)

    for statement in module.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decorators = tuple(_decorator_name(item) for item in statement.decorator_list)
            if _is_fixture_decorator(decorators):
                fixtures.add(statement.name)
            if multiple_tests and _is_test_function_name(statement.name):
                nodes.append(
                    PythonTestNode(
                        node_id=f"{relative_path}::{statement.name}",
                        fixture_arguments=tuple(
                            argument.arg for argument in statement.args.args
                        ),
                        decorators=decorators,
                    )
                )
        elif isinstance(statement, ast.ClassDef) and statement.name.startswith("Test"):
            for child in statement.body:
                if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                decorators = tuple(
                    _decorator_name(item) for item in child.decorator_list
                )
                if not _is_test_function_name(child.name):
                    continue
                nodes.append(
                    PythonTestNode(
                        node_id=(
                            f"{relative_path}::{statement.name}::{child.name}"
                        ),
                        fixture_arguments=tuple(
                            argument.arg for argument in child.args.args
                        ),
                        decorators=decorators,
                    )
                )

    return PythonMetadata(
        valid=True,
        test_nodes=tuple(nodes),
        fixtures=tuple(sorted(fixtures)),
        imports=tuple(sorted(imports)),
        has_code=_module_has_code(module),
    )


def _module_has_code(module: ast.Module) -> bool:
    for statement in module.body:
        if isinstance(statement, ast.Pass):
            continue
        if isinstance(statement, ast.Expr) and isinstance(
            statement.value,
            ast.Constant,
        ):
            continue
        return True
    return False


def _parse_package_json(relative_path: str, text: str) -> dict[str, Any] | None:
    if PurePosixPath(relative_path).name.casefold() != "package.json":
        return None
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _decorator_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _decorator_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    if isinstance(node, ast.Call):
        return _decorator_name(node.func)
    return ""


def _is_fixture_decorator(decorators: Sequence[str]) -> bool:
    return any(
        name in {
            "pytest.fixture",
            "pytest_asyncio.fixture",
            "fixture",
        }
        or name.endswith(".fixture")
        for name in decorators
    )


def _is_test_function_name(name: str) -> bool:
    return name.startswith("test")


def _is_python_test_filename(relative_path: str) -> bool:
    return _TEST_PYTHON_RE.match(PurePosixPath(relative_path).name) is not None


def _should_include_file(name: str) -> bool:
    lower = name.casefold()
    if lower in _LOCK_FILE_NAMES or lower in _SENSITIVE_FILE_NAMES:
        return False
    if _GENERATED_RESULT_FILE_RE.match(name):
        return False
    if lower == ".env" or lower.startswith(".env."):
        return False
    if any(lower.endswith(suffix) for suffix in _SENSITIVE_SUFFIXES):
        return False
    if "credential" in lower or "private_key" in lower:
        return False
    if ".min." in lower:
        return False
    if lower in _SPECIAL_FILE_NAMES:
        return True
    suffix = PurePosixPath(lower).suffix
    if suffix in _TEXT_SUFFIXES:
        if suffix == ".txt" and not (
            lower.startswith("requirements")
            or lower in {"readme.txt", "constraints.txt"}
        ):
            return False
        return True
    return False


def _excluded_directory(name: str) -> bool:
    lower = name.casefold()
    if lower in _EXCLUDED_DIRECTORIES:
        return True
    if lower.startswith(".") and lower not in _ALLOWED_HIDDEN_DIRECTORIES:
        return True
    return lower in {"coverage", "htmlcov"}


def _is_runner_path(lower_path: str) -> bool:
    parts = PurePosixPath(lower_path).parts
    if not parts:
        return False
    name = parts[-1]
    return (
        any(part in {"scripts", "tools", "runner", "runners"} for part in parts[:-1])
        or name.startswith(("run_", "runner_"))
        or name in {"hvigorw", "makefile", "cmakelists.txt"}
    )


def _deadline_expired(deadline: float) -> bool:
    return time.monotonic() >= deadline


def _mark_timeout(snapshot: ScanSnapshot) -> None:
    if snapshot.timed_out:
        return
    snapshot.timed_out = True
    snapshot.collection_complete = False
    _add_issue(
        snapshot,
        code="probe_timeout",
        message="the global repository probe deadline was reached",
    )


def _add_issue(
    snapshot: ScanSnapshot,
    *,
    code: str,
    message: str,
    relative_path: str | None = None,
) -> None:
    snapshot.collection_complete = False
    if len(snapshot.issues) >= _MAX_ISSUES:
        snapshot.issues_truncated = True
        return
    snapshot.issues.append(
        ProbeIssue(
            sequence=len(snapshot.issues),
            code=code,
            message=redact_text(message),
            relative_path=relative_path,
        )
    )


def _capture_git(
    root: Path,
    deadline: float,
    *,
    include_branch_and_remote: bool,
) -> GitSnapshot:
    if _is_explicit_reference_root(root):
        provenance_path = root / "reference-provenance.json"
        identity = _sha256_path(provenance_path)
        if identity is None:
            identity = _UNKNOWN_REFERENCE_SOURCES_NO_GIT.encode("utf-8")
        return GitSnapshot(
            head=None,
            branch=None,
            status_digest=sha256_bytes(identity),
            dirty=False,
            remote_masked=None,
            head_error=None,
            status_error=None,
            explicit_reference=True,
        )
    if _looks_like_reference_root(root) and not (root / ".git").exists():
        message = (
            "bounded reference root does not have a content-valid "
            "provenance marker or a no-Git guarantee"
        )
        return GitSnapshot(
            head=None,
            branch=None,
            status_digest=sha256_bytes(message.encode("utf-8")),
            dirty=False,
            remote_masked=None,
            head_error=message,
            status_error=message,
            explicit_reference=False,
        )

    head_result = _run_git(root, ("rev-parse", "HEAD"), deadline)
    head = _decode_git_text(head_result[1]) if head_result[0] == 0 else None
    head_error = (
        None
        if head is not None
        else _git_error(head_result[2]) or "git rev-parse HEAD failed"
    )

    status_result = _run_git(
        root,
        ("status", "--porcelain=v1", "-z"),
        deadline,
    )
    if status_result[0] == 0:
        records = sorted(
            item for item in status_result[1].split(b"\x00") if item
        )
        normalized_status = b"\x00".join(records)
        status_digest = sha256_bytes(normalized_status)
        dirty = bool(records)
        status_error = None
    else:
        status_digest = sha256_bytes(b"<git-status-unavailable>")
        dirty = False
        status_error = _git_error(status_result[2]) or "git status failed"

    branch: str | None = None
    remote_masked: str | None = None
    if include_branch_and_remote:
        branch_result = _run_git(
            root,
            ("branch", "--show-current"),
            deadline,
        )
        if branch_result[0] == 0:
            branch = _decode_git_text(branch_result[1])
        remote_result = _run_git(
            root,
            ("config", "--get", "remote.origin.url"),
            deadline,
        )
        if remote_result[0] == 0:
            remote_masked = mask_remote_url(_decode_git_text(remote_result[1]))

    return GitSnapshot(
        head=head,
        branch=branch,
        status_digest=status_digest,
        dirty=dirty,
        remote_masked=remote_masked,
        head_error=head_error,
        status_error=status_error,
    )


def _sha256_path(path: Path) -> bytes | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest().encode("ascii")
    except OSError:
        return None


def _reference_marker_files_valid(
    root: Path,
    files: object,
) -> bool:
    if not isinstance(files, Mapping):
        return False
    normalized: dict[str, str] = {}
    for relative, expected_hash in files.items():
        if not isinstance(relative, str) or not relative:
            return False
        pure = PurePosixPath(relative)
        if pure.is_absolute() or ".." in pure.parts:
            return False
        if (
            not isinstance(expected_hash, str)
            or re.fullmatch(r"[0-9a-f]{64}", expected_hash) is None
        ):
            return False
        try:
            candidate = (root / pure.as_posix()).resolve(strict=True)
        except (OSError, RuntimeError):
            return False
        if not candidate.is_relative_to(root) or not candidate.is_file():
            return False
        actual = _sha256_path(candidate)
        if actual is None or actual.decode("ascii") != expected_hash:
            return False
        normalized[pure.as_posix()] = expected_hash
    return all(relative in normalized for relative in _HYPIUM_REFERENCE_FILES)


def _reference_supporting_evidence_valid(
    root: Path,
    supporting: object,
) -> bool:
    if not isinstance(supporting, Mapping) or not supporting:
        return False
    evidence_root = root.parent / "reference-evidence"
    try:
        if _path_is_link_like(evidence_root):
            return False
        resolved_evidence_root = evidence_root.resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    if not resolved_evidence_root.is_dir():
        return False
    for relative, expected_hash in supporting.items():
        if (
            not isinstance(relative, str)
            or not relative
            or not isinstance(expected_hash, str)
            or re.fullmatch(r"[0-9a-f]{64}", expected_hash) is None
        ):
            return False
        pure = PurePosixPath(relative.replace("\\", "/"))
        if (
            pure.is_absolute()
            or not pure.parts
            or ".." in pure.parts
            or re.fullmatch(r"[A-Za-z]:", pure.parts[0]) is not None
        ):
            return False
        try:
            candidate = (
                resolved_evidence_root / pure.as_posix()
            ).resolve(strict=True)
        except (OSError, RuntimeError):
            return False
        if (
            not candidate.is_relative_to(resolved_evidence_root)
            or not candidate.is_file()
        ):
            return False
        actual = _sha256_path(candidate)
        if actual is None or actual.decode("ascii") != expected_hash:
            return False
    return True


def _is_explicit_reference_root(root: Path) -> bool:
    if (root / ".git").exists():
        return False
    provenance_path = root / "reference-provenance.json"
    if not provenance_path.is_file() or _path_is_link_like(provenance_path):
        return False
    try:
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        ValueError,
        RecursionError,
    ):
        return False
    if not isinstance(provenance, Mapping):
        return False
    revision = provenance.get("source_revision")
    return (
        set(provenance)
        == {
            "schema_version",
            "reference_kind",
            "execution_identity",
            "source_repository",
            "source_revision",
            "source_root",
            "source_host",
            "module",
            "case_node",
            "captured_at",
            "files",
            "supporting_evidence",
            "git_metadata_included",
        }
        and
        provenance.get("schema_version") == "1.0"
        and provenance.get("reference_kind")
        == "bounded_openharmony_reference_copy"
        and provenance.get("execution_identity")
        == _UNKNOWN_REFERENCE_SOURCES_NO_GIT
        and provenance.get("source_repository") == "test/xts/acts"
        and isinstance(revision, str)
        and revision == "37cc613a2dfb0d5517bd03f9483f767d6f5eddea"
        and provenance.get("source_root") == _HYPIUM_REFERENCE_SOURCE_ROOT
        and provenance.get("source_host") == _HYPIUM_REFERENCE_SOURCE_HOST
        and provenance.get("module") == _HYPIUM_REFERENCE_MODULE
        and provenance.get("case_node") == _HYPIUM_CASE_NODE
        and isinstance(provenance.get("captured_at"), str)
        and _REFERENCE_DATE_RE.fullmatch(provenance["captured_at"]) is not None
        and _reference_supporting_evidence_valid(
            root,
            provenance.get("supporting_evidence"),
        )
        and _reference_marker_files_valid(root, provenance.get("files"))
        and provenance.get("git_metadata_included") is False
    )


def _looks_like_reference_root(root: Path) -> bool:
    if (root / "reference-provenance.json").exists():
        return True
    return (
        (root / _HYPIUM_SOURCE_REL).is_file()
        and (root / _HYPIUM_BUILD_SCRIPT_REL).is_file()
    )


def _run_git(
    root: Path,
    arguments: tuple[str, ...],
    deadline: float,
) -> tuple[int, bytes, bytes]:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return 124, b"", b"git command skipped after probe deadline"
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
        process = subprocess.Popen(
            ["git", *arguments],
            cwd=root,
            env=environment,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        return 127, b"", str(exc).encode("utf-8", errors="replace")

    streams: dict[str, bytes] = {"stdout": b"", "stderr": b""}
    overflow = threading.Event()

    def read_stream(name: str, stream: Any) -> None:
        try:
            content = stream.read(_GIT_MAX_OUTPUT_BYTES + 1)
        except OSError as exc:
            streams[name] = str(exc).encode("utf-8", errors="replace")
            overflow.set()
            return
        if len(content) > _GIT_MAX_OUTPUT_BYTES:
            streams[name] = content[:_GIT_MAX_OUTPUT_BYTES]
            overflow.set()
            try:
                process.kill()
            except OSError:
                pass
            return
        streams[name] = content

    readers = [
        threading.Thread(
            target=read_stream,
            args=("stdout", process.stdout),
            daemon=True,
        ),
        threading.Thread(
            target=read_stream,
            args=("stderr", process.stderr),
            daemon=True,
        ),
    ]
    try:
        for reader in readers:
            reader.start()

        timed_out = False
        try:
            process.wait(timeout=max(0.01, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                process.kill()
            except OSError:
                pass
            process.wait()
    finally:
        for reader in readers:
            reader.join(timeout=1.0)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()
        for reader in readers:
            if reader.is_alive():
                reader.join(timeout=1.0)

    if overflow.is_set():
        return (
            125,
            streams["stdout"],
            b"git output exceeded the bounded capture limit"
            + streams["stderr"],
        )
    if timed_out:
        return 124, streams["stdout"], b"git command timed out" + streams["stderr"]
    return process.returncode, streams["stdout"], streams["stderr"]


def _decode_git_text(value: bytes) -> str | None:
    text = value.decode("utf-8", errors="replace").strip()
    return text or None


def _git_error(value: bytes) -> str:
    text = value.decode("utf-8", errors="replace").strip()
    return redact_text(text)


def _issue_record(issue: ProbeIssue) -> dict[str, Any]:
    evidence = [issue.evidence_ref] if issue.evidence_ref else []
    return {
        "error_id": stable_error_id(
            stage="REPOSITORY_PROBE",
            case_id=None,
            error_type="capability_gap",
            message=issue.message,
            evidence=evidence,
        ),
        "type": "capability_gap",
        "stage": "REPOSITORY_PROBE",
        "case_id": None,
        "code": issue.code,
        "message": issue.message,
        "evidence": evidence,
        "required_action": "Review the bounded static evidence and restore complete read access",
        "retryable": issue.code
        in {
            "directory_unreadable",
            "entry_unreadable",
            "file_unreadable",
            "probe_timeout",
            "repository_changed_during_probe",
        },
        "owner": "infrastructure",
        "disposition": "open",
    }


def _build_capability(
    adapter_id: str,
    context: _AnalysisContext,
    adapter_version: str,
) -> dict[str, Any]:
    declaration = _unsupported_declarations(context, adapter_id)
    if adapter_id == "pytest":
        assessment = _assess_pytest(context)
    elif adapter_id == "gtest":
        assessment = _assess_gtest(context)
    elif adapter_id == "uitest":
        assessment = _assess_uitest(context)
    elif adapter_id == "hypium_ui":
        assessment = _assess_hypium_ui(context)
    elif adapter_id == "node_js":
        assessment = _assess_node_js(context)
    elif adapter_id == "js_binding_host":
        assessment = _assess_js_binding_host(context)
    elif adapter_id == "jsunit_lite":
        assessment = _assess_jsunit_lite(context)
    elif adapter_id == "cpptestlite":
        assessment = _assess_cpptestlite(context)
    elif adapter_id == "arkts":
        assessment = _assess_arkts(context)
    elif adapter_id == "cross_contract":
        assessment = _assess_cross_contract(context)
    else:
        assessment = Assessment(hint="unknown")
        assessment.missing.append(f"unsupported probe adapter: {adapter_id}")

    assessment.declaration = declaration
    status = _finalize_status(adapter_id, context, assessment)
    evidence_refs = _collect_assessment_refs(assessment)
    capability = {
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "support_status": status,
        "implementation_evidence": deepcopy(assessment.implementation),
        "golden_samples": deepcopy(assessment.samples[:2]),
        "execution_entries": deepcopy(assessment.execution),
        "runtime_evidence": deepcopy(assessment.runtime),
        "device_evidence": deepcopy(assessment.device),
        "missing": _unique_strings(assessment.missing),
        "conflicting": _unique_strings(assessment.conflicting),
        "evidence_refs": evidence_refs,
    }
    if adapter_id == "hypium_ui":
        capability["readiness"] = {
            "discovery": {
                "status": "ready" if status == "ready" else "not_ready",
                "reason_codes": (
                    []
                    if status == "ready"
                    else ["hypium_static_discovery_incomplete"]
                ),
            },
            "build": {
                "status": "not_ready",
                "reason_codes": [
                    "hypium_product_sdk",
                    "hypium_signing_permission_config",
                ],
            },
            "run": {
                "status": "not_ready",
                "reason_codes": [
                    "hypium_build_artifacts",
                    "hypium_device",
                    "hypium_hdc_transport",
                    "hypium_result_backend",
                ],
            },
        }
    return capability


def _finalize_status(
    adapter_id: str,
    context: _AnalysisContext,
    assessment: Assessment,
) -> str:
    if adapter_id == "hypium_ui" and not context.initial_git.explicit_reference:
        if not (context.initial_git.has_head and context.initial_git.has_status):
            assessment.hint = "unknown"
            assessment.conflicting.append(
                "real Git identity requires an available HEAD and stable status"
            )
            assessment.evidence_refs.extend(context.issue_refs)
    if not context.scan.collection_complete:
        assessment.hint = "unknown"
        assessment.missing.append(
            "complete bounded repository scan (file, size, timeout, or link limit reached)"
        )
        assessment.evidence_refs.extend(context.issue_refs)
    if context.snapshot_changed:
        assessment.hint = "unknown"
        assessment.conflicting.append(
            "repository HEAD or working-tree status changed during probing"
        )
        assessment.evidence_refs.extend(context.issue_refs)

    if assessment.declaration:
        has_positive_core = bool(
            assessment.implementation
            or assessment.samples
            or assessment.execution
        )
        if has_positive_core:
            assessment.hint = "unknown"
            assessment.conflicting.append(
                f"{adapter_id} has both an explicit unsupported declaration and positive evidence"
            )
        elif assessment.hint != "unknown":
            assessment.hint = "unsupported"
            assessment.missing.append(
                f"{adapter_id} is explicitly declared unsupported by repository documentation"
            )

    if assessment.hint == "ready":
        if not (
            assessment.implementation
            and assessment.samples
            and assessment.execution
            and not assessment.missing
            and not assessment.conflicting
        ):
            assessment.hint = "skeleton"

    if assessment.hint == "skeleton" and not (
        assessment.implementation
        or assessment.samples
        or assessment.execution
        or assessment.evidence_refs
    ):
        assessment.hint = "unknown"

    if (
        assessment.hint not in {"ready", "unsupported"}
        and not (
        assessment.missing or assessment.conflicting
        )
    ):
        assessment.missing.append(
            f"complete static {adapter_id} implementation, sample, and runner evidence"
        )
    return assessment.hint


def _collect_assessment_refs(assessment: Assessment) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    refs.extend(assessment.evidence_refs)
    refs.extend(assessment.declaration)
    refs.extend(_refs_from_records(assessment.implementation))
    refs.extend(_refs_from_records(assessment.samples))
    refs.extend(_refs_from_records(assessment.execution))
    refs.extend(_refs_from_records(assessment.runtime))
    refs.extend(_refs_from_records(assessment.device))
    unique: dict[str, dict[str, Any]] = {}
    for ref in refs:
        evidence_id = ref.get("evidence_id")
        if isinstance(evidence_id, str):
            unique[evidence_id] = evidence_ref(ref)
    return [
        unique[key]
        for key in sorted(
            unique,
            key=lambda item: (
                str(unique[item].get("relative_path") or ""),
                item,
            ),
        )
    ]


def _refs_from_records(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for record in records:
        ref = {
            key: record[key]
            for key in ("evidence_id", "relative_path", "sha256")
            if key in record
        }
        if ref.get("evidence_id"):
            refs.append(ref)
    return refs


def _assess_pytest(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    configs, invalid_configs = _pytest_configs(files)
    candidates = _python_test_candidates(files)
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    implementation = _python_implementation_files(files)

    if not implementation and selected and configs:
        provider_files = [
            item
            for item in files
            if item.name.casefold() == "conftest.py"
            and item.python is not None
            and any(
                name == "fw_pytest" or name.startswith("fw_pytest.")
                for name in item.python.imports
            )
        ]
        cases_layout = any(
            any(
                part.startswith("cases_")
                for part in PurePosixPath(candidate.file.relative_path).parts
            )
            for candidate in selected
        )
        if provider_files or cases_layout:
            implementation = provider_files[:1] + [
                selected[0].file
            ]

    fixture_files = [
        item
        for item in files
        if item.python is not None and item.python.fixtures
    ]
    execution = _pytest_execution_entries(configs, context)
    runtime = _dependency_evidence(files, "pytest")
    device = _pytest_device_evidence(fixture_files, selected)
    relevant = _profile_relevant_evidence(context, "pytest")
    relevant.extend(item.evidence_ref for item in configs)
    relevant.extend(item.evidence_ref for item, _error in invalid_configs)
    relevant.extend(candidate.file.evidence_ref for candidate in selected)
    relevant.extend(item.evidence_ref for item in implementation)
    relevant.extend(item.evidence_ref for item in fixture_files)

    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(implementation[:2])
    assessment.samples = [_sample_record(candidate) for candidate in selected]
    assessment.execution = execution
    assessment.runtime = runtime
    assessment.device = device
    assessment.evidence_refs = _unique_refs(relevant)

    if not configs:
        assessment.missing.append(
            "pytest configuration entry (pytest.ini, pyproject.toml, or setup.cfg)"
        )
    for item, error in invalid_configs:
        assessment.missing.append(
            f"valid pytest configuration in {item.relative_path}: {error}"
        )
    if not implementation:
        assessment.missing.append("pytest implementation evidence")
    if not selected:
        assessment.missing.append("AST-visible pytest test function")
    if not execution:
        assessment.missing.append("statically supported pytest runner")

    if configs and implementation and selected and execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or implementation or selected or configs:
        assessment.hint = "skeleton"
    return assessment


def _assess_gtest(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    configs = [
        item
        for item in files
        if _is_config_file(item)
        and _contains_any(item.lower_text, ("gtest", "gmock", "googletest"))
    ]
    candidates = _gtest_candidates(files)
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    sample_paths = {candidate.file.relative_path for candidate in selected}
    product_implementation = [
        item
        for item in files
        if item.suffix in {".c", ".cc", ".cpp", ".cxx"}
        and item.relative_path not in sample_paths
        and not _is_test_path(item.relative_path)
    ]
    canonical_config = next(
        (
            item
            for item in configs
            if item.relative_path == "cpp/CMakeLists.txt"
            and any(
                candidate.file.relative_path.startswith("cpp/")
                for candidate in selected
            )
        ),
        next(
            (item for item in configs if item.relative_path == "CMakeLists.txt"),
            None,
        ),
    )
    host_layout = (
        canonical_config is not None
        and canonical_config.relative_path == "cpp/CMakeLists.txt"
        and bool(selected)
        and all(
            candidate.file.relative_path.startswith("cpp/")
            for candidate in selected
        )
    )
    selected_sources = [candidate.file for candidate in selected]
    implementation = _unique_text_files(
        [
            *product_implementation[:1],
            *selected_sources,
            *([canonical_config] if canonical_config is not None else []),
        ]
    )
    execution = _gtest_execution_entries(files, configs, context)
    if host_layout and canonical_config is not None:
        execution = [
            {
                **_execution_entry(
                    argv=[
                        "cmake",
                        "--build",
                        "${RUN_ROOT}/build-host",
                        "--target",
                        "fw_gtest_smoke",
                    ],
                    cwd=".",
                    framework="gtest",
                    files=[canonical_config],
                    context=context,
                ),
                "execution_target": "host",
                "runner": "fw_gtest_driver",
            }
        ]
    else:
        for entry in execution:
            entry["execution_target"] = "device"
    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(implementation)
    assessment.samples = [
        _sample_record(
            NodeCandidate(
                file=candidate.file,
                node_id=candidate.node_id,
                fixture_arguments=candidate.fixture_arguments,
                fixture_name=candidate.fixture_name,
                suite_name=candidate.suite_name,
                execution_target=(
                    "host"
                    if host_layout
                    else candidate.execution_target or "device"
                ),
            )
        )
        for candidate in selected
    ]
    assessment.execution = execution
    if host_layout and canonical_config is not None:
        assessment.runtime = [
            {
                **_non_runtime_evidence(canonical_config, "build_runtime"),
                "runtime": "cmake",
            }
        ]
    elif execution:
        assessment.device = _runner_device_evidence(execution, context)
        assessment.runtime = _execution_runtime_evidence(
            execution,
            runtime="embedded_linux",
        )
    assessment.evidence_refs = _profile_relevant_evidence(context, "gtest")
    assessment.evidence_refs.extend(item.evidence_ref for item in configs)
    assessment.evidence_refs.extend(candidate.file.evidence_ref for candidate in selected)
    assessment.evidence_refs.extend(item.evidence_ref for item in implementation)

    if not configs:
        assessment.missing.append("GTest/GMock build or runner configuration")
    if not selected:
        assessment.missing.append("GTest TEST/TEST_F/TEST_P sample")
    if not execution:
        assessment.missing.append("statically supported GTest runner")
    if configs and implementation and selected and execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or implementation or selected or configs:
        assessment.hint = "skeleton"
    return assessment


def _assess_node_js(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    packages = _node_packages(files)
    configs = [item for item, _script in packages if _node_runner_supported(item, _script)]
    candidates = _javascript_test_candidates(files)
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    sample_paths = {candidate.file.relative_path for candidate in selected}
    implementation = [
        item
        for item in files
        if item.suffix in {".js", ".mjs", ".cjs"}
        and item.relative_path not in sample_paths
        and not _is_test_path(item.relative_path)
        and item.name.casefold() != "package.json"
    ]
    execution = _node_execution_entries(packages, context)
    runtime = _node_runtime_evidence(packages)
    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(implementation[:2])
    assessment.samples = [_sample_record(candidate) for candidate in selected]
    assessment.execution = execution
    assessment.runtime = runtime
    assessment.evidence_refs = _profile_relevant_evidence(context, "node_js")
    assessment.evidence_refs.extend(item.evidence_ref for item in configs)
    assessment.evidence_refs.extend(candidate.file.evidence_ref for candidate in selected)
    assessment.evidence_refs.extend(item.evidence_ref for item in implementation)

    if not configs:
        assessment.missing.append("Node.js package test runner declaration")
    if not implementation:
        assessment.missing.append("JavaScript implementation source")
    if not selected:
        assessment.missing.append("AST-like JavaScript test sample")
    if not execution:
        assessment.missing.append("statically supported Node.js execution entry")
    if configs and implementation and selected and execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or implementation or selected or configs:
        assessment.hint = "skeleton"
    return assessment


def _assess_js_binding_host(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    binding_markers = ("napi", "n-api", "node-addon-api", "node_api_module", "jsi", "binding_host")
    binding_sources = [
        item
        for item in files
        if item.suffix in {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp"}
        and _contains_any(item.lower_text, binding_markers)
    ]
    binding_configs = [
        item
        for item in files
        if _is_config_file(item)
        and _contains_any(item.lower_text, binding_markers)
    ]
    javascript_candidates = _javascript_test_candidates(files)
    native_candidates = _gtest_candidates(files)
    candidates = javascript_candidates + native_candidates
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    packages = _node_packages(files)
    execution = _binding_execution_entries(files, packages, binding_configs, context)
    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(binding_sources[:2])
    assessment.samples = [_sample_record(candidate) for candidate in selected]
    assessment.execution = execution
    assessment.runtime = _node_runtime_evidence(packages)
    assessment.evidence_refs = _profile_relevant_evidence(
        context,
        "js_binding_host",
    )
    assessment.evidence_refs.extend(item.evidence_ref for item in binding_sources)
    assessment.evidence_refs.extend(item.evidence_ref for item in binding_configs)
    assessment.evidence_refs.extend(candidate.file.evidence_ref for candidate in selected)

    if not binding_sources:
        assessment.missing.append("NAPI/JSI binding implementation")
    if not binding_configs:
        assessment.missing.append("binding host build or package configuration")
    if not selected:
        assessment.missing.append("binding host executable test sample")
    if not execution:
        assessment.missing.append("statically supported binding host runner")
    if binding_sources and binding_configs and selected and execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or binding_sources or selected:
        assessment.hint = "skeleton"
    return assessment


def _assess_jsunit_lite(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    markers = ("jsunit_lite", "jsunit", "xdevice")
    marked = [
        item for item in files if _contains_any(item.lower_text, markers)
    ]
    candidates = _javascript_test_candidates(files)
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    sample_paths = {candidate.file.relative_path for candidate in selected}
    implementation = [
        item
        for item in files
        if item.suffix in {".js", ".mjs", ".cjs"}
        and item.relative_path not in sample_paths
        and not _is_test_path(item.relative_path)
    ]
    if not implementation and any(
        any(part.startswith("cases_") for part in PurePosixPath(candidate.file.relative_path).parts)
        for candidate in selected
    ):
        implementation = [candidate.file for candidate in selected[:1]]
    execution = _marked_script_execution_entries(
        files,
        markers=("jsunit_lite", "xdevice"),
        framework="jsunit_lite",
        context=context,
    )
    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(implementation[:2])
    assessment.samples = [_sample_record(candidate) for candidate in selected]
    assessment.execution = execution
    assessment.device = _runner_device_evidence(execution, context)
    assessment.evidence_refs = _profile_relevant_evidence(context, "jsunit_lite")
    assessment.evidence_refs.extend(item.evidence_ref for item in marked)
    assessment.evidence_refs.extend(candidate.file.evidence_ref for candidate in selected)
    assessment.evidence_refs.extend(item.evidence_ref for item in implementation)

    if not marked:
        assessment.missing.append("jsunit_lite/xDevice configuration evidence")
    if not implementation:
        assessment.missing.append("jsunit_lite implementation evidence")
    if not selected:
        assessment.missing.append("JavaScript test sample")
    if not execution:
        assessment.missing.append("jsunit_lite/xDevice runner entry")
    if marked and implementation and selected and execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or marked or implementation or selected:
        assessment.hint = "skeleton"
    return assessment


def _assess_cpptestlite(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    markers = ("cpptestlite", "cpp_test_lite", "xdevice")
    marked = [
        item for item in files if _contains_any(item.lower_text, markers)
    ]
    suite_names: dict[str, str] = {}
    suite_builds: dict[str, TextFileRecord] = {}
    for item in files:
        if item.name.casefold() != "build.gn":
            continue
        suite_match = _HCPPTEST_SUITE_RE.search(item.text)
        if suite_match is not None:
            suite_dir = PurePosixPath(item.relative_path).parent.as_posix()
            suite_names[suite_dir] = suite_match.group(1)
            suite_builds[suite_dir] = item
    candidates: list[NodeCandidate] = []
    for item in files:
        if item.suffix not in {".c", ".cc", ".cpp", ".cxx"}:
            continue
        fixture_cases = list(_HWTEST_F_NODE_RE.finditer(item.text))
        if not fixture_cases:
            continue
        suite_dir = PurePosixPath(item.relative_path).parent.parent.as_posix()
        suite_name = suite_names.get(suite_dir)
        for fixture_match in fixture_cases:
            fixture_name = fixture_match.group(1)
            case_name = fixture_match.group(2)
            candidates.append(
                NodeCandidate(
                    file=item,
                    node_id=f"{fixture_name}.{case_name}",
                    fixture_name=fixture_name,
                    suite_name=suite_name,
                    execution_target="device",
                )
            )
    candidates.sort(key=lambda item: (item.file.relative_path, item.node_id))
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    suite_files = [
        item
        for item in files
        if item.name.casefold() in {"build.gn", "test.json"}
        and any(
            PurePosixPath(item.relative_path).parent
            == PurePosixPath(candidate.file.relative_path).parent.parent
            for candidate in selected
        )
    ]
    driver_files = [
        item
        for item in files
        if item.name.casefold() == "cpp_driver_lite.py"
        and _contains_any(item.lower_text, ("cpptestlite", "xdevice"))
    ]
    implementation = _unique_text_files(
        [
            *(candidate.file for candidate in selected),
            *suite_files,
            *driver_files,
        ]
    )
    execution = _marked_script_execution_entries(
        files,
        markers=("cpptestlite", "xdevice"),
        framework="CppTestLite",
        context=context,
    )
    selected_suite_name = next(
        (
            candidate.suite_name
            for candidate in selected
            if candidate.suite_name is not None
        ),
        None,
    )
    selected_suite_files: list[TextFileRecord] = []
    if selected_suite_name is not None:
        selected_suite_dir = next(
            (
                PurePosixPath(candidate.file.relative_path).parent.parent.as_posix()
                for candidate in selected
                if candidate.suite_name == selected_suite_name
            ),
            None,
        )
        if selected_suite_dir is not None:
            selected_suite_files = [
                item
                for item in suite_files
                if PurePosixPath(item.relative_path).parent.as_posix()
                == selected_suite_dir
            ]
            build_file = next(
                (
                    item
                    for item in selected_suite_files
                    if item.name.casefold() == "build.gn"
                ),
                suite_builds.get(selected_suite_dir),
            )
            if build_file is not None:
                build_entry = _execution_entry(
                    argv=["gn", "desc", ".", selected_suite_name],
                    cwd=".",
                    framework="CppTestLite",
                    files=[build_file, *selected_suite_files],
                    context=context,
                )
                build_entry["execution_target"] = "device"
                build_entry["target"] = selected_suite_name
                execution.append(build_entry)
        for item in driver_files:
            driver_entry = _execution_entry(
                argv=[
                    "python",
                    "-m",
                    "xdevice",
                    "run",
                    "acts",
                    "-l",
                    selected_suite_name,
                ],
                cwd=".",
                framework="CppTestLite",
                files=[item],
                context=context,
            )
            driver_entry["execution_target"] = "device"
            driver_entry["runner"] = ADAPTER_RULES_BY_ID[
                "cpptestlite"
            ].device_runner
            execution.append(driver_entry)
    execution = _unique_execution_entries(execution)
    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(implementation)
    assessment.samples = [_sample_record(candidate) for candidate in selected]
    assessment.execution = execution
    assessment.runtime = [
        {
            **_non_runtime_evidence(item, "declared_runtime"),
            "runtime": "python>=3.7.5",
        }
        for item in driver_files[:1]
    ]
    device_label = _cpptestlite_device_label(selected_suite_files)
    readme_files = [
        item for item in files if item.relative_path == _XDEVICE_README
    ]
    assessment.device = [
        {
            **_non_runtime_evidence(item, "static_device_documentation"),
            "device_label": device_label,
            "transport": "serial",
        }
        for item in readme_files
        if device_label is not None
    ]
    assessment.evidence_refs = _profile_relevant_evidence(context, "cpptestlite")
    assessment.evidence_refs.extend(item.evidence_ref for item in marked)
    assessment.evidence_refs.extend(candidate.file.evidence_ref for candidate in selected)
    assessment.evidence_refs.extend(item.evidence_ref for item in implementation)
    assessment.evidence_refs.extend(item.evidence_ref for item in readme_files)

    if not marked:
        assessment.missing.append("CppTestLite/xDevice configuration evidence")
    if not implementation:
        assessment.missing.append("native implementation source")
    if not selected:
        assessment.missing.append("CppTestLite test macro sample")
    if not execution:
        assessment.missing.append("CppTestLite/xDevice runner entry")
    if marked and implementation and selected and execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or marked or implementation or selected:
        assessment.hint = "skeleton"
    return assessment


def _assess_arkts(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    markers = ("arkts", "arkxtest", "@ohos/hypium", "hypium")
    marked = [
        item for item in files if _contains_any(item.lower_text, markers)
    ]
    candidates = _arkts_test_candidates(files, require_ui=False)
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    sample_paths = {candidate.file.relative_path for candidate in selected}
    implementation = [
        item
        for item in files
        if item.suffix in {".ets", ".ts"}
        and item.relative_path not in sample_paths
        and not _is_test_path(item.relative_path)
    ]
    if not implementation and any(
        any(part.startswith("cases_") for part in PurePosixPath(candidate.file.relative_path).parts)
        for candidate in selected
    ):
        implementation = [candidate.file for candidate in selected[:1]]
    execution = _marked_script_execution_entries(
        files,
        markers=("hdc", "arkxtest", "hypium", "xdevice"),
        framework="arkts",
        context=context,
    )
    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(implementation[:2])
    assessment.samples = [_sample_record(candidate) for candidate in selected]
    assessment.execution = execution
    assessment.device = _runner_device_evidence(execution, context)
    assessment.evidence_refs = _profile_relevant_evidence(context, "arkts")
    assessment.evidence_refs.extend(item.evidence_ref for item in marked)
    assessment.evidence_refs.extend(candidate.file.evidence_ref for candidate in selected)
    assessment.evidence_refs.extend(item.evidence_ref for item in implementation)

    if not marked:
        assessment.missing.append("ArkTS/Hypium configuration or import evidence")
    if not implementation:
        assessment.missing.append("ArkTS implementation source")
    if not selected:
        assessment.missing.append("ArkTS Hypium/arkxtest test sample")
    if not execution:
        assessment.missing.append("statically supported ArkTS device runner")
    if marked and implementation and selected and execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or marked or implementation or selected:
        assessment.hint = "skeleton"
    return assessment


def _assess_hypium_ui(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    candidates = _hypium_ui_candidates(files)
    requested = _ordered_hypium_candidates(
        candidates,
        context.preferred_nodes,
    )
    duplicate_nodes = sorted(
        {
            candidate.node_id
            for candidate in requested
            if sum(
                item.node_id == candidate.node_id
                for item in requested
            )
            > 1
        }
    )
    selected = (
        []
        if duplicate_nodes
        else [
            candidate
            for candidate in requested
            if candidate.file.relative_path == _HYPIUM_SOURCE_REL
        ][:1]
    )
    candidate = selected[0] if selected else None
    source = candidate.file if candidate is not None else None

    test_json_item, test_json_document = _hypium_test_json(files, source)
    suite_root = (
        PurePosixPath(test_json_item.relative_path).parent
        if test_json_item is not None
        else None
    )
    dependency_item = _hypium_dependency(files, source)
    hypium_version = (
        _hypium_dependency_version(dependency_item)
        if dependency_item is not None
        else None
    )
    module_item = _hypium_module(files, source)
    module_json_name = (
        _first_regex_group(_HYPIUM_MODULE_NAME_RE, module_item.text)
        if module_item is not None
        else None
    )
    ability_item = next(
        (
            item
            for item in files
            if item.name.casefold() == "testability.ets"
            and "Hypium.hypiumTest" in item.text
            and _hypium_under_suite(item, suite_root)
        ),
        None,
    )
    runner_item = next(
        (
            item
            for item in files
            if item.name.casefold() == "openharmonytestrunner.ts"
            and "@ohos.application.testRunner" in item.text
            and _hypium_under_suite(item, suite_root)
        ),
        None,
    )
    build_item = next(
        (
            item
            for item in files
            if item.name.casefold() == "build.gn"
            and _HYPIUM_JS_SUITE_TARGET_RE.search(item.text)
            and _hypium_under_suite(item, suite_root)
        ),
        None,
    )
    driver_item = next(
        (
            item
            for item in files
            if item.relative_path
            == (
                "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/"
                "oh_jsunit_driver.py"
            )
            and "class OHJSUnitTestDriver" in item.text
        ),
        None,
    )

    driver_config = (
        test_json_document.get("driver")
        if isinstance(test_json_document, Mapping)
        and isinstance(test_json_document.get("driver"), Mapping)
        else {}
    )
    bundle_name = _mapping_string(driver_config.get("bundle-name"))
    driver_module_name = _mapping_string(driver_config.get("module-name"))
    module_name = driver_module_name or module_json_name
    driver_type = _mapping_string(driver_config.get("type"))
    test_ability = (
        _first_regex_group(_HYPIUM_TEST_ABILITY_RE, module_item.text)
        if module_item is not None
        else None
    )
    test_runner = "OpenHarmonyTestRunner" if runner_item is not None else None
    build_target = (
        _first_regex_group(_HYPIUM_JS_SUITE_TARGET_RE, build_item.text)
        if build_item is not None
        else None
    )
    hap_names = _hypium_hap_names(test_json_item, test_json_document)
    has_dump_layout = _hypium_has_dump_layout(test_json_document)
    ui_operation = candidate.ui_operation if candidate is not None else ""
    conflicting: list[str] = []
    if duplicate_nodes:
        conflicting.append("hypium_duplicate_node_id_conflict")
    if dependency_item is not None and hypium_version != _HYPIUM_VERSION:
        conflicting.append("hypium_dependency_version_conflict")
    if test_json_item is not None and bundle_name != _HYPIUM_BUNDLE_NAME:
        conflicting.append("hypium_bundle_name_conflict")
    if module_item is not None and (
        module_json_name != _HYPIUM_MODULE_NAME
        or driver_module_name not in {None, _HYPIUM_MODULE_NAME}
    ):
        conflicting.append("hypium_module_name_conflict")
    if build_item is not None and build_target != _HYPIUM_BUILD_TARGET:
        conflicting.append("hypium_build_target_conflict")
    if test_json_item is not None and tuple(hap_names) != _HYPIUM_HAP_NAMES:
        conflicting.append("hypium_install_artifacts_conflict")
    if test_json_item is not None and driver_type != _HYPIUM_DRIVER_TYPE:
        conflicting.append("hypium_xdevice_driver_type_conflict")
    if module_item is not None and test_ability != _HYPIUM_TEST_ABILITY:
        conflicting.append("hypium_test_ability_conflict")
    if runner_item is not None and test_runner != _HYPIUM_TEST_RUNNER:
        conflicting.append("hypium_test_runner_conflict")

    dependency_record = (
        _hypium_evidence(
            dependency_item,
            "dependency",
            dependency_name="@ohos/hypium",
            dependency_version=hypium_version,
        )
        if dependency_item is not None
        else None
    )
    module_record = (
        _hypium_evidence(
            module_item,
            "module_config",
            bundle_name=bundle_name,
            module_name=module_name,
            test_ability=test_ability,
        )
        if module_item is not None
        else None
    )
    build_record = (
        _hypium_evidence(
            build_item,
            "build_config",
            build_target=build_target,
            install_artifacts=hap_names,
        )
        if build_item is not None
        else None
    )
    test_json_record = (
        _hypium_evidence(
            test_json_item,
            "test_config",
            bundle_name=bundle_name,
            module_name=module_name,
            driver_type=driver_type,
            install_artifacts=hap_names,
        )
        if test_json_item is not None
        else None
    )
    ability_record = (
        _hypium_evidence(
            ability_item,
            "test_ability",
            test_ability=test_ability,
            hypium_api="Hypium.hypiumTest",
        )
        if ability_item is not None
        else None
    )
    runner_record = (
        _hypium_evidence(
            runner_item,
            "test_runner",
            test_runner=test_runner,
            test_ability=test_ability,
        )
        if runner_item is not None
        else None
    )
    driver_record = (
        _hypium_evidence(
            driver_item,
            "xdevice_driver",
            driver_type=driver_type,
            driver_class="OHJSUnitTestDriver",
            report_convention=(
                f"reports/<run-id>/result/{module_name}.xml"
                if module_name
                else None
            ),
        )
        if driver_item is not None
        else None
    )
    records = [
        item
        for item in (
            dependency_record,
            module_record,
            build_record,
            test_json_record,
            ability_record,
            runner_record,
            driver_record,
        )
        if item is not None
    ]

    sample = (
        {
            "evidence_id": source.evidence_ref["evidence_id"],
            "relative_path": source.relative_path,
            "sha256": source.sha256,
            "node_id": candidate.node_id,
            "describe": candidate.describe,
            "it": candidate.it,
            "framework": "hypium",
            "test_surface": "ui",
            "execution_target": "device",
            "runtime": "openharmony_standard",
            "bundle_name": bundle_name,
            "module_name": module_name,
            "hypium_version": hypium_version,
            "test_ability": test_ability,
            "test_runner": test_runner,
            "xdevice_driver_type": driver_type,
            "ui_operation": ui_operation,
            "install_artifacts": hap_names,
        }
        if source is not None and candidate is not None
        else None
    )

    execution: list[dict[str, Any]] = []
    if (
        candidate is not None
        and test_json_item is not None
        and test_json_record is not None
        and driver_item is not None
        and driver_record is not None
        and runner_item is not None
        and build_target is not None
        and not conflicting
    ):
        execution.append(
            {
                **test_json_record,
                "kind": "execution",
                "execution_kind": "hypium_ui_automation",
                "framework": "hypium",
                "runner": "UiDriver+hdc",
                "driver_type": driver_type,
                "bundle_name": bundle_name,
                "module_name": module_name,
                "case_node": candidate.node_id,
                "argv": [
                    "python",
                    "-m",
                    "xdevice",
                    "run",
                    "acts",
                    "-l",
                    build_target,
                    "-ta",
                    f"class:{candidate.node_id}",
                    "-sn",
                    "<validated-device-sn>",
                    "-rp",
                    "<run-id>",
                ],
                "cwd": ".",
                "executed": False,
                "runtime_availability": "not_verified",
                "artifacts": hap_names,
                "source_evidence_refs": [
                    evidence_ref(item.evidence_ref)
                    for item in (
                        test_json_item,
                        runner_item,
                        driver_item,
                    )
                ],
            }
        )
        execution.append(
            {
                **driver_record,
                "kind": "xdevice_driver",
                "framework": "hypium",
                "runner": "UiDriver+hdc",
                "driver_type": driver_type,
                "driver_class": "OHJSUnitTestDriver",
                "executed": False,
                "runtime_availability": "not_verified",
            }
        )

    runtime = [
        {
            **record,
            "runtime": "openharmony_standard",
            "framework": "hypium",
            "availability": "not_verified",
        }
        for record in (ability_record, runner_record)
        if record is not None
    ]
    device = (
        [
            {
                **test_json_record,
                "kind": "static_device_runner",
                "driver_type": driver_type,
                "transport": "hdc",
                "availability": "not_verified",
                "execution_claim": "static_registration_only",
            }
        ]
        if test_json_record is not None
        else []
    )

    assessment = Assessment(hint="unknown")
    assessment.implementation = records
    assessment.samples = [sample] if sample is not None else []
    assessment.execution = execution
    assessment.runtime = runtime
    assessment.device = _runner_device_evidence(execution, context)
    if device:
        assessment.device = device
    assessment.evidence_refs = _profile_relevant_evidence(context, "hypium_ui")
    assessment.evidence_refs.extend(
        item.evidence_ref
        for item in (
            source,
            dependency_item,
            module_item,
            build_item,
            test_json_item,
            ability_item,
            runner_item,
            driver_item,
        )
        if item is not None
    )

    if candidate is None:
        assessment.missing.append("Hypium UiDriver executable UI sample")
    if dependency_item is None or hypium_version is None:
        assessment.missing.append("real @ohos/hypium dependency")
    elif hypium_version != _HYPIUM_VERSION:
        assessment.missing.append("exact @ohos/hypium 1.0.11 dependency")
    if module_item is None or module_name is None:
        assessment.missing.append("OpenHarmony test module configuration")
    if build_item is None or build_target is None:
        assessment.missing.append("OpenHarmony BUILD.gn suite target")
    if test_json_item is None or not (
        bundle_name
        and module_name
        and driver_type
        and hap_names
        and tuple(hap_names) == _HYPIUM_HAP_NAMES
        and has_dump_layout
    ):
        assessment.missing.append("xDevice Test.json driver and install artifacts")
    if not has_dump_layout:
        assessment.missing.append("ShellKit uitest dumpLayout command")
    if ability_item is None:
        assessment.missing.append("Hypium TestAbility")
    if runner_item is None:
        assessment.missing.append("OpenHarmonyTestRunner")
    if driver_item is None or driver_type != _HYPIUM_DRIVER_TYPE:
        assessment.missing.append("real OHJSUnitTest xDevice driver")
    if bundle_name not in {None, _HYPIUM_BUNDLE_NAME}:
        assessment.missing.append("expected com.uitest.acts bundle identity")
    if module_name not in {None, _HYPIUM_MODULE_NAME}:
        assessment.missing.append("expected entry_test module identity")
    if build_target not in {None, _HYPIUM_BUILD_TARGET}:
        assessment.missing.append("expected ActsUiTest build target")
    if not execution:
        assessment.missing.append("Hypium UI automation execution evidence")
    if not runtime:
        assessment.missing.append("Hypium runtime registration evidence")
    if not device:
        assessment.missing.append("hdc device runner registration evidence")

    if (
        candidate is not None
        and dependency_item is not None
        and module_item is not None
        and build_item is not None
        and test_json_item is not None
        and ability_item is not None
        and runner_item is not None
        and driver_item is not None
        and execution
        and runtime
        and device
        and not assessment.missing
        and not assessment.conflicting
        and not conflicting
    ):
        assessment.conflicting.extend(conflicting)
        assessment.hint = "ready"
    elif assessment.evidence_refs or assessment.samples:
        assessment.conflicting.extend(conflicting)
        assessment.hint = "skeleton"
    else:
        assessment.conflicting.extend(conflicting)
    return assessment


def _assess_uitest(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    markers = ("uitest", "ui_test", "appium", "uiautomator", "selenium", "pyautogui")
    marked = [
        item for item in files if _contains_any(item.lower_text, markers)
    ]
    candidates = _generic_ui_candidates(files, markers)
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    sample_paths = {candidate.file.relative_path for candidate in selected}
    implementation = [
        item
        for item in files
        if item.suffix in {".py", ".js", ".ts", ".java", ".kt"}
        and item.relative_path not in sample_paths
        and not _is_test_path(item.relative_path)
        and _contains_any(item.lower_text, markers)
    ]
    execution = _marked_script_execution_entries(
        files,
        markers=markers + ("webdriver",),
        framework="uitest",
        context=context,
    )
    packages = _node_packages(files)
    execution.extend(_node_execution_entries(packages, context))
    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(implementation[:2])
    assessment.samples = [_sample_record(candidate) for candidate in selected]
    assessment.execution = _unique_execution_entries(execution)[:1]
    assessment.runtime = _dependency_evidence(files, "appium")
    assessment.device = _runner_device_evidence(assessment.execution, context)
    assessment.evidence_refs = _profile_relevant_evidence(context, "uitest")
    assessment.evidence_refs.extend(item.evidence_ref for item in marked)
    assessment.evidence_refs.extend(candidate.file.evidence_ref for candidate in selected)
    assessment.evidence_refs.extend(item.evidence_ref for item in implementation)

    if not marked:
        assessment.missing.append("UI test framework configuration or import evidence")
    if not implementation:
        assessment.missing.append("UI test implementation or helper source")
    if not selected:
        assessment.missing.append("UI executable test sample")
    if not assessment.execution:
        assessment.missing.append("statically supported UI runner entry")
    if marked and implementation and selected and assessment.execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or marked or implementation or selected:
        assessment.hint = "skeleton"
    return assessment


def _assess_cross_contract(context: _AnalysisContext) -> Assessment:
    files = context.scan.files
    vectors = [
        item
        for item in files
        if (
            "vector" in item.name.casefold()
            or "cross_contract" in item.relative_path.casefold()
            or "cross-contract" in item.relative_path.casefold()
        )
        and item.suffix in {".json", ".yaml", ".yml", ".txt"}
    ]
    js_candidates = _javascript_test_candidates(files)
    native_candidates = _gtest_candidates(files)
    candidates = js_candidates + native_candidates
    selected = _ordered_candidates(candidates, context.preferred_nodes)[:2]
    implementation = [
        item
        for item in files
        if item.suffix in {".js", ".mjs", ".cjs", ".c", ".cc", ".cpp", ".cxx"}
        and not _is_test_path(item.relative_path)
    ]
    has_js = any(
        item.suffix in {".js", ".mjs", ".cjs"} for item in implementation
    )
    has_native = any(
        item.suffix in {".c", ".cc", ".cpp", ".cxx"} for item in implementation
    )
    execution = _marked_script_execution_entries(
        files,
        markers=("cross_contract", "cross-contract", "compare", "vector"),
        framework="cross_contract",
        context=context,
    )
    assessment = Assessment(hint="unknown")
    assessment.implementation = _file_records(implementation[:2])
    assessment.samples = [_sample_record(candidate) for candidate in selected]
    assessment.execution = execution
    assessment.evidence_refs = _profile_relevant_evidence(
        context,
        "cross_contract",
    )
    assessment.evidence_refs.extend(item.evidence_ref for item in vectors)
    assessment.evidence_refs.extend(candidate.file.evidence_ref for candidate in selected)
    assessment.evidence_refs.extend(item.evidence_ref for item in implementation)

    if not vectors:
        assessment.missing.append("shared cross-contract vector file")
    if not has_js:
        assessment.missing.append("JavaScript side implementation")
    if not has_native:
        assessment.missing.append("native side implementation")
    if not selected:
        assessment.missing.append("executable sample from at least one contract side")
    if not execution:
        assessment.missing.append("cross-contract comparison runner")
    if vectors and has_js and has_native and selected and execution:
        assessment.hint = "ready"
    elif assessment.evidence_refs or vectors or implementation or selected:
        assessment.hint = "skeleton"
    return assessment


def _unsupported_declarations(
    context: _AnalysisContext,
    adapter_id: str,
) -> list[dict[str, Any]]:
    tokens = {
        "pytest": ("pytest",),
        "gtest": ("gtest", "googletest"),
        "uitest": ("uitest", "ui test"),
        "hypium_ui": ("hypium ui", "hypium", "uidriver"),
        "node_js": ("node.js", "nodejs", "jest", "mocha", "vitest"),
        "js_binding_host": ("js binding", "jsi", "napi", "n-api"),
        "jsunit_lite": ("jsunit_lite", "jsunit lite"),
        "cpptestlite": ("cpptestlite", "cpp test lite"),
        "arkts": ("arkts",),
        "cross_contract": ("cross-contract", "cross contract"),
    }.get(adapter_id, (adapter_id.replace("_", " "),))
    token_pattern = "|".join(re.escape(token) for token in tokens)
    patterns = (
        re.compile(
            rf"(?:{token_pattern})[^\n]{{0,100}}"
            r"\b(?:explicitly\s+)?(?:unsupported|not\s+supported|"
            r"does\s+not\s+support|cannot\s+support)\b",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\b(?:unsupported|not\s+supported|does\s+not\s+support)\b"
            rf"[^\n]{{0,100}}(?:{token_pattern})",
            re.IGNORECASE,
        ),
    )
    refs: list[dict[str, Any]] = []
    for item in context.scan.files:
        if not (
            item.name.casefold().startswith("readme")
            or item.suffix in {".md", ".rst", ".txt", ".yaml", ".yml", ".json"}
        ):
            continue
        if any(pattern.search(item.text) for pattern in patterns):
            context.store.add_roles(item.evidence_ref["evidence_id"], ("unsupported_declaration",))
            refs.append(evidence_ref(item.evidence_ref))
    return _unique_refs(refs)


def _profile_relevant_evidence(
    context: _AnalysisContext,
    adapter_id: str,
) -> list[dict[str, Any]]:
    tokens = _PROFILE_TOKENS.get(adapter_id, (adapter_id,))
    refs: list[dict[str, Any]] = []
    readmes = [
        item
        for item in context.scan.files
        if item.name.casefold().startswith("readme")
    ]
    for item in readmes:
        if _contains_any(item.lower_text, tokens) or (
            len(context.scan.files) == 1 and item in readmes
        ):
            refs.append(item.evidence_ref)
    for item in context.scan.files:
        lower_path = item.relative_path.casefold()
        if any(token.casefold() in lower_path for token in tokens):
            refs.append(item.evidence_ref)
    for directory in context.scan.directories:
        lower_directory = directory.casefold()
        if any(token.casefold() in lower_directory for token in tokens):
            # Directory conclusions use the first README as physical evidence.
            if readmes:
                refs.append(readmes[0].evidence_ref)
            break
    if adapter_id == "uitest":
        ui_directories = [
            directory
            for directory in context.scan.directories
            if PurePosixPath(directory).name.casefold() in {"ui", "uitests", "ui_tests"}
        ]
        if ui_directories and readmes:
            refs.append(readmes[0].evidence_ref)
    return _unique_refs(refs)


def _pytest_configs(
    files: Sequence[TextFileRecord],
) -> tuple[list[TextFileRecord], list[tuple[TextFileRecord, str]]]:
    configs: list[TextFileRecord] = []
    failure_candidates: list[tuple[TextFileRecord, str]] = []
    for item in files:
        name = item.name.casefold()
        if name not in {"pytest.ini", "pyproject.toml", "setup.cfg"}:
            continue
        if name == "pyproject.toml":
            try:
                parsed = tomllib.loads(item.text)
            except tomllib.TOMLDecodeError as exc:
                if re.search(
                    r"(?m)^[ \t]*\[tool\.pytest(?:\.[^\]]+)?\]",
                    item.text,
                ):
                    failure_candidates.append((item, redact_text(str(exc))))
                continue
            tool = parsed.get("tool")
            pytest_table = tool.get("pytest") if isinstance(tool, Mapping) else None
            options = (
                pytest_table.get("ini_options")
                if isinstance(pytest_table, Mapping)
                else None
            )
            if isinstance(options, Mapping):
                configs.append(item)
            continue

        if name == "setup.cfg":
            try:
                parser = configparser.ConfigParser(
                    interpolation=None,
                    strict=True,
                    allow_no_value=True,
                )
                parser.read_string(item.text)
            except configparser.Error as exc:
                if re.search(r"(?m)^[ \t]*\[tool:pytest\]", item.text):
                    failure_candidates.append((item, redact_text(str(exc))))
                continue
            if parser.has_section("tool:pytest"):
                configs.append(item)
            continue

        try:
            parser = configparser.ConfigParser(
                interpolation=None,
                strict=True,
                allow_no_value=True,
            )
            parser.read_string(item.text)
            if parser.has_section("pytest"):
                configs.append(item)
            else:
                failure_candidates.append(
                    (
                        item,
                        "missing [pytest] section",
                    )
                )
        except configparser.Error as exc:
            failure_candidates.append((item, redact_text(str(exc))))

    invalid: list[tuple[TextFileRecord, str]] = []
    for item, error in failure_candidates:
        if _higher_priority_pytest_config_exists(item, configs):
            continue
        invalid.append((item, error))
    return configs, invalid


def _higher_priority_pytest_config_exists(
    item: TextFileRecord,
    configs: Sequence[TextFileRecord],
) -> bool:
    priorities = {"pytest.ini": 0, "pyproject.toml": 1, "setup.cfg": 2}
    item_priority = priorities.get(item.name.casefold(), 99)
    item_parent = PurePosixPath(item.relative_path).parent
    for config in configs:
        if priorities.get(config.name.casefold(), 99) > item_priority:
            continue
        config_parent = PurePosixPath(config.relative_path).parent
        try:
            item_parent.relative_to(config_parent)
        except ValueError:
            continue
        return True
    return False


def _python_test_candidates(
    files: Sequence[TextFileRecord],
) -> list[NodeCandidate]:
    candidates: list[NodeCandidate] = []
    for item in files:
        if item.python is None or not item.python.valid:
            continue
        for node in item.python.test_nodes:
            candidates.append(
                NodeCandidate(
                    file=item,
                    node_id=node.node_id,
                    fixture_arguments=node.fixture_arguments,
                )
            )
    candidates.sort(key=lambda item: (item.file.relative_path, item.node_id))
    return candidates


def _python_implementation_files(
    files: Sequence[TextFileRecord],
) -> list[TextFileRecord]:
    return [
        item
        for item in files
        if item.suffix == ".py"
        and item.python is not None
        and item.python.valid
        and item.python.has_code
        and item.name.casefold() not in {"conftest.py", "setup.py"}
        and not _is_test_path(item.relative_path)
        and not _is_python_test_filename(item.relative_path)
    ]


def _pytest_execution_entries(
    configs: Sequence[TextFileRecord],
    context: _AnalysisContext,
) -> list[dict[str, Any]]:
    return [
        _execution_entry(
            argv=["python", "-m", "pytest", "-q"],
            cwd=".",
            framework="pytest",
            files=[configs[0]],
            context=context,
        )
    ] if configs else []


def _pytest_device_evidence(
    fixtures: Sequence[TextFileRecord],
    selected: Sequence[NodeCandidate],
) -> list[dict[str, Any]]:
    terms = ("serial", "device", "board", "adb", "hdc", "ssh", "port")
    evidence: list[dict[str, Any]] = []
    for item in fixtures:
        names = item.python.fixtures if item.python is not None else ()
        if any(any(term in name.casefold() for term in terms) for name in names):
            evidence.append(_non_runtime_evidence(item, "static_device_fixture"))
    for candidate in selected:
        if any(
            any(term in argument.casefold() for term in terms)
            for argument in candidate.fixture_arguments
        ):
            evidence.append(
                {
                    **_non_runtime_evidence(
                        candidate.file,
                        "static_device_fixture",
                    ),
                    "node_id": candidate.node_id,
                }
            )
    return _unique_evidence_records(evidence)


def _dependency_evidence(
    files: Sequence[TextFileRecord],
    dependency: str,
) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    dependency_lower = dependency.casefold()
    for item in files:
        if not (
            item.name.casefold().startswith("requirements")
            or item.name.casefold()
            in {"pyproject.toml", "setup.cfg", "pipfile", "package.json"}
        ):
            continue
        if dependency_lower not in item.lower_text:
            continue
        evidence.append(
            {
                **_non_runtime_evidence(item, "declared_runtime"),
                "name": dependency,
                "availability": "not_verified",
            }
        )
    return evidence[:2]


def _gtest_candidates(
    files: Sequence[TextFileRecord],
) -> list[NodeCandidate]:
    candidates: list[NodeCandidate] = []
    for item in files:
        if item.suffix not in {".c", ".cc", ".cpp", ".cxx"}:
            continue
        matches = list(_GTEST_TEST_RE.finditer(item.text))
        for match in matches:
            fixture_name = match.group(2)
            case_name = match.group(3)
            candidates.append(
                NodeCandidate(
                    file=item,
                    node_id=f"{fixture_name}.{case_name}",
                    fixture_name=fixture_name,
                    execution_target=(
                        "host"
                        if item.relative_path.startswith("cpp/")
                        else "device"
                    ),
                )
            )
    candidates.sort(key=lambda item: (item.file.relative_path, item.node_id))
    return candidates


def _gtest_execution_entries(
    files: Sequence[TextFileRecord],
    configs: Sequence[TextFileRecord],
    context: _AnalysisContext,
) -> list[dict[str, Any]]:
    config_entries: list[dict[str, Any]] = []
    script_entries: list[tuple[int, str, dict[str, Any]]] = []
    for item in configs:
        if _contains_any(
            item.lower_text,
            ("enable_testing", "add_test", "gtest_discover_tests", "ctest"),
        ):
            config_entries.append(
                _execution_entry(
                    argv=["ctest", "--output-on-failure"],
                    cwd=".",
                    framework="gtest",
                    files=[item],
                    context=context,
                )
            )
    for item in files:
        if not _is_runner_path(item.relative_path.casefold()):
            continue
        name = item.name.casefold()
        if name in {"bootstrap.sh", "install.sh", "setup.sh"}:
            continue
        if not _contains_any(item.lower_text, ("gtest", "gmock", "fw_gtest_driver")):
            continue
        argv = _runner_argv(item, framework="gtest")
        if argv:
            priority = (
                0
                if name == "build-gtest.sh"
                else 1
                if "gtest" in name
                else 2
            )
            script_entries.append(
                (
                    priority,
                    item.relative_path,
                    _execution_entry(
                        argv=argv,
                        cwd=".",
                        framework="gtest",
                        files=[item],
                        context=context,
                    ),
                )
            )
    if script_entries:
        script_entries.sort(key=lambda item: (item[0], item[1]))
        return [script_entries[0][2]]
    return _unique_execution_entries(config_entries)[:1]


def _node_packages(
    files: Sequence[TextFileRecord],
) -> list[tuple[TextFileRecord, str]]:
    packages: list[tuple[TextFileRecord, str]] = []
    for item in files:
        if item.package_document is None:
            continue
        scripts = item.package_document.get("scripts")
        if not isinstance(scripts, Mapping):
            continue
        test_script = scripts.get("test")
        if isinstance(test_script, str) and test_script.strip():
            packages.append((item, test_script.strip()))
    return packages


def _node_runner_supported(item: TextFileRecord, script: str) -> bool:
    lower = script.casefold()
    if any(
        marker in lower
        for marker in ("jest", "mocha", "vitest", "node --test", "ava", "tap")
    ):
        return True
    document = item.package_document or {}
    dependency_text = json.dumps(
        {
            "dependencies": document.get("dependencies"),
            "devDependencies": document.get("devDependencies"),
        },
        ensure_ascii=False,
    ).casefold()
    return any(
        marker in dependency_text
        for marker in ("jest", "mocha", "vitest", "ava", "tap")
    )


def _javascript_test_candidates(
    files: Sequence[TextFileRecord],
) -> list[NodeCandidate]:
    candidates: list[NodeCandidate] = []
    for item in files:
        if item.suffix not in {".js", ".mjs", ".cjs", ".ts"}:
            continue
        if not _is_javascript_test_path(item.relative_path):
            continue
        matches = list(_JS_TEST_RE.finditer(item.text))
        for match in matches:
            candidates.append(
                NodeCandidate(
                    file=item,
                    node_id=f"{item.relative_path}::{match.group(1)}",
                )
            )
    candidates.sort(key=lambda item: (item.file.relative_path, item.node_id))
    return candidates


def _node_execution_entries(
    packages: Sequence[tuple[TextFileRecord, str]],
    context: _AnalysisContext,
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for item, script in packages:
        if not _node_runner_supported(item, script):
            continue
        parent = str(PurePosixPath(item.relative_path).parent)
        cwd = "." if parent in {"", "."} else parent
        entries.append(
            _execution_entry(
                argv=["npm", "test"],
                cwd=cwd,
                framework="node_js",
                files=[item],
                context=context,
            )
        )
    return _unique_execution_entries(entries)


def _node_runtime_evidence(
    packages: Sequence[tuple[TextFileRecord, str]],
) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for item, _script in packages:
        document = item.package_document or {}
        dependencies: dict[str, Any] = {}
        runtime_dependencies = document.get("dependencies")
        development_dependencies = document.get("devDependencies")
        if isinstance(runtime_dependencies, Mapping):
            dependencies.update(runtime_dependencies)
        if isinstance(development_dependencies, Mapping):
            dependencies.update(development_dependencies)
        matched = sorted(
            name
            for name in dependencies
            if name.casefold()
            in {"jest", "mocha", "vitest", "ava", "tap", "node"}
        )
        if matched:
            evidence.append(
                {
                    **_non_runtime_evidence(item, "declared_runtime"),
                    "name": matched[0],
                    "availability": "not_verified",
                }
            )
    return evidence[:2]


def _binding_execution_entries(
    files: Sequence[TextFileRecord],
    packages: Sequence[tuple[TextFileRecord, str]],
    binding_configs: Sequence[TextFileRecord],
    context: _AnalysisContext,
) -> list[dict[str, Any]]:
    entries = _node_execution_entries(packages, context)
    markers = ("napi", "n-api", "node-addon-api", "jsi", "binding_host")
    for item in files:
        if not _is_runner_path(item.relative_path.casefold()):
            continue
        if not _contains_any(item.lower_text, markers):
            continue
        argv = _runner_argv(item, framework="js_binding_host")
        if argv:
            entries.append(
                _execution_entry(
                    argv=argv,
                    cwd=".",
                    framework="js_binding_host",
                    files=[item],
                    context=context,
                )
            )
    if not entries and binding_configs:
        for item in binding_configs:
            if item.name.casefold() == "binding.gyp":
                entries.append(
                    _execution_entry(
                        argv=["npm", "test"],
                        cwd=str(PurePosixPath(item.relative_path).parent),
                        framework="js_binding_host",
                        files=[item],
                        context=context,
                    )
                )
    return _unique_execution_entries(entries)[:1]


def _arkts_test_candidates(
    files: Sequence[TextFileRecord],
    *,
    require_ui: bool,
) -> list[NodeCandidate]:
    candidates: list[NodeCandidate] = []
    for item in files:
        if item.suffix not in {".ets", ".ts"}:
            continue
        lower = item.lower_text
        if not _contains_any(lower, ("@ohos/hypium", "arkxtest", "hypium")):
            continue
        if not _JS_TEST_RE.search(item.text):
            continue
        if require_ui and not _contains_any(
            lower,
            ("uidriver", "uitest", "ui test", "driver."),
        ):
            continue
        matches = list(_JS_TEST_RE.finditer(item.text))
        for match in matches:
            candidates.append(
                NodeCandidate(
                    file=item,
                    node_id=f"{item.relative_path}::{match.group(1)}",
                )
            )
    candidates.sort(key=lambda item: (item.file.relative_path, item.node_id))
    return candidates


def _hypium_ui_candidates(
    files: Sequence[TextFileRecord],
) -> list[HypiumCandidate]:
    candidates: list[HypiumCandidate] = []
    for item in files:
        if item.suffix not in {".ets", ".ts"}:
            continue
        lower = item.lower_text
        if not _contains_any(lower, ("@ohos/hypium", "hypium")):
            continue
        masked = _mask_js_noncode(item.text)
        describes: list[tuple[re.Match[str], tuple[int, int]]] = []
        for match in _HYPIUM_DESCRIBE_RE.finditer(item.text):
            if _match_is_masked(masked, match):
                continue
            span = _hypium_call_span(masked, match.start())
            if span is not None:
                describes.append((match, span))
        if not describes:
            continue
        for match in _HYPIUM_IT_RE.finditer(item.text):
            if _match_is_masked(masked, match):
                continue
            it_span = _hypium_call_span(masked, match.start())
            if it_span is None:
                continue
            owners = [
                (owner, span)
                for owner, span in describes
                if span[0] < match.start() < span[1]
            ]
            if not owners:
                continue
            owner_match, owner_span = max(
                owners,
                key=lambda value: value[0].start(),
            )
            body = _hypium_it_body(item.text, masked, it_span)
            if body is None:
                continue
            scope = item.text[owner_span[0] : match.start()]
            ui_operation = _hypium_ui_operation_text(body, scope)
            if ui_operation is None:
                continue
            candidates.append(
                HypiumCandidate(
                    file=item,
                    describe=owner_match.group(1),
                    it=match.group(1),
                    body=body,
                    ui_operation=ui_operation,
                )
            )
    candidates.sort(
        key=lambda item: (
            item.file.relative_path,
            item.describe,
            item.it,
        )
    )
    return candidates


def _mask_js_noncode(text: str) -> str:
    masked = list(text)
    state = "code"
    quote = ""
    escaped = False
    index = 0
    while index < len(text):
        character = text[index]
        following = text[index + 1] if index + 1 < len(text) else ""
        if state == "line_comment":
            if character == "\n":
                state = "code"
            else:
                masked[index] = " "
        elif state == "block_comment":
            if character == "*" and following == "/":
                masked[index] = " "
                masked[index + 1] = " "
                state = "code"
                index += 1
            elif character != "\n":
                masked[index] = " "
        elif state == "string":
            if character == "\n":
                state = "code"
                quote = ""
            elif escaped:
                if character != "\n":
                    masked[index] = " "
                escaped = False
            elif character == "\\":
                masked[index] = " "
                escaped = True
            elif character == quote:
                masked[index] = " "
                state = "code"
                quote = ""
            elif character != "\n":
                masked[index] = " "
        elif character == "/" and following == "/":
            masked[index] = " "
            masked[index + 1] = " "
            state = "line_comment"
            index += 1
        elif character == "/" and following == "*":
            masked[index] = " "
            masked[index + 1] = " "
            state = "block_comment"
            index += 1
        elif character in {"'", '"', "`"}:
            masked[index] = " "
            state = "string"
            quote = character
        index += 1
    return "".join(masked)


def _match_is_masked(masked: str, match: re.Match[str]) -> bool:
    return not any(
        character.isalpha() for character in masked[match.start() : match.end()]
    )


def _hypium_call_span(masked: str, start: int) -> tuple[int, int] | None:
    open_index = masked.find("(", start)
    if open_index < 0:
        return None
    depth = 0
    for index in range(open_index, len(masked)):
        character = masked[index]
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                return start, index + 1
    return None


def _hypium_it_body(
    original: str,
    masked: str,
    span: tuple[int, int],
) -> str | None:
    start, end = span
    body_start = masked.find("{", start, end)
    if body_start < 0:
        return None
    depth = 0
    for index in range(body_start, end):
        character = masked[index]
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return original[body_start + 1 : index]
    return None


def _js_string_literals(
    text: str,
) -> list[tuple[int, int, str]]:
    literals: list[tuple[int, int, str]] = []
    index = 0
    state = "code"
    while index < len(text):
        character = text[index]
        following = text[index + 1] if index + 1 < len(text) else ""
        if state == "line_comment":
            if character == "\n":
                state = "code"
            index += 1
            continue
        if state == "block_comment":
            if character == "*" and following == "/":
                state = "code"
                index += 2
            else:
                index += 1
            continue
        if character == "/" and following == "/":
            state = "line_comment"
            index += 2
            continue
        if character == "/" and following == "*":
            state = "block_comment"
            index += 2
            continue
        if character not in {"'", '"'}:
            index += 1
            continue
        quote = character
        start = index
        index += 1
        value: list[str] = []
        escaped = False
        while index < len(text):
            character = text[index]
            if escaped:
                value.append(character)
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == quote:
                literals.append((start, index + 1, "".join(value)))
                index += 1
                break
            elif character == "\n":
                break
            else:
                value.append(character)
            index += 1
    return literals


def _hypium_ui_operation_text(body: str, scope: str) -> str | None:
    visible = _mask_js_noncode(body)
    visible_scope = _mask_js_noncode(scope)
    literals = _js_string_literals(body)
    operations: list[str] = []
    if re.search(r"\bDriver\s*\.\s*create\s*\(", visible_scope) is not None:
        operations.append("Driver.create")
    find_window = False
    for match in re.finditer(r"\bfindWindow\s*\(", visible):
        span = _hypium_call_span(visible, match.start())
        if span is None:
            continue
        for literal_start, _literal_end, value in literals:
            if (
                not span[0] < literal_start < span[1]
                or value != _HYPIUM_EXPECTED_BUNDLE
            ):
                continue
            prefix = visible[span[0] : literal_start]
            if re.search(r"\bbundleName\s*:\s*$", prefix) is not None:
                find_window = True
                break
        if find_window:
            break
    if find_window:
        operations.append("findWindow")
    if re.search(r"\.\s*getBundleName\s*\(\s*\)", visible) is not None:
        operations.append("getBundleName")
    assertion = False
    for match in re.finditer(r"\bexpect\s*\(", visible):
        span = _hypium_call_span(visible, match.start())
        if (
            span is None
            or re.match(
                r"\s*\.\s*assertTrue\s*\(",
                visible[span[1] : span[1] + 80],
            )
            is None
        ):
            continue
        for literal_start, _literal_end, value in literals:
            if (
                not span[0] < literal_start < span[1]
                or value != _HYPIUM_EXPECTED_BUNDLE
            ):
                continue
            prefix = visible[span[0] : literal_start]
            if re.search(
                r"\b[A-Za-z_$][\w$]*\s*===?\s*$",
                prefix,
            ) is not None:
                assertion = True
                break
        if assertion:
            break
    if (
        operations
        != ["Driver.create", "findWindow", "getBundleName"]
        or not assertion
    ):
        return None
    return "/".join(operations)


def _ordered_hypium_candidates(
    candidates: Sequence[HypiumCandidate],
    preferred_nodes: Sequence[str],
) -> list[HypiumCandidate]:
    preferred: list[str] = []
    for value in preferred_nodes:
        normalized = value.replace("\\", "/").strip()
        while normalized.startswith("./"):
            normalized = normalized[2:]
        if "::" in normalized:
            normalized = normalized.rsplit("::", 1)[-1]
        if normalized and normalized not in preferred:
            preferred.append(normalized)
    selected = preferred or [_HYPIUM_CASE_NODE]
    return [
        candidate
        for node_id in selected
        for candidate in candidates
        if candidate.node_id == node_id
    ]


def _hypium_test_json(
    files: Sequence[TextFileRecord],
    source: TextFileRecord | None,
) -> tuple[TextFileRecord | None, Mapping[str, Any]]:
    for item in files:
        if item.name.casefold() != "test.json":
            continue
        if not _hypium_under_suite(source, PurePosixPath(item.relative_path).parent):
            continue
        try:
            document = json.loads(item.text)
        except (json.JSONDecodeError, ValueError, RecursionError):
            continue
        if not isinstance(document, Mapping):
            continue
        driver = document.get("driver")
        if not isinstance(driver, Mapping) or driver.get("type") != "OHJSUnitTest":
            continue
        return item, document
    return None, {}


def _hypium_dependency(
    files: Sequence[TextFileRecord],
    source: TextFileRecord | None,
) -> TextFileRecord | None:
    for item in files:
        if item.name.casefold() != "oh-package.json5":
            continue
        if _HYPIUM_DEPENDENCY_RE.search(item.text) is None:
            continue
        if source is None or _hypium_under_suite(
            source,
            PurePosixPath(item.relative_path).parent,
        ):
            return item
    return None


def _hypium_dependency_version(item: TextFileRecord) -> str | None:
    return _first_regex_group(_HYPIUM_DEPENDENCY_RE, item.text)


def _hypium_module(
    files: Sequence[TextFileRecord],
    source: TextFileRecord | None,
) -> TextFileRecord | None:
    for item in files:
        if item.name.casefold() != "module.json5":
            continue
        if "TestAbility" not in item.text:
            continue
        if source is None or _hypium_under_suite(
            source,
            PurePosixPath(item.relative_path).parent,
        ):
            return item
    return None


def _hypium_under_suite(
    item: TextFileRecord | None,
    suite_root: PurePosixPath | None,
) -> bool:
    if item is None or suite_root is None:
        return False
    try:
        PurePosixPath(item.relative_path).relative_to(suite_root)
    except ValueError:
        return False
    return True


def _hypium_evidence(
    item: TextFileRecord,
    kind: str,
    **extra: Any,
) -> dict[str, Any]:
    record = {
        "evidence_id": item.evidence_ref["evidence_id"],
        "relative_path": item.relative_path,
        "sha256": item.sha256,
        "size_bytes": item.size_bytes,
        "kind": kind,
        "executed": False,
        **extra,
    }
    return record


def _hypium_hap_names(
    item: TextFileRecord | None,
    document: Mapping[str, Any],
) -> list[str]:
    if item is None:
        return []
    kits = document.get("kits")
    if not isinstance(kits, list):
        return []
    app_kits = [
        kit
        for kit in kits
        if isinstance(kit, Mapping) and kit.get("type") == "AppInstallKit"
    ]
    if len(app_kits) != 1:
        return []
    values = app_kits[0].get("test-file-name")
    if not isinstance(values, list):
        return []
    return [value for value in values if isinstance(value, str)]


def _hypium_has_dump_layout(document: Mapping[str, Any]) -> bool:
    kits = document.get("kits")
    if not isinstance(kits, list):
        return False
    return any(
        isinstance(kit, Mapping)
        and kit.get("type") == "ShellKit"
        and isinstance(kit.get("run-command"), list)
        and "uitest dumpLayout" in kit["run-command"]
        for kit in kits
    )


def _first_regex_group(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)
    return match.group(1) if match is not None else None


def _mapping_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _generic_ui_candidates(
    files: Sequence[TextFileRecord],
    markers: Sequence[str],
) -> list[NodeCandidate]:
    candidates: list[NodeCandidate] = []
    for item in files:
        if item.suffix not in {".py", ".js", ".mjs", ".cjs", ".ts", ".java", ".kt"}:
            continue
        if not _contains_any(item.lower_text, markers):
            continue
        found: list[str] = []
        if item.python is not None:
            found.extend(node.node_id for node in item.python.test_nodes)
        found.extend(
            f"{item.relative_path}::{match.group(1)}"
            for match in _JS_TEST_RE.finditer(item.text)
        )
        if item.suffix in {".java", ".kt"}:
            found.extend(
                f"{item.relative_path}::{match.group(1)}"
                for match in re.finditer(
                    r"(?m)^[ \t]*(?:public[ \t]+)?(?:void[ \t]+)?"
                    r"(test[A-Za-z0-9_]*)[ \t]*\(",
                    item.text,
                )
            )
        for node_id in found:
            candidates.append(NodeCandidate(file=item, node_id=node_id))
    candidates.sort(key=lambda item: (item.file.relative_path, item.node_id))
    return candidates


def _marked_script_execution_entries(
    files: Sequence[TextFileRecord],
    *,
    markers: Sequence[str],
    framework: str,
    context: _AnalysisContext,
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for item in files:
        if not _is_runner_path(item.relative_path.casefold()):
            continue
        if not _contains_any(item.lower_text, markers):
            continue
        argv = _runner_argv(item, framework=framework)
        if not argv:
            continue
        parent = str(PurePosixPath(item.relative_path).parent)
        entries.append(
            _execution_entry(
                argv=argv,
                cwd="." if parent in {"", "."} else parent,
                framework=framework,
                files=[item],
                context=context,
            )
        )
    return _unique_execution_entries(entries)[:1]


def _runner_device_evidence(
    execution: Sequence[Mapping[str, Any]],
    context: _AnalysisContext,
) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for entry in execution:
        if not entry.get("evidence_id"):
            continue
        evidence.append(
            {
                "kind": "static_device_runner",
                "availability": "not_verified",
                "execution_claim": "static_registration_only",
                "evidence_id": entry["evidence_id"],
                "relative_path": entry.get("relative_path"),
                "sha256": entry.get("sha256"),
            }
        )
    return _unique_evidence_records(evidence)


def _execution_runtime_evidence(
    execution: Sequence[Mapping[str, Any]],
    *,
    runtime: str,
) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for entry in execution:
        if not entry.get("evidence_id"):
            continue
        evidence.append(
            {
                "kind": "declared_runtime",
                "runtime": runtime,
                "availability": "not_verified",
                "evidence_id": entry["evidence_id"],
                "relative_path": entry.get("relative_path"),
                "sha256": entry.get("sha256"),
            }
        )
    return _unique_evidence_records(evidence)


def _cpptestlite_device_label(
    suite_files: Sequence[TextFileRecord],
) -> str | None:
    for item in suite_files:
        if item.name.casefold() != "test.json":
            continue
        try:
            document = json.loads(item.text)
        except (json.JSONDecodeError, ValueError, RecursionError):
            continue
        environments = (
            document.get("environment") if isinstance(document, dict) else None
        )
        if not isinstance(environments, list):
            continue
        for environment in environments:
            if not isinstance(environment, Mapping):
                continue
            if environment.get("type") != "device":
                continue
            label = environment.get("label")
            if isinstance(label, str) and label:
                return label
    return None


def _execution_entry(
    *,
    argv: Sequence[str],
    cwd: str,
    framework: str,
    files: Sequence[TextFileRecord],
    context: _AnalysisContext,
) -> dict[str, Any]:
    primary = files[0]
    context.store.add_roles(primary.evidence_ref["evidence_id"], ("runner",))
    return {
        "argv": list(argv),
        "cwd": cwd or ".",
        "framework": framework,
        "executed": False,
        "runtime_availability": "not_verified",
        "evidence_id": primary.evidence_ref["evidence_id"],
        "relative_path": primary.relative_path,
        "sha256": primary.sha256,
        "source_evidence_refs": [
            evidence_ref(item.evidence_ref) for item in files
        ],
    }


def _runner_argv(
    item: TextFileRecord,
    *,
    framework: str,
) -> list[str]:
    name = item.name.casefold()
    if item.suffix == ".py":
        return ["python", item.relative_path]
    if item.suffix == ".js" or item.suffix in {".mjs", ".cjs"}:
        return ["node", item.relative_path]
    if item.suffix == ".ps1":
        return ["powershell", "-NoProfile", "-File", item.relative_path]
    if item.suffix in {".sh", ""}:
        return ["bash", item.relative_path]
    if name == "hvigorw":
        return ["bash", item.relative_path, "test"]
    return []


def _ordered_candidates(
    candidates: Sequence[NodeCandidate],
    preferred_nodes: Sequence[str],
) -> list[NodeCandidate]:
    selected: list[NodeCandidate] = []
    by_file: dict[str, list[NodeCandidate]] = {}
    for candidate in candidates:
        by_file.setdefault(candidate.file.relative_path.casefold(), []).append(candidate)

    for preferred in preferred_nodes:
        normalized = preferred.replace("\\", "/").strip()
        while normalized.startswith("./"):
            normalized = normalized[2:]
        if not normalized:
            continue
        path_part, separator, node_part = normalized.partition("::")
        path = PurePosixPath(path_part)
        if path.is_absolute() or ".." in path.parts:
            continue
        file_candidates = by_file.get(path.as_posix().casefold(), [])
        matched: NodeCandidate | None = None
        if separator and node_part:
            normalized_node = re.sub(r"\[[^\]]*\]$", "", node_part)
            for candidate in file_candidates:
                candidate_suffix = candidate.node_id.split("::", 1)[-1]
                if candidate_suffix == normalized_node:
                    matched = candidate
                    break
        elif file_candidates:
            matched = file_candidates[0]
        if matched is not None and matched not in selected:
            selected.append(matched)

    for candidate in sorted(
        candidates,
        key=lambda item: (item.file.relative_path, item.node_id),
    ):
        if candidate not in selected:
            selected.append(candidate)
    return selected


def _sample_record(candidate: NodeCandidate) -> dict[str, Any]:
    record = {
        "evidence_id": candidate.file.evidence_ref["evidence_id"],
        "relative_path": candidate.file.relative_path,
        "sha256": candidate.file.sha256,
        "node_id": candidate.node_id,
        "fixture_arguments": list(candidate.fixture_arguments),
    }
    if candidate.fixture_name is not None:
        record["fixture_name"] = candidate.fixture_name
    if candidate.suite_name is not None:
        record["suite_name"] = candidate.suite_name
    if candidate.execution_target is not None:
        record["execution_target"] = candidate.execution_target
    return record


def _unique_text_files(
    files: Sequence[TextFileRecord | None],
) -> list[TextFileRecord]:
    unique: dict[str, TextFileRecord] = {}
    for item in files:
        if item is not None:
            unique[item.relative_path] = item
    return [
        unique[path]
        for path in sorted(unique)
    ]


def _file_records(files: Sequence[TextFileRecord]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in files:
        records.append(
            {
                "evidence_id": item.evidence_ref["evidence_id"],
                "relative_path": item.relative_path,
                "sha256": item.sha256,
                "size_bytes": item.size_bytes,
            }
        )
    return records


def _non_runtime_evidence(
    item: TextFileRecord,
    kind: str,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "evidence_id": item.evidence_ref["evidence_id"],
        "relative_path": item.relative_path,
        "sha256": item.sha256,
        "availability": "not_verified",
    }


def _unique_execution_entries(
    entries: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for entry in entries:
        key = (
            tuple(entry.get("argv") or []),
            entry.get("cwd"),
            entry.get("framework"),
            entry.get("evidence_id"),
        )
        unique[key] = entry
    return [unique[key] for key in sorted(unique, key=lambda item: tuple(map(str, item)))]


def _unique_evidence_records(
    records: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for record in records:
        evidence_id = record.get("evidence_id")
        if isinstance(evidence_id, str):
            unique[evidence_id] = record
    return [
        unique[key]
        for key in sorted(
            unique,
            key=lambda item: (
                str(unique[item].get("relative_path") or ""),
                item,
            ),
        )
    ]


def _unique_refs(refs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for ref in refs:
        evidence_id = ref.get("evidence_id")
        if isinstance(evidence_id, str):
            unique[evidence_id] = evidence_ref(ref)
    return [
        unique[key]
        for key in sorted(
            unique,
            key=lambda item: (
                str(unique[item].get("relative_path") or ""),
                item,
            ),
        )
    ]


def _unique_strings(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _contains_any(text: str, markers: Iterable[str]) -> bool:
    return any(marker.casefold() in text for marker in markers)


def _is_config_file(item: TextFileRecord) -> bool:
    name = item.name.casefold()
    return (
        name in _CONFIG_FILE_TOKENS
        or item.suffix in {".ini", ".toml", ".cfg", ".yaml", ".yml", ".json", ".json5", ".xml", ".gni", ".gn", ".cmake"}
        or name in {"cmakelists.txt", "meson.build", "binding.gyp"}
    )


def _is_test_path(relative_path: str) -> bool:
    lower_parts = [part.casefold() for part in PurePosixPath(relative_path).parts]
    return any(
        part in {"test", "tests", "testing", "cases", "cases_pytest", "unittest"}
        or part.startswith("cases_")
        for part in lower_parts[:-1]
    ) or _is_python_test_filename(relative_path)


def _is_javascript_test_path(relative_path: str) -> bool:
    name = PurePosixPath(relative_path).name.casefold()
    return (
        ".test." in name
        or ".spec." in name
        or _is_test_path(relative_path)
    )


__all__ = [
    "design_adapter_ids",
    "preferred_test_node_ids",
    "probe_repository",
]
