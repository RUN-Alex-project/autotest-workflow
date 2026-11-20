"""Modern XMind Zen ZIP/JSON projection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from autotest_workflow.contracts.errors import ContractError
from autotest_workflow.security.archives import (
    SafeZipSnapshot,
    build_deterministic_zip,
    read_safe_zip_snapshot,
)

from .group_model import MindmapTopic, semantic_set_from_topics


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


def write_zen_xmind(root: MindmapTopic, *, generated_at: str) -> bytes:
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
        "creator": {"name": "autotest-workflow", "version": "1.0"},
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
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def _load_json(content: bytes, member: str) -> Any:
    try:
        return json.loads(
            content.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_pairs,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ContractError(
            f"Zen XMind member is invalid JSON: {member}",
            stage="ZEN",
            evidence=[{"member": member}],
        ) from exc


def _plain_note(topic: dict[str, Any]) -> str | None:
    notes = topic.get("notes")
    if not isinstance(notes, dict):
        return None
    plain = notes.get("plain")
    if not isinstance(plain, dict):
        return None
    content = plain.get("content")
    if content is None:
        return None
    if not isinstance(content, str):
        raise ContractError(
            "Zen XMind plain note content must be a string",
            stage="ZEN",
            evidence=[{"path": "/notes/plain/content"}],
        )
    return content


def _parse_topic(
    value: Any,
    *,
    warnings: list[str],
) -> MindmapTopic:
    if not isinstance(value, dict):
        raise ContractError(
            "Zen XMind topic must be an object",
            stage="ZEN",
            evidence=[{"path": "/rootTopic"}],
        )
    node_id = value.get("id")
    title = value.get("title")
    if not isinstance(node_id, str) or not node_id:
        raise ContractError(
            "Zen XMind topic id must be a non-empty string",
            stage="ZEN",
        )
    if not isinstance(title, str):
        raise ContractError(
            "Zen XMind topic title must be a string",
            stage="ZEN",
            evidence=[{"node_id": node_id, "path": "/title"}],
        )
    children_value = value.get("children", {})
    if children_value is None:
        children_value = {}
    if not isinstance(children_value, dict):
        raise ContractError(
            "Zen XMind topic children must be an object",
            stage="ZEN",
            evidence=[{"node_id": node_id, "path": "/children"}],
        )
    attached = children_value.get("attached", [])
    if attached is None:
        attached = []
    if not isinstance(attached, list):
        raise ContractError(
            "Zen XMind attached children must be an array",
            stage="ZEN",
            evidence=[{"node_id": node_id, "path": "/children/attached"}],
        )
    floating = children_value.get("floating", [])
    if floating:
        warnings.append(
            f"ignored {len(floating)} floating topic(s) under {node_id}"
        )
    return MindmapTopic(
        node_id=node_id,
        title=title,
        note=_plain_note(value),
        children=[
            _parse_topic(child, warnings=warnings)
            for child in attached
        ],
    )


def _validate_manifest(manifest: Any, members: dict[str, bytes]) -> None:
    if not isinstance(manifest, dict):
        raise ContractError(
            "Zen XMind manifest.json must be an object",
            stage="ZEN",
            evidence=[{"member": "manifest.json"}],
        )
    entries = manifest.get("file-entries")
    if not isinstance(entries, list):
        raise ContractError(
            "Zen XMind manifest.json file-entries must be an array",
            stage="ZEN",
            evidence=[{"member": "manifest.json"}],
        )
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("full-path"), str):
            raise ContractError(
                "Zen XMind manifest file entry is malformed",
                stage="ZEN",
                evidence=[{"path": f"/file-entries/{index}"}],
            )
        if entry["full-path"] not in members:
            raise ContractError(
                "Zen XMind manifest references a missing member",
                stage="ZEN",
                evidence=[{"path": f"/file-entries/{index}/full-path"}],
            )


def read_zen_xmind(
    source: Path | bytes,
    *,
    allow_draft: bool,
    source_path: Path | None = None,
    source_sha256: str | None = None,
    archive_snapshot: SafeZipSnapshot | None = None,
) -> dict[str, Any]:
    if isinstance(source, Path):
        actual_path = source
    else:
        actual_path = source_path or Path("<memory>.xmind")

    snapshot = archive_snapshot or read_safe_zip_snapshot(source)
    members = dict(snapshot.members)
    detected_entries = list(snapshot.entries)
    digest = source_sha256 or snapshot.source_sha256
    required = {"content.json", "metadata.json", "manifest.json"}
    missing = sorted(required - set(members))
    if missing:
        raise ContractError(
            "Zen XMind archive is missing required members",
            stage="ZEN",
            evidence=[{"missing": missing}],
        )
    metadata = _load_json(members["metadata.json"], "metadata.json")
    if not isinstance(metadata, dict):
        raise ContractError(
            "Zen XMind metadata.json must be an object",
            stage="ZEN",
            evidence=[{"member": "metadata.json"}],
        )
    _validate_manifest(
        _load_json(members["manifest.json"], "manifest.json"),
        members,
    )
    content_value = _load_json(members["content.json"], "content.json")
    if not isinstance(content_value, list) or len(content_value) != 1:
        raise ContractError(
            "Zen XMind content.json must contain exactly one sheet",
            stage="ZEN",
            evidence=[{"member": "content.json"}],
        )
    sheet = content_value[0]
    if not isinstance(sheet, dict) or not isinstance(sheet.get("rootTopic"), dict):
        raise ContractError(
            "Zen XMind sheet must contain a rootTopic object",
            stage="ZEN",
            evidence=[{"member": "content.json"}],
        )
    warnings: list[str] = []
    root = _parse_topic(sheet["rootTopic"], warnings=warnings)
    return semantic_set_from_topics(
        root,
        source_path=actual_path,
        source_sha256=digest,
        source_format="zen",
        detected_entries=detected_entries,
        allow_draft=allow_draft,
        warnings=warnings,
    )
