"""Encode and decode the fixed human and machine notes in XMind leaves."""

from __future__ import annotations

import json
import re
from typing import Any

from autotest_workflow.contracts.errors import ContractError, InputBlocker
from autotest_workflow.contracts.semantics import normalize_semantic_value
from autotest_workflow.contracts.validation import get_schema_repository

DOCUMENT_BEGIN = "AUTOTEST_DOCUMENT_JSON_BEGIN"
DOCUMENT_END = "AUTOTEST_DOCUMENT_JSON_END"
CASE_BEGIN = "AUTOTEST_CASE_JSON_BEGIN"
CASE_END = "AUTOTEST_CASE_JSON_END"

CONTEXT_FIELDS = (
    "document_status",
    "validation_mode",
    "acceptance_eligible",
    "release_gate_eligible",
    "assumptions",
    "open_items",
)
SOURCE_CONTEXT_FIELDS = (
    "source_test_cases_path",
    "source_test_cases_sha256",
)
PROJECTION_CONTEXT_FIELDS = (*CONTEXT_FIELDS, *SOURCE_CONTEXT_FIELDS)

CASE_REQUIRED_FIELDS = (
    "id",
    "requirement_ids",
    "title",
    "module",
    "layer",
    "priority",
    "target_object",
    "preconditions",
    "actions",
    "success_criteria",
    "test_data",
    "cleanup",
    "dimensions",
    "routing",
    "automation_status",
    "required_verification_level",
    "automation_blockers",
    "assumptions",
    "input_order",
)
CASE_SEMANTIC_FIELDS = (*CASE_REQUIRED_FIELDS, "traceability_exclusion_reason")

