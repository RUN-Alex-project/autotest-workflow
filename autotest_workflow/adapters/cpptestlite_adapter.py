"""Stateless CppTestLite adapter for OpenHarmony small-device planning."""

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


_ADAPTER_ID = "cpptestlite"
_FRAMEWORK = "CppTestLite"
_RUNTIME = "openharmony_small"
_SUITE_PATH = "test/xts/acts/startup_lite/syspara_posix"
_SOURCE_FILE = f"{_SUITE_PATH}/src/ParameterTest.cpp"
_BUILD_FILE = f"{_SUITE_PATH}/BUILD.gn"
_XDEVICE_DRIVER = (
    "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/"
    "cpp_driver_lite.py"
)
_XDEVICE_README = "test/testfwk/xdevice/README_zh.md"
_UNKNOWN_REVISION = "UNKNOWN-REFERENCE-SOURCES-NO-GIT"
_GIT_REVISION_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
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
    {"stdout", "stderr", "xml", "report", "suite_binary"}
)
_CAPABILITY_SECTIONS = (
    "implementation_evidence",
    "golden_samples",
    "execution_entries",
    "runtime_evidence",
    "device_evidence",
    "evidence_refs",
)
_ALLOWED_PLAN_ENV = frozenset({"TEMP", "TMP", "TMPDIR"})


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


def _case_shape_valid(case: Mapping[str, Any]) -> bool:
    routing = _mapping(case.get("routing"))
    target_object = _mapping(case.get("target_object"))
    test_data = _mapping(case.get("test_data"))
    if routing is None or target_object is None or test_data is None:
        return False
    if (
        case.get("automation_status") != "automatable"
        or routing.get("test_surface") != "native_api"
        or routing.get("execution_target") != "device"
        or routing.get("runtime") != _RUNTIME
    ):
        return False
    hint = routing.get("framework_hint")
    if hint is not None and (
        not isinstance(hint, str)
        or hint.casefold().replace("_", "") != "cpptestlite"
    ):
        return False

    suite_name = test_data.get("suite_name")
    fixture_name = test_data.get("xml_fixture_name")
    known_cases = _exact_string_list(test_data.get("known_cases"))
    if (
        not _valid_identifier(suite_name)
        or not _valid_identifier(fixture_name)
        or not known_cases
        or any(not _valid_identifier(item) for item in known_cases)
        or target_object.get("kind") != "cpptestlite_suite"
        or target_object.get("identifier") != suite_name
    ):
        return False
    declared_build_file = test_data.get("build_file")
    target_build_file = _safe_optional_string(target_object.get("relative_path"))
    build_file_valid = (
        declared_build_file == _BUILD_FILE
        and target_build_file in {None, _BUILD_FILE}
        if declared_build_file is not None
        else target_build_file == _BUILD_FILE
    )
    return (
        test_data.get("source_file") == _SOURCE_FILE
        and build_file_valid
        and isinstance(test_data.get("product_name"), str)
        and bool(test_data.get("product_name"))
        and test_data.get("device_kernel") == "liteos"
        and isinstance(test_data.get("device_id_masked"), str)
        and bool(test_data.get("device_id_masked"))
        and test_data.get("xdevice_entry") == _XDEVICE_DRIVER
        and isinstance(test_data.get("default_work_dir"), str)
        and bool(test_data.get("default_work_dir"))
    )


