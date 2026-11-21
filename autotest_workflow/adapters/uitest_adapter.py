"""Stateless generic UI adapter with fail-closed capability and result gates."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Any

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
    exact_hint_matches,
)
from autotest_workflow.security.redaction import mask_argv, redact_data


_ADAPTER_ID = "uitest"
_SUPPORTED_RUNTIMES = frozenset({"embedded_linux", "android", "ios"})
_GAP_CODES = (
    "ui_runner",
    "ui_control_backend",
    "ui_result_backend",
)
_CAPABILITY_SECTIONS = (
    "implementation_evidence",
    "golden_samples",
    "execution_entries",
    "runtime_evidence",
    "device_evidence",
    "evidence_refs",
)
_REAL_SCENE_FILE = "cases_pytest/test_lvgl_gui.py"
_REAL_SCENE_NODE = (
    "cases_pytest/test_lvgl_gui.py::"
    "TestLvglGuiCpu::test_01_lvgl_cpu_below_threshold"
)
_REAL_SCENE_CASE = "TC_GUI_034"
_REAL_SCENE_EXECUTION_MODEL = "pytest_serial_cpu_probe"
_SOURCE_BINDING_KEYS = (
    "source_design_sha256",
    "source_test_cases_sha256",
    "source_probe_sha256",
    "source_route_sha256",
)
_ALLOWED_PLAN_ENV = frozenset(
    {
        "PYTHONDONTWRITEBYTECODE",
        "TEMP",
        "TMP",
        "TMPDIR",
    }
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_REVISION_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_.:-]{2,128}$")
_RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
_SERIAL_PROXY_TOKENS = frozenset(
    {
        "serial",
        "serial_only",
        "pytest_serial",
        "pytest_serial_cpu_probe",
        "cpu_probe",
        "cpu_sampling",
        "top_cpu",
    }
)
_UI_CONTROL_OPERATIONS = frozenset(
    {
        "launch",
        "tap",
        "wait",
        "close",
    }
)
_UI_OPTIONAL_CONTROL_OPERATIONS = frozenset(
    {
        "swipe",
        "key",
        "key_input",
        "text",
        "text_input",
        "back",
        "home",
    }
)
_UI_RESULT_SOURCES = frozenset(
    {
        "accessibility",
        "accessibility_tree",
        "test_id",
        "ui_tree",
        "deterministic_screenshot",
        "screenshot_hash",
        "visual_hash",
    }
)
_UI_AVAILABILITY = frozenset(
    {
        "available",
        "documented",
        "supported",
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


def _safe_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _scalar_member(
    value: object,
    choices: frozenset[object] | set[object],
) -> bool:
    if value is None:
        return None in choices
    return isinstance(value, (str, int, float, bool)) and value in choices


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


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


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
    return resolved.relative_to(run_root).as_posix() or ".", resolved


def _safe_report_artifact(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = Path(value)
    windows_candidate = PureWindowsPath(value)
    if (
        candidate.is_absolute()
        or windows_candidate.is_absolute()
        or windows_candidate.drive
        or windows_candidate.root
        or ".." in candidate.parts
        or ".." in windows_candidate.parts
    ):
        return None
    normalized = candidate.as_posix()
    return normalized if normalized not in {"", "."} else None


def _safe_plan_artifacts(value: object) -> list[str] | None:
    if value is None:
        return []
    values = _exact_string_list(value)
    if values is None:
        return None
    safe: list[str] = []
    for item in values:
        artifact = _safe_report_artifact(item)
        if artifact is None:
            return None
        safe.append(artifact)
    return _unique_strings(safe)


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


def _json_path_mapping(path: Path) -> Mapping[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, Mapping) else None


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


def _safe_repository_file(root: Path, relative: object) -> Path | None:
    if not isinstance(relative, str) or not relative.strip():
        return None
    candidate_value = Path(relative)
    if candidate_value.is_absolute() or ".." in candidate_value.parts:
        return None
    try:
        resolved_root = root.resolve(strict=True)
        candidate = (resolved_root / candidate_value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not candidate.is_relative_to(resolved_root) or not candidate.is_file():
        return None
    return candidate


def _source_paths(
    repository: Mapping[str, Any],
) -> tuple[Path, Path] | None:
    design_value = repository.get("source_design_path")
    cases_value = repository.get("source_test_cases_path")
    if not isinstance(design_value, str) or not design_value:
        return None
    if not isinstance(cases_value, str) or not cases_value:
        return None
    try:
        design_path = Path(design_value).resolve(strict=True)
        cases_path = Path(cases_value)
        if not cases_path.is_absolute():
            cases_path = design_path.parent / cases_path
        cases_path = cases_path.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not design_path.is_file() or not cases_path.is_file():
        return None
    return design_path, cases_path


def _source_hashes_valid(repository: Mapping[str, Any]) -> bool:
    paths = _source_paths(repository)
    if paths is None:
        return False
    design_path, cases_path = paths
    design_hash = repository.get("source_design_sha256")
    cases_hash = repository.get("source_test_cases_sha256")
    return (
        isinstance(design_hash, str)
        and _SHA256_RE.fullmatch(design_hash) is not None
        and design_hash == _sha256_file(design_path)
        and isinstance(cases_hash, str)
        and _SHA256_RE.fullmatch(cases_hash) is not None
        and cases_hash == _sha256_file(cases_path)
    )


def _actual_source_hashes(
    context: Mapping[str, Any],
) -> dict[str, str] | None:
    repository = _mapping(context.get("repository"))
    if repository is None:
        return None
    sources = _source_paths(repository)
    route_value = context.get("route_decision_path")
    probe_value = context.get("probe_path")
    if sources is None or not isinstance(route_value, str):
        return None
    if not isinstance(probe_value, str):
        return None
    design_path, cases_path = sources
    try:
        route_path = Path(route_value).resolve(strict=True)
        probe_path = Path(probe_value).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not route_path.is_file() or not probe_path.is_file():
        return None
    values = {
        "source_design_sha256": _sha256_file(design_path),
        "source_test_cases_sha256": _sha256_file(cases_path),
        "source_probe_sha256": _sha256_file(probe_path),
        "source_route_sha256": _sha256_file(route_path),
    }
    if any(value is None for value in values.values()):
        return None
    return {key: str(value) for key, value in values.items()}


def _capability_matches(
    repository: Mapping[str, Any],
) -> list[Mapping[str, Any]]:
    values = repository.get("capabilities")
    if not isinstance(values, list):
        return []
    return [
        item
        for item in values
        if isinstance(item, Mapping) and item.get("adapter_id") == _ADAPTER_ID
    ]


def _selected_capability(
    repository: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    matches = _capability_matches(repository)
    return matches[0] if len(matches) == 1 else None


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


def _capability_evidence_ids(
    capability: Mapping[str, Any],
) -> list[str]:
    result: list[str] = []
    for key in _CAPABILITY_SECTIONS:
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


def _routing_valid(case: Mapping[str, Any]) -> bool:
    routing = _mapping(case.get("routing"))
    if routing is None:
        return False
    if routing.get("test_surface") != "ui":
        return False
    if routing.get("execution_target") != "device":
        return False
    runtime = routing.get("runtime")
    if not isinstance(runtime, str) or runtime not in _SUPPORTED_RUNTIMES:
        return False
    hint = routing.get("framework_hint")
    if hint is not None and not exact_hint_matches(
        ADAPTER_RULES_BY_ID[_ADAPTER_ID],
        hint,
    ):
        return False
    return True


def _nested_evidence(
    record: Mapping[str, Any],
    *keys: str,
) -> Mapping[str, Any] | None:
    for key in keys:
        nested = _mapping(record.get(key))
        if nested is not None:
            return nested
    return None


def _evidence_provenance(
    record: Mapping[str, Any],
    nested: Mapping[str, Any] | None = None,
    *,
    root: Path,
) -> bool:
    def valid(candidate: Mapping[str, Any]) -> bool:
        relative = _safe_string(candidate.get("relative_path"))
        digest = candidate.get("sha256")
        if not (
            relative is not None
            and isinstance(digest, str)
            and _SHA256_RE.fullmatch(digest) is not None
        ):
            return False
        path = _safe_repository_file(root, relative)
        return path is not None and _sha256_file(path) == digest

    if nested is None:
        return valid(record)
    nested_relative = nested.get("relative_path")
    nested_digest = nested.get("sha256")
    if nested_relative is not None or nested_digest is not None:
        return valid(nested)
    return valid(record)


def _capability_files_valid(
    capability: Mapping[str, Any],
    root: Path,
) -> bool:
    for section in _CAPABILITY_SECTIONS:
        records = capability.get(section)
        if not isinstance(records, list):
            continue
        for raw_record in records:
            record = _mapping(raw_record)
            if record is None:
                continue
            relative = record.get("relative_path")
            digest = record.get("sha256")
            if relative is None and digest is None:
                continue
            if relative is None or digest is None:
                return False
            if not _evidence_provenance(record, root=root):
                return False
    return True


def _available(record: Mapping[str, Any], nested: Mapping[str, Any] | None) -> bool:
    def available(candidate: Mapping[str, Any]) -> bool:
        return (
            _scalar_member(candidate.get("availability"), _UI_AVAILABILITY)
            or candidate.get("verified") is True
            or _scalar_member(candidate.get("status"), _UI_AVAILABILITY)
        )

    if nested is None:
        return available(record)
    nested_declares_availability = any(
        key in nested for key in ("availability", "verified", "status")
    )
    return available(nested if nested_declares_availability else record)


def _runner_details(
    capability: Mapping[str, Any],
    root: Path,
) -> Mapping[str, Any] | None:
    entries = capability.get("execution_entries")
    if not isinstance(entries, list):
        return None
    candidates: list[Mapping[str, Any]] = []
    for raw_entry in entries:
        entry = _mapping(raw_entry)
        if entry is None:
            continue
        nested = _nested_evidence(entry, "ui_runner", "runner_evidence")
        details = nested or entry
        dedicated = (
            entry.get("dedicated_ui_runner") is True
            or entry.get("ui_runner") is True
            or entry.get("runner_kind") == "ui"
            or entry.get("kind") == "ui_runner"
            or nested is not None
        )
        runner_name = (
            _safe_string(details.get("runner_id"))
            or _safe_string(details.get("identifier"))
            or _safe_string(details.get("runner"))
            or _safe_string(entry.get("runner"))
        )
        runner_version = (
            _safe_string(details.get("runner_version"))
            or _safe_string(details.get("version"))
            or _safe_string(entry.get("runner_version"))
            or _safe_string(entry.get("version"))
        )
        argv = _exact_string_list(
            details.get("argv")
            if details.get("argv") is not None
            else entry.get("argv")
        )
        if argv is None:
            continue
        artifacts = _safe_plan_artifacts(
            details.get("artifacts")
            if details.get("artifacts") is not None
            else entry.get("artifacts")
        )
        if artifacts is None:
            continue
        report_value = (
            _safe_string(details.get("report_artifact"))
            or _safe_string(details.get("report_path"))
            or _safe_string(details.get("result_artifact"))
            or _safe_string(entry.get("report_artifact"))
            or _safe_string(entry.get("report_path"))
            or _safe_string(entry.get("result_artifact"))
        )
        report = _safe_report_artifact(report_value)
        framework = _safe_string(entry.get("framework")) or _safe_string(
            details.get("framework")
        )
        if (
            dedicated
            and runner_name
            and runner_version
            and argv
            and report
            and _evidence_provenance(entry, nested, root=root)
            and entry.get("execution_target", "device") == "device"
            and framework not in {"pytest_serial_cpu_probe", "serial_cpu_probe"}
        ):
            candidates.append(
                {
                    **dict(details),
                    "argv": argv,
                    "artifacts": artifacts,
                    "report_artifact": report,
                    "framework": framework,
                    "provenance_ok": True,
                }
            )
    return candidates[0] if len(candidates) == 1 else None


def _control_details(
    capability: Mapping[str, Any],
    root: Path,
) -> Mapping[str, Any] | None:
    runtime = capability.get("runtime_evidence")
    if not isinstance(runtime, list):
        return None
    candidates: list[Mapping[str, Any]] = []
    for raw_record in runtime:
        record = _mapping(raw_record)
        if record is None:
            continue
        nested = _nested_evidence(
            record,
            "ui_control_backend",
            "control_backend",
        )
        if nested is None:
            continue
        backend_id = (
            _safe_string(nested.get("backend_id"))
            or _safe_string(nested.get("identifier"))
            or _safe_string(nested.get("backend"))
        )
        operation_values = _exact_string_list(
            nested.get("operations")
            or nested.get("actions")
            or nested.get("supported_operations")
        )
        locator_values = _exact_string_list(
            nested.get("locator_modes")
            or nested.get("locators")
            or nested.get("selectors")
        )
        if operation_values is None or locator_values is None:
            continue
        operations = set(operation_values)
        locator_modes = locator_values
        if (
            backend_id
            and _UI_CONTROL_OPERATIONS.issubset(operations)
            and bool(operations & _UI_OPTIONAL_CONTROL_OPERATIONS)
            and locator_modes
            and _available(record, nested)
            and _evidence_provenance(record, nested, root=root)
        ):
            candidates.append(
                {
                    **dict(nested),
                    "backend_id": backend_id,
                    "operations": sorted(operations),
                    "locator_modes": locator_modes,
                }
            )
    return candidates[0] if len(candidates) == 1 else None


def _result_details(
    capability: Mapping[str, Any],
    root: Path,
) -> Mapping[str, Any] | None:
    runtime = capability.get("runtime_evidence")
    if not isinstance(runtime, list):
        return None
    candidates: list[Mapping[str, Any]] = []
    for raw_record in runtime:
        record = _mapping(raw_record)
        if record is None:
            continue
        nested = _nested_evidence(
            record,
            "ui_result_backend",
            "result_backend",
        )
        if nested is None:
            continue
        backend_id = (
            _safe_string(nested.get("backend_id"))
            or _safe_string(nested.get("identifier"))
            or _safe_string(nested.get("backend"))
        )
        source_values = _exact_string_list(
            nested.get("result_sources")
            or nested.get("evidence_sources")
            or nested.get("assertion_sources")
        )
        assertion_values = _exact_string_list(
            nested.get("assertion_modes")
            or nested.get("assertions")
            or nested.get("assertion_kinds")
        )
        artifacts = _safe_plan_artifacts(nested.get("artifacts"))
        if source_values is None or assertion_values is None or artifacts is None:
            continue
        sources = set(source_values)
        assertions = assertion_values
        report_schema = (
            _safe_string(nested.get("report_schema"))
            or _safe_string(nested.get("result_schema"))
            or _safe_string(nested.get("schema_id"))
        )
        if (
            backend_id
            and sources
            and bool(sources & _UI_RESULT_SOURCES)
            and assertions
            and report_schema
            and _available(record, nested)
            and _evidence_provenance(record, nested, root=root)
        ):
            candidates.append(
                {
                    **dict(nested),
                    "backend_id": backend_id,
                    "result_sources": sorted(sources),
                    "assertion_modes": assertions,
                    "artifacts": artifacts,
                    "report_schema": report_schema,
                }
            )
    return candidates[0] if len(candidates) == 1 else None


def _device_details(
    capability: Mapping[str, Any],
    root: Path,
) -> Mapping[str, Any] | None:
    devices = capability.get("device_evidence")
    if not isinstance(devices, list):
        return None
    candidates: list[Mapping[str, Any]] = []
    for raw_record in devices:
        record = _mapping(raw_record)
        if record is None:
            continue
        transport = _safe_string(record.get("transport"))
        label = (
            _safe_string(record.get("device_label"))
            or _safe_string(record.get("device_class"))
            or _safe_string(record.get("target"))
        )
        if (
            transport
            and label
            and _available(record, None)
            and _evidence_provenance(record, None, root=root)
        ):
            candidates.append(record)
    return candidates[0] if len(candidates) == 1 else None


def _capability_audit(
    capability: Mapping[str, Any],
    repository: Mapping[str, Any],
) -> tuple[bool, list[str], dict[str, Any]]:
    root = _repository_root(repository)
    runner = _runner_details(capability, root) if root is not None else None
    control = _control_details(capability, root) if root is not None else None
    result_backend = (
        _result_details(capability, root) if root is not None else None
    )
    device = _device_details(capability, root) if root is not None else None
    missing = set(_string_list(capability.get("missing")))
    if runner is None:
        missing.add("ui_runner")
    if control is None:
        missing.add("ui_control_backend")
    if result_backend is None:
        missing.add("ui_result_backend")
    conflicting = _string_list(capability.get("conflicting"))
    version_ok = (
        capability.get("adapter_version")
        == ADAPTERS_BY_ID[_ADAPTER_ID].adapter_version
    )
    ready = (
        version_ok
        and root is not None
        and _capability_files_valid(capability, root)
        and capability.get("support_status") == "ready"
        and not missing
        and not conflicting
        and runner is not None
        and control is not None
        and result_backend is not None
        and device is not None
    )
    ordered_missing = [
        code for code in _GAP_CODES if code in missing
    ] + sorted(missing - set(_GAP_CODES))
    details = {
        "runner": runner,
        "control": control,
        "result": result_backend,
        "device": device,
    }
    return ready, ordered_missing, details


def _serial_proxy_case(case: Mapping[str, Any]) -> bool:
    test_data = _mapping(case.get("test_data"))
    if test_data is None:
        return False
    raw_execution_model = test_data.get("current_execution_model")
    execution_model = (
        raw_execution_model.casefold()
        if isinstance(raw_execution_model, str)
        else ""
    )
    node_id = str(test_data.get("node_id", "")).casefold()
    source_file = str(test_data.get("source_file", "")).casefold()
    normalized = re.sub(r"[^a-z0-9]+", "_", execution_model).strip("_")
    normalized_tokens = {
        token.casefold().replace("-", "_")
        for token in _SERIAL_PROXY_TOKENS
    }
    parts = set(normalized.split("_")) if normalized else set()
    if (
        normalized in normalized_tokens
        or "serial" in parts
        or {"cpu", "probe"}.issubset(parts)
        or {"cpu", "sampling"}.issubset(parts)
        or {"top", "cpu"}.issubset(parts)
    ):
        return True
    return (
        case.get("id") == _REAL_SCENE_CASE
        or node_id == _REAL_SCENE_NODE.casefold()
        or source_file == _REAL_SCENE_FILE.casefold()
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
    for key in _SOURCE_BINDING_KEYS[:3]:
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

    route_cases = decision.get("cases")
    case_id = case.get("id")
    if not isinstance(route_cases, list) or not isinstance(case_id, str):
        return False
    matches = [
        item
        for item in route_cases
        if isinstance(item, Mapping) and item.get("case_id") == case_id
    ]
    if len(route_cases) != 1 or len(matches) != 1:
        return False
    route_case = matches[0]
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
        "total": len(route_cases),
        "routed": sum(
            isinstance(item, Mapping) and item.get("decision") == "routed"
            for item in route_cases
        ),
        "capability_gap": sum(
            isinstance(item, Mapping)
            and item.get("decision") == "capability_gap"
            for item in route_cases
        ),
        "blocked": sum(
            isinstance(item, Mapping) and item.get("decision") == "blocked"
            for item in route_cases
        ),
    }
    return summary is not None and dict(summary) == expected_summary


def _case_evidence_binding_valid(
    capability: Mapping[str, Any],
    case: Mapping[str, Any],
    root: Path,
) -> bool:
    case_id = _safe_string(case.get("id"))
    test_data = _mapping(case.get("test_data"))
    if case_id is None or test_data is None:
        return False
    source_file = _safe_string(test_data.get("source_file"))
    node_id = _safe_string(test_data.get("node_id"))
    if source_file is None or node_id is None:
        return False

    samples = capability.get("golden_samples")
    if not isinstance(samples, list):
        return False
    matching_samples: list[Mapping[str, Any]] = []
    for raw_sample in samples:
        sample = _mapping(raw_sample)
        if sample is None or sample.get("execution_target") != "device":
            continue
        if sample.get("relative_path") != source_file:
            continue
        sample_case = sample.get("case_id")
        sample_node = sample.get("node_id")
        if (
            (sample_case is None or sample_case == case_id)
            and sample_node == node_id
        ):
            matching_samples.append(sample)
    if len(matching_samples) != 1:
        return False
    source_path = _safe_repository_file(root, source_file)
    if source_path is None:
        return False

    implementation = capability.get("implementation_evidence")
    if not isinstance(implementation, list):
        return False
    return any(
        isinstance(record, Mapping)
        and record.get("relative_path") == source_file
        and _safe_repository_file(root, record.get("relative_path")) is not None
        for record in implementation
    )


def _context_is_ready_plan(context: Mapping[str, Any]) -> bool:
    required = {
        "case",
        "route_kind",
        "route",
        "routes_by_side",
        "comparison",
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
    if not _routing_valid(case) or _serial_proxy_case(case):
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
        or capability.get("adapter_version") != metadata.adapter_version
    ):
        return False
    selected = _selected_capability(repository)
    if selected is None or dict(capability) != dict(selected):
        return False
    ready, _missing, details = _capability_audit(capability, repository)
    if not ready:
        return False
    root = _repository_root(repository)
    if root is None or not _case_evidence_binding_valid(capability, case, root):
        return False
    if not _source_hashes_valid(repository):
        return False
    if not _route_decision_valid(context, repository):
        return False

    routing = _mapping(case.get("routing"))
    if routing is None:
        return False
    route_valid = (
        route.get("adapter_id") == _ADAPTER_ID
        and route.get("test_surface") == "ui"
        and route.get("execution_target") == "device"
        and route.get("runtime") == routing.get("runtime")
        and route.get("framework") == "uitest"
        and route.get("runner")
        == ADAPTER_RULES_BY_ID[_ADAPTER_ID].device_runner
        and route.get("dependency_mode")
        == ADAPTER_RULES_BY_ID[_ADAPTER_ID].device_dependency_mode
        and route.get("support_status") == "ready"
    )
    if not route_valid or details["runner"] is None:
        return False

    repository_section = _mapping(repository.get("repository"))
    test_data = _mapping(case.get("test_data"))
    if repository_section is None or test_data is None:
        return False
    head = context.get("current_repository_head")
    status_digest = context.get("current_repository_status_digest")
    if (
        not isinstance(head, str)
        or _GIT_REVISION_RE.fullmatch(head) is None
        or head != repository_section.get("git_head")
        or head != test_data.get("repository_revision")
        or not isinstance(status_digest, str)
        or _SHA256_RE.fullmatch(status_digest) is None
        or status_digest != repository_section.get("status_digest")
    ):
        return False
    return True


def _verification_step(
    *,
    step_id: str,
    argv: list[str],
    cwd: str,
    timeout_seconds: int,
    preconditions: list[str],
    artifacts: list[str],
    env: Mapping[str, Any],
) -> VerificationStep:
    safe_env = {
        key: str(value)
        for key, value in env.items()
        if key in _ALLOWED_PLAN_ENV
        and isinstance(value, (str, int, float))
        and not isinstance(value, bool)
    }
    return {
        "step_id": step_id,
        "level": "L3",
        "argv": argv,
        "cwd": cwd,
        "timeout_seconds": timeout_seconds,
        "preconditions": preconditions,
        "artifacts": artifacts,
        "env": safe_env,
        "on_missing": "blocked",
    }


def _verification_plan_value(
    context: Mapping[str, Any],
) -> list[VerificationStep]:
    if not _context_is_ready_plan(context):
        return []
    case = _mapping(context.get("case"))
    capability = _mapping(context.get("capability"))
    repository = _mapping(context.get("repository"))
    run_root = _resolved_directory(context.get("run_root"))
    root = _repository_root(repository) if repository is not None else None
    if (
        case is None
        or capability is None
        or repository is None
        or run_root is None
        or root is None
    ):
        return []
    ready, _missing, details = _capability_audit(capability, repository)
    runner = _mapping(details.get("runner"))
    control = _mapping(details.get("control"))
    result_backend = _mapping(details.get("result"))
    device = _mapping(details.get("device"))
    if (
        not ready
        or runner is None
        or control is None
        or result_backend is None
        or device is None
    ):
        return []

    node_id = _safe_string(
        _mapping(case.get("test_data")).get("node_id")
        if _mapping(case.get("test_data")) is not None
        else None
    )
    if node_id is None:
        return []
    argv = _runner_argv_for_case(runner, case, root)
    if not argv:
        return []
    timeout = runner.get("timeout_seconds")
    if (
        not isinstance(timeout, int)
        or isinstance(timeout, bool)
        or not 1 <= timeout <= 300
    ):
        timeout = 300
    report = _safe_string(runner.get("report_artifact")) or "reports/ui-result.json"
    runner_artifacts = _safe_plan_artifacts(runner.get("artifacts"))
    result_artifacts = _safe_plan_artifacts(result_backend.get("artifacts"))
    if runner_artifacts is None or result_artifacts is None:
        return []
    artifacts = _unique_strings(
        [
            report,
            "logs/ui.stdout.log",
            "logs/ui.stderr.log",
        ]
        + runner_artifacts
        + result_artifacts
    )
    if any(_safe_report_artifact(item) != item for item in artifacts):
        return []
    env = _mapping(runner.get("env")) or {}
    return [
        _verification_step(
            step_id="L3-ui-run",
            argv=argv,
            cwd=str(run_root),
            timeout_seconds=timeout,
            preconditions=[
                "Verify the design, test_cases, probe, and route source hashes still match.",
                (
                    "Require dedicated UI runner "
                    f"{runner.get('runner_id') or runner.get('identifier') or runner.get('runner')}"
                    f" version {runner.get('runner_version') or runner.get('version')}."
                ),
                (
                    "Require a structured control backend supporting "
                    + ", ".join(sorted(_string_list(control.get("operations"))))
                    + "."
                ),
                (
                    "Require assertion/result evidence from "
                    + ", ".join(
                        sorted(_string_list(result_backend.get("result_sources")))
                    )
                    + "."
                ),
                (
                    "Require an authorized device target over "
                    f"{device.get('transport')}."
                ),
                "Do not execute without separate L3 device authorization.",
            ],
            artifacts=artifacts,
            env=env,
        )
    ]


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
    for key in ("case_id", "contract_id", "vector_id"):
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
    safe = {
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


def _source_binding_failure(
    context: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
) -> str | None:
    binding = _mapping(execution_evidence.get("binding"))
    actual = _actual_source_hashes(context)
    if binding is None:
        return "source_binding_missing"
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


def _runner_argv_for_case(
    runner: Mapping[str, Any],
    case: Mapping[str, Any],
    root: Path,
) -> list[str]:
    test_data = _mapping(case.get("test_data")) or {}
    node_id = _safe_string(test_data.get("node_id"))
    case_id = _safe_string(case.get("id"))
    raw_argv = _exact_string_list(runner.get("argv"))
    runner_path = _safe_repository_file(root, runner.get("relative_path"))
    if (
        node_id is None
        or case_id is None
        or not raw_argv
        or runner_path is None
    ):
        return []
    argv: list[str] = []
    provenanced = False
    for value in raw_argv:
        if "{runner_path}" in value:
            provenanced = True
            value = value.replace("{runner_path}", str(runner_path))
        value = value.replace("{node_id}", node_id).replace("{case_id}", case_id)
        candidate = Path(value)
        if candidate.is_absolute():
            try:
                if candidate.resolve(strict=True) == runner_path:
                    provenanced = True
            except (OSError, RuntimeError):
                pass
        argv.append(value)
    return argv if provenanced else []


def _artifact_binding_failure(
    raw: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    run_id = _safe_string(execution_evidence.get("run_id"))
    if run_id is None:
        return "ui_artifact_run_id_missing"
    raw_bindings = execution_evidence.get("artifact_bindings")
    if not isinstance(raw_bindings, list) or not raw_bindings:
        return "ui_artifact_bindings_missing"

    required_roles = {"stdout", "stderr", "report"}
    attachments = raw.get("attachments")
    if attachments is None:
        attachments = []
    if not isinstance(attachments, list):
        return "ui_attachments_invalid"
    attachment_paths: dict[str, tuple[str, str]] = {}
    for raw_attachment in attachments:
        attachment = _mapping(raw_attachment)
        if attachment is None:
            return "ui_attachment_invalid"
        kind = _safe_string(attachment.get("kind"))
        if kind is None:
            return "ui_attachment_kind_missing"
        role = f"attachment:{kind}"
        if role in attachment_paths:
            return f"ui_attachment_role_duplicate:{role}"
        attachment_run_id = _safe_string(attachment.get("run_id"))
        if attachment_run_id is None or attachment_run_id != run_id:
            return f"ui_attachment_run_id_mismatch:{role}"
        declared_hash = attachment.get("sha256")
        if (
            not isinstance(declared_hash, str)
            or _SHA256_RE.fullmatch(declared_hash) is None
        ):
            return f"ui_attachment_sha256_invalid:{role}"
        path_value = attachment.get("path")
        resolved = _run_relative_file(run_root, path_value)
        if resolved is None:
            return f"ui_attachment_path_invalid:{role}"
        relative, path = resolved
        if _sha256_file(path) != declared_hash:
            return f"ui_attachment_sha256_mismatch:{role}"
        required_roles.add(role)
        attachment_paths[role] = (relative, declared_hash)

    bindings: dict[str, tuple[str, str]] = {}
    for raw_binding in raw_bindings:
        binding = _mapping(raw_binding)
        if binding is None:
            return "ui_artifact_binding_invalid"
        role = _safe_string(binding.get("role"))
        if role is None or role in bindings:
            return "ui_artifact_binding_role_invalid_or_duplicate"
        binding_run_id = _safe_string(binding.get("run_id"))
        if binding_run_id is None or binding_run_id != run_id:
            return f"ui_artifact_binding_run_id_mismatch:{role}"
        declared_hash = binding.get("sha256")
        if (
            not isinstance(declared_hash, str)
            or _SHA256_RE.fullmatch(declared_hash) is None
        ):
            return f"ui_artifact_binding_sha256_invalid:{role}"
        path_value = binding.get("path")
        resolved = _run_relative_file(run_root, path_value)
        if resolved is None:
            return f"ui_artifact_binding_path_invalid:{role}"
        relative, path = resolved
        if _sha256_file(path) != declared_hash:
            return f"ui_artifact_binding_sha256_mismatch:{role}"
        bindings[role] = (relative, declared_hash)

    if set(bindings) != required_roles:
        return "ui_artifact_binding_role_set_mismatch"
    for role, field in (
        ("stdout", "stdout_path"),
        ("stderr", "stderr_path"),
        ("report", "report_path"),
    ):
        resolved = _run_relative_file(run_root, raw.get(field))
        if resolved is None or resolved[0] != bindings[role][0]:
            return f"ui_artifact_binding_raw_path_mismatch:{role}"
    for role, attachment_value in attachment_paths.items():
        binding_value = bindings[role]
        if binding_value != attachment_value:
            return f"ui_artifact_binding_attachment_mismatch:{role}"
    return None


def _backend_version(record: Mapping[str, Any], kind: str) -> str | None:
    if kind == "runner":
        return (
            _safe_string(record.get("runner_version"))
            or _safe_string(record.get("version"))
        )
    return _safe_string(record.get("version"))


def _backend_identity(record: Mapping[str, Any], kind: str) -> str | None:
    if kind == "runner":
        return (
            _safe_string(record.get("runner_id"))
            or _safe_string(record.get("identifier"))
            or _safe_string(record.get("runner"))
        )
    return (
        _safe_string(record.get("backend_id"))
        or _safe_string(record.get("identifier"))
        or _safe_string(record.get("backend"))
    )


def _capability_raw_binding_failure(
    raw: Mapping[str, Any],
    context: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    run_root: Path,
) -> str | None:
    repository = _mapping(context.get("repository"))
    capability = _mapping(context.get("capability"))
    case = _mapping(context.get("case"))
    if repository is None or capability is None or case is None:
        return "ui_context_binding_missing"
    ready, _missing, details = _capability_audit(capability, repository)
    if not ready:
        return "ui_capability_not_ready_for_result"

    runner = _mapping(details.get("runner"))
    control = _mapping(details.get("control"))
    result_backend = _mapping(details.get("result"))
    device = _mapping(details.get("device"))
    if (
        runner is None
        or control is None
        or result_backend is None
        or device is None
    ):
        return "ui_selected_backend_missing"

    root = _repository_root(repository)
    if root is None:
        return "ui_repository_root_missing"
    expected_argv = _runner_argv_for_case(runner, case, root)
    raw_runner = _mapping(execution_evidence.get("ui_runner"))
    raw_runner_argv = (
        _exact_string_list(raw_runner.get("argv"))
        if raw_runner is not None
        else None
    )
    raw_argv = _exact_string_list(raw.get("argv"))
    if (
        not expected_argv
        or raw_runner is None
        or _backend_identity(raw_runner, "runner")
        != _backend_identity(runner, "runner")
        or _backend_version(raw_runner, "runner")
        != _backend_version(runner, "runner")
        or raw_runner_argv != expected_argv
        or raw_argv != expected_argv
        or _safe_string(raw_runner.get("report_artifact"))
        != _safe_string(runner.get("report_artifact"))
    ):
        return "ui_runner_capability_mismatch"
    declared_report = _safe_report_artifact(runner.get("report_artifact"))
    actual_report = _run_relative_file(run_root, raw.get("report_path"))
    if (
        declared_report is None
        or actual_report is None
        or actual_report[0] != declared_report
    ):
        return "ui_report_artifact_raw_path_mismatch"

    raw_control = _mapping(execution_evidence.get("ui_control_backend"))
    expected_operation_values = _exact_string_list(control.get("operations"))
    expected_locator_values = _exact_string_list(control.get("locator_modes"))
    raw_operation_values = (
        _exact_string_list(raw_control.get("operations"))
        if raw_control is not None
        else None
    )
    raw_locator_values = (
        _exact_string_list(raw_control.get("locator_modes"))
        if raw_control is not None
        else None
    )
    if (
        raw_control is None
        or expected_operation_values is None
        or expected_locator_values is None
        or _backend_identity(raw_control, "control")
        != _backend_identity(control, "control")
        or _backend_version(raw_control, "control")
        != _backend_version(control, "control")
        or raw_operation_values is None
        or raw_locator_values is None
        or set(raw_operation_values) != set(expected_operation_values)
        or set(raw_locator_values) != set(expected_locator_values)
    ):
        return "ui_control_capability_mismatch"
    expected_operations = set(expected_operation_values)

    raw_result_backend = _mapping(
        execution_evidence.get("ui_result_backend")
    )
    expected_source_values = _exact_string_list(
        result_backend.get("result_sources")
    )
    expected_assertion_values = _exact_string_list(
        result_backend.get("assertion_modes")
    )
    raw_source_values = (
        _exact_string_list(raw_result_backend.get("result_sources"))
        if raw_result_backend is not None
        else None
    )
    raw_assertion_values = (
        _exact_string_list(raw_result_backend.get("assertion_modes"))
        if raw_result_backend is not None
        else None
    )
    if (
        expected_source_values is None
        or expected_assertion_values is None
        or raw_source_values is None
        or raw_assertion_values is None
    ):
        return "ui_result_backend_capability_mismatch"
    expected_sources = set(expected_source_values)
    expected_assertions = set(expected_assertion_values)
    if (
        raw_result_backend is None
        or _backend_identity(raw_result_backend, "result")
        != _backend_identity(result_backend, "result")
        or _backend_version(raw_result_backend, "result")
        != _backend_version(result_backend, "result")
        or set(raw_source_values) != expected_sources
        or set(raw_assertion_values) != expected_assertions
        or _safe_string(raw_result_backend.get("report_schema"))
        != _safe_string(result_backend.get("report_schema"))
    ):
        return "ui_result_backend_capability_mismatch"

    run_id = _safe_string(execution_evidence.get("run_id"))
    report_resolved = _run_relative_file(run_root, raw.get("report_path"))
    report_document = (
        _json_path_mapping(report_resolved[1])
        if report_resolved is not None
        else None
    )
    classification = _mapping(raw.get("adapter_classification")) or {}
    if (
        run_id is None
        or report_document is None
        or report_document.get("run_id") != run_id
        or report_document.get("case_id") != case.get("id")
        or report_document.get("kind") != classification.get("kind")
    ):
        return "ui_report_capability_or_run_binding_mismatch"
    report_schema = (
        _safe_string(report_document.get("schema"))
        or _safe_string(report_document.get("report_schema"))
        or _safe_string(report_document.get("schema_version"))
    )
    if (
        report_schema is not None
        and report_schema != _safe_string(result_backend.get("report_schema"))
    ):
        return "ui_report_schema_capability_mismatch"

    ui_result = _mapping(execution_evidence.get("ui_result"))
    if ui_result is None:
        return "ui_structured_result_missing"
    actual_assertions = _exact_string_list(ui_result.get("assertion_modes"))
    if (
        actual_assertions is None
        or set(actual_assertions) != expected_assertions
    ):
        return "ui_assertion_mode_capability_mismatch"
    result_source = _mapping(ui_result.get("result_source"))
    if result_source is None:
        return "ui_result_source_missing"
    source_kind = _safe_string(result_source.get("kind"))
    if (
        source_kind not in expected_sources
        or result_source.get("deterministic") is not True
    ):
        return "ui_result_source_capability_mismatch"
    source_hash = result_source.get("sha256")
    if (
        not isinstance(source_hash, str)
        or _SHA256_RE.fullmatch(source_hash) is None
    ):
        return "ui_result_source_sha256_invalid"
    source_resolved = _run_relative_file(run_root, result_source.get("path"))
    if (
        source_resolved is None
        or _sha256_file(source_resolved[1]) != source_hash
    ):
        return "ui_result_source_current_bytes_mismatch"
    tree_sources = {
        "accessibility",
        "accessibility_tree",
        "test_id",
        "ui_tree",
    }
    if source_kind in tree_sources:
        source_document = _json_path_mapping(source_resolved[1])
        if source_document is None or source_document.get("run_id") != run_id:
            return "ui_result_source_run_id_mismatch"

    control_tree = _mapping(ui_result.get("control_tree"))
    if control_tree is None:
        return "ui_control_tree_missing"
    control_tree_hash = control_tree.get("sha256")
    if (
        not isinstance(control_tree_hash, str)
        or _SHA256_RE.fullmatch(control_tree_hash) is None
    ):
        return "ui_control_tree_sha256_invalid"
    control_tree_resolved = _run_relative_file(
        run_root,
        control_tree.get("path"),
    )
    if (
        control_tree_resolved is None
        or _sha256_file(control_tree_resolved[1]) != control_tree_hash
    ):
        return "ui_control_tree_current_bytes_mismatch"
    if control_tree.get("run_id") != run_id:
        return "ui_control_tree_run_id_mismatch"
    control_tree_document = _json_path_mapping(control_tree_resolved[1])
    if (
        control_tree_document is None
        or control_tree_document.get("run_id") != run_id
    ):
        return "ui_control_tree_document_run_id_mismatch"
    if source_kind in tree_sources and (
        source_resolved[0] != control_tree_resolved[0]
    ):
        return "ui_result_source_tree_mismatch"
    if source_kind not in tree_sources and (
        source_resolved[0] == control_tree_resolved[0]
    ):
        return "ui_assertion_source_is_not_a_control_tree"

    raw_attachments = raw.get("attachments")
    if not isinstance(raw_attachments, list) or not raw_attachments:
        return "ui_result_source_attachment_missing"
    source_is_attachment = False
    control_tree_is_attachment = False
    for raw_attachment in raw_attachments:
        attachment = _mapping(raw_attachment)
        if attachment is None:
            continue
        attachment_resolved = _run_relative_file(
            run_root,
            attachment.get("path"),
        )
        if (
            attachment_resolved is not None
            and attachment_resolved[0] == source_resolved[0]
        ):
            source_is_attachment = True
        if (
            attachment_resolved is not None
            and attachment_resolved[0] == control_tree_resolved[0]
        ):
            control_tree_is_attachment = True
    if not source_is_attachment:
        return "ui_result_source_attachment_mismatch"
    if not control_tree_is_attachment:
        return "ui_control_tree_attachment_mismatch"

    observed_nodes: dict[str, set[str]] = {}
    nodes = control_tree_document.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return "ui_result_tree_nodes_missing"
    for raw_node in nodes:
        node = _mapping(raw_node)
        if node is None:
            return "ui_result_tree_node_invalid"
        locator = _safe_string(node.get("locator"))
        if locator is None:
            return "ui_result_tree_locator_missing"
        values: set[str] = set()
        for key in ("text", "value", "label", "content_description"):
            if node.get(key) is not None:
                values.add(str(node.get(key)))
        if not values:
            return "ui_result_tree_value_missing"
        observed_nodes.setdefault(locator, set()).update(values)

    assertions = ui_result.get("assertions")
    if not isinstance(assertions, list) or not assertions:
        return "ui_assertions_missing"
    for raw_assertion in assertions:
        assertion = _mapping(raw_assertion)
        if assertion is None or assertion.get("passed") is not True:
            return "ui_assertion_not_passed"
        assertion_source = (
            _safe_string(assertion.get("source"))
            or _safe_string(assertion.get("assertion_source"))
        )
        if assertion_source not in expected_sources:
            return "ui_assertion_source_capability_mismatch"
        if not _safe_string(assertion.get("locator")):
            return "ui_assertion_locator_missing"
        locator = _safe_string(assertion.get("locator"))
        assertion_value = (
            assertion.get("observed")
            if assertion.get("observed") is not None
            else assertion.get("actual")
        )
        if (
            locator is None
            or str(assertion_value) not in observed_nodes.get(locator, set())
        ):
            return "ui_assertion_observed_value_artifact_mismatch"
        evidence_path = assertion.get("evidence_path")
        if evidence_path is not None:
            evidence_resolved = _run_relative_file(run_root, evidence_path)
            if (
                evidence_resolved is None
                or evidence_resolved[0] != source_resolved[0]
            ):
                return "ui_assertion_evidence_path_mismatch"

    controls = ui_result.get("controls")
    if not isinstance(controls, list) or not controls:
        return "ui_controls_missing"
    for raw_control_result in controls:
        control_result = _mapping(raw_control_result)
        if control_result is None or control_result.get("confirmed") is not True:
            return "ui_control_result_not_confirmed"
        if _safe_string(control_result.get("action")) not in expected_operations:
            return "ui_control_result_capability_mismatch"
        control_locator = _safe_string(control_result.get("locator"))
        if control_locator is None:
            return "ui_control_locator_missing"
        if control_locator not in observed_nodes:
            return "ui_control_locator_artifact_mismatch"
        control_evidence_path = control_result.get("evidence_path")
        if control_evidence_path is None:
            return "ui_control_evidence_path_missing"
        control_evidence = _run_relative_file(
            run_root,
            control_evidence_path,
        )
        if (
            control_evidence is None
            or control_evidence[0] != control_tree_resolved[0]
        ):
            return "ui_control_evidence_path_mismatch"

    expected_device_id = _safe_string(
        (_mapping(case.get("test_data")) or {}).get("device_id_masked")
    )
    reported_device_id = _safe_string(
        execution_evidence.get("device_id_masked")
    )
    if (
        expected_device_id is None
        or reported_device_id is None
        or reported_device_id != expected_device_id
    ):
        return "ui_device_id_case_binding_mismatch"
    selected_device_id = _safe_string(device.get("device_id_masked"))
    if selected_device_id is not None and selected_device_id != expected_device_id:
        return "ui_device_evidence_identity_mismatch"
    return None


def _execution_backend_valid(value: object, kind: str) -> bool:
    record = _mapping(value)
    if record is None:
        return False
    identity = (
        _safe_string(record.get("backend_id"))
        or _safe_string(record.get("runner_id"))
        or _safe_string(record.get("identifier"))
    )
    version = (
        _safe_string(record.get("version"))
        or _safe_string(record.get("runner_version"))
    )
    if not identity or not version:
        return False
    if kind == "runner":
        argv = _exact_string_list(record.get("argv"))
        return bool(argv)
    if kind == "control":
        values = _exact_string_list(record.get("operations"))
        if values is None:
            return False
        operations = set(values)
        return bool(operations & _UI_CONTROL_OPERATIONS)
    source_values = _exact_string_list(record.get("result_sources"))
    assertion_values = _exact_string_list(
        record.get("assertion_modes") or record.get("assertions")
    )
    if source_values is None or assertion_values is None:
        return False
    sources = set(source_values)
    return bool(sources & _UI_RESULT_SOURCES) and bool(assertion_values)


def _structured_ui_assertions(
    execution_evidence: Mapping[str, Any],
) -> bool:
    result = _mapping(execution_evidence.get("ui_result"))
    if result is None:
        return False
    assertions = result.get("assertions")
    if not isinstance(assertions, list) or not assertions:
        return False
    for raw_assertion in assertions:
        assertion = _mapping(raw_assertion)
        if assertion is None or assertion.get("passed") is not True:
            return False
        if not (
            _safe_string(assertion.get("source"))
            or _safe_string(assertion.get("assertion_source"))
            or _safe_string(assertion.get("locator"))
        ):
            return False
        if not (
            assertion.get("observed") is not None
            or assertion.get("actual") is not None
            or _safe_string(assertion.get("evidence_path"))
        ):
            return False
    controls = result.get("controls")
    if not isinstance(controls, list) or not controls:
        return False
    for raw_control in controls:
        control = _mapping(raw_control)
        if control is None or control.get("confirmed") is not True:
            return False
        if not _safe_string(control.get("action")):
            return False
    source = result.get("result_source")
    if isinstance(source, Mapping):
        source_kind = _safe_string(source.get("kind"))
        deterministic = source.get("deterministic") is True
        digest = source.get("sha256")
        if (
            source_kind not in _UI_RESULT_SOURCES
            or not deterministic
            or not isinstance(digest, str)
            or _SHA256_RE.fullmatch(digest) is None
        ):
            return False
    else:
        return False
    return True


def _pass_failure(
    raw: Mapping[str, Any],
    context: Mapping[str, Any],
    execution_evidence: Mapping[str, Any],
    run_root: Path,
    evidence_files: Sequence[Path],
) -> str | None:
    if not _context_is_ready_plan(context):
        return "capability_gap_or_execution_context_not_ready"
    if raw.get("level") != "L3":
        return "product_pass_requires_l3"
    if type(raw.get("exit_code")) is not int or raw.get("exit_code") != 0:
        return "ui_pass_requires_exact_integer_zero_exit"
    if _exact_string_list(raw.get("argv")) is None:
        return "ui_raw_argv_invalid"
    if execution_evidence.get("execution_kind") != "ui_automation":
        return "dedicated_ui_automation_execution_missing"
    classification = _mapping(raw.get("adapter_classification")) or {}
    if classification.get("failure_class") is not None:
        return "ui_passed_contradicts_failure_class"
    if execution_evidence.get("device_result") is not True:
        return "device_result_missing"
    if not _execution_backend_valid(execution_evidence.get("ui_runner"), "runner"):
        return "structured_ui_runner_missing"
    if not _execution_backend_valid(
        execution_evidence.get("ui_control_backend"),
        "control",
    ):
        return "structured_ui_control_backend_missing"
    if not _execution_backend_valid(
        execution_evidence.get("ui_result_backend"),
        "result",
    ):
        return "structured_ui_result_backend_missing"
    if not _structured_ui_assertions(execution_evidence):
        return "structured_ui_control_and_assertion_evidence_missing"
    backend_failure = _capability_raw_binding_failure(
        raw,
        context,
        execution_evidence,
        run_root,
    )
    if backend_failure is not None:
        return backend_failure

    repository = _mapping(context.get("repository"))
    repository_section = (
        _mapping(repository.get("repository")) if repository is not None else None
    )
    head = context.get("current_repository_head")
    if (
        repository_section is None
        or not isinstance(head, str)
        or raw.get("source_revision") != head
        or raw.get("source_revision") != repository_section.get("git_head")
    ):
        return "source_revision_missing_unknown_or_stale"
    started = _parse_rfc3339(raw.get("started_at"))
    finished = _parse_rfc3339(raw.get("finished_at"))
    if started is None or finished is None or started > finished:
        return "timestamp_rfc3339_or_order_invalid"
    fingerprint = raw.get("environment_fingerprint")
    if (
        not isinstance(fingerprint, str)
        or _SHA256_RE.fullmatch(fingerprint) is None
    ):
        return "environment_fingerprint_sha256_invalid"
    binding_failure = _source_binding_failure(context, execution_evidence)
    if binding_failure is not None:
        return binding_failure
    artifact_failure = _artifact_binding_failure(
        raw,
        execution_evidence,
        run_root,
    )
    if artifact_failure is not None:
        return artifact_failure
    if not evidence_files:
        return "current_run_ui_evidence_missing"
    for path in evidence_files:
        if not path.is_relative_to(run_root) or not path.is_file():
            return "current_run_ui_evidence_invalid"
    return None


def _normalize_result_value(raw: Mapping[str, Any]) -> AdapterResult:
    coordinates, coordinate_errors = _coordinate_values(raw)
    context = _mapping(raw.get("execution_context"))
    case = _mapping(context.get("case")) if context is not None else None
    capability = (
        _mapping(context.get("capability")) if context is not None else None
    )
    argv = mask_argv(_exact_string_list(raw.get("argv")) or [])
    cwd = _safe_string(raw.get("cwd")) or ""
    command: dict[str, Any] = {}
    if argv:
        command["argv"] = argv
    if cwd:
        command["cwd"] = cwd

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
        "started_at": _safe_string(raw.get("started_at")),
        "finished_at": _safe_string(raw.get("finished_at")),
        "stdout_path": None,
        "stderr_path": None,
        "xml_path": None,
        "attachments": [],
        "evidence_paths": [],
        "source_revision": _safe_string(raw.get("source_revision")) or "UNKNOWN",
        "environment_fingerprint": (
            _safe_string(raw.get("environment_fingerprint")) or "unknown"
        ),
        "expected": (
            _safe_string(raw.get("expected"))
            or "Dedicated UI control, assertion, result, and device evidence"
        ),
        "observed": _safe_string(raw.get("observed")) or "No observation supplied",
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

    evidence_paths: list[str] = []
    evidence_files: list[Path] = []
    raw_evidence = raw.get("evidence_paths")
    if isinstance(raw_evidence, list):
        for value in raw_evidence:
            resolved = _run_relative_file(run_root, value)
            if resolved is not None:
                evidence_paths.append(resolved[0])
                evidence_files.append(resolved[1])
    result["evidence_paths"] = _unique_strings(evidence_paths)
    for key in ("stdout_path", "stderr_path", "xml_path"):
        resolved = _run_relative_file(run_root, raw.get(key))
        if resolved is not None:
            result[key] = resolved[0]

    attachments = raw.get("attachments")
    if isinstance(attachments, list):
        safe_attachments: list[dict[str, Any]] = []
        for raw_attachment in attachments:
            attachment = _mapping(raw_attachment)
            if attachment is None:
                continue
            resolved = _run_relative_file(run_root, attachment.get("path"))
            if resolved is None:
                continue
            safe_attachments.append(
                {
                    "kind": _safe_string(attachment.get("kind")) or "evidence",
                    "path": resolved[0],
                    "sha256": _safe_string(attachment.get("sha256")),
                }
            )
        result["attachments"] = safe_attachments

    execution_evidence = _mapping(raw.get("execution_evidence"))
    if execution_evidence is None:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="raw_execution_evidence_missing",
            observed="Raw UI execution metadata is missing.",
        )
    result["device_id_masked"] = _safe_string(
        execution_evidence.get("device_id_masked")
    )

    classification = _mapping(raw.get("adapter_classification")) or {}
    kind = classification.get("kind")
    requested_failure = classification.get("failure_class")
    requested_reason = _safe_string(classification.get("reason_code"))
    execution_kind = execution_evidence.get("execution_kind")

    if requested_failure is not None and not isinstance(requested_failure, str):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="ui_failure_class_invalid",
            observed="The raw failure_class is not a string.",
        )
    if not isinstance(execution_kind, str):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="ui_execution_kind_invalid",
            observed="The raw execution_kind is missing or not a string.",
        )
    if not isinstance(kind, str):
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="ui_classification_kind_invalid",
            observed="The raw UI classification kind is not a string.",
        )

    if kind == "timeout" or raw.get("exit_code") == 124:
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class="timeout",
            reason_code=requested_reason or "ui_execution_timeout",
            observed="The UI execution timed out.",
        )
    if kind == "unknown_nonzero" or (
        isinstance(raw.get("exit_code"), int)
        and not isinstance(raw.get("exit_code"), bool)
        and raw.get("exit_code") != 0
        and kind not in {"ui_assertion_failed"}
    ):
        return _result_with_verdict(
            result,
            verdict="infrastructure_failed",
            failure_class=(
                requested_failure
                if requested_failure
                in {
                    "toolchain_missing",
                    "device_unavailable",
                    "network_unavailable",
                    "permission_denied",
                    "service_unavailable",
                    "timeout",
                    "unknown",
                }
                else "unknown"
            ),
            reason_code=requested_reason or "ui_execution_nonzero_exit",
            observed="The UI process failed before a trusted product verdict.",
        )
    test_data = _mapping(case.get("test_data"))
    serial_proxy = (
        kind == "serial_cpu_passed"
        or execution_kind in {"serial_cpu_probe", "pytest_serial_cpu_probe"}
        or (
            test_data is not None
            and test_data.get("current_execution_model")
            == _REAL_SCENE_EXECUTION_MODEL
        )
        or _serial_proxy_case(case)
    )
    if serial_proxy:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="serial_cpu_probe_is_not_ui_automation",
            observed=(
                "Serial CPU sampling does not prove UI control, rendering, "
                "interaction, or assertion behavior; assertion classification "
                "is not applicable to this serial probe."
            ),
        )
    if kind == "ui_assertion_failed":
        return _result_with_verdict(
            result,
            verdict="test_failed",
            failure_class=(
                requested_failure
                if requested_failure in {"assertion_error", "test_code_error"}
                else "assertion_error"
            ),
            reason_code=requested_reason or "ui_assertion_failed",
            observed="A structured UI assertion failed.",
        )
    if kind == "process_exit_only":
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="exit_code_only_not_ui_evidence",
            observed="Exit code zero alone does not identify a UI action or assertion.",
        )
    if kind == "screenshot_only":
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="screenshot_without_structured_ui_result",
            observed="A screenshot without deterministic structure and assertions is insufficient.",
        )
    if kind == "claimed_ui_passed":
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="self_reported_ui_backend_name_not_evidence",
            observed=(
                "A backend name without structured controls, assertions, "
                "device evidence, and current-run artifacts is insufficient."
            ),
        )
    if kind == "capability_gap":
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=(
                "capability_gap:"
                "ui_runner,ui_control_backend,ui_result_backend"
            ),
            observed=(
                "The current scene has no dedicated UI runner, control backend, "
                "or structured result backend."
            ),
        )
    if kind not in {"ui_passed", "passed_ui", "passed"}:
        return _result_with_verdict(
            result,
            verdict="not_run",
            failure_class=None,
            reason_code="unsupported_ui_result_classification",
            observed="The raw UI classification is not recognized.",
        )

    pass_failure = _pass_failure(
        raw,
        context,
        execution_evidence,
        run_root,
        evidence_files,
    )
    if pass_failure is not None:
        return _result_with_verdict(
            result,
            verdict="blocked",
            failure_class=None,
            reason_code=pass_failure,
            observed=(
                "A UI pass requires a routed capability and complete structured "
                "runner, control, assertion, result, and device evidence."
            ),
        )
    return _result_with_verdict(
        result,
        verdict="passed",
        failure_class=None,
        reason_code=None,
        observed=(
            "Dedicated UI automation produced structured controls and assertions "
            "bound to the current run and device."
        ),
    )


class UITestAdapter:
    """No-argument stateless generic UI capability adapter."""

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
                if routing.get("test_surface") != "ui":
                    matched = False
                    reason_codes.append("surface_mismatch")
                if routing.get("execution_target") != "device":
                    matched = False
                    reason_codes.append("unsupported_execution_target")
                runtime = routing.get("runtime")
                if (
                    not isinstance(runtime, str)
                    or runtime not in _SUPPORTED_RUNTIMES
                ):
                    matched = False
                    reason_codes.append("unsupported_runtime")
                hint = routing.get("framework_hint")
                if hint is not None and not exact_hint_matches(rule, hint):
                    matched = False
                    reason_codes.append("framework_hint_mismatch")
                if matched:
                    reason_codes.extend(
                        [
                            "ui_device_match",
                            f"{routing.get('runtime')}_runtime_match",
                        ]
                    )
                if _serial_proxy_case(case_map):
                    matched = False
                    reason_codes.append("serial_ui_case_not_automatable")

        if repository_map is None or not repository_map:
            matched = False
            reason_codes.append("repository_probe_missing")
        else:
            matches = _capability_matches(repository_map)
            if not matches:
                matched = False
                reason_codes.append("capability_missing:uitest")
            elif len(matches) > 1:
                matched = False
                reason_codes.append("capability_duplicate:uitest")
            else:
                capability = matches[0]
                evidence_refs = _capability_evidence_ids(capability)
                ready, missing, _details = _capability_audit(
                    capability,
                    repository_map,
                )
                if not ready:
                    matched = False
                    reason_codes.extend(
                        [
                            "uitest_capability_gap",
                            "uitest_capability_not_ready",
                        ]
                    )
                    reason_codes.extend(
                        f"missing_{code}" for code in missing
                    )
                elif matched:
                    root = _repository_root(repository_map)
                    if (
                        root is None
                        or case_map is None
                        or not _case_evidence_binding_valid(
                            capability,
                            case_map,
                            root,
                        )
                    ):
                        matched = False
                        reason_codes.append(
                            "uitest_case_evidence_binding_invalid"
                        )
                    else:
                        reason_codes.append("uitest_capability_ready")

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
                "uitest",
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
                    "A complete automatable UI case is required.",
                )
            ]

        status = case_map.get("automation_status")
        blockers = _blockers(case_map)
        if status == "manual":
            return [
                _required_input(
                    "manual_case",
                    "/automation_status",
                    f"Manual UI case requires review: {item}",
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

        records: list[RequiredInput] = []
        if not _valid_identifier(case_map.get("id")):
            records.append(
                _required_input(
                    "case_id_missing",
                    "/id",
                    "A stable case ID is required.",
                )
            )
        if status != "automatable":
            records.append(
                _required_input(
                    "automation_status_missing",
                    "/automation_status",
                    "The case must be explicitly automatable.",
                )
            )
        if not _routing_valid(case_map):
            records.append(
                _required_input(
                    "ui_device_routing",
                    "/routing",
                    (
                        "A ui/device case with embedded_linux, android, or ios "
                        "runtime is required."
                    ),
                )
            )
        records.extend(
            [
                _required_input(
                    "ui_runner",
                    "/capability/execution_entries/ui_runner",
                    (
                        "A dedicated UI runner with stable identity, version, "
                        "argv, report output, and provenance is required."
                    ),
                ),
                _required_input(
                    "ui_control_backend",
                    "/capability/runtime_evidence/ui_control_backend",
                    (
                        "A structured UI control backend with locator and "
                        "launch/tap/wait/close operations is required."
                    ),
                ),
                _required_input(
                    "ui_result_backend",
                    "/capability/runtime_evidence/ui_result_backend",
                    (
                        "A structured result backend with deterministic "
                        "assertion evidence and device binding is required."
                    ),
                ),
            ]
        )
        unique: list[RequiredInput] = []
        seen: set[tuple[str, str]] = set()
        for item in records:
            key = (item["code"], item["field"])
            if key not in seen:
                unique.append(item)
                seen.add(key)
        return unique

    def implementation_rules(self) -> ImplementationRules:
        return {
            "schema_version": "1.0",
            "adapter_id": _ADAPTER_ID,
            "target_roots": [],
            "allowed_extensions": [],
            "template_ids": [],
            "fixture_ids": [],
            "config_files": [],
            "required_capabilities": list(_CAPABILITY_SECTIONS),
            "golden_sample_patterns": [
                _REAL_SCENE_FILE,
                _REAL_SCENE_NODE,
                _REAL_SCENE_CASE,
            ],
            "forbidden_actions": [
                "Do not invent, install, or claim Appium, UiAutomator, UiDriver, or another UI framework.",
                "Do not treat the real TC_GUI_034 serial scene as anything beyond scene input, baseline evidence, or capability_gap.",
                "Do not treat a serial CPU probe, serial-only fallback, screenshot, or exit code zero as sufficient UI evidence.",
                "Do not execute, install, connect, or generate external device tooling during planning.",
                "Do not treat a self-reported backend name as runner, control, assertion, result, or device evidence.",
                "Do not generate code, a device plan, or a verification command while any dedicated UI backend is missing.",
                "Do not claim passed without structured controls, assertions, deterministic results, current-run artifacts, and an authorized device result.",
            ],
            "max_files_per_case": 20,
        }

    def verification_plan(self, case: JsonObject) -> list[VerificationStep]:
        context = _mapping(case)
        if context is None:
            return []
        return _verification_plan_value(context)

    def normalize_result(self, raw: JsonObject) -> AdapterResult:
        raw_map = _mapping(raw)
        result = _normalize_result_value({} if raw_map is None else raw_map)
        redacted = redact_data(result)
        return redacted if isinstance(redacted, dict) else result


__all__ = ["UITestAdapter"]
