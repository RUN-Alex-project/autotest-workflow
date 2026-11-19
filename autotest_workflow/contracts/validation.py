"""JSON Schema and cross-field business validation for handoff contracts."""

from __future__ import annotations

import json
import re
import hashlib
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource
from referencing.jsonschema import DRAFT202012

from autotest_workflow.io.hashes import semantic_sha256, sha256_file
from autotest_workflow.security.paths import resolve_contract_artifact

from .constants import (
    CONTEXT_FIELDS,
    KIND_SCHEMAS,
    VALID_TRANSITIONS,
    WORKFLOW_STAGES,
)
from .errors import ContractError, InputBlocker, SecurityViolation
from .loader import load_document
from .semantics import (
    first_case_difference,
    normalize_case_semantics,
    normalize_semantic_value,
)
from .versions import ContractVersion

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_ROOT = PROJECT_ROOT / "schemas"
_REQUIRED_RE = re.compile(r"'([^']+)' is a required property")


def _json_pointer(parts: Iterable[Any]) -> str:
    escaped = [
        str(part).replace("~", "~0").replace("/", "~1")
        for part in parts
    ]
    return "/" + "/".join(escaped) if escaped else ""


class SchemaRepository:
    def __init__(self, root: Path = SCHEMA_ROOT) -> None:
        self.root = Path(root)
        self.documents: dict[str, dict[str, Any]] = {}
        self.resources: dict[str, Resource[Any]] = {}
        for path in sorted(self.root.glob("*.schema.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            self.documents[path.name] = document
            self.resources[path.name] = Resource.from_contents(
                document,
                default_specification=DRAFT202012,
            )

        def retrieve(uri: str) -> Resource[Any]:
            name = Path(urlparse(uri).path).name
            resource = self.resources.get(name)
            if resource is None:
                raise NoSuchResource(ref=uri)
            return resource

        self.registry = Registry(retrieve=retrieve)

    def validator(self, schema_name: str) -> Draft202012Validator:
        try:
            schema = self.documents[schema_name]
        except KeyError as exc:
            raise ContractError(
                f"schema is not available: {schema_name}",
                stage="VALIDATE",
                evidence=[{"path": "/schema"}],
            ) from exc
        return Draft202012Validator(
            schema,
            registry=self.registry,
            format_checker=FormatChecker(),
        )

    def errors(self, schema_name: str, document: Any) -> list[Any]:
        return sorted(
            self.validator(schema_name).iter_errors(document),
            key=lambda error: _json_pointer(error.absolute_path),
        )

    def definition_errors(
        self,
        schema_name: str,
        definition_name: str,
        document: Any,
    ) -> list[Any]:
        definition = self.documents[schema_name]["$defs"][definition_name]
        validator = self.validator(schema_name).evolve(schema=definition)
        return sorted(
            validator.iter_errors(document),
            key=lambda error: _json_pointer(error.absolute_path),
        )


_SCHEMA_REPOSITORY: SchemaRepository | None = None


def get_schema_repository(root: Path = SCHEMA_ROOT) -> SchemaRepository:
    global _SCHEMA_REPOSITORY
    if _SCHEMA_REPOSITORY is None or _SCHEMA_REPOSITORY.root != Path(root):
        _SCHEMA_REPOSITORY = SchemaRepository(root)
    return _SCHEMA_REPOSITORY


def derive_legacy_context(
    payload: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Derive missing legacy context on an in-memory copy."""

    if not isinstance(payload, dict):
        raise ContractError(
            "handoff payload must be an object",
            evidence=[{"path": "/"}],
        )
    derived = deepcopy(payload)
    status = derived.get("document_status")
    if status not in {"draft", "final"}:
        raise ContractError(
            "document_status must be draft or final",
            evidence=[{"path": "/document_status"}],
        )
    expected_mode = "draft" if status == "draft" else "formal"
    fields: list[str] = []
    defaults: tuple[tuple[str, Any], ...] = (
        ("validation_mode", expected_mode),
        ("acceptance_eligible", False),
        ("release_gate_eligible", False),
    )
    for field, default in defaults:
        if field not in derived:
            derived[field] = default
            fields.append(field)
    if derived.get("validation_mode") != expected_mode:
        raise ContractError(
            "validation_mode conflicts with document_status",
            evidence=[
                {"path": "/document_status"},
                {"path": "/validation_mode"},
            ],
        )
    acceptance = derived.get("acceptance_eligible")
    release = derived.get("release_gate_eligible")
    if not isinstance(acceptance, bool) or not isinstance(release, bool):
        raise ContractError(
            "eligibility fields must be booleans",
            evidence=[
                {"path": "/acceptance_eligible"},
                {"path": "/release_gate_eligible"},
            ],
        )
    if acceptance or release:
        raise ContractError(
            "standalone handoff documents cannot claim formal eligibility",
            evidence=[
                {"path": "/acceptance_eligible"},
                {"path": "/release_gate_eligible"},
            ],
        )
    if status == "draft" and (acceptance or release):
        raise ContractError(
            "draft documents must keep formal eligibility false",
            evidence=[
                {"path": "/acceptance_eligible"},
                {"path": "/release_gate_eligible"},
            ],
        )
    return derived, sorted(fields)


def _schema_error_evidence(errors: list[Any]) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for error in errors:
        parts = list(error.absolute_path)
        if error.validator == "required":
            match = _REQUIRED_RE.search(error.message)
            if match:
                parts.append(match.group(1))
        pointer = _json_pointer(parts)
        pointers = [pointer]
        for envelope in ("/strategy_interface/", "/solution_interface/"):
            if pointer.startswith(envelope):
                pointers.append(pointer[len(envelope) - 1:])
        command_parent = pointer.rsplit("/", 1)[0]
        if re.fullmatch(r"/cases/[0-9]+/commands/[0-9]+", pointer):
            pointers.append(command_parent)
        for candidate in dict.fromkeys(pointers):
            evidence.append(
                {
                    "path": candidate,
                    "validator": error.validator,
                    "message": error.message,
                }
            )
    return evidence


def _envelope_for(kind: str, document: dict[str, Any]) -> str | None:
    if kind == "strategy":
        return "strategy_interface"
    if kind == "solution":
        return "solution_interface"
    return None


def _detect_version(kind: str, payload: dict[str, Any]) -> ContractVersion:
    location = "schema_version"
    if kind == "strategy":
        return ContractVersion.parse(payload.get(location), location=location)
    if kind == "solution":
        return ContractVersion.parse(payload.get(location), location=location)
    if kind in {
        "design",
        "implementation",
        "verification",
        "workflow",
        "workflow-event",
        "intake",
        "probe",
        "routes",
        "adapter",
        "contract-vector",
        "repair",
        "authorization",
        "acceptance-matrix",
        "review-evidence",
    }:
        return ContractVersion.parse(payload.get(location), location=location)
    raise ContractError(
        f"unsupported contract kind: {kind}",
        stage="VALIDATE",
        evidence=[{"path": "/kind"}],
    )


def _schema_name(kind: str, version: ContractVersion) -> str:
    if kind == "strategy":
        if version != ContractVersion(1, 1):
            raise ContractError(
                "strategy_interface only supports version 1.1",
                evidence=[{"path": "/schema_version"}],
            )
        return "strategy-interface-1.1.schema.json"
    if kind == "solution":
        if version.major != 1 or version.minor not in {0, 1}:
            raise ContractError(
                "solution_interface supports versions 1.0 and 1.1",
                evidence=[{"path": "/schema_version"}],
            )
        return f"solution-interface-{version}.schema.json"
    schema = KIND_SCHEMAS.get(kind)
    if schema is None:
        raise ContractError(
            f"unsupported contract kind: {kind}",
            stage="VALIDATE",
            evidence=[{"path": "/kind"}],
        )
    version_match = re.search(r"-(\d+\.\d+)\.schema\.json$", schema)
    if version_match is None:
        raise ContractError(
            f"schema filename has no contract version: {schema}",
            stage="VALIDATE",
            evidence=[{"path": "/schema"}],
        )
    expected = ContractVersion.parse(version_match.group(1), location="schema_version")
    if version != expected:
        raise ContractError(
            f"{kind} only supports schema version {expected}",
            evidence=[{"path": "/schema_version"}],
        )
    return schema


def _context(payload: dict[str, Any]) -> dict[str, Any]:
    return {field: deepcopy(payload.get(field)) for field in CONTEXT_FIELDS}


def _ensure_draft_allowed(payload: dict[str, Any], allow_draft: bool) -> None:
    if payload.get("document_status") == "draft" and not allow_draft:
        raise InputBlocker(
            "draft document requires explicit --allow-draft",
            stage="VALIDATE",
            evidence=[{"path": "/document_status"}],
            required_action="Rerun with --allow-draft only for an approved draft pilot",
            details=_context(payload),
        )


def _ensure_context_invariants(payload: dict[str, Any], allow_draft: bool) -> None:
    status = payload.get("document_status")
    if status is None:
        return
    expected_mode = "draft" if status == "draft" else "formal"
    if status not in {"draft", "final"} or payload.get("validation_mode") != expected_mode:
        raise InputBlocker(
            "validation_mode conflicts with document_status",
            stage="VALIDATE",
            evidence=[
                {"path": "/document_status"},
                {"path": "/validation_mode"},
            ],
            required_action="Use final/formal or draft/draft context consistently",
            details=_context(payload),
        )
    _ensure_draft_allowed(payload, allow_draft)
    if status == "draft" and (
        payload.get("acceptance_eligible") is True
        or payload.get("release_gate_eligible") is True
    ):
        raise InputBlocker(
            "draft context cannot grant formal eligibility",
            stage="VALIDATE",
            evidence=[
                {"path": "/acceptance_eligible"},
                {"path": "/release_gate_eligible"},
            ],
            details=_context(payload),
        )


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_design_relationships(document: dict[str, Any]) -> None:
    cases = document.get("test_cases") or []
    case_by_id = {
        str(case.get("id")): case
        for case in cases
        if isinstance(case, dict)
    }
    traced: dict[str, set[str]] = {case_id: set() for case_id in case_by_id}
    requirement_ids: set[str] = set()
    for index, entry in enumerate(document.get("requirement_traceability") or []):
        if not isinstance(entry, dict):
            continue
        requirement_id = entry.get("requirement_id")
        if not _nonempty_string(requirement_id):
            raise InputBlocker(
                "requirement_traceability contains an empty requirement ID",
                stage="VALIDATE",
                evidence=[{"path": f"/requirement_traceability/{index}/requirement_id"}],
            )
        requirement_id = requirement_id.strip()
        if requirement_id in requirement_ids:
            raise InputBlocker(
                f"duplicate requirement in requirement_traceability: {requirement_id}",
                stage="VALIDATE",
                evidence=[{"path": f"/requirement_traceability/{index}/requirement_id"}],
            )
        requirement_ids.add(requirement_id)
        for case_id in entry.get("case_ids") or []:
            if case_id not in case_by_id:
                raise InputBlocker(
                    f"requirement_traceability references unknown case: {case_id}",
                    stage="VALIDATE",
                    case_id=str(case_id),
                    evidence=[{"path": f"/requirement_traceability/{index}/case_ids", "case": case_id}],
                )
            traced[case_id].add(requirement_id)

    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            continue
        case_id = str(case.get("id"))
        actual = {
            item.strip()
            for item in case.get("requirement_ids") or []
            if isinstance(item, str)
        }
        if actual != traced.get(case_id, set()):
            raise InputBlocker(
                f"requirement traceability mismatch for case {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/test_cases/{index}/requirement_ids", "requirement": sorted(actual)}],
                required_action="Align requirement_ids with requirement_traceability",
            )

    covered: set[str] = set()
    for index, entry in enumerate(document.get("coverage_matrix") or []):
        if not isinstance(entry, dict):
            continue
        for case_id in entry.get("case_ids") or []:
            if case_id not in case_by_id:
                raise InputBlocker(
                    f"coverage_matrix references unknown case: {case_id}",
                    stage="VALIDATE",
                    case_id=str(case_id),
                    evidence=[{"path": f"/coverage_matrix/{index}/case_ids", "case": case_id}],
                )
            covered.add(case_id)
    if covered != set(case_by_id):
        raise InputBlocker(
            "coverage_matrix does not cover the exact design case set",
            stage="VALIDATE",
            evidence=[{"path": "/coverage_matrix", "case": sorted(set(case_by_id) - covered)}],
        )


def _validate_design_business(document: dict[str, Any]) -> None:
    cases = document.get("test_cases")
    if not isinstance(cases, list):
        return
    if document.get("document_status") == "final" and not cases:
        raise InputBlocker(
            "final design must contain at least one test case",
            stage="VALIDATE",
            evidence=[{"path": "/test_cases"}],
            required_action="Add a complete final test case or mark the design as draft",
            details=_context(document),
        )
    seen: set[str] = set()
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            continue
        case_id = str(case.get("id", ""))
        if case_id in seen:
            raise InputBlocker(
                f"duplicate test case id: {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/test_cases/{index}/id", "case_id": case_id}],
                required_action="Assign a unique test case ID",
                details=_context(document),
            )
        seen.add(case_id)
        target = case.get("target_object")
        if (
            not isinstance(target, dict)
            or not _nonempty_string(target.get("type"))
            or not _nonempty_string(target.get("identifier"))
        ):
            raise InputBlocker(
                f"test case {case_id} is missing a complete target_object",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/test_cases/{index}/target_object", "field": "target_object"}],
                required_action="Provide target_object.type and target_object.identifier",
                details=_context(document),
            )
        for field in ("actions", "success_criteria"):
            value = case.get(field)
            if (
                not isinstance(value, list)
                or not value
                or any(not _nonempty_string(item) for item in value)
            ):
                raise InputBlocker(
                    f"test case {case_id} is missing non-empty {field}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": f"/test_cases/{index}/{field}", "field": field}],
                    required_action=f"Provide at least one concrete {field} value",
                    details=_context(document),
                )
        requirements = case.get("requirement_ids")
        if not isinstance(requirements, list) or any(
            not _nonempty_string(item) for item in requirements
        ):
            raise InputBlocker(
                f"test case {case_id} contains an empty requirement ID",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/test_cases/{index}/requirement_ids", "field": "requirement_ids"}],
                required_action="Use non-empty requirement IDs",
                details=_context(document),
            )
        normalized_requirements = [item.strip() for item in requirements]
        if len(set(normalized_requirements)) != len(normalized_requirements):
            raise InputBlocker(
                f"test case {case_id} contains duplicate requirement IDs",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/test_cases/{index}/requirement_ids", "field": "requirement_ids"}],
                required_action="Deduplicate requirement_ids",
                details=_context(document),
            )
        if (
            not isinstance(requirements, list)
            or (
                not requirements
                and not _nonempty_string(case.get("traceability_exclusion_reason"))
            )
        ):
            raise InputBlocker(
                f"test case {case_id} has no requirement traceability",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/test_cases/{index}/requirement_ids", "field": "requirement_ids"}],
                required_action="Provide requirement_ids or a traceability exclusion reason",
                details=_context(document),
            )
        if case.get("automation_status") in {"blocked", "manual"}:
            blockers = case.get("automation_blockers")
            if not isinstance(blockers, list) or not any(
                _nonempty_string(item) for item in blockers
            ):
                raise InputBlocker(
                    f"test case {case_id} requires automation_blockers for "
                    f"automation_status={case.get('automation_status')}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": f"/test_cases/{index}/automation_blockers", "field": "automation_blockers"}],
                    required_action="Explain why automation is blocked or manual",
                    details=_context(document),
                )
        if case.get("preconditions") == [] and not _nonempty_string(
            case.get("preconditions_note")
        ):
            raise InputBlocker(
                f"test case {case_id} empty preconditions require preconditions_note",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/test_cases/{index}/preconditions", "field": "preconditions"}],
                required_action="Explain why preconditions are empty",
                details=_context(document),
            )
    _validate_design_relationships(document)


def _normalized_file_sha256(path: Path) -> str:
    text = path.read_bytes().decode("utf-8-sig", errors="strict")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    return hashlib.sha256(normalized).hexdigest()


def _validate_design_source(
    document: dict[str, Any],
    source_path: Path,
    allow_draft: bool,
) -> None:
    artifacts = document.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts or not isinstance(artifacts[0], dict):
        raise ContractError(
            "design artifacts[] must include the test_cases source",
            stage="VALIDATE",
            evidence=[{"path": "/artifacts"}],
        )
    artifact = artifacts[0]
    relative = artifact.get("source_test_cases_path")
    quarantined = resolve_contract_artifact(source_path.parent, relative)
    try:
        source_document = load_document(quarantined)
    except SecurityViolation:
        raise
    except ContractError:
        raise
    source_errors = get_schema_repository().definition_errors(
        "design-interface-1.0.schema.json",
        "testCasesSource",
        source_document,
    )
    if source_errors:
        raise ContractError(
            "test_cases.yaml source schema validation failed",
            stage="VALIDATE",
            evidence=_schema_error_evidence(source_errors),
        )
    _ensure_context_invariants(source_document, allow_draft)
    top_context = _context(document)
    artifact_context = _context(artifact)
    source_context = _context(source_document)
    for field, expected in top_context.items():
        if artifact_context.get(field) != expected:
            raise InputBlocker(
                f"design artifact context mismatch at {field}",
                stage="VALIDATE",
                evidence=[{"path": f"/artifacts/0/{field}", "field": field}],
                details=top_context,
            )
        if source_context.get(field) != expected:
            raise InputBlocker(
                f"test_cases.yaml context mismatch at {field}",
                stage="VALIDATE",
                evidence=[{"path": f"/{field}", "field": field}],
                details=top_context,
            )
    source_cases = source_document.get("test_cases")
    if isinstance(source_cases, list):
        seen: set[str] = set()
        for index, case in enumerate(source_cases):
            if not isinstance(case, dict):
                continue
            case_id = str(case.get("id", ""))
            if case_id in seen:
                raise InputBlocker(
                    f"duplicate test case id in source: {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": f"/test_cases/{index}/id", "case_id": case_id}],
                    required_action="Assign a unique test case ID in test_cases.yaml",
                    details=_context(document),
                )
            seen.add(case_id)
    expected_hash = artifact.get("source_test_cases_sha256")
    source_bytes = quarantined.read_bytes()
    source_text = source_bytes.decode("utf-8-sig", errors="strict")
    normalized_bytes = source_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    actual_hash = _normalized_file_sha256(quarantined)
    if expected_hash != actual_hash:
        raise ContractError(
            "source_test_cases_sha256 does not match the source test_cases file",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/artifacts/0/source_test_cases_sha256",
                    "expected": expected_hash,
                    "actual": actual_hash,
                }
            ],
        )
    if artifact.get("sha256") != actual_hash:
        raise ContractError(
            "design artifact sha256 does not match the source test_cases file",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/artifacts/0/sha256",
                    "expected": artifact.get("sha256"),
                    "actual": actual_hash,
                }
            ],
        )
    snapshot = document.get("test_cases")
    normalized_snapshot = [normalize_case_semantics(case) for case in snapshot or []]
    normalized_source = [normalize_case_semantics(case) for case in source_cases or []]
    if normalized_snapshot != normalized_source:
        field, index = first_case_difference(snapshot or [], source_cases or [])
        pointer = "/test_cases"
        if index is not None:
            pointer += f"/{index}"
            if field:
                pointer += f"/{field}"
        label = field or "test_cases"
        raise ContractError(
            f"design snapshot differs from test_cases.yaml at {label}",
            stage="VALIDATE",
            evidence=[{"path": pointer, "field": label}],
        )
    expected_semantic = artifact.get("source_test_cases_semantic_sha256")
    accepted_semantic_hashes = {
        semantic_sha256(source_document),
        semantic_sha256(normalize_semantic_value(source_document)),
    }
    if expected_semantic not in accepted_semantic_hashes:
        raise ContractError(
            "source_test_cases_semantic_sha256 does not match the source semantics",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/artifacts/0/source_test_cases_semantic_sha256",
                    "expected": expected_semantic,
                    "accepted": sorted(accepted_semantic_hashes),
                }
            ],
        )


def _parse_timestamp(value: Any, *, path: str) -> datetime:
    if not isinstance(value, str):
        raise ContractError(
            "timestamp must be an RFC3339 string",
            evidence=[{"path": path}],
        )
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractError(
            "timestamp must be an RFC3339 string",
            evidence=[{"path": path}],
        ) from exc
    if parsed.tzinfo is None:
        raise ContractError(
            "timestamp must include a timezone",
            evidence=[{"path": path}],
        )
    return parsed.astimezone(timezone.utc)


def _validate_workflow(document: dict[str, Any]) -> None:
    stages = document.get("stages")
    if isinstance(stages, list):
        names = [
            stage.get("name")
            for stage in stages
            if isinstance(stage, dict)
        ]
        if names != list(WORKFLOW_STAGES):
            raise InputBlocker(
                "workflow stages do not follow the fixed stage order",
                stage="VALIDATE",
                evidence=[{"path": "/stages"}],
                required_action="Restore the fixed workflow stage order",
            )
        for stage_index, stage in enumerate(stages):
            if not isinstance(stage, dict):
                continue
            history = stage.get("history")
            if isinstance(history, list):
                for history_index, transition in enumerate(history):
                    if not isinstance(transition, dict):
                        continue
                    previous = transition.get("from")
                    current = transition.get("to")
                    allowed = VALID_TRANSITIONS.get(str(previous), set())
                    if current not in allowed:
                        raise InputBlocker(
                            f"illegal workflow transition: {previous} -> {current}",
                            stage="VALIDATE",
                            evidence=[
                                {"path": f"/stages/{stage_index}/history/{history_index}/from"},
                                {"path": f"/stages/{stage_index}/history/{history_index}/to"},
                            ],
                            required_action="Use an allowed stage transition history",
                        )
    created = document.get("created_at")
    updated = document.get("updated_at")
    if created is not None and updated is not None:
        if _parse_timestamp(updated, path="/updated_at") < _parse_timestamp(
            created,
            path="/created_at",
        ):
            raise InputBlocker(
                "updated_at cannot precede created_at",
                stage="VALIDATE",
                evidence=[{"path": "/updated_at"}],
                required_action="Correct the workflow timestamps",
            )
    artifacts = document.get("artifacts")
    if isinstance(artifacts, list):
        groups: dict[str, int] = {}
        for artifact in artifacts:
            if isinstance(artifact, dict) and isinstance(artifact.get("artifact_id"), str):
                artifact_id = artifact["artifact_id"]
                groups[artifact_id] = groups.get(artifact_id, 0) + 1
        duplicates = {
            artifact_id: count - 1
            for artifact_id, count in groups.items()
            if count > 1
        }
        if duplicates:
            evidence = [
                {
                    "path": "/artifacts",
                    "artifact_id": artifact_id,
                    "duplicate_group_count": count,
                }
                for artifact_id, count in sorted(duplicates.items())
            ]
            raise InputBlocker(
                "artifact registry contains duplicate artifact IDs",
                stage="VALIDATE",
                evidence=evidence,
                required_action="Keep one artifact record per artifact_id",
            )


def _workflow_event_contract_error(document: dict[str, Any]) -> ContractError | None:
    transition = document.get("transition")
    if not isinstance(transition, dict):
        return None
    previous = transition.get("from")
    current = transition.get("to")
    if previous == "pending" and current == "approved":
        return ContractError(
            "workflow_event transition pending -> approved is invalid",
            stage="VALIDATE",
            evidence=[
                {"path": "/transition/from"},
                {"path": "/transition/to"},
            ],
        )
    return None


def _validate_artifact_paths(document: dict[str, Any], source_path: Path) -> None:
    artifacts = document.get("artifacts")
    if not isinstance(artifacts, list):
        return
    root = source_path.parent.resolve()
    for index, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict):
            continue
        for field in ("path", "source_path"):
            relative = artifact.get(field)
            if not isinstance(relative, str) or not relative.strip():
                continue
            try:
                resolve_contract_artifact(root, relative)
            except SecurityViolation as exc:
                exc.error_type = "security_violation"
                exc.evidence = [
                    {
                        "path": f"/artifacts/{index}/{field}",
                        "value": relative,
                        "root": str(root),
                    }
                ]
                raise


def _adapter_contract_error(document: dict[str, Any]) -> ContractError | None:
    if (
        document.get("verdict") == "not_run"
        and not isinstance(document.get("reason_code"), str)
    ):
        return ContractError(
            "adapter not_run verdict requires a reason_code",
            stage="VALIDATE",
            evidence=[{"path": "/verdict"}],
        )
    return None


def _validate_workflow_event_business(
    document: dict[str, Any],
) -> dict[str, Any]:
    event_type = document.get("event_type")
    eligibility = document.get("eligibility_request")
    if event_type not in {"acceptance_gate", "release_gate"} and isinstance(
        eligibility,
        dict,
    ) and (
        eligibility.get("acceptance_eligible") is True
        or eligibility.get("release_gate_eligible") is True
    ):
        raise InputBlocker(
            "ordinary workflow events cannot grant formal eligibility",
            stage="VALIDATE",
            evidence=[{"path": "/eligibility_request/acceptance_eligible"}],
            required_action="Use the appropriate gate event with complete evidence",
            details={
                "acceptance_eligible": False,
                "release_gate_eligible": False,
            },
        )
    if event_type in {"acceptance_gate", "release_gate"}:
        evidence = document.get("gate_evidence")
        if isinstance(evidence, dict) and not evidence and event_type == "acceptance_gate":
            raise InputBlocker(
                "acceptance_gate requires complete gate evidence",
                stage="VALIDATE",
                evidence=[{"path": "/gate_evidence"}],
                required_action="Attach the acceptance matrix and verification evidence",
                details={
                    "acceptance_eligible": False,
                    "release_gate_eligible": False,
                },
            )
        required = {
            "acceptance_matrix_artifact_id",
            "verification_report_artifact_id",
            "test_review_id",
            "se_review_evidence_artifact_id",
            "open_blockers",
        }
        if event_type == "release_gate":
            required.add("release_authorization_artifact_id")
        if not isinstance(evidence, dict) or not required.issubset(evidence):
            raise ContractError(
                f"{event_type} gate_evidence is incomplete",
                stage="VALIDATE",
                evidence=[{"path": "/gate_evidence"}],
                required_action="Provide all required acceptance and release evidence references",
            )
    return {
        "acceptance_eligible": False,
        "release_gate_eligible": False,
    }


def _recursive_secret_keys(value: Any, prefix: str = "") -> list[str]:
    paths: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            pointer = f"{prefix}/{key}"
            if (
                isinstance(key, str)
                and re.search(
                    r"(?i)(?:password|passwd|secret|token|api[_-]?key|private[_-]?key)",
                    key,
                )
            ):
                paths.append(pointer)
            paths.extend(_recursive_secret_keys(child, pointer))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            paths.extend(_recursive_secret_keys(child, f"{prefix}/{index}"))
    return paths


def _validate_authorization(document: dict[str, Any]) -> None:
    secret_paths = _recursive_secret_keys(document)
    if secret_paths:
        raise ContractError(
            "authorization must not contain secret-bearing fields",
            stage="VALIDATE",
            evidence=[{"path": path} for path in secret_paths],
            required_action="Remove secrets from the authorization record",
        )
    granted = _parse_timestamp(document.get("granted_at"), path="/granted_at")
    expires = _parse_timestamp(document.get("expires_at"), path="/expires_at")
    if expires <= granted:
        raise ContractError(
            "authorization expires_at must be later than granted_at",
            stage="VALIDATE",
            evidence=[{"path": "/expires_at"}],
        )
    if expires <= datetime.now(timezone.utc):
        raise ContractError(
            "authorization has expired",
            stage="VALIDATE",
            evidence=[{"path": "/expires_at"}],
        )


def _find_run_path(source_path: Path, explicit_run_path: Path | None) -> Path | None:
    if explicit_run_path is not None:
        return explicit_run_path
    for parent in (source_path.parent, *source_path.parents):
        for name in ("workflow-run.yaml", "valid-workflow-run.yaml"):
            candidate = parent / name
            if candidate.is_file():
                return candidate
    return None


def _load_run_context(
    source_path: Path,
    explicit_run_path: Path | None,
    *,
    required: bool,
) -> tuple[Path, dict[str, Any]] | None:
    run_path = _find_run_path(source_path, explicit_run_path)
    if run_path is None or not run_path.is_file():
        if required:
            raise InputBlocker(
                "workflow run context is required for cross-document validation",
                stage="VALIDATE",
                evidence=[{"path": "/run", "input": str(source_path)}],
                required_action="Provide --run or place workflow-run.yaml beside the input or an ancestor",
            )
        return None
    return run_path, load_document(run_path)


def _review_context(
    document: dict[str, Any],
    source_path: Path,
    explicit_run_path: Path | None,
    allow_draft: bool,
) -> None:
    if document.get("reviewer_role") != "SE":
        raise InputBlocker(
            "review evidence reviewer_role must be SE",
            stage="VALIDATE",
            case_id=document.get("review_id"),
            evidence=[{"path": "/reviewer_role"}],
            required_action="Use a valid SE review identity",
        )
    artifacts = document.get("reviewed_artifacts")
    if not isinstance(artifacts, list):
        return
    for index, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict):
            continue
        digest = artifact.get("sha256")
        if digest == "0" * 64:
            raise InputBlocker(
                "reviewed artifact hash is not valid evidence",
                stage="VALIDATE",
                case_id=document.get("review_id"),
                evidence=[{"path": f"/reviewed_artifacts/{index}/sha256"}],
                required_action="Bind the review to the active artifact hash",
            )
    context = _load_run_context(source_path, explicit_run_path, required=True)
    assert context is not None
    run_path, run = context
    validate_document("workflow", run, run_path, allow_draft=allow_draft)
    if isinstance(run, dict):
        if document.get("run_id") != run.get("run_id"):
            raise InputBlocker(
                "review evidence run_id does not match workflow-run.yaml",
                stage="VALIDATE",
                case_id=document.get("review_id"),
                evidence=[{"path": "/run_id"}],
                required_action="Use the current run ID",
            )
        source_revision = (run.get("source_control") or {}).get("revision")
        if document.get("source_revision") != source_revision:
            raise InputBlocker(
                "review evidence source_revision does not match the workflow run",
                stage="VALIDATE",
                case_id=document.get("review_id"),
                evidence=[{"path": "/source_revision"}],
                required_action="Review the current source revision",
            )
        agents = run.get("agents") if isinstance(run.get("agents"), list) else []
        se_agents = [
            agent.get("agent_id")
            for agent in agents
            if isinstance(agent, dict) and agent.get("role") == "SE"
        ]
        if len(se_agents) != 1 or document.get("reviewer_session_id") != se_agents[0]:
            raise InputBlocker(
                "review evidence reviewer_session_id must identify the unique SE agent",
                stage="VALIDATE",
                case_id=document.get("review_id"),
                evidence=[{"path": "/reviewer_session_id"}],
                required_action="Use the registered SE agent ID",
            )
        if document.get("decision") == "approved" and document.get("open_blockers"):
            raise InputBlocker(
                "approved review evidence cannot retain open_blockers",
                stage="VALIDATE",
                case_id=document.get("review_id"),
                evidence=[{"path": "/open_blockers"}],
                required_action="Resolve blockers or use a non-approved decision",
            )
        active = {
            artifact.get("artifact_id"): artifact
            for artifact in run.get("artifacts", [])
            if isinstance(artifact, dict) and artifact.get("status") == "active"
        }
        for index, artifact in enumerate(artifacts):
            if not isinstance(artifact, dict):
                continue
            current = active.get(artifact.get("artifact_id"))
            if current is None or artifact.get("sha256") != current.get("sha256"):
                raise InputBlocker(
                    "reviewed artifact hash does not match the active run artifact",
                    stage="VALIDATE",
                    case_id=document.get("review_id"),
                    evidence=[{"path": f"/reviewed_artifacts/{index}/sha256"}],
                    required_action="Review the current active artifact hash",
                )
    previous_id = document.get("previous_review_id")
    reviews_dir = run_path.parent / "docs" / "reviews"
    review_documents: list[tuple[Path, dict[str, Any]]] = []
    seen_review_ids: dict[str, Path] = {}
    if reviews_dir.is_dir():
        for path in sorted(reviews_dir.glob("se-review-evidence-*.json")):
            candidate = load_document(path)
            review_id = candidate.get("review_id")
            if isinstance(review_id, str):
                if review_id in seen_review_ids and seen_review_ids[review_id] != path:
                    raise InputBlocker(
                        f"duplicate review_id in review chain: {review_id}",
                        stage="VALIDATE",
                        case_id=review_id,
                        evidence=[{"path": "/review_id"}],
                    )
                seen_review_ids[review_id] = path
            review_documents.append((path, candidate))
    if previous_id is not None:
        matches = [
            candidate
            for _path, candidate in review_documents
            if candidate.get("review_id") == previous_id
        ]
        if not matches:
            raise InputBlocker(
                "previous_review_id does not resolve to an existing same-run review",
                stage="VALIDATE",
                case_id=document.get("review_id"),
                evidence=[{"path": "/previous_review_id"}],
                required_action="Reference the immediately preceding review evidence",
            )
        if matches[0].get("run_id") != document.get("run_id"):
            raise InputBlocker(
                "previous_review_id belongs to a different run",
                stage="VALIDATE",
                case_id=document.get("review_id"),
                evidence=[{"path": "/previous_review_id"}],
                required_action="Use review evidence from the same run",
            )
        candidates = [
            candidate
            for path, candidate in review_documents
            if path != source_path
            and candidate.get("run_id") == document.get("run_id")
            and candidate.get("created_at", "") <= document.get("created_at", "")
        ]
        candidates.sort(key=lambda candidate: candidate.get("created_at", ""))
        if not candidates or candidates[-1].get("review_id") != previous_id:
            raise InputBlocker(
                "previous_review_id must reference the immediately preceding review",
                stage="VALIDATE",
                case_id=document.get("review_id"),
                evidence=[{"path": "/previous_review_id"}],
                required_action="Reference the immediately preceding review in the append chain",
            )


def _validate_acceptance_business(
    document: dict[str, Any],
    source_path: Path,
    run_path: Path | None,
    allow_draft: bool,
) -> None:
    scopes = document.get("case_scopes")
    if not isinstance(scopes, list) or not scopes:
        raise InputBlocker(
            "acceptance matrix case_scopes must not be empty",
            stage="VALIDATE",
            evidence=[{"path": "/case_scopes"}],
            required_action="Provide an exact nonempty case coverage domain",
        )
    scope_by_id: dict[str, dict[str, Any]] = {}
    for index, scope in enumerate(scopes):
        if not isinstance(scope, dict):
            continue
        case_id = scope.get("case_id")
        if case_id in scope_by_id:
            raise InputBlocker(
                f"duplicate acceptance case_id: {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{index}/case_id"}],
            )
        scope_by_id[case_id] = scope
        if scope.get("acceptance_mode") not in {
            "automated",
            "manual",
            "accepted_exclusion",
        }:
            raise InputBlocker(
                "case scope has an invalid acceptance_mode",
                stage="VALIDATE",
                case_id=str(case_id or ""),
                evidence=[{"path": f"/case_scopes/{index}/acceptance_mode"}],
                required_action="Map the design automation status to an allowed acceptance mode",
            )
        if scope.get("acceptance_mode") == "accepted_exclusion":
            if not _nonempty_string(scope.get("exclusion_review_id")):
                raise InputBlocker(
                    "accepted_exclusion requires an exclusion_review_id",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": f"/case_scopes/{index}/exclusion_review_id"}],
                )
            if scope.get("evidence_ids"):
                raise InputBlocker(
                    "accepted_exclusion cannot reuse verification evidence",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": f"/case_scopes/{index}/evidence_ids"}],
                )
        elif not scope.get("evidence_ids"):
            raise InputBlocker(
                "automated/manual acceptance scope requires evidence_ids",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{index}/evidence_ids"}],
            )

    items = document.get("items") or []
    automated_ids = {
        case_id for case_id, scope in scope_by_id.items()
        if scope.get("acceptance_mode") == "automated"
    }
    item_case_ids = [
        case_id
        for item in items
        if isinstance(item, dict)
        for case_id in item.get("test_case_ids") or []
    ]
    if set(item_case_ids) != automated_ids or len(item_case_ids) != len(set(item_case_ids)):
        raise InputBlocker(
            "acceptance items do not exactly cover automated case scopes",
            stage="VALIDATE",
            evidence=[{"path": "/items", "field": "acceptance_mode"}],
        )
    for case_id in automated_ids:
        if scope_by_id[case_id].get("acceptance_mode") != "automated":
            raise InputBlocker(
                f"acceptance_mode is inconsistent for case {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": "/case_scopes/acceptance_mode"}],
            )
    manual_ids = {
        case_id for case_id, scope in scope_by_id.items()
        if scope.get("acceptance_mode") == "manual"
    }
    for case_id in manual_ids | automated_ids:
        if case_id in {entry for item in items if isinstance(item, dict) for entry in item.get("test_case_ids") or []}:
            if scope_by_id[case_id].get("acceptance_mode") != "automated":
                raise InputBlocker(
                    f"case {case_id} is present in automated items but has a different acceptance_mode",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": "/case_scopes/acceptance_mode"}],
                )

    manual_items = document.get("manual_acceptance_items") or []
    manual_case_ids = [
        case_id
        for item in manual_items
        if isinstance(item, dict)
        for case_id in item.get("test_case_ids") or item.get("case_ids") or []
    ]
    if not manual_case_ids:
        manual_case_ids = [
            item.get("case_id")
            for item in manual_items
            if isinstance(item, dict) and item.get("case_id")
        ]
    if set(manual_case_ids) != manual_ids or len(manual_case_ids) != len(set(manual_case_ids)):
        raise InputBlocker(
            "manual_acceptance_items do not exactly cover manual case scopes",
            stage="VALIDATE",
            evidence=[{"path": "/manual_acceptance_items"}],
        )
    for item in manual_items:
        if not isinstance(item, dict) or not item.get("evidence_ids") and not item.get("evidence_id"):
            raise InputBlocker(
                "manual acceptance item is missing evidence",
                stage="VALIDATE",
                evidence=[{"path": "/manual_acceptance_items", "field": "evidence"}],
            )

    uncovered = document.get("uncovered_acceptance_items") or []
    blockers = document.get("open_blockers") or []
    if uncovered and not blockers:
        raise InputBlocker(
            "uncovered acceptance items require an approved exclusion or open blocker",
            stage="VALIDATE",
            evidence=[{"path": "/uncovered_acceptance_items", "field": "exclusion"}],
            required_action="Provide exclusion review evidence or record open_blockers",
        )
    covered_item_ids = {
        item.get("acceptance_id")
        for item in items
        if isinstance(item, dict)
    }
    for entry in uncovered:
        if not isinstance(entry, dict):
            continue
        acceptance_id = entry.get("acceptance_id")
        if acceptance_id not in covered_item_ids:
            raise InputBlocker(
                f"uncovered acceptance item references unknown acceptance_id: {acceptance_id}",
                stage="VALIDATE",
                evidence=[{"path": "/uncovered_acceptance_items", "field": "exclusion"}],
            )

    run_context = _load_run_context(source_path, run_path, required=True)
    assert run_context is not None
    active_run_path, run = run_context
    validate_document("workflow", run, active_run_path, allow_draft=allow_draft)
    if document.get("run_id") != run.get("run_id"):
        raise InputBlocker(
            "acceptance matrix run_id does not match workflow run",
            stage="VALIDATE",
            evidence=[{"path": "/run_id"}],
        )

    if document.get("source_design_sha256") == "0" * 64:
        raise InputBlocker(
            "acceptance source_design_sha256 is invalid",
            stage="VALIDATE",
            evidence=[{"path": "/source_design_sha256"}],
        )
    if document.get("source_test_cases_sha256") == "0" * 64:
        raise InputBlocker(
            "acceptance source_test_cases_sha256 is invalid",
            stage="VALIDATE",
            evidence=[{"path": "/source_test_cases_sha256"}],
        )
    design_context = _find_named_document(
        source_path,
        ("valid-design.yaml", "design.yaml", "design-interface.yaml"),
    )
    verification_context = _find_named_document(
        source_path,
        ("valid-verification-report.yaml", "verification-report.yaml", "verification-report.json"),
    )
    if design_context is None or verification_context is None:
        raise InputBlocker(
            "acceptance matrix requires design requirement and verification evidence context",
            stage="VALIDATE",
            evidence=[
                {"path": "/source_design_sha256"},
                {"path": "/case_scopes/requirement_refs", "field": "requirement"},
                {"path": "/case_scopes/evidence_ids", "field": "evidence"},
            ],
            required_action="Provide design and verification report beside the matrix or an ancestor",
        )
    design_path, design = design_context
    _report_path, verification = verification_context
    if document.get("source_design_sha256") != _normalized_file_sha256(design_path):
        raise InputBlocker(
            "acceptance source_design_sha256 does not match design",
            stage="VALIDATE",
            evidence=[{"path": "/source_design_sha256"}],
        )
    design_artifact = (design.get("artifacts") or [{}])[0]
    if document.get("source_test_cases_sha256") != design_artifact.get("source_test_cases_sha256"):
        raise InputBlocker(
            "acceptance source_test_cases_sha256 does not match design source",
            stage="VALIDATE",
            evidence=[{"path": "/source_test_cases_sha256"}],
        )
    design_cases = {
        case.get("id"): case
        for case in design.get("test_cases") or []
        if isinstance(case, dict)
    }
    if set(design_cases) != set(scope_by_id):
        raise InputBlocker(
            "acceptance case scopes do not exactly cover design cases",
            stage="VALIDATE",
            evidence=[{"path": "/case_scopes", "field": "case_id"}],
        )
    mode_by_status = {
        "automatable": "automated",
        "manual": "manual",
        "blocked": "accepted_exclusion",
    }
    for case_id, scope in scope_by_id.items():
        design_case = design_cases[case_id]
        expected_mode = mode_by_status.get(design_case.get("automation_status"))
        if scope.get("acceptance_mode") != expected_mode:
            raise InputBlocker(
                f"acceptance_mode mismatch for {case_id}: expected {expected_mode}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": "/case_scopes/acceptance_mode"}],
            )
        if list(scope.get("requirement_refs") or []) != list(design_case.get("requirement_ids") or []):
            raise InputBlocker(
                f"requirement_refs mismatch for {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": "/case_scopes/requirement_refs", "field": "requirement"}],
            )
    report_results = {
        result.get("result_id"): result
        for result in verification.get("results") or []
        if isinstance(result, dict)
    }
    level_rank = {"L0": 0, "L1": 1, "L2": 2, "L3": 3}
    for case_id in automated_ids:
        scope = scope_by_id[case_id]
        required_level = design_cases[case_id].get("required_verification_level", "L0")
        for result_id in scope.get("evidence_ids") or []:
            result = report_results.get(result_id)
            if result is None:
                raise InputBlocker(
                    f"acceptance references unknown verification evidence: {result_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                )
            if result.get("case_id") != case_id or result.get("verdict") != "passed":
                raise InputBlocker(
                    f"acceptance evidence {result_id} is not a passing result for {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                )
            if level_rank[result.get("level", "L0")] < level_rank[required_level]:
                raise InputBlocker(
                    f"acceptance evidence {result_id} has insufficient level for {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                )
    for item in items:
        if not isinstance(item, dict):
            continue
        expected_evidence = {
            result_id
            for case_id in item.get("test_case_ids") or []
            for result_id in scope_by_id[case_id].get("evidence_ids") or []
        }
        if set(item.get("evidence_ids") or []) != expected_evidence:
            raise InputBlocker(
                f"acceptance item {item.get('acceptance_id')} evidence set mismatch",
                stage="VALIDATE",
                evidence=[{"path": "/items/evidence_ids", "field": "evidence"}],
            )


def _find_named_document(
    source_path: Path,
    names: tuple[str, ...],
) -> tuple[Path, dict[str, Any]] | None:
    for parent in (source_path.parent, *source_path.parents):
        for name in names:
            candidate = parent / name
            if candidate.is_file():
                return candidate, load_document(candidate)
    return None


def _validate_implementation_business(
    document: dict[str, Any],
    source_path: Path,
) -> None:
    cases = document.get("cases")
    if not isinstance(cases, list):
        return
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            continue
        if not case.get("verification_results"):
            raise InputBlocker(
                "implementation case has empty verification_results",
                stage="VALIDATE",
                case_id=case.get("case_id"),
                evidence=[{"path": f"/cases/{index}/verification_results"}],
            )

    design_context = _find_named_document(
        source_path,
        ("valid-design.yaml", "design.yaml", "design-interface.yaml"),
    )
    route_context = _find_named_document(
        source_path,
        ("valid-route.yaml", "route.yaml", "route-decision.yaml"),
    )
    verification_context = _find_named_document(
        source_path,
        ("valid-verification-report.yaml", "verification-report.yaml", "verification-report.json"),
    )
    if design_context is None or route_context is None or verification_context is None:
        raise InputBlocker(
            "implementation cross-document context is missing for case_id, "
            "source_decision_sha256, and verification_results",
            stage="VALIDATE",
            evidence=[
                {"path": "/cases/0/case_id"},
                {"path": "/cases/0/route/source_decision_sha256"},
                {"path": "/cases/0/verification_results"},
            ],
            required_action="Provide design, route decision, and verification report beside the implementation or an ancestor",
        )
    design_path, design = design_context
    route_path, route = route_context
    _report_path, verification = verification_context
    if document.get("source_design_sha256") != _normalized_file_sha256(design_path):
        raise InputBlocker(
            "implementation source_design_sha256 does not match design",
            stage="VALIDATE",
            evidence=[{"path": "/source_design_sha256"}],
        )
    design_artifact = (design.get("artifacts") or [{}])[0]
    if document.get("source_test_cases_sha256") != design_artifact.get(
        "source_test_cases_sha256"
    ):
        raise InputBlocker(
            "implementation source_test_cases_sha256 does not match design source",
            stage="VALIDATE",
            evidence=[{"path": "/source_test_cases_sha256"}],
        )
    design_cases = {
        case.get("id")
        for case in design.get("test_cases") or []
        if isinstance(case, dict)
    }
    report_results = {
        result.get("result_id"): result
        for result in verification.get("results") or []
        if isinstance(result, dict)
    }
    route_hash = _normalized_file_sha256(route_path)
    for index, case in enumerate(cases):
        case_id = case.get("case_id")
        if case_id not in design_cases:
            raise InputBlocker(
                f"implementation references unknown design case_id: {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/cases/{index}/case_id"}],
            )
        route = case.get("route") or {}
        if route.get("source_decision_sha256") != route_hash:
            raise InputBlocker(
                "implementation route.source_decision_sha256 does not match route decision",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/cases/{index}/route/source_decision_sha256"}],
            )
        for result_id in case.get("verification_results") or []:
            result = report_results.get(result_id)
            if result is None:
                raise InputBlocker(
                    f"implementation references unknown verification result: {result_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": f"/cases/{index}/verification_results"}],
                )
            if result.get("case_id") != case_id or result.get("verdict") != "passed":
                raise InputBlocker(
                    f"implementation result {result_id} is not a passing result for {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": f"/cases/{index}/verification_results"}],
                )
        for file_index, file_record in enumerate(case.get("files") or []):
            if not isinstance(file_record, dict):
                continue
            relative = file_record.get("path")
            candidate = Path(relative) if isinstance(relative, str) else None
            if candidate is None:
                continue
            actual_path = candidate if candidate.is_absolute() else PROJECT_ROOT / candidate
            if actual_path.is_file() and file_record.get("sha256") != _normalized_file_sha256(actual_path):
                raise ContractError(
                    "implementation file hash does not match file content",
                    stage="VALIDATE",
                    evidence=[{"path": f"/cases/{index}/files/{file_index}/sha256"}],
                )


def _validate_repair_business(
    document: dict[str, Any],
    source_path: Path,
    run_path: Path | None,
    allow_draft: bool,
) -> None:
    if run_path is not None and not run_path.is_file():
        raise ContractError(
            "--run path does not exist or is not a workflow-run file",
            stage="VALIDATE",
            evidence=[{"path": str(run_path), "argument": "--run"}],
            required_action="Provide the active workflow-run YAML for repair validation",
        )
    candidate_run_path = run_path or (source_path.parent / "workflow-run.yaml")
    if candidate_run_path.is_file():
        run = load_document(candidate_run_path)
        validate_document(
            "workflow",
            run,
            candidate_run_path,
            allow_draft=allow_draft,
        )
        if document.get("run_id") != run.get("run_id"):
            raise InputBlocker(
                "repair manifest run_id does not match the active workflow run",
                stage="VALIDATE",
                evidence=[
                    {"path": "/run_id"},
                    {
                        "run_path": str(candidate_run_path),
                        "expected_run_id": run.get("run_id"),
                    },
                ],
                required_action="Bind repairs to the active run ID",
            )
    run_errors = {
        error.get("error_id"): error
        for error in (run.get("errors") or [])
        if isinstance(error, dict)
    } if candidate_run_path.is_file() else {}
    repairs = document.get("repairs")
    if not isinstance(repairs, list):
        return
    active_bindings: set[str] = set()
    for index, repair in enumerate(repairs):
        if not isinstance(repair, dict):
            continue
        error_id = repair.get("error_id")
        if not _nonempty_string(error_id):
            raise InputBlocker(
                "repair item is missing error_id",
                stage="VALIDATE",
                evidence=[{"path": f"/repairs/{index}/error_id", "field": "error_id"}],
                required_action="Attach the repair to a concrete stable error ID",
            )
        if error_id in active_bindings:
            raise InputBlocker(
                f"duplicate active repair binding for error_id: {error_id}",
                stage="VALIDATE",
                evidence=[{"path": f"/repairs/{index}/error_id"}],
            )
        active_bindings.add(error_id)
        if candidate_run_path.is_file():
            run_error = run_errors.get(error_id)
            if run_error is None:
                raise InputBlocker(
                    f"repair references unknown run error_id: {error_id}",
                    stage="VALIDATE",
                    evidence=[{"path": f"/repairs/{index}/error_id"}],
                    required_action="Bind repair to an error present in workflow run.errors",
                )
            if run_error.get("disposition") == "resolved":
                raise InputBlocker(
                    f"run error is already resolved: {error_id}",
                    stage="VALIDATE",
                    evidence=[{"path": f"/repairs/{index}/error_id", "resolved": True}],
                    required_action="Do not create a new active repair for a resolved run error",
                )
        retry_count = repair.get("retry_count")
        max_retries = repair.get("max_retries")
        if max_retries != 2:
            raise InputBlocker(
                "repair max_retries must be exactly 2",
                stage="VALIDATE",
                evidence=[{"path": f"/repairs/{index}/max_retries"}],
                required_action="Use the approved retry ceiling of 2",
            )
        if not isinstance(retry_count, int) or retry_count < 0 or retry_count > 2 or retry_count > max_retries:
            raise InputBlocker(
                "repair retry_count must be in [0,2] and not exceed max_retries",
                stage="VALIDATE",
                evidence=[
                    {"path": f"/repairs/{index}/retry_count", "field": "retry_count"},
                    {"path": f"/repairs/{index}/max_retries", "field": "max_retries"},
                ],
                required_action="Reset retry_count or request a new authorized retry budget",
            )
        if repair.get("resolved") is True:
            evidence_path = repair.get("evidence_path")
            if not _nonempty_string(evidence_path) or not _nonempty_string(repair.get("resolved_at")):
                raise InputBlocker(
                    "resolved repair requires evidence_path and resolved_at",
                    stage="VALIDATE",
                    evidence=[{"path": f"/repairs/{index}/evidence_path"}],
                )
            try:
                resolved_path = resolve_contract_artifact(source_path.parent, evidence_path)
            except SecurityViolation as exc:
                raise InputBlocker(
                    "resolved repair evidence_path escapes the run directory",
                    stage="VALIDATE",
                    evidence=[{"path": f"/repairs/{index}/evidence_path", "value": evidence_path}],
                    required_action="Use evidence contained within the workflow run directory",
                ) from exc
            if not resolved_path.is_file():
                raise InputBlocker(
                    "resolved repair evidence_path does not exist in the run directory",
                    stage="VALIDATE",
                    evidence=[{"path": f"/repairs/{index}/evidence_path", "value": str(resolved_path)}],
                )


def _validate_verification_business(document: dict[str, Any]) -> None:
    results = document.get("results")
    if not isinstance(results, list):
        return
    ids = {
        result.get("result_id")
        for result in results
        if isinstance(result, dict)
    }
    if len(ids) != len(results):
        raise ContractError(
            "verification result_id values must be unique",
            stage="VALIDATE",
            evidence=[{"path": "/results"}],
        )


def _validate_payload_business(
    kind: str,
    payload: dict[str, Any],
    source_path: Path,
    run_path: Path | None,
    allow_draft: bool,
) -> dict[str, Any]:
    details: dict[str, Any] = {}
    if kind == "design":
        _validate_design_business(payload)
        _validate_design_source(payload, source_path, allow_draft)
    elif kind == "workflow":
        _validate_workflow(payload)
    elif kind == "workflow-event":
        details = _validate_workflow_event_business(payload)
    elif kind == "implementation":
        _validate_implementation_business(payload, source_path)
    elif kind == "authorization":
        _validate_authorization(payload)
    elif kind == "acceptance-matrix":
        _validate_acceptance_business(payload, source_path, run_path, allow_draft)
    elif kind == "review-evidence":
        _review_context(payload, source_path, run_path, allow_draft)
    elif kind == "repair":
        _validate_repair_business(payload, source_path, run_path, allow_draft)
    elif kind == "verification":
        _validate_verification_business(payload)
    return details


def validate_document(
    kind: str,
    document: dict[str, Any],
    source_path: Path,
    *,
    allow_draft: bool = False,
    run_path: Path | None = None,
) -> dict[str, Any]:
    """Validate a contract and return deterministic validation details."""

    if not isinstance(document, dict):
        raise ContractError(
            "contract document root must be an object",
            stage="VALIDATE",
            evidence=[{"path": "/"}],
        )
    envelope = _envelope_for(kind, document)
    if envelope is not None:
        if envelope not in document:
            raise ContractError(
                f"missing top-level {envelope} envelope",
                stage="VALIDATE",
                evidence=[{"path": f"/{envelope}"}],
            )
        if not isinstance(document.get(envelope), dict):
            raise ContractError(
                f"{envelope} must be an object",
                stage="VALIDATE",
                evidence=[{"path": f"/{envelope}"}],
            )
        payload = deepcopy(document[envelope])
        schema_document = deepcopy(document)
    else:
        payload = deepcopy(document)
        schema_document = document
    version = _detect_version(kind, payload)
    derived_fields: list[str] = []
    if kind in {"strategy", "solution"}:
        payload, derived_fields = derive_legacy_context(payload)
        if envelope is not None:
            schema_document = deepcopy(document)
            schema_document[envelope] = payload
    if kind in {"workflow", "workflow-event"}:
        _validate_artifact_paths(payload, Path(source_path))
    schema_name = _schema_name(kind, version)
    schema_errors = get_schema_repository().errors(schema_name, schema_document)
    deferred_contract_error = (
        _workflow_event_contract_error(payload)
        if kind == "workflow-event"
        else None
    )
    if kind == "adapter" and deferred_contract_error is None:
        deferred_contract_error = _adapter_contract_error(payload)
    if schema_errors:
        evidence = _schema_error_evidence(schema_errors)
        if deferred_contract_error is not None:
            evidence.extend(deferred_contract_error.evidence)
        raise ContractError(
            f"{kind} contract schema validation failed",
            stage="VALIDATE",
            evidence=evidence,
        )
    _ensure_context_invariants(payload, allow_draft)
    if deferred_contract_error is not None:
        raise deferred_contract_error
    if run_path is not None and kind != "repair":
        raise ContractError(
            "--run is only valid with --kind repair",
            stage="VALIDATE",
            evidence=[{"path": "/argv/--run"}],
        )
    business_details = _validate_payload_business(
        kind,
        payload,
        Path(source_path),
        run_path,
        allow_draft,
    )
    warnings = payload.get("warnings")
    warning_list = warnings if isinstance(warnings, list) else []
    context = _context(payload) if any(field in payload for field in CONTEXT_FIELDS) else {
        field: None for field in CONTEXT_FIELDS
    }
    cases = payload.get("test_cases")
    if cases is None:
        cases = payload.get("cases")
    if cases is None:
        cases = payload.get("case_candidates")
    return {
        "kind": kind,
        "input_path": str(Path(source_path).resolve()),
        "input_sha256": sha256_file(Path(source_path)),
        "detected_schema_version": str(version),
        "normalized_schema_version": str(version),
        "document_status": context["document_status"],
        "validation_mode": context["validation_mode"],
        "acceptance_eligible": context["acceptance_eligible"],
        "release_gate_eligible": context["release_gate_eligible"],
        "assumptions": context["assumptions"] if isinstance(context["assumptions"], list) else [],
        "open_items": context["open_items"] if isinstance(context["open_items"], list) else [],
        "context_derivation": {
            "derived_fields": derived_fields,
            "input_immutable": True,
        },
        "valid": True,
        "case_count": len(cases) if isinstance(cases, list) else 0,
        "warning_count": len(warning_list),
        "error_count": 0,
        "warnings": deepcopy(warning_list),
        "errors": [],
        **business_details,
    }