def _selected_evidence_valid(
    repository: Mapping[str, Any],
    capability: Mapping[str, Any],
    case: Mapping[str, Any],
) -> bool:
    root = _repository_root(repository)
    repository_section = _mapping(repository.get("repository"))
    test_data = _mapping(case.get("test_data"))
    if root is None or repository_section is None or test_data is None:
        return False
    repository_head = repository_section.get("git_head")
    if repository_head is not None and not isinstance(repository_head, str):
        return False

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
    if not runtime or not devices:
        return False
    if not _record_path_hashes_valid(root, capability):
        return False

    suite_name = _safe_optional_string(test_data.get("suite_name"))
    fixture_name = _safe_optional_string(test_data.get("xml_fixture_name"))
    known_cases = _exact_string_list(test_data.get("known_cases"))
    if suite_name is None or fixture_name is None or not known_cases:
        return False

    build_records = [
        item
        for item in implementation
        if isinstance(item, Mapping)
        and item.get("relative_path") == _BUILD_FILE
    ]
    if len(build_records) != 1:
        return False

    device_samples = [
        item
        for item in samples
        if isinstance(item, Mapping)
        and item.get("execution_target") == "device"
        and _scalar_member(
            item.get("framework"),
            frozenset({None, _FRAMEWORK}),
        )
        and item.get("relative_path") == _SOURCE_FILE
        and item.get("suite_name") == suite_name
    ]
    if len(device_samples) != len(known_cases):
        return False
    expected_nodes = {f"{fixture_name}.{item}" for item in known_cases}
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
    for sample in device_samples:
        if (
            sample.get("relative_path") != _SOURCE_FILE
            or sample.get("suite_name") != suite_name
            or sample.get("executed") is True
            or _safe_repository_file(root, sample.get("relative_path")) is None
        ):
            return False

    build_entries = [
        item
        for item in entries
        if isinstance(item, Mapping)
        and item.get("relative_path") == _BUILD_FILE
    ]
    driver_entries = [
        item
        for item in entries
        if isinstance(item, Mapping)
        and item.get("relative_path") == _XDEVICE_DRIVER
    ]
    if len(build_entries) != 1 or len(driver_entries) != 1:
        return False
    build_entry = build_entries[0]
    driver_entry = driver_entries[0]
    rule = ADAPTER_RULES_BY_ID[_ADAPTER_ID]
    if (
        build_entry.get("framework") != _FRAMEWORK
        or build_entry.get("execution_target") != "device"
        or build_entry.get("target") != suite_name
        or build_entry.get("executed") is not False
        or driver_entry.get("execution_target") != "device"
        or driver_entry.get("runner") != rule.device_runner
        or driver_entry.get("executed") is not False
    ):
        return False

    runtime_records = [
        item
        for item in runtime
        if isinstance(item, Mapping)
        and item.get("relative_path") == _XDEVICE_DRIVER
        and item.get("availability") == "not_verified"
        and str(item.get("runtime", "")).casefold().startswith("python")
    ]
    if len(runtime_records) != 1:
        return False

    device_records = [
        item
        for item in devices
        if isinstance(item, Mapping)
        and item.get("relative_path") == _XDEVICE_README
        and item.get("transport") == "serial"
        and item.get("availability") == "not_verified"
        and item.get("device_label") == test_data.get("product_name")
    ]
    if len(device_records) != 1:
        return False
    expected_device_id = _safe_optional_string(
        test_data.get("device_id_masked")
    )
    if expected_device_id is None:
        return False
    declared_device_id = device_records[0].get("device_id_masked")
    return (
        declared_device_id is None
        or declared_device_id == expected_device_id
    )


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


