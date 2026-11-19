"""Deterministic solution_interface 1.0 to 1.1 normalization."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from autotest_workflow import NORMALIZER_VERSION

from .errors import ContractError, InputBlocker
from .validation import (
    _schema_error_evidence,
    derive_legacy_context,
    get_schema_repository,
    validate_document,
)

ENVELOPE = "solution_interface"

KNOWN_FIELD_NAMES = {
    "schema_version",
    "source_strategy_schema",
    "document_status",
    "validation_mode",
    "acceptance_eligible",
    "release_gate_eligible",
    "project",
    "traceability",
    "framework_routes",
    "environment",
    "ci_pipeline",
    "case_candidates",
    "assumptions",
    "conflicts",
    "open_items",
    "normalization_metadata",
    "id",
    "requirement_id",
    "requirement_ids",
    "case_candidate_ids",
    "module",
    "layer",
    "priority",
    "condition",
    "route",
    "reason",
    "reason_codes",
    "test_surface",
    "execution_target",
    "runtime",
    "framework",
    "framework_hint",
    "runner",
    "support_status",
    "resolution_source",
    "requires_probe",
    "title",
    "target_object",
    "preconditions",
    "actions",
    "success_criteria",
    "test_data",
    "cleanup",
    "dimensions",
    "automation_route",
    "routing",
    "source_schema_version",
    "target_schema_version",
    "normalizer_version",
    "source_sha256",
    "derived_fields",
    "code",
    "field",
    "legacy_value",
    "declared_value",
    "message",
    "type",
    "identifier",
    "name",
    "repository",
    "requirement_baseline",
    "host",
    "device",
    "provider",
    "trigger",
}

ROUTE_HINTS = {
    "pytest": ("scenario", "pytest"),
    "gtest": ("native_api", "gtest"),
    "unsupported": ("unknown", None),
}


def _legacy_route_hint(route: dict[str, Any]) -> dict[str, Any]:
    hint = deepcopy(route)
    route_value = hint.get("route")
    test_surface, framework = ROUTE_HINTS.get(
        str(route_value),
        ("unknown", None),
    )
    hint.setdefault("test_surface", test_surface)
    hint.setdefault("framework", framework)
    hint.setdefault("execution_target", "unknown")
    hint.setdefault("runtime", "unknown")
    hint.setdefault("runner", None)
    hint.setdefault("support_status", "unknown")
    hint.setdefault("resolution_source", "legacy_mapping")
    hint.setdefault("requires_probe", True)
    return hint


def _case_routing(route: str) -> dict[str, Any]:
    test_surface, framework = ROUTE_HINTS.get(route, ("unknown", None))
    return {
        "test_surface": test_surface,
        "execution_target": "unknown",
        "runtime": "unknown",
        "framework_hint": framework,
        "support_status": "unknown",
        "resolution_source": "legacy_mapping",
    }


def _normalization_stats(
    source_payload: dict[str, Any],
    normalized_payload: dict[str, Any],
    *,
    framework_route_count: int,
    case_routing_count: int,
    conflicts: list[dict[str, Any]],
) -> dict[str, Any]:
    def unknown_names(value: Any) -> set[str]:
        names: set[str] = set()
        if isinstance(value, dict):
            for key, child in value.items():
                if str(key) in KNOWN_FIELD_NAMES:
                    if str(key) != "test_data":
                        names.update(unknown_names(child))
                else:
                    names.add(str(key))
        elif isinstance(value, list):
            for item in value:
                names.update(unknown_names(item))
        return names

    return {
        "normalized_framework_route_count": framework_route_count,
        "normalized_case_routing_count": case_routing_count,
        "preserved_unknown_field_count": len(unknown_names(source_payload)),
        "conflict_count": len(conflicts),
        "target_schema_version": normalized_payload.get("schema_version"),
    }


def _normalize_solution_with_details(
    document: dict[str, Any],
    *,
    source_sha256: str | None = None,
    source_path: str | None = None,
    allow_draft: bool = False,
) -> dict[str, Any]:
    """Return a normalized solution envelope without mutating ``document``."""

    if not isinstance(document, dict):
        raise ContractError(
            "solution document root must be an object",
            stage="NORMALIZE",
            evidence=[{"path": "/"}],
        )
    if ENVELOPE not in document or not isinstance(document.get(ENVELOPE), dict):
        raise ContractError(
            "missing top-level solution_interface envelope",
            stage="NORMALIZE",
            evidence=[{"path": f"/{ENVELOPE}"}],
        )
    original_payload = deepcopy(document[ENVELOPE])
    raw_version = original_payload.get("schema_version")
    if raw_version not in {"1.0", "1.1"}:
        raise ContractError(
            "solution_interface schema_version must be 1.0 or 1.1",
            stage="NORMALIZE",
            evidence=[{"path": "/schema_version"}],
        )
    if not isinstance(original_payload.get("source_strategy_schema"), str):
        raise ContractError(
            "solution_interface.source_strategy_schema is required",
            stage="NORMALIZE",
            evidence=[{"path": "/source_strategy_schema"}],
        )
    if original_payload.get("document_status") == "draft" and not allow_draft:
        raise InputBlocker(
            "draft solution requires explicit --allow-draft",
            stage="NORMALIZE",
            evidence=[{"path": "/document_status"}],
            required_action="Rerun with --allow-draft only for an approved draft pilot",
        )
    derived_payload, derived_fields = derive_legacy_context(original_payload)
    if source_path is not None:
        validate_document(
            "solution",
            document,
            Path(source_path),
            allow_draft=allow_draft,
        )
    else:
        schema_document = deepcopy(document)
        schema_document[ENVELOPE] = derived_payload
        schema_name = f"solution-interface-{raw_version}.schema.json"
        errors = get_schema_repository().errors(schema_name, schema_document)
        if errors:
            raise ContractError(
                "solution input schema validation failed",
                stage="NORMALIZE",
                evidence=_schema_error_evidence(errors),
            )
    output_payload = deepcopy(derived_payload)
    framework_route_count = 0
    case_routing_count = 0
    conflicts: list[dict[str, Any]] = []
    if raw_version == "1.0":
        output_payload["schema_version"] = "1.1"
        routes = output_payload.get("framework_routes")
        if isinstance(routes, list):
            normalized_routes: list[Any] = []
            for route in routes:
                if isinstance(route, dict):
                    normalized_routes.append(_legacy_route_hint(route))
                    framework_route_count += 1
                else:
                    normalized_routes.append(deepcopy(route))
            output_payload["framework_routes"] = normalized_routes
        candidates = output_payload.get("case_candidates")
        if isinstance(candidates, list):
            normalized_candidates: list[Any] = []
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    normalized_candidates.append(deepcopy(candidate))
                    continue
                normalized = deepcopy(candidate)
                automation_route = normalized.get("automation_route")
                routing = normalized.get("routing")
                if routing is None and isinstance(automation_route, str):
                    normalized["routing"] = _case_routing(automation_route)
                    case_routing_count += 1
                elif isinstance(routing, dict) and isinstance(automation_route, str):
                    expected_framework = ROUTE_HINTS.get(
                        automation_route,
                        ("unknown", None),
                    )[1]
                    declared = routing.get("framework_hint")
                    if declared != expected_framework:
                        conflict = {
                            "code": "legacy_automation_route_conflict",
                            "case_id": normalized.get("id"),
                            "field": "routing.framework_hint",
                            "legacy_value": expected_framework,
                            "declared_value": declared,
                            "message": (
                                "declared routing.framework_hint wins; "
                                "legacy automation_route is retained"
                            ),
                        }
                        conflicts.append(conflict)
                        existing = normalized.get("conflicts")
                        if isinstance(existing, list):
                            existing.append(deepcopy(conflict))
                        else:
                            normalized["conflicts"] = [deepcopy(conflict)]
                normalized_candidates.append(normalized)
            output_payload["case_candidates"] = normalized_candidates
        existing_conflicts = output_payload.get("conflicts")
        if conflicts:
            if isinstance(existing_conflicts, list):
                existing_conflicts.extend(deepcopy(conflicts))
            else:
                output_payload["conflicts"] = deepcopy(conflicts)
    metadata = output_payload.get("normalization_metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    metadata.update(
        {
            "source_schema_version": raw_version,
            "target_schema_version": "1.1",
            "normalizer_version": NORMALIZER_VERSION,
            "source_sha256": source_sha256,
            "derived_fields": sorted(
                set(
                    list(metadata.get("derived_fields", []))
                    if isinstance(metadata.get("derived_fields"), list)
                    else []
                )
                | set(derived_fields)
            ),
        }
    )
    output_payload["normalization_metadata"] = metadata
    output = deepcopy(document)
    output[ENVELOPE] = output_payload
    if source_path is not None:
        validate_document(
            "solution",
            output,
            Path(source_path),
            allow_draft=allow_draft,
        )
    stats = _normalization_stats(
        original_payload,
        output_payload,
        framework_route_count=framework_route_count,
        case_routing_count=case_routing_count,
        conflicts=conflicts,
    )
    metadata["derived_fields"] = sorted(set(derived_fields))
    return {
        "document": output,
        "source_schema_version": raw_version,
        "target_schema_version": "1.1",
        "derived_fields": sorted(set(derived_fields)),
        "conflicts": deepcopy(conflicts),
        "stats": stats,
    }


def normalize_solution(
    document: dict[str, Any],
    *,
    source_sha256: str | None = None,
    source_path: str | None = None,
    allow_draft: bool = False,
) -> dict[str, Any]:
    """Return only the normalized document as required by the public API."""

    return _normalize_solution_with_details(
        document,
        source_sha256=source_sha256,
        source_path=source_path,
        allow_draft=allow_draft,
    )["document"]
