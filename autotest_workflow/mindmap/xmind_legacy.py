"""Legacy XMind ZIP/XML projection."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from autotest_workflow.contracts.errors import ContractError
from autotest_workflow.security.archives import (
    SafeZipSnapshot,
    build_deterministic_zip,
    read_safe_zip_snapshot,
)
from autotest_workflow.security.xml_safe import parse_xml_bytes, serialize_xml

from .group_model import MindmapTopic, semantic_set_from_topics

CONTENT_NS = "urn:xmind:xmap:xmlns:content:2.0"
META_NS = "urn:xmind:xmap:xmlns:meta:2.0"
MANIFEST_NS = "urn:xmind:xmap:xmlns:manifest:1.0"


def _tag(namespace: str, name: str) -> str:
    return f"{{{namespace}}}{name}"


def _append_topic(
    parent: ET.Element,
    topic: MindmapTopic,
    *,
    generated_at: str,
    root: bool = False,
) -> None:
    attributes = {"id": topic.node_id}
    if root:
        attributes["structure-class"] = "org.xmind.ui.logic.right"
    topic_element = ET.SubElement(parent, _tag(CONTENT_NS, "topic"), attributes)
    ET.SubElement(topic_element, _tag(CONTENT_NS, "title")).text = topic.title
    if topic.note is not None:
        notes = ET.SubElement(topic_element, _tag(CONTENT_NS, "notes"))
        ET.SubElement(notes, _tag(CONTENT_NS, "plain")).text = topic.note
    if topic.children:
        children = ET.SubElement(topic_element, _tag(CONTENT_NS, "children"))
        topics = ET.SubElement(
            children,
            _tag(CONTENT_NS, "topics"),
            {"type": "attached"},
        )
        for child in topic.children:
            _append_topic(topics, child, generated_at=generated_at)


def write_legacy_xmind(root: MindmapTopic, *, generated_at: str) -> bytes:
    ET.register_namespace("", CONTENT_NS)
    content_root = ET.Element(
        _tag(CONTENT_NS, "xmap-content"),
        {
            "modified-by": "autotest-workflow",
            "timestamp": generated_at,
            "version": "2.0",
        },
    )
    sheet = ET.SubElement(
        content_root,
        _tag(CONTENT_NS, "sheet"),
        {
            "id": "sheet-1",
            "modified-by": "autotest-workflow",
            "timestamp": generated_at,
        },
    )
    ET.SubElement(sheet, _tag(CONTENT_NS, "title")).text = "Test Cases"
    _append_topic(sheet, root, generated_at=generated_at, root=True)
    ET.indent(content_root, space="  ")
    content_bytes = serialize_xml(content_root)

    ET.register_namespace("", META_NS)
    meta_root = ET.Element(_tag(META_NS, "meta"), {"version": "2.0"})
    creator = ET.SubElement(meta_root, _tag(META_NS, "Creator"))
    ET.SubElement(creator, _tag(META_NS, "Name")).text = "autotest-workflow"
    ET.SubElement(creator, _tag(META_NS, "Version")).text = "1.0"
    created = ET.SubElement(meta_root, _tag(META_NS, "Create"))
    ET.SubElement(created, _tag(META_NS, "Time")).text = generated_at
    ET.indent(meta_root, space="  ")
    meta_bytes = serialize_xml(meta_root)

    ET.register_namespace("", MANIFEST_NS)
    manifest_root = ET.Element(_tag(MANIFEST_NS, "manifest"))
    ET.SubElement(
        manifest_root,
        _tag(MANIFEST_NS, "file-entry"),
        {"full-path": "content.xml", "media-type": "text/xml"},
    )
    ET.SubElement(
        manifest_root,
        _tag(MANIFEST_NS, "file-entry"),
        {"full-path": "meta.xml", "media-type": "text/xml"},
    )
    ET.indent(manifest_root, space="  ")
    manifest_bytes = serialize_xml(manifest_root)
    return build_deterministic_zip(
        {
            "content.xml": content_bytes,
            "meta.xml": meta_bytes,
            "META-INF/manifest.xml": manifest_bytes,
        }
    )


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    return list(element.findall(_tag(CONTENT_NS, name)))


def _direct_child(element: ET.Element, name: str) -> ET.Element | None:
    return element.find(_tag(CONTENT_NS, name))


def _text(element: ET.Element, name: str, *, required: bool = False) -> str | None:
    child = _direct_child(element, name)
    if child is None or child.text is None:
        if required:
            raise ContractError(
                f"legacy XMind topic is missing <{name}>",
                stage="LEGACY",
            )
        return None
    return child.text


def _parse_topic(element: ET.Element, *, warnings: list[str]) -> MindmapTopic:
    node_id = element.get("id")
    if not node_id:
        raise ContractError(
            "legacy XMind topic is missing id",
            stage="LEGACY",
        )
    title = _text(element, "title", required=True)
    assert title is not None
    note: str | None = None
    notes = _direct_child(element, "notes")
    if notes is not None:
        note = _text(notes, "plain")
    children: list[MindmapTopic] = []
    children_element = _direct_child(element, "children")
    if children_element is not None:
        for topics in _children(children_element, "topics"):
            topic_type = topics.get("type", "attached")
            topic_elements = _children(topics, "topic")
            if topic_type != "attached":
                if topic_elements:
                    warnings.append(
                        f"ignored {len(topic_elements)} {topic_type} topic(s) under {node_id}"
                    )
                continue
            children.extend(
                _parse_topic(child, warnings=warnings)
                for child in topic_elements
            )
    return MindmapTopic(
        node_id=node_id,
        title=title,
        note=note,
        children=children,
    )


def _validate_manifest(content: bytes) -> None:
    root = parse_xml_bytes(
        content,
        allowed_root_names={"manifest"},
        allowed_namespace=MANIFEST_NS,
    )
    entries = root.findall(_tag(MANIFEST_NS, "file-entry"))
    paths = {entry.get("full-path") for entry in entries}
    if not {"content.xml", "meta.xml"} <= paths:
        raise ContractError(
            "legacy XMind manifest does not declare content.xml and meta.xml",
            stage="LEGACY",
        )


def read_legacy_xmind(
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
    if "content.xml" not in members:
        raise ContractError(
            "legacy XMind archive is missing content.xml",
            stage="LEGACY",
        )
    content_root = parse_xml_bytes(
        members["content.xml"],
        allowed_root_names={"xmap-content"},
        allowed_namespace=CONTENT_NS,
    )
    required = {"meta.xml", "META-INF/manifest.xml"}
    missing = sorted(required - set(members))
    if missing:
        raise ContractError(
            "legacy XMind archive is missing required members",
            stage="LEGACY",
            evidence=[{"missing": missing}],
        )
    meta_root = parse_xml_bytes(
        members["meta.xml"],
        allowed_root_names={"meta"},
        allowed_namespace=META_NS,
    )
    if meta_root.get("version") != "2.0":
        raise ContractError(
            "legacy XMind meta.xml must use version 2.0",
            stage="LEGACY",
        )
    _validate_manifest(members["META-INF/manifest.xml"])
    sheets = _children(content_root, "sheet")
    if len(sheets) != 1:
        raise ContractError(
            "legacy XMind content.xml must contain exactly one sheet",
            stage="LEGACY",
        )
    root_topics = _children(sheets[0], "topic")
    if len(root_topics) != 1:
        raise ContractError(
            "legacy XMind sheet must contain exactly one root topic",
            stage="LEGACY",
        )
    warnings: list[str] = []
    root = _parse_topic(root_topics[0], warnings=warnings)
    return semantic_set_from_topics(
        root,
        source_path=actual_path,
        source_sha256=digest,
        source_format="legacy",
        detected_entries=detected_entries,
        allow_draft=allow_draft,
        warnings=warnings,
    )