def _revision_is_truthful(
    revision: object,
    repository_section: Mapping[str, Any],
) -> bool:
    status_digest = repository_section.get("status_digest")
    if revision == _UNKNOWN_REVISION:
        if (
            repository_section.get("git_head") == _UNKNOWN_REVISION
            and repository_section.get("branch") is None
            and repository_section.get("dirty") is None
            and status_digest is None
        ):
            return True
        return (
            repository_section.get("git_available") is False
            and _scalar_member(
                repository_section.get("git_head"),
                frozenset({None, ""}),
            )
            and isinstance(status_digest, str)
            and _SHA256_RE.fullmatch(status_digest) is not None
        )
    return (
        isinstance(revision, str)
        and _GIT_REVISION_RE.fullmatch(revision) is not None
        and isinstance(status_digest, str)
        and _SHA256_RE.fullmatch(status_digest) is not None
    )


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
    if not _case_shape_valid(case):
        return False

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
    route_valid = (
        route.get("adapter_id") == _ADAPTER_ID
        and route.get("test_surface") == "native_api"
        and route.get("execution_target") == "device"
        and route.get("runtime") == _RUNTIME
        and route.get("framework") == _FRAMEWORK
        and route.get("runner") == rule.device_runner
        and route.get("dependency_mode") == rule.device_dependency_mode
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
    repository_head = repository_section.get("git_head")
    head_matches = (
        _scalar_member(
            repository_head,
            frozenset({None, "", _UNKNOWN_REVISION}),
        )
        if current_head == _UNKNOWN_REVISION
        else current_head == repository_head
    )
    if (
        not head_matches
        or current_head != test_data.get("repository_revision")
        or not _revision_is_truthful(current_head, repository_section)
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
    on_missing: str,
) -> VerificationStep:
    if not argv:
        raise ValueError("verification argv must not be empty")
    if set(env) - _ALLOWED_PLAN_ENV:
        raise ValueError("verification env contains an unsupported key")
    if on_missing not in {"blocked", "not_run"}:
        raise ValueError("unsupported on_missing policy")
    return {
        "step_id": step_id,
        "level": level,
        "argv": argv,
        "cwd": cwd,
        "timeout_seconds": timeout_seconds,
        "preconditions": preconditions,
        "artifacts": artifacts,
        "env": env,
        "on_missing": on_missing,
    }


def _verification_plan_value(
    context: Mapping[str, Any],
) -> list[VerificationStep]:
    if not _context_is_ready_plan(context):
        return []
    repository = _mapping(context.get("repository"))
    case = _mapping(context.get("case"))
    if repository is None or case is None:
        return []
    root = _repository_root(repository)
    run_root = _resolved_directory(context.get("run_root"))
    test_data = _mapping(case.get("test_data"))
    if root is None or run_root is None or test_data is None:
        return []

    suite_name = _safe_optional_string(test_data.get("suite_name"))
    product_name = _safe_optional_string(test_data.get("product_name"))
    device_kernel = _safe_optional_string(test_data.get("device_kernel"))
    device_id = _safe_optional_string(test_data.get("device_id_masked"))
    xdevice_entry = _safe_optional_string(test_data.get("xdevice_entry"))
    if any(
        value is None
        for value in (
            suite_name,
            product_name,
            device_kernel,
            device_id,
            xdevice_entry,
        )
    ):
        return []

    out_root = run_root / "out" / "cpptestlite"
    temp_root = run_root / "tmp"
    gn_args = (
        'target_os="ohos" target_cpu="arm" '
        f'product_name="{product_name}"'
    )
    return [
        _verification_step(
            step_id="L1-cpptestlite-cross-configure",
            level="L1",
            argv=[
                "gn",
                "gen",
                str(out_root),
                f"--root={root}",
                f"--args={gn_args}",
            ],
            cwd=str(root),
            timeout_seconds=300,
            preconditions=[
                (
                    "Provide the approved OpenHarmony small-system cross-build "
                    "configuration and GN toolchain; otherwise this step is blocked."
                ),
                (
                    f"Evaluate the real {_BUILD_FILE} target for "
                    f"{suite_name} without modifying the reference source."
                ),
            ],
            artifacts=["logs/cpptestlite-gn.log"],
            env={"TEMP": str(temp_root), "TMP": str(temp_root)},
            on_missing="blocked",
        ),
        _verification_step(
            step_id="L2-cpptestlite-cross-build",
            level="L2",
            argv=["ninja", "-C", str(out_root), suite_name],
            cwd=str(run_root),
            timeout_seconds=300,
            preconditions=[
                (
                    "Confirm the approved product, toolchain, GN, and Ninja "
                    "runner configuration; otherwise this step is blocked."
                ),
                (
                    "Build into the controlled run root and do not execute the "
                    "resulting ARM artifact on Windows."
                ),
            ],
            artifacts=[
                "logs/cpptestlite-ninja.log",
            ],
            env={"TEMP": str(temp_root), "TMP": str(temp_root)},
            on_missing="blocked",
        ),
        _verification_step(
            step_id="L3-cpptestlite-xdevice-on-target",
            level="L3",
            argv=["python", "-m", "xdevice", "run", "acts", "-l", suite_name],
            cwd=str(run_root),
            timeout_seconds=300,
            preconditions=[
                (
                    f"Use the real xDevice CppTestLite driver {xdevice_entry} "
                    "and an approved user_config.xml."
                ),
                (
                    "Provide an authorized OpenHarmony device, serial/transport, "
                    f"kernel {device_kernel}, product {product_name}, and masked "
                    f"device binding {device_id}."
                ),
                (
                    "Without a real xDevice/device result and result XML, the "
                    "verification remains capability_gap or NOT_RUN."
                ),
            ],
            artifacts=[
                f"reports/result/{suite_name}.xml",
                "logs/cpptestlite-xdevice.stdout.log",
                "logs/cpptestlite-xdevice.stderr.log",
            ],
            env={},
            on_missing="not_run",
        ),
    ]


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
    suite_name: str,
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
    planned_xml = f"reports/result/{suite_name}.xml"
    for role in ("xml", "report"):
        if bindings[role][0] != planned_xml:
            return f"artifact_binding_path_not_planned:{role}"
    suite_binding = next(
        (
            item
            for item in raw_bindings
            if isinstance(item, Mapping)
            and item.get("role") == "suite_binary"
        ),
        None,
    )
    if (
        suite_binding is None
        or suite_binding.get("build_target") != suite_name
    ):
        return "cpptestlite_suite_binary_build_target_mismatch"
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


def _execution_binding_failure(
    context: Mapping[str, Any],
    raw: Mapping[str, Any],
    run_root: Path,
    suite_name: str,
) -> str | None:
    plan = _verification_plan_value(context)
    expected = next(
        (
            step
            for step in plan
            if step.get("step_id") == "L3-cpptestlite-xdevice-on-target"
        ),
        None,
    )
    if expected is None:
        return "cpptestlite_planned_xdevice_execution_missing"
    raw_argv = _exact_string_list(raw.get("argv"))
    if raw_argv is None:
        return "cpptestlite_raw_argv_invalid"
    if raw_argv != expected["argv"]:
        return "cpptestlite_raw_argv_not_bound_to_planned_step"
    raw_cwd = _safe_optional_string(raw.get("cwd"))
    if (
        raw_cwd is None
        or Path(raw_cwd).resolve() != Path(expected["cwd"]).resolve()
    ):
        return "cpptestlite_raw_cwd_not_bound_to_planned_step"

    execution_evidence = _mapping(raw.get("execution_evidence")) or {}
    raw_bindings = execution_evidence.get("artifact_bindings")
    suite_binding = next(
        (
            item
            for item in raw_bindings
            if isinstance(item, Mapping)
            and item.get("role") == "suite_binary"
        ),
        None,
    ) if isinstance(raw_bindings, list) else None
    if (
        suite_binding is None
        or suite_binding.get("build_target") != suite_name
        or suite_binding.get("run_id") != execution_evidence.get("run_id")
    ):
        return "cpptestlite_suite_binary_not_bound_to_current_run"
    resolved = _run_relative_file(run_root, suite_binding.get("path"))
    if resolved is None:
        return "cpptestlite_suite_binary_path_invalid"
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
        "expected": expected or "CppTestLite target result",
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
        result[key] = resolved[0] if resolved is not None else None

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
            reason_code="cpptestlite_failure_class_invalid",
            observed="The raw failure_class is not a string.",
        )
    execution_kind = execution_evidence.get("execution_kind")
    if not isinstance(execution_kind, str):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_execution_kind_invalid",
            observed="The raw execution_kind is missing or not a string.",
        )
    if _exact_string_list(raw_argv) is None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_raw_argv_invalid",
            observed="The raw argv is not an exact list of non-empty strings.",
        )
    if execution_kind != "product_test_run":
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_execution_kind_not_product_test_run",
            observed=(
                "Only product_test_run is a valid CppTestLite execution kind."
            ),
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
                "CppTestLite list-tests registration evidence is not a product "
                "test execution and cannot pass."
            ),
        )

    if (
        kind == "device_unavailable"
        or requested_reason == "device_unavailable"
        or (
            target == "device"
            and (
                execution_evidence.get("device_result") is not True
                or execution_evidence.get("xdevice_result") is not True
            )
        )
    ):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code=requested_reason or "device_or_xdevice_result_missing_not_run",
            observed=(
                "A real device and xDevice result is required before an L3 "
                "CppTestLite claim."
            ),
        )

    exit_code = raw.get("exit_code")
    exit_code_is_int = type(exit_code) is int
    if kind == "timeout" or (exit_code_is_int and exit_code == 124):
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class="timeout",
            reason_code=requested_reason or "cpptestlite_timeout",
            observed="The CppTestLite execution timed out.",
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
            reason_code=requested_reason or "cpptestlite_test_assertion_failed",
            observed="CppTestLite assertions failed in the target suite.",
        )
    if exit_code_is_int and exit_code != 0:
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class="unknown",
            reason_code=requested_reason or "cpptestlite_nonzero_exit",
            observed=f"The CppTestLite process exited nonzero ({exit_code}).",
        )
    if not isinstance(kind, str):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_classification_kind_invalid",
            observed="The CppTestLite raw classification kind is not a string.",
        )
    if kind != "passed":
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_classification_not_passed",
            observed="Only the exact classification passed can enter the pass gate.",
        )
    if requested_failure is not None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_passed_contradicts_failure_class",
            observed=(
                "A passed CppTestLite classification cannot carry a non-null "
                "failure_class."
            ),
        )
    if not exit_code_is_int or exit_code != 0:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_pass_requires_exact_integer_zero_exit",
            observed=(
                "A passed CppTestLite result requires an actual integer "
                "exit_code equal to zero."
            ),
        )

    if evidence_problem is not None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code=evidence_problem,
            observed="Current-run CppTestLite evidence paths are missing or invalid.",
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
            reason_code="cpptestlite_xml_evidence_missing",
            observed="A current-run CppTestLite result XML is required.",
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
            reason_code=f"cpptestlite_{xml_problem}",
            observed=f"Unsafe, malformed, or incomplete XML: {xml_problem}.",
        )
    if has_failure or has_error:
        return _result_with_verdict(
            result,
            verdict="test_failed",
            failure_class="assertion_error",
            reason_code="cpptestlite_xml_contains_failure_or_error",
            observed="CppTestLite XML reports one or more failures or errors.",
        )
    if has_skipped:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_xml_contains_skipped_test",
            observed="A skipped CppTestLite case does not prove target execution.",
        )

    test_data = _mapping(case.get("test_data"))
    if test_data is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="cpptestlite_case_test_data_missing",
            observed="The case does not bind a CppTestLite suite and cases.",
        )
    suite_name = _safe_optional_string(test_data.get("suite_name"))
    fixture_name = _safe_optional_string(test_data.get("xml_fixture_name"))
    known_cases = _exact_string_list(test_data.get("known_cases"))
    if suite_name is None or fixture_name is None or not known_cases:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="cpptestlite_expected_cases_missing",
            observed="The CppTestLite suite and expected cases are required.",
        )
    expected_cases = {f"{fixture_name}.{item}" for item in known_cases}
    capability_map = _mapping(context.get("capability")) or {}
    samples = capability_map.get("golden_samples")
    sample_nodes = {
        node
        for item in samples
        if isinstance(item, Mapping)
        and item.get("execution_target") == "device"
        and _scalar_member(
            item.get("framework"),
            frozenset({None, _FRAMEWORK}),
        )
        and item.get("relative_path") == _SOURCE_FILE
        and item.get("suite_name") == suite_name
        for node in [_safe_optional_string(item.get("node_id"))]
        if node is not None
    } if isinstance(samples, list) else set()
    if sample_nodes != expected_cases:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_expected_case_sample_mismatch",
            observed=(
                "The selected CppTestLite samples do not bind to the frozen "
                "case/test_data node IDs."
            ),
        )
    if cases != expected_cases:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="cpptestlite_target_case_missing_or_mismatch",
            observed=(
                "The XML does not exactly match the frozen CppTestLite cases: "
                + ", ".join(sorted(expected_cases))
            ),
        )

    current_head = context.get("current_repository_head")
    source_revision = _safe_optional_string(raw.get("source_revision"))
    repository_section = _mapping(context.get("repository"))
    repository_meta = (
        _mapping(repository_section.get("repository"))
        if repository_section is not None
        else None
    )
    if (
        source_revision is None
        or source_revision != current_head
        or repository_meta is None
        or not _revision_is_truthful(source_revision, repository_meta)
    ):
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="source_revision_missing_unknown_or_stale",
            observed=(
                "The pass claim is not bound to the current source revision; "
                "the reference source revision is UNKNOWN."
            ),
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
                "The pass claim lacks a routed ready CppTestLite context with "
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

    if raw.get("level") != "L3":
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="cpptestlite_product_pass_requires_exact_l3",
            observed="A CppTestLite device pass requires raw level L3.",
        )

    artifact_problem = _artifact_binding_failure(
        raw,
        execution_evidence,
        run_root,
        suite_name,
    )
    if artifact_problem is not None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=artifact_problem,
            observed=(
                "Current-run CppTestLite artifacts do not match their "
                "declared run ID, paths, and SHA-256 values."
            ),
        )
    execution_problem = _execution_binding_failure(
        context,
        raw,
        run_root,
        suite_name,
    )
    if execution_problem is not None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=execution_problem,
            observed=(
                "The raw xDevice invocation and suite binary are not bound "
                "to the current planned CppTestLite execution."
            ),
        )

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
            reason_code="cpptestlite_device_id_case_binding_mismatch",
            observed=(
                "The reported masked device ID does not match the "
                "case-bound device identity."
            ),
        )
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
            reason_code="cpptestlite_device_evidence_identity_mismatch",
            observed=(
                "The selected CppTestLite device evidence does not match the "
                "case-bound masked device identity."
            ),
        )
    result["device_id_masked"] = expected_device_id
    result["expected"] = " | ".join(sorted(expected_cases))
    return _result_with_verdict(
        result,
        verdict="passed",
        failure_class=None,
        reason_code=None,
        observed=(
            "CppTestLite and xDevice produced safe XML for every expected "
            f"case ({len(expected_cases)})."
        ),
    )


