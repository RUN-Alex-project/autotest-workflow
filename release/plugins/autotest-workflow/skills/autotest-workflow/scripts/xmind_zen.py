"""Minimal deterministic Zen XMind writer and safe reader."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from archives import SafeZipSnapshot, build_deterministic_zip, read_safe_zip_snapshot
from errors import ContractError


@dataclass
class MindmapTopic:
    node_id: str
    title: str
    note: str | None = None
    children: list["MindmapTopic"] = field(default_factory=list)


@dataclass(frozen=True)
class ZenSnapshot:
    root: MindmapTopic
    source_sha256: str
    entries: tuple[str, ...]


def _json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _topic_to_json(topic: MindmapTopic) -> dict[str, Any]:
    value: dict[str, Any] = {
        "id": topic.node_id,
        "class": "topic",
        "title": topic.title,
        "children": {
            "attached": [_topic_to_json(child) for child in topic.children],
        },
    }
    if topic.note is not None:
        value["notes"] = {"plain": {"content": topic.note}}
    return value


def _walk(topics: Iterable[MindmapTopic]) -> Iterable[MindmapTopic]:
    for topic in topics:
        yield topic
        yield from _walk(topic.children)


def _validate_topic_ids(root: MindmapTopic) -> None:
    seen: set[str] = set()
    for topic in _walk([root]):
        if not topic.node_id or topic.node_id in seen:
            raise ContractError(
                f"duplicate or empty mind-map topic id {topic.node_id!r}",
                stage="ZEN",
                evidence=[{"topic_id": topic.node_id}],
            )
        seen.add(topic.node_id)


def write_zen_xmind(root: MindmapTopic, *, generated_at: str) -> bytes:
    _validate_topic_ids(root)
    content = [
        {
            "id": "sheet-1",
            "class": "sheet",
            "title": "Test Cases",
            "topicPositioning": "fixed",
            "rootTopic": _topic_to_json(root),
        }
    ]
    metadata = {
        "creator": {"name": "autotest-workflow", "version": "0.1.0"},
        "activeSheetId": "sheet-1",
        "generatedAt": generated_at,
        "locale": "zh-CN",
    }
    manifest = {
        "file-entries": [
            {"full-path": "content.json"},
            {"full-path": "metadata.json"},
        ]
    }
    return build_deterministic_zip(
        {
            "content.json": _json_bytes(content),
            "metadata.json": _json_bytes(metadata),
            "manifest.json": _json_bytes(manifest),
        }
    )


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, child in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = child
    return value


def _load_json(content: bytes, member: str) -> Any:
    try:
        return json.loads(
            content.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_pairs,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ContractError(
            f"Zen member is invalid JSON: {member}",
            stage="ZEN",
            evidence=[{"member": member}],
        ) from exc


def _plain_note(topic: dict[str, Any], *, path: str) -> str | None:
    notes = topic.get("notes")
    if notes is None:
        return None
    if not isinstance(notes, dict):
        raise ContractError(
            "Zen notes must be an object",
            stage="ZEN",
            evidence=[{"path": f"{path}.notes"}],
        )
    plain = notes.get("plain")
    if plain is None:
        return None
    if not isinstance(plain, dict):
        raise ContractError(
            "Zen plain notes must be an object",
            stage="ZEN",
            evidence=[{"path": f"{path}.notes.plain"}],
        )
    content = plain.get("content")
    if content is not None and not isinstance(content, str):
        raise ContractError(
            "Zen note content must be a string",
            stage="ZEN",
            evidence=[{"path": f"{path}.notes.plain.content"}],
        )
    return content


def _parse_topic(value: Any, *, path: str) -> MindmapTopic:
    if not isinstance(value, dict):
        raise ContractError(
            "Zen topic must be an object",
            stage="ZEN",
            evidence=[{"path": path}],
        )
    node_id = value.get("id")
    title = value.get("title")
    if not isinstance(node_id, str) or not node_id:
        raise ContractError(
            "Zen topic id must be a non-empty string",
            stage="ZEN",
            evidence=[{"path": f"{path}.id"}],
        )
    if not isinstance(title, str):
        raise ContractError(
            "Zen topic title must be a string",
            stage="ZEN",
            evidence=[{"path": f"{path}.title"}],
        )
    children = value.get("children", {})
    if children is None:
        children = {}
    if not isinstance(children, dict):
        raise ContractError(
            "Zen children must be an object",
            stage="ZEN",
            evidence=[{"path": f"{path}.children"}],
        )
    if children.get("floating"):
        raise ContractError(
            "floating Zen topics are not supported",
            stage="ZEN",
            evidence=[{"path": f"{path}.children.floating"}],
        )
    attached = children.get("attached", [])
    if attached is None:
        attached = []
    if not isinstance(attached, list):
        raise ContractError(
            "Zen attached children must be an array",
            stage="ZEN",
            evidence=[{"path": f"{path}.children.attached"}],
        )
    return MindmapTopic(
        node_id=node_id,
        title=title,
        note=_plain_note(value, path=path),
        children=[
            _parse_topic(child, path=f"{path}.children.attached[{index}]")
            for index, child in enumerate(attached)
        ],
    )


def _validate_manifest(value: Any, members: dict[str, bytes]) -> None:
    if not isinstance(value, dict):
        raise ContractError(
            "Zen manifest.json must be an object",
            stage="ZEN",
            evidence=[{"member": "manifest.json"}],
        )
    entries = value.get("file-entries")
    if not isinstance(entries, list):
        raise ContractError(
            "Zen manifest file-entries must be an array",
            stage="ZEN",
            evidence=[{"member": "manifest.json"}],
        )
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("full-path"), str):
            raise ContractError(
                "Zen manifest entry is malformed",
                stage="ZEN",
                evidence=[{"path": f"manifest.json.file-entries[{index}]"}],
            )
        if entry["full-path"] not in members:
            raise ContractError(
                "Zen manifest references a missing member",
                stage="ZEN",
                evidence=[{"path": f"manifest.json.file-entries[{index}]"}],
            )


def read_zen_xmind(
    source: Path | bytes,
    *,
    archive_snapshot: SafeZipSnapshot | None = None,
) -> ZenSnapshot:
    snapshot = archive_snapshot or read_safe_zip_snapshot(source)
    members = dict(snapshot.members)
    required = {"content.json", "metadata.json", "manifest.json"}
    missing = sorted(required - set(members))
    if missing:
        raise ContractError(
            "Zen XMind is missing required members",
            stage="ZEN",
            evidence=[{"missing": missing}],
        )
    metadata = _load_json(members["metadata.json"], "metadata.json")
    if not isinstance(metadata, dict):
        raise ContractError(
            "Zen metadata.json must be an object",
            stage="ZEN",
            evidence=[{"member": "metadata.json"}],
        )
    _validate_manifest(_load_json(members["manifest.json"], "manifest.json"), members)
    content = _load_json(members["content.json"], "content.json")
    if not isinstance(content, list) or len(content) != 1:
        raise ContractError(
            "Zen content.json must contain exactly one sheet",
            stage="ZEN",
            evidence=[{"member": "content.json"}],
        )
    sheet = content[0]
    if not isinstance(sheet, dict) or not isinstance(sheet.get("rootTopic"), dict):
        raise ContractError(
            "Zen sheet must contain one rootTopic object",
            stage="ZEN",
            evidence=[{"member": "content.json"}],
        )
    root = _parse_topic(sheet["rootTopic"], path="content.json.rootTopic")
    return ZenSnapshot(
        root=root,
        source_sha256=snapshot.source_sha256,
        entries=snapshot.entries,
    )


def walk_topics(root: MindmapTopic) -> Iterable[tuple[MindmapTopic, str]]:
    def visit(topic: MindmapTopic, path: str) -> Iterable[tuple[MindmapTopic, str]]:
        yield topic, path
        for index, child in enumerate(topic.children):
            yield from visit(child, f"{path}.children[{index}]")

    yield from visit(root, "rootTopic")
