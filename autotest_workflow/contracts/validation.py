"""JSON Schema and cross-field business validation for handoff contracts."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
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


def _unique_string_set(
    value: Any,
    *,
    pointer: str,
    field: str,
    case_id: str | None = None,
) -> set[str]:
    if not isinstance(value, list):
        raise InputBlocker(
            f"{field} must be an array of identifiers",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": pointer, "field": field}],
            required_action=f"Provide a valid {field} array",
        )
    seen: set[str] = set()
    for index, item in enumerate(value):
        if not _nonempty_string(item):
            raise InputBlocker(
                f"{field} contains an empty identifier",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"{pointer}/{index}", "field": field}],
                required_action=f"Use non-empty {field} values",
            )
        if item in seen:
            raise InputBlocker(
                f"{field} contains a duplicate identifier: {item}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"{pointer}/{index}", "field": field, "value": item}],
                required_action=f"Keep each {field} identifier unique",
            )
        seen.add(item)
    return seen


def _run_agent_identities(run: dict[str, Any]) -> set[str]:
    identities: set[str] = set()
    for agent in run.get("agents") or []:
        if not isinstance(agent, dict):
            continue
        for field in ("role", "agent_id"):
            value = agent.get(field)
            if _nonempty_string(value):
                identities.add(value)
    return identities


def _run_registered_identities(run: dict[str, Any]) -> set[str]:
    identities = _run_agent_identities(run)
    for stage in run.get("stages") or []:
        if not isinstance(stage, dict):
            continue
        actor = stage.get("actor")
        if _nonempty_string(actor):
            identities.add(actor)
    return identities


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
                previous_to: Any = None
                for history_index, transition in enumerate(history):
                    if not isinstance(transition, dict):
                        continue
                    previous = transition.get("from")
                    current = transition.get("to")
                    if previous_to is not None and previous != previous_to:
                        raise InputBlocker(
                            "workflow history is not contiguous",
                            stage="VALIDATE",
                            evidence=[
                                {
                                    "path": f"/stages/{stage_index}/history/{history_index - 1}/to",
                                    "value": previous_to,
                                },
                                {
                                    "path": f"/stages/{stage_index}/history/{history_index}/from",
                                    "value": previous,
                                },
                            ],
                            required_action="Append transitions without dropping intermediate history",
                        )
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
                    previous_to = current
                stage_status = stage.get("status")
                if history and previous_to != stage_status:
                    raise InputBlocker(
                        "workflow history final to does not match stage status",
                        stage="VALIDATE",
                        evidence=[
                            {
                                "path": f"/stages/{stage_index}/history/{len(history) - 1}/to",
                                "value": previous_to,
                            },
                            {
                                "path": f"/stages/{stage_index}/status",
                                "value": stage_status,
                            },
                        ],
                        required_action="Keep the final history transition consistent with stage.status",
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


def _workflow_event_contract_error(
    document: dict[str, Any],
) -> InputBlocker | ContractError | None:
    transition = document.get("transition")
    if not isinstance(transition, dict):
        return None
    previous = transition.get("from")
    current = transition.get("to")
    allowed = VALID_TRANSITIONS.get(str(previous), set())
    if current not in allowed:
        return InputBlocker(
            f"illegal workflow_event transition: {previous} -> {current}",
            stage="VALIDATE",
            evidence=[
                {"path": "/transition/from"},
                {"path": "/transition/to"},
            ],
            required_action="Use an allowed stage transition",
        )
    return None


def _validate_artifact_paths(document: dict[str, Any], source_path: Path) -> None:
    artifacts = document.get("artifacts")
    root = source_path.parent.resolve()
    if isinstance(artifacts, list):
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
    gate_evidence = document.get("gate_evidence")
    if not isinstance(gate_evidence, dict):
        return
    for field in (
        "acceptance_matrix_source_path",
        "acceptance_matrix_run_path",
        "verification_report_path",
        "se_review_evidence_source_path",
        "se_review_evidence_run_path",
        "release_authorization_source_path",
        "release_authorization_run_path",
    ):
        relative = gate_evidence.get(field)
        if not isinstance(relative, str) or not relative.strip():
            continue
        try:
            resolve_contract_artifact(root, relative)
        except SecurityViolation as exc:
            exc.error_type = "security_violation"
            exc.evidence = [
                {
                    "path": f"/gate_evidence/{field}",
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


def _resolve_event_relative(
    root: Path,
    relative: Any,
    pointer: str,
) -> Path:
    try:
        return resolve_contract_artifact(root, relative)
    except SecurityViolation as exc:
        exc.error_type = "security_violation"
        exc.evidence = [
            {
                "path": pointer,
                "value": relative,
                "root": str(Path(root).resolve()),
            }
        ]
        raise


def _find_source_file(
    source_path: Path,
    relative: str,
    pointer: str,
) -> Path | None:
    for root in (source_path.parent, *source_path.parents):
        candidate = _resolve_event_relative(root, relative, pointer)
        if candidate.is_file():
            return candidate
    return None


def _require_file_hash(path: Path, expected: Any, pointer: str) -> None:
    if not path.is_file():
        raise InputBlocker(
            "workflow_event artifact file is missing",
            stage="VALIDATE",
            evidence=[{"path": pointer, "resolved_path": str(path)}],
            required_action="Provide the referenced artifact file",
        )
    actual = sha256_file(path)
    if actual != expected:
        raise InputBlocker(
            "workflow_event artifact hash does not match file content",
            stage="VALIDATE",
            evidence=[
                {
                    "path": pointer,
                    "expected": expected,
                    "actual": actual,
                }
            ],
            required_action="Recompute and record the artifact hash",
        )


def _validate_event_artifacts(
    document: dict[str, Any],
    source_path: Path,
) -> None:
    artifacts = document.get("artifacts")
    if not isinstance(artifacts, list):
        return
    root = source_path.parent
    for index, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict):
            continue
        path_value = artifact.get("path")
        sha_value = artifact.get("sha256")
        if isinstance(path_value, str) and isinstance(sha_value, str):
            active_path = _resolve_event_relative(
                root,
                path_value,
                f"/artifacts/{index}/path",
            )
            _require_file_hash(
                active_path,
                sha_value,
                f"/artifacts/{index}/sha256",
            )
        source_value = artifact.get("source_path")
        source_sha = artifact.get("source_sha256")
        if isinstance(source_value, str) and isinstance(source_sha, str):
            source_file = _find_source_file(
                source_path,
                source_value,
                f"/artifacts/{index}/source_path",
            )
            if source_file is None:
                raise InputBlocker(
                    "workflow_event source artifact file is missing",
                    stage="VALIDATE",
                    evidence=[
                        {
                            "path": f"/artifacts/{index}/source_path",
                            "value": source_value,
                        }
                    ],
                    required_action="Provide the referenced source artifact",
                )
            _require_file_hash(
                source_file,
                source_sha,
                f"/artifacts/{index}/source_sha256",
            )


def _validate_workflow_event_review(document: dict[str, Any]) -> None:
    review = document.get("review")
    if not isinstance(review, dict):
        return
    if review.get("stage") != document.get("stage"):
        raise InputBlocker(
            "workflow_event review scope must bind to the event stage",
            stage="VALIDATE",
            case_id=review.get("review_id"),
            evidence=[
                {"path": "/review/stage"},
                {"path": "/stage"},
            ],
            required_action="Align review.stage with the workflow event stage",
        )
    if not str(review.get("stage", "")).endswith("_REVIEW"):
        raise InputBlocker(
            "workflow_event review can only be recorded at a review stage",
            stage="VALIDATE",
            case_id=review.get("review_id"),
            evidence=[{"path": "/review/stage"}],
            required_action="Record review metadata at DESIGN_REVIEW, ROUTE_REVIEW, IMPLEMENTATION_REVIEW, or TEST_REVIEW",
        )
    if review.get("reviewer") != "SE":
        raise InputBlocker(
            "workflow_event review reviewer must be SE",
            stage="VALIDATE",
            case_id=review.get("review_id"),
            evidence=[{"path": "/review/reviewer"}],
            required_action="Record the responsible SE review identity",
        )
    for field in ("design_sha256", "source_test_cases_sha256"):
        if review.get(field) == "0" * 64:
            raise InputBlocker(
                f"workflow_event review contains an invalid hash: {field}",
                stage="VALIDATE",
                case_id=review.get("review_id"),
                evidence=[{"path": f"/review/{field}"}],
                required_action="Use the actual reviewed artifact hash",
            )
    expected_scope = (
        "draft_validation"
        if document.get("document_status") == "draft"
        else "formal"
    )
    if review.get("scope") != expected_scope:
        raise InputBlocker(
            "workflow_event review scope conflicts with document_status",
            stage="VALIDATE",
            case_id=review.get("review_id"),
            evidence=[
                {"path": "/review/scope"},
                {"path": "/document_status"},
            ],
            required_action="Use formal review for final documents and draft_validation for draft documents",
        )
    status = review.get("status")
    if expected_scope == "formal" and status == "approved_for_draft_validation":
        raise InputBlocker(
            "formal workflow_event cannot use a draft validation approval",
            stage="VALIDATE",
            case_id=review.get("review_id"),
            evidence=[{"path": "/review/status"}],
            required_action="Use a formal review decision",
        )
    if expected_scope == "draft_validation" and status in {
        "approved",
        "approved_with_conditions",
    }:
        raise InputBlocker(
            "draft workflow_event cannot use a formal review decision",
            stage="VALIDATE",
            case_id=review.get("review_id"),
            evidence=[{"path": "/review/status"}],
            required_action="Use approved_for_draft_validation or changes_requested",
        )


def _validate_gate_evidence_values(
    document: dict[str, Any],
    source_path: Path,
) -> None:
    event_type = document.get("event_type")
    evidence = document.get("gate_evidence")
    if event_type not in {"acceptance_gate", "release_gate"} or not isinstance(
        evidence,
        dict,
    ):
        return
    blockers = evidence.get("open_blockers")
    if blockers:
        raise InputBlocker(
            f"{event_type} cannot be granted while blockers remain open",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/open_blockers"}],
            required_action="Resolve all blockers before requesting the gate",
            details={
                "acceptance_eligible": False,
                "release_gate_eligible": False,
            },
        )
    acceptance_fields = {
        "acceptance_matrix_artifact_id",
        "acceptance_matrix_source_path",
        "acceptance_matrix_run_path",
        "acceptance_matrix_source_sha256",
        "acceptance_matrix_run_sha256",
        "verification_report_path",
        "verification_report_sha256",
        "test_review_id",
        "se_review_evidence_artifact_id",
        "se_review_evidence_source_path",
        "se_review_evidence_run_path",
        "se_review_evidence_source_sha256",
        "se_review_evidence_run_sha256",
        "se_review_id",
    }
    release_fields = {
        "release_authorization_artifact_id",
        "release_authorization_source_path",
        "release_authorization_run_path",
        "release_authorization_source_sha256",
        "release_authorization_run_sha256",
        "release_approver",
    }
    required = acceptance_fields | (
        release_fields if event_type == "release_gate" else set()
    )
    missing = sorted(key for key in required if key not in evidence)
    if missing:
        if event_type == "acceptance_gate" and not evidence:
            raise InputBlocker(
                "acceptance_gate requires complete gate evidence",
                stage="VALIDATE",
                evidence=[{"path": "/gate_evidence", "missing": missing}],
                required_action="Attach the acceptance matrix and verification evidence",
                details={
                    "acceptance_eligible": False,
                    "release_gate_eligible": False,
                },
            )
        raise ContractError(
            f"{event_type} gate_evidence is incomplete",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/gate_evidence",
                    "missing": missing,
                }
            ],
            required_action="Provide all required acceptance and release evidence references",
        )
    expected_stage = "TEST_REVIEW" if event_type == "acceptance_gate" else "DELIVERY"
    if document.get("stage") != expected_stage:
        raise InputBlocker(
            f"{event_type} must run at stage {expected_stage}",
            stage="VALIDATE",
            evidence=[{"path": "/stage"}],
            required_action=f"Set stage to {expected_stage}",
        )
    for key in required:
        if not _nonempty_string(evidence.get(key)):
            raise InputBlocker(
                f"{event_type} gate_evidence value is invalid: {key}",
                stage="VALIDATE",
                evidence=[{"path": f"/gate_evidence/{key}"}],
                required_action="Use a non-empty evidence identifier, path, hash, or approver",
                details={
                    "acceptance_eligible": False,
                    "release_gate_eligible": False,
                },
            )
    for key in (
        "acceptance_matrix_source_sha256",
        "acceptance_matrix_run_sha256",
        "verification_report_sha256",
        "se_review_evidence_source_sha256",
        "se_review_evidence_run_sha256",
        "release_authorization_source_sha256",
        "release_authorization_run_sha256",
    ):
        value = evidence.get(key)
        if isinstance(value, str) and value == "0" * 64:
            raise InputBlocker(
                f"{event_type} gate_evidence contains an invalid hash: {key}",
                stage="VALIDATE",
                evidence=[{"path": f"/gate_evidence/{key}"}],
                required_action="Use the actual SHA-256 of the archived evidence",
                details={
                    "acceptance_eligible": False,
                    "release_gate_eligible": False,
                },
            )
    source_path_fields = (
        "acceptance_matrix_source_path",
        "se_review_evidence_source_path",
        "release_authorization_source_path",
    )
    run_path_fields = (
        "acceptance_matrix_run_path",
        "verification_report_path",
        "se_review_evidence_run_path",
        "release_authorization_run_path",
    )
    for key in source_path_fields:
        value = evidence.get(key)
        if isinstance(value, str):
            _resolve_event_relative(
                source_path.parent,
                value,
                f"/gate_evidence/{key}",
            )
    for key in run_path_fields:
        value = evidence.get(key)
        if isinstance(value, str):
            _resolve_event_relative(
                source_path.parent,
                value,
                f"/gate_evidence/{key}",
            )


def _validate_workflow_event_run_binding(
    document: dict[str, Any],
    source_path: Path,
    allow_draft: bool,
) -> tuple[Path, dict[str, Any]] | None:
    context = _load_run_context(source_path, None, required=False)
    if context is None:
        return None
    run_path, run = context
    validate_document("workflow", run, run_path, allow_draft=allow_draft)
    if document.get("run_id") != run.get("run_id"):
        raise InputBlocker(
            "workflow_event run_id does not match workflow-run.yaml",
            stage="VALIDATE",
            evidence=[{"path": "/run_id"}],
            required_action="Use the current run ID",
        )
    for field in ("document_status", "validation_mode"):
        if document.get(field) != run.get(field):
            raise InputBlocker(
                f"workflow_event {field} does not match workflow-run.yaml",
                stage="VALIDATE",
                evidence=[{"path": f"/{field}"}],
                required_action="Align the event with the target run context",
            )
    summary = run.get("summary") if isinstance(run.get("summary"), dict) else {}
    current_stage = summary.get("current_stage")
    if current_stage != document.get("stage"):
        raise InputBlocker(
            "workflow_event stage does not match the current run stage",
            stage="VALIDATE",
            evidence=[
                {"path": "/stage", "value": document.get("stage")},
                {"path": "/summary/current_stage", "value": current_stage},
            ],
            required_action="Record the event against the current workflow stage",
        )
    stages = run.get("stages") if isinstance(run.get("stages"), list) else []
    run_stage = next(
        (
            stage
            for stage in stages
            if isinstance(stage, dict) and stage.get("name") == document.get("stage")
        ),
        None,
    )
    transition = document.get("transition")
    if isinstance(transition, dict) and isinstance(run_stage, dict):
        if transition.get("from") != run_stage.get("status"):
            raise InputBlocker(
                "workflow_event transition.from does not match run stage status",
                stage="VALIDATE",
                evidence=[
                    {"path": "/transition/from"},
                    {
                        "path": f"/stages/{stages.index(run_stage)}/status",
                        "value": run_stage.get("status"),
                    },
                ],
                required_action="Append the event from the current stage status",
            )
    return run_path, run


def _active_run_artifact(
    run: dict[str, Any],
    artifact_id: Any,
    pointer: str,
) -> dict[str, Any]:
    for artifact in run.get("artifacts") or []:
        if (
            isinstance(artifact, dict)
            and artifact.get("artifact_id") == artifact_id
            and artifact.get("status") == "active"
        ):
            return artifact
    raise InputBlocker(
        f"workflow_event references an unknown or inactive artifact: {artifact_id}",
        stage="VALIDATE",
        evidence=[{"path": pointer, "artifact_id": artifact_id}],
        required_action="Reference the current active run artifact",
    )


def _require_artifact_field(
    artifact: dict[str, Any],
    evidence: dict[str, Any],
    artifact_field: str,
    evidence_field: str,
) -> None:
    if artifact.get(artifact_field) != evidence.get(evidence_field):
        raise InputBlocker(
            f"workflow_event gate evidence does not match run artifact field: {artifact_field}",
            stage="VALIDATE",
            evidence=[
                {"path": f"/gate_evidence/{evidence_field}"},
                {
                    "artifact_field": artifact_field,
                    "expected": artifact.get(artifact_field),
                    "actual": evidence.get(evidence_field),
                },
            ],
            required_action="Bind gate evidence to the active run artifact",
        )


def _load_active_review_evidence(
    run: dict[str, Any],
    run_root: Path,
    review_id: str,
    *,
    allow_draft: bool,
    pointer: str,
    case_id: str | None = None,
) -> tuple[dict[str, Any], Path, dict[str, Any]]:
    candidates: list[tuple[dict[str, Any], Path, dict[str, Any]]] = []
    review_types = {
        "review_evidence",
        "se_review_evidence",
        "review_evidence_1_0",
    }
    for index, artifact in enumerate(run.get("artifacts") or []):
        if not isinstance(artifact, dict) or artifact.get("status") != "active":
            continue
        artifact_id = artifact.get("artifact_id")
        artifact_type = str(artifact.get("type") or "").lower().replace("-", "_")
        is_review_artifact = (
            artifact_id == review_id
            or artifact_id == "ART-SE-REVIEW-EVIDENCE"
            or str(artifact_id or "").startswith("ART-SE-REVIEW")
            or artifact_type in review_types
            or (
                "review" in artifact_type
                and ("se" in artifact_type or "evidence" in artifact_type)
            )
        )
        if not is_review_artifact:
            continue
        relative = artifact.get("path")
        if not _nonempty_string(relative):
            continue
        path = _resolve_event_relative(
            run_root,
            relative,
            f"/artifacts/{index}/path",
        )
        _require_file_hash(
            path,
            artifact.get("sha256"),
            f"/artifacts/{index}/sha256",
        )
        candidate = load_document(path)
        if candidate.get("review_id") != review_id:
            continue
        expected_source = f"docs/reviews/se-review-evidence-{review_id}.json"
        expected_run = f"evidence/reviews/{review_id}.json"
        if (
            artifact.get("source_path") != expected_source
            or artifact.get("path") != expected_run
        ):
            raise InputBlocker(
                f"review evidence uses a non-contract run path: {review_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[
                    {
                        "path": pointer,
                        "review_id": review_id,
                        "expected_source_path": expected_source,
                        "expected_run_path": expected_run,
                    }
                ],
                required_action="Use the fixed review evidence source and run archive paths",
            )
        validate_document(
            "review-evidence",
            candidate,
            path,
            allow_draft=allow_draft,
        )
        candidates.append((artifact, path, candidate))
    if not candidates:
        raise InputBlocker(
            f"review evidence is not an active same-run artifact: {review_id}",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": pointer, "review_id": review_id}],
            required_action="Register the approved SE review as an active run artifact",
        )
    if len(candidates) > 1:
        raise InputBlocker(
            f"review evidence resolves to multiple active artifacts: {review_id}",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": pointer, "review_id": review_id, "count": len(candidates)}],
            required_action="Keep one active artifact for each review_id",
        )
    return candidates[0]


def _validate_acceptance_report_binding(
    matrix: dict[str, Any],
    verification: dict[str, Any],
    design: dict[str, Any],
    run: dict[str, Any],
) -> None:
    if verification.get("open_items"):
        raise InputBlocker(
            "verification report still contains open items",
            stage="VALIDATE",
            evidence=[{"path": "/open_items", "artifact": "verification_report"}],
            required_action="Resolve verification open items before the formal gate",
        )
    design_cases = {
        case.get("id"): case
        for case in design.get("test_cases") or []
        if isinstance(case, dict)
    }
    results = {
        result.get("result_id"): result
        for result in verification.get("results") or []
        if isinstance(result, dict)
    }
    level_rank = {"L0": 0, "L1": 1, "L2": 2, "L3": 3}
    source_revision = (run.get("source_control") or {}).get("revision")
    for scope_index, scope in enumerate(matrix.get("case_scopes") or []):
        if not isinstance(scope, dict) or scope.get("acceptance_mode") != "automated":
            continue
        case_id = scope.get("case_id")
        design_case = design_cases.get(case_id)
        if not isinstance(design_case, dict):
            raise InputBlocker(
                f"acceptance scope references an unknown design case: {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{scope_index}/case_id"}],
                required_action="Use the exact design case set",
            )
        required_level = design_case.get("required_verification_level", "L0")
        for evidence_index, result_id in enumerate(scope.get("evidence_ids") or []):
            result = results.get(result_id)
            pointer = f"/case_scopes/{scope_index}/evidence_ids/{evidence_index}"
            if result is None:
                raise InputBlocker(
                    f"acceptance evidence {result_id} is absent from the gate verification report",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": pointer, "field": "evidence"}],
                    required_action="Reference only results from the registered verification report",
                )
            if result.get("case_id") != case_id or result.get("verdict") != "passed":
                raise InputBlocker(
                    f"acceptance evidence {result_id} is not a passing result for {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": pointer, "field": "evidence"}],
                    required_action="Use a passed result bound to the same case",
                )
            if level_rank.get(result.get("level", "L0"), -1) < level_rank.get(
                required_level,
                -1,
            ):
                raise InputBlocker(
                    f"acceptance evidence {result_id} has insufficient level for {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": pointer, "field": "evidence"}],
                    required_action="Use evidence at or above the required verification level",
                )
            if source_revision is not None and result.get("source_revision") != source_revision:
                raise InputBlocker(
                    f"acceptance evidence {result_id} has a stale source revision",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": pointer, "field": "evidence", "source_revision": source_revision}],
                    required_action="Use verification results from the current run revision",
                )


def _validate_active_acceptance_registry(
    document: dict[str, Any],
    source_path: Path,
    run: dict[str, Any],
) -> None:
    active_matrices = [
        artifact
        for artifact in run.get("artifacts") or []
        if isinstance(artifact, dict)
        and artifact.get("status") == "active"
        and (
            artifact.get("artifact_id") == "ART-ACCEPTANCE-MATRIX"
            or str(artifact.get("type") or "").lower().replace("-", "_")
            == "acceptance_matrix"
        )
    ]
    if len(active_matrices) != 1:
        raise InputBlocker(
            "acceptance matrix must resolve to exactly one active run artifact",
            stage="VALIDATE",
            evidence=[{"path": "/run/artifacts", "artifact_id": "ART-ACCEPTANCE-MATRIX"}],
            required_action="Register exactly one active acceptance matrix artifact",
        )
    artifact = active_matrices[0]
    expected_source = f"docs/testing/acceptance-matrix-{run.get('run_id')}.json"
    if (
        artifact.get("source_path") != expected_source
        or artifact.get("path") != "evidence/acceptance-matrix.json"
    ):
        raise InputBlocker(
            "acceptance matrix uses a non-contract run path",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/run/artifacts",
                    "artifact_id": artifact.get("artifact_id"),
                    "expected_source_path": expected_source,
                    "expected_run_path": "evidence/acceptance-matrix.json",
                }
            ],
            required_action="Use the fixed acceptance matrix source and run archive paths",
        )
    actual_hashes = {
        semantic_sha256(document),
        semantic_sha256(normalize_semantic_value(document)),
        sha256_file(source_path),
    }
    semantic_hash = artifact.get("semantic_sha256")
    if _nonempty_string(semantic_hash):
        if semantic_hash not in actual_hashes:
            raise InputBlocker(
                "acceptance matrix does not match the active artifact semantics",
                stage="VALIDATE",
                evidence=[
                    {
                        "path": "/run/artifacts/semantic_sha256",
                        "artifact_id": artifact.get("artifact_id"),
                    }
                ],
                required_action="Re-register the current acceptance matrix",
            )
    else:
        artifact_hashes = {
            value
            for field in ("source_sha256", "sha256")
            if _nonempty_string((value := artifact.get(field)))
        }
        if not artifact_hashes.intersection(actual_hashes):
            raise InputBlocker(
                "acceptance matrix does not match the active run artifact",
                stage="VALIDATE",
                evidence=[
                    {
                        "path": "/run/artifacts/sha256",
                        "artifact_id": artifact.get("artifact_id"),
                    }
                ],
                required_action="Re-register the current acceptance matrix",
            )
    source_test_hash = artifact.get("source_test_cases_sha256")
    if _nonempty_string(source_test_hash) and source_test_hash != document.get(
        "source_test_cases_sha256"
    ):
        raise InputBlocker(
            "acceptance matrix source_test_cases_sha256 conflicts with the active artifact",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/source_test_cases_sha256",
                    "artifact_id": artifact.get("artifact_id"),
                }
            ],
            required_action="Recreate the matrix from the active design/test source",
        )


def _validate_active_verification_registry(
    run: dict[str, Any],
    verification_path: Path,
    verification: dict[str, Any],
) -> None:
    active_reports = [
        artifact
        for artifact in run.get("artifacts") or []
        if isinstance(artifact, dict)
        and artifact.get("status") == "active"
        and (
            artifact.get("artifact_id") == "ART-VERIFICATION-REPORT"
            or "verification"
            in str(artifact.get("type") or "").lower().replace("-", "_")
        )
    ]
    if not active_reports:
        return
    if len(active_reports) != 1:
        raise InputBlocker(
            "verification report must resolve to exactly one active run artifact",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/run/artifacts",
                    "artifact_id": "ART-VERIFICATION-REPORT",
                }
            ],
            required_action="Keep one active verification report artifact",
        )
    artifact = active_reports[0]
    actual_hashes = {
        sha256_file(verification_path),
        semantic_sha256(verification),
        semantic_sha256(normalize_semantic_value(verification)),
    }
    artifact_hashes = {
        value
        for field in ("source_sha256", "sha256", "semantic_sha256")
        if _nonempty_string((value := artifact.get(field)))
    }
    if not artifact_hashes.intersection(actual_hashes):
        raise InputBlocker(
            "verification report does not match the active run artifact",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/run/artifacts/sha256",
                    "artifact_id": artifact.get("artifact_id"),
                }
            ],
            required_action="Re-register the current verification report",
        )


def _validate_gate_evidence_run_closure(
    document: dict[str, Any],
    source_path: Path,
    run_path: Path,
    run: dict[str, Any],
    allow_draft: bool,
) -> None:
    evidence = document.get("gate_evidence")
    if not isinstance(evidence, dict):
        return
    run_root = run_path.parent
    if (
        run.get("document_status") != "final"
        or run.get("validation_mode") != "formal"
    ):
        raise InputBlocker(
            "formal gates require a final/formal workflow run",
            stage="VALIDATE",
            evidence=[
                {"path": "/document_status"},
                {"path": "/validation_mode"},
            ],
            required_action="Use a final/formal run for acceptance or release gates",
        )
    run_id = run.get("run_id")
    expected_paths = {
        "acceptance_matrix_source_path": f"docs/testing/acceptance-matrix-{run_id}.json",
        "acceptance_matrix_run_path": "evidence/acceptance-matrix.json",
        "se_review_evidence_source_path": (
            f"docs/reviews/se-review-evidence-{evidence.get('se_review_id')}.json"
        ),
        "se_review_evidence_run_path": (
            f"evidence/reviews/{evidence.get('se_review_id')}.json"
        ),
    }
    if document.get("event_type") == "release_gate":
        expected_paths.update(
            {
                "release_authorization_source_path": (
                    f"docs/reviews/release-authorization-{run_id}.json"
                ),
                "release_authorization_run_path": "evidence/reviews/release-authorization.json",
            }
        )
    for field, expected in expected_paths.items():
        if evidence.get(field) != expected:
            raise InputBlocker(
                f"gate evidence path does not match the formal contract: {field}",
                stage="VALIDATE",
                evidence=[{"path": f"/gate_evidence/{field}", "expected": expected}],
                required_action="Use the fixed evidence source and run archive path",
            )

    acceptance = _active_run_artifact(
        run,
        evidence.get("acceptance_matrix_artifact_id"),
        "/gate_evidence/acceptance_matrix_artifact_id",
    )
    for artifact_field, evidence_field in (
        ("source_path", "acceptance_matrix_source_path"),
        ("path", "acceptance_matrix_run_path"),
        ("source_sha256", "acceptance_matrix_source_sha256"),
        ("sha256", "acceptance_matrix_run_sha256"),
    ):
        _require_artifact_field(acceptance, evidence, artifact_field, evidence_field)
    acceptance_source = _find_source_file(
        source_path,
        evidence["acceptance_matrix_source_path"],
        "/gate_evidence/acceptance_matrix_source_path",
    )
    if acceptance_source is None:
        raise InputBlocker(
            "acceptance matrix source evidence is missing",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/acceptance_matrix_source_path"}],
            required_action="Archive the acceptance matrix source before the gate",
        )
    _require_file_hash(
        acceptance_source,
        evidence["acceptance_matrix_source_sha256"],
        "/gate_evidence/acceptance_matrix_source_sha256",
    )
    acceptance_archive = _resolve_event_relative(
        run_root,
        evidence["acceptance_matrix_run_path"],
        "/gate_evidence/acceptance_matrix_run_path",
    )
    _require_file_hash(
        acceptance_archive,
        evidence["acceptance_matrix_run_sha256"],
        "/gate_evidence/acceptance_matrix_run_sha256",
    )
    acceptance_document = load_document(acceptance_archive)
    validate_document(
        "acceptance-matrix",
        acceptance_document,
        acceptance_archive,
        allow_draft=False,
    )

    verification_path = _resolve_event_relative(
        run_root,
        evidence["verification_report_path"],
        "/gate_evidence/verification_report_path",
    )
    _require_file_hash(
        verification_path,
        evidence["verification_report_sha256"],
        "/gate_evidence/verification_report_sha256",
    )
    verification_artifact_id = evidence.get("verification_report_artifact_id")
    if _nonempty_string(verification_artifact_id):
        verification_artifact = _active_run_artifact(
            run,
            verification_artifact_id,
            "/gate_evidence/verification_report_artifact_id",
        )
        _require_artifact_field(
            verification_artifact,
            evidence,
            "path",
            "verification_report_path",
        )
        _require_artifact_field(
            verification_artifact,
            evidence,
            "sha256",
            "verification_report_sha256",
        )
    else:
        verification_artifacts = [
            artifact
            for artifact in run.get("artifacts") or []
            if isinstance(artifact, dict)
            and artifact.get("status") == "active"
            and artifact.get("path") == evidence["verification_report_path"]
            and artifact.get("sha256") == evidence["verification_report_sha256"]
        ]
        if len(verification_artifacts) != 1:
            raise InputBlocker(
                "verification report must resolve to exactly one active run artifact",
                stage="VALIDATE",
                evidence=[{"path": "/gate_evidence/verification_report_path"}],
                required_action="Register exactly one active verification report artifact",
            )
        verification_artifact = verification_artifacts[0]
    if (
        verification_artifact.get("path") != evidence["verification_report_path"]
        or verification_artifact.get("sha256") != evidence["verification_report_sha256"]
    ):
        raise InputBlocker(
            "verification report is not registered as an active run artifact",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/verification_report_path"}],
            required_action="Register the active verification report artifact",
        )
    verification_type = str(verification_artifact.get("type") or "").lower().replace(
        "-",
        "_",
    )
    if "verification" not in verification_type:
        raise InputBlocker(
            "gate evidence is not registered as a verification report artifact",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/verification_report_path", "field": "type"}],
            required_action="Use an active verification report artifact",
        )
    verification_document = load_document(verification_path)
    validate_document(
        "verification",
        verification_document,
        verification_path,
        allow_draft=False,
    )
    design_context = _find_named_document(
        acceptance_archive,
        ("valid-design.yaml", "design.yaml", "design-interface.yaml"),
    )
    if design_context is None:
        raise InputBlocker(
            "formal acceptance gate requires the design source",
            stage="VALIDATE",
            evidence=[{"path": "/source_design_sha256"}],
            required_action="Provide the design context beside the run",
        )
    design_path, design = design_context
    if acceptance_document.get("source_design_sha256") != _normalized_file_sha256(
        design_path
    ):
        raise InputBlocker(
            "acceptance source_design_sha256 does not match design",
            stage="VALIDATE",
            evidence=[{"path": "/source_design_sha256"}],
            required_action="Recreate the matrix from the active design",
        )
    _validate_acceptance_report_binding(
        acceptance_document,
        verification_document,
        design,
        run,
    )

    reviews = run.get("reviews") if isinstance(run.get("reviews"), list) else []
    test_reviews = [
        review
        for review in reviews
        if isinstance(review, dict)
        and review.get("review_id") == evidence.get("test_review_id")
    ]
    if not test_reviews:
        raise InputBlocker(
            "test_review_id does not resolve in the workflow run",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/test_review_id"}],
            required_action="Resolve the current approved TEST_REVIEW",
        )
    if len(test_reviews) != 1 or test_reviews[0].get("stage") != "TEST_REVIEW":
        raise InputBlocker(
            "test_review_id must resolve to exactly one TEST_REVIEW record",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/test_review_id"}],
            required_action="Use the current TEST_REVIEW record",
        )
    test_decisions = [
        value
        for field in ("status", "decision")
        if (value := test_reviews[0].get(field)) is not None
    ]
    if not test_decisions or any(value != "approved" for value in test_decisions):
        raise InputBlocker(
            "TEST_REVIEW is not approved",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/test_review_id"}],
            required_action="Complete TEST_REVIEW with an approved decision",
        )

    se_artifact = _active_run_artifact(
        run,
        evidence.get("se_review_evidence_artifact_id"),
        "/gate_evidence/se_review_evidence_artifact_id",
    )
    for artifact_field, evidence_field in (
        ("source_path", "se_review_evidence_source_path"),
        ("path", "se_review_evidence_run_path"),
        ("source_sha256", "se_review_evidence_source_sha256"),
        ("sha256", "se_review_evidence_run_sha256"),
    ):
        _require_artifact_field(se_artifact, evidence, artifact_field, evidence_field)
    se_review_path = _resolve_event_relative(
        run_root,
        evidence["se_review_evidence_run_path"],
        "/gate_evidence/se_review_evidence_run_path",
    )
    _require_file_hash(
        se_review_path,
        evidence["se_review_evidence_run_sha256"],
        "/gate_evidence/se_review_evidence_run_sha256",
    )
    se_review = load_document(se_review_path)
    validate_document(
        "review-evidence",
        se_review,
        se_review_path,
        allow_draft=allow_draft,
    )
    if se_review.get("review_id") != evidence.get("se_review_id"):
        raise InputBlocker(
            "se_review_id does not match review evidence",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/se_review_id"}],
            required_action="Reference the reviewed SE evidence ID",
        )
    se_review_source = _find_source_file(
        source_path,
        evidence["se_review_evidence_source_path"],
        "/gate_evidence/se_review_evidence_source_path",
    )
    if se_review_source is None:
        raise InputBlocker(
            "SE review evidence source is missing",
            stage="VALIDATE",
            evidence=[{"path": "/gate_evidence/se_review_evidence_source_path"}],
            required_action="Archive the SE review source before the gate",
        )
    _require_file_hash(
        se_review_source,
        evidence["se_review_evidence_source_sha256"],
        "/gate_evidence/se_review_evidence_source_sha256",
    )
    if se_review.get("decision") != "approved":
        raise InputBlocker(
            "formal gate requires approved SE review evidence",
            stage="VALIDATE",
            evidence=[{"path": "/decision", "artifact": "se_review_evidence"}],
            required_action="Obtain an approved SE review decision",
        )
    if se_review.get("open_blockers"):
        raise InputBlocker(
            "approved SE review evidence still has open blockers",
            stage="VALIDATE",
            evidence=[{"path": "/open_blockers", "artifact": "se_review_evidence"}],
            required_action="Resolve all SE review blockers",
        )
    if not any(
        isinstance(reviewed_artifact, dict)
        and reviewed_artifact.get("artifact_id") == acceptance.get("artifact_id")
        and reviewed_artifact.get("sha256") == acceptance.get("sha256")
        for reviewed_artifact in se_review.get("reviewed_artifacts") or []
    ):
        raise InputBlocker(
            "SE review evidence does not bind the active acceptance matrix",
            stage="VALIDATE",
            evidence=[{"path": "/reviewed_artifacts", "artifact": "acceptance_matrix"}],
            required_action="Review the current active acceptance matrix hash",
        )

    open_errors = [
        error
        for error in run.get("errors") or []
        if isinstance(error, dict) and error.get("disposition") == "open"
    ]
    if run.get("open_items") or open_errors:
        raise InputBlocker(
            "workflow run still has open blockers",
            stage="VALIDATE",
            evidence=[{"path": "/open_items"}],
            required_action="Resolve all run blockers before requesting a formal gate",
        )

    if document.get("event_type") == "release_gate":
        release = _active_run_artifact(
            run,
            evidence.get("release_authorization_artifact_id"),
            "/gate_evidence/release_authorization_artifact_id",
        )
        for artifact_field, evidence_field in (
            ("source_path", "release_authorization_source_path"),
            ("path", "release_authorization_run_path"),
            ("source_sha256", "release_authorization_source_sha256"),
            ("sha256", "release_authorization_run_sha256"),
        ):
            _require_artifact_field(release, evidence, artifact_field, evidence_field)
        release_path = _resolve_event_relative(
            run_root,
            evidence["release_authorization_run_path"],
            "/gate_evidence/release_authorization_run_path",
        )
        _require_file_hash(
            release_path,
            evidence["release_authorization_run_sha256"],
            "/gate_evidence/release_authorization_run_sha256",
        )
        release_source = _find_source_file(
            source_path,
            evidence["release_authorization_source_path"],
            "/gate_evidence/release_authorization_source_path",
        )
        if release_source is None:
            raise InputBlocker(
                "release authorization source evidence is missing",
                stage="VALIDATE",
                evidence=[{"path": "/gate_evidence/release_authorization_source_path"}],
                required_action="Archive the release authorization source",
            )
        _require_file_hash(
            release_source,
            evidence["release_authorization_source_sha256"],
            "/gate_evidence/release_authorization_source_sha256",
        )
        if release.get("artifact_id") != "ART-RELEASE-AUTHORIZATION":
            raise InputBlocker(
                "release gate requires ART-RELEASE-AUTHORIZATION",
                stage="VALIDATE",
                evidence=[{"path": "/gate_evidence/release_authorization_artifact_id"}],
                required_action="Register the independent release authorization artifact",
            )
        authorization = load_document(release_path)
        validate_document(
            "authorization",
            authorization,
            release_path,
            allow_draft=False,
        )
        if authorization.get("action") != "release_gate":
            raise InputBlocker(
                "release authorization action must be release_gate",
                stage="VALIDATE",
                evidence=[{"path": "/action", "artifact": "release_authorization"}],
                required_action="Use a release_gate authorization",
            )
        expected_target = f"run://{run.get('run_id')}"
        if authorization.get("targets") != [expected_target]:
            raise InputBlocker(
                "release authorization must target the current run",
                stage="VALIDATE",
                evidence=[{"path": "/targets", "artifact": "release_authorization"}],
                required_action="Bind the authorization to this workflow run",
            )
        authorization_scope = authorization.get("scope")
        recorded_approver = (
            authorization_scope.get("release_approver")
            if isinstance(authorization_scope, dict)
            else None
        )
        if not _nonempty_string(recorded_approver):
            raise InputBlocker(
                "release authorization must name a release approver",
                stage="VALIDATE",
                evidence=[{"path": "/scope/release_approver"}],
                required_action="Provide scope.release_approver",
            )
        if recorded_approver != evidence.get("release_approver"):
            raise InputBlocker(
                "release_approver does not match release authorization",
                stage="VALIDATE",
                evidence=[{"path": "/gate_evidence/release_approver"}],
                required_action="Use the approver named by the authorization",
            )
        if authorization.get("reference") != evidence.get(
            "release_authorization_source_path"
        ):
            raise InputBlocker(
                "release authorization reference does not match its source path",
                stage="VALIDATE",
                evidence=[{"path": "/reference", "artifact": "release_authorization"}],
                required_action="Keep the authorization reference aligned with the source path",
            )


def _validate_workflow_event_business(
    document: dict[str, Any],
    source_path: Path,
    allow_draft: bool,
) -> dict[str, Any]:
    eligibility = document.get("eligibility_request")
    event_type = document.get("event_type")
    if event_type == "stage_transition" and isinstance(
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
    _validate_workflow_event_review(document)
    _validate_gate_evidence_values(document, source_path)
    _validate_event_artifacts(document, source_path)
    run_context = _validate_workflow_event_run_binding(
        document,
        source_path,
        allow_draft,
    )
    if event_type in {"acceptance_gate", "release_gate"} and run_context is None:
        raise InputBlocker(
            f"{event_type} requires an explicit workflow run context",
            stage="VALIDATE",
            evidence=[{"path": "/run_id"}],
            required_action="Place the event under the target run or validate it with the run bundle",
            details={
                "acceptance_eligible": False,
                "release_gate_eligible": False,
            },
        )
    if run_context is not None and event_type in {"acceptance_gate", "release_gate"}:
        run_path, run = run_context
        _validate_gate_evidence_run_closure(
            document,
            source_path,
            run_path,
            run,
            allow_draft,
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
    current_id = document.get("review_id")
    current_canonical = source_path.resolve(strict=False)
    candidate_paths: set[Path] = {current_canonical}
    reviews_dir = source_path.parent
    if reviews_dir.is_dir():
        for pattern in ("se-review-evidence-*.json", "SE-REVIEW-*.json"):
            for path in reviews_dir.glob(pattern):
                candidate_paths.add(path.resolve(strict=False))

    review_documents: list[tuple[str, Path, dict[str, Any], datetime]] = []
    candidate_by_id: dict[str, dict[str, Any]] = {}
    seen_review_ids: dict[str, Path] = {}
    for path in sorted(candidate_paths):
        if path == current_canonical:
            candidate = document
        else:
            try:
                candidate = load_document(path)
            except ContractError:
                continue
        review_id = candidate.get("review_id")
        if not _nonempty_string(review_id):
            if path != current_canonical:
                continue
            raise InputBlocker(
                "review evidence is missing a usable review_id",
                stage="VALIDATE",
                evidence=[{"path": "/review_id", "file": str(path)}],
                required_action="Provide a unique review_id",
            )
        prior_path = seen_review_ids.get(review_id)
        if prior_path is not None and prior_path != path:
            raise InputBlocker(
                f"duplicate review_id in review chain: {review_id}",
                stage="VALIDATE",
                case_id=review_id,
                evidence=[
                    {"path": "/review_id", "first": str(prior_path), "duplicate": str(path)}
                ],
                required_action="Keep one source of truth for each review_id",
            )
        seen_review_ids[review_id] = path
        candidate_by_id[review_id] = candidate
        if candidate.get("run_id") != document.get("run_id"):
            continue
        created_at = _parse_timestamp(
            candidate.get("created_at"),
            path="/created_at",
        )
        review_documents.append((review_id, path, candidate, created_at))

    review_documents.sort(key=lambda item: (item[3], item[0], str(item[1])))
    current_index = next(
        (
            index
            for index, item in enumerate(review_documents)
            if item[0] == current_id
        ),
        None,
    )
    if current_index is None:
        raise InputBlocker(
            "current review evidence is missing from the same-run review chain",
            stage="VALIDATE",
            case_id=current_id,
            evidence=[{"path": "/review_id"}],
            required_action="Reload the review evidence and retry",
        )
    same_run_by_id = {
        review_id: candidate
        for review_id, _path, candidate, _created_at in review_documents
    }
    index_by_id = {
        item[0]: index
        for index, item in enumerate(review_documents)
        if index <= current_index
    }
    for index in range(current_index + 1):
        review_id, _path, candidate, _created_at = review_documents[index]
        previous_id = candidate.get("previous_review_id")
        if previous_id is None:
            continue
        foreign = candidate_by_id.get(previous_id)
        if foreign is not None and foreign.get("run_id") != candidate.get("run_id"):
            raise InputBlocker(
                "previous_review_id belongs to a different run",
                stage="VALIDATE",
                case_id=review_id,
                evidence=[{"path": "/previous_review_id"}],
                required_action="Use review evidence from the same run",
            )
        chain_id: str | None = review_id
        seen_chain_ids: set[str] = set()
        while chain_id is not None and chain_id in same_run_by_id:
            if chain_id in seen_chain_ids:
                raise InputBlocker(
                    "previous_review_id chain contains a cycle",
                    stage="VALIDATE",
                    case_id=review_id,
                    evidence=[
                        {
                            "path": "/previous_review_id",
                            "cycle": sorted(seen_chain_ids),
                        }
                    ],
                    required_action="Repair the review append chain",
                )
            seen_chain_ids.add(chain_id)
            chain_id = same_run_by_id[chain_id].get("previous_review_id")

    for index in range(current_index + 1):
        review_id, _path, candidate, _created_at = review_documents[index]
        previous_id = candidate.get("previous_review_id")
        expected_previous = (
            None if index == 0 else review_documents[index - 1][0]
        )
        if previous_id != expected_previous:
            raise InputBlocker(
                "previous_review_id must reference the immediately preceding review",
                stage="VALIDATE",
                case_id=review_id,
                evidence=[
                    {
                        "path": "/previous_review_id",
                        "expected": expected_previous,
                        "actual": previous_id,
                    }
                ],
                required_action="Append reviews in order and reference the immediately preceding review_id",
            )

    chain_index = current_index
    while True:
        review_id, _path, candidate, _created_at = review_documents[chain_index]
        previous_id = candidate.get("previous_review_id")
        if previous_id is None:
            break
        next_index = index_by_id.get(previous_id)
        if next_index is None:
            raise InputBlocker(
                "previous_review_id does not resolve to an existing same-run review",
                stage="VALIDATE",
                case_id=review_id,
                evidence=[{"path": "/previous_review_id"}],
                required_action="Reference the immediately preceding review evidence",
            )
        chain_index = next_index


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
    scope_index_by_id: dict[str, int] = {}
    for index, scope in enumerate(scopes):
        if not isinstance(scope, dict):
            raise InputBlocker(
                "acceptance case scope must be an object",
                stage="VALIDATE",
                evidence=[{"path": f"/case_scopes/{index}"}],
                required_action="Provide a complete case scope",
            )
        case_id = scope.get("case_id")
        if case_id in scope_by_id:
            raise InputBlocker(
                f"duplicate acceptance case_id: {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{index}/case_id"}],
            )
        scope_by_id[case_id] = scope
        scope_index_by_id[case_id] = index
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
        if not _nonempty_string(scope.get("reason")):
            raise InputBlocker(
                f"acceptance scope {case_id} requires a non-empty reason",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{index}/reason"}],
                required_action="Explain the acceptance mode decision",
            )
        if not _nonempty_string(scope.get("owner")):
            raise InputBlocker(
                f"acceptance scope {case_id} requires a non-empty owner",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{index}/owner"}],
                required_action="Name a registered run agent or role",
            )
        exclusion_review_id = scope.get("exclusion_review_id")
        if scope.get("acceptance_mode") != "accepted_exclusion" and (
            exclusion_review_id is not None
        ):
            raise InputBlocker(
                f"acceptance scope {case_id} may not claim an exclusion review",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{index}/exclusion_review_id"}],
                required_action="Keep exclusion_review_id null for automated and manual scopes",
            )
        if scope.get("acceptance_mode") == "accepted_exclusion":
            if not _nonempty_string(exclusion_review_id):
                raise InputBlocker(
                    "accepted_exclusion requires an exclusion_review_id",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": f"/case_scopes/{index}/exclusion_review_id"}],
                )
            if scope.get("evidence_ids") != []:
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

    if document.get("open_blockers"):
        raise InputBlocker(
            "formal acceptance matrix cannot retain open blockers",
            stage="VALIDATE",
            evidence=[{"path": "/open_blockers"}],
            required_action="Resolve all acceptance blockers before the formal gate",
        )
    if document.get("uncovered_acceptance_items"):
        raise InputBlocker(
            "formal acceptance matrix cannot retain uncovered acceptance items",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/uncovered_acceptance_items",
                    "field": "exclusion",
                }
            ],
            required_action="Close every automated item or provide a valid SE exclusion",
        )

    raw_items = document.get("items") or []
    if not isinstance(raw_items, list):
        raise InputBlocker(
            "acceptance items must be an array",
            stage="VALIDATE",
            evidence=[{"path": "/items"}],
            required_action="Provide an explicit automated item set",
        )
    items: list[dict[str, Any]] = []
    item_case_sets: dict[str, set[str]] = {}
    acceptance_ids: set[str] = set()
    for index, item in enumerate(raw_items):
        if not isinstance(item, dict):
            raise InputBlocker(
                "acceptance item must be an object",
                stage="VALIDATE",
                evidence=[{"path": f"/items/{index}"}],
                required_action="Provide a complete acceptance item",
            )
        acceptance_id = item.get("acceptance_id")
        if not _nonempty_string(acceptance_id):
            raise InputBlocker(
                "acceptance item requires a non-empty acceptance_id",
                stage="VALIDATE",
                evidence=[{"path": f"/items/{index}/acceptance_id"}],
                required_action="Assign a unique acceptance_id",
            )
        if acceptance_id in acceptance_ids:
            raise InputBlocker(
                f"duplicate acceptance_id: {acceptance_id}",
                stage="VALIDATE",
                evidence=[{"path": f"/items/{index}/acceptance_id"}],
                required_action="Keep acceptance IDs globally unique",
            )
        acceptance_ids.add(acceptance_id)
        case_ids = _unique_string_set(
            item.get("test_case_ids"),
            pointer=f"/items/{index}/test_case_ids",
            field="test_case_ids",
        )
        if not case_ids:
            raise InputBlocker(
                "acceptance item requires at least one automated case",
                stage="VALIDATE",
                evidence=[{"path": f"/items/{index}/test_case_ids"}],
                required_action="Bind the item to automated cases",
            )
        if item.get("status") != "covered":
            raise InputBlocker(
                f"acceptance item {acceptance_id} is not covered",
                stage="VALIDATE",
                evidence=[{"path": f"/items/{index}/status"}],
                required_action="Close the item or record an open blocker",
            )
        item_case_sets[acceptance_id] = case_ids
        items.append(item)

    automated_ids = {
        case_id
        for case_id, scope in scope_by_id.items()
        if scope.get("acceptance_mode") == "automated"
    }
    item_case_ids = {
        case_id
        for case_ids in item_case_sets.values()
        for case_id in case_ids
    }
    if item_case_ids != automated_ids:
        raise InputBlocker(
            "acceptance items do not exactly cover automated case scopes",
            stage="VALIDATE",
            evidence=[{"path": "/items", "field": "acceptance_mode"}],
        )
    for item_index, item in enumerate(items):
        for case_index, case_id in enumerate(item.get("test_case_ids") or []):
            scope = scope_by_id.get(case_id)
            if scope is None or scope.get("acceptance_mode") != "automated":
                raise InputBlocker(
                    f"acceptance item {item.get('acceptance_id')} contains a non-automated case: {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[
                        {
                            "path": f"/items/{item_index}/test_case_ids/{case_index}",
                            "field": "acceptance_mode",
                        }
                    ],
                    required_action="Keep automated items limited to automated scopes",
                )

    manual_items = document.get("manual_acceptance_items") or []
    if not isinstance(manual_items, list):
        raise InputBlocker(
            "manual_acceptance_items must be an array",
            stage="VALIDATE",
            evidence=[{"path": "/manual_acceptance_items"}],
            required_action="Provide an explicit manual acceptance item set",
        )
    manual_item_by_case: dict[str, dict[str, Any]] = {}
    manual_evidence_ids: set[str] = set()
    for index, item in enumerate(manual_items):
        if not isinstance(item, dict):
            raise InputBlocker(
                "manual acceptance item must be an object",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}"}],
                required_action="Provide a complete manual acceptance item",
            )
        evidence_id = item.get("evidence_id")
        if not _nonempty_string(evidence_id):
            aliases = item.get("evidence_ids")
            if (
                isinstance(aliases, list)
                and len(aliases) == 1
                and _nonempty_string(aliases[0])
            ):
                evidence_id = aliases[0]
        if not _nonempty_string(evidence_id):
            raise InputBlocker(
                "manual acceptance item is missing evidence",
                stage="VALIDATE",
                evidence=[
                    {
                        "path": "/manual_acceptance_items",
                        "field": "evidence",
                    }
                ],
                required_action="Provide the real manual evidence record",
            )
        acceptance_id = item.get("acceptance_id")
        if not _nonempty_string(acceptance_id):
            raise InputBlocker(
                "manual acceptance item requires a non-empty acceptance_id",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}/acceptance_id"}],
                required_action="Assign a unique acceptance_id",
            )
        if acceptance_id in acceptance_ids:
            raise InputBlocker(
                f"duplicate acceptance_id: {acceptance_id}",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}/acceptance_id"}],
                required_action="Keep acceptance IDs globally unique",
            )
        acceptance_ids.add(acceptance_id)
        if isinstance(item.get("evidence_ids"), list):
            alias_ids = _unique_string_set(
                item.get("evidence_ids"),
                pointer=f"/manual_acceptance_items/{index}/evidence_ids",
                field="evidence_ids",
            )
            if alias_ids != {evidence_id}:
                raise InputBlocker(
                    "manual acceptance item evidence_ids do not match evidence_id",
                    stage="VALIDATE",
                    evidence=[{"path": f"/manual_acceptance_items/{index}/evidence_ids"}],
                    required_action="Use one consistent manual evidence ID",
                )
        if evidence_id in manual_evidence_ids:
            raise InputBlocker(
                f"duplicate manual evidence_id: {evidence_id}",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}/evidence_id"}],
                required_action="Keep manual evidence IDs globally unique",
            )
        manual_evidence_ids.add(evidence_id)
        test_case_ids = item.get("test_case_ids")
        if test_case_ids is None and _nonempty_string(item.get("case_id")):
            test_case_ids = [item.get("case_id")]
        case_ids = _unique_string_set(
            test_case_ids,
            pointer=f"/manual_acceptance_items/{index}/test_case_ids",
            field="test_case_ids",
        )
        if len(case_ids) != 1:
            raise InputBlocker(
                "each manual acceptance item must bind exactly one case",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}/test_case_ids"}],
                required_action="Create one manual item per manual case",
            )
        case_id = next(iter(case_ids))
        if not _nonempty_string(item.get("case_id")) and not isinstance(
            item.get("test_case_ids"),
            list,
        ):
            raise InputBlocker(
                "manual acceptance item is missing test_case_ids",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}/test_case_ids"}],
                required_action="Provide the manual case ID",
            )
        if _nonempty_string(item.get("case_id")) and item.get("case_id") != case_id:
            raise InputBlocker(
                "manual acceptance item case_id conflicts with test_case_ids",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}/case_id"}],
                required_action="Keep the manual case identity consistent",
            )
        if case_id in manual_item_by_case:
            raise InputBlocker(
                f"duplicate manual case coverage: {case_id}",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}/test_case_ids"}],
                required_action="Keep exactly one manual item per manual case",
            )
        manual_item_by_case[case_id] = item

    manual_ids = {
        case_id
        for case_id, scope in scope_by_id.items()
        if scope.get("acceptance_mode") == "manual"
    }
    if set(manual_item_by_case) != manual_ids:
        raise InputBlocker(
            "manual_acceptance_items do not exactly cover manual case scopes",
            stage="VALIDATE",
            evidence=[{"path": "/manual_acceptance_items"}],
            required_action="Keep exactly one manual item for each manual scope",
        )
    for index, item in enumerate(manual_items):
        case_id = next(iter(item.get("test_case_ids") or [item.get("case_id")]))
        scope = scope_by_id.get(case_id)
        if scope is None or scope.get("acceptance_mode") != "manual":
            raise InputBlocker(
                f"manual acceptance item contains a non-manual case: {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/manual_acceptance_items/{index}/test_case_ids"}],
                required_action="Keep manual items limited to manual scopes",
            )
        manual_evidence = item.get("evidence_id")
        if not _nonempty_string(manual_evidence):
            manual_evidence = next(iter(item.get("evidence_ids") or []), None)
        if set(scope.get("evidence_ids") or []) != {manual_evidence}:
            raise InputBlocker(
                f"manual scope {case_id} evidence does not resolve to its item",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{scope_index_by_id[case_id]}/evidence_ids", "field": "evidence"}],
                required_action="Bind the scope to exactly one manual evidence ID",
            )
        if not _nonempty_string(item.get("reviewer")):
            raise InputBlocker(
                f"manual item {case_id} requires a reviewer",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/manual_acceptance_items/{index}/reviewer"}],
                required_action="Name a registered run agent",
            )
        if item.get("status") != "passed":
            raise InputBlocker(
                f"manual item {case_id} is not passed",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/manual_acceptance_items/{index}/status"}],
                required_action="Provide passed human evidence",
            )

    if acceptance_ids & manual_evidence_ids:
        raise InputBlocker(
            "acceptance IDs and manual evidence IDs must be distinct",
            stage="VALIDATE",
            evidence=[{"path": "/manual_acceptance_items/evidence_id"}],
            required_action="Do not impersonate an acceptance item with manual evidence",
        )

    run_context = _load_run_context(source_path, run_path, required=True)
    assert run_context is not None
    active_run_path, run = run_context
    validate_document("workflow", run, active_run_path, allow_draft=allow_draft)
    run_root = active_run_path.parent
    if document.get("run_id") != run.get("run_id"):
        raise InputBlocker(
            "acceptance matrix run_id does not match workflow run",
            stage="VALIDATE",
            evidence=[{"path": "/run_id"}],
        )
    registered = _run_registered_identities(run)
    for case_id, scope in scope_by_id.items():
        owner = scope.get("owner")
        if owner not in registered:
            raise InputBlocker(
                f"acceptance scope owner is not registered in the workflow run: {owner}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{scope_index_by_id[case_id]}/owner"}],
                required_action="Use a registered run agent or role",
            )
    registered_agents = _run_agent_identities(run)
    for index, item in enumerate(manual_items):
        if item.get("reviewer") not in registered_agents:
            raise InputBlocker(
                f"manual reviewer is not registered in the workflow run: {item.get('reviewer')}",
                stage="VALIDATE",
                evidence=[{"path": f"/manual_acceptance_items/{index}/reviewer"}],
                required_action="Use a registered run agent or role",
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
    if design_context is None:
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
    validate_document(
        "design",
        design,
        design_path,
        allow_draft=allow_draft,
    )
    if document.get("source_design_sha256") != _normalized_file_sha256(design_path):
        raise InputBlocker(
            "acceptance source_design_sha256 does not match design",
            stage="VALIDATE",
            evidence=[{"path": "/source_design_sha256"}],
        )
    design_artifact = (design.get("artifacts") or [{}])[0]
    if document.get("source_test_cases_sha256") != design_artifact.get(
        "source_test_cases_sha256"
    ):
        raise InputBlocker(
            "acceptance source_test_cases_sha256 does not match design source",
            stage="VALIDATE",
            evidence=[{"path": "/source_test_cases_sha256"}],
        )
    design_cases: dict[str, dict[str, Any]] = {}
    for index, case in enumerate(design.get("test_cases") or []):
        if not isinstance(case, dict):
            continue
        case_id = case.get("id")
        if case_id in design_cases:
            raise InputBlocker(
                f"design test case IDs are not unique: {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/test_cases/{index}/id"}],
                required_action="Fix the design test case registry",
            )
        design_cases[case_id] = case
    if set(design_cases) != set(scope_by_id):
        raise InputBlocker(
            "acceptance case scopes do not exactly cover design cases",
            stage="VALIDATE",
            evidence=[{"path": "/case_scopes", "field": "case_id"}],
        )
    traceability_ids: set[str] = set()
    for index, entry in enumerate(design.get("requirement_traceability") or []):
        if not isinstance(entry, dict):
            continue
        requirement_id = entry.get("requirement_id")
        if _nonempty_string(requirement_id):
            if requirement_id in traceability_ids:
                raise InputBlocker(
                    f"duplicate design requirement ID: {requirement_id}",
                    stage="VALIDATE",
                    evidence=[{"path": f"/requirement_traceability/{index}/requirement_id"}],
                    required_action="Keep design requirement IDs unique",
                )
            traceability_ids.add(requirement_id)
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
        scope_requirements = _unique_string_set(
            scope.get("requirement_refs"),
            pointer=f"/case_scopes/{scope_index_by_id[case_id]}/requirement_refs",
            field="requirement_refs",
            case_id=case_id,
        )
        design_requirements = set(design_case.get("requirement_ids") or [])
        if scope_requirements != design_requirements:
            raise InputBlocker(
                f"requirement_refs mismatch for {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[
                    {
                        "path": "/case_scopes/requirement_refs",
                        "field": "requirement",
                    }
                ],
            )
        if not scope_requirements.issubset(traceability_ids):
            raise InputBlocker(
                f"requirement_refs contains an unknown requirement for {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[
                    {
                        "path": "/case_scopes/requirement_refs",
                        "field": "requirement",
                    }
                ],
            )
        design_reason = design_case.get("traceability_exclusion_reason")
        if _nonempty_string(design_reason) and scope.get("reason") != design_reason:
            raise InputBlocker(
                f"traceability exclusion reason mismatch for {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{scope_index_by_id[case_id]}/reason"}],
                required_action="Copy the design traceability exclusion reason exactly",
            )

    for index, item in enumerate(items):
        case_ids = item_case_sets[item["acceptance_id"]]
        expected_requirements: set[str] = set()
        expected_evidence: set[str] = set()
        for case_id in case_ids:
            scope = scope_by_id[case_id]
            expected_requirements.update(scope.get("requirement_refs") or [])
            expected_evidence.update(scope.get("evidence_ids") or [])
        item_requirements = _unique_string_set(
            item.get("requirement_refs"),
            pointer=f"/items/{index}/requirement_refs",
            field="requirement_refs",
        )
        item_evidence = _unique_string_set(
            item.get("evidence_ids"),
            pointer=f"/items/{index}/evidence_ids",
            field="evidence_ids",
        )
        if item_requirements != expected_requirements:
            raise InputBlocker(
                f"acceptance item {item.get('acceptance_id')} requirement set mismatch",
                stage="VALIDATE",
                evidence=[{"path": "/items/requirement_refs", "field": "requirement"}],
                required_action="Use the exact union of covered scope requirements",
            )
        if item_evidence != expected_evidence:
            raise InputBlocker(
                f"acceptance item {item.get('acceptance_id')} evidence set mismatch",
                stage="VALIDATE",
                evidence=[{"path": "/items/evidence_ids", "field": "evidence"}],
                required_action="Use the exact union of covered scope evidence",
            )
        if not item_evidence:
            raise InputBlocker(
                f"acceptance item {item.get('acceptance_id')} has no evidence",
                stage="VALIDATE",
                evidence=[{"path": "/items/evidence_ids", "field": "evidence"}],
                required_action="Attach passed automated evidence",
            )
        if not item_requirements:
            allowed_empty = all(
                not design_cases[case_id].get("requirement_ids")
                and _nonempty_string(
                    design_cases[case_id].get("traceability_exclusion_reason")
                )
                for case_id in case_ids
            )
            if not allowed_empty:
                raise InputBlocker(
                    f"acceptance item {item.get('acceptance_id')} must carry requirements",
                    stage="VALIDATE",
                    evidence=[{"path": "/items/requirement_refs", "field": "requirement"}],
                    required_action="Provide requirement references or an exact traceability exclusion",
                )

    verification_context = _find_named_document(
        source_path,
        (
            "valid-verification-report.yaml",
            "verification-report.yaml",
            "verification-report.json",
        ),
    )
    report_results: dict[str, dict[str, Any]] = {}
    if automated_ids:
        if verification_context is None:
            raise InputBlocker(
                "acceptance matrix requires a verification report for automated scopes",
                stage="VALIDATE",
                evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                required_action="Provide the verification report beside the matrix or an ancestor",
            )
        verification_path, verification = verification_context
        validate_document(
            "verification",
            verification,
            verification_path,
            allow_draft=allow_draft,
        )
        _validate_active_verification_registry(
            run,
            verification_path,
            verification,
        )
        if verification.get("open_items"):
            raise InputBlocker(
                "verification report still contains open items",
                stage="VALIDATE",
                evidence=[{"path": "/open_items", "artifact": "verification_report"}],
                required_action="Resolve verification open items before formal acceptance",
            )
        report_results = {
            result.get("result_id"): result
            for result in verification.get("results") or []
            if isinstance(result, dict)
        }
    level_rank = {"L0": 0, "L1": 1, "L2": 2, "L3": 3}
    source_revision = (run.get("source_control") or {}).get("revision")
    for case_id in automated_ids:
        scope = scope_by_id[case_id]
        required_level = design_cases[case_id].get("required_verification_level", "L0")
        evidence_ids = _unique_string_set(
            scope.get("evidence_ids"),
            pointer=f"/case_scopes/{scope_index_by_id[case_id]}/evidence_ids",
            field="evidence_ids",
            case_id=case_id,
        )
        if not evidence_ids:
            raise InputBlocker(
                f"automated scope {case_id} requires evidence",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/case_scopes/{scope_index_by_id[case_id]}/evidence_ids"}],
                required_action="Attach a passed verification result",
            )
        for result_id in evidence_ids:
            result = report_results.get(result_id)
            if result is None:
                raise InputBlocker(
                    f"acceptance references unknown verification evidence: {result_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                    required_action="Use result IDs from the current verification report",
                )
            if result.get("case_id") != case_id or result.get("verdict") != "passed":
                raise InputBlocker(
                    f"acceptance evidence {result_id} is not a passing result for {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                    required_action="Use a passed result bound to the same case",
                )
            if level_rank.get(result.get("level", "L0"), -1) < level_rank.get(
                required_level,
                -1,
            ):
                raise InputBlocker(
                    f"acceptance evidence {result_id} has insufficient level for {case_id}",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                    required_action="Use a result at or above the required verification level",
                )
            if source_revision is not None and result.get("source_revision") != source_revision:
                raise InputBlocker(
                    f"acceptance evidence {result_id} has a stale source revision",
                    stage="VALIDATE",
                    case_id=case_id,
                    evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                    required_action="Use verification results from the current run revision",
                )

    if manual_evidence_ids & set(report_results):
        raise InputBlocker(
            "manual evidence IDs may not be verification result IDs",
            stage="VALIDATE",
            evidence=[{"path": "/manual_acceptance_items/evidence_id", "field": "evidence"}],
            required_action="Keep manual and automated evidence domains separate",
        )

    for index, item in enumerate(manual_items):
        case_id = next(iter(item.get("test_case_ids") or [item.get("case_id")]))
        evidence_id = item.get("evidence_id")
        if not _nonempty_string(evidence_id):
            evidence_id = next(iter(item.get("evidence_ids") or []), None)
        item_requirements = _unique_string_set(
            item.get("requirement_refs"),
            pointer=f"/manual_acceptance_items/{index}/requirement_refs",
            field="requirement_refs",
            case_id=case_id,
        )
        scope_requirements = set(scope_by_id[case_id].get("requirement_refs") or [])
        if item_requirements != scope_requirements:
            raise InputBlocker(
                f"manual item {case_id} requirement set mismatch",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": "/manual_acceptance_items/requirement_refs", "field": "requirement"}],
                required_action="Use the exact manual scope requirements",
            )
        _parse_timestamp(
            item.get("reviewed_at"),
            path=f"/manual_acceptance_items/{index}/reviewed_at",
        )
        evidence_path = item.get("evidence_path")
        if not _nonempty_string(evidence_path):
            raise InputBlocker(
                f"manual item {case_id} is missing evidence_path",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/manual_acceptance_items/{index}/evidence_path"}],
                required_action="Provide a run-relative manual evidence path",
            )
        resolved_evidence = _resolve_event_relative(
            run_root,
            evidence_path,
            f"/manual_acceptance_items/{index}/evidence_path",
        )
        normalized_evidence = PurePosixPath(evidence_path)
        if (
            len(normalized_evidence.parts) < 3
            or normalized_evidence.parts[:2] != ("evidence", "manual")
            or str(normalized_evidence) != evidence_path
        ):
            raise InputBlocker(
                f"manual item {case_id} evidence_path must be normalized under evidence/manual/",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/manual_acceptance_items/{index}/evidence_path"}],
                required_action="Use a normalized evidence/manual/ run-relative path",
            )
        if not resolved_evidence.is_file():
            raise InputBlocker(
                f"manual evidence file is missing: {evidence_path}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/manual_acceptance_items/{index}/evidence_path"}],
                required_action="Provide the actual manual evidence file",
            )
        actual_hash = sha256_file(resolved_evidence)
        if actual_hash != item.get("sha256"):
            raise InputBlocker(
                f"manual evidence hash does not match for {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/manual_acceptance_items/{index}/sha256", "field": "evidence"}],
                required_action="Recompute the manual evidence hash",
            )
        registered_evidence = [
            artifact
            for artifact in run.get("artifacts") or []
            if isinstance(artifact, dict)
            and artifact.get("status") == "active"
            and artifact.get("type") == "manual_acceptance_evidence"
            and artifact.get("path") == evidence_path
            and artifact.get("sha256") == item.get("sha256")
        ]
        if not registered_evidence:
            raise InputBlocker(
                f"manual evidence is not registered as manual_acceptance_evidence for {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": f"/manual_acceptance_items/{index}/evidence_path", "field": "evidence"}],
                required_action="Register the manual evidence as an active run artifact",
            )
        if scope_by_id[case_id].get("evidence_ids") != [evidence_id]:
            raise InputBlocker(
                f"manual scope {case_id} evidence does not exactly reference its item",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": "/case_scopes/evidence_ids", "field": "evidence"}],
                required_action="Reference exactly one manual evidence ID",
            )

    for case_id, scope in scope_by_id.items():
        if scope.get("acceptance_mode") != "accepted_exclusion":
            continue
        pointer = f"/case_scopes/{scope_index_by_id[case_id]}/exclusion_review_id"
        _review_artifact, _review_path, review = _load_active_review_evidence(
            run,
            run_root,
            scope["exclusion_review_id"],
            allow_draft=allow_draft,
            pointer=pointer,
            case_id=case_id,
        )
        if review.get("decision") != "approved":
            raise InputBlocker(
                f"accepted exclusion {case_id} does not reference an approved SE review",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": pointer}],
                required_action="Obtain an approved SE exclusion review",
            )
        if review.get("open_blockers"):
            raise InputBlocker(
                f"accepted exclusion {case_id} review has open blockers",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": pointer}],
                required_action="Resolve all exclusion review blockers",
            )
        review_case_ids: set[str] = set()
        for field in (
            "exclusion_case_ids",
            "excluded_case_ids",
            "accepted_exclusions",
        ):
            values = review.get(field)
            if isinstance(values, list):
                review_case_ids.update(
                    value for value in values if _nonempty_string(value)
                )
        exclusions = review.get("exclusions")
        if isinstance(exclusions, list):
            for value in exclusions:
                if _nonempty_string(value):
                    review_case_ids.add(value)
                elif isinstance(value, dict) and _nonempty_string(value.get("case_id")):
                    review_case_ids.add(value["case_id"])
        review_scope = review.get("scope")
        if isinstance(review_scope, str) and review_scope not in {
            "formal",
            "draft_validation",
        }:
            review_case_ids.add(review_scope)
        elif isinstance(review_scope, list):
            review_case_ids.update(
                value for value in review_scope if _nonempty_string(value)
            )
        elif isinstance(review_scope, dict):
            for field in ("case_id", "case_ids"):
                value = review_scope.get(field)
                if _nonempty_string(value):
                    review_case_ids.add(value)
                elif isinstance(value, list):
                    review_case_ids.update(
                        item for item in value if _nonempty_string(item)
                    )
        if review_case_ids and case_id not in review_case_ids:
            raise InputBlocker(
                f"exclusion review does not cover case {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": pointer, "field": "exclusion"}],
                required_action="Review the exact excluded case",
            )
        reviewed_matrix = [
            artifact
            for artifact in review.get("reviewed_artifacts") or []
            if isinstance(artifact, dict)
            and artifact.get("artifact_id") == "ART-ACCEPTANCE-MATRIX"
        ]
        if not reviewed_matrix:
            raise InputBlocker(
                f"exclusion review for {case_id} does not review the acceptance matrix",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[{"path": pointer, "field": "exclusion"}],
                required_action="Bind the SE review to the acceptance matrix",
            )

    _validate_active_acceptance_registry(document, source_path, run)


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
        details = _validate_workflow_event_business(
            payload,
            source_path,
            allow_draft,
        )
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
    if deferred_contract_error is not None and kind != "workflow-event":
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
    if deferred_contract_error is not None:
        raise deferred_contract_error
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
