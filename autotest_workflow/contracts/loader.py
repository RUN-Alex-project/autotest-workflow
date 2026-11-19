"""Safe JSON/YAML document loading."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError
from yaml.events import AliasEvent

from .errors import ContractError

DEFAULT_MAX_DOCUMENT_BYTES = 32 * 1024 * 1024
DEFAULT_MAX_YAML_EVENTS = 200_000


class _UniqueSafeLoader(yaml.SafeLoader):
    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(AliasEvent):
            event = self.peek_event()
            raise ConstructorError(
                None,
                None,
                "YAML aliases are not allowed in contract documents",
                event.start_mark,
            )
        return super().compose_node(parent, index)

    def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
        if not isinstance(node, yaml.MappingNode):
            raise ConstructorError(
                None,
                None,
                f"expected a mapping node, got {node.id}",
                node.start_mark,
            )
        self.flatten_mapping(node)
        mapping: dict[Any, Any] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in mapping
            except TypeError as exc:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    "found an unhashable mapping key",
                    key_node.start_mark,
                ) from exc
            if duplicate:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r}",
                    key_node.start_mark,
                )
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def _reject_constants(value: str) -> None:
    raise ValueError(f"non-finite JSON number is not allowed: {value}")


def _json_object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _read_bytes(path: Path, max_bytes: int) -> bytes:
    target = Path(path)
    if not target.is_file():
        raise ContractError(
            f"input document does not exist or is not a file: {target}",
            stage="LOAD",
            evidence=[{"path": str(target)}],
        )
    try:
        size = target.stat().st_size
    except OSError as exc:
        raise ContractError(
            f"input document cannot be inspected: {target}",
            stage="LOAD",
            evidence=[{"path": str(target), "error": str(exc)}],
        ) from exc
    if size > max_bytes:
        raise ContractError(
            f"input document exceeds the {max_bytes}-byte size limit",
            stage="LOAD",
            evidence=[{"path": str(target), "size": size}],
        )
    try:
        return target.read_bytes()
    except OSError as exc:
        raise ContractError(
            f"input document cannot be read: {target}",
            stage="LOAD",
            evidence=[{"path": str(target), "error": str(exc)}],
        ) from exc


def _decode_utf8(content: bytes, path: Path) -> str:
    try:
        return content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise ContractError(
            "input document is not valid UTF-8",
            stage="LOAD",
            evidence=[{"path": str(path), "offset": exc.start}],
        ) from exc


def _load_yaml(text: str, path: Path) -> Any:
    try:
        event_count = 0
        for _event in yaml.parse(text, Loader=_UniqueSafeLoader):
            event_count += 1
            if event_count > DEFAULT_MAX_YAML_EVENTS:
                raise ContractError(
                    "YAML document exceeds the event limit",
                    stage="LOAD",
                    evidence=[{"path": str(path), "event_limit": DEFAULT_MAX_YAML_EVENTS}],
                )
        return yaml.load(text, Loader=_UniqueSafeLoader)
    except ContractError:
        raise
    except (yaml.YAMLError, ValueError, TypeError) as exc:
        raise ContractError(
            f"invalid YAML document: {exc}",
            stage="LOAD",
            evidence=[{"path": str(path)}],
        ) from exc


def _load_json(text: str, path: Path) -> Any:
    try:
        return json.loads(
            text,
            object_pairs_hook=_json_object_pairs,
            parse_constant=_reject_constants,
        )
    except (json.JSONDecodeError, ValueError) as exc:
        raise ContractError(
            f"invalid JSON document: {exc}",
            stage="LOAD",
            evidence=[{"path": str(path)}],
        ) from exc


def load_document(
    path: Path,
    *,
    max_bytes: int = DEFAULT_MAX_DOCUMENT_BYTES,
) -> dict[str, Any]:
    """Safe-load a YAML or JSON mapping with duplicate-key and alias checks."""

    target = Path(path)
    content = _read_bytes(target, max_bytes)
    text = _decode_utf8(content, target)
    suffix = target.suffix.lower()
    if suffix == ".json":
        document = _load_json(text, target)
    elif suffix in {".yaml", ".yml"}:
        document = _load_yaml(text, target)
    else:
        stripped = text.lstrip()
        document = _load_json(text, target) if stripped.startswith(("{", "[")) else _load_yaml(text, target)
    if not isinstance(document, dict):
        raise ContractError(
            "contract document root must be a mapping",
            stage="LOAD",
            evidence=[{"path": str(target), "root_type": type(document).__name__}],
        )
    _require_string_keys(document, target)
    return document


def _require_string_keys(value: Any, path: Path, pointer: str = "") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ContractError(
                    f"contract mapping key must be a string, got {type(key).__name__}: {key!r}",
                    stage="LOAD",
                    evidence=[{"path": f"{pointer}/{key}", "key": key}],
                )
            _require_string_keys(child, path, f"{pointer}/{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _require_string_keys(child, path, f"{pointer}/{index}")
