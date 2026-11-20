"""Stable XMind grouping and semantic document comparison."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from yaml.events import AliasEvent

from autotest_workflow.contracts.errors import (
    ContractError,
    InputBlocker,
    SecurityViolation,
)
from autotest_workflow.contracts.loader import (
    _UniqueSafeLoader,
    _require_string_keys,
    load_document,
)
from autotest_workflow.contracts.semantics import (
    first_case_difference,
    normalize_case_semantics,
    normalize_semantic_value,
)
from autotest_workflow.contracts.validation import (
    _ensure_context_invariants,
    _validate_design_business,
    get_schema_repository,
)
from autotest_workflow.io.hashes import semantic_sha256, sha256_bytes
from autotest_workflow.security.paths import resolve_contract_artifact

from .notes import (
    CASE_TITLE_RE,
    PROJECTION_CONTEXT_FIELDS,
    parse_case_note,
    parse_document_note,
    render_case_note,
    render_document_note,
)

SECRET_FIELD_RE = re.compile(
    r"(?i)^(?:password|passwd|token|secret|psk|api[_-]?key|cookie|"
    r"private[_-]?key|access[_-]?key|authorization)$"
)
MINDMAP_MAX_DOCUMENT_BYTES = 64 * 1024 * 1024
MINDMAP_MAX_YAML_EVENTS = 2_000_000
MINDMAP_MAX_YAML_ALIASES = 100_000
MINDMAP_EAGER_SAFE_LOAD_BYTES = 256 * 1024
_FAST_SCHEMA_VALIDATORS: dict[tuple[str, str | None], Draft202012Validator] = {}


class _LargeMindmapLoader(yaml.SafeLoader):
    """Safe YAML loader that permits bounded DAG aliases but not duplicate keys."""

    def __init__(self, stream: Any) -> None:
        super().__init__(stream)
        self.node_count = 0
        self.alias_count = 0

    def compose_node(self, parent: Any, index: Any) -> Any:
        self.node_count += 1
        if self.node_count > MINDMAP_MAX_YAML_EVENTS:
            raise ContractError(
                "mindmap YAML exceeds the large-input node limit",
                stage="LOAD",
                evidence=[{"node_limit": MINDMAP_MAX_YAML_EVENTS}],
            )
        if self.check_event(AliasEvent):
            self.alias_count += 1
            if self.alias_count > MINDMAP_MAX_YAML_ALIASES:
                raise ContractError(
                    "mindmap YAML exceeds the alias limit",
                    stage="LOAD",
                    evidence=[{"alias_limit": MINDMAP_MAX_YAML_ALIASES}],
                )
        return super().compose_node(parent, index)

    def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
        return _UniqueSafeLoader.construct_mapping(self, node, deep=deep)


def _reject_cyclic_document(value: Any) -> None:
    active: set[int] = set()
    complete: set[int] = set()

    def visit(node: Any) -> None:
        if not isinstance(node, (dict, list)):
            return
        identifier = id(node)
        if identifier in active:
            raise ContractError(
                "large mindmap YAML contains a cyclic alias",
                stage="LOAD",
            )
        if identifier in complete:
            return
        active.add(identifier)
        children = node.values() if isinstance(node, dict) else node
        for child in children:
            visit(child)
        active.remove(identifier)
        complete.add(identifier)

    visit(value)


@dataclass
class MindmapTopic:
    node_id: str
    title: str
    note: str | None = None
    children: list["MindmapTopic"] = field(default_factory=list)

    def attached_children(self) -> list["MindmapTopic"]:
        return self.children


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def projection_context(document: Mapping[str, Any]) -> dict[str, Any]:
    artifacts = document.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts or not isinstance(
        artifacts[0],
        dict,
    ):
        raise InputBlocker(
            "design does not contain a frozen test case artifact",
            stage="MINDMAP",
            evidence=[{"path": "/artifacts"}],
            required_action="Provide design artifact[0] with source path and hash",
        )
    artifact = artifacts[0]
    missing = [
        field
        for field in (
            "document_status",
            "validation_mode",
            "acceptance_eligible",
            "release_gate_eligible",
            "assumptions",
            "open_items",
        )
        if field not in document
    ]
    missing.extend(
        field
        for field in ("source_test_cases_path", "source_test_cases_sha256")
        if field not in artifact
    )
    if missing:
        raise InputBlocker(
            "design document context is incomplete",
            stage="MINDMAP",
            evidence=[{"path": f"/{field}"} for field in missing],
            required_action="Restore the complete design context and artifact provenance",
        )
    context = {
        "document_status": document["document_status"],
        "validation_mode": document["validation_mode"],
        "acceptance_eligible": document["acceptance_eligible"],
        "release_gate_eligible": document["release_gate_eligible"],
        "assumptions": deepcopy(document["assumptions"]),
        "open_items": deepcopy(document["open_items"]),
        "source_test_cases_path": artifact["source_test_cases_path"],
        "source_test_cases_sha256": artifact["source_test_cases_sha256"],
    }
    for field in (
        "document_status",
        "validation_mode",
        "acceptance_eligible",
        "release_gate_eligible",
        "assumptions",
        "open_items",
    ):
        if field in artifact and normalize_semantic_value(
            artifact[field],
            field,
        ) != normalize_semantic_value(context[field], field):
            raise ContractError(
                "design top-level context conflicts with artifact context",
                stage="MINDMAP",
                evidence=[
                    {"path": f"/artifacts/0/{field}"},
                    {"path": f"/{field}"},
                ],
            )
    return context


def load_document_for_mindmap(path: Path) -> dict[str, Any]:
    """Load a normal contract document or a bounded large YAML design."""

    target = Path(path)
    try:
        size = target.stat().st_size
    except OSError as exc:
        raise ContractError(
            "mindmap input cannot be inspected",
            stage="LOAD",
            evidence=[{"path": str(target)}],
        ) from exc
    if size > MINDMAP_MAX_DOCUMENT_BYTES:
        raise ContractError(
            "mindmap input exceeds the 64 MiB size limit",
            stage="LOAD",
            evidence=[{"path": str(target), "size": size}],
        )
    try:
        if size <= MINDMAP_EAGER_SAFE_LOAD_BYTES:
            return load_document(target)
    except ContractError as exc:
        if (
            "event limit" not in exc.message
            and "YAML aliases are not allowed" not in exc.message
        ):
            raise
    if size > MINDMAP_MAX_DOCUMENT_BYTES:
        raise ContractError(
            "mindmap input exceeds the 64 MiB size limit",
            stage="LOAD",
            evidence=[{"path": str(target), "size": size}],
        )
    try:
        text = target.read_bytes().decode("utf-8-sig", errors="strict")
    except (OSError, UnicodeDecodeError) as exc:
        raise ContractError(
            "mindmap input cannot be decoded as UTF-8",
            stage="LOAD",
            evidence=[{"path": str(target)}],
        ) from exc
    try:
        loader = _LargeMindmapLoader(text)
        try:
            document = loader.get_single_data()
        finally:
            loader.dispose()
    except ContractError:
        raise
    except (yaml.YAMLError, ValueError, TypeError) as exc:
        raise ContractError(
            f"invalid large mindmap YAML document: {exc}",
            stage="LOAD",
            evidence=[{"path": str(target)}],
        ) from exc
    if not isinstance(document, dict):
        raise ContractError(
            "mindmap document root must be a mapping",
            stage="LOAD",
            evidence=[{"path": str(target)}],
        )
    _reject_cyclic_document(document)
    _require_string_keys(document, target)
    return document


def semantic_document_from_design(design: dict[str, Any]) -> dict[str, Any]:
    context = projection_context(design)
    cases = design.get("test_cases")
    if not isinstance(cases, list):
        raise InputBlocker(
            "design test_cases must be an array",
            stage="MINDMAP",
            evidence=[{"path": "/test_cases"}],
        )
    ordered = sorted(
        (deepcopy(case) for case in cases if isinstance(case, dict)),
        key=lambda case: (int(case.get("input_order", 0)), str(case.get("id", ""))),
    )
    return {
        **context,
        "cases": ordered,
        "recovered_fields": [],
        "warnings": [],
        "errors": [],
    }


def _is_mindmap_extension_error(error: Any, *, source_case: bool = False) -> bool:
    parts = [str(part) for part in error.absolute_path]
    if source_case:
        prefix = ["test_cases"]
        if parts[:1] != prefix:
            return False
        parts = parts[1:]
    if error.validator != "enum" or not isinstance(
        getattr(error, "instance", None),
        str,
    ):
        return False
    if len(parts) >= 3 and parts[-2] == "dimensions":
        return True
    if (
        len(parts) >= 3
        and parts[-2] == "routing"
        and parts[-1] in {"test_surface", "runtime"}
    ):
        return True
    return False


def _schema_fragment(
    repository: Any,
    schema_name: str,
    fragment: str,
) -> Any:
    document = repository.documents[schema_name]
    if fragment in {"", "#"}:
        return document
    pointer = fragment[1:] if fragment.startswith("#") else fragment
    if not pointer.startswith("/"):
        raise ContractError(
            f"unsupported schema reference fragment: {fragment}",
            stage="SCHEMA",
        )
    value: Any = document
    for token in pointer.lstrip("/").split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        value = value[token]
    return value


def _inline_schema_refs(
    value: Any,
    *,
    repository: Any,
    current_schema: str,
    active: set[tuple[str, str]],
) -> Any:
    if isinstance(value, list):
        return [
            _inline_schema_refs(
                item,
                repository=repository,
                current_schema=current_schema,
                active=active,
            )
            for item in value
        ]
    if not isinstance(value, dict):
        return deepcopy(value)
    reference = value.get("$ref")
    if isinstance(reference, str):
        parsed = urlparse(reference)
        target_schema = Path(parsed.path).name if parsed.path else current_schema
        target_fragment = f"#{parsed.fragment}" if parsed.fragment else "#"
        key = (target_schema, target_fragment)
        if key in active:
            return deepcopy(value)
        target = deepcopy(
            _schema_fragment(repository, target_schema, target_fragment)
        )
        siblings = {
            name: child
            for name, child in value.items()
            if name != "$ref"
        }
        resolved = _inline_schema_refs(
            target,
            repository=repository,
            current_schema=target_schema,
            active={*active, key},
        )
        if siblings:
            if isinstance(resolved, dict):
                resolved.update(
                    _inline_schema_refs(
                        siblings,
                        repository=repository,
                        current_schema=current_schema,
                        active=active,
                    )
                )
            else:
                resolved = {
                    "allOf": [resolved],
                    **siblings,
                }
        return resolved
    return {
        name: _inline_schema_refs(
            child,
            repository=repository,
            current_schema=current_schema,
            active=active,
        )
        for name, child in value.items()
    }


def fast_schema_errors(
    schema_name: str,
    document: Any,
    *,
    definition_name: str | None = None,
) -> list[Any]:
    """Validate against a cached schema with local references inlined once."""

    key = (schema_name, definition_name)
    validator = _FAST_SCHEMA_VALIDATORS.get(key)
    if validator is None:
        repository = get_schema_repository()
        schema = (
            repository.documents[schema_name]["$defs"][definition_name]
            if definition_name is not None
            else repository.documents[schema_name]
        )
        resolved = _inline_schema_refs(
            schema,
            repository=repository,
            current_schema=schema_name,
            active=set(),
        )
        validator = Draft202012Validator(
            resolved,
            format_checker=FormatChecker(),
        )
        _FAST_SCHEMA_VALIDATORS[key] = validator
    return sorted(
        validator.iter_errors(document),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )


def _schema_evidence(errors: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "path": "/" + "/".join(str(part) for part in error.absolute_path),
            "validator": error.validator,
            "message": error.message,
        }
        for error in errors
    ]


def _normalized_file_sha256(path: Path) -> str:
    text = path.read_bytes().decode("utf-8-sig", errors="strict")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    return sha256_bytes(normalized)


def _validate_design_source_relaxed(
    document: dict[str, Any],
    source_path: Path,
    *,
    allow_draft: bool,
) -> None:
    artifacts = document.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts or not isinstance(
        artifacts[0],
        dict,
    ):
        raise ContractError(
            "design artifacts[] must include the test_cases source",
            stage="VALIDATE",
            evidence=[{"path": "/artifacts"}],
        )
    artifact = artifacts[0]
    relative = artifact.get("source_test_cases_path")
    quarantined = resolve_contract_artifact(source_path.parent, relative)
    source_document = load_document_for_mindmap(quarantined)
    source_errors = [
        error
        for error in fast_schema_errors(
            "design-interface-1.0.schema.json",
            source_document,
            definition_name="testCasesSource",
        )
        if not _is_mindmap_extension_error(error, source_case=True)
    ]
    if source_errors:
        raise ContractError(
            "test_cases.yaml source schema validation failed",
            stage="VALIDATE",
            evidence=_schema_evidence(source_errors),
        )
    _ensure_context_invariants(source_document, allow_draft)
    top_context = {
        field: document.get(field)
        for field in PROJECTION_CONTEXT_FIELDS[:6]
    }
    artifact_context = {
        field: artifact.get(field)
        for field in PROJECTION_CONTEXT_FIELDS[:6]
    }
    source_context = {
        field: source_document.get(field)
        for field in PROJECTION_CONTEXT_FIELDS[:6]
    }
    for field, expected in top_context.items():
        if artifact_context.get(field) != expected:
            raise InputBlocker(
                f"design artifact context mismatch at {field}",
                stage="VALIDATE",
                evidence=[{"path": f"/artifacts/0/{field}", "field": field}],
            )
        if source_context.get(field) != expected:
            raise InputBlocker(
                f"test_cases.yaml context mismatch at {field}",
                stage="VALIDATE",
                evidence=[{"path": f"/{field}", "field": field}],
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
                    evidence=[{"path": f"/test_cases/{index}/id"}],
                )
            seen.add(case_id)
    actual_hash = _normalized_file_sha256(quarantined)
    if artifact.get("source_test_cases_sha256") != actual_hash:
        raise ContractError(
            "source_test_cases_sha256 does not match the source test_cases file",
            stage="VALIDATE",
            evidence=[
                {
                    "path": "/artifacts/0/source_test_cases_sha256",
                    "expected": artifact.get("source_test_cases_sha256"),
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
    normalized_snapshot = [
        normalize_case_semantics(case)
        for case in snapshot or []
    ]
    normalized_source = [
        normalize_case_semantics(case)
        for case in source_cases or []
    ]
    if normalized_snapshot != normalized_source:
        field, index = first_case_difference(snapshot or [], source_cases or [])
        pointer = "/test_cases"
        if index is not None:
            pointer += f"/{index}"
            if field:
                pointer += f"/{field}"
        raise ContractError(
            f"design snapshot differs from test_cases.yaml at {field or 'test_cases'}",
            stage="VALIDATE",
            evidence=[{"path": pointer, "field": field or "test_cases"}],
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


def validate_design_for_mindmap(
    document: dict[str, Any],
    source_path: Path,
    *,
    allow_draft: bool,
) -> None:
    """Validate design input while accepting mindmap dimension/routing extensions."""

    artifacts = document.get("artifacts")
    if isinstance(artifacts, list) and artifacts and isinstance(artifacts[0], dict):
        artifact = artifacts[0]
        declared_hash = artifact.get("source_test_cases_sha256")
        artifact_hash = artifact.get("sha256")
        if (
            isinstance(declared_hash, str)
            and isinstance(artifact_hash, str)
            and declared_hash != artifact_hash
        ):
            raise ContractError(
                "source_test_cases_sha256 does not match design artifact sha256",
                stage="VALIDATE",
                evidence=[
                    {
                        "path": "/artifacts/0/source_test_cases_sha256",
                        "expected": artifact_hash,
                        "actual": declared_hash,
                    },
                    {"path": "/artifacts/0/sha256"},
                ],
            )
    schema_errors = fast_schema_errors(
        "design-interface-1.0.schema.json",
        document,
    )
    remaining = [
        error
        for error in schema_errors
        if not _is_mindmap_extension_error(error)
    ]
    if remaining:
        raise ContractError(
            "design contract schema validation failed",
            stage="VALIDATE",
            evidence=_schema_evidence(remaining),
        )
    _ensure_context_invariants(document, allow_draft)
    _validate_design_business(document)
    _validate_design_source_relaxed(
        document,
        source_path,
        allow_draft=allow_draft,
    )


def _stable_topic_id(parent_path: str, semantic_key: str) -> str:
    digest = hashlib.sha256(
        f"0/{parent_path}/{semantic_key}".encode("utf-8")
    ).hexdigest()[:24]
    return f"topic-{digest}"


def _dimension_key(case: Mapping[str, Any]) -> tuple[str, ...]:
    dimensions = {
        str(item)
        for item in case.get("dimensions") or []
        if isinstance(item, str)
    }
    return tuple(sorted(dimensions))


def _case_sort_key(case: Mapping[str, Any]) -> tuple[Any, ...]:
    target = case.get("target_object")
    target = target if isinstance(target, dict) else {}
    return (
        str(case.get("module", "")),
        str(case.get("layer", "")),
        str(target.get("type", "")),
        str(target.get("identifier", "")),
        _dimension_key(case),
        str(case.get("priority", "")),
        int(case.get("input_order", 0)),
        str(case.get("id", "")),
    )


def build_group_tree(
    design: Mapping[str, Any],
    context: Mapping[str, Any] | None = None,
) -> MindmapTopic:
    context_value = (
        dict(context)
        if context is not None
        else projection_context(design)
    )
    cases = design.get("test_cases")
    if not isinstance(cases, list):
        raise InputBlocker(
            "design test_cases must be an array",
            stage="MINDMAP",
            evidence=[{"path": "/test_cases"}],
        )
    root = MindmapTopic(
        node_id=_stable_topic_id("", "project"),
        title="项目",
        note=render_document_note(context_value),
    )
    grouped: dict[tuple[str, str, str, str, tuple[str, ...]], list[dict[str, Any]]] = {}
    for raw_case in cases:
        if not isinstance(raw_case, dict):
            continue
        case = deepcopy(raw_case)
        target = case.get("target_object")
        target = target if isinstance(target, dict) else {}
        key = (
            str(case.get("module", "")),
            str(case.get("layer", "")),
            str(target.get("type", "")),
            str(target.get("identifier", "")),
            _dimension_key(case),
        )
        grouped.setdefault(key, []).append(case)

    for group_key in sorted(
        grouped,
        key=lambda value: (
            value[0],
            value[1],
            value[2],
            value[3],
            value[4],
        ),
    ):
        module, layer, _target_type, identifier, dimensions = group_key
        module_topic = _find_or_add_child(
            root,
            title=module,
            semantic_key=f"module:{module}",
        )
        layer_topic = _find_or_add_child(
            module_topic,
            title=layer,
            semantic_key=f"layer:{layer}",
        )
        object_topic = _find_or_add_child(
            layer_topic,
            title=identifier,
            semantic_key=f"object:{_target_type}:{identifier}",
        )
        dimension_title = " + ".join(dimensions) if dimensions else "(none)"
        dimension_topic = _find_or_add_child(
            object_topic,
            title=dimension_title,
            semantic_key=f"dimensions:{'|'.join(dimensions)}",
        )
        for case in sorted(grouped[group_key], key=_case_sort_key):
            dimension_topic.children.append(
                MindmapTopic(
                    node_id=_stable_topic_id(
                        f"{module}/{layer}/{identifier}/{dimension_title}",
                        f"case:{case['id']}",
                    ),
                    title=f"[{case['id']}] {case['title']}",
                    note=render_case_note(case, context_value),
                )
            )
    return root


def _find_or_add_child(
    parent: MindmapTopic,
    *,
    title: str,
    semantic_key: str,
) -> MindmapTopic:
    for child in parent.children:
        if child.title == title:
            return child
    path = f"{parent.node_id}/{title}"
    child = MindmapTopic(
        node_id=_stable_topic_id(path, semantic_key),
        title=title,
    )
    parent.children.append(child)
    return child


def _walk_topics(topic: MindmapTopic) -> Iterable[MindmapTopic]:
    yield topic
    for child in topic.children:
        yield from _walk_topics(child)


def semantic_set_from_topics(
    root: MindmapTopic,
    *,
    source_path: Path,
    source_sha256: str,
    source_format: str,
    detected_entries: list[str],
    allow_draft: bool,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    context = parse_document_note(
        root.note,
        allow_draft=allow_draft,
        stage="READ",
    )
    cases: list[dict[str, Any]] = []
    seen: dict[str, str] = {}
    recovered: set[str] = set()
    warning_list = list(warnings or [])
    for topic in _walk_topics(root):
        match = CASE_TITLE_RE.fullmatch(topic.title)
        if match is None:
            continue
        case_id = match.group(1)
        if topic.children:
            raise ContractError(
                "case topic must be a leaf",
                stage="READ",
                case_id=case_id,
                evidence=[{"node_id": topic.node_id, "child_count": len(topic.children)}],
            )
        if case_id in seen:
            raise ContractError(
                f"duplicate case id in XMind: {case_id}",
                stage="READ",
                case_id=case_id,
                evidence=[{"node_ids": [seen[case_id], topic.node_id]}],
            )
        case, case_recovered = parse_case_note(
            topic.note,
            context=context,
            topic_title=topic.title,
            allow_draft=allow_draft,
        )
        seen[case_id] = topic.node_id
        recovered.update(case_recovered)
        cases.append(case)
    cases.sort(
        key=lambda case: (
            int(case.get("input_order", 0)),
            str(case.get("id", "")),
        )
    )
    result = {
        "schema_version": "1.0",
        **context,
        "source": {
            "path": str(Path(source_path).resolve()),
            "sha256": source_sha256,
            "format": source_format,
            "detected_entries": sorted(detected_entries, key=str.casefold),
        },
        "root_title": root.title,
        "cases": cases,
        "recovered_fields": sorted(recovered),
        "warnings": sorted(set(warning_list)),
        "errors": [],
    }
    schema_errors = fast_schema_errors(
        "case-semantic-set-1.0.schema.json",
        result,
    )
    if schema_errors:
        raise ContractError(
            "recovered XMind cases do not satisfy case_semantic_set 1.0",
            stage="READ",
            evidence=[
                {
                    "path": "/" + "/".join(str(part) for part in error.absolute_path),
                    "message": error.message,
                }
                for error in schema_errors
            ],
        )
    return result


def semantic_context(semantic_document: Mapping[str, Any]) -> dict[str, Any]:
    missing = [
        field
        for field in PROJECTION_CONTEXT_FIELDS
        if field not in semantic_document or semantic_document[field] is None
    ]
    if missing:
        raise InputBlocker(
            "semantic document context is incomplete",
            stage="COMPARE",
            evidence=[{"path": f"/{field}"} for field in missing],
            required_action="Provide a complete semantic source or XMind context",
        )
    return {
        field: deepcopy(semantic_document[field])
        for field in PROJECTION_CONTEXT_FIELDS
    }


def normalize_case_for_compare(case: Mapping[str, Any]) -> dict[str, Any]:
    filtered = {
        key: deepcopy(value)
        for key, value in case.items()
        if key not in {"recovered_fields"} and value is not None
    }
    normalized = normalize_semantic_value(filtered)
    assert isinstance(normalized, dict)
    return normalized


def normalize_context_for_compare(document: Mapping[str, Any]) -> dict[str, Any]:
    context = semantic_context(document)
    normalized = normalize_semantic_value(context)
    assert isinstance(normalized, dict)
    return normalized


def normalize_semantic_document(document: Mapping[str, Any]) -> dict[str, Any]:
    cases = document.get("cases")
    if not isinstance(cases, list):
        raise ContractError(
            "semantic document cases must be an array",
            stage="COMPARE",
            evidence=[{"path": "/cases"}],
        )
    normalized_cases = [
        normalize_case_for_compare(case)
        for case in cases
        if isinstance(case, dict)
    ]
    return {
        "context": normalize_context_for_compare(document),
        "cases": normalized_cases,
    }


def semantic_document_sha256(document: Mapping[str, Any]) -> str:
    return sha256_bytes(
        _canonical_json(normalize_semantic_document(document)).encode("utf-8")
    )


def _case_map(document: Mapping[str, Any]) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    cases = document.get("cases")
    if not isinstance(cases, list):
        raise ContractError(
            "semantic document cases must be an array",
            stage="COMPARE",
            evidence=[{"path": "/cases"}],
        )
    result: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            raise ContractError(
                "semantic case must be an object",
                stage="COMPARE",
                evidence=[{"path": f"/cases/{index}"}],
            )
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id:
            raise InputBlocker(
                "semantic case is missing id",
                stage="COMPARE",
                evidence=[{"path": f"/cases/{index}/id"}],
            )
        if case_id in result:
            raise ContractError(
                f"duplicate case id: {case_id}",
                stage="COMPARE",
                case_id=case_id,
                evidence=[{"path": f"/cases/{index}/id"}],
            )
        result[case_id] = (case, normalize_case_for_compare(case))
    return result


def _flatten(value: Any, path: str = "") -> dict[str, Any]:
    result: dict[str, Any] = {}
    if isinstance(value, dict):
        for key in sorted(value, key=str):
            child_path = f"{path}.{key}" if path else str(key)
            result.update(_flatten(value[key], child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            child_path = f"{path}[{index}]"
            result.update(_flatten(child, child_path))
    else:
        result[path] = value
    return result


def _is_secret_path(path: str) -> bool:
    terminal = re.split(r"[.\[]", path)[-1].rstrip("]")
    return SECRET_FIELD_RE.fullmatch(terminal) is not None


def _value_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _display_value(value: Any, *, path: str, missing: bool = False) -> dict[str, Any]:
    if missing:
        return {
            "display": "<missing>",
            "sha256": sha256_bytes(b"<missing>"),
            "truncated": False,
            "redacted": False,
        }
    text = _value_text(value)
    full_hash = sha256_bytes(text.encode("utf-8"))
    if _is_secret_path(path):
        return {
            "display": "<redacted>",
            "sha256": full_hash,
            "truncated": False,
            "redacted": True,
        }
    truncated = len(text) > 2048
    display = text if not truncated else text[:1024] + text[-1024:]
    return {
        "display": display,
        "sha256": full_hash,
        "truncated": truncated,
        "redacted": False,
    }


def _field_records(
    source: Mapping[str, Any],
    candidate: Mapping[str, Any],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    source_flat = _flatten(source)
    candidate_flat = _flatten(candidate)
    changed: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    for path in sorted(set(source_flat) | set(candidate_flat)):
        if path not in source_flat:
            record = {
                "path": path,
                "value": _display_value(candidate_flat[path], path=path),
            }
            added.append(record)
            changed.append(
                {
                    "path": path,
                    "source_value": _display_value(None, path=path, missing=True),
                    "candidate_value": _display_value(candidate_flat[path], path=path),
                }
            )
        elif path not in candidate_flat:
            record = {
                "path": path,
                "value": _display_value(source_flat[path], path=path),
            }
            removed.append(record)
            changed.append(
                {
                    "path": path,
                    "source_value": _display_value(source_flat[path], path=path),
                    "candidate_value": _display_value(None, path=path, missing=True),
                }
            )
        elif source_flat[path] != candidate_flat[path]:
            changed.append(
                {
                    "path": path,
                    "source_value": _display_value(source_flat[path], path=path),
                    "candidate_value": _display_value(candidate_flat[path], path=path),
                }
            )
    return changed, added, removed


def compare_semantic_documents(
    source: Mapping[str, Any],
    candidate: Mapping[str, Any],
) -> dict[str, Any]:
    source_context = normalize_context_for_compare(source)
    candidate_context = normalize_context_for_compare(candidate)
    context_changes, context_added, context_removed = _field_records(
        source_context,
        candidate_context,
    )
    source_cases = _case_map(source)
    candidate_cases = _case_map(candidate)
    all_ids = sorted(set(source_cases) | set(candidate_cases))
    cases: list[dict[str, Any]] = []
    missing_in_source = 0
    missing_in_candidate = 0
    changed_cases = 0
    added_fields = len(context_added)
    removed_fields = len(context_removed)
    for case_id in all_ids:
        source_entry = source_cases.get(case_id)
        candidate_entry = candidate_cases.get(case_id)
        if source_entry is None:
            missing_in_source += 1
            cases.append(
                {
                    "case_id": case_id,
                    "status": "added",
                    "changed_fields": [],
                    "added_fields": [],
                    "removed_fields": [],
                }
            )
            continue
        if candidate_entry is None:
            missing_in_candidate += 1
            cases.append(
                {
                    "case_id": case_id,
                    "status": "removed",
                    "changed_fields": [],
                    "added_fields": [],
                    "removed_fields": [],
                }
            )
            continue
        changed, added, removed = _field_records(
            source_entry[1],
            candidate_entry[1],
        )
        status = "changed" if changed else "unchanged"
        if changed:
            changed_cases += 1
        added_fields += len(added)
        removed_fields += len(removed)
        cases.append(
            {
                "case_id": case_id,
                "status": status,
                "changed_fields": changed,
                "added_fields": added,
                "removed_fields": removed,
            }
        )
    context_equal = source_context == candidate_context
    equal = (
        context_equal
        and missing_in_source == 0
        and missing_in_candidate == 0
        and changed_cases == 0
    )
    errors = []
    if not context_equal:
        errors.append(
            {
                "type": "document_context_drift",
                "changed_fields": context_changes,
                "added_fields": context_added,
                "removed_fields": context_removed,
            }
        )
    return {
        "equal": equal,
        "context_equal": context_equal,
        "summary": {
            "source_cases": len(source_cases),
            "candidate_cases": len(candidate_cases),
            "missing_in_source": missing_in_source,
            "missing_in_candidate": missing_in_candidate,
            "changed_cases": changed_cases,
            "added_fields": added_fields,
            "removed_fields": removed_fields,
        },
        "cases": cases,
        "errors": errors,
    }


def normalize_string(value: str) -> str:
    return unicodedata.normalize("NFC", value).rstrip()
