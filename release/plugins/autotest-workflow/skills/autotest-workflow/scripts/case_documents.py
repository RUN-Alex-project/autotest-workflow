"""Load, validate, encode, and decode the pilot test-case contract."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml
from yaml.nodes import MappingNode, Node, SequenceNode

from errors import ContractError, InputBlocker


MAX_DOCUMENT_BYTES = 16 * 1024 * 1024
CASE_BEGIN = "AUTOTEST_CASE_JSON_BEGIN"
CASE_END = "AUTOTEST_CASE_JSON_END"
DOCUMENT_BEGIN = "AUTOTEST_DOCUMENT_JSON_BEGIN"
DOCUMENT_END = "AUTOTEST_DOCUMENT_JSON_END"
CASE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{2,128}$")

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
    "timeout_seconds",
    "cleanup",
    "routing",
    "required_verification_level",
)

DOCUMENT_CONTEXT_FIELDS = (
    "schema_version",
    "document_status",
    "project",
    "assumptions",
    "open_items",
)


def _child_path(parent: str, key: str) -> str:
    return f"{parent}.{key}" if parent else key


def _index_path(parent: str, index: int) -> str:
    return f"{parent}[{index}]" if parent else f"[{index}]"


def _reject_duplicate_yaml_keys(path: Path, text: str) -> None:
    try:
        root = yaml.compose(text)
    except yaml.YAMLError as exc:
        raise ContractError(
            f"invalid YAML document: {exc}",
            stage="LOAD",
            evidence=[{"path": str(path)}],
        ) from exc

    def visit(node: Node, location: str) -> None:
        if isinstance(node, MappingNode):
            seen: dict[str, str] = {}
            for key_node, value_node in node.value:
                key = str(key_node.value)
                child = _child_path(location, key)
                if key in seen:
                    raise ContractError(
                        f"duplicate YAML key {key!r}",
                        stage="LOAD",
                        evidence=[
                            {"path": seen[key], "key": key},
                            {"path": child, "key": key},
                        ],
                    )
                seen[key] = child
                visit(value_node, child)
        elif isinstance(node, SequenceNode):
            for index, child_node in enumerate(node.value):
                visit(child_node, _index_path(location, index))

    if root is not None:
        visit(root, "")


def load_case_document(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise ContractError(
            "test_cases.yaml exceeds the 16 MiB limit",
            stage="LOAD",
            evidence=[{"path": str(path), "bytes": len(raw)}],
        )
    try:
        text = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise ContractError(
            "test_cases.yaml must be UTF-8",
            stage="LOAD",
            evidence=[{"path": str(path)}],
        ) from exc
    _reject_duplicate_yaml_keys(path, text)
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ContractError(
            f"invalid test_cases.yaml: {exc}",
            stage="LOAD",
            evidence=[{"path": str(path)}],
        ) from exc
    validate_document(document)
    return document


def _require_string(value: Any, *, path: str, case_id: str | None = None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(
            "field must be a non-empty string",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": path}],
        )
    return value


def _require_string_list(
    value: Any,
    *,
    path: str,
    case_id: str | None = None,
    allow_empty: bool = True,
) -> list[str]:
    if not isinstance(value, list) or (
        not allow_empty and not value
    ) or any(not isinstance(item, str) or not item.strip() for item in value):
        qualifier = "non-empty " if not allow_empty else ""
        raise ContractError(
            f"field must be a {qualifier}array of non-empty strings",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": path}],
        )
    return value


def validate_case(case: Any, *, path: str) -> dict[str, Any]:
    if not isinstance(case, dict):
        raise ContractError(
            "test case must be an object",
            stage="VALIDATE",
            evidence=[{"path": path}],
        )
    missing = [field for field in CASE_REQUIRED_FIELDS if field not in case]
    if missing:
        raise InputBlocker(
            "test case is missing required fields",
            stage="VALIDATE",
            evidence=[
                {"path": _child_path(path, field), "field": field}
                for field in missing
            ],
            required_action="Restore the missing business fields; do not infer them",
        )

    case_id = _require_string(case["id"], path=_child_path(path, "id"))
    if CASE_ID_RE.fullmatch(case_id) is None:
        raise ContractError(
            "case id has an unsupported format",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": _child_path(path, "id")}],
        )
    _require_string_list(
        case["requirement_ids"],
        path=_child_path(path, "requirement_ids"),
        case_id=case_id,
        allow_empty=False,
    )
    for field in ("title", "module", "layer", "priority", "required_verification_level"):
        _require_string(
            case[field],
            path=_child_path(path, field),
            case_id=case_id,
        )
    target = case["target_object"]
    if not isinstance(target, dict):
        raise ContractError(
            "target_object must be an object",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": _child_path(path, "target_object")}],
        )
    for field in ("type", "identifier"):
        _require_string(
            target.get(field),
            path=_child_path(_child_path(path, "target_object"), field),
            case_id=case_id,
        )
    for field in ("preconditions", "actions", "success_criteria", "cleanup"):
        _require_string_list(
            case[field],
            path=_child_path(path, field),
            case_id=case_id,
            allow_empty=field in {"preconditions", "cleanup"},
        )
    if not isinstance(case["test_data"], dict) or not case["test_data"]:
        raise ContractError(
            "test_data must be a non-empty object",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": _child_path(path, "test_data")}],
        )
    timeout = case["timeout_seconds"]
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ContractError(
            "timeout_seconds must be a positive number",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": _child_path(path, "timeout_seconds")}],
        )
    if not isinstance(case["routing"], dict) or not case["routing"]:
        raise ContractError(
            "routing must be a non-empty object",
            stage="VALIDATE",
            case_id=case_id,
            evidence=[{"path": _child_path(path, "routing")}],
        )
    return case


def validate_document(document: Any) -> dict[str, Any]:
    if not isinstance(document, dict):
        raise ContractError(
            "test_cases.yaml root must be an object",
            stage="VALIDATE",
            evidence=[{"path": "$"}],
        )
    _require_string(
        document.get("schema_version"),
        path="schema_version",
    )
    status = document.get("document_status")
    if status not in {"draft", "final"}:
        raise ContractError(
            "document_status must be draft or final",
            stage="VALIDATE",
            evidence=[{"path": "document_status"}],
        )
    if not isinstance(document.get("project"), dict):
        raise ContractError(
            "project must be an object",
            stage="VALIDATE",
            evidence=[{"path": "project"}],
        )
    for field in ("assumptions", "open_items"):
        if field not in document:
            raise InputBlocker(
                "document context is incomplete",
                stage="VALIDATE",
                evidence=[{"path": field}],
                required_action="Add the missing document context",
            )
        _require_string_list(document[field], path=field)
    cases = document.get("test_cases")
    if not isinstance(cases, list) or not cases:
        raise ContractError(
            "test_cases must be a non-empty array",
            stage="VALIDATE",
            evidence=[{"path": "test_cases"}],
        )
    seen: dict[str, int] = {}
    for index, case in enumerate(cases):
        path = f"test_cases[{index}]"
        validate_case(case, path=path)
        case_id = case["id"]
        if case_id in seen:
            raise ContractError(
                f"duplicate case id {case_id}",
                stage="VALIDATE",
                case_id=case_id,
                evidence=[
                    {"path": f"test_cases[{seen[case_id]}].id", "case_id": case_id},
                    {"path": f"{path}.id", "case_id": case_id},
                ],
            )
        seen[case_id] = index
    return document


def document_context(document: dict[str, Any]) -> dict[str, Any]:
    return {
        field: document[field]
        for field in DOCUMENT_CONTEXT_FIELDS
    }


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def render_document_note(document: dict[str, Any]) -> str:
    return (
        "AUTOTEST WORKFLOW DOCUMENT\n"
        f"{DOCUMENT_BEGIN}\n"
        f"{_canonical_json(document_context(document))}\n"
        f"{DOCUMENT_END}"
    )


def render_case_note(case: dict[str, Any]) -> str:
    human = [
        f"用例 ID: {case['id']}",
        f"需求 ID: {', '.join(case['requirement_ids'])}",
        f"优先级: {case['priority']}",
        f"目标对象: {case['target_object']['identifier']}",
        "前置条件:",
        *[f"- {item}" for item in case["preconditions"]],
        "操作步骤:",
        *[f"{index}. {item}" for index, item in enumerate(case["actions"], 1)],
        "预期结果:",
        *[
            f"{index}. {item}"
            for index, item in enumerate(case["success_criteria"], 1)
        ],
        "清理:",
        *[f"- {item}" for item in case["cleanup"]],
        "",
        CASE_BEGIN,
        _canonical_json({"case": case}),
        CASE_END,
    ]
    return "\n".join(human)


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_marked_json(
    note: str | None,
    *,
    begin: str,
    end: str,
    required: bool,
    path: str,
) -> dict[str, Any] | None:
    if not note:
        if required:
            raise InputBlocker(
                f"required {begin} block is missing",
                stage="ZEN",
                evidence=[{"path": path, "marker": begin}],
            )
        return None
    normalized = note.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    begin_lines = [index for index, line in enumerate(lines) if line == begin]
    end_lines = [index for index, line in enumerate(lines) if line == end]
    if not begin_lines and not end_lines:
        if required:
            raise InputBlocker(
                f"required {begin} block is missing",
                stage="ZEN",
                evidence=[{"path": path, "marker": begin}],
            )
        return None
    if len(begin_lines) != 1 or len(end_lines) != 1:
        raise ContractError(
            f"{begin}/{end} markers must each appear exactly once",
            stage="ZEN",
            evidence=[
                {
                    "path": path,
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
            stage="ZEN",
            evidence=[{"path": path}],
        )
    payload = "\n".join(lines[begin_index + 1 : end_index])
    try:
        value = json.loads(payload, object_pairs_hook=_unique_json_object)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ContractError(
            f"{begin} contains invalid JSON: {exc}",
            stage="ZEN",
            evidence=[{"path": path, "marker": begin}],
        ) from exc
    if not isinstance(value, dict):
        raise ContractError(
            f"{begin} JSON must be an object",
            stage="ZEN",
            evidence=[{"path": path, "marker": begin}],
        )
    return value


def parse_document_note(note: str | None, *, path: str) -> dict[str, Any]:
    value = parse_marked_json(
        note,
        begin=DOCUMENT_BEGIN,
        end=DOCUMENT_END,
        required=True,
        path=path,
    )
    assert value is not None
    missing = [field for field in DOCUMENT_CONTEXT_FIELDS if field not in value]
    if missing:
        raise ContractError(
            "Zen document context is incomplete",
            stage="ZEN",
            evidence=[
                {"path": f"{path}.{field}", "field": field}
                for field in missing
            ],
        )
    return value


def parse_case_note(
    note: str | None,
    *,
    path: str,
) -> dict[str, Any] | None:
    value = parse_marked_json(
        note,
        begin=CASE_BEGIN,
        end=CASE_END,
        required=False,
        path=path,
    )
    if value is None:
        return None
    if set(value) != {"case"}:
        raise ContractError(
            "case machine block must contain exactly one `case` field",
            stage="ZEN",
            evidence=[{"path": path}],
        )
    return validate_case(value["case"], path=path)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
