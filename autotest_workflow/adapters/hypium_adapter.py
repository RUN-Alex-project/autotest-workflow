"""Evidence-gated OpenHarmony standard Hypium UI adapter."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import stat
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePath, PurePosixPath
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from autotest_workflow.adapters.base import (
    AdapterCapability,
    AdapterMatch,
    AdapterResult,
    ImplementationRules,
    JsonObject,
    RequiredInput,
    VerificationStep,
)
from autotest_workflow.adapters.registry import (
    ADAPTER_REGISTRY_VERSION,
    ADAPTERS_BY_ID,
)
from autotest_workflow.routing.rules import (
    ADAPTER_RULES_BY_ID,
    confidence_for,
)


_ADAPTER_ID = "hypium_ui"
_FRAMEWORK = "hypium"
_RUNTIME = "openharmony_standard"
_RUNNER = "UiDriver+hdc"
_TEST_RUNNER = "OpenHarmonyTestRunner"
_TEST_ABILITY = "TestAbility"
_DRIVER_TYPE = "OHJSUnitTest"
_BUNDLE_NAME = "com.uitest.acts"
_MODULE_NAME = "entry_test"
_HYPIUM_VERSION = "1.0.11"
_CASE_NODE = "uitestUiWindowTest#testApi9_UiWindow_getBundleName"
_DESCRIBE = "uitestUiWindowTest"
_IT = "testApi9_UiWindow_getBundleName"
_SOURCE_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/"
    "UitestUiWindow.test.ets"
)
_DEPENDENCY_REL = "test/xts/acts/testfwk/uitest/oh-package.json5"
_BUILD_REL = "test/xts/acts/testfwk/uitest/BUILD.gn"
_TEST_JSON_REL = "test/xts/acts/testfwk/uitest/Test.json"
_MODULE_REL = "test/xts/acts/testfwk/uitest/entry/src/ohosTest/module.json5"
_TEST_ABILITY_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
    "testability/TestAbility.ets"
)
_TEST_RUNNER_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
    "testrunner/OpenHarmonyTestRunner.ts"
)
_XDEVICE_DRIVER_REL = (
    "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/"
    "oh_jsunit_driver.py"
)
_STDOUT_REL = "logs/xdevice.stdout.log"
_STDERR_REL = "logs/xdevice.stderr.log"
_BUILD_LOG_REL = "logs/build.log"
_BUILD_MANIFEST_REL = "artifacts/build-manifest.json"
_HAP_MANIFEST_REL = "artifacts/hap-manifest.json"
_STAGE_MANIFEST_REL = "artifacts/stage-manifest.json"
_BUILD_RECEIPT_REL = "artifacts/build-execution.json"
_STAGED_SOURCE_REL = "source-root"
_DUMP_LAYOUT_REL = "captures/dumpLayout.raw.json"
_CAPTURE_MANIFEST_REL = "captures/dumpLayout.capture.json"
_UNKNOWN_REVISION = "UNKNOWN-REFERENCE-SOURCES-NO-GIT"
_BUILD_SCRIPT_SHA256 = (
    "510f780f85f68d105292d054791c4fbb"
    "854ab55bd6d9c67481eeb5e83401f04f"
)
_APPROVED_BUILD_TIMEOUT_SECONDS = 3600
_MAX_XML_OUTCOME_COUNTER_DIGITS = 18
_MAX_JSON_INTEGER_DIGITS = 4300
_REQUIRED_BUILD_SOURCE_PATHS = (
    ".gn",
    "build.sh",
    "build/hb/main.py",
    "build/scripts/tools_checker.py",
)
_HAP_NAMES = (
    "ActsUiTest.hap",
    "ActsUiTestScene.hap",
    "ActsUiTestEntry.hap",
)
_REQUIRED_INPUT_CODES = (
    "hypium_product_sdk",
    "hypium_signing_permission_config",
    "hypium_build_artifacts",
    "hypium_device",
    "hypium_hdc_transport",
    "hypium_result_backend",
)
_CAPABILITY_SECTIONS = (
    "implementation_evidence",
    "golden_samples",
    "execution_entries",
    "runtime_evidence",
    "device_evidence",
    "evidence_refs",
)
_REQUIRED_DISCOVERY_PATHS = (
    _SOURCE_REL,
    _DEPENDENCY_REL,
    _BUILD_REL,
    _TEST_JSON_REL,
    _MODULE_REL,
    _TEST_ABILITY_REL,
    _TEST_RUNNER_REL,
    _XDEVICE_DRIVER_REL,
)
_REQUIRED_ARTIFACT_ROLES = (
    "stdout",
    "stderr",
    "task_log",
    "result_xml",
    "stage_manifest",
    "build_receipt",
    "build_manifest",
    "hap_manifest",
    "dump_layout",
    "capture_manifest",
)
_SOURCE_BINDINGS = ("design", "test_cases", "probe", "route")
_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{2,128}$")
_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_REVISION_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_REFERENCE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
_XDEVICE_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?$"
)
_NAIVE_OFFSET_RE = re.compile(r"^(?:Z|[+-]\d{2}:\d{2})$")
_HDC_TCP_TARGET_RE = re.compile(
    r"^(?:[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\]):([0-9]{1,5})$"
)
_REFERENCE_MARKER_KEYS = {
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
_REFERENCE_REQUIRED_FILES = (
    "build.sh",
    _XDEVICE_DRIVER_REL,
    _BUILD_REL,
    _DEPENDENCY_REL,
    _TEST_JSON_REL,
    _MODULE_REL,
    _TEST_ABILITY_REL,
    _TEST_RUNNER_REL,
    _SOURCE_REL,
)


def _mapping(value: object) -> Mapping[str, Any] | None:
    return value if isinstance(value, Mapping) else None


def _safe_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _exact_string_list(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    if any(not isinstance(item, str) or not item for item in value):
        return None
    return list(value)


def _unique_strings(values: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(item for item in values if item))


def _canonical_digest(value: object) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        default=repr,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _safe_identifier(value: object, kind: str) -> str:
    if isinstance(value, str) and _ID_RE.fullmatch(value) is not None:
        return value
    try:
        digest = _canonical_digest(value)
    except (RecursionError, ValueError):
        digest = _canonical_digest(
            f"{type(value).__module__}.{type(value).__qualname__}"
        )
    return f"INVALID_{kind.upper()}_{digest[:16]}"


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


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
        predicate = getattr(path, "is_junction", None)
        return bool(predicate()) if callable(predicate) else False
    except (OSError, RuntimeError):
        return True


def _canonical_posix_relative(value: object) -> str | None:
    if not isinstance(value, str) or not value or "\\" in value:
        return None
    if re.match(r"^[A-Za-z]:", value) is not None:
        return None
    pure = PurePosixPath(value)
    if (
        pure.is_absolute()
        or not pure.parts
        or ".." in pure.parts
        or pure.as_posix() != value
        or pure.as_posix() in {"", "."}
    ):
        return None
    return pure.as_posix()


def _lexically_contained_path(
    root: Path,
    relative: object,
    *,
    directory: bool,
) -> Path | None:
    normalized = _canonical_posix_relative(relative)
    if normalized is None:
        return None
    try:
        resolved_root = root.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    current = resolved_root
    parts = PurePosixPath(normalized).parts
    for index, part in enumerate(parts):
        current = current / part
        if _path_is_link_like(current):
            return None
        final = index == len(parts) - 1
        if final:
            expected = current.is_dir() if directory else current.is_file()
            if not expected:
                return None
        elif not current.is_dir():
            return None
    try:
        resolved = current.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not resolved.is_relative_to(resolved_root):
        return None
    return current


def _canonical_tree_digest(
    root: Path,
    *,
    exclude_top_level_out: bool = False,
) -> tuple[str, int] | None:
    try:
        resolved_root = root.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not resolved_root.is_dir():
        return None
    records: list[tuple[str, Path]] = []
    try:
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
                if _path_is_link_like(path):
                    return None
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
                if _path_is_link_like(path) or not path.is_file():
                    return None
                records.append(
                    (path.relative_to(resolved_root).as_posix(), path)
                )
        records.sort(key=lambda item: item[0].encode("utf-8"))
        digest = hashlib.sha256()
        for relative_path, path in records:
            file_sha256 = _sha256_file(path)
            if file_sha256 is None:
                return None
            digest.update(relative_path.encode("utf-8"))
            digest.update(b"\0")
            digest.update(str(path.stat().st_size).encode("ascii"))
            digest.update(b"\0")
            digest.update(file_sha256.encode("ascii"))
            digest.update(b"\n")
    except (OSError, RuntimeError):
        return None
    return digest.hexdigest(), len(records)


def _parse_rfc3339(value: object) -> datetime | None:
    if not isinstance(value, str) or _RFC3339_RE.fullmatch(value) is None:
        return None
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _valid_sha256(value: object) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def _valid_non_boolean_count(value: object) -> bool:
    return type(value) is int and value >= 0


def _valid_timeout_seconds(value: object) -> bool:
    return (
        type(value) in {int, float}
        and math.isfinite(float(value))
        and float(value) > 0
    )


def _valid_approved_build_timeout(value: object) -> bool:
    return (
        type(value) is int
        and value == _APPROVED_BUILD_TIMEOUT_SECONDS
    )


def _valid_naive_timestamp_offset(value: object) -> bool:
    if not isinstance(value, str) or _NAIVE_OFFSET_RE.fullmatch(value) is None:
        return False
    if value == "Z":
        return True
    return int(value[1:3]) <= 23 and int(value[4:6]) <= 59


def _naive_timestamp_timezone(value: str) -> timezone:
    if not _valid_naive_timestamp_offset(value):
        raise ValueError("invalid naive timestamp offset")
    if value == "Z":
        return timezone.utc
    delta = timedelta(
        hours=int(value[1:3]),
        minutes=int(value[4:6]),
    )
    if value.startswith("-"):
        delta = -delta
    return timezone(delta)


def _strict_evidence_paths(value: object) -> list[str] | None:
    paths = _exact_string_list(value)
    if paths is None or len(paths) != len(set(paths)):
        return None
    return paths


def _valid_hdc_target(value: object) -> bool:
    if not isinstance(value, str):
        return False
    match = _HDC_TCP_TARGET_RE.fullmatch(value)
    if match is None:
        return False
    try:
        return 1 <= int(match.group(1)) <= 65535
    except ValueError:
        return False


def _report_root_rel(run_id: str) -> str:
    return f"reports/{run_id}"


def _report_rel(run_id: str) -> str:
    return f"{_report_root_rel(run_id)}/result/{_MODULE_NAME}.xml"


def _task_log_rel(run_id: str) -> str:
    return f"{_report_root_rel(run_id)}/log/task_log.log"


def _valid_run_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and _RUN_ID_RE.fullmatch(value) is not None
    )


def _relative_artifact_path(value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    path = PurePath(value)
    if path.is_absolute() or path.drive or ".." in path.parts:
        return None
    normalized = path.as_posix()
    return None if normalized in {"", "."} else normalized


def _planned_run_path(
    run_root: Path,
    relative: object,
    *,
    must_exist: bool = False,
) -> Path | None:
    normalized = _relative_artifact_path(relative)
    if normalized is None:
        return None
    try:
        root = run_root.resolve(strict=True)
        candidate = (root / normalized).resolve(strict=must_exist)
    except (OSError, RuntimeError):
        return None
    if not candidate.is_relative_to(root):
        return None
    if must_exist and not candidate.is_file():
        return None
    return candidate


def _bounded_reference_identity_valid(
    root: Path,
    execution_identity: str,
) -> bool:
    provenance_path = root / "reference-provenance.json"
    if (
        not provenance_path.is_file()
        or _path_is_link_like(provenance_path)
        or (root / ".git").exists()
    ):
        return False
    provenance = _json_file_mapping(provenance_path)
    if provenance is None:
        return False
    files = _mapping(provenance.get("files"))
    supporting = _mapping(provenance.get("supporting_evidence"))
    if files is None or supporting is None:
        return False
    declared: set[str] = set()
    for relative, expected_hash in files.items():
        if (
            not isinstance(relative, str)
            or not _valid_sha256(expected_hash)
        ):
            return False
        path = _safe_repo_file(root, relative)
        if path is None or _sha256_file(path) != expected_hash:
            return False
        declared.add(PurePath(relative).as_posix())
    if any(relative not in declared for relative in _REFERENCE_REQUIRED_FILES):
        return False
    if not _supporting_evidence_valid(root, supporting):
        return False
    captured_at = provenance.get("captured_at")
    return (
        set(provenance) == _REFERENCE_MARKER_KEYS
        and provenance.get("schema_version") == "1.0"
        and provenance.get("reference_kind")
        == "bounded_openharmony_reference_copy"
        and provenance.get("execution_identity") == execution_identity
        and provenance.get("execution_identity") == _UNKNOWN_REVISION
        and provenance.get("source_repository") == "test/xts/acts"
        and provenance.get("source_revision")
        == "37cc613a2dfb0d5517bd03f9483f767d6f5eddea"
        and provenance.get("source_root")
        == "/home/jiangsongrun/aiottest2/openharmony"
        and provenance.get("source_host") == "192.168.81.180"
        and provenance.get("module")
        == "test/xts/acts/testfwk/uitest"
        and provenance.get("case_node") == _CASE_NODE
        and isinstance(captured_at, str)
        and _REFERENCE_DATE_RE.fullmatch(captured_at) is not None
        and provenance.get("git_metadata_included") is False
    )


def _repository_section(
    repository: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    return _mapping(repository.get("repository"))


def _repository_root(repository: Mapping[str, Any]) -> Path | None:
    section = _repository_section(repository)
    if section is None:
        return None
    value = section.get("resolved_path")
    if not isinstance(value, str) or not value:
        return None
    try:
        root = Path(value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return root if root.is_dir() else None


def _resolved_directory(value: object) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        path = Path(value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return path if path.is_dir() else None


def _resolved_file(value: object) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        path = Path(value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return path if path.is_file() else None


def _safe_repo_file(root: Path, relative: object) -> Path | None:
    if not isinstance(relative, str) or not relative:
        return None
    pure = PurePath(relative)
    if pure.is_absolute() or pure.drive or ".." in pure.parts:
        return None
    try:
        resolved_root = root.resolve(strict=True)
        candidate = (resolved_root / relative).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not candidate.is_relative_to(resolved_root) or not candidate.is_file():
        return None
    return candidate


def _supporting_evidence_valid(
    root: Path,
    supporting: Mapping[str, object],
) -> bool:
    if not supporting:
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
            or not _valid_sha256(expected_hash)
        ):
            return False
        pure = PurePath(relative)
        if pure.is_absolute() or pure.drive or ".." in pure.parts:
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
            or _sha256_file(candidate) != expected_hash
        ):
            return False
    return True


def _safe_run_file(root: Path, relative: object) -> Path | None:
    return _safe_repo_file(root, relative)


def _safe_run_directory(
    root: Path,
    relative: object,
    *,
    must_exist: bool,
) -> Path | None:
    if not isinstance(relative, str) or not relative:
        return None
    pure = PurePath(relative)
    if pure.is_absolute() or pure.drive or ".." in pure.parts:
        return None
    try:
        resolved_root = root.resolve(strict=True)
        candidate = (resolved_root / relative).resolve(strict=must_exist)
    except (OSError, RuntimeError):
        return None
    if not candidate.is_relative_to(resolved_root):
        return None
    if must_exist and not candidate.is_dir():
        return None
    return candidate


def _safe_run_artifact(root: Path, value: object) -> tuple[str, Path] | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if path.is_absolute() or path.drive:
        try:
            resolved = path.resolve(strict=True)
            resolved_root = root.resolve(strict=True)
        except (OSError, RuntimeError):
            return None
        if not resolved.is_relative_to(resolved_root) or not resolved.is_file():
            return None
        return resolved.relative_to(resolved_root).as_posix(), resolved
    safe = _safe_run_file(root, value)
    if safe is None:
        return None
    try:
        relative = safe.relative_to(root.resolve(strict=True)).as_posix()
    except (OSError, RuntimeError, ValueError):
        return None
    return relative, safe


def _source_path_value(
    context: Mapping[str, Any],
    key: str,
) -> Path | None:
    repository = _mapping(context.get("repository"))
    if repository is None:
        return None
    return _resolved_file(repository.get(key))


def _actual_source_hashes(
    context: Mapping[str, Any],
) -> dict[str, str] | None:
    repository = _mapping(context.get("repository"))
    route_decision = _mapping(context.get("route_decision"))
    if repository is None or route_decision is None:
        return None
    design = _source_path_value(context, "source_design_path")
    cases = _source_path_value(context, "source_test_cases_path")
    probe = _resolved_file(context.get("probe_path"))
    route = _resolved_file(context.get("route_decision_path"))
    paths = (design, cases, probe, route)
    if any(item is None for item in paths):
        return None
    hashes = {
        "design": _sha256_file(design),
        "test_cases": _sha256_file(cases),
        "probe": _sha256_file(probe),
        "route": _sha256_file(route),
    }
    if any(value is None for value in hashes.values()):
        return None
    if (
        repository.get("source_design_sha256") != hashes["design"]
        or repository.get("source_test_cases_sha256") != hashes["test_cases"]
        or route_decision.get("source_probe_sha256") != hashes["probe"]
    ):
        return None
    return {key: str(value) for key, value in hashes.items()}


def _parse_bounded_json_integer(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    if len(digits) > _MAX_JSON_INTEGER_DIGITS:
        raise ValueError("JSON integer exceeds the evidence digit limit")
    return int(value)


def _json_file_mapping(path: Path | None) -> Mapping[str, Any] | None:
    if path is None:
        return None
    try:
        value = json.loads(
            path.read_text(encoding="utf-8"),
            parse_int=_parse_bounded_json_integer,
        )
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    return value if isinstance(value, Mapping) else None


def _capability_matches(
    repository: Mapping[str, Any],
) -> list[Mapping[str, Any]]:
    capabilities = repository.get("capabilities")
    if not isinstance(capabilities, list):
        return []
    return [
        item
        for item in capabilities
        if isinstance(item, Mapping) and item.get("adapter_id") == _ADAPTER_ID
    ]


def _selected_capability(
    repository: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    matches = _capability_matches(repository)
    return matches[0] if len(matches) == 1 else None


def _probe_document_valid(
    repository: Mapping[str, Any],
    capability: Mapping[str, Any],
) -> bool:
    versions = repository.get("adapter_versions")
    selected = _selected_capability(repository)
    return (
        repository.get("schema_version") == "1.0"
        and repository.get("adapter_registry_version")
        == ADAPTER_REGISTRY_VERSION
        and isinstance(versions, list)
        and any(
            isinstance(item, Mapping)
            and item.get("adapter_id") == _ADAPTER_ID
            and item.get("adapter_version")
            == ADAPTERS_BY_ID[_ADAPTER_ID].adapter_version
            for item in versions
        )
        and selected is not None
        and selected == capability
        and _repository_section(repository) is not None
    )


def _route_decision_document_valid(
    route_decision: Mapping[str, Any],
    case: Mapping[str, Any],
    route: Mapping[str, Any],
) -> bool:
    cases = route_decision.get("cases")
    if not isinstance(cases, list):
        return False
    matching = [
        item
        for item in cases
        if isinstance(item, Mapping) and item.get("case_id") == case.get("id")
    ]
    if len(matching) != 1:
        return False
    selected = matching[0]
    return (
        route_decision.get("schema_version") == "1.0"
        and route_decision.get("adapter_registry_version")
        == ADAPTER_REGISTRY_VERSION
        and selected.get("decision") == "routed"
        and selected.get("adapter_id") == _ADAPTER_ID
        and selected.get("route_kind") == "single"
        and selected.get("route") == route
        and selected.get("support_status") == "ready"
    )


def _evidence_ids(value: object) -> list[str]:
    values = value if isinstance(value, list) else [value]
    result: list[str] = []
    for raw in values:
        item = _mapping(raw)
        if item is None:
            continue
        evidence_id = item.get("evidence_id")
        if isinstance(evidence_id, str) and evidence_id:
            result.append(evidence_id)
        for key in ("source_evidence_refs", "evidence_refs"):
            result.extend(_evidence_ids(item.get(key)))
    return _unique_strings(result)


def _capability_evidence_ids(capability: Mapping[str, Any]) -> list[str]:
    result: list[str] = []
    for key in _CAPABILITY_SECTIONS:
        result.extend(_evidence_ids(capability.get(key)))
    return _unique_strings(result)


def _all_records(value: object) -> list[Mapping[str, Any]]:
    records: list[Mapping[str, Any]] = []
    if isinstance(value, Mapping):
        records.append(value)
        for child in value.values():
            records.extend(_all_records(child))
    elif isinstance(value, list):
        for child in value:
            records.extend(_all_records(child))
    return records


def _records_for_path(
    capability: Mapping[str, Any],
    relative_path: str,
) -> list[Mapping[str, Any]]:
    return [
        record
        for record in _all_records(capability)
        if record.get("relative_path") == relative_path
    ]


def _capability_ready(capability: Mapping[str, Any]) -> bool:
    metadata = ADAPTERS_BY_ID[_ADAPTER_ID]
    readiness = _mapping(capability.get("readiness"))
    discovery = (
        _mapping(readiness.get("discovery")) if readiness is not None else None
    )
    return (
        capability.get("adapter_version") == metadata.adapter_version
        and capability.get("support_status") == "ready"
        and capability.get("missing") == []
        and capability.get("conflicting") == []
        and discovery is not None
        and discovery.get("status") == "ready"
        and discovery.get("reason_codes") == []
    )


def _golden_sample(capability: Mapping[str, Any]) -> Mapping[str, Any] | None:
    samples = capability.get("golden_samples")
    if not isinstance(samples, list):
        return None
    selected = [
        item
        for item in samples
        if isinstance(item, Mapping) and item.get("node_id") == _CASE_NODE
    ]
    return selected[0] if len(selected) == 1 else None


def _routing_valid(case: Mapping[str, Any]) -> bool:
    routing = _mapping(case.get("routing"))
    return (
        case.get("automation_status") == "automatable"
        and routing is not None
        and routing.get("test_surface") == "ui"
        and routing.get("execution_target") == "device"
        and routing.get("runtime") == _RUNTIME
        and (
            routing.get("framework_hint") is None
            or routing.get("framework_hint") == "hypium_ui"
        )
    )


def _case_matches_sample(
    case: Mapping[str, Any],
    sample: Mapping[str, Any],
) -> bool:
    test_data = _mapping(case.get("test_data"))
    target = _mapping(case.get("target_object"))
    if test_data is None or target is None:
        return False
    return (
        test_data.get("node_id") == _CASE_NODE
        and test_data.get("source_file") == _SOURCE_REL
        and test_data.get("bundle_name") == _BUNDLE_NAME
        and test_data.get("module_name") == _MODULE_NAME
        and test_data.get("hypium_version") == _HYPIUM_VERSION
        and test_data.get("test_ability") == _TEST_ABILITY
        and test_data.get("test_runner") == _TEST_RUNNER
        and test_data.get("xdevice_driver_type") == _DRIVER_TYPE
        and target.get("identifier") == _CASE_NODE
        and target.get("relative_path") in {None, _SOURCE_REL}
        and sample.get("node_id") == _CASE_NODE
        and sample.get("describe") == _DESCRIBE
        and sample.get("it") == _IT
        and sample.get("relative_path") == _SOURCE_REL
        and sample.get("bundle_name") == _BUNDLE_NAME
        and sample.get("module_name") == _MODULE_NAME
        and sample.get("hypium_version") == _HYPIUM_VERSION
        and sample.get("test_ability") == _TEST_ABILITY
        and sample.get("test_runner") == _TEST_RUNNER
        and sample.get("xdevice_driver_type") == _DRIVER_TYPE
    )


def _required_input(code: str, field: str, message: str) -> RequiredInput:
    return {
        "code": code,
        "field": field,
        "message": message,
        "blocking": True,
    }


def _route_valid(route: Mapping[str, Any]) -> bool:
    return (
        route.get("adapter_id") == _ADAPTER_ID
        and route.get("test_surface") == "ui"
        and route.get("execution_target") == "device"
        and route.get("runtime") == _RUNTIME
        and route.get("framework") == _FRAMEWORK
        and route.get("runner") == _RUNNER
        and route.get("dependency_mode") == "real"
    )


def _plan_context_valid(context: Mapping[str, Any]) -> bool:
    repository = _mapping(context.get("repository"))
    capability = _mapping(context.get("capability"))
    case = _mapping(context.get("case"))
    route = _mapping(context.get("route"))
    route_decision = _mapping(context.get("route_decision"))
    if any(
        item is None
        for item in (repository, capability, case, route, route_decision)
    ):
        return False
    assert repository is not None
    assert capability is not None
    assert case is not None
    assert route is not None
    assert route_decision is not None
    root = _repository_root(repository)
    if (
        root is None
        or not _probe_document_valid(repository, capability)
        or not _capability_ready(capability)
        or not _routing_valid(case)
    ):
        return False
    if not _route_valid(route):
        return False
    if not _route_decision_document_valid(route_decision, case, route):
        return False
    probe_path = _resolved_file(context.get("probe_path"))
    route_path = _resolved_file(context.get("route_decision_path"))
    if (
        probe_path is None
        or route_path is None
        or _json_file_mapping(probe_path) != repository
        or _json_file_mapping(route_path) != route_decision
    ):
        return False
    sample = _golden_sample(capability)
    if sample is None or not _case_matches_sample(case, sample):
        return False
    source_path = _safe_repo_file(root, _SOURCE_REL)
    if (
        source_path is None
        or sample.get("sha256") != _sha256_file(source_path)
    ):
        return False
    for relative_path in _REQUIRED_DISCOVERY_PATHS:
        records = _records_for_path(capability, relative_path)
        path = _safe_repo_file(root, relative_path)
        if (
            path is None
            or not records
            or not any(
                record.get("sha256") == _sha256_file(path)
                for record in records
            )
        ):
            return False
    entries = capability.get("execution_entries")
    if not isinstance(entries, list):
        return False
    automation = [
        item
        for item in entries
        if isinstance(item, Mapping)
        and item.get("execution_kind") == "hypium_ui_automation"
    ]
    if len(automation) != 1:
        return False
    entry = automation[0]
    if (
        entry.get("case_node") != _CASE_NODE
        or entry.get("relative_path") != _TEST_JSON_REL
        or entry.get("sha256") != _sha256_file(root / _TEST_JSON_REL)
        or entry.get("runner") != _RUNNER
    ):
        return False
    expected_argv = [
        "python",
        "-m",
        "xdevice",
        "run",
        "acts",
        "-l",
        "ActsUiTest",
        "-ta",
        f"class:{_CASE_NODE}",
        "-sn",
        "<validated-device-sn>",
        "-rp",
        "<run-id>",
    ]
    if entry.get("argv") != expected_argv:
        return False
    source_hashes = _actual_source_hashes(context)
    if source_hashes is None:
        return False
    if (
        route_decision.get("source_test_cases_sha256")
        != repository.get("source_test_cases_sha256")
        or route_decision.get("source_design_sha256")
        != repository.get("source_design_sha256")
        or route_decision.get("source_probe_sha256")
        != source_hashes["probe"]
    ):
        return False
    return True


def _record_path_valid(
    root: Path,
    record: Mapping[str, Any],
) -> bool:
    path = _safe_repo_file(root, record.get("relative_path"))
    return path is not None and record.get("sha256") == _sha256_file(path)


def _artifact_file(
    base: Path,
    value: object,
) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = base / path
    try:
        resolved = path.resolve(strict=True)
        resolved_base = base.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not resolved.is_relative_to(resolved_base) or not resolved.is_file():
        return None
    return resolved


def _hap_records_valid(
    records: object,
    base: Path,
    *,
    run_id: str | None = None,
    output_root: Path | None = None,
) -> bool:
    if not isinstance(records, list) or len(records) != len(_HAP_NAMES):
        return False
    try:
        resolved_base = base.resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    expected_output_relative: str | None = None
    if output_root is not None:
        try:
            resolved_output_root = output_root.resolve(strict=True)
            if not resolved_output_root.is_relative_to(resolved_base):
                return False
            expected_output_relative = resolved_output_root.relative_to(
                resolved_base
            ).as_posix()
        except (OSError, RuntimeError, ValueError):
            return False
        if (
            _lexically_contained_path(
                resolved_base,
                expected_output_relative,
                directory=True,
            )
            is None
        ):
            return False
    by_name: dict[str, Mapping[str, Any]] = {}
    for raw in records:
        item = _mapping(raw)
        if item is None:
            return False
        name = item.get("name")
        if not isinstance(name, str) or name in by_name:
            return False
        by_name[name] = item
    if set(by_name) != set(_HAP_NAMES):
        return False
    for name in _HAP_NAMES:
        item = by_name[name]
        relative = _canonical_posix_relative(item.get("path"))
        if relative is None or PurePosixPath(relative).name != name:
            return False
        if expected_output_relative is not None:
            expected_relative = f"{expected_output_relative}/{name}"
            if relative != expected_relative:
                return False
        path = _lexically_contained_path(
            resolved_base,
            relative,
            directory=False,
        )
        try:
            parent = (
                path.parent.resolve(strict=True)
                if path is not None
                else None
            )
            current_size = path.stat().st_size if path is not None else None
        except (OSError, RuntimeError):
            parent = None
            current_size = None
        if (
            path is None
            or item.get("sha256") != _sha256_file(path)
            or type(item.get("size_bytes")) is not int
            or item.get("size_bytes") != current_size
            or (run_id is not None and item.get("run_id") != run_id)
            or (
                output_root is not None
                and parent != output_root
            )
        ):
            return False
    return True


def _hap_records_shape_valid(records: object) -> bool:
    if not isinstance(records, list) or len(records) != len(_HAP_NAMES):
        return False
    names: list[str] = []
    for raw in records:
        item = _mapping(raw)
        relative = (
            _canonical_posix_relative(item.get("path"))
            if item is not None
            else None
        )
        if (
            item is None
            or not isinstance(item.get("name"), str)
            or relative is None
            or PurePosixPath(relative).name != item.get("name")
            or not _valid_sha256(item.get("sha256"))
            or type(item.get("size_bytes")) is not int
            or int(item.get("size_bytes")) < 0
            or not isinstance(item.get("run_id"), str)
            or not item.get("run_id")
        ):
            return False
        names.append(str(item["name"]))
    return len(set(names)) == len(names) and set(names) == set(_HAP_NAMES)


def _approved_build_inputs(
    context: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    case = _mapping(context.get("case"))
    repository = _mapping(context.get("repository"))
    if case is None or repository is None:
        return None
    test_data = _mapping(case.get("test_data"))
    approved = (
        _mapping(test_data.get("approved_inputs"))
        if test_data is not None
        else None
    )
    if approved is None:
        return None
    root = _repository_root(repository)
    if root is None:
        return None
    run_root = _resolved_directory(context.get("run_root"))
    if run_root is None:
        return None
    product = _mapping(approved.get("product_sdk"))
    signing = _mapping(approved.get("signing_permission"))
    build = _mapping(approved.get("build"))
    if product is None or signing is None or build is None:
        return None
    if (
        product.get("approved") is not True
        or not _safe_string(product.get("product_name"))
        or not _valid_sha256(product.get("sdk_fingerprint"))
        or signing.get("approved") is not True
        or build.get("approved") is not True
        or build.get("target") != "ActsUiTest"
        or not _valid_approved_build_timeout(build.get("timeout_seconds"))
        or build.get("log_path") != _BUILD_LOG_REL
        or build.get("manifest_path") != _BUILD_MANIFEST_REL
    ):
        return None
    signing_profile = _mapping(signing.get("signing_profile"))
    permission = _mapping(signing.get("permission_config"))
    if (
        signing_profile is None
        or permission is None
        or not _record_path_valid(root, signing_profile)
        or not _record_path_valid(root, permission)
    ):
        return None
    source_root = _resolved_directory(build.get("source_root"))
    build_root = _resolved_directory(build.get("build_root"))
    build_entry = _exact_string_list(build.get("build_entry"))
    output_root_value = build.get("output_root")
    source_tree_sha256 = build.get("source_tree_sha256")
    source_file_count = build.get("source_file_count")
    product_name = _safe_string(product.get("product_name"))
    if not isinstance(output_root_value, str) or not output_root_value:
        return None
    expected_output_root = (
        run_root
        / _STAGED_SOURCE_REL
        / "out"
        / str(product_name)
        / "packages"
        / "phone"
    )
    try:
        output_root = Path(output_root_value).resolve(strict=False)
        expected_output_root = expected_output_root.resolve(strict=False)
    except (OSError, RuntimeError):
        return None
    if (
        source_root is None
        or build_root is None
        or source_root != build_root
        or build_entry != ["./build.sh"]
        or build_root == root
        or build_root.is_relative_to(run_root)
        or (build_root / "out").exists()
        or _path_is_link_like(build_root / "out")
        or output_root != expected_output_root
        or not output_root.is_relative_to(run_root)
        or product_name is None
        or not _valid_sha256(source_tree_sha256)
        or not _valid_non_boolean_count(source_file_count)
        or _relative_artifact_path(build.get("log_path")) != _BUILD_LOG_REL
        or _relative_artifact_path(build.get("manifest_path"))
        != _BUILD_MANIFEST_REL
    ):
        return None
    for relative in _REQUIRED_BUILD_SOURCE_PATHS:
        path = _safe_repo_file(build_root, relative)
        if path is None:
            return None
    build_script = _safe_repo_file(build_root, "build.sh")
    if (
        build_script is None
        or _path_is_link_like(build_script)
        or _sha256_file(build_script) != _BUILD_SCRIPT_SHA256
    ):
        return None
    if build.get("completed") is True and not _hap_records_shape_valid(
        build.get("hap_artifacts")
    ):
        return None
    return approved


def _build_manifest_valid(
    approved: Mapping[str, Any],
    run: Mapping[str, Any],
    run_root: Path,
    run_id: str,
    *,
    verify_tree_digest: bool,
) -> bool:
    build = _mapping(approved.get("build"))
    product = _mapping(approved.get("product_sdk"))
    if build is None or product is None:
        return False
    product_name = _safe_string(product.get("product_name"))
    staged = _lexically_contained_path(
        run_root,
        _STAGED_SOURCE_REL,
        directory=True,
    )
    stage_manifest_path = _safe_run_file(
        run_root,
        run.get("stage_manifest_path"),
    )
    receipt_path = _safe_run_file(
        run_root,
        run.get("build_receipt_path"),
    )
    manifest_path = _safe_run_file(run_root, run.get("build_manifest_path"))
    hap_manifest_path = _safe_run_file(
        run_root,
        run.get("hap_manifest_path"),
    )
    build_log_path = _safe_run_file(run_root, build.get("log_path"))
    haps = build.get("hap_artifacts")
    run_haps = run.get("hap_artifacts")
    source_root = _resolved_directory(build.get("source_root"))
    output_root = _resolved_directory(run.get("output_root"))
    if (
        staged is None
        or product_name is None
        or source_root is None
        or output_root is None
        or stage_manifest_path is None
        or receipt_path is None
        or manifest_path is None
        or build_log_path is None
        or hap_manifest_path is None
        or run.get("stage_manifest_path") != _STAGE_MANIFEST_REL
        or run.get("build_receipt_path") != _BUILD_RECEIPT_REL
        or run.get("build_manifest_path") != _BUILD_MANIFEST_REL
        or run.get("hap_manifest_path") != _HAP_MANIFEST_REL
        or build.get("manifest_path") != _BUILD_MANIFEST_REL
        or build.get("log_path") != _BUILD_LOG_REL
        or run.get("stage_manifest_sha256")
        != _sha256_file(stage_manifest_path)
        or run.get("build_receipt_sha256")
        != _sha256_file(receipt_path)
        or run.get("build_manifest_sha256")
        != _sha256_file(manifest_path)
        or run.get("hap_manifest_sha256")
        != _sha256_file(hap_manifest_path)
        or build.get("stage_manifest_path") != _STAGE_MANIFEST_REL
        or build.get("stage_manifest_sha256")
        != _sha256_file(stage_manifest_path)
        or build.get("build_receipt_path") != _BUILD_RECEIPT_REL
        or build.get("build_receipt_sha256")
        != _sha256_file(receipt_path)
        or build.get("completed") is not True
        or build.get("exit_code") != 0
        or build.get("manifest_sha256") != _sha256_file(manifest_path)
        or build.get("hap_manifest_sha256")
        != _sha256_file(hap_manifest_path)
        or build.get("log_sha256") != _sha256_file(build_log_path)
        or not _hap_records_valid(
            haps,
            run_root,
            run_id=run_id,
            output_root=output_root,
        )
        or not _hap_records_valid(
            run_haps,
            run_root,
            run_id=run_id,
            output_root=output_root,
        )
        or run_haps != haps
    ):
        return False
    manifest = _json_file_mapping(manifest_path)
    receipt = _json_file_mapping(receipt_path)
    stage_manifest = _json_file_mapping(stage_manifest_path)
    hap_manifest = _json_file_mapping(hap_manifest_path)
    if any(
        item is None
        for item in (
            manifest,
            receipt,
            stage_manifest,
            hap_manifest,
        )
    ):
        return False
    assert manifest is not None
    assert receipt is not None
    assert stage_manifest is not None
    assert hap_manifest is not None
    expected_argv = [
        "./build.sh",
        "--product-name",
        product_name,
        "--build-target",
        "ActsUiTest",
    ]
    build_cwd = str(staged.resolve())
    try:
        expected_output_root = (
            staged / "out" / product_name / "packages" / "phone"
        ).resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    lexical_output_root = (
        _lexically_contained_path(
            run_root,
            f"{_STAGED_SOURCE_REL}/out/{product_name}/packages/phone",
            directory=True,
        )
        if product_name is not None
        else None
    )
    script = (
        _safe_repo_file(staged, "build.sh")
        if staged is not None
        else None
    )
    stage_hash = _sha256_file(stage_manifest_path)
    receipt_hash = _sha256_file(receipt_path)
    manifest_hash = _sha256_file(manifest_path)
    hap_manifest_hash = _sha256_file(hap_manifest_path)
    source_tree_sha256 = build.get("source_tree_sha256")
    source_file_count = build.get("source_file_count")
    actual_source_tree = None
    actual_staged_tree = None
    if verify_tree_digest:
        actual_source_tree = (
            _canonical_tree_digest(source_root)
            if source_root is not None
            else None
        )
        actual_staged_tree = (
            _canonical_tree_digest(
                staged,
                exclude_top_level_out=True,
            )
            if staged is not None
            else None
        )
    return (
        script is not None
        and _sha256_file(script) == _BUILD_SCRIPT_SHA256
        and (
            not verify_tree_digest
            or actual_source_tree
            == (source_tree_sha256, source_file_count)
        )
        and (
            not verify_tree_digest
            or actual_staged_tree
            == (source_tree_sha256, source_file_count)
        )
        and set(stage_manifest)
        == {
            "schema_version",
            "manifest_kind",
            "source_root",
            "staged_source_root",
            "source_tree_sha256",
            "file_count",
            "build_script_sha256",
        }
        and stage_manifest.get("schema_version") == "1.0"
        and stage_manifest.get("manifest_kind")
        == "c13_staged_openharmony_source"
        and stage_manifest.get("source_root") == str(source_root)
        and stage_manifest.get("staged_source_root") == _STAGED_SOURCE_REL
        and stage_manifest.get("source_tree_sha256")
        == source_tree_sha256
        and stage_manifest.get("file_count") == source_file_count
        and stage_manifest.get("build_script_sha256")
        == _BUILD_SCRIPT_SHA256
        and set(receipt)
        == {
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
        and receipt.get("schema_version") == "1.0"
        and receipt.get("receipt_kind") == "c13_build_execution"
        and receipt.get("run_id") == run_id
        and receipt.get("product_name") == product_name
        and receipt.get("build_target") == "ActsUiTest"
        and receipt.get("build_argv") == expected_argv
        and receipt.get("build_cwd") == build_cwd
        and receipt.get("source_root") == str(source_root)
        and receipt.get("staged_source_root") == _STAGED_SOURCE_REL
        and receipt.get("stage_manifest_path") == _STAGE_MANIFEST_REL
        and receipt.get("stage_manifest_sha256") == stage_hash
        and receipt.get("source_tree_sha256") == source_tree_sha256
        and receipt.get("build_script_sha256") == _BUILD_SCRIPT_SHA256
        and receipt.get("build_log_path") == _BUILD_LOG_REL
        and receipt.get("build_log_sha256") == _sha256_file(build_log_path)
        and receipt.get("hap_manifest_path") == _HAP_MANIFEST_REL
        and receipt.get("hap_manifest_sha256") == hap_manifest_hash
        and receipt.get("output_root") == str(expected_output_root)
        and receipt.get("exit_code") == 0
        and receipt.get("completed") is True
        and receipt.get("timed_out") is False
        and _valid_timeout_seconds(receipt.get("timeout_seconds"))
        and receipt.get("timeout_seconds")
        == _APPROVED_BUILD_TIMEOUT_SECONDS
        and set(hap_manifest)
        == {
            "schema_version",
            "manifest_kind",
            "run_id",
            "product_name",
            "build_target",
            "output_root",
            "hap_artifacts",
        }
        and hap_manifest.get("schema_version") == "1.0"
        and hap_manifest.get("manifest_kind")
        == "openharmony_hap_artifacts"
        and hap_manifest.get("run_id") == run_id
        and hap_manifest.get("product_name") == product_name
        and hap_manifest.get("build_target") == "ActsUiTest"
        and hap_manifest.get("output_root") == str(expected_output_root)
        and hap_manifest.get("hap_artifacts") == haps
        and set(manifest)
        == {
            "schema_version",
            "manifest_kind",
            "run_id",
            "product_name",
            "build_target",
            "source_root",
            "staged_source_root",
            "build_argv",
            "build_cwd",
            "output_root",
            "stage_manifest_path",
            "stage_manifest_sha256",
            "source_tree_sha256",
            "source_file_count",
            "build_script_sha256",
            "build_receipt_path",
            "build_receipt_sha256",
            "build_log_path",
            "build_log_sha256",
            "hap_manifest_path",
            "hap_manifest_sha256",
            "hap_artifacts",
            "completed",
            "exit_code",
            "timeout_seconds",
        }
        and manifest.get("schema_version") == "1.0"
        and manifest.get("manifest_kind") == "openharmony_hap_build"
        and manifest.get("run_id") == run_id
        and manifest.get("product_name") == product_name
        and manifest.get("build_target") == "ActsUiTest"
        and manifest.get("source_root") == str(source_root)
        and manifest.get("staged_source_root") == _STAGED_SOURCE_REL
        and manifest.get("build_argv") == expected_argv
        and manifest.get("build_cwd") == build_cwd
        and manifest.get("output_root") == str(expected_output_root)
        and manifest.get("stage_manifest_path") == _STAGE_MANIFEST_REL
        and manifest.get("stage_manifest_sha256") == stage_hash
        and manifest.get("source_tree_sha256") == source_tree_sha256
        and manifest.get("source_file_count") == source_file_count
        and manifest.get("build_script_sha256") == _BUILD_SCRIPT_SHA256
        and manifest.get("build_receipt_path") == _BUILD_RECEIPT_REL
        and manifest.get("build_receipt_sha256") == receipt_hash
        and manifest.get("build_log_path") == _BUILD_LOG_REL
        and manifest.get("build_log_sha256") == _sha256_file(build_log_path)
        and manifest.get("hap_manifest_path") == _HAP_MANIFEST_REL
        and manifest.get("hap_manifest_sha256") == hap_manifest_hash
        and manifest.get("hap_artifacts") == haps
        and manifest.get("completed") is True
        and manifest.get("exit_code") == 0
        and manifest.get("timeout_seconds")
        == _APPROVED_BUILD_TIMEOUT_SECONDS
        and lexical_output_root == expected_output_root
        and run.get("output_root") == str(expected_output_root)
        and build.get("output_root") == str(expected_output_root)
        and manifest_hash == _sha256_file(manifest_path)
    )


def _run_inputs(
    context: Mapping[str, Any],
    approved: Mapping[str, Any],
    *,
    verify_tree_digest: bool,
) -> Mapping[str, Any] | None:
    run = _mapping(approved.get("run"))
    if run is None:
        return None
    device = _mapping(run.get("device"))
    hdc = _mapping(run.get("hdc_transport"))
    backend = _mapping(run.get("result_backend"))
    run_root = _resolved_directory(run.get("run_root"))
    run_id_value = run.get("run_id")
    run_id = (
        run_id_value
        if _valid_run_id(run_id_value)
        else None
    )
    context_run_root = _resolved_directory(context.get("run_root"))
    build = _mapping(approved.get("build"))
    report_root = _report_root_rel(run_id) if run_id is not None else None
    report_path = _report_rel(run_id) if run_id is not None else None
    task_log_path = _task_log_rel(run_id) if run_id is not None else None
    output_root = _resolved_directory(run.get("output_root"))
    build_output_root = (
        _resolved_directory(run.get("output_root"))
        if build is not None
        and run.get("output_root") == build.get("output_root")
        else None
    )
    if (
        run.get("authorized") is not True
        or device is None
        or device.get("authorized") is not True
        or not _safe_string(device.get("sn"))
        or not _safe_string(device.get("id_masked"))
        or device.get("runtime") != _RUNTIME
        or hdc is None
        or hdc.get("available") is not True
        or hdc.get("kind") != "tcp"
        or not _valid_hdc_target(hdc.get("target"))
        or backend is None
        or backend.get("available") is not True
        or backend.get("kind") != "xdevice_result_xml"
        or not _valid_naive_timestamp_offset(
            backend.get("naive_timestamp_offset")
        )
        or backend.get("report_root") != report_root
        or backend.get("report_path") != report_path
        or run.get("dump_layout_path") != _DUMP_LAYOUT_REL
        or run.get("capture_manifest_path") != _CAPTURE_MANIFEST_REL
        or run.get("stdout_path") != _STDOUT_REL
        or run.get("stderr_path") != _STDERR_REL
        or run.get("task_log_path") != task_log_path
        or run.get("build_manifest_path") != _BUILD_MANIFEST_REL
        or run.get("hap_manifest_path") != _HAP_MANIFEST_REL
        or run.get("stage_manifest_path") != _STAGE_MANIFEST_REL
        or run.get("build_receipt_path") != _BUILD_RECEIPT_REL
        or not _valid_sha256(run.get("stage_manifest_sha256"))
        or not _valid_sha256(run.get("build_receipt_sha256"))
        or not _valid_sha256(run.get("build_manifest_sha256"))
        or not _valid_sha256(run.get("hap_manifest_sha256"))
        or output_root is None
        or build_output_root is None
        or output_root != build_output_root
        or run_root is None
        or context_run_root is None
        or run_root != context_run_root
        or run_id is None
        or build is None
    ):
        return None
    for relative in (
        report_root,
        report_path,
        task_log_path,
        _STDOUT_REL,
        _STDERR_REL,
    ):
        if (
            relative is None
            or _planned_run_path(run_root, relative) is None
        ):
            return None
    for relative in (
        _STAGE_MANIFEST_REL,
        _BUILD_RECEIPT_REL,
        _BUILD_MANIFEST_REL,
        _HAP_MANIFEST_REL,
    ):
        if _planned_run_path(
            run_root,
            relative,
            must_exist=True,
        ) is None:
            return None
    if (
        run.get("stage_manifest_sha256")
        != _sha256_file(run_root / _STAGE_MANIFEST_REL)
        or run.get("build_receipt_sha256")
        != _sha256_file(run_root / _BUILD_RECEIPT_REL)
        or run.get("build_manifest_sha256")
        != _sha256_file(run_root / _BUILD_MANIFEST_REL)
        or run.get("hap_manifest_sha256")
        != _sha256_file(run_root / _HAP_MANIFEST_REL)
    ):
        return None
    if not _hap_records_valid(
        run.get("hap_artifacts"),
        run_root,
        run_id=run_id,
        output_root=output_root,
    ):
        return None
    if run.get("hap_artifacts") != build.get("hap_artifacts"):
        return None
    if not _build_manifest_valid(
        approved,
        run,
        run_root,
        run_id,
        verify_tree_digest=verify_tree_digest,
    ):
        return None
    return run


def _verification_step(
    *,
    step_id: str,
    level: str,
    argv: Sequence[str],
    cwd: str,
    timeout_seconds: int,
    preconditions: Sequence[str],
    artifacts: Sequence[str],
    env: Mapping[str, str] | None = None,
) -> VerificationStep:
    return {
        "step_id": step_id,
        "level": level,
        "argv": list(argv),
        "cwd": cwd,
        "timeout_seconds": timeout_seconds,
        "preconditions": list(preconditions),
        "artifacts": list(artifacts),
        "env": dict(env or {}),
        "on_missing": "blocked",
    }


def _verification_plan_value(
    context: Mapping[str, Any],
) -> list[VerificationStep]:
    if not _plan_context_valid(context):
        return []
    approved = _approved_build_inputs(context)
    if approved is None:
        return []
    product = _mapping(approved.get("product_sdk"))
    build = _mapping(approved.get("build"))
    assert product is not None
    assert build is not None
    product_name = _safe_string(product.get("product_name"))
    build_timeout_seconds = build.get("timeout_seconds")
    source_tree_sha256 = build.get("source_tree_sha256")
    source_file_count = build.get("source_file_count")
    source_root = _resolved_directory(build.get("source_root"))
    build_root = _resolved_directory(build.get("build_root"))
    run_root = _resolved_directory(context.get("run_root"))
    if (
        product_name is None
        or not _valid_approved_build_timeout(build_timeout_seconds)
        or not _valid_sha256(source_tree_sha256)
        or not _valid_non_boolean_count(source_file_count)
        or source_root is None
        or build_root is None
        or source_root != build_root
        or run_root is None
    ):
        return []
    route_path = _safe_string(context.get("route_decision_path"))
    probe_path = _safe_string(context.get("probe_path"))
    if route_path is None or probe_path is None:
        return []
    l1 = _verification_step(
        step_id="hypium-ui-static-contract",
        level="L1",
        argv=["python", "-m", "json.tool", route_path],
        cwd=str(build_root),
        timeout_seconds=60,
        preconditions=[
            f"probe={probe_path}",
            f"route={route_path}",
            f"case={_CASE_NODE}",
        ],
        artifacts=[route_path, probe_path],
    )
    stage = _verification_step(
        step_id="hypium-ui-stage-isolated-source",
        level="L2",
        argv=[
            "python",
            "-m",
            "autotest_workflow.adapters.hypium_evidence",
            "stage",
            "--source-root",
            str(source_root),
            "--run-root",
            str(run_root),
            "--expected-tree-sha256",
            str(source_tree_sha256),
        ],
        cwd=str(run_root),
        timeout_seconds=600,
        preconditions=[
            f"source_root={source_root}",
            f"source_tree_sha256={source_tree_sha256}",
            f"source_file_count={source_file_count}",
            "build_script_sha256=" + _BUILD_SCRIPT_SHA256,
            "isolated_output=true",
        ],
        artifacts=[
            str(run_root / _STAGED_SOURCE_REL),
            str(run_root / _STAGE_MANIFEST_REL),
        ],
    )
    run_value = _mapping(approved.get("run"))
    run_id = (
        _safe_string(run_value.get("run_id"))
        if run_value is not None
        and _valid_run_id(run_value.get("run_id"))
        else (
            "C13-BUILD-"
            + _canonical_digest(
                [str(run_root), str(source_root), product_name]
            )[:12]
        )
    )
    build = _verification_step(
        step_id="hypium-ui-approved-hap-build",
        level="L2",
        argv=[
            "python",
            "-m",
            "autotest_workflow.adapters.hypium_evidence",
            "build",
            "--run-root",
            str(run_root),
            "--run-id",
            run_id,
            "--product-name",
            product_name,
            "--build-target",
            "ActsUiTest",
            "--timeout-seconds",
            str(build_timeout_seconds),
        ],
        cwd=str(run_root),
        timeout_seconds=build_timeout_seconds,
        preconditions=[
            f"product={product_name}",
            f"target=ActsUiTest",
            f"case={_CASE_NODE}",
            f"module={_MODULE_NAME}",
            f"bundle={_BUNDLE_NAME}",
            f"hap={','.join(_HAP_NAMES)}",
            f"source_tree_sha256={source_tree_sha256}",
        ],
        artifacts=[
            str(run_root / _BUILD_LOG_REL),
            str(run_root / _STAGE_MANIFEST_REL),
            str(run_root / _BUILD_RECEIPT_REL),
            str(run_root / _BUILD_MANIFEST_REL),
            str(run_root / _HAP_MANIFEST_REL),
        ],
    )
    steps = [l1, stage, build]
    run = _run_inputs(
        context,
        approved,
        verify_tree_digest=False,
    )
    if run is None:
        return steps
    device = _mapping(run.get("device"))
    hdc = _mapping(run.get("hdc_transport"))
    backend = _mapping(run.get("result_backend"))
    run_root = _resolved_directory(run.get("run_root"))
    run_id = _safe_string(run.get("run_id"))
    if (
        device is None
        or hdc is None
        or backend is None
        or run_root is None
        or run_id is None
    ):
        return steps
    device_id = _safe_string(device.get("id_masked"))
    hdc_target = _safe_string(hdc.get("target"))
    if device_id is None or hdc_target is None:
        return steps
    run_haps = run.get("hap_artifacts")
    assert isinstance(run_haps, list)
    sample = _golden_sample(_mapping(context.get("capability")) or {})
    driver_records = [
        record
        for record in _records_for_path(
            _mapping(context.get("capability")) or {},
            _XDEVICE_DRIVER_REL,
        )
        if record.get("kind") == "xdevice_driver"
    ]
    if sample is None or len(driver_records) != 1:
        return steps
    driver = driver_records[0]
    device_sn = _safe_string(device.get("sn"))
    if device_sn is None:
        return steps
    report_root = _report_root_rel(run_id)
    report_path = _report_rel(run_id)
    task_log_path = _task_log_rel(run_id)
    for relative in (
        report_root,
        report_path,
        task_log_path,
        _STDOUT_REL,
        _STDERR_REL,
        _STAGE_MANIFEST_REL,
        _BUILD_RECEIPT_REL,
        _BUILD_MANIFEST_REL,
        _HAP_MANIFEST_REL,
    ):
        if _planned_run_path(run_root, relative) is None:
            return steps
    xdevice = _verification_step(
        step_id="hypium-ui-authorized-device-run",
        level="L3",
        argv=[
            "python",
            "-m",
            "xdevice",
            "run",
            "acts",
            "-l",
            "ActsUiTest",
            "-ta",
            f"class:{_CASE_NODE}",
            "-sn",
            device_sn,
            "-rp",
            run_id,
        ],
        cwd=str(run_root),
        timeout_seconds=3600,
        preconditions=[
            f"run={run_id}",
            f"case={_CASE_NODE}",
            f"bundle={_BUNDLE_NAME}",
            f"module={_MODULE_NAME}",
            f"device={device_id}",
            f"hdc={hdc_target}",
            f"sample_sha256={sample.get('sha256')}",
            f"driver_sha256={driver.get('sha256')}",
            "hap_hashes=current",
            "result_backend=xdevice_result_xml",
            f"task_log={task_log_path}",
        ],
        artifacts=[
            str(run_root / report_path),
            str(run_root / _STDOUT_REL),
            str(run_root / _STDERR_REL),
            str(run_root / task_log_path),
            str(run_root / _STAGE_MANIFEST_REL),
            str(run_root / _BUILD_RECEIPT_REL),
            str(run_root / _BUILD_MANIFEST_REL),
            str(run_root / _HAP_MANIFEST_REL),
            *[
                str(run_root / str(item["path"]))
                for item in run_haps
                if isinstance(item, Mapping)
                and isinstance(item.get("path"), str)
            ],
        ],
        env={
            "HYPIUM_DEVICE_ID": device_id,
            "HDC_TARGET": hdc_target,
            "HYPIUM_RUN_ID": run_id,
        },
    )
    capture = _verification_step(
        step_id="hypium-ui-dump-layout-capture",
        level="L3",
        argv=[
            "python",
            "-m",
            "autotest_workflow.adapters.hypium_evidence",
            "capture",
            "--run-root",
            str(run_root),
            "--run-id",
            run_id,
            "--device-id-masked",
            device_id,
            "--case-node",
            _CASE_NODE,
            "--bundle-name",
            "com.uitestScene.acts",
            "--module-name",
            _MODULE_NAME,
            "--naive-timestamp-offset",
            str(backend.get("naive_timestamp_offset")),
        ],
        cwd=str(run_root),
        timeout_seconds=300,
        preconditions=[
            f"run={run_id}",
            f"case={_CASE_NODE}",
            f"bundle={_BUNDLE_NAME}",
            f"module={_MODULE_NAME}",
            f"device={device_id}",
            f"task_log={task_log_path}",
            f"result_xml={report_path}",
            f"sample_sha256={sample.get('sha256')}",
            f"driver_sha256={driver.get('sha256')}",
            "capture_backend=uitest_dumpLayout",
        ],
        artifacts=[
            str(run_root / _DUMP_LAYOUT_REL),
            str(run_root / _CAPTURE_MANIFEST_REL),
        ],
        env={
            "HYPIUM_DEVICE_ID": device_id,
            "HYPIUM_RUN_ID": run_id,
        },
    )
    return [*steps, xdevice, capture]


def _result_with_verdict(
    result: AdapterResult,
    *,
    verdict: str,
    reason_code: str | None,
    observed: str,
) -> AdapterResult:
    updated = copy.deepcopy(dict(result))
    updated["verdict"] = verdict
    updated["failure_class"] = None
    updated["reason_code"] = reason_code
    updated["observed"] = observed
    return updated  # type: ignore[return-value]


def _result_base(raw: Mapping[str, Any]) -> tuple[AdapterResult, list[str]]:
    context = _mapping(raw.get("execution_context"))
    case = _mapping(context.get("case")) if context is not None else None
    raw_argv = _exact_string_list(raw.get("argv"))
    argv = raw_argv or []
    cwd = _safe_string(raw.get("cwd")) or ""
    command: dict[str, Any] = {}
    if argv:
        command["argv"] = argv
    if cwd:
        command["cwd"] = cwd
    case_id = _safe_identifier(raw.get("case_id"), "case")
    contract_id = _safe_identifier(raw.get("contract_id"), "contract")
    vector_id = _safe_identifier(raw.get("vector_id"), "vector")
    side_value = raw.get("side")
    side = (
        side_value
        if isinstance(side_value, str)
        and side_value in {"js", "native", "single"}
        else "single"
    )
    level_value = raw.get("level")
    level = (
        level_value
        if isinstance(level_value, str)
        and level_value in {"L0", "L1", "L2", "L3"}
        else "L0"
    )
    attempt_value = raw.get("attempt")
    attempt = (
        attempt_value
        if isinstance(attempt_value, int)
        and not isinstance(attempt_value, bool)
        and 1 <= attempt_value <= 100
        else 1
    )
    exit_value = raw.get("exit_code")
    exit_code = (
        exit_value
        if isinstance(exit_value, int) and not isinstance(exit_value, bool)
        else None
    )
    strict_evidence_paths = _strict_evidence_paths(raw.get("evidence_paths"))
    evidence_paths = strict_evidence_paths or []
    result_id = (
        "C13-"
        + _canonical_digest(
            [case_id, contract_id, vector_id, side, level, attempt]
        )[:24]
    )
    result: AdapterResult = {
        "schema_version": "1.0",
        "result_id": result_id,
        "adapter_id": _ADAPTER_ID,
        "route_kind": (
            _safe_string(raw.get("route_kind"))
            or (
                _safe_string(context.get("route_kind"))
                if context is not None
                else None
            )
            or "single"
        ),
        "case_id": case_id,
        "contract_id": contract_id,
        "vector_id": vector_id,
        "side": side,
        "level": level,
        "attempt": attempt,
        "verdict": "blocked",
        "failure_class": None,
        "reason_code": "hypium_result_incomplete",
        "command": command,
        "cwd": cwd,
        "exit_code": exit_code,
        "started_at": _safe_string(raw.get("started_at")),
        "finished_at": _safe_string(raw.get("finished_at")),
        "stdout_path": _safe_string(raw.get("stdout_path")),
        "stderr_path": _safe_string(raw.get("stderr_path")),
        "xml_path": _safe_string(raw.get("xml_path")),
        "attachments": [],
        "evidence_paths": evidence_paths,
        "source_revision": _safe_string(raw.get("source_revision")) or "UNKNOWN",
        "environment_fingerprint": (
            _safe_string(raw.get("environment_fingerprint")) or "unknown"
        ),
        "expected": (
            _safe_string(raw.get("expected")) or "com.uitestScene.acts"
        ),
        "observed": (
            _safe_string(raw.get("observed")) or "No UI observation supplied"
        ),
        "evidence_refs": (
            _capability_evidence_ids(
                _mapping(context.get("capability")) or {}
            )
            if context is not None
            else []
        ),
        "device_id_masked": None,
        "retry_count": 0,
    }
    errors: list[str] = []
    if not _ID_RE.fullmatch(str(raw.get("case_id") or "")):
        errors.append("case_id")
    if not _ID_RE.fullmatch(str(raw.get("contract_id") or "")):
        errors.append("contract_id")
    if not _ID_RE.fullmatch(str(raw.get("vector_id") or "")):
        errors.append("vector_id")
    if not (
        isinstance(raw.get("side"), str)
        and raw.get("side") in {"js", "native", "single"}
    ):
        errors.append("side")
    if not (
        isinstance(raw.get("level"), str)
        and raw.get("level") in {"L0", "L1", "L2", "L3"}
    ):
        errors.append("level")
    if (
        not isinstance(raw.get("attempt"), int)
        or isinstance(raw.get("attempt"), bool)
        or not 1 <= int(raw.get("attempt")) <= 100
    ):
        errors.append("attempt")
    if (
        not isinstance(raw.get("exit_code"), int)
        or isinstance(raw.get("exit_code"), bool)
    ):
        errors.append("exit_code")
    if strict_evidence_paths is None:
        errors.append("evidence_paths")
    if case is None:
        errors.append("execution_context.case")
    return result, errors


def _source_binding_reason(
    raw: Mapping[str, Any],
    context: Mapping[str, Any],
) -> str | None:
    actual = _actual_source_hashes(context)
    bindings = _mapping(raw.get("source_bindings"))
    if actual is None or bindings is None:
        return "hypium_source_binding_missing_or_stale"
    for key in _SOURCE_BINDINGS:
        binding = _mapping(bindings.get(key))
        expected = binding.get("expected") if binding is not None else None
        observed = binding.get("observed") if binding is not None else None
        if (
            not _valid_sha256(expected)
            or not _valid_sha256(observed)
            or expected != actual[key]
            or observed != actual[key]
        ):
            return "hypium_source_binding_mismatch"
    capability = _mapping(context.get("capability"))
    if capability is None:
        return "hypium_capability_missing"
    sample = _golden_sample(capability)
    driver_records = [
        record
        for record in _records_for_path(capability, _XDEVICE_DRIVER_REL)
        if record.get("kind") == "xdevice_driver"
    ]
    if sample is None or len(driver_records) != 1:
        return "hypium_source_sample_or_driver_missing"
    sample_binding = _mapping(bindings.get("golden_sample"))
    driver_binding = _mapping(bindings.get("xdevice_driver"))
    if (
        sample_binding is None
        or driver_binding is None
        or sample_binding.get("expected") != sample.get("sha256")
        or sample_binding.get("observed") != sample.get("sha256")
        or driver_binding.get("expected")
        != driver_records[0].get("sha256")
        or driver_binding.get("observed")
        != driver_records[0].get("sha256")
    ):
        return "hypium_source_sample_or_driver_mismatch"
    identity = _mapping(bindings.get("repository_identity"))
    current_identity = _safe_string(context.get("current_repository_head"))
    if (
        identity is None
        or current_identity is None
        or not (
            current_identity == _UNKNOWN_REVISION
            or _GIT_REVISION_RE.fullmatch(current_identity) is not None
        )
        or identity.get("expected") != current_identity
        or identity.get("observed") != current_identity
        or raw.get("source_revision") != current_identity
    ):
        return "hypium_repository_identity_mismatch"
    repository = _mapping(context.get("repository"))
    section = (
        _repository_section(repository)
        if repository is not None
        else None
    )
    if section is None:
        return "hypium_repository_identity_missing"
    for key in (
        "git_head",
        "branch",
        "dirty",
        "status_digest",
        "git_available",
        "git_stable",
    ):
        if (
            repository is not None
            and key in repository
            and repository.get(key) != section.get(key)
        ):
            return "hypium_repository_identity_mismatch"
    git_head = section.get("git_head")
    status_digest = section.get("status_digest")
    current_status = context.get("current_repository_status_digest")
    if current_identity == _UNKNOWN_REVISION:
        root = _repository_root(repository) if repository is not None else None
        if (
            root is None
            or not _bounded_reference_identity_valid(root, current_identity)
            or git_head is not None
            or section.get("git_available") is not False
            or section.get("git_stable") is not True
            or section.get("dirty") is not False
            or status_digest != current_status
            or not _valid_sha256(status_digest)
        ):
            return "hypium_unknown_reference_identity_conflict"
    elif (
        git_head != current_identity
        or section.get("git_available") is not True
        or section.get("git_stable") is not True
        or status_digest != current_status
        or not _valid_sha256(status_digest)
    ):
        return "hypium_repository_identity_mismatch"
    return None


def _artifact_binding_reason(
    raw: Mapping[str, Any],
    execution: Mapping[str, Any],
    run_root: Path,
    run_id: str,
) -> str | None:
    raw_bindings = execution.get("artifact_bindings")
    if not isinstance(raw_bindings, list):
        return "hypium_artifact_bindings_missing"
    evidence_paths = _strict_evidence_paths(raw.get("evidence_paths"))
    if evidence_paths is None:
        return "hypium_evidence_paths_invalid"
    by_role: dict[str, Mapping[str, Any]] = {}
    for raw_binding in raw_bindings:
        binding = _mapping(raw_binding)
        if binding is None:
            return "hypium_artifact_binding_malformed"
        role = binding.get("role")
        if not isinstance(role, str) or role in by_role:
            return "hypium_artifact_binding_role_invalid"
        by_role[role] = binding
    if any(role not in by_role for role in _REQUIRED_ARTIFACT_ROLES):
        return "hypium_required_artifact_binding_missing"
    expected_paths = {
        "stdout": raw.get("stdout_path"),
        "stderr": raw.get("stderr_path"),
        "task_log": raw.get("task_log_path"),
        "result_xml": raw.get("xml_path"),
        "stage_manifest": execution.get("stage_manifest_path"),
        "build_receipt": execution.get("build_receipt_path"),
        "build_manifest": execution.get("build_manifest_path"),
        "hap_manifest": execution.get("hap_manifest_path"),
        "dump_layout": execution.get("dump_layout_path"),
        "capture_manifest": execution.get("capture_manifest_path"),
    }
    canonical_paths = {
        "stdout": _STDOUT_REL,
        "stderr": _STDERR_REL,
        "task_log": _task_log_rel(run_id),
        "result_xml": _report_rel(run_id),
        "stage_manifest": _STAGE_MANIFEST_REL,
        "build_receipt": _BUILD_RECEIPT_REL,
        "build_manifest": _BUILD_MANIFEST_REL,
        "hap_manifest": _HAP_MANIFEST_REL,
        "dump_layout": _DUMP_LAYOUT_REL,
        "capture_manifest": _CAPTURE_MANIFEST_REL,
    }
    for role in _REQUIRED_ARTIFACT_ROLES:
        binding = by_role[role]
        resolved = _safe_run_artifact(run_root, binding.get("path"))
        if resolved is None:
            return "hypium_artifact_path_invalid"
        relative, path = resolved
        if (
            binding.get("sha256") != _sha256_file(path)
            or binding.get("run_id") != run_id
            or binding.get("path") != expected_paths[role]
            or binding.get("path") != canonical_paths[role]
        ):
            return "hypium_artifact_binding_stale"
        if (
            relative != canonical_paths[role]
            or relative not in evidence_paths
        ):
            return "hypium_artifact_not_in_evidence_paths"
    return None


def _parse_xdevice_timestamp(
    value: object,
    naive_timestamp_offset: str,
) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    if _XDEVICE_TIMESTAMP_RE.fullmatch(value) is None:
        return None
    if not _valid_naive_timestamp_offset(naive_timestamp_offset):
        return None
    normalized = value.replace(" ", "T", 1)
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return parsed.replace(
            tzinfo=_naive_timestamp_timezone(naive_timestamp_offset)
        )
    return parsed


def _junit_reason(
    path: Path | None,
    device_sn: str,
    run_started: datetime,
    run_finished: datetime,
    naive_timestamp_offset: str,
) -> str | None:
    if path is None:
        return "hypium_xdevice_result_missing"
    try:
        data = path.read_bytes()
    except OSError:
        return "hypium_xdevice_result_unreadable"
    upper = data.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        return "hypium_xdevice_result_unsafe_xml"
    try:
        root = DefusedET.fromstring(data)
    except (DefusedXmlException, ParseError, LookupError, ValueError, OSError):
        return "hypium_xdevice_result_malformed"
    if root.tag != "testsuites":
        return "hypium_xdevice_result_root_invalid"
    if len(root) != 1 or root[0].tag != "testsuite":
        return "hypium_xdevice_result_case_count_invalid"
    suite = root[0]
    if len(suite) != 1 or suite[0].tag != "testcase":
        return "hypium_xdevice_result_case_count_invalid"
    case = suite[0]
    if len(case) != 0:
        return "hypium_xdevice_result_case_count_invalid"

    def count(item: Any, name: str, *, required: bool) -> int | None:
        if name not in item.attrib:
            return None if required else 0
        value = item.attrib[name]
        if (
            not isinstance(value, str)
            or len(value) > _MAX_XML_OUTCOME_COUNTER_DIGITS
            or re.fullmatch(r"\d+", value) is None
        ):
            return None
        try:
            return int(value)
        except ValueError:
            return None

    def counts(item: Any) -> dict[str, int] | None:
        result: dict[str, int] = {}
        for name in ("tests", "failures", "errors", "disabled"):
            value = count(item, name, required=True)
            if value is None:
                return None
            result[name] = value
        for name in ("skipped", "ignored", "unavailable"):
            value = count(item, name, required=False)
            if value is None:
                return None
            result[name] = value
        return result

    root_counts = counts(root)
    suite_counts = counts(suite)
    if root_counts is None or suite_counts is None:
        return "hypium_xdevice_result_summary_invalid"
    if (
        root_counts["tests"] != 1
        or suite_counts["tests"] != 1
        or root_counts != suite_counts
        or any(
            root_counts[key] != 0 or suite_counts[key] != 0
            for key in (
                "failures",
                "errors",
                "skipped",
                "disabled",
                "ignored",
                "unavailable",
            )
        )
    ):
        return "hypium_xdevice_result_summary_not_success"
    for item in (root, suite):
        for name in ("failure", "error"):
            value = count(item, name, required=False)
            if value is None:
                return "hypium_xdevice_result_summary_invalid"
            if value != 0:
                return "hypium_xdevice_result_summary_not_success"
    if (
        case.attrib.get("classname") != _DESCRIBE
        or case.attrib.get("name") != _IT
    ):
        return "hypium_xdevice_result_case_mismatch"
    if (
        case.attrib.get("status") != "run"
        or case.attrib.get("result") != "completed"
    ):
        return "hypium_xdevice_result_outcome_not_completed"
    for name in (
        "failures",
        "errors",
        "failure",
        "error",
        "skipped",
        "disabled",
        "ignored",
        "unavailable",
    ):
        if name in case.attrib:
            value = count(case, name, required=True)
            if value is None or value != 0:
                return "hypium_xdevice_result_excluded_case"
    if root.attrib.get("test_type") != _DRIVER_TYPE:
        return "hypium_xdevice_result_test_type_mismatch"
    try:
        devices_text = root.attrib["devices"].strip()
        if (
            devices_text.startswith("<![CDATA[")
            or devices_text.endswith("]]>")
        ):
            if not (
                devices_text.startswith("<![CDATA[")
                and devices_text.endswith("]]>")
            ):
                raise ValueError("incomplete escaped CDATA wrapper")
            devices_text = (
                devices_text[len("<![CDATA[") : -len("]]>")]
            )
        devices = json.loads(devices_text)
    except (
        KeyError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
        RecursionError,
    ):
        return "hypium_xdevice_result_devices_invalid"
    if (
        not isinstance(devices, list)
        or not any(
            isinstance(item, Mapping) and item.get("sn") == device_sn
            for item in devices
        )
    ):
        return "hypium_xdevice_result_device_mismatch"
    timestamp_values = (
        root.attrib.get("starttime"),
        root.attrib.get("endtime"),
        root.attrib.get("timestamp"),
        suite.attrib.get("timestamp"),
        case.attrib.get("timestamp"),
    )
    timestamps = tuple(
        _parse_xdevice_timestamp(value, naive_timestamp_offset)
        for value in timestamp_values
    )
    if any(value is None for value in timestamps):
        return "hypium_xdevice_result_timestamp_missing"
    root_started = timestamps[0]
    root_finished = timestamps[1]
    if (
        root_started is None
        or root_finished is None
        or root_started >= root_finished
    ):
        return "hypium_xdevice_result_interval_invalid"
    if any(
        value < run_started or value > run_finished
        for value in timestamps
        if value is not None
    ):
        return "hypium_xdevice_result_stale_timestamp"
    return None


def _dump_layout_reason(
    raw: Mapping[str, Any],
    execution: Mapping[str, Any],
    run_root: Path,
    run_id: str,
    device_id: str,
    started: datetime,
    finished: datetime,
    naive_timestamp_offset: str,
) -> str | None:
    ui = _mapping(raw.get("ui_evidence"))
    if ui is None:
        return "hypium_ui_evidence_missing"
    raw_path = _safe_string(raw.get("dump_layout_path"))
    execution_path = _safe_string(execution.get("dump_layout_path"))
    ui_path = _safe_string(ui.get("dump_layout_path"))
    capture_path_value = _safe_string(ui.get("capture_manifest_path"))
    if (
        raw_path not in {None, _DUMP_LAYOUT_REL}
        or execution_path != _DUMP_LAYOUT_REL
        or ui_path != _DUMP_LAYOUT_REL
        or capture_path_value != _CAPTURE_MANIFEST_REL
        or execution.get("capture_manifest_path")
        != _CAPTURE_MANIFEST_REL
    ):
        return "hypium_dump_layout_path_invalid"
    resolved = _safe_run_file(run_root, _DUMP_LAYOUT_REL)
    capture_path = _safe_run_file(run_root, _CAPTURE_MANIFEST_REL)
    task_log = _safe_run_file(run_root, _task_log_rel(run_id))
    if resolved is None or capture_path is None or task_log is None:
        return "hypium_dump_layout_missing"
    try:
        payload = json.loads(
            resolved.read_text(encoding="utf-8"),
            parse_int=_parse_bounded_json_integer,
        )
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return "hypium_dump_layout_malformed"
    if not isinstance(payload, Mapping):
        return "hypium_dump_layout_type_invalid"
    if (
        "attributes" not in payload
        or "children" not in payload
        or any(
            key in payload
            for key in (
                "completed",
                "run_id",
                "device_id_masked",
                "bundle_name",
                "module_name",
                "case_node",
            )
        )
    ):
        return "hypium_dump_layout_shape_invalid"

    def valid_node(value: object) -> bool:
        if not isinstance(value, Mapping):
            return False
        attributes = _mapping(value.get("attributes"))
        children = value.get("children")
        return (
            attributes is not None
            and isinstance(children, list)
            and all(valid_node(child) for child in children)
        )

    try:
        payload_valid = valid_node(payload)
    except RecursionError:
        return "hypium_dump_layout_malformed"
    attributes = _mapping(payload.get("attributes"))
    children = payload.get("children")
    if (
        not payload_valid
        or attributes is None
        or not isinstance(children, list)
        or not children
        or not any(
            isinstance(child, Mapping)
            and _mapping(child.get("attributes")) is not None
            and (_mapping(child.get("attributes")) or {}).get("bundleName")
            == "com.uitestScene.acts"
            for child in children
        )
    ):
        return "hypium_dump_layout_observation_missing"

    capture = _json_file_mapping(capture_path)
    if capture is None:
        return "hypium_capture_manifest_malformed"
    query = _mapping(capture.get("query"))
    observation = _mapping(capture.get("observation"))
    assertion = _mapping(capture.get("assertion"))
    captured_at = _parse_rfc3339(capture.get("captured_at"))
    if (
        capture.get("schema_version") != "1.0"
        or capture.get("manifest_kind") != "uitest_dump_layout_capture"
        or capture.get("tool") != "uitest dumpLayout"
        or capture.get("run_id") != run_id
        or capture.get("device_id_masked") != device_id
        or capture.get("naive_timestamp_offset")
        != naive_timestamp_offset
        or capture.get("bundle_name") != _BUNDLE_NAME
        or capture.get("module_name") != _MODULE_NAME
        or capture.get("case_node") != _CASE_NODE
        or capture.get("task_log_path") != _task_log_rel(run_id)
        or capture.get("task_log_sha256") != _sha256_file(task_log)
        or capture.get("raw_path") != _DUMP_LAYOUT_REL
        or capture.get("raw_sha256") != _sha256_file(resolved)
        or query is None
        or query.get("operation") != "findWindow"
        or query.get("bundle_name") != "com.uitestScene.acts"
        or observation is None
        or observation.get("bundle_name") != "com.uitestScene.acts"
        or assertion is None
        or assertion.get("expected") != "com.uitestScene.acts"
        or assertion.get("actual") != "com.uitestScene.acts"
        or assertion.get("passed") is not True
        or captured_at is None
        or not started <= captured_at <= finished
    ):
        return "hypium_ui_assertion_invalid"
    attachments = raw.get("attachments")
    if not isinstance(attachments, list):
        return "hypium_attachments_missing"
    expected_attachments = {
        "dump_layout": (resolved, _DUMP_LAYOUT_REL),
        "capture_manifest": (capture_path, _CAPTURE_MANIFEST_REL),
    }
    for role, (path, relative) in expected_attachments.items():
        matching = [
            item
            for item in attachments
            if isinstance(item, Mapping) and item.get("role") == role
        ]
        if len(matching) != 1:
            return "hypium_dump_layout_attachment_missing"
        attachment = matching[0]
        if (
            attachment.get("path") != relative
            or attachment.get("sha256") != _sha256_file(path)
            or attachment.get("run_id") != run_id
            or attachment.get("device_id_masked") != device_id
        ):
            return "hypium_dump_layout_attachment_stale"
    return None


def _pass_failure(
    raw: Mapping[str, Any],
    context: Mapping[str, Any],
) -> str | None:
    if not _plan_context_valid(context):
        return "hypium_plan_context_stale"
    route_kind = _safe_string(raw.get("route_kind")) or _safe_string(
        context.get("route_kind")
    )
    attempt = raw.get("attempt")
    if (
        raw.get("case_id") != "TC_C13_HYPIUM_UI_WINDOW_BUNDLE"
        or raw.get("side") != "native"
        or raw.get("level") != "L3"
        or not isinstance(attempt, int)
        or isinstance(attempt, bool)
        or not 1 <= attempt <= 100
        or route_kind != "single"
        or raw.get("exit_code") != 0
    ):
        return "hypium_result_coordinates_invalid"
    case = _mapping(context.get("case"))
    repository = _mapping(context.get("repository"))
    capability = _mapping(context.get("capability"))
    route = _mapping(context.get("route"))
    route_decision = _mapping(context.get("route_decision"))
    if any(
        item is None
        for item in (
            case,
            repository,
            capability,
            route,
            route_decision,
        )
    ):
        return "hypium_execution_context_missing"
    assert case is not None
    assert repository is not None
    assert capability is not None
    assert route is not None
    assert route_decision is not None
    test_data = _mapping(case.get("test_data"))
    approved = (
        _mapping(test_data.get("approved_inputs"))
        if test_data is not None
        else None
    )
    run = _mapping(approved.get("run")) if approved is not None else None
    if (
        test_data is None
        or approved is None
        or run is None
        or not _routing_valid(case)
        or not _route_valid(route)
        or case.get("id") != raw.get("case_id")
        or test_data.get("node_id") != _CASE_NODE
        or test_data.get("source_file") != _SOURCE_REL
        or test_data.get("bundle_name") != _BUNDLE_NAME
        or test_data.get("module_name") != _MODULE_NAME
        or test_data.get("hypium_version") != _HYPIUM_VERSION
    ):
        return "hypium_case_route_or_source_mismatch"
    if approved is None or _run_inputs(
        context,
        approved,
        verify_tree_digest=True,
    ) is None:
        return "hypium_run_authorization_missing"
    run_root = _resolved_directory(run.get("run_root")) if run is not None else None
    run_id = _safe_string(run.get("run_id"))
    device = _mapping(run.get("device"))
    hdc = _mapping(run.get("hdc_transport"))
    backend = _mapping(run.get("result_backend"))
    if (
        run_root is None
        or run_id is None
        or device is None
        or hdc is None
        or backend is None
        or run.get("authorized") is not True
        or device.get("authorized") is not True
        or not _safe_string(device.get("sn"))
        or not _safe_string(device.get("id_masked"))
        or hdc.get("available") is not True
        or hdc.get("kind") != "tcp"
        or not _valid_hdc_target(hdc.get("target"))
        or backend.get("available") is not True
        or backend.get("kind") != "xdevice_result_xml"
        or backend.get("report_root") != _report_root_rel(run_id or "")
        or backend.get("report_path") != _report_rel(run_id or "")
    ):
        return "hypium_run_authorization_missing"
    approved_build = _mapping(approved.get("build"))
    source_root = (
        _resolved_directory(approved_build.get("source_root"))
        if approved_build is not None
        else None
    )
    actual_source_tree = (
        _canonical_tree_digest(source_root)
        if source_root is not None
        else None
    )
    if (
        approved_build is None
        or source_root is None
        or actual_source_tree is None
        or actual_source_tree
        != (
            approved_build.get("source_tree_sha256"),
            approved_build.get("source_file_count"),
        )
    ):
        return "hypium_source_tree_identity_stale"
    staged_source = _lexically_contained_path(
        run_root,
        _STAGED_SOURCE_REL,
        directory=True,
    )
    actual_staged_tree = (
        _canonical_tree_digest(
            staged_source,
            exclude_top_level_out=True,
        )
        if staged_source is not None
        else None
    )
    if (
        staged_source is None
        or actual_staged_tree
        != (
            approved_build.get("source_tree_sha256"),
            approved_build.get("source_file_count"),
        )
    ):
        return "hypium_staged_source_tree_identity_stale"
    device_id = str(device.get("id_masked"))
    device_sn = str(device.get("sn"))
    execution = _mapping(raw.get("execution_evidence"))
    ui = _mapping(raw.get("ui_evidence"))
    if execution is None:
        return "hypium_execution_evidence_missing"
    if ui is None:
        return "hypium_ui_evidence_missing"
    output_root = _resolved_directory(run.get("output_root"))
    if (
        output_root is None
        or execution.get("stage_manifest_path") != _STAGE_MANIFEST_REL
        or execution.get("stage_manifest_sha256")
        != run.get("stage_manifest_sha256")
        or execution.get("build_receipt_path") != _BUILD_RECEIPT_REL
        or execution.get("build_receipt_sha256")
        != run.get("build_receipt_sha256")
        or execution.get("build_manifest_path") != _BUILD_MANIFEST_REL
        or execution.get("build_manifest_sha256")
        != run.get("build_manifest_sha256")
        or execution.get("hap_manifest_path") != _HAP_MANIFEST_REL
        or execution.get("hap_manifest_sha256")
        != run.get("hap_manifest_sha256")
        or execution.get("output_root") != str(output_root)
    ):
        return "hypium_build_receipt_binding_invalid"
    coordinate_checks = (
        execution.get("execution_kind") == "hypium_ui_automation",
        execution.get("runner") == _RUNNER,
        execution.get("test_ability") == _TEST_ABILITY,
        execution.get("test_runner") == _TEST_RUNNER,
        execution.get("case_node") == _CASE_NODE,
        execution.get("case_filter") == f"class:{_CASE_NODE}",
        execution.get("bundle_name") == _BUNDLE_NAME,
        execution.get("module_name") == _MODULE_NAME,
        execution.get("hypium_version") == _HYPIUM_VERSION,
        execution.get("run_id") == run_id,
        execution.get("device_id_masked") == device_id,
        execution.get("hdc_transport") == "authorized",
        execution.get("async_state") == "completed",
        execution.get("completed") is True,
        ui.get("dump_layout_path") == _DUMP_LAYOUT_REL,
        ui.get("capture_manifest_path") == _CAPTURE_MANIFEST_REL,
    )
    if not all(coordinate_checks):
        return "hypium_l3_coordinates_or_async_state_invalid"
    canonical_execution_paths = {
        "stdout_path": _STDOUT_REL,
        "stderr_path": _STDERR_REL,
        "task_log_path": _task_log_rel(run_id),
        "xml_path": _report_rel(run_id),
        "dump_layout_path": _DUMP_LAYOUT_REL,
        "capture_manifest_path": _CAPTURE_MANIFEST_REL,
    }
    if any(
        raw.get(field) != canonical
        or execution.get(field) != canonical
        for field, canonical in canonical_execution_paths.items()
    ):
        return "hypium_execution_evidence_path_invalid"
    execution_route = _mapping(execution.get("route"))
    if execution_route is None or execution_route != route:
        return "hypium_execution_route_invalid"
    classification = _mapping(raw.get("adapter_classification"))
    if (
        classification is None
        or set(classification)
        != {"kind", "failure_class", "reason_code"}
        or classification.get("kind") != "hypium_ui_passed"
        or classification.get("failure_class") is not None
        or classification.get("reason_code") is not None
    ):
        return "hypium_classification_invalid"
    if (
        ("verdict" in raw and raw.get("verdict") != "passed")
        or (
            "failure_class" in raw
            and raw.get("failure_class") is not None
        )
        or (
            "reason_code" in raw
            and raw.get("reason_code") is not None
        )
    ):
        return "hypium_top_level_classification_invalid"
    expected_argv = [
        "python",
        "-m",
        "xdevice",
        "run",
        "acts",
        "-l",
        "ActsUiTest",
        "-ta",
        f"class:{_CASE_NODE}",
        "-sn",
        device_sn,
        "-rp",
        run_id,
    ]
    argv = _exact_string_list(raw.get("argv"))
    execution_argv = _exact_string_list(execution.get("argv"))
    if (
        argv != expected_argv
        or execution_argv != expected_argv
        or raw.get("cwd") != str(run_root)
        or execution.get("cwd") != str(run_root)
        or raw.get("report_root") != _report_root_rel(run_id)
        or execution.get("report_root") != _report_root_rel(run_id)
    ):
        return "hypium_execution_argv_invalid"
    execution_backend = _mapping(execution.get("result_backend"))
    approved_offset = backend.get("naive_timestamp_offset")
    execution_offset = (
        execution_backend.get("naive_timestamp_offset")
        if execution_backend is not None
        else None
    )
    if (
        execution_backend is None
        or not _valid_naive_timestamp_offset(approved_offset)
        or not _valid_naive_timestamp_offset(execution_offset)
        or execution_offset != approved_offset
        or execution_backend.get("kind") != "xdevice_result_xml"
        or execution_backend.get("report_root") != _report_root_rel(run_id)
        or execution_backend.get("report_path") != _report_rel(run_id)
        or execution_backend.get("available") is not True
    ):
        return "hypium_result_backend_mismatch"
    started = _parse_rfc3339(raw.get("started_at"))
    finished = _parse_rfc3339(raw.get("finished_at"))
    if started is None or finished is None or finished <= started:
        return "hypium_timestamp_invalid"
    environment = _safe_string(raw.get("environment_fingerprint"))
    if (
        not _valid_sha256(environment)
        or execution.get("environment_fingerprint") != environment
    ):
        return "hypium_environment_fingerprint_invalid"
    source_failure = _source_binding_reason(raw, context)
    if source_failure is not None:
        return source_failure
    artifact_failure = _artifact_binding_reason(
        raw,
        execution,
        run_root,
        run_id,
    )
    if artifact_failure is not None:
        return artifact_failure
    haps = execution.get("hap_artifacts")
    if (
        not _hap_records_valid(
            haps,
            run_root,
            run_id=run_id,
            output_root=output_root,
        )
        or haps != run.get("hap_artifacts")
        or haps != approved_build.get("hap_artifacts")
    ):
        return "hypium_hap_artifact_binding_invalid"
    xml_path = _safe_run_file(run_root, raw.get("xml_path"))
    if (
        raw.get("xml_path") != _report_rel(run_id)
        or execution.get("xml_path") != _report_rel(run_id)
        or xml_path is None
    ):
        return "hypium_xdevice_result_path_invalid"
    result_xml_failure = _junit_reason(
        xml_path,
        device_sn,
        started,
        finished,
        str(approved_offset),
    )
    if result_xml_failure is not None:
        return result_xml_failure
    dump_failure = _dump_layout_reason(
        raw,
        execution,
        run_root,
        run_id,
        device_id,
        started,
        finished,
        str(approved_offset),
    )
    if dump_failure is not None:
        return dump_failure
    if (
        execution.get("product_name")
        != (_mapping(approved.get("product_sdk")) or {}).get("product_name")
        or execution.get("source_revision") != raw.get("source_revision")
        or raw.get("expected") != "com.uitestScene.acts"
        or raw.get("observed") != "com.uitestScene.acts"
    ):
        return "hypium_product_source_or_observation_mismatch"
    return None


def _normalize_result_value(raw: Mapping[str, Any]) -> AdapterResult:
    result, coordinate_errors = _result_base(raw)
    if coordinate_errors:
        return _result_with_verdict(
            result,
            verdict="blocked",
            reason_code="hypium_result_coordinates_malformed",
            observed=(
                "Malformed result fields: "
                + ", ".join(coordinate_errors)
            ),
        )
    context = _mapping(raw.get("execution_context"))
    if context is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            reason_code="hypium_execution_context_missing",
            observed="A current execution context is required.",
        )
    execution = _mapping(raw.get("execution_evidence"))
    result["device_id_masked"] = (
        _safe_string(execution.get("device_id_masked"))
        if execution is not None
        else None
    )
    if execution is None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            reason_code="hypium_execution_evidence_missing",
            observed="Raw Hypium execution evidence is missing.",
        )
    if _mapping(raw.get("ui_evidence")) is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            reason_code="hypium_ui_evidence_missing",
            observed="Current dumpLayout-backed UI evidence is missing.",
        )
    pass_failure = _pass_failure(raw, context)
    if pass_failure is not None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            reason_code=pass_failure,
            observed=(
                "Hypium UI pass requires exact current case, device, HAP, "
                "source, JUnit, async, and dumpLayout evidence."
            ),
        )
    attachments = raw.get("attachments")
    if isinstance(attachments, list):
        result["attachments"] = copy.deepcopy(attachments)
    return _result_with_verdict(
        result,
        verdict="passed",
        reason_code=None,
        observed=_safe_string(raw.get("observed")) or "unknown",
    )


class HypiumAdapter:
    """No-argument stateless OpenHarmony standard Hypium UI adapter."""

    __slots__ = ()

    @staticmethod
    def match(
        case: JsonObject,
        repository: JsonObject,
    ) -> AdapterMatch:
        case_map = _mapping(case)
        repository_map = _mapping(repository)
        rule = ADAPTER_RULES_BY_ID[_ADAPTER_ID]
        confidence = 0.0
        if case_map is not None:
            try:
                confidence = confidence_for(case_map, rule)
            except (TypeError, ValueError):
                confidence = 0.0
        matched = case_map is not None and _routing_valid(case_map)
        reason_codes: list[str] = []
        evidence_refs: list[str] = []
        if case_map is None:
            reason_codes.append("case_missing")
        elif not matched:
            reason_codes.append("hypium_ui_routing_mismatch")
        if repository_map is None:
            matched = False
            reason_codes.append("repository_probe_missing")
        else:
            capability = _selected_capability(repository_map)
            if capability is None:
                matched = False
                reason_codes.append("hypium_capability_missing_or_duplicate")
            else:
                evidence_refs = _evidence_ids(capability.get("evidence_refs"))
                sample = _golden_sample(capability)
                if (
                    not _capability_ready(capability)
                    or sample is None
                    or case_map is None
                    or not _case_matches_sample(case_map, sample)
                ):
                    matched = False
                    reason_codes.append("hypium_discovery_not_ready")
                elif matched:
                    reason_codes.append("hypium_discovery_ready")
        return {
            "schema_version": "1.0",
            "adapter_id": _ADAPTER_ID,
            "matched": matched,
            "confidence": confidence,
            "reason_codes": _unique_strings(reason_codes),
            "evidence_refs": evidence_refs,
            "required_probe_sections": [
                "capabilities",
                "golden_samples",
                "execution_entries",
                "runtime_evidence",
                "device_evidence",
            ],
        }

    @staticmethod
    def probe(repository: JsonObject) -> AdapterCapability:
        repository_map = _mapping(repository)
        if repository_map is None:
            return {}
        capability = _selected_capability(repository_map)
        if capability is None:
            return {}
        return copy.deepcopy(dict(capability))

    @staticmethod
    def required_inputs(case: JsonObject) -> list[RequiredInput]:
        return [
            _required_input(
                "hypium_product_sdk",
                "/test_data/approved_inputs/product_sdk",
                "An approved product and SDK fingerprint are required.",
            ),
            _required_input(
                "hypium_signing_permission_config",
                "/test_data/approved_inputs/signing_permission",
                "Approved signing and permission evidence is required.",
            ),
            _required_input(
                "hypium_build_artifacts",
                "/test_data/approved_inputs/build/hap_artifacts",
                "Current ActsUiTest, Scene, and Entry HAP bytes are required.",
            ),
            _required_input(
                "hypium_device",
                "/test_data/approved_inputs/run/device",
                "An explicitly authorized target device is required.",
            ),
            _required_input(
                "hypium_hdc_transport",
                "/test_data/approved_inputs/run/hdc_transport",
                "An authorized hdc transport is required.",
            ),
            _required_input(
                "hypium_result_backend",
                "/test_data/approved_inputs/run/result_backend",
                "A current xDevice backend and "
                "reports/<run-id>/result/entry_test.xml are required.",
            ),
        ]

    @staticmethod
    def implementation_rules() -> ImplementationRules:
        return {
            "schema_version": "1.0",
            "adapter_id": _ADAPTER_ID,
            "target_roots": [
                "test/xts/acts/testfwk/uitest",
                "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers",
            ],
            "allowed_extensions": [".ets", ".ts", ".json", ".json5", ".gn"],
            "template_ids": ["openharmony_hypium_ui_hdc_case"],
            "fixture_ids": ["uitestUiWindowTest#testApi9_UiWindow_getBundleName"],
            "config_files": [
                _DEPENDENCY_REL,
                _BUILD_REL,
                _TEST_JSON_REL,
                _MODULE_REL,
            ],
            "required_capabilities": list(_CAPABILITY_SECTIONS),
            "golden_sample_patterns": [
                _SOURCE_REL,
                _CASE_NODE,
                _DRIVER_TYPE,
                _TEST_RUNNER,
            ],
            "forbidden_actions": [
                "Do not build a HAP during discovery, matching, or planning.",
                "Do not invoke hdc, install a package, or connect to a device during planning.",
                "Do not perform UI actions, screenshots, or CV610 execution as a substitute for L3 result evidence.",
                "Do not generate a placeholder device command when product, device, hdc, HAP, or result inputs are absent.",
                "Do not treat build success, console output, a screenshot, or a self-reported pass as UI completion.",
                "Do not modify the real OpenHarmony source or fabricate Git identity for a bounded reference copy.",
                "Do not generate C14, Pencil, or LVGL work.",
            ],
            "max_files_per_case": 12,
        }

    @staticmethod
    def verification_plan(case: JsonObject) -> list[VerificationStep]:
        context_map = _mapping(case)
        if context_map is None:
            return []
        return _verification_plan_value(context_map)

    @staticmethod
    def normalize_result(raw: JsonObject) -> AdapterResult:
        raw_map = _mapping(raw)
        try:
            return _normalize_result_value({} if raw_map is None else raw_map)
        except (RecursionError, ValueError):
            result, _ = _result_base({})
            return _result_with_verdict(
                result,
                verdict="blocked",
                reason_code="hypium_result_coordinates_malformed",
                observed="Recursive result coordinates are malformed.",
            )


__all__ = ["HypiumAdapter"]