CASE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{2,128}$")
CASE_TITLE_RE = re.compile(r"^\[([A-Za-z0-9_.:-]+)\]\s*(.*)$")
ROUTING_KEYS = (
    "test_surface",
    "execution_target",
    "runtime",
    "framework_hint",
    "support_status",
    "resolution_source",
    "requires_probe",
)


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def context_equal(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return normalize_semantic_value(left) == normalize_semantic_value(right)


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def _load_json_object(payload: str, *, marker: str) -> dict[str, Any]:
    try:
        value = json.loads(payload, object_pairs_hook=_unique_json_object)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ContractError(
            f"{marker} contains invalid JSON: {exc}",
            stage="NOTES",
            evidence=[{"marker": marker}],
        ) from exc
    if not isinstance(value, dict):
        raise ContractError(
            f"{marker} JSON must be an object",
            stage="NOTES",
            evidence=[{"marker": marker}],
        )
    return value


def _extract_marked_json(
    note: str | None,
    *,
    begin: str,
    end: str,
    required: bool,
    stage: str,
) -> dict[str, Any] | None:
    if not note:
        if required:
            raise InputBlocker(
                f"required {begin} machine block is missing",
                stage=stage,
                evidence=[{"marker": begin}],
                required_action=f"Add one complete {begin}/{end} block",
            )
        return None
    lines = note.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    begin_lines = [index for index, line in enumerate(lines) if line == begin]
    end_lines = [index for index, line in enumerate(lines) if line == end]
    if not begin_lines and not end_lines:
        if required:
            raise InputBlocker(
                f"required {begin} machine block is missing",
                stage=stage,
                evidence=[{"marker": begin}],
                required_action=f"Add one complete {begin}/{end} block",
            )
        return None
    if len(begin_lines) != 1 or len(end_lines) != 1:
        raise ContractError(
            f"{begin}/{end} markers must each appear exactly once",
            stage=stage,
            evidence=[
                {
                    "begin_count": len(begin_lines),
                    "end_count": len(end_lines),
                }
            ],
        )
    begin_index = begin_lines[0]
    end_index = end_lines[0]
    if end_index <= begin_index:
        raise ContractError(
            f"{begin} must precede {end}",
            stage=stage,
            evidence=[{"marker": begin}],
        )
    payload = "\n".join(lines[begin_index + 1 : end_index])
    return _load_json_object(payload, marker=begin)


def validate_document_context(
    context: dict[str, Any],
    *,
    allow_draft: bool,
    stage: str,
) -> None:
    missing = [
        field
        for field in PROJECTION_CONTEXT_FIELDS
        if field not in context or context[field] is None
    ]
    if missing:
        raise InputBlocker(
            "XMind document context is incomplete",
            stage=stage,
            evidence=[{"path": f"/{field}"} for field in missing],
            required_action="Provide all document and source context fields",
        )
    status = context["document_status"]
    mode = context["validation_mode"]
    if status not in {"draft", "final"}:
        raise ContractError(
            "document_status must be draft or final",
            stage=stage,
            evidence=[{"path": "/document_status"}],
        )
    if mode not in {"draft", "formal"} or mode != (
        "draft" if status == "draft" else "formal"
    ):
        raise ContractError(
            "validation_mode conflicts with document_status",
            stage=stage,
            evidence=[
                {"path": "/document_status"},
                {"path": "/validation_mode"},
            ],
        )
    for field in ("acceptance_eligible", "release_gate_eligible"):
        if not isinstance(context[field], bool):
            raise ContractError(
                f"{field} must be a boolean",
                stage=stage,
                evidence=[{"path": f"/{field}"}],
            )
        if context[field]:
            raise InputBlocker(
                "standalone mindmap artifacts cannot grant formal eligibility",
                stage=stage,
                evidence=[{"path": f"/{field}"}],
                required_action="Keep acceptance and release eligibility false",
            )
    for field in ("assumptions", "open_items"):
        value = context[field]
        if not isinstance(value, list) or any(
            not isinstance(item, str) for item in value
        ):
            raise ContractError(
                f"{field} must be an array of strings",
                stage=stage,
                evidence=[{"path": f"/{field}"}],
            )
    path = context["source_test_cases_path"]
    digest = context["source_test_cases_sha256"]
    if not isinstance(path, str) or not path.strip():
        raise ContractError(
            "source_test_cases_path must be a non-empty string",
            stage=stage,
            evidence=[{"path": "/source_test_cases_path"}],
        )
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise ContractError(
            "source_test_cases_sha256 must be 64 lowercase hexadecimal characters",
            stage=stage,
            evidence=[{"path": "/source_test_cases_sha256"}],
        )
    if status == "draft" and not allow_draft:
        raise InputBlocker(
            "draft XMind requires explicit --allow-draft",
            stage=stage,
            evidence=[{"path": "/document_status"}],
            required_action="Rerun with --allow-draft only for an approved draft pilot",
        )


def parse_document_note(
    note: str | None,
    *,
    allow_draft: bool,
    stage: str = "READ",
) -> dict[str, Any]:
    context = _extract_marked_json(
        note,
        begin=DOCUMENT_BEGIN,
        end=DOCUMENT_END,
        required=True,
        stage=stage,
    )
    assert context is not None
    validate_document_context(context, allow_draft=allow_draft, stage=stage)
    return context


def render_document_note(context: dict[str, Any]) -> str:
    value = {
        field: context[field]
        for field in PROJECTION_CONTEXT_FIELDS
    }
    return (
        f"{DOCUMENT_BEGIN}\n"
        f"{canonical_json(value)}\n"
        f"{DOCUMENT_END}"
    )


def _escape_item(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
    )


def _unescape_item(value: str) -> str:
    output: list[str] = []
    index = 0
    while index < len(value):
        if value[index] != "\\" or index + 1 >= len(value):
            output.append(value[index])
            index += 1
            continue
        escaped = value[index + 1]
        if escaped == "\\":
            output.append("\\")
            index += 2
            continue
        if escaped == "n":
            output.append("\n")
            index += 2
            continue
        output.append("\\")
        output.append(escaped)
        index += 2
    return "".join(output)


def _routing_text(routing: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ROUTING_KEYS:
        if key not in routing:
            continue
        value = routing[key]
        if value is None:
            display = "unknown"
        elif isinstance(value, bool):
            display = "true" if value else "false"
        else:
            display = str(value)
        parts.append(f"{key}={display}")
    return "; ".join(parts)


def _human_case_text(case: dict[str, Any]) -> str:
    preconditions = case.get("preconditions") or []
    precondition_lines = [
        f"- {_escape_item(str(item))}"
        for item in preconditions
    ] or ["- (empty)"]
    note = str(case.get("preconditions_note") or "").strip()
    if note:
        precondition_lines.append(f"前置说明: {_escape_item(note)}")
    actions = [
        f"{index}. {_escape_item(str(item))}"
        for index, item in enumerate(case.get("actions") or [], start=1)
    ]
    criteria = [
        f"{index}. {_escape_item(str(item))}"
        for index, item in enumerate(case.get("success_criteria") or [], start=1)
    ]
    return "\n".join(
        [
            "前置条件:",
            *precondition_lines,
            "操作步骤:",
            *actions,
            "预期结果:",
            *criteria,
            f"优先级: {case.get('priority')}",
            f"自动化状态: {case.get('automation_status')}",
            f"路由: {_routing_text(case.get('routing') or {})}",
        ]
    )


def render_case_note(case: dict[str, Any], context: dict[str, Any]) -> str:
    envelope = {
        "document": {
            field: context[field]
            for field in PROJECTION_CONTEXT_FIELDS
        },
        "case": case,
    }
    return (
        f"{_human_case_text(case)}\n\n"
        f"{CASE_BEGIN}\n"
        f"{canonical_json(envelope)}\n"
        f"{CASE_END}"
    )


def _section(lines: list[str], label: str, next_labels: set[str]) -> list[str] | None:
    try:
        start = lines.index(label)
    except ValueError:
        return None
    values: list[str] = []
    for line in lines[start + 1 :]:
        if line in next_labels or line.startswith(tuple(f"{item}" for item in next_labels)):
            break
        values.append(line)
    return values


def _parse_numbered(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    result: list[str] = []
    for line in values:
        match = re.fullmatch(r"([0-9]+)\.\s?(.*)", line)
        if match is None or not match.group(2):
            raise InputBlocker(
                "human case note contains an invalid numbered item",
                stage="NOTES",
                evidence=[{"line": line}],
                required_action="Use '1. <text>' for each operation and expected result",
            )
        result.append(_unescape_item(match.group(2)))
    return result


def _parse_bullets(values: list[str] | None) -> tuple[list[str] | None, str | None]:
    if values is None:
        return None, None
    result: list[str] = []
    note: str | None = None
    for line in values:
        if line.startswith("前置说明: "):
            note = _unescape_item(line[len("前置说明: ") :])
            continue
        if not line.startswith("- "):
            raise InputBlocker(
                "human case note contains an invalid precondition item",
                stage="NOTES",
                evidence=[{"line": line}],
                required_action="Use '- <text>' for each precondition",
            )
        item = _unescape_item(line[2:])
        if item != "(empty)":
            result.append(item)
    return result, note


def _parse_routing(value: str) -> dict[str, Any]:
    routing: dict[str, Any] = {}
    for part in value.split(";"):
        item = part.strip()
        if not item:
            continue
        key, separator, raw = item.partition("=")
        if not separator or not key.strip():
            raise InputBlocker(
                "human case routing is malformed",
                stage="NOTES",
                evidence=[{"routing": value}],
                required_action="Use key=value entries separated by semicolons",
            )
        key = key.strip()
        raw = raw.strip()
        if raw == "unknown" and key == "framework_hint":
            parsed: Any = None
        elif raw in {"true", "false"}:
            parsed = raw == "true"
        else:
            parsed = raw
        routing[key] = parsed
    return routing


def parse_human_case_fields(note: str | None) -> dict[str, Any] | None:
    if not note:
        return None
    lines = note.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    labels = {
        "前置条件:",
        "操作步骤:",
        "预期结果:",
        "优先级:",
        "自动化状态:",
        "路由:",
    }
    if not any(line in labels for line in lines):
        return None
    parsed: dict[str, Any] = {}
    all_labels = labels | set()
    preconditions, preconditions_note = _parse_bullets(
        _section(lines, "前置条件:", all_labels)
    )
    if preconditions is not None:
        parsed["preconditions"] = preconditions
    if preconditions_note is not None:
        parsed["preconditions_note"] = preconditions_note
    actions = _parse_numbered(_section(lines, "操作步骤:", all_labels))
    if actions is not None:
        parsed["actions"] = actions
    criteria = _parse_numbered(_section(lines, "预期结果:", all_labels))
    if criteria is not None:
        parsed["success_criteria"] = criteria
    for line in lines:
        if line.startswith("优先级: "):
            parsed["priority"] = line[len("优先级: ") :]
        elif line.startswith("自动化状态: "):
            parsed["automation_status"] = line[len("自动化状态: ") :]
        elif line.startswith("路由: "):
            parsed["routing"] = _parse_routing(line[len("路由: ") :])
    return parsed


def _case_machine_block(note: str | None) -> dict[str, Any] | None:
    return _extract_marked_json(
        note,
        begin=CASE_BEGIN,
        end=CASE_END,
        required=False,
        stage="NOTES",
    )


def _is_mindmap_extension_error(error: Any) -> bool:
    parts = [str(part) for part in error.absolute_path]
    if error.validator == "enum" and isinstance(getattr(error, "instance", None), str):
        if len(parts) == 2 and parts[0] == "dimensions":
            return True
        if (
            len(parts) == 2
            and parts[0] == "routing"
            and parts[1] in {"test_surface", "runtime"}
        ):
            return True
    return False


def _schema_errors(case: dict[str, Any]) -> list[Any]:
    return [
        error
        for error in get_schema_repository().definition_errors(
        "design-interface-1.0.schema.json",
            "testCase",
        case,
        )
        if not _is_mindmap_extension_error(error)
    ]


def validate_case(
    case: dict[str, Any],
    *,
    case_id: str | None = None,
    validate_schema: bool = True,
) -> None:
    missing = [
        field
        for field in CASE_REQUIRED_FIELDS
        if field not in case or case[field] is None
    ]
    if missing:
        raise InputBlocker(
            "XMind case is missing required business fields",
            stage="READ",
            case_id=case_id,
            evidence=[{"path": f"/{field}"} for field in missing],
            required_action="Restore the complete machine envelope or provide the required fields",
        )
    identifier = case.get("id")
    if not isinstance(identifier, str) or CASE_ID_RE.fullmatch(identifier) is None:
        raise ContractError(
            "XMind case id is invalid",
            stage="READ",
            case_id=str(identifier) if identifier is not None else None,
            evidence=[{"path": "/id"}],
        )
    if not isinstance(case.get("input_order"), int) or case["input_order"] < 0:
        raise InputBlocker(
            "XMind case input_order must be a non-negative integer",
            stage="READ",
            case_id=identifier,
            evidence=[{"path": "/input_order"}],
            required_action="Restore input_order from the source test case",
        )
    if validate_schema:
        errors = _schema_errors(case)
        if errors:
            raise ContractError(
                "XMind case does not satisfy design-interface testCase schema",
                stage="READ",
                case_id=identifier,
                evidence=[
                    {
                        "path": "/" + "/".join(str(part) for part in error.absolute_path),
                        "message": error.message,
                    }
                    for error in errors
                ],
            )


def _compare_human_and_machine(
    machine: dict[str, Any],
    human: dict[str, Any] | None,
    *,
    case_id: str,
) -> None:
    if human is None:
        return
    comparisons = (
        "preconditions",
        "preconditions_note",
        "actions",
        "success_criteria",
        "priority",
        "automation_status",
        "routing",
    )
    for field in comparisons:
        if field not in human:
            continue
        left = normalize_semantic_value(machine.get(field), field)
        right = normalize_semantic_value(human.get(field), field)
        if left != right:
            raise InputBlocker(
                f"human note conflicts with machine envelope for {case_id}.{field}",
                stage="READ",
                case_id=case_id,
                evidence=[
                    {"path": f"/{field}"},
                    {"field": field, "human": human.get(field), "machine": machine.get(field)},
                ],
                required_action="Update the human note and machine envelope to the same value",
            )


def parse_case_note(
    note: str | None,
    *,
    context: dict[str, Any],
    topic_title: str,
    allow_draft: bool,
) -> tuple[dict[str, Any], list[str]]:
    machine = _case_machine_block(note)
    human = parse_human_case_fields(note)
    recovered_fields: list[str] = []
    if machine is not None:
        document = machine.get("document")
        case = machine.get("case")
        if not isinstance(document, dict) or not isinstance(case, dict):
            raise ContractError(
                "case machine envelope must contain document and case objects",
                stage="NOTES",
                evidence=[{"path": "/case"}],
            )
        validate_document_context(document, allow_draft=allow_draft, stage="READ")
        if not context_equal(document, context):
            raise ContractError(
                "root and leaf document context do not match",
                stage="READ",
                evidence=[
                    {"path": "/document"},
                    {"expected": context, "actual": document},
                ],
            )
    else:
        case = dict(human or {})
        title_match = CASE_TITLE_RE.fullmatch(topic_title)
        if title_match is not None:
            case.setdefault("id", title_match.group(1))
            case.setdefault("title", title_match.group(2))
        recovered_fields = sorted(case)
    if not isinstance(case, dict):
        raise ContractError(
            "case machine envelope case field must be an object",
            stage="NOTES",
        )
    title_match = CASE_TITLE_RE.fullmatch(topic_title)
    if title_match is None:
        case_id_hint = str(case.get("id") or "<unknown>")
        raise ContractError(
            f"case topic title is missing the [{case_id_hint}] marker",
            stage="READ",
            case_id=case_id_hint,
            evidence=[{"title": topic_title}],
        )
    marker_id, marker_title = title_match.groups()
    case_id = str(case.get("id") or marker_id)
    if marker_id != case_id:
        raise ContractError(
            "case topic title ID conflicts with the machine envelope",
            stage="READ",
            case_id=case_id,
            evidence=[{"path": "/id", "title_id": marker_id, "case_id": case_id}],
        )
    if machine is not None and marker_title != str(case.get("title", "")):
        raise InputBlocker(
            f"human title conflicts with machine envelope for {case_id}.title",
            stage="READ",
            case_id=case_id,
            evidence=[{"path": "/title"}],
            required_action="Make the topic title and machine title identical",
        )
    result = dict(case)
    result["recovered_fields"] = recovered_fields
    validate_case(result, case_id=case_id, validate_schema=False)
    _compare_human_and_machine(result, human, case_id=case_id)
    return result, recovered_fields
