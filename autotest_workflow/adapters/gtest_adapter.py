"""Stateless GTest adapter with fail-closed Host and device planning."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path, PurePath
from typing import Any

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


_ADAPTER_ID = "gtest"
_EXPECTED_HOST_CASES = (
    "SmokeTest.FixtureRuns",
    "SmokeTest.StringContains",
)
_HOST_SOURCE_FILE = "cpp/examples/smoke_test.cpp"
_HOST_CMAKE_FILE = "cpp/CMakeLists.txt"
_HOST_TARGET = "fw_gtest_smoke"
_HOST_BUILD_OPTION = "FW_GTEST_BUILD_EXAMPLES=ON"
_CMAKE_FLAGS = "-DCMAKE_CXX_FLAGS=/utf-8"
_ALLOWED_HOST_TARGETS = frozenset({"host", "device"})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_REVISION_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_.:-]{2,128}$")
_RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
_XML_UNSAFE_MARKERS = (b"<!DOCTYPE", b"<!ENTITY")
_SOURCE_BINDING_KEYS = (
    "source_design_sha256",
    "source_test_cases_sha256",
    "source_probe_sha256",
    "source_route_sha256",
)
_REQUIRED_ARTIFACT_ROLES = frozenset(
    {"stdout", "stderr", "xml", "report", "binary"}
)
_CAPABILITY_SECTIONS = (
    "implementation_evidence",
    "golden_samples",
    "execution_entries",
    "runtime_evidence",
    "device_evidence",
    "evidence_refs",
)
_ALLOWED_PLAN_ENV = frozenset(
    {
        "CTEST_OUTPUT_ON_FAILURE",
        "GTEST_OUTPUT",
        "TEMP",
        "TMP",
        "TMPDIR",
    }
)


def _mapping(value: object) -> Mapping[str, Any] | None:
    return value if isinstance(value, Mapping) else None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _exact_string_list(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    if any(not isinstance(item, str) or not item.strip() for item in value):
        return None
    return list(value)


def _unique_strings(values: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(item for item in values if item))


def _safe_optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _scalar_member(
    value: object,
    choices: frozenset[object] | set[object],
) -> bool:
    if value is None:
        return None in choices
    return isinstance(value, (str, int, float, bool)) and value in choices


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _canonical_digest(value: object) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        default=repr,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _valid_identifier(value: object) -> bool:
    return isinstance(value, str) and _IDENTIFIER_RE.fullmatch(value) is not None


def _invalid_identifier(kind: str, value: object) -> str:
    return (
        f"INVALID_{kind.upper()}_"
        f"{_canonical_digest({'kind': kind, 'value': value})[:16]}"
    )


def _confidence_for_case(
    case: Mapping[str, Any] | None,
    rule: Any,
) -> float:
    if case is None:
        return 0.0
    try:
        return confidence_for(case, rule)
    except (TypeError, ValueError):
        return 0.0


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


def _capability_matches(repository: Mapping[str, Any]) -> list[Mapping[str, Any]]:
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


def _capability_is_ready(capability: Mapping[str, Any]) -> bool:
    metadata = ADAPTERS_BY_ID[_ADAPTER_ID]
    return (
        capability.get("adapter_version") == metadata.adapter_version
        and capability.get("support_status") == "ready"
        and capability.get("missing") == []
        and capability.get("conflicting") == []
    )


def _blockers(case: Mapping[str, Any]) -> list[str]:
    values = case.get("automation_blockers")
    if not isinstance(values, list):
        return []
    return [
        item.strip()
        for item in values
        if isinstance(item, str) and item.strip()
    ]


def _required_input(
    code: str,
    field: str,
    message: str,
) -> RequiredInput:
    return {
        "code": code,
        "field": field,
        "message": message,
        "blocking": True,
    }


def _evidence_ids(value: object) -> list[str]:
    records = value if isinstance(value, list) else [value]
    result: list[str] = []
    for record in records:
        item = _mapping(record)
        if item is None:
            continue
        evidence_id = item.get("evidence_id")
        if isinstance(evidence_id, str) and evidence_id:
            result.append(evidence_id)
        for nested_key in ("source_evidence_refs", "evidence_refs"):
            result.extend(_evidence_ids(item.get(nested_key)))
    return _unique_strings(result)


def _all_evidence_ids(value: object) -> set[str]:
    result: set[str] = set()
    if isinstance(value, Mapping):
        evidence_id = value.get("evidence_id")
        if isinstance(evidence_id, str) and evidence_id:
            result.add(evidence_id)
        for child in value.values():
            result.update(_all_evidence_ids(child))
    elif isinstance(value, list):
        for child in value:
            result.update(_all_evidence_ids(child))
    return result


def _capability_evidence_ids(capability: Mapping[str, Any]) -> list[str]:
    result: list[str] = []
    for key in _CAPABILITY_SECTIONS:
        result.extend(_evidence_ids(capability.get(key)))
    return _unique_strings(result)


def _safe_repository_file(root: Path, relative: object) -> Path | None:
    if not isinstance(relative, str) or not relative.strip():
        return None
    pure = PurePath(relative)
    if pure.is_absolute() or ".." in pure.parts:
        return None
    try:
        resolved_root = root.resolve(strict=True)
        candidate = (resolved_root / relative).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not candidate.is_relative_to(resolved_root) or not candidate.is_file():
        return None
    return candidate


def _repository_root(repository: Mapping[str, Any]) -> Path | None:
    section = _mapping(repository.get("repository"))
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


def _source_paths(repository: Mapping[str, Any]) -> tuple[Path, Path] | None:
    design_value = repository.get("source_design_path")
    test_cases_value = repository.get("source_test_cases_path")
    if not isinstance(design_value, str) or not design_value:
        return None
    if not isinstance(test_cases_value, str) or not test_cases_value:
        return None
    try:
        design_path = Path(design_value).resolve(strict=True)
        test_cases_path = Path(test_cases_value)
        if not test_cases_path.is_absolute():
            test_cases_path = design_path.parent / test_cases_path
        test_cases_path = test_cases_path.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not design_path.is_file() or not test_cases_path.is_file():
        return None
    return design_path, test_cases_path


def _source_hashes_valid(repository: Mapping[str, Any]) -> bool:
    paths = _source_paths(repository)
    if paths is None:
        return False
    design_path, test_cases_path = paths
    design_hash = repository.get("source_design_sha256")
    cases_hash = repository.get("source_test_cases_sha256")
    return (
        isinstance(design_hash, str)
        and _SHA256_RE.fullmatch(design_hash) is not None
        and design_hash == _sha256_file(design_path)
        and isinstance(cases_hash, str)
        and _SHA256_RE.fullmatch(cases_hash) is not None
        and cases_hash == _sha256_file(test_cases_path)
    )


def _actual_source_hashes(context: Mapping[str, Any]) -> dict[str, str] | None:
    repository = _mapping(context.get("repository"))
    if repository is None:
        return None
    paths = _source_paths(repository)
    route_value = context.get("route_decision_path")
    probe_value = context.get("probe_path")
    if paths is None or not isinstance(route_value, str):
        return None
    if not isinstance(probe_value, str):
        return None
    design_path, test_cases_path = paths
    try:
        route_path = Path(route_value).resolve(strict=True)
        probe_path = Path(probe_value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not route_path.is_file() or not probe_path.is_file():
        return None
    values = {
        "source_design_sha256": _sha256_file(design_path),
        "source_test_cases_sha256": _sha256_file(test_cases_path),
        "source_probe_sha256": _sha256_file(probe_path),
        "source_route_sha256": _sha256_file(route_path),
    }
    if any(value is None for value in values.values()):
        return None
    return {key: str(value) for key, value in values.items()}


def _json_file_mapping(path_value: object) -> Mapping[str, Any] | None:
    if not isinstance(path_value, str) or not path_value:
        return None
    try:
        path = Path(path_value).resolve(strict=True)
        if not path.is_file():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, Mapping) else None


def _all_capability_records(
    capability: Mapping[str, Any],
) -> list[Mapping[str, Any]]:
    records: list[Mapping[str, Any]] = []
    for key in _CAPABILITY_SECTIONS:
        values = capability.get(key)
        if isinstance(values, list):
            records.extend(item for item in values if isinstance(item, Mapping))
    return records


def _record_path_hashes_valid(
    root: Path,
    capability: Mapping[str, Any],
) -> bool:
    records = _all_capability_records(capability)
    checked = 0
    for record in records:
        relative = record.get("relative_path")
        record_hash = record.get("sha256")
        if relative is None and record_hash is None:
            continue
        if relative is None or record_hash is None:
            return False
        path = _safe_repository_file(root, relative)
        if path is None:
            return False
        if (
            not isinstance(record_hash, str)
            or _SHA256_RE.fullmatch(record_hash) is None
            or _sha256_file(path) != record_hash
        ):
            return False
        checked += 1
    return checked > 0


def _host_case_shape_valid(case: Mapping[str, Any]) -> bool:
    test_data = _mapping(case.get("test_data"))
    if test_data is None:
        return False
    expected = _exact_string_list(test_data.get("expected_cases"))
    if expected is None:
        return False
    if tuple(expected) != _EXPECTED_HOST_CASES:
        return False
    if test_data.get("source_file") != _HOST_SOURCE_FILE:
        return False
    cmake_source = test_data.get("cmake_source")
    if cmake_source is not None and cmake_source != "cpp":
        return False
    build_option = test_data.get("build_option")
    if build_option is not None and build_option != _HOST_BUILD_OPTION:
        return False
    return True


def _routing_valid(case: Mapping[str, Any]) -> bool:
    routing = _mapping(case.get("routing"))
    if routing is None:
        return False
    if routing.get("test_surface") != "native_api":
        return False
    target = routing.get("execution_target")
    if not isinstance(target, str) or target not in _ALLOWED_HOST_TARGETS:
        return False
    if routing.get("runtime") != "embedded_linux":
        return False
    if target == "host":
        return _host_case_shape_valid(case)
    return _device_target_binary(case) is not None


def _device_target_binary(case: Mapping[str, Any]) -> str | None:
    target_object = _mapping(case.get("target_object"))
    if target_object is None:
        return None
    if not _scalar_member(
        target_object.get("kind"),
        frozenset({"arm_gtest_binary", "gtest_binary"}),
    ):
        return None
    identifier = _safe_optional_string(target_object.get("identifier"))
    if identifier is None:
        return None
    if (
        "/" in identifier
        or "\\" in identifier
        or identifier in {".", ".."}
        or PurePath(identifier).name != identifier
        or PurePath(identifier).suffix.casefold()
        in {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp"}
    ):
        return None
    return identifier


def _selected_evidence_valid(
    repository: Mapping[str, Any],
    capability: Mapping[str, Any],
    case: Mapping[str, Any],
) -> bool:
    root = _repository_root(repository)
    routing = _mapping(case.get("routing"))
    test_data = _mapping(case.get("test_data"))
    if root is None or routing is None or test_data is None:
        return False

    target = routing.get("execution_target")
    samples = capability.get("golden_samples")
    implementation = capability.get("implementation_evidence")
    entries = capability.get("execution_entries")
    runtime = capability.get("runtime_evidence")
    devices = capability.get("device_evidence")
    if not all(
        isinstance(value, list)
        for value in (samples, implementation, entries, runtime, devices)
    ):
        return False
    if not runtime:
        return False
    if not _record_path_hashes_valid(root, capability):
        return False

    execution_matches = [
        item
        for item in entries
        if isinstance(item, Mapping)
        and item.get("framework") == "gtest"
        and item.get("execution_target") == target
        and item.get("executed") is False
        and _safe_repository_file(root, item.get("relative_path")) is not None
    ]
    if len(execution_matches) != 1:
        return False

    implementation_matches = [
        item
        for item in implementation
        if isinstance(item, Mapping)
        and str(item.get("relative_path", "")).endswith("CMakeLists.txt")
        and _safe_repository_file(root, item.get("relative_path")) is not None
    ]
    if len(implementation_matches) != 1:
        return False

    if target == "host":
        if not _host_case_shape_valid(case):
            return False
        expected = set(_EXPECTED_HOST_CASES)
        host_samples = [
            item
            for item in samples
            if isinstance(item, Mapping)
            and _scalar_member(
                item.get("framework"),
                frozenset({None, "gtest"}),
            )
            and item.get("execution_target") == "host"
        ]
        if (
            len(host_samples) != len(expected)
            or {item.get("node_id") for item in host_samples} != expected
        ):
            return False
        if any(
            item.get("relative_path") != _HOST_SOURCE_FILE
            or not isinstance(item.get("sha256"), str)
            or _SHA256_RE.fullmatch(str(item.get("sha256"))) is None
            or _sha256_file(root / _HOST_SOURCE_FILE) != item.get("sha256")
            for item in host_samples
        ):
            return False
        if not any(
            item.get("relative_path") == _HOST_CMAKE_FILE
            for item in implementation
            if isinstance(item, Mapping)
        ):
            return False
        if execution_matches[0].get("relative_path") != _HOST_CMAKE_FILE:
            return False
        return True

    if target == "device":
        expected_case_list = _exact_string_list(test_data.get("expected_cases"))
        if expected_case_list is None:
            return False
        expected_nodes = set(expected_case_list)
        if not expected_nodes:
            return False
        device_samples = [
            item
            for item in samples
            if isinstance(item, Mapping)
            and _scalar_member(
                item.get("framework"),
                frozenset({None, "gtest"}),
            )
            and item.get("execution_target") == "device"
        ]
        if len(device_samples) != len(expected_nodes):
            return False
        sample_nodes = [
            _safe_optional_string(item.get("node_id"))
            for item in device_samples
        ]
        if (
            any(node is None for node in sample_nodes)
            or len(set(sample_nodes)) != len(sample_nodes)
            or set(sample_nodes) != expected_nodes
        ):
            return False
        if _device_target_binary(case) is None:
            return False
        source_file = _safe_optional_string(test_data.get("source_file"))
        if source_file is None:
            return False
        sample_sources = {
            (
                sample.get("relative_path"),
                sample.get("sha256"),
            )
            for sample in device_samples
        }
        if (
            len(sample_sources) != 1
            or next(iter(sample_sources))[0] != source_file
        ):
            return False
        expected_device_id = _safe_optional_string(
            test_data.get("device_id_masked")
        )
        if expected_device_id is None:
            return False
        for sample in device_samples:
            relative = sample.get("relative_path")
            if _safe_repository_file(root, relative) is None:
                return False
            if sample.get("executed") is True:
                return False
        static_devices = [
            item
            for item in devices
            if isinstance(item, Mapping)
            and item.get("execution_claim") == "static_registration_only"
            and item.get("executed") is not True
        ]
        if not static_devices:
            return False
        for record in static_devices:
            declared_device_id = record.get("device_id_masked")
            if (
                declared_device_id is not None
                and declared_device_id != expected_device_id
            ):
                return False
        return True

    return False


def _route_decision_valid(
    context: Mapping[str, Any],
    repository: Mapping[str, Any],
) -> bool:
    decision = _mapping(context.get("route_decision"))
    case = _mapping(context.get("case"))
    if decision is None or case is None:
        return False
    loaded_decision = _json_file_mapping(context.get("route_decision_path"))
    loaded_probe = _json_file_mapping(context.get("probe_path"))
    if (
        loaded_decision is None
        or loaded_probe is None
        or dict(loaded_decision) != dict(decision)
        or dict(loaded_probe) != dict(repository)
    ):
        return False
    if (
        decision.get("schema_version") != "1.0"
        or decision.get("adapter_registry_version")
        != repository.get("adapter_registry_version")
    ):
        return False

    actual_hashes = _actual_source_hashes(context)
    if actual_hashes is None:
        return False
    for key in (
        "source_design_sha256",
        "source_test_cases_sha256",
        "source_probe_sha256",
    ):
        if decision.get(key) != actual_hashes[key]:
            return False
    if decision.get("source_design_sha256") != repository.get(
        "source_design_sha256"
    ):
        return False
    if decision.get("source_test_cases_sha256") != repository.get(
        "source_test_cases_sha256"
    ):
        return False

    route_case_items = decision.get("cases")
    case_id = case.get("id")
    if not isinstance(route_case_items, list) or not isinstance(case_id, str):
        return False
    matching = [
        item
        for item in route_case_items
        if isinstance(item, Mapping) and item.get("case_id") == case_id
    ]
    if len(route_case_items) != 1 or len(matching) != 1:
        return False
    route_case = matching[0]
    evidence_refs = route_case.get("evidence_refs")
    if (
        not isinstance(evidence_refs, list)
        or not evidence_refs
        or not all(isinstance(item, str) and item for item in evidence_refs)
        or not set(evidence_refs).issubset(_all_evidence_ids(repository))
    ):
        return False

    context_route = _mapping(context.get("route"))
    route_case_route = _mapping(route_case.get("route"))
    if (
        route_case.get("decision") != "routed"
        or route_case.get("adapter_id") != _ADAPTER_ID
        or route_case.get("support_status") != "ready"
        or route_case.get("route_kind") != "single"
        or route_case.get("routes_by_side") is not None
        or route_case.get("comparison") is not None
        or context.get("route_kind") != "single"
        or context.get("routes_by_side") is not None
        or context.get("comparison") is not None
        or context_route is None
        or route_case_route is None
        or dict(route_case_route) != dict(context_route)
    ):
        return False

    summary = _mapping(decision.get("summary"))
    expected_summary = {
        "total": len(route_case_items),
        "routed": sum(
            isinstance(item, Mapping) and item.get("decision") == "routed"
            for item in route_case_items
        ),
        "capability_gap": sum(
            isinstance(item, Mapping)
            and item.get("decision") == "capability_gap"
            for item in route_case_items
        ),
        "blocked": sum(
            isinstance(item, Mapping) and item.get("decision") == "blocked"
            for item in route_case_items
        ),
    }
    return summary is not None and dict(summary) == expected_summary


def _resolved_directory(value: object) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        path = Path(value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return path if path.is_dir() else None


def _context_is_ready_plan(context: Mapping[str, Any]) -> bool:
    required = {
        "case",
        "route",
        "route_decision",
        "route_decision_path",
        "probe_path",
        "current_repository_head",
        "current_repository_status_digest",
        "run_root",
        "capability",
        "repository",
    }
    if not required.issubset(context):
        return False
    if _resolved_directory(context.get("run_root")) is None:
        return False

    case = _mapping(context.get("case"))
    repository = _mapping(context.get("repository"))
    capability = _mapping(context.get("capability"))
    route = _mapping(context.get("route"))
    if case is None or repository is None or capability is None or route is None:
        return False
    if case.get("automation_status") != "automatable":
        return False
    routing = _mapping(case.get("routing"))
    if routing is None or not _routing_valid(case):
        return False
    target = routing.get("execution_target")

    if repository.get("schema_version") != "1.0":
        return False
    if repository.get("adapter_registry_version") != ADAPTER_REGISTRY_VERSION:
        return False
    versions = repository.get("adapter_versions")
    if not isinstance(versions, list):
        return False
    version_matches = [
        item
        for item in versions
        if isinstance(item, Mapping) and item.get("adapter_id") == _ADAPTER_ID
    ]
    metadata = ADAPTERS_BY_ID[_ADAPTER_ID]
    if (
        len(version_matches) != 1
        or version_matches[0].get("adapter_version")
        != metadata.adapter_version
    ):
        return False

    selected = _selected_capability(repository)
    if selected is None or dict(capability) != dict(selected):
        return False
    if not _capability_is_ready(capability):
        return False
    if not _source_hashes_valid(repository):
        return False
    if not _selected_evidence_valid(repository, capability, case):
        return False
    if not _route_decision_valid(context, repository):
        return False

    rule = ADAPTER_RULES_BY_ID[_ADAPTER_ID]
    dependency_modes = {rule.dependency_mode_for(str(target))}
    if target == "host":
        dependency_modes.add("real")
    route_valid = (
        route.get("adapter_id") == _ADAPTER_ID
        and route.get("test_surface") == "native_api"
        and route.get("execution_target") == target
        and route.get("runtime") == "embedded_linux"
        and route.get("framework") == "gtest"
        and route.get("runner") == rule.runner_for(str(target))
        and route.get("dependency_mode")
        in dependency_modes
        and route.get("support_status") == "ready"
    )
    if not route_valid:
        return False

    repository_section = _mapping(repository.get("repository"))
    test_data = _mapping(case.get("test_data"))
    if repository_section is None or test_data is None:
        return False
    current_head = context.get("current_repository_head")
    current_status = context.get("current_repository_status_digest")
    if (
        not isinstance(current_head, str)
        or _GIT_REVISION_RE.fullmatch(current_head) is None
        or current_head != repository_section.get("git_head")
        or current_head != test_data.get("repository_revision")
        or not isinstance(current_status, str)
        or _SHA256_RE.fullmatch(current_status) is None
        or current_status != repository_section.get("status_digest")
    ):
        return False
    return True


def _verification_step(
    *,
    step_id: str,
    level: str,
    argv: list[str],
    cwd: str,
    timeout_seconds: int,
    preconditions: list[str],
    artifacts: list[str],
    env: dict[str, str],
) -> VerificationStep:
    if not argv:
        raise ValueError("verification argv must not be empty")
    if set(env) - _ALLOWED_PLAN_ENV:
        raise ValueError("verification env contains an unsupported key")
    return {
        "step_id": step_id,
        "level": level,
        "argv": argv,
        "cwd": cwd,
        "timeout_seconds": timeout_seconds,
        "preconditions": preconditions,
        "artifacts": artifacts,
        "env": env,
        "on_missing": "blocked",
    }


def _host_verification_plan(
    context: Mapping[str, Any],
) -> list[VerificationStep]:
    repository = _mapping(context["repository"])
    case = _mapping(context["case"])
    if repository is None or case is None:
        return []
    root = _repository_root(repository)
    run_root = _resolved_directory(context.get("run_root"))
    test_data = _mapping(case.get("test_data"))
    if root is None or run_root is None or test_data is None:
        return []
    expected = _exact_string_list(test_data.get("expected_cases"))
    if expected is None:
        return []
    if tuple(expected) != _EXPECTED_HOST_CASES:
        return []
    source_root = root / "cpp"
    if not source_root.is_dir() or not (source_root / "CMakeLists.txt").is_file():
        return []

    build_root = run_root / "build-host"
    executable = build_root / "bin" / "Debug" / f"{_HOST_TARGET}.exe"
    temp_root = run_root / "tmp"
    configure_timeout = test_data.get("configure_timeout_seconds")
    build_timeout = test_data.get("build_timeout_seconds")
    if (
        not isinstance(configure_timeout, int)
        or isinstance(configure_timeout, bool)
        or not 1 <= configure_timeout <= 300
    ):
        configure_timeout = 300
    if (
        not isinstance(build_timeout, int)
        or isinstance(build_timeout, bool)
        or not 1 <= build_timeout <= 300
    ):
        build_timeout = 300
    product_run_xml = run_root / "reports" / "gtest.xml"
    steps = [
        _verification_step(
            step_id="L1-host-configure",
            level="L1",
            argv=[
                "cmake",
                "-S",
                str(source_root),
                "-B",
                str(build_root),
                f"-D{_HOST_BUILD_OPTION}",
                _CMAKE_FLAGS,
            ],
            cwd=str(run_root),
            timeout_seconds=configure_timeout,
            preconditions=[
                f"Configure the frozen source {_HOST_SOURCE_FILE}.",
                "Confirm the frozen smoke source and CMake hashes match the probe.",
                "Use an isolated build directory below the current run root.",
            ],
            artifacts=["logs/gtest-configure.log"],
            env={
                "TEMP": str(temp_root),
                "TMP": str(temp_root),
            },
        ),
        _verification_step(
            step_id="L2-host-build",
            level="L2",
            argv=[
                "cmake",
                "--build",
                str(build_root),
                "--config",
                "Debug",
                "--target",
                _HOST_TARGET,
            ],
            cwd=str(run_root),
            timeout_seconds=build_timeout,
            preconditions=[
                "Confirm configure completed successfully in the current run.",
                f"Build the isolated {_HOST_TARGET} target without modifying the real source repository.",
            ],
            artifacts=[
                "logs/gtest-build.log",
                "build-host/bin/Debug/fw_gtest_smoke.exe",
            ],
            env={
                "TEMP": str(temp_root),
                "TMP": str(temp_root),
            },
        ),
        _verification_step(
            step_id="L2-host-list-tests",
            level="L2",
            argv=[str(executable), "--gtest_list_tests"],
            cwd=str(run_root),
            timeout_seconds=60,
            preconditions=[
                "Confirm the build step produced the current fw_gtest_smoke binary.",
                "Run list-tests only to verify registration, not product execution.",
                f"Require listed cases {_EXPECTED_HOST_CASES[0]} and {_EXPECTED_HOST_CASES[1]}.",
            ],
            artifacts=[
                "reports/gtest-list.txt",
                "reports/gtest-list.expectations.json",
            ],
            env={},
        ),
    ]
    steps.append(
        _verification_step(
            step_id="L2-host-product-run",
            level="L2",
            argv=[
                str(executable),
                f"--gtest_filter={':'.join(_EXPECTED_HOST_CASES)}",
                f"--gtest_output=xml:{product_run_xml}",
            ],
            cwd=str(run_root),
            timeout_seconds=60,
            preconditions=[
                "Confirm the current build produced the exact smoke executable.",
                (
                    "Execute only the two registered smoke cases and write XML "
                    "below the current run root."
                ),
            ],
            artifacts=["reports/gtest.xml"],
            env={},
        )
    )
    return steps


def _device_verification_plan(
    context: Mapping[str, Any],
) -> list[VerificationStep]:
    repository = _mapping(context["repository"])
    case = _mapping(context["case"])
    capability = _mapping(context["capability"])
    if repository is None or case is None or capability is None:
        return []
    root = _repository_root(repository)
    run_root = _resolved_directory(context.get("run_root"))
    test_data = _mapping(case.get("test_data"))
    samples = capability.get("golden_samples")
    if (
        root is None
        or run_root is None
        or test_data is None
        or not isinstance(samples, list)
    ):
        return []
    device_samples = [
        item
        for item in samples
        if isinstance(item, Mapping)
        and item.get("execution_target") == "device"
    ]
    expected_cases = _exact_string_list(test_data.get("expected_cases"))
    if expected_cases is None:
        return []
    sample_nodes = [
        _safe_optional_string(item.get("node_id"))
        for item in device_samples
    ]
    if (
        not device_samples
        or any(node is None for node in sample_nodes)
        or len(set(sample_nodes)) != len(sample_nodes)
        or set(sample_nodes) != set(expected_cases)
    ):
        return []
    sample_sources = {
        (
            sample.get("relative_path"),
            sample.get("sha256"),
        )
        for sample in device_samples
    }
    source_file = _safe_optional_string(test_data.get("source_file"))
    if (
        len(sample_sources) != 1
        or source_file is None
        or next(iter(sample_sources))[0] != source_file
    ):
        return []
    identifier = _safe_optional_string(test_data.get("device_id_masked"))
    binary_name = _device_target_binary(case)
    serial = _safe_optional_string(test_data.get("serial"))
    nfs_dir_value = _safe_optional_string(test_data.get("nfs_dir"))
    nfs_mount = _safe_optional_string(test_data.get("nfs_mount"))
    run_id = _safe_optional_string(test_data.get("run_id"))
    if (
        identifier is None
        or binary_name is None
        or serial is None
        or nfs_dir_value is None
        or nfs_mount is None
        or run_id is None
        or not expected_cases
    ):
        return []

    build_root = run_root / "build-arm"
    artifact = f"build-arm/bin/{binary_name}"
    local_binary = run_root / artifact
    nfs_dir = Path(nfs_dir_value)
    if not nfs_dir.is_absolute():
        nfs_dir = run_root / nfs_dir
    on_target_argv = [
        "python",
        "-m",
        "fw_gtest_driver.ontarget",
        "--binary",
        str(local_binary),
        "--serial",
        serial,
        "--nfs-dir",
        str(nfs_dir),
        "--nfs-mount",
        nfs_mount,
        "--run-id",
        run_id,
    ]
    for node in expected_cases:
        on_target_argv.extend(["--case", node])
    return [
        _verification_step(
            step_id="L1-device-configure",
            level="L1",
            argv=[
                "cmake",
                "-S",
                str(root),
                "-B",
                str(build_root),
                "-DCMAKE_TOOLCHAIN_FILE=approved-arm-toolchain.cmake",
                "-DFW_GTEST_STATIC=ON",
            ],
            cwd=str(run_root),
            timeout_seconds=300,
            preconditions=[
                "Provide an approved ARM toolchain file and record its hash.",
                "Keep all cross-build output below the current run root.",
            ],
            artifacts=["logs/gtest-arm-configure.log"],
            env={},
        ),
        _verification_step(
            step_id="L2-device-build",
            level="L2",
            argv=[
                "cmake",
                "--build",
                str(build_root),
                "--target",
                binary_name,
            ],
            cwd=str(run_root),
            timeout_seconds=300,
            preconditions=[
                "Confirm the current source and CMake hashes still match the probe.",
                "Confirm the resulting ELF is ARM and do not execute it on Windows.",
            ],
            artifacts=[
                "logs/gtest-arm-build.log",
                artifact,
            ],
            env={},
        ),
        _verification_step(
            step_id="L3-device-transfer-and-on-target-plan",
            level="L3",
            argv=on_target_argv,
            cwd=str(run_root),
            timeout_seconds=300,
            preconditions=[
                (
                    "Obtain an approved device, transfer, serial, NFS, and "
                    f"driver configuration for {identifier}."
                ),
                "Bind the transferred binary hash to the current cross-build artifact.",
                f"Deploy {binary_name} and capture the on_target device result.",
                "Return NOT_RUN unless a real device result and GTest XML are supplied.",
            ],
            artifacts=[
                "reports/gtest-device.xml",
                "logs/gtest-device-transfer.log",
            ],
            env={},
        ),
    ]


def _verification_plan_value(
    context: Mapping[str, Any],
) -> list[VerificationStep]:
    if not _context_is_ready_plan(context):
        return []
    case = _mapping(context["case"])
    if case is None:
        return []
    routing = _mapping(case.get("routing"))
    if routing is None:
        return []
    if routing.get("execution_target") == "host":
        return _host_verification_plan(context)
    if routing.get("execution_target") == "device":
        return _device_verification_plan(context)
    return []


def _run_relative_file(
    run_root: Path,
    value: object,
) -> tuple[str, Path] | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = run_root / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not resolved.is_file() or not resolved.is_relative_to(run_root):
        return None
    return resolved.relative_to(run_root).as_posix(), resolved


def _run_relative_directory(
    run_root: Path,
    value: object,
) -> tuple[str, Path] | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = Path(value)
    if ".." in candidate.parts:
        return None
    if not candidate.is_absolute():
        candidate = run_root / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not resolved.is_dir() or not resolved.is_relative_to(run_root):
        return None
    return resolved.relative_to(run_root).as_posix() or ".", resolved


def _coordinate_values(
    raw: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    context = _mapping(raw.get("execution_context"))
    case = _mapping(context.get("case")) if context is not None else None
    values = {
        "case_id": case.get("id") if case is not None else None,
        "contract_id": raw.get("contract_id"),
        "vector_id": raw.get("vector_id"),
        "side": raw.get("side"),
        "level": raw.get("level"),
        "attempt": raw.get("attempt"),
    }
    errors: list[str] = []
    if values["case_id"] is None:
        errors.append("case_id_missing")
    elif not _valid_identifier(values["case_id"]):
        errors.append("case_id_invalid")
    for key in ("contract_id", "vector_id"):
        if values[key] is None:
            errors.append(f"{key}_missing")
        elif not _valid_identifier(values[key]):
            errors.append(f"{key}_invalid")
    side_valid = isinstance(values["side"], str) and values["side"] in {
        "js",
        "native",
        "single",
    }
    level_valid = isinstance(values["level"], str) and values["level"] in {
        "L0",
        "L1",
        "L2",
        "L3",
    }
    if not side_valid:
        errors.append("side_invalid")
    if not level_valid:
        errors.append("level_invalid")
    if (
        not isinstance(values["attempt"], int)
        or isinstance(values["attempt"], bool)
        or not 1 <= values["attempt"] <= 100
    ):
        errors.append("attempt_invalid")

    safe: dict[str, Any] = {
        "case_id": (
            values["case_id"]
            if _valid_identifier(values["case_id"])
            else _invalid_identifier("case", values["case_id"])
        ),
        "contract_id": (
            values["contract_id"]
            if _valid_identifier(values["contract_id"])
            else _invalid_identifier("contract", values["contract_id"])
        ),
        "vector_id": (
            values["vector_id"]
            if _valid_identifier(values["vector_id"])
            else _invalid_identifier("vector", values["vector_id"])
        ),
        "side": (
            values["side"]
            if side_valid
            else "single"
        ),
        "level": (
            values["level"]
            if level_valid
            else "L0"
        ),
        "attempt": (
            values["attempt"]
            if isinstance(values["attempt"], int)
            and not isinstance(values["attempt"], bool)
            and 1 <= values["attempt"] <= 100
            else 1
        ),
    }
    return safe, errors


def _result_id(coordinates: Mapping[str, Any]) -> str:
    payload = json.dumps(
        [
            coordinates["case_id"],
            coordinates["contract_id"],
            coordinates["vector_id"],
            coordinates["side"],
            coordinates["level"],
            coordinates["attempt"],
        ],
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return "VR-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _result_with_verdict(
    result: AdapterResult,
    *,
    verdict: str,
    failure_class: str | None,
    reason_code: str | None,
    observed: str,
) -> AdapterResult:
    result["verdict"] = verdict
    result["failure_class"] = failure_class
    result["reason_code"] = reason_code
    result["observed"] = observed
    return result


def _normalize_evidence_paths(
    raw: Mapping[str, Any],
    run_root: Path,
) -> tuple[list[str], str | None]:
    values = raw.get("evidence_paths")
    if not isinstance(values, list) or not values:
        return [], "evidence_paths_missing"
    result: list[str] = []
    for value in values:
        resolved = _run_relative_file(run_root, value)
        if resolved is None:
            return [], "evidence_path_missing_or_outside_run"
        result.append(resolved[0])
    return _unique_strings(result), None


def _artifact_binding_failure(
    raw: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    run_id = _safe_optional_string(execution_evidence.get("run_id"))
    if run_id is None:
        return "artifact_run_id_missing"
    raw_bindings = execution_evidence.get("artifact_bindings")
    if not isinstance(raw_bindings, list) or not raw_bindings:
        return "artifact_bindings_missing"

    bindings: dict[str, tuple[str, str]] = {}
    for raw_binding in raw_bindings:
        binding = _mapping(raw_binding)
        if binding is None:
            return "artifact_binding_invalid"
        role = _safe_optional_string(binding.get("role"))
        if role is None or role in bindings:
            return "artifact_binding_role_invalid_or_duplicate"
        binding_run_id = _safe_optional_string(binding.get("run_id"))
        if binding_run_id is None or binding_run_id != run_id:
            return f"artifact_binding_run_id_mismatch:{role}"
        declared_hash = binding.get("sha256")
        if (
            not isinstance(declared_hash, str)
            or _SHA256_RE.fullmatch(declared_hash) is None
        ):
            return f"artifact_binding_sha256_invalid:{role}"
        binding_value = binding.get("path")
        if isinstance(binding_value, str) and Path(binding_value).is_absolute():
            return f"artifact_binding_path_absolute:{role}"
        resolved = _run_relative_file(run_root, binding_value)
        if resolved is None:
            return f"artifact_binding_path_invalid:{role}"
        relative, path = resolved
        if _sha256_file(path) != declared_hash:
            return f"artifact_binding_sha256_mismatch:{role}"
        bindings[role] = (relative, declared_hash)

    if set(bindings) != set(_REQUIRED_ARTIFACT_ROLES):
        return "artifact_binding_role_set_mismatch"
    for role, field in (
        ("stdout", "stdout_path"),
        ("stderr", "stderr_path"),
        ("xml", "xml_path"),
        ("report", "report_path"),
    ):
        resolved = _run_relative_file(run_root, raw.get(field))
        if resolved is None or resolved[0] != bindings[role][0]:
            return f"artifact_binding_raw_path_mismatch:{role}"
    return None


def _source_binding_failure(
    context: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
) -> str | None:
    binding = _mapping(execution_evidence.get("binding"))
    if binding is None:
        return "source_binding_missing"
    actual = _actual_source_hashes(context)
    if actual is None:
        return "source_binding_unavailable"
    for key in _SOURCE_BINDING_KEYS:
        pair = _mapping(binding.get(key))
        if (
            pair is None
            or pair.get("expected") != actual[key]
            or pair.get("observed") != actual[key]
        ):
            return f"source_binding_invalid:{key}"
    return None


def _execution_binding_failure(
    context: Mapping[str, Any],
    raw: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    plan = _verification_plan_value(context)
    expected = next(
        (
            step
            for step in plan
            if step.get("step_id")
            in {"L2-host-product-run", "L3-device-transfer-and-on-target-plan"}
        ),
        None,
    )
    if expected is None:
        return "gtest_planned_product_execution_missing"
    raw_argv = _exact_string_list(raw.get("argv"))
    if raw_argv is None:
        return "gtest_raw_argv_invalid"
    if raw_argv != expected["argv"]:
        return "gtest_raw_argv_not_bound_to_planned_product_step"
    expected_cwd = Path(expected["cwd"]).resolve()
    raw_cwd = _safe_optional_string(raw.get("cwd"))
    if raw_cwd is None:
        return "gtest_raw_cwd_missing"
    if Path(raw_cwd).resolve() != expected_cwd:
        return "gtest_raw_cwd_not_bound_to_planned_product_step"

    argv = raw_argv
    binary_value: str | None = None
    if "L3-device-transfer-and-on-target-plan" == expected["step_id"]:
        if "--binary" in argv:
            index = argv.index("--binary")
            if index + 1 < len(argv):
                binary_value = argv[index + 1]
    elif argv:
        binary_value = argv[0]
    if binary_value is None:
        return "gtest_planned_binary_argument_missing"
    resolved_binary = _run_relative_file(run_root, binary_value)
    if resolved_binary is None:
        return "gtest_planned_binary_not_in_current_run"

    execution_evidence = _mapping(raw.get("execution_evidence")) or {}
    raw_bindings = execution_evidence.get("artifact_bindings")
    binary_binding = next(
        (
            item
            for item in raw_bindings
            if isinstance(item, Mapping) and item.get("role") == "binary"
        ),
        None,
    ) if isinstance(raw_bindings, list) else None
    if (
        binary_binding is None
        or binary_binding.get("path") != resolved_binary[0]
    ):
        return "gtest_binary_binding_not_bound_to_planned_executable"
    return None


def _local_xml_name(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _xml_summary_state(
    root: object,
) -> tuple[bool, bool, bool, str | None]:
    summary_failure = False
    summary_error = False
    summary_skipped = False
    summary_problem: str | None = None

    def parse_count(value: object) -> int | None:
        if not isinstance(value, str) or not value.strip().isdigit():
            return None
        return int(value)

    for element in root.iter():
        name = _local_xml_name(getattr(element, "tag", None))
        if name not in {"testsuites", "testsuite"}:
            continue
        attributes = getattr(element, "attrib", {})
        declared_tests = attributes.get("tests")
        actual_tests = sum(
            _local_xml_name(getattr(child, "tag", None)) == "testcase"
            for child in element.iter()
        )
        if declared_tests is not None:
            parsed_tests = parse_count(declared_tests)
            if parsed_tests is None or parsed_tests != actual_tests:
                summary_problem = "xml_test_count_contradiction"
        for attribute, target in (
            ("failures", "failure"),
            ("errors", "error"),
            ("skipped", "skipped"),
            ("disabled", "skipped"),
        ):
            raw_count = attributes.get(attribute)
            if raw_count is None:
                continue
            parsed_count = parse_count(raw_count)
            if parsed_count is None:
                summary_problem = "xml_summary_count_invalid"
                continue
            if parsed_count == 0:
                continue
            if target == "failure":
                summary_failure = True
            elif target == "error":
                summary_error = True
            else:
                summary_skipped = True
    return (
        summary_failure,
        summary_error,
        summary_skipped,
        summary_problem,
    )


def _xml_test_cases(
    path: Path,
) -> tuple[set[str], bool, bool, bool, str | None]:
    try:
        data = path.read_bytes()
    except OSError:
        return set(), False, False, False, "xml_read_failed"
    upper = data.upper()
    if any(marker in upper for marker in _XML_UNSAFE_MARKERS):
        return set(), False, False, False, "xml_external_entity_blocked"
    try:
        root = DefusedET.fromstring(data)
    except (DefusedXmlException, ValueError):
        return set(), False, False, False, "xml_unsafe_blocked"
    except Exception as exc:
        name = type(exc).__name__.casefold()
        if "parse" in name or "syntax" in name:
            return set(), False, False, False, "xml_malformed"
        return set(), False, False, False, "xml_parse_failed"

    cases: list[str] = []
    has_failure = False
    has_error = False
    has_skipped = False

    def walk(element: object, suite_name: str | None = None) -> None:
        nonlocal has_failure, has_error, has_skipped
        name = _local_xml_name(getattr(element, "tag", None))
        if name == "testsuite":
            current_suite = getattr(element, "attrib", {}).get("name") or suite_name
        else:
            current_suite = suite_name
        if name == "testcase":
            class_name = getattr(element, "attrib", {}).get("classname")
            case_name = getattr(element, "attrib", {}).get("name")
            if isinstance(case_name, str) and case_name:
                if isinstance(class_name, str) and class_name:
                    cases.append(f"{class_name}.{case_name}")
                elif isinstance(current_suite, str) and current_suite:
                    cases.append(f"{current_suite}.{case_name}")
                else:
                    cases.append(case_name)
            for child in list(element):
                child_name = _local_xml_name(getattr(child, "tag", None))
                if child_name == "failure":
                    has_failure = True
                elif child_name == "error":
                    has_error = True
                elif child_name == "skipped":
                    has_skipped = True
        for child in list(element):
            walk(child, current_suite)

    walk(root)
    (
        summary_failure,
        summary_error,
        summary_skipped,
        summary_problem,
    ) = _xml_summary_state(root)
    if summary_problem is not None:
        return set(), False, False, False, summary_problem
    if not cases:
        return set(), False, False, False, "xml_target_cases_missing"
    return (
        set(cases),
        has_failure or summary_failure,
        has_error or summary_error,
        has_skipped or summary_skipped,
        None,
    )


def _normalize_result_value(raw: Mapping[str, Any]) -> AdapterResult:
    coordinates, coordinate_errors = _coordinate_values(raw)
    context = _mapping(raw.get("execution_context"))
    case = _mapping(context.get("case")) if context is not None else None
    capability = (
        _mapping(context.get("capability")) if context is not None else None
    )

    raw_argv = raw.get("argv")
    argv = _exact_string_list(raw_argv) or []
    raw_cwd = raw.get("cwd")
    cwd = raw_cwd if isinstance(raw_cwd, str) else ""
    command: dict[str, Any] = {}
    if argv:
        command["argv"] = argv
    if cwd:
        command["cwd"] = cwd

    expected = _safe_optional_string(raw.get("expected"))
    observed = _safe_optional_string(raw.get("observed"))
    result: AdapterResult = {
        "schema_version": "1.0",
        "result_id": _result_id(coordinates),
        "adapter_id": _ADAPTER_ID,
        "route_kind": "single",
        "case_id": str(coordinates["case_id"]),
        "contract_id": str(coordinates["contract_id"]),
        "vector_id": str(coordinates["vector_id"]),
        "side": str(coordinates["side"]),
        "level": str(coordinates["level"]),
        "attempt": int(coordinates["attempt"]),
        "verdict": "not_run",
        "failure_class": None,
        "reason_code": "execution_context_missing",
        "command": command,
        "cwd": cwd,
        "exit_code": (
            raw.get("exit_code")
            if isinstance(raw.get("exit_code"), int)
            and not isinstance(raw.get("exit_code"), bool)
            else None
        ),
        "started_at": _safe_optional_string(raw.get("started_at")),
        "finished_at": _safe_optional_string(raw.get("finished_at")),
        "stdout_path": None,
        "stderr_path": None,
        "xml_path": None,
        "attachments": [],
        "evidence_paths": [],
        "source_revision": (
            _safe_optional_string(raw.get("source_revision")) or "UNKNOWN"
        ),
        "environment_fingerprint": (
            _safe_optional_string(raw.get("environment_fingerprint"))
            or "unknown"
        ),
        "expected": expected or " | ".join(_EXPECTED_HOST_CASES),
        "observed": observed or "No observation supplied",
        "evidence_refs": _capability_evidence_ids(capability or {}),
        "device_id_masked": None,
        "retry_count": 0,
    }
    if coordinate_errors:
        result["coordinate_errors"] = coordinate_errors
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="result_coordinate_invalid",
            observed=(
                "Invalid or missing result coordinates: "
                + ", ".join(coordinate_errors)
            ),
        )
    if context is None or case is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="execution_context_missing",
            observed="A validated execution context and case are required.",
        )

    run_root = _resolved_directory(context.get("run_root"))
    if run_root is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="run_root_missing_or_invalid",
            observed="The execution context run_root is not an existing directory.",
        )
    cwd_relative = _run_relative_directory(run_root, raw.get("cwd"))
    if cwd_relative is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="cwd_missing_outside_or_symlink_escape",
            observed="The command cwd is missing or outside the current run root.",
        )
    result["cwd"] = cwd_relative[0]
    result["command"]["cwd"] = cwd_relative[0]

    evidence_paths, evidence_problem = _normalize_evidence_paths(raw, run_root)
    result["evidence_paths"] = evidence_paths
    for key in ("stdout_path", "stderr_path", "xml_path"):
        value = raw.get(key)
        if value is None and key == "xml_path":
            continue
        resolved = _run_relative_file(run_root, value)
        if resolved is None:
            result[key] = None
        else:
            result[key] = resolved[0]

    execution_evidence = _mapping(raw.get("execution_evidence"))
    if execution_evidence is None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="raw_execution_evidence_missing",
            observed="Raw execution metadata is missing.",
        )

    classification = _mapping(raw.get("adapter_classification")) or {}
    kind = classification.get("kind")
    requested_failure = classification.get("failure_class")
    requested_reason = _safe_optional_string(classification.get("reason_code"))
    routing = _mapping(case.get("routing"))
    target = routing.get("execution_target") if routing is not None else None

    if requested_failure is not None and not isinstance(requested_failure, str):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_failure_class_invalid",
            observed="The raw failure_class is not a string.",
        )
    execution_kind = execution_evidence.get("execution_kind")
    if not isinstance(execution_kind, str):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_execution_kind_invalid",
            observed="The raw execution_kind is missing or not a string.",
        )
    if _exact_string_list(raw_argv) is None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_raw_argv_invalid",
            observed="The raw argv is not an exact list of non-empty strings.",
        )
    if execution_kind != "product_test_run":
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_execution_kind_not_product_test_run",
            observed="Only product_test_run is a valid GTest execution kind.",
        )
    if (
        execution_evidence.get("product_run") is not True
        or kind == "list_tests_passed"
    ):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="list_tests_only_not_product_execution",
            observed=(
                "GTest list-tests registration evidence is not a product "
                "test execution and cannot pass."
            ),
        )

    if target == "device" and execution_evidence.get("device_result") is not True:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="device_result_missing_not_run",
            observed="A device result is required before an L3 GTest claim.",
        )

    exit_code = raw.get("exit_code")
    exit_code_is_int = type(exit_code) is int
    if kind == "timeout" or (exit_code_is_int and exit_code == 124):
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class="timeout",
            reason_code=requested_reason or "gtest_timeout",
            observed="The GTest execution timed out.",
        )
    if kind == "test_assertion_failed":
        return _result_with_verdict(
            result,
            verdict="test_failed",
            failure_class=(
                requested_failure
                if requested_failure in {"assertion_error", "test_code_error"}
                else "assertion_error"
            ),
            reason_code=requested_reason or "gtest_test_assertion_failed",
            observed="GTest assertions failed in the target test cases.",
        )
    if exit_code_is_int and exit_code != 0:
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class="unknown",
            reason_code=requested_reason or "gtest_nonzero_exit",
            observed=f"The GTest process exited nonzero ({exit_code}).",
        )
    if not isinstance(kind, str):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_classification_kind_invalid",
            observed="The GTest raw classification kind is not a string.",
        )
    if kind != "passed":
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_classification_not_passed",
            observed="Only the exact classification passed can enter the pass gate.",
        )
    if requested_failure is not None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_passed_contradicts_failure_class",
            observed=(
                "A passed GTest classification cannot carry a non-null "
                "failure_class."
            ),
        )
    if not exit_code_is_int or exit_code != 0:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_pass_requires_exact_integer_zero_exit",
            observed=(
                "A passed GTest result requires an actual integer exit_code "
                "equal to zero."
            ),
        )

    if evidence_problem is not None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code=evidence_problem,
            observed="Current-run GTest evidence paths are missing or invalid.",
        )
    if result["stdout_path"] is None or result["stderr_path"] is None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="stdout_or_stderr_evidence_missing",
            observed="Current-run stdout and stderr artifacts are required.",
        )
    xml_resolved = _run_relative_file(run_root, raw.get("xml_path"))
    if xml_resolved is None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_xml_evidence_missing",
            observed="A current-run GTest XML result is required.",
        )
    result["xml_path"] = xml_resolved[0]
    if result["xml_path"] not in result["evidence_paths"]:
        result["evidence_paths"] = _unique_strings(
            [*result["evidence_paths"], result["xml_path"]]
        )

    cases, has_failure, has_error, has_skipped, xml_problem = _xml_test_cases(
        xml_resolved[1]
    )
    if xml_problem is not None:
        return _result_with_verdict(
            result,
            verdict=(
                "blocked"
                if "unsafe" in xml_problem or "entity" in xml_problem
                else "not_run"
            ),
            failure_class=None,
            reason_code=f"gtest_{xml_problem}",
            observed=f"Unsafe, malformed, or incomplete GTest XML: {xml_problem}.",
        )
    if has_failure or has_error:
        return _result_with_verdict(
            result,
            verdict="test_failed",
            failure_class="assertion_error",
            reason_code="gtest_xml_contains_failure_or_error",
            observed="GTest XML reports one or more failures or errors.",
        )
    if has_skipped:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_xml_contains_skipped_test",
            observed="A skipped GTest case does not prove target execution.",
        )

    test_data = _mapping(case.get("test_data"))
    if test_data is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="gtest_case_test_data_missing",
            observed="The GTest case does not bind its expected target data.",
        )
    if target == "host":
        expected_cases = set(_EXPECTED_HOST_CASES)
    else:
        expected_list = _exact_string_list(test_data.get("expected_cases"))
        if expected_list is None:
            return _result_with_verdict(
                result,
                verdict="not_run",
                failure_class=None,
                reason_code="gtest_expected_cases_invalid",
                observed=(
                    "Expected GTest cases must be an exact list of non-empty "
                    "strings."
                ),
            )
        expected_cases = set(expected_list)
        capability_map = _mapping(context.get("capability")) or {}
        samples = capability_map.get("golden_samples")
        sample_nodes = {
            node
            for item in samples
            if isinstance(item, Mapping)
            and item.get("execution_target") == "device"
            for node in [_safe_optional_string(item.get("node_id"))]
            if node is not None
        } if isinstance(samples, list) else set()
        if not expected_cases or sample_nodes != expected_cases:
            return _result_with_verdict(
                result,
                verdict="not_run",
                failure_class=None,
                reason_code="gtest_expected_case_sample_mismatch",
                observed=(
                    "The selected GTest device samples do not exactly match "
                    "the case-bound expected cases."
                ),
            )
    if not expected_cases or cases != expected_cases:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="gtest_target_case_missing_or_mismatch",
            observed=(
                "The XML does not exactly match every expected target case: "
                + ", ".join(sorted(expected_cases))
            ),
        )

    current_head = context.get("current_repository_head")
    source_revision = _safe_optional_string(raw.get("source_revision"))
    if (
        source_revision is None
        or _GIT_REVISION_RE.fullmatch(source_revision) is None
        or source_revision != current_head
    ):
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="source_revision_missing_unknown_or_stale",
            observed="The pass claim is not bound to the current repository HEAD.",
        )
    started = _parse_rfc3339(raw.get("started_at"))
    finished = _parse_rfc3339(raw.get("finished_at"))
    if started is None or finished is None or started > finished:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="timestamp_rfc3339_or_order_invalid",
            observed="Timezone-aware RFC3339 timestamps in valid order are required.",
        )
    fingerprint = _safe_optional_string(raw.get("environment_fingerprint"))
    if fingerprint is None or _SHA256_RE.fullmatch(fingerprint) is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="environment_fingerprint_sha256_invalid",
            observed="A lowercase 64-hex environment fingerprint is required.",
        )
    if not _context_is_ready_plan(context):
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="execution_context_route_or_source_invalid",
            observed=(
                "The pass claim lacks a routed ready GTest context with "
                "current source, capability, and evidence hashes."
            ),
        )
    binding_problem = _source_binding_failure(context, execution_evidence)
    if binding_problem is not None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=binding_problem,
            observed=(
                "The design, test_cases, probe, and route source bindings "
                "do not match current bytes."
            ),
        )

    required_level = "L2" if target == "host" else "L3"
    if raw.get("level") != required_level:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=f"gtest_product_pass_requires_exact_{required_level.lower()}",
            observed=(
                f"A {target} GTest product pass requires raw level "
                f"{required_level}."
            ),
        )

    artifact_problem = _artifact_binding_failure(
        raw,
        execution_evidence,
        run_root,
    )
    if artifact_problem is not None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=artifact_problem,
            observed=(
                "Current-run GTest artifacts do not match their declared "
                "run ID, paths, and SHA-256 values."
            ),
        )
    execution_problem = _execution_binding_failure(
        context,
        raw,
        run_root,
    )
    if execution_problem is not None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=execution_problem,
            observed=(
                "The raw invocation and binary are not bound to the current "
                "planned GTest product execution."
            ),
        )

    if target == "device":
        expected_device_id = _safe_optional_string(
            test_data.get("device_id_masked")
        )
        reported_device_id = _safe_optional_string(
            execution_evidence.get("device_id_masked")
        )
        if (
            expected_device_id is None
            or reported_device_id is None
            or reported_device_id != expected_device_id
        ):
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code="gtest_device_id_case_binding_mismatch",
                observed=(
                    "The reported masked device ID does not match the "
                    "case-bound device identity."
                ),
            )
        capability_map = _mapping(context.get("capability")) or {}
        device_records = capability_map.get("device_evidence")
        recorded_device_ids = {
            value
            for record in device_records
            if isinstance(record, Mapping)
            for value in [_safe_optional_string(record.get("device_id_masked"))]
            if value is not None
        } if isinstance(device_records, list) else set()
        if recorded_device_ids and recorded_device_ids != {expected_device_id}:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code="gtest_device_evidence_identity_mismatch",
                observed=(
                    "The selected device evidence does not match the "
                    "case-bound masked device identity."
                ),
            )
        result["device_id_masked"] = expected_device_id
    else:
        result["device_id_masked"] = None
    result["expected"] = " | ".join(sorted(expected_cases))
    return _result_with_verdict(
        result,
        verdict="passed",
        failure_class=None,
        reason_code=None,
        observed=(
            f"GTest product execution produced safe XML for "
            f"{len(expected_cases)} expected case(s)."
        ),
    )


class GTestAdapter:
    """No-argument stateless GTest capability adapter."""

    __slots__ = ()

    def match(
        self,
        case: JsonObject,
        repository: JsonObject,
    ) -> AdapterMatch:
        case_map = _mapping(case)
        repository_map = _mapping(repository)
        rule = ADAPTER_RULES_BY_ID[_ADAPTER_ID]
        confidence = _confidence_for_case(case_map, rule)
        reason_codes: list[str] = []
        evidence_refs: list[str] = []
        matched = True

        if case_map is None or not case_map:
            matched = False
            reason_codes.append("case_missing")
        else:
            case_id = case_map.get("id")
            if not _valid_identifier(case_id):
                matched = False
                reason_codes.append("case_id_missing_or_invalid")
            status = case_map.get("automation_status")
            if status == "manual":
                matched = False
                reason_codes.append("manual_case")
                reason_codes.extend(_blockers(case_map))
            elif status == "blocked":
                matched = False
                reason_codes.append("upstream_blocked")
                reason_codes.extend(_blockers(case_map))
            elif isinstance(status, str) and status in {"gap", "capability_gap"}:
                matched = False
                reason_codes.append("capability_gap")
                reason_codes.extend(_blockers(case_map))
            elif status != "automatable":
                matched = False
                reason_codes.append("automation_status_missing_or_unsupported")

            routing = _mapping(case_map.get("routing"))
            if routing is None:
                matched = False
                reason_codes.append("routing_missing")
            else:
                surface = routing.get("test_surface")
                if surface != "native_api":
                    matched = False
                    reason_codes.extend(
                        [
                            "surface_mismatch",
                            f"unsupported_test_surface:{surface}",
                        ]
                    )
                target = routing.get("execution_target")
                if (
                    not isinstance(target, str)
                    or target not in _ALLOWED_HOST_TARGETS
                ):
                    matched = False
                    reason_codes.append("unsupported_execution_target")
                if routing.get("runtime") != "embedded_linux":
                    matched = False
                    reason_codes.append("unsupported_runtime")
                if target == "host" and not _host_case_shape_valid(case_map):
                    matched = False
                    reason_codes.append("host_gtest_case_incomplete")

            if matched:
                target = routing.get("execution_target") if routing else None
                reason_codes.extend(
                    [
                        "native_api_gtest_match",
                        f"{target}_embedded_linux_match",
                    ]
                )

        if repository_map is None or not repository_map:
            matched = False
            reason_codes.append("repository_probe_missing")
        else:
            matches = _capability_matches(repository_map)
            if not matches:
                matched = False
                reason_codes.append("capability_missing:gtest")
            elif len(matches) > 1:
                matched = False
                reason_codes.append("capability_duplicate:gtest")
            else:
                evidence_refs = _capability_evidence_ids(matches[0])
                if not _capability_is_ready(matches[0]):
                    matched = False
                    reason_codes.append("gtest_capability_not_ready")
                elif (
                    case_map is None
                    or not _selected_evidence_valid(
                        repository_map,
                        matches[0],
                        case_map,
                    )
                ):
                    matched = False
                    reason_codes.append("gtest_capability_evidence_invalid")
                elif matched:
                    reason_codes.append("gtest_capability_ready")

        return {
            "schema_version": "1.0",
            "adapter_id": _ADAPTER_ID,
            "matched": matched,
            "confidence": confidence,
            "reason_codes": _unique_strings(reason_codes),
            "evidence_refs": evidence_refs,
            "required_probe_sections": [
                "repository",
                "scan",
                "capabilities",
                "evidence",
                "gtest",
            ],
        }

    def probe(self, repository: JsonObject) -> AdapterCapability:
        repository_map = _mapping(repository)
        if repository_map is None:
            return {}
        capability = _selected_capability(repository_map)
        if capability is None:
            return {}
        return copy.deepcopy(dict(capability))

    def required_inputs(self, case: JsonObject) -> list[RequiredInput]:
        case_map = _mapping(case)
        if case_map is None or not case_map:
            return [
                _required_input(
                    "case_missing",
                    "/case",
                    "A complete automatable GTest case is required.",
                )
            ]

        status = case_map.get("automation_status")
        blockers = _blockers(case_map)
        if status == "manual":
            return [
                _required_input(
                    "manual_case",
                    "/automation_status",
                    f"Manual case requires automation review: {item}",
                )
                for item in (blockers or ["manual-review-required"])
            ]
        if status == "blocked":
            return [
                _required_input(
                    "upstream_blocked",
                    "/automation_blockers",
                    f"Resolve the upstream blocker: {item}",
                )
                for item in (blockers or ["upstream-blocked"])
            ]
        if isinstance(status, str) and status in {"gap", "capability_gap"}:
            return [
                _required_input(
                    "capability_gap",
                    "/automation_status",
                    f"Resolve the capability gap: {item}",
                )
                for item in (blockers or ["gtest-capability-gap"])
            ]

        result: list[RequiredInput] = []
        if not _valid_identifier(case_map.get("id")):
            result.append(
                _required_input(
                    "case_id_missing",
                    "/id",
                    "A stable case ID is required.",
                )
            )
        if status != "automatable":
            result.append(
                _required_input(
                    "automation_status_missing",
                    "/automation_status",
                    "The case must be explicitly automatable.",
                )
            )
        routing = _mapping(case_map.get("routing"))
        if routing is None:
            result.append(
                _required_input(
                    "routing_missing",
                    "/routing",
                    "A native_api routing declaration is required.",
                )
            )
            return result
        target = routing.get("execution_target")
        if not isinstance(target, str) or target not in _ALLOWED_HOST_TARGETS:
            result.append(
                _required_input(
                    "gtest_target_missing",
                    "/routing/execution_target",
                    "An approved host or device GTest target is required.",
                )
            )

        test_data = _mapping(case_map.get("test_data")) or {}
        result.extend(
            [
                _required_input(
                    "gtest_cmake_toolchain",
                    "/test_data/cmake_source",
                    "The CMake source and approved build toolchain are required.",
                ),
                _required_input(
                    "gtest_build_output_root",
                    "/test_data/default_work_dir",
                    "A current-run output root is required for build and logs.",
                ),
                _required_input(
                    "gtest_expected_cases",
                    "/test_data/expected_cases",
                    "The exact target GTest node IDs must be recorded.",
                ),
            ]
        )
        if target == "device":
            result.extend(
                [
                    _required_input(
                        "gtest_device_target",
                        "/test_data/device_id_masked",
                        (
                            "An approved masked device, runtime target, and "
                            "on-target GTest runner are required."
                        ),
                    ),
                    _required_input(
                        "gtest_serial_transport",
                        "/test_data/serial",
                        "An authorized serial transport is required.",
                    ),
                    _required_input(
                        "gtest_transfer_driver",
                        "/test_data/transfer_driver",
                        (
                            "An approved transfer driver and on-target paths "
                            "are required."
                        ),
                    ),
                    _required_input(
                        "gtest_nfs_inputs",
                        "/test_data/nfs_dir",
                        "The current-run NFS directory and mount are required.",
                    ),
                    _required_input(
                        "gtest_run_identity",
                        "/test_data/run_id",
                        "A stable run_id is required for on-target execution.",
                    ),
                    _required_input(
                        "gtest_artifact_binary_hash",
                        "/target_object/relative_path",
                        "The ARM binary artifact hash must be frozen.",
                    ),
                ]
            )
        else:
            result.append(
                _required_input(
                    "gtest_host_build_option",
                    "/test_data/build_option",
                    f"Configure the smoke target with {_HOST_BUILD_OPTION}.",
                )
            )
        if not _string_list(test_data.get("expected_cases")) and target == "host":
            result.append(
                _required_input(
                    "gtest_case_node_missing",
                    "/test_data/expected_cases",
                    "Host GTest expected case nodes are incomplete.",
                )
            )

        deduplicated: list[RequiredInput] = []
        seen: set[tuple[str, str]] = set()
        for item in result:
            key = (item["code"], item["field"])
            if key not in seen:
                deduplicated.append(item)
                seen.add(key)
        return deduplicated

    def implementation_rules(self) -> ImplementationRules:
        return {
            "schema_version": "1.0",
            "adapter_id": _ADAPTER_ID,
            "target_roots": [
                "tools/test-fw-gtest/cpp",
                "test-cases-ai-light/cases_gtest",
            ],
            "allowed_extensions": [".cpp", ".cc", ".h", ".hpp", ".cmake"],
            "template_ids": [
                "gtest_host_smoke",
                "gtest_embedded_test",
                "gtest_single_case",
            ],
            "fixture_ids": [
                "fw_gtest::EmbeddedTest",
                "TEST",
                "TEST_F",
            ],
            "config_files": [
                "cpp/CMakeLists.txt",
                "cases_gtest/CMakeLists.txt",
            ],
            "required_capabilities": list(_CAPABILITY_SECTIONS),
            "golden_sample_patterns": [
                _HOST_SOURCE_FILE,
                _HOST_CMAKE_FILE,
                "SmokeTest.FixtureRuns",
                "SmokeTest.StringContains",
            ],
            "forbidden_actions": [
                "Do not copy a credential, secret, access token, or private configuration.",
                "Do not modify the real source repository or install dependencies during planning.",
                "Do not use a shell string, command pipeline, or implicit shell authorization.",
                "Do not connect to, reset, deploy to, or execute on a device without explicit authorization.",
                "Do not execute a build, list-tests, device driver, or subprocess from verification planning.",
                "Do not treat --gtest_list_tests output as product test execution.",
                "Do not execute an ARM binary on Windows or claim L3 without a real device result.",
                "Do not claim passed without current stdout, stderr, and safe GTest XML for every target case.",
            ],
            "max_files_per_case": 8,
        }

    def verification_plan(self, case: JsonObject) -> list[VerificationStep]:
        context = _mapping(case)
        if context is None:
            return []
        return _verification_plan_value(context)

    def normalize_result(self, raw: JsonObject) -> AdapterResult:
        raw_map = _mapping(raw)
        return _normalize_result_value({} if raw_map is None else raw_map)


__all__ = ["GTestAdapter"]