class CppTestLiteAdapter:
    """No-argument stateless CppTestLite capability adapter."""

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
            if not _valid_identifier(case_map.get("id")):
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
                if routing.get("test_surface") != "native_api":
                    matched = False
                    reason_codes.append("surface_mismatch")
                if routing.get("execution_target") != "device":
                    matched = False
                    reason_codes.append("unsupported_execution_target")
                if routing.get("runtime") != _RUNTIME:
                    matched = False
                    reason_codes.append("unsupported_runtime")
                hint = routing.get("framework_hint")
                if hint is not None and (
                    not isinstance(hint, str)
                    or hint.casefold().replace("_", "") != "cpptestlite"
                ):
                    matched = False
                    reason_codes.append("framework_hint_mismatch")
            if matched and not _case_shape_valid(case_map):
                matched = False
                reason_codes.append("cpptestlite_case_incomplete")
            if matched:
                reason_codes.extend(
                    [
                        "native_api_cpptestlite_match",
                        "device_openharmony_small_match",
                    ]
                )

        if repository_map is None or not repository_map:
            matched = False
            reason_codes.append("repository_probe_missing")
        else:
            matches = _capability_matches(repository_map)
            if not matches:
                matched = False
                reason_codes.append("capability_missing:cpptestlite")
            elif len(matches) > 1:
                matched = False
                reason_codes.append("capability_duplicate:cpptestlite")
            else:
                evidence_refs = _capability_evidence_ids(matches[0])
                if not _capability_is_ready(matches[0]):
                    matched = False
                    reason_codes.append("cpptestlite_capability_not_ready")
                elif (
                    case_map is None
                    or not _selected_evidence_valid(
                        repository_map,
                        matches[0],
                        case_map,
                    )
                ):
                    matched = False
                    reason_codes.append(
                        "cpptestlite_capability_evidence_invalid"
                    )
                elif matched:
                    reason_codes.append("cpptestlite_capability_ready")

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
                "cpptestlite",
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
                    "A complete automatable CppTestLite case is required.",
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
                    f"Resolve the CppTestLite capability gap: {item}",
                )
                for item in (blockers or ["cpptestlite-capability-gap"])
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
                    "A native_api device routing declaration is required.",
                )
            )
            return result
        if (
            routing.get("test_surface") != "native_api"
            or routing.get("execution_target") != "device"
            or routing.get("runtime") != _RUNTIME
        ):
            result.append(
                _required_input(
                    "cpptestlite_routing_target",
                    "/routing",
                    (
                        "CppTestLite requires native_api/device/"
                        "openharmony_small routing."
                    ),
                )
            )

        test_data = _mapping(case_map.get("test_data")) or {}
        result.extend(
            [
                _required_input(
                    "cpptestlite_product_build_gn",
                    "/test_data/product_name",
                    (
                        "An approved OpenHarmony product, GN target, and "
                        "cross-build configuration are required."
                    ),
                ),
                _required_input(
                    "cpptestlite_source_build_file",
                    "/test_data/source_file",
                    (
                        f"The real {_SOURCE_FILE} and {_BUILD_FILE} must be "
                        "frozen with current hashes."
                    ),
                ),
                _required_input(
                    "cpptestlite_suite_target",
                    "/test_data/suite_name",
                    "The real hcpptest_suite target and known cases are required.",
                ),
                _required_input(
                    "cpptestlite_xdevice_runner_device",
                    "/test_data/xdevice_entry",
                    (
                        f"Use the real {_XDEVICE_DRIVER} runner and an approved "
                        "xDevice serial/device configuration."
                    ),
                ),
                _required_input(
                    "cpptestlite_result_output",
                    "/test_data/default_work_dir",
                    "A controlled output root and xDevice result/report path are required.",
                ),
                _required_input(
                    "cpptestlite_device_kernel",
                    "/test_data/device_kernel",
                    "The target kernel, product label, and masked device binding are required.",
                ),
            ]
        )

        if not isinstance(test_data.get("product_name"), str) or not test_data.get(
            "product_name"
        ):
            result.append(
                _required_input(
                    "cpptestlite_product_missing",
                    "/test_data/product_name",
                    "The OpenHarmony product name is missing.",
                )
            )
        if test_data.get("build_file") != _BUILD_FILE:
            result.append(
                _required_input(
                    "cpptestlite_build_file_mismatch",
                    "/test_data/build_file",
                    f"The frozen build file must be {_BUILD_FILE}.",
                )
            )
        if not _string_list(test_data.get("known_cases")):
            result.append(
                _required_input(
                    "cpptestlite_known_cases_missing",
                    "/test_data/known_cases",
                    "At least one real CppTestLite case must be frozen.",
                )
            )
        if test_data.get("xdevice_entry") != _XDEVICE_DRIVER:
            result.append(
                _required_input(
                    "cpptestlite_xdevice_entry_mismatch",
                    "/test_data/xdevice_entry",
                    f"The real xDevice driver must be {_XDEVICE_DRIVER}.",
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
                _SUITE_PATH,
                "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers",
            ],
            "allowed_extensions": [".cpp", ".h", ".gn", ".gni", ".py", ".json"],
            "template_ids": [
                "openharmony_cpptestlite_suite",
                "cpptestlite_xdevice_device_case",
            ],
            "fixture_ids": [
                "HWTEST_F",
                "hcpptest_suite",
                "CppTestDriver",
            ],
            "config_files": [
                _BUILD_FILE,
                "test/testfwk/xdevice/README_zh.md",
            ],
            "required_capabilities": list(_CAPABILITY_SECTIONS),
            "golden_sample_patterns": [
                _SOURCE_FILE,
                _BUILD_FILE,
                _XDEVICE_DRIVER,
                "ActsParameterTest",
            ],
            "forbidden_actions": [
                "Do not copy a credential, secret, access token, or private configuration.",
                "Do not modify the real OpenHarmony reference source during planning.",
                "Do not use a shell string, command pipeline, or implicit shell authorization.",
                "Do not connect to, reset, deploy to, or execute on a device without explicit authorization.",
                "Do not execute GN, Ninja, xDevice, a build, or a subprocess from verification planning.",
                "Do not treat static BUILD.gn or --gtest_list_tests evidence as device execution.",
                "Do not fabricate a Git revision when the reference source has no Git metadata.",
                "Do not claim passed without a real xDevice/device result and safe result XML.",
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


__all__ = ["CppTestLiteAdapter"]
