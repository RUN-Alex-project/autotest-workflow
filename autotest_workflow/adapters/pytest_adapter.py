"""Stateless pytest adapter for the C09 TC_GUI_043 pilot."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path, PurePath, PurePosixPath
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
from autotest_workflow.contracts.errors import ContractError
from autotest_workflow.contracts.loader import load_document
from autotest_workflow.routing.rules import (
    ADAPTER_RULES_BY_ID,
    confidence_for,
)
from autotest_workflow.security.redaction import (
    REDACTED,
    mask_argv,
    redact_text,
)


_ADAPTER_ID = "pytest"
_NODE_ID = (
    "cases_pytest/test_h264_decode.py::"
    "TestH264DecodeSample1::test_01_baseline_decode_ok"
)
_TARGET_FILE = "cases_pytest/test_h264_decode.py"
_FIXTURE_IDS = (
    "serial_command",
    "serial_read_until",
    "nfs_mount",
    "clean_buffer",
    "h264_config",
)
_CONFIG_FILES = (
    "pytest.ini",
    "conftest.py",
    "requirements.txt",
    "pyproject.toml",
)
_REQUIRED_CAPABILITY_FIELDS = (
    "implementation_evidence",
    "golden_samples",
    "execution_entries",
    "runtime_evidence",
    "device_evidence",
    "missing",
    "conflicting",
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_REVISION_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_.:-]{2,128}$")
_RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
_URI_USERINFO_RE = re.compile(
    r"(?i)(?P<scheme>[a-z][a-z0-9+.-]*://)"
    r"(?P<userinfo>[^/\s@]+)@"
)
_AUTHORIZATION_SCHEME_RE = re.compile(
    r"(?i)(?P<prefix>\bauthorization\s*:\s*)"
    r"(?P<scheme>basic|bearer)\s+\S+"
)
_SECRET_FILENAME_RE = re.compile(
    r"(?i)(?:"
    r"^(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|"
    r"credential|credentials|authorization)(?:[.:=]|$)"
    r"|(?:^|[._-])(?:password|passwd|secret|token|api[_-]?key|"
    r"private[_-]?key|credential|credentials|authorization)[=:]"
    r")"
)
_SECRET_KEY_RE = re.compile(
    r"(?i)^(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|"
    r"credential|credentials|authorization)$"
)
_LIVE_VALIDATION_SCOPE = {
    "repository_root": True,
    "git_head": True,
    "git_status": True,
    "file_sha256": True,
    "file_size": True,
    "directory_metadata": True,
    "scan_metadata": True,
}
_LIVE_CLAIM = "routing_only_not_L2_or_L3"
_SUCCESS_MARKERS = (
    "SETUP_EXIT:0",
    "T043_EXIT:0",
    "T043_YUV:OK",
    "TEARDOWN_OK",
)
_SOURCE_BINDING_KEYS = frozenset(
    {
        "source_design_sha256",
        "source_test_cases_sha256",
        "source_probe_sha256",
        "source_route_sha256",
    }
)
_TEST_FAILURE_CLASSES = frozenset(
    {
        "assertion_error",
        "fixture_error",
        "test_data_error",
        "test_code_error",
    }
)
_INFRA_FAILURE_CLASSES = frozenset(
    {
        "toolchain_missing",
        "device_unavailable",
        "network_unavailable",
        "permission_denied",
        "service_unavailable",
        "timeout",
        "unknown",
    }
)


def _mapping(value: object) -> Mapping[str, Any] | None:
    return value if isinstance(value, Mapping) else None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _unique_strings(values: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(item for item in values if item))


def _redact_text(value: str) -> str:
    redacted = _AUTHORIZATION_SCHEME_RE.sub(
        lambda match: (
            f"{match.group('prefix')}{match.group('scheme')} <redacted>"
        ),
        value,
    )
    redacted = redact_text(redacted)
    return _URI_USERINFO_RE.sub(
        lambda match: f"{match.group('scheme')}<redacted>@",
        redacted,
    )


def _redact_surface(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, Mapping):
        result: dict[Any, Any] = {}
        for key, child in value.items():
            if (
                isinstance(key, str)
                and _SECRET_KEY_RE.fullmatch(key)
                and child not in ("", None, [])
            ):
                result[key] = REDACTED
            else:
                result[key] = _redact_surface(child)
        return result
    if isinstance(value, list):
        return [_redact_surface(child) for child in value]
    if isinstance(value, tuple):
        return tuple(_redact_surface(child) for child in value)
    return copy.deepcopy(value)


def _redact_data(value: Any) -> Any:
    return _redact_surface(value)


def _mask_argv(argv: Sequence[object]) -> list[str]:
    return [_redact_text(value) for value in mask_argv(argv)]


def _has_secret_like_component(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    return _SECRET_FILENAME_RE.search(Path(value).name) is not None


def _capability_matches(repository: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    capabilities = repository.get("capabilities")
    if not isinstance(capabilities, list):
        return []
    return [
        item
        for item in capabilities
        if isinstance(item, Mapping) and item.get("adapter_id") == _ADAPTER_ID
    ]


def _selected_capability(repository: Mapping[str, Any]) -> Mapping[str, Any] | None:
    matches = _capability_matches(repository)
    return matches[0] if len(matches) == 1 else None


def _evidence_ids(value: object) -> list[str]:
    if isinstance(value, list):
        records: list[object] = value
    else:
        records = [value]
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


def _capability_evidence_ids(capability: Mapping[str, Any]) -> list[str]:
    result: list[str] = []
    for key in (
        "implementation_evidence",
        "golden_samples",
        "execution_entries",
        "runtime_evidence",
        "device_evidence",
        "evidence_refs",
    ):
        result.extend(_evidence_ids(capability.get(key)))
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


def _blockers(case: Mapping[str, Any]) -> list[str]:
    values = case.get("automation_blockers")
    if not isinstance(values, list):
        return []
    return [item.strip() for item in values if isinstance(item, str) and item.strip()]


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


def _implementation_rules_value() -> ImplementationRules:
    return {
        "schema_version": "1.0",
        "adapter_id": _ADAPTER_ID,
        "target_roots": ["cases_pytest"],
        "allowed_extensions": [".py"],
        "template_ids": [
            "serial_test",
            "reuse_existing_pytest_node",
            "h264_baseline_decode",
        ],
        "fixture_ids": list(_FIXTURE_IDS),
        "config_files": list(_CONFIG_FILES),
        "required_capabilities": list(_REQUIRED_CAPABILITY_FIELDS),
        "golden_sample_patterns": [
            _TARGET_FILE,
            _NODE_ID,
        ],
        "forbidden_actions": [
            "Do not copy a credential, secret, access token, or private configuration.",
            "Do not modify unrelated files or the real repository.",
            "Do not use a shell string, shell=True, or an unintended shell pipeline.",
            "Do not install dependencies, connect to a device, or start another external action without authorization.",
            "Reuse the existing TC_GUI_043 node; do not append another function with the same case ID.",
            "Remove out_043.yuv and independently confirm its absence before_decode; cleanup and absence are separate blocking checks.",
            "Accept out_043.yuv only when the same_run run_id, produced_by_run=true, output path, and non_empty size_bytes are recorded.",
            "Do not treat test -s alone as sufficient evidence for the current output.",
            "Do not treat exit_code 0 alone as sufficient evidence of product success.",
        ],
        "max_files_per_case": 8,
    }


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _normalized_sha256_file(path: Path) -> str | None:
    try:
        text = path.read_bytes().decode("utf-8-sig", errors="strict")
    except (OSError, UnicodeDecodeError):
        return None
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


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
    digest = _canonical_digest({"kind": kind, "value": value})[:16]
    return f"INVALID_{kind.upper()}_{digest}"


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


def _resolved_directory(value: object) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        path = Path(value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return path if path.is_dir() else None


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
    relative = resolved.relative_to(run_root).as_posix()
    return relative or ".", resolved


def _path_is_outside_run(run_root: Path, value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = run_root / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    return not resolved.is_relative_to(run_root)


def _validated_file_hash(
    run_root: Path,
    path_value: object,
    hash_value: object,
) -> tuple[str, Path] | None:
    relative = _run_relative_file(run_root, path_value)
    if relative is None:
        return None
    relative_name, path = relative
    if (
        not isinstance(hash_value, str)
        or _SHA256_RE.fullmatch(hash_value) is None
        or _sha256_file(path) != hash_value
    ):
        return None
    return relative_name, path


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


def _source_paths(repository: Mapping[str, Any]) -> tuple[Path, Path] | None:
    design_value = repository.get("source_design_path")
    test_cases_value = repository.get("source_test_cases_path")
    if not isinstance(design_value, str) or not design_value.strip():
        return None
    if not isinstance(test_cases_value, str) or not test_cases_value.strip():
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
    expected_design = repository.get("source_design_sha256")
    expected_test_cases = repository.get("source_test_cases_sha256")
    if (
        not isinstance(expected_design, str)
        or _SHA256_RE.fullmatch(expected_design) is None
        or not isinstance(expected_test_cases, str)
        or _SHA256_RE.fullmatch(expected_test_cases) is None
    ):
        return False
    return (
        _sha256_file(design_path) == expected_design
        and _normalized_sha256_file(test_cases_path) == expected_test_cases
    )


def _registry_valid(
    repository: Mapping[str, Any],
    capability: Mapping[str, Any],
) -> bool:
    metadata = ADAPTERS_BY_ID[_ADAPTER_ID]
    if repository.get("schema_version") != "1.0":
        return False
    if repository.get("adapter_registry_version") != ADAPTER_REGISTRY_VERSION:
        return False

    declared_versions = repository.get("adapter_versions")
    if not isinstance(declared_versions, list):
        return False
    version_matches = [
        item
        for item in declared_versions
        if isinstance(item, Mapping) and item.get("adapter_id") == _ADAPTER_ID
    ]
    if len(version_matches) != 1:
        return False
    if version_matches[0].get("adapter_version") != metadata.adapter_version:
        return False
    if capability.get("adapter_version") != metadata.adapter_version:
        return False
    if capability.get("support_status") != "ready":
        return False
    if capability.get("missing") != [] or capability.get("conflicting") != []:
        return False
    return True


def _all_capability_records(capability: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    records: list[Mapping[str, Any]] = []
    for key in (
        "implementation_evidence",
        "golden_samples",
        "execution_entries",
        "runtime_evidence",
        "device_evidence",
        "evidence_refs",
    ):
        value = capability.get(key)
        if not isinstance(value, list):
            continue
        records.extend(item for item in value if isinstance(item, Mapping))
    return records


def _selected_sample(
    capability: Mapping[str, Any],
    node_id: str,
) -> Mapping[str, Any] | None:
    samples = capability.get("golden_samples")
    if not isinstance(samples, list):
        return None
    matches = [
        item
        for item in samples
        if isinstance(item, Mapping) and item.get("node_id") == node_id
    ]
    return matches[0] if len(matches) == 1 else None


def _selected_evidence_valid(
    repository: Mapping[str, Any],
    capability: Mapping[str, Any],
    case: Mapping[str, Any],
) -> bool:
    test_data = _mapping(case.get("test_data"))
    if test_data is None:
        return False
    node_id = test_data.get("node_id")
    if node_id != _NODE_ID:
        return False
    sample = _selected_sample(capability, _NODE_ID)
    if sample is None:
        return False
    if sample.get("relative_path") != _TARGET_FILE:
        return False
    fixture_arguments = set(_string_list(sample.get("fixture_arguments")))
    if not set(_FIXTURE_IDS).issubset(fixture_arguments):
        return False

    repository_section = _mapping(repository.get("repository"))
    if repository_section is None:
        return False
    resolved_path = repository_section.get("resolved_path")
    if not isinstance(resolved_path, str):
        return False
    try:
        root = Path(resolved_path).resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    if not root.is_dir():
        return False

    sample_path = _safe_repository_file(root, sample.get("relative_path"))
    sample_hash = sample.get("sha256")
    if (
        sample_path is None
        or not isinstance(sample_hash, str)
        or _SHA256_RE.fullmatch(sample_hash) is None
        or _sha256_file(sample_path) != sample_hash
    ):
        return False

    all_records = _all_capability_records(capability)
    for relative_path in _CONFIG_FILES:
        target = _safe_repository_file(root, relative_path)
        if target is None:
            return False
        expected_hashes = {
            item.get("sha256")
            for item in all_records
            if item.get("relative_path") == relative_path
            and isinstance(item.get("sha256"), str)
        }
        if not expected_hashes:
            return False
        actual_hash = _sha256_file(target)
        if actual_hash is None or any(
            _SHA256_RE.fullmatch(expected_hash) is None
            or expected_hash != actual_hash
            for expected_hash in expected_hashes
        ):
            return False

    execution_entries = capability.get("execution_entries")
    if not isinstance(execution_entries, list):
        return False
    pytest_entries = [
        item
        for item in execution_entries
        if isinstance(item, Mapping)
        and item.get("relative_path") == "pytest.ini"
        and item.get("framework") == "pytest"
        and item.get("executed") is False
    ]
    if len(pytest_entries) != 1:
        return False
    if not isinstance(pytest_entries[0].get("argv"), list):
        return False
    return True


def _actual_source_hashes(context: Mapping[str, Any]) -> dict[str, str] | None:
    repository = _mapping(context.get("repository"))
    if repository is None:
        return None
    source_paths = _source_paths(repository)
    route_path_value = context.get("route_decision_path")
    probe_path_value = context.get("probe_path")
    if source_paths is None or not isinstance(route_path_value, str):
        return None
    if not isinstance(probe_path_value, str):
        return None
    design_path, test_cases_path = source_paths
    try:
        route_path = Path(route_path_value).resolve(strict=True)
        probe_path = Path(probe_path_value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not route_path.is_file() or not probe_path.is_file():
        return None
    hashes = {
        "source_design_sha256": _sha256_file(design_path),
        "source_test_cases_sha256": _normalized_sha256_file(test_cases_path),
        "source_probe_sha256": _sha256_file(probe_path),
        "source_route_sha256": _sha256_file(route_path),
    }
    if any(value is None for value in hashes.values()):
        return None
    return {key: str(value) for key, value in hashes.items()}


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

    source_hashes = _actual_source_hashes(context)
    if source_hashes is None:
        return False
    for key in (
        "source_design_sha256",
        "source_test_cases_sha256",
        "source_probe_sha256",
    ):
        actual_hash = source_hashes[key]
        if decision.get(key) != actual_hash:
            return False
    if decision.get("source_design_sha256") != repository.get(
        "source_design_sha256"
    ):
        return False
    if decision.get("source_test_cases_sha256") != repository.get(
        "source_test_cases_sha256"
    ):
        return False

    validation = _mapping(decision.get("repository_validation"))
    repository_section = _mapping(repository.get("repository"))
    scan = _mapping(repository.get("scan"))
    probe_evidence = repository.get("evidence")
    test_data = _mapping(case.get("test_data"))
    current_head = context.get("current_repository_head")
    current_status = context.get("current_repository_status_digest")
    if (
        validation is None
        or repository_section is None
        or scan is None
        or not isinstance(probe_evidence, list)
        or test_data is None
        or not isinstance(current_head, str)
        or _GIT_REVISION_RE.fullmatch(current_head) is None
        or not isinstance(current_status, str)
        or _SHA256_RE.fullmatch(current_status) is None
    ):
        return False
    validated_head = validation.get("git_head")
    target_head = repository_section.get("git_head")
    case_head = test_data.get("repository_revision")
    target_status = repository_section.get("status_digest")
    checked_directories = {
        item.get("relative_path")
        for item in probe_evidence
        if isinstance(item, Mapping)
        and item.get("content_kind") == "directory"
        and isinstance(item.get("relative_path"), str)
    }
    checked_evidence_ids = _evidence_ids(probe_evidence)
    if (
        validation.get("mode") != "live_verified"
        or validation.get("dirty") is not False
        or validation.get("repository_root")
        != repository_section.get("resolved_path")
        or validated_head != current_head
        or target_head != current_head
        or case_head != current_head
        or target_status != current_status
        or validation.get("status_digest") != current_status
        or validation.get("branch") != repository_section.get("branch")
        or validation.get("checked_file_count")
        != scan.get("files_evidenced")
        or validation.get("checked_directory_count")
        != len(checked_directories)
        or validation.get("checked_evidence_count")
        != len(checked_evidence_ids)
        or validation.get("directories_considered")
        != scan.get("directories_considered")
        or validation.get("files_considered")
        != scan.get("files_considered")
        or validation.get("scope") != _LIVE_VALIDATION_SCOPE
        or validation.get("claim_level") != _LIVE_CLAIM
        or validation.get("not_l2_or_l3") is not True
    ):
        return False

    cases = decision.get("cases")
    case_id = case.get("id")
    if not isinstance(cases, list) or not isinstance(case_id, str):
        return False
    matching_cases = [
        item
        for item in cases
        if isinstance(item, Mapping) and item.get("case_id") == case_id
    ]
    if len(cases) != 1 or len(matching_cases) != 1:
        return False
    summary = _mapping(decision.get("summary"))
    expected_summary = {
        "total": len(cases),
        "routed": sum(
            isinstance(item, Mapping) and item.get("decision") == "routed"
            for item in cases
        ),
        "capability_gap": sum(
            isinstance(item, Mapping)
            and item.get("decision") == "capability_gap"
            for item in cases
        ),
        "blocked": sum(
            isinstance(item, Mapping) and item.get("decision") == "blocked"
            for item in cases
        ),
    }
    if summary is None or dict(summary) != expected_summary:
        return False
    route_case = matching_cases[0]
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
    return True


def _context_is_ready_plan(context: Mapping[str, Any]) -> bool:
    required_context_keys = {
        "route_decision",
        "route_decision_path",
        "probe_path",
        "current_repository_head",
        "current_repository_status_digest",
        "run_root",
    }
    if not required_context_keys.issubset(context):
        return False
    if _resolved_directory(context.get("run_root")) is None:
        return False

    case = _mapping(context.get("case"))
    if case is None or not case:
        return False
    if case.get("automation_status") != "automatable":
        return False
    case_id = case.get("id")
    if not isinstance(case_id, str) or not case_id.strip():
        return False

    routing = _mapping(case.get("routing"))
    if routing is None:
        return False
    if routing.get("test_surface") not in {"scenario", "cli"}:
        return False
    if routing.get("execution_target") != "device":
        return False
    if routing.get("runtime") != "embedded_linux":
        return False

    if context.get("route_kind") != "single":
        return False
    route = _mapping(context.get("route"))
    if route is None:
        return False
    if route.get("framework") != "pytest" or route.get("runner") != "pytest":
        return False
    if route.get("support_status") != "ready":
        return False
    if route.get("test_surface") not in {"scenario", "cli"}:
        return False
    if route.get("execution_target") != "device":
        return False
    if route.get("runtime") != "embedded_linux":
        return False

    repository = _mapping(context.get("repository"))
    if repository is None:
        return False
    selected = _selected_capability(repository)
    supplied_capability = _mapping(context.get("capability"))
    if selected is None or supplied_capability is None:
        return False
    if dict(supplied_capability) != dict(selected):
        return False
    if not _registry_valid(repository, selected):
        return False
    if not _source_hashes_valid(repository):
        return False
    if not _selected_evidence_valid(repository, selected, case):
        return False
    if not _route_decision_valid(context, repository):
        return False

    repository_section = _mapping(repository.get("repository"))
    test_data = _mapping(case.get("test_data"))
    if repository_section is None or test_data is None:
        return False
    target_revision = repository_section.get("git_head")
    case_revision = test_data.get("repository_revision")
    return (
        isinstance(target_revision, str)
        and _GIT_REVISION_RE.fullmatch(target_revision) is not None
        and case_revision == target_revision
    )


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
    on_missing: str = "blocked",
) -> VerificationStep:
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


def _verification_plan_value(context: Mapping[str, Any]) -> list[VerificationStep]:
    if not _context_is_ready_plan(context):
        return []
    case = _mapping(context["case"])
    if case is None:
        return []
    test_data = _mapping(case.get("test_data"))
    if test_data is None:
        return []
    node_id = test_data.get("node_id")
    output_file = test_data.get("output_file")
    if node_id != _NODE_ID or output_file != "out_043.yuv":
        return []

    output_evidence = (
        f"Bind {output_file} to the current_run run_id and require "
        "produced_by_run=true with a non_empty size_bytes value."
    )
    return [
        _verification_step(
            step_id="L0-contract",
            level="L0",
            argv=[],
            cwd=".",
            timeout_seconds=10,
            preconditions=[
                "Confirm design, test_cases, probe, and route hashes still match the frozen inputs.",
                "Confirm one automatable routed ready pytest case and exactly one existing TC_GUI_043 node.",
                f"Confirm the selected sample {_TARGET_FILE} and pytest.ini hashes match the probe.",
            ],
            artifacts=[
                "reports/L0-input-bindings.json",
            ],
            env={
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        ),
        _verification_step(
            step_id="L1-syntax",
            level="L1",
            argv=[
                "python",
                "-B",
                "-c",
                (
                    "__import__('py_compile').compile("
                    "'controlled-repository/TC_GUI_043.py', "
                    "cfile='cache/TC_GUI_043.pyc', doraise=True)"
                ),
            ],
            cwd=".",
            timeout_seconds=30,
            preconditions=[
                "Create a final controlled copy outside the real repository.",
                "Record its SHA-256 digest before syntax validation.",
            ],
            artifacts=[
                "TC_GUI_043.final.sha256",
                "cache/TC_GUI_043.pyc",
            ],
            env={
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPYCACHEPREFIX": "cache",
            },
        ),
        _verification_step(
            step_id="L2-collect",
            level="L2",
            argv=[
                "python",
                "-B",
                "-m",
                "pytest",
                _NODE_ID,
                "-m",
                "serial_test",
                "--collect-only",
                "--log-dir",
                "logs",
                "--junitxml",
                "TC_GUI_043.junit.xml",
                "-p",
                "no:cacheprovider",
            ],
            cwd="controlled-repository",
            timeout_seconds=120,
            preconditions=[
                "Use an approved Python environment containing pytest, pyserial, fw_pytest, and base_utils.",
                "Load the real conftest from the controlled copy and collect only the unique TC_GUI_043 node.",
                "Keep logs, reports, cache, bytecode, and JUnit output inside the current run output.",
                "Remove out_043.yuv and independently confirm absence before_decode.",
                output_evidence,
            ],
            artifacts=[
                "logs",
                "reports",
                "cache",
                "TC_GUI_043.junit.xml",
            ],
            env={
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPYCACHEPREFIX": "cache",
                "FW_PYTEST_REPORT_DIR": "reports",
            },
        ),
        _verification_step(
            step_id="L3-device",
            level="L3",
            argv=[
                "python",
                "-B",
                "-m",
                "pytest",
                _NODE_ID,
                "-m",
                "serial_test",
                "--serial-config",
                "approved-serial-config.yaml",
                "--log-dir",
                "logs",
                "--junitxml",
                "TC_GUI_043.junit.xml",
                "-p",
                "no:cacheprovider",
            ],
            cwd="controlled-repository",
            timeout_seconds=300,
            preconditions=[
                "Obtain explicit authorization for the fixed device, serial port, NFS, and build image.",
                "Freeze Build ID, board identity, sample binary hash, input bitstream hash, and serial config hash.",
                "Remove out_043.yuv and independently confirm absence before_decode; cleanup failure blocks decode.",
                output_evidence,
                "Capture setup, decode, teardown, JUnit, serial fragments, and output metadata in the current run.",
            ],
            artifacts=[
                "logs",
                "reports",
                "cache",
                "TC_GUI_043.junit.xml",
                "TC_GUI_043.yuv.evidence.json",
            ],
            env={
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPYCACHEPREFIX": "cache",
                "FW_PYTEST_REPORT_DIR": "reports",
            },
        ),
    ]


def _safe_optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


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


def _coordinate_values(
    raw: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    context = _mapping(raw.get("execution_context"))
    case = _mapping(context.get("case")) if context is not None else None
    case_value = case.get("id") if case is not None else None
    contract_value = raw.get("contract_id")
    vector_value = raw.get("vector_id")
    side_value = raw.get("side")
    level_value = raw.get("level")
    attempt_value = raw.get("attempt")
    context_route_kind = (
        context.get("route_kind") if context is not None else None
    )

    errors: list[str] = []
    if case is None:
        errors.append("case_missing")
    elif case_value is None:
        errors.append("case_id_missing")
    elif not _valid_identifier(case_value):
        errors.append("case_id_invalid")
    if contract_value is None:
        errors.append("contract_id_missing")
    elif not _valid_identifier(contract_value):
        errors.append("contract_id_invalid")
    if vector_value is None:
        errors.append("vector_id_missing")
    elif not _valid_identifier(vector_value):
        errors.append("vector_id_invalid")
    if side_value not in {"js", "native", "single"}:
        errors.append("side_invalid")
    if context_route_kind is None:
        errors.append("route_kind_missing")
    elif context_route_kind not in {"single", "dual"}:
        errors.append("route_kind_invalid")
    elif context_route_kind == "dual":
        errors.append("route_kind_dual_not_implemented")
    elif context_route_kind == "single" and side_value != "single":
        errors.append("side_route_kind_mismatch")
    if level_value not in {"L0", "L1", "L2", "L3"}:
        errors.append("level_invalid")
    if (
        not isinstance(attempt_value, int)
        or isinstance(attempt_value, bool)
        or not 1 <= attempt_value <= 100
    ):
        errors.append("attempt_invalid")

    case_id = (
        str(case_value)
        if isinstance(case_value, str) and _valid_identifier(case_value)
        else _invalid_identifier("case", case_value)
    )
    contract_id = (
        str(contract_value)
        if isinstance(contract_value, str) and _valid_identifier(contract_value)
        else _invalid_identifier("contract", contract_value)
    )
    vector_id = (
        str(vector_value)
        if isinstance(vector_value, str) and _valid_identifier(vector_value)
        else _invalid_identifier("vector", vector_value)
    )
    side = side_value if side_value in {"js", "native", "single"} else "single"
    level = (
        level_value if level_value in {"L0", "L1", "L2", "L3"} else "L0"
    )
    attempt = (
        attempt_value
        if isinstance(attempt_value, int)
        and not isinstance(attempt_value, bool)
        and 1 <= attempt_value <= 100
        else 1
    )
    route_kind = context_route_kind
    if route_kind not in {"single", "dual"}:
        route_kind = "single"
    return (
        {
            "case_id": case_id,
            "contract_id": contract_id,
            "vector_id": vector_id,
            "side": side,
            "level": level,
            "attempt": attempt,
            "route_kind": route_kind,
            "signature": {
                "case_id": case_value,
                "contract_id": contract_value,
                "vector_id": vector_value,
                "side": side_value,
                "level": level_value,
                "attempt": attempt_value,
            },
        },
        errors,
    )


def _result_id(
    case_id: str,
    contract_id: str,
    vector_id: str,
    side: str,
    level: str,
    attempt: int,
) -> str:
    payload = json.dumps(
        [case_id, contract_id, vector_id, side, level, attempt],
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return "VR-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _invalid_result_id(
    coordinates: Mapping[str, Any],
    errors: Sequence[str],
) -> str:
    payload = {
        "coordinates": coordinates.get("signature"),
        "errors": list(errors),
    }
    return "VR-" + _canonical_digest(payload)[:24]


def _required_log_paths(
    raw: Mapping[str, Any],
    run_root: Path,
) -> tuple[dict[str, str], tuple[str, str, str] | None]:
    relative_paths: dict[str, str] = {}
    for key in ("stdout_path", "stderr_path", "xml_path"):
        value = raw.get(key)
        if not isinstance(value, str) or not value:
            return relative_paths, (
                "not_run",
                "evidence_stdout_stderr_junit_missing",
                "Raw stdout, stderr, and JUnit evidence are all required.",
            )
        if _has_secret_like_component(value):
            return {}, (
                "blocked",
                "evidence_secret_like_filename_blocked",
                "A secret-like evidence filename was rejected instead of persisted.",
            )
        if _path_is_outside_run(run_root, value):
            return relative_paths, (
                "blocked",
                "evidence_stdout_stderr_junit_outside_run",
                "A required evidence path resolves outside the current run root.",
            )
        resolved = _run_relative_file(run_root, value)
        if resolved is None:
            return relative_paths, (
                "not_run",
                "evidence_stdout_stderr_junit_missing",
                "Raw stdout, stderr, or JUnit evidence is missing.",
            )
        relative_paths[key] = resolved[0]
    return relative_paths, None


def _normalised_attachments(
    raw: Mapping[str, Any],
    run_root: Path,
) -> tuple[list[dict[str, Any]], str | None]:
    values = raw.get("attachments")
    if not isinstance(values, list):
        return [], "attachment_invalid_run_path_or_hash"
    attachments: list[dict[str, Any]] = []
    for value in values:
        attachment = _mapping(value)
        if attachment is None:
            return [], "attachment_invalid_run_path_or_hash"
        kind = attachment.get("kind")
        path_value = attachment.get("path")
        hash_value = attachment.get("sha256")
        if not isinstance(kind, str) or not kind:
            return [], "attachment_invalid_run_path_or_hash"
        if _has_secret_like_component(path_value):
            return [], "attachment_secret_like_filename_blocked"
        if _path_is_outside_run(run_root, path_value):
            return [], "attachment_invalid_run_path_or_hash"
        resolved = _validated_file_hash(run_root, path_value, hash_value)
        if resolved is None:
            return [], "attachment_invalid_run_path_or_hash"
        redacted = _redact_data(dict(attachment))
        if not isinstance(redacted, dict):
            return [], "attachment_invalid_run_path_or_hash"
        redacted["path"] = resolved[0]
        attachments.append(redacted)
    return attachments, None


def _artifact_matrix_failure(
    raw: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    artifacts = _mapping(execution_evidence.get("artifacts"))
    expected_keys = {"stdout", "stderr", "junit"}
    if artifacts is None or set(artifacts) != expected_keys:
        return "evidence_artifact_hash_matrix_invalid"
    resolved_paths: set[Path] = set()
    for artifact_name, raw_key in (
        ("stdout", "stdout_path"),
        ("stderr", "stderr_path"),
        ("junit", "xml_path"),
    ):
        record = _mapping(artifacts.get(artifact_name))
        if record is None:
            return "evidence_artifact_hash_matrix_invalid"
        record_path = record.get("path")
        if _has_secret_like_component(record_path):
            return "evidence_artifact_secret_like_filename_blocked"
        validated = _validated_file_hash(
            run_root,
            record_path,
            record.get("sha256"),
        )
        raw_resolved = _run_relative_file(run_root, raw.get(raw_key))
        if (
            validated is None
            or raw_resolved is None
            or validated[1] != raw_resolved[1]
        ):
            return "evidence_artifact_hash_matrix_invalid"
        resolved_paths.add(validated[1])
    if len(resolved_paths) != 3:
        return "evidence_artifact_stdout_stderr_junit_shared"
    return None


def _local_xml_name(tag: object) -> str:
    return str(tag).rsplit("}", 1)[-1]


def _xml_nonnegative_int(value: object) -> int | None:
    if not isinstance(value, str) or not value.isdigit():
        return None
    return int(value)


def _successful_junit_failure(xml_path: Path) -> str | None:
    parser = DefusedET.DefusedXMLParser(
        forbid_dtd=True,
        forbid_entities=True,
        forbid_external=True,
    )
    try:
        root = ET.fromstring(xml_path.read_bytes(), parser=parser)
    except (
        DefusedXmlException,
        ET.ParseError,
        LookupError,
        OSError,
        UnicodeError,
        ValueError,
    ):
        return "junit_xml_safe_successful_unique_target_required"

    suites = [
        element
        for element in root.iter()
        if _local_xml_name(element.tag) == "testsuite"
    ]
    testcases = [
        element
        for element in root.iter()
        if _local_xml_name(element.tag) == "testcase"
    ]
    failures = [
        element
        for element in root.iter()
        if _local_xml_name(element.tag) == "failure"
    ]
    errors = [
        element
        for element in root.iter()
        if _local_xml_name(element.tag) == "error"
    ]
    skipped = [
        element
        for element in root.iter()
        if _local_xml_name(element.tag) == "skipped"
    ]
    if not suites:
        return "junit_xml_safe_successful_unique_target_required"

    totals = [0, 0, 0, 0]
    for suite in suites:
        values = [
            _xml_nonnegative_int(suite.get("tests")),
            _xml_nonnegative_int(suite.get("failures")),
            _xml_nonnegative_int(suite.get("errors")),
            _xml_nonnegative_int(suite.get("skipped", "0")),
        ]
        if any(value is None for value in values):
            return "junit_xml_safe_successful_unique_target_required"
        for index, value in enumerate(values):
            assert value is not None
            totals[index] += value

    node_parts = _NODE_ID.rsplit("::", 2)
    if len(node_parts) != 3:
        return "junit_xml_safe_successful_unique_target_required"
    expected_class, expected_name = node_parts[1], node_parts[2]
    target_cases = [
        testcase
        for testcase in testcases
        if testcase.get("classname") == expected_class
        and testcase.get("name") == expected_name
    ]
    if (
        totals[0] != 1
        or totals[1] != 0
        or totals[2] != 0
        or totals[3] != 0
        or len(testcases) != totals[0]
        or len(target_cases) != 1
        or failures
        or errors
        or skipped
    ):
        return "junit_xml_safe_successful_unique_target_required"
    return None


def _record_file_relative(
    record: object,
    run_root: Path,
) -> tuple[str, Path] | None:
    item = _mapping(record)
    if item is None or _has_secret_like_component(item.get("path")):
        return None
    return _validated_file_hash(
        run_root,
        item.get("path"),
        item.get("sha256"),
    )


def _manifest_events_failure(
    payload: Mapping[str, Any],
    raw: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    events = payload.get("events")
    if not isinstance(events, list) or len(events) != 3:
        return "run_manifest_event_evidence_invalid"
    expected = [
        (1, "setup"),
        (2, "decode"),
        (3, "teardown"),
    ]
    event_paths: dict[str, set[str]] = {}
    for event, (sequence, phase) in zip(events, expected, strict=True):
        item = _mapping(event)
        if item is None:
            return "run_manifest_event_evidence_invalid"
        evidence = item.get("evidence")
        if (
            item.get("sequence") != sequence
            or item.get("phase") != phase
            or item.get("status") != "succeeded"
            or not isinstance(evidence, list)
            or not evidence
        ):
            return "run_manifest_event_evidence_invalid"
        paths: set[str] = set()
        for record in evidence:
            validated = _record_file_relative(record, run_root)
            if validated is None:
                return "run_manifest_event_evidence_invalid"
            paths.add(validated[0])
        event_paths[phase] = paths

    attachment_paths = {
        validated[0]
        for attachment in raw.get("attachments", [])
        if isinstance(attachment, Mapping)
        for validated in [_run_relative_file(run_root, attachment.get("path"))]
        if validated is not None
    }
    output = _mapping(execution_evidence.get("output"))
    teardown = _mapping(execution_evidence.get("teardown"))
    if output is None or teardown is None:
        return "run_manifest_event_evidence_invalid"
    stdout_path = _run_relative_file(run_root, raw.get("stdout_path"))
    output_path = _run_relative_file(run_root, output.get("path"))
    teardown_path = _run_relative_file(
        run_root,
        teardown.get("evidence_path"),
    )
    if (
        not attachment_paths
        or not attachment_paths.issubset(event_paths["setup"])
        or stdout_path is None
        or output_path is None
        or {stdout_path[0], output_path[0]}
        - event_paths["decode"]
        or teardown_path is None
        or teardown_path[0] not in event_paths["teardown"]
    ):
        return "run_manifest_event_evidence_invalid"
    return None


def _run_manifest_failure(
    raw: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    record = _mapping(execution_evidence.get("run_manifest"))
    if record is None:
        return "run_manifest_missing_or_invalid"
    validated = _record_file_relative(record, run_root)
    if validated is None:
        return "run_manifest_missing_or_hash_invalid"
    manifest_relative, manifest_path = validated
    evidence_paths = {
        relative
        for value in raw.get("evidence_paths", [])
        if isinstance(value, str)
        for resolved in [_run_relative_file(run_root, value)]
        if resolved is not None
        for relative in [resolved[0]]
    }
    if manifest_relative not in evidence_paths:
        return "run_manifest_not_bound_to_evidence_paths"
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return "run_manifest_malformed"
    if not isinstance(payload, Mapping):
        return "run_manifest_malformed"

    context = _mapping(raw.get("execution_context"))
    case = _mapping(context.get("case")) if context is not None else None
    output = _mapping(execution_evidence.get("output"))
    if context is None or case is None or output is None:
        return "run_manifest_or_output_binding_mismatch"
    if (
        payload.get("schema_version") != "1.0"
        or payload.get("run_id") != execution_evidence.get("run_id")
        or payload.get("case_id") != case.get("id")
        or payload.get("argv") != raw.get("argv")
        or payload.get("cwd") != raw.get("cwd")
        or payload.get("started_at") != raw.get("started_at")
        or payload.get("finished_at") != raw.get("finished_at")
        or payload.get("source_revision") != raw.get("source_revision")
        or payload.get("environment_fingerprint")
        != raw.get("environment_fingerprint")
        or payload.get("source_bindings") != execution_evidence.get("binding")
        or payload.get("artifacts") != execution_evidence.get("artifacts")
        or payload.get("output") != output
        or payload.get("serial_attachments") != raw.get("attachments")
    ):
        return "run_manifest_or_output_binding_mismatch"
    return _manifest_events_failure(
        payload,
        raw,
        execution_evidence,
        run_root,
    )


def _bound_design_case(context: Mapping[str, Any]) -> Mapping[str, Any] | None:
    repository = _mapping(context.get("repository"))
    if repository is None:
        return None
    source_paths = _source_paths(repository)
    if source_paths is None:
        return None
    design_path, _test_cases_path = source_paths
    try:
        design = load_document(design_path)
    except (ContractError, OSError, RuntimeError):
        return None
    cases = design.get("test_cases")
    case = _mapping(context.get("case"))
    if not isinstance(cases, list) or case is None:
        return None
    matches = [
        item
        for item in cases
        if isinstance(item, Mapping) and item.get("id") == case.get("id")
    ]
    return matches[0] if len(matches) == 1 else None


def _design_case_failure(context: Mapping[str, Any]) -> str | None:
    case = _mapping(context.get("case"))
    design_case = _bound_design_case(context)
    if design_case is None or case is None:
        return "execution_case_design_binding_missing"
    if dict(case) != dict(design_case):
        return "execution_case_design_semantic_mismatch"
    return None


def _success_marker_failure(
    raw: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    attachments: Sequence[Mapping[str, Any]],
    run_root: Path,
) -> str | None:
    stdout_path = _run_relative_file(run_root, raw.get("stdout_path"))
    if stdout_path is None:
        return "serial_device_success_markers_invalid"
    try:
        stdout = stdout_path[1].read_text(
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return "serial_device_success_markers_invalid"
    if any(marker not in stdout for marker in _SUCCESS_MARKERS):
        return "stdout_success_markers_missing"

    output = _mapping(execution_evidence.get("output"))
    teardown = _mapping(execution_evidence.get("teardown"))
    output_path = (
        _run_relative_file(run_root, output.get("path"))
        if output is not None
        else None
    )
    teardown_path = (
        _run_relative_file(run_root, teardown.get("evidence_path"))
        if teardown is not None
        else None
    )
    if output is None or output_path is None or teardown_path is None:
        return "serial_device_success_markers_invalid"
    try:
        teardown_text = teardown_path[1].read_text(
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return "serial_device_success_markers_invalid"
    if "TEARDOWN_OK" not in teardown_text:
        return "teardown_success_marker_missing"

    actual_size = output_path[1].stat().st_size
    actual_hash = _sha256_file(output_path[1])
    for attachment in attachments:
        if attachment.get("kind") not in {
            "serial",
            "serial_log",
            "device",
            "device_log",
        }:
            continue
        path_value = attachment.get("path")
        serial_path = _run_relative_file(run_root, path_value)
        if serial_path is None:
            continue
        try:
            serial_text = serial_path[1].read_text(
                encoding="utf-8",
                errors="replace",
            )
        except OSError:
            continue
        if any(marker not in serial_text for marker in _SUCCESS_MARKERS):
            continue
        device_paths = [
            value.strip()
            for value in re.findall(
                r"(?m)^DEVICE_PATH:(.+)$",
                serial_text,
            )
        ]
        device_sizes = [
            value.strip()
            for value in re.findall(
                r"(?m)^DEVICE_SIZE:(.+)$",
                serial_text,
            )
        ]
        device_hashes = [
            value.strip()
            for value in re.findall(
                r"(?m)^DEVICE_SHA256:(.+)$",
                serial_text,
            )
        ]
        if (
            device_paths == [output.get("device_path")]
            and len(device_sizes) == 1
            and device_sizes[0].isdigit()
            and int(device_sizes[0]) == actual_size
            and output.get("device_size_bytes") == actual_size
            and device_hashes == [actual_hash]
            and output.get("device_sha256") == actual_hash
        ):
            return None
    return "serial_device_success_markers_invalid"


def _audit_problems(
    raw: Mapping[str, Any],
) -> tuple[str | None, int, list[str]]:
    errors: list[str] = []
    device_id = raw.get("device_id_masked")
    if (
        not isinstance(device_id, str)
        or not device_id
        or "*" not in device_id
        or len(device_id) > 128
    ):
        errors.append("device_id_masked_invalid")
    retry_count = raw.get("retry_count")
    if (
        not isinstance(retry_count, int)
        or isinstance(retry_count, bool)
        or not 0 <= retry_count <= 100
    ):
        errors.append("retry_count_invalid")
        retry = 0
    else:
        retry = retry_count
    return (
        _redact_text(device_id) if isinstance(device_id, str) else None,
        retry,
        errors,
    )


def _source_binding_failure(
    context: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
) -> str | None:
    actual_hashes = _actual_source_hashes(context)
    binding = _mapping(execution_evidence.get("binding"))
    if actual_hashes is None or binding is None:
        return "source_binding_invalid"
    if set(binding) != _SOURCE_BINDING_KEYS:
        return "source_binding_invalid"
    for key, actual_hash in actual_hashes.items():
        item = _mapping(binding.get(key))
        if item is None or set(item) != {"expected", "observed"}:
            return "source_binding_invalid"
        expected = item.get("expected")
        observed = item.get("observed")
        if (
            not isinstance(expected, str)
            or _SHA256_RE.fullmatch(expected) is None
            or not isinstance(observed, str)
            or _SHA256_RE.fullmatch(observed) is None
            or expected != actual_hash
            or observed != actual_hash
        ):
            return "source_binding_invalid"
    return None


def _declared_output_identity(
    case: Mapping[str, Any],
) -> tuple[str, str] | None:
    test_data = _mapping(case.get("test_data"))
    if test_data is None:
        return None
    work_dir = test_data.get("default_work_dir")
    output_file = test_data.get("output_file")
    if (
        not isinstance(work_dir, str)
        or not work_dir
        or not PurePosixPath(work_dir).is_absolute()
        or not isinstance(output_file, str)
        or not output_file
        or PurePosixPath(output_file).name != output_file
    ):
        return None
    return output_file, str(PurePosixPath(work_dir) / output_file)


def _output_failure(
    context: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    output = _mapping(execution_evidence.get("output"))
    case = _mapping(context.get("case"))
    if output is None or case is None:
        return "product_output_archive_yuv_missing"
    identity = _declared_output_identity(case)
    if identity is None:
        return "product_output_declared_identity_invalid"
    output_file, device_path = identity
    path_value = output.get("path")
    if _path_is_outside_run(run_root, path_value):
        return "product_output_archive_outside_run_path"
    resolved = _run_relative_file(run_root, path_value)
    if resolved is None:
        return "product_output_archive_yuv_missing"
    relative_name, output_path = resolved
    if (
        output.get("kind") != "yuv"
        or output.get("device_path") != device_path
        or output.get("archive_filename") != output_file
        or output_path.name != output_file
        or PurePath(relative_name).name != output_file
    ):
        return "product_output_archive_filename_device_path_invalid"
    actual_size = output_path.stat().st_size
    actual_hash = _sha256_file(output_path)
    if (
        actual_size <= 0
        or output.get("size_bytes") != actual_size
        or output.get("device_size_bytes") != actual_size
    ):
        return "output_empty_or_size_mismatch"
    if (
        not isinstance(output.get("sha256"), str)
        or _SHA256_RE.fullmatch(str(output.get("sha256"))) is None
        or output.get("sha256") != actual_hash
        or output.get("device_sha256") != actual_hash
    ):
        return "output_hash_mismatch"
    known_custody_hashes = set(_actual_source_hashes(context).values())
    adapter_hash = _sha256_file(Path(__file__).resolve())
    if adapter_hash is not None:
        known_custody_hashes.add(adapter_hash)
    artifacts = _mapping(execution_evidence.get("artifacts"))
    if artifacts is not None:
        for key in ("stdout", "stderr", "junit"):
            record = _mapping(artifacts.get(key))
            if record is not None and isinstance(record.get("sha256"), str):
                known_custody_hashes.add(str(record.get("sha256")))
    for group_name, path_key in (
        ("build", "evidence_path"),
        ("input", "evidence_path"),
        ("sample", "evidence_path"),
        ("config", "serial_config_path"),
        ("authorization", "evidence_path"),
        ("teardown", "evidence_path"),
    ):
        group = _mapping(execution_evidence.get(group_name))
        if group is None or not isinstance(group.get("sha256"), str):
            continue
        validated = _validated_file_hash(
            run_root,
            group.get(path_key),
            group.get("sha256"),
        )
        if validated is not None:
            known_custody_hashes.add(str(group.get("sha256")))
    if actual_hash in known_custody_hashes:
        return "product_output_source_or_custody_bytes_reuse"
    run_id = execution_evidence.get("run_id")
    if (
        output.get("produced_by_run") is not True
        or output.get("existed_before") is not False
        or output.get("exists_after") is not True
        or not isinstance(output.get("run_id"), str)
        or not isinstance(run_id, str)
        or output.get("run_id") != run_id
    ):
        return "stale_output_not_produced_by_current_run"
    return None


def _group_evidence_failure(
    execution_evidence: Mapping[str, Any],
    case: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    build = _mapping(execution_evidence.get("build"))
    input_evidence = _mapping(execution_evidence.get("input"))
    sample = _mapping(execution_evidence.get("sample"))
    config = _mapping(execution_evidence.get("config"))
    authorization = _mapping(execution_evidence.get("authorization"))
    teardown = _mapping(execution_evidence.get("teardown"))
    if any(
        item is None
        for item in (
            build,
            input_evidence,
            sample,
            config,
            authorization,
            teardown,
        )
    ):
        return "l3_build_input_sample_config_authorization_teardown_missing"
    test_data = _mapping(case.get("test_data"))
    target_object = _mapping(case.get("target_object"))
    if test_data is None or target_object is None:
        return "l3_build_input_sample_config_authorization_teardown_missing"
    if not isinstance(build.get("build_id"), str) or not build.get("build_id"):
        return "l3_build_evidence_invalid"
    if _validated_file_hash(
        run_root,
        build.get("evidence_path"),
        build.get("sha256"),
    ) is None:
        return "l3_build_evidence_invalid"
    if (
        input_evidence.get("bitstream")
        != test_data.get("input_bitstream")
        or _validated_file_hash(
            run_root,
            input_evidence.get("evidence_path"),
            input_evidence.get("sha256"),
        )
        is None
    ):
        return "l3_input_bitstream_evidence_invalid"
    if (
        sample.get("binary") != target_object.get("identifier")
        or _validated_file_hash(
            run_root,
            sample.get("evidence_path"),
            sample.get("sha256"),
        )
        is None
    ):
        return "l3_sample_binary_evidence_invalid"
    if _validated_file_hash(
        run_root,
        config.get("serial_config_path"),
        config.get("sha256"),
    ) is None:
        return "l3_config_evidence_invalid"
    if (
        authorization.get("device") is not True
        or authorization.get("serial") is not True
        or authorization.get("nfs") is not True
        or _validated_file_hash(
            run_root,
            authorization.get("evidence_path"),
            authorization.get("sha256"),
        )
        is None
    ):
        return "l3_authorization_evidence_invalid"
    if (
        teardown.get("attempted") is not True
        or teardown.get("succeeded") is not True
        or _validated_file_hash(
            run_root,
            teardown.get("evidence_path"),
            teardown.get("sha256"),
        )
        is None
    ):
        return "l3_teardown_evidence_invalid"
    return None


def _normalised_failure_class(
    verdict: str,
    requested: object,
) -> str | None:
    if verdict == "test_failed":
        if requested in _TEST_FAILURE_CLASSES:
            return str(requested)
        return "test_code_error"
    if verdict == "infrastructure_failed":
        if requested in _INFRA_FAILURE_CLASSES:
            return str(requested)
        return "unknown"
    return None


def _result_with_verdict(
    result: AdapterResult,
    *,
    verdict: str,
    failure_class: str | None,
    reason_code: str | None,
    observed: str | None = None,
) -> AdapterResult:
    result["verdict"] = verdict
    result["failure_class"] = failure_class
    result["reason_code"] = reason_code
    if observed:
        result["observed"] = observed
    return result


def _optional_run_evidence(
    raw: Mapping[str, Any],
    run_root: Path,
) -> tuple[list[str], str | None]:
    result: list[str] = []
    values = raw.get("evidence_paths")
    if values is None:
        return result, None
    if not isinstance(values, list):
        return result, "evidence_paths_invalid"
    for value in values:
        if _has_secret_like_component(value):
            return result, "evidence_secret_like_filename_blocked"
        if _path_is_outside_run(run_root, value):
            return result, "evidence_path_outside_run"
        resolved = _run_relative_file(run_root, value)
        if resolved is not None:
            result.append(resolved[0])
    return _unique_strings(result), None


def _normalise_result_value(raw: Mapping[str, Any]) -> AdapterResult:
    context = _mapping(raw.get("execution_context"))
    case = _mapping(context.get("case")) if context is not None else None
    capability = (
        _mapping(context.get("capability")) if context is not None else None
    )
    coordinates, coordinate_errors = _coordinate_values(raw)

    raw_argv = raw.get("argv")
    argv = _mask_argv(raw_argv) if isinstance(raw_argv, list) else []
    cwd_value = raw.get("cwd")
    cwd = _redact_text(cwd_value) if isinstance(cwd_value, str) else ""
    command: dict[str, Any] = {}
    if argv:
        command["argv"] = argv
    if cwd:
        command["cwd"] = cwd

    result_id = (
        _result_id(
            coordinates["case_id"],
            coordinates["contract_id"],
            coordinates["vector_id"],
            coordinates["side"],
            coordinates["level"],
            coordinates["attempt"],
        )
        if not coordinate_errors
        else _invalid_result_id(coordinates, coordinate_errors)
    )
    source_revision = _safe_optional_string(raw.get("source_revision"))
    environment_fingerprint = _safe_optional_string(
        raw.get("environment_fingerprint")
    )
    expected = _safe_optional_string(raw.get("expected"))
    observed = _safe_optional_string(raw.get("observed"))
    result: AdapterResult = {
        "schema_version": "1.0",
        "result_id": result_id,
        "adapter_id": _ADAPTER_ID,
        "route_kind": str(coordinates["route_kind"]),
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
        "started_at": (
            _redact_text(started_at)
            if (started_at := _safe_optional_string(raw.get("started_at")))
            is not None
            else None
        ),
        "finished_at": (
            _redact_text(finished_at)
            if (finished_at := _safe_optional_string(raw.get("finished_at")))
            is not None
            else None
        ),
        "stdout_path": None,
        "stderr_path": None,
        "xml_path": None,
        "attachments": [],
        "evidence_paths": [],
        "source_revision": source_revision or "UNKNOWN",
        "environment_fingerprint": environment_fingerprint or "unknown",
        "expected": (
            _redact_text(expected)
            if expected is not None
            else "Case-specific expected outcome"
        ),
        "observed": (
            _redact_text(observed)
            if observed is not None
            else "No observation supplied"
        ),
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

    raw_cwd = raw.get("cwd")
    cwd_relative = _run_relative_directory(run_root, raw_cwd)
    if cwd_relative is None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="cwd_missing_outside_or_symlink_escape",
            observed=(
                "The command cwd is missing, contains '..', or does not resolve "
                "to an existing directory inside the current run root."
            ),
        )
    result["cwd"] = cwd_relative[0]
    result["command"]["cwd"] = cwd_relative[0]

    required_logs, log_problem = _required_log_paths(raw, run_root)
    for key, relative in required_logs.items():
        result[key] = relative
    result["evidence_paths"] = _unique_strings(required_logs.values())
    if log_problem is not None:
        verdict, reason_code, text = log_problem
        return _result_with_verdict(
            result,
            verdict=verdict,
            failure_class=None,
            reason_code=reason_code,
            observed=text,
        )

    attachments, attachment_problem = _normalised_attachments(raw, run_root)
    result["attachments"] = attachments
    device_id, retry_count, audit_errors = _audit_problems(raw)
    result["device_id_masked"] = device_id
    result["retry_count"] = retry_count
    if attachment_problem is not None:
        audit_errors.append(attachment_problem)
    if audit_errors:
        result["audit_errors"] = audit_errors
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="audit_metadata_invalid",
            observed="Invalid audit metadata: " + ", ".join(audit_errors),
        )

    optional_evidence, optional_problem = _optional_run_evidence(raw, run_root)
    if optional_problem is not None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=optional_problem,
            observed=(
                "An optional evidence path contains a secret-like filename or "
                "resolves outside the current run root."
            ),
        )
    result["evidence_paths"] = _unique_strings(
        [*result["evidence_paths"], *optional_evidence]
    )

    execution_evidence = _mapping(raw.get("execution_evidence"))
    if execution_evidence is None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="raw_execution_evidence_missing",
            observed="Raw execution metadata is missing.",
        )
    cleanup = _mapping(execution_evidence.get("cleanup"))
    if (
        cleanup is None
        or cleanup.get("requested") is not True
        or cleanup.get("confirmed") is not True
    ):
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="stale_output_cleanup_failed",
            observed="Stale output removal or absence confirmation did not succeed.",
        )

    classification = _mapping(raw.get("adapter_classification")) or {}
    kind = classification.get("kind")
    requested_failure_class = classification.get("failure_class")
    requested_reason_value = _safe_optional_string(
        classification.get("reason_code")
    )
    requested_reason = (
        _redact_text(requested_reason_value)
        if requested_reason_value is not None
        else None
    )

    if kind in {"dependency_missing", "toolchain_missing"}:
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class="toolchain_missing",
            reason_code=requested_reason or "missing_target_dependencies",
        )
    if kind == "timeout":
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class="timeout",
            reason_code=requested_reason or "command_timeout",
        )
    if kind in {"collection_failed", "test_assertion_failed"}:
        return _result_with_verdict(
            result,
            verdict="test_failed",
            failure_class=_normalised_failure_class(
                "test_failed",
                requested_failure_class,
            ),
            reason_code=requested_reason,
        )
    if kind == "product_assertion_failed":
        return _result_with_verdict(
            result,
            verdict="product_failed",
            failure_class=None,
            reason_code=None,
        )
    if kind == "precondition_failed":
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=requested_reason or "execution_precondition_failed",
        )
    if kind == "stale_output":
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=(
                requested_reason or "stale_output_not_produced_by_current_run"
            ),
            observed="The observed YUV was not produced by the current run.",
        )
    if kind == "empty_output":
        return _result_with_verdict(
            result,
            verdict="test_failed",
            failure_class=_normalised_failure_class(
                "test_failed",
                requested_failure_class or "test_data_error",
            ),
            reason_code=requested_reason or "output_empty_or_size_zero",
        )
    if kind == "unknown" or (
        isinstance(raw.get("exit_code"), int) and raw.get("exit_code") != 0
    ):
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class=_normalised_failure_class(
                "infrastructure_failed",
                requested_failure_class or "unknown",
            ),
            reason_code=requested_reason or "unclassified_execution_failure",
        )
    if kind == "process_exit_only":
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="product_output_evidence_missing",
            observed="Process exit status alone does not prove the H.264 output.",
        )
    if kind == "collection_passed":
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code="collection_only_does_not_prove_product_output",
            observed="Collection success does not prove L3 product behavior.",
        )

    if kind == "passed":
        current_head = context.get("current_repository_head")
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
                observed=(
                    "The passed claim lacks a known source revision equal to the "
                    "fresh current repository HEAD."
                ),
            )
        started_at_value = raw.get("started_at")
        finished_at_value = raw.get("finished_at")
        started_at_parsed = _parse_rfc3339(started_at_value)
        finished_at_parsed = _parse_rfc3339(finished_at_value)
        if started_at_parsed is None or finished_at_parsed is None:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code="timestamp_rfc3339_timezone_invalid",
                observed=(
                    "Started and finished timestamps must be timezone-aware "
                    "RFC3339 values."
                ),
            )
        if started_at_parsed > finished_at_parsed:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code="timestamp_order_invalid",
                observed="Started_at must not be later than finished_at.",
            )
        if (
            environment_fingerprint is None
            or _SHA256_RE.fullmatch(environment_fingerprint) is None
        ):
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code="environment_fingerprint_sha256_invalid",
                observed=(
                    "A lowercase 64-hex SHA-256 environment fingerprint is required."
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
                    "The four actual design, test_cases, probe, and route source "
                    "hash bindings are incomplete or invalid."
                ),
            )
        design_failure = _design_case_failure(context)
        if design_failure is not None:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code=design_failure,
                observed=(
                    "The execution context case does not match the case bound "
                    "to the actual design source."
                ),
            )
        if not _context_is_ready_plan(context):
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code="execution_context_route_or_live_head_invalid",
                observed=(
                    "The passed claim is not backed by a complete routed ready "
                    "pytest context with fresh live repository validation."
                ),
            )
        if coordinates["level"] != "L3":
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code="product_pass_requires_l3",
                observed="A product pass requires L3 evidence.",
            )

        artifact_failure = _artifact_matrix_failure(
            raw,
            execution_evidence,
            run_root,
        )
        if artifact_failure is not None:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code=artifact_failure,
                observed=(
                    "stdout, stderr, and JUnit must be distinct run-local "
                    "artifacts with recorded hashes matching their bytes."
                ),
            )
        junit_path = _run_relative_file(run_root, raw.get("xml_path"))
        if junit_path is None:
            junit_failure = "junit_xml_safe_successful_unique_target_required"
        else:
            junit_failure = _successful_junit_failure(junit_path[1])
        if junit_failure is not None:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code=junit_failure,
                observed=(
                    "JUnit must be safely parsed, report one successful target "
                    "testcase, and contain no failures, errors, or skips."
                ),
            )

        manifest_failure = _run_manifest_failure(
            raw,
            execution_evidence,
            run_root,
        )
        if manifest_failure is not None:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code=manifest_failure,
                observed=(
                    "The recorded run manifest, raw record, and parsed event "
                    "evidence do not describe the same successful run."
                ),
            )

        output_failure = _output_failure(context, execution_evidence, run_root)
        if output_failure is not None:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code=output_failure,
                observed=(
                    "The output identity, run association, non-empty size, or "
                    "SHA-256 does not match the declared current-run YUV archive."
                ),
            )
        group_failure = _group_evidence_failure(
            execution_evidence,
            case,
            run_root,
        )
        if group_failure is not None:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code=group_failure,
                observed=(
                    "The passed claim lacks valid L3 build, input, sample, config, "
                    "authorization, or teardown evidence."
                ),
            )
        marker_failure = _success_marker_failure(
            raw,
            execution_evidence,
            result["attachments"],
            run_root,
        )
        if marker_failure is not None:
            return _result_with_verdict(
                result,
                verdict="blocked",
                failure_class=None,
                reason_code=marker_failure,
                observed=(
                    "Serial/device evidence must include setup, decode, YUV, "
                    "teardown success markers, and matching device size/hash."
                ),
            )
        if raw.get("exit_code") != 0:
            return _result_with_verdict(
                result,
                verdict="infrastructure_failed",
                failure_class="unknown",
                reason_code="passed_claim_without_zero_exit",
                observed="The raw record claims passed without a zero execution exit.",
            )

        output = _mapping(execution_evidence.get("output"))
        assert output is not None
        output_relative = _run_relative_file(run_root, output.get("path"))
        assert output_relative is not None
        evidence_paths = [
            *result["evidence_paths"],
            output_relative[0],
        ]
        for attachment in result["attachments"]:
            attachment_path = attachment.get("path")
            if isinstance(attachment_path, str):
                evidence_paths.append(attachment_path)
        for group_name, path_key in (
            ("build", "evidence_path"),
            ("input", "evidence_path"),
            ("sample", "evidence_path"),
            ("config", "serial_config_path"),
            ("authorization", "evidence_path"),
            ("teardown", "evidence_path"),
        ):
            group = _mapping(execution_evidence.get(group_name))
            assert group is not None
            resolved = _run_relative_file(run_root, group.get(path_key))
            assert resolved is not None
            evidence_paths.append(resolved[0])
        result["evidence_paths"] = _unique_strings(evidence_paths)
        return _result_with_verdict(
            result,
            verdict="passed",
            failure_class=None,
            reason_code=None,
        )

    return _result_with_verdict(
        result,
        verdict="infrastructure_failed",
        failure_class="unknown",
        reason_code="unclassified_adapter_result",
        observed="The adapter classification could not be safely interpreted.",
    )


class PytestAdapter:
    """Stateless pytest capability adapter."""

    __slots__ = ()

    def match(
        self,
        case: JsonObject,
        repository: JsonObject,
    ) -> AdapterMatch:
        case_map = _mapping(case)
        repository_map = _mapping(repository)
        rule = ADAPTER_RULES_BY_ID[_ADAPTER_ID]
        confidence = (
            confidence_for(case_map, rule)
            if case_map is not None
            else 0.0
        )
        reason_codes: list[str] = []
        evidence_refs: list[str] = []
        matched = True

        if case_map is None or not case_map:
            matched = False
            reason_codes.append("case_missing")
        else:
            case_id = case_map.get("id")
            if not isinstance(case_id, str) or not case_id.strip():
                matched = False
                reason_codes.append("case_id_missing")
            automation_status = case_map.get("automation_status")
            if automation_status == "manual":
                matched = False
                reason_codes.append("manual_case")
                reason_codes.extend(_blockers(case_map))
            elif automation_status == "blocked":
                matched = False
                reason_codes.append("upstream_blocked")
                reason_codes.extend(_blockers(case_map))
            elif automation_status != "automatable":
                matched = False
                reason_codes.append("automation_status_missing_or_unsupported")

            routing = _mapping(case_map.get("routing"))
            if routing is None:
                matched = False
                reason_codes.append("routing_missing")
            else:
                surface = routing.get("test_surface")
                if surface not in {"scenario", "cli"}:
                    matched = False
                    reason_codes.extend(
                        [
                            "surface_mismatch",
                            f"unsupported_test_surface:{surface}",
                        ]
                    )
                if routing.get("execution_target") != "device":
                    matched = False
                    reason_codes.append("unsupported_execution_target")
                if routing.get("runtime") != "embedded_linux":
                    matched = False
                    reason_codes.append("unsupported_runtime")
            test_data = _mapping(case_map.get("test_data"))
            node_id = test_data.get("node_id") if test_data is not None else None
            if case_id != "TC_GUI_043" or node_id != _NODE_ID:
                matched = False
                reason_codes.append("c09_not_implemented")
            elif matched:
                reason_codes.extend(
                    [
                        "pytest_pilot_case_id",
                        "pytest_pilot_node_id",
                        "device_embedded_linux_match",
                    ]
                )

        if repository_map is None or not repository_map:
            matched = False
            reason_codes.append("repository_probe_missing")
        else:
            matches = _capability_matches(repository_map)
            if not matches:
                matched = False
                reason_codes.append("capability_missing:pytest")
            elif len(matches) > 1:
                matched = False
                reason_codes.append("capability_duplicate:pytest")
            else:
                evidence_refs = _capability_evidence_ids(matches[0])
                if (
                    matches[0].get("adapter_version")
                    != ADAPTERS_BY_ID[_ADAPTER_ID].adapter_version
                    or matches[0].get("support_status") != "ready"
                    or matches[0].get("missing") != []
                    or matches[0].get("conflicting") != []
                ):
                    matched = False
                    reason_codes.append("pytest_capability_not_ready")
                elif matched:
                    reason_codes.append("pytest_capability_ready")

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
                "pytest",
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
                    "A complete automatable design case is required.",
                )
            ]

        blockers = _blockers(case_map)
        automation_status = case_map.get("automation_status")
        if automation_status == "manual":
            details = blockers or ["manual-review-required"]
            return [
                _required_input(
                    "manual_case",
                    "/automation_status",
                    f"Manual case requires explicit automation review: {blocker}",
                )
                for blocker in details
            ]
        if automation_status == "blocked":
            details = blockers or ["upstream-blocked"]
            return [
                _required_input(
                    "upstream_blocked",
                    "/automation_blockers",
                    f"Upstream blocker must be resolved: {blocker}",
                )
                for blocker in details
            ]

        result: list[RequiredInput] = []
        case_id = case_map.get("id")
        if not isinstance(case_id, str) or not case_id.strip():
            result.append(
                _required_input(
                    "case_id_missing",
                    "/id",
                    "The case must have a non-empty stable ID.",
                )
            )
        if automation_status != "automatable":
            result.append(
                _required_input(
                    "automation_status_missing",
                    "/automation_status",
                    "The case must be explicitly marked automatable.",
                )
            )

        routing = _mapping(case_map.get("routing"))
        if routing is None:
            result.append(
                _required_input(
                    "routing_missing",
                    "/routing",
                    "The case must include a routing declaration.",
                )
            )
        test_data = _mapping(case_map.get("test_data"))
        node_id = test_data.get("node_id") if test_data is not None else None
        if not isinstance(node_id, str) or not node_id.strip():
            result.append(
                _required_input(
                    "missing_unique_node_id",
                    "/test_data/node_id",
                    "A unique pytest node_id is required before an implementation plan can be formed.",
                )
            )
        result.extend(
            [
                _required_input(
                    "approved_python_environment",
                    "/routing/approved_python_environment",
                    "An approved Python runtime and invocation must be recorded.",
                ),
                _required_input(
                    "pytest_runner_environment",
                    "/test_data/pytest_runner_environment",
                    "The pytest runner entry and its approved environment are required.",
                ),
                _required_input(
                    "target_dependency_serial",
                    "/dependencies/serial",
                    "The target pytest environment must provide the serial dependency.",
                ),
                _required_input(
                    "target_dependency_fw_pytest",
                    "/dependencies/fw_pytest",
                    "The target pytest environment must provide fw_pytest.",
                ),
                _required_input(
                    "target_dependency_base_utils",
                    "/dependencies/base_utils",
                    "The target pytest environment must provide base_utils.",
                ),
                _required_input(
                    "approved_serial_config",
                    "/test_data/serial_config_path",
                    "An approved serial configuration source is required.",
                ),
                _required_input(
                    "run_output_root",
                    "/test_data/default_work_dir",
                    "A writable run output root is required for logs, JUnit, and YUV archives.",
                ),
                _required_input(
                    "fixture_node_provenance",
                    "/test_data/node_id",
                    "The unique pytest node and each real fixture source must be recorded.",
                ),
                _required_input(
                    "l3_build_evidence",
                    "/execution_evidence/build",
                    "L3 requires a frozen Build ID and build evidence hash.",
                ),
                _required_input(
                    "l3_sample_binary_hash",
                    "/target_object/identifier",
                    "L3 requires the selected sample binary identifier and hash.",
                ),
                _required_input(
                    "l3_input_bitstream_hash",
                    "/test_data/input_bitstream",
                    "L3 requires the fixed input bitstream path and hash.",
                ),
                _required_input(
                    "l3_device_serial_nfs_authorization",
                    "/required_verification_level",
                    "L3 requires explicit device, serial, and NFS authorization.",
                ),
                _required_input(
                    "l3_teardown_evidence",
                    "/cleanup",
                    "L3 requires teardown execution and resource restoration evidence.",
                ),
            ]
        )
        if (
            test_data is None
            or not isinstance(
                test_data.get("default_decode_timeout_seconds"),
                int,
            )
            or isinstance(
                test_data.get("default_decode_timeout_seconds"),
                bool,
            )
            or test_data.get("default_decode_timeout_seconds") <= 0
        ):
            result.append(
                _required_input(
                    "decode_timeout",
                    "/test_data/default_decode_timeout_seconds",
                    "A positive approved decode timeout is required.",
                )
            )
        unique: list[RequiredInput] = []
        seen: set[tuple[str, str]] = set()
        for item in result:
            key = (item["code"], item["field"])
            if key not in seen:
                unique.append(item)
                seen.add(key)
        return unique

    def implementation_rules(self) -> ImplementationRules:
        return _implementation_rules_value()

    def verification_plan(self, case: JsonObject) -> list[VerificationStep]:
        context = _mapping(case)
        if context is None:
            return []
        return _verification_plan_value(context)

    def normalize_result(self, raw: JsonObject) -> AdapterResult:
        raw_map = _mapping(raw)
        result = _normalise_result_value({} if raw_map is None else raw_map)
        redacted = _redact_surface(result)
        return redacted if isinstance(redacted, dict) else result


__all__ = ["PytestAdapter"]
