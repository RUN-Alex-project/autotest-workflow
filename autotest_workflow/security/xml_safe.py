"""Restricted XML parsing for legacy XMind content."""

from __future__ import annotations

from xml.etree import ElementTree as ET

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from autotest_workflow.contracts.errors import ContractError, SecurityViolation

MAX_XML_DEPTH = 128


def _local_name(tag: object) -> str:
    value = str(tag)
    return value.rsplit("}", 1)[-1]


class _DepthLimitedTreeBuilder(ET.TreeBuilder):
    def __init__(self) -> None:
        super().__init__()
        self.depth = 0

    def start(self, tag: str, attrs: dict[str, str]) -> ET.Element:
        depth = self.depth + 1
        if depth > MAX_XML_DEPTH:
            raise SecurityViolation(
                "legacy XMind XML exceeds the maximum element depth",
                stage="XML",
                evidence=[{"path": "content.xml", "max_depth": MAX_XML_DEPTH}],
            )
        element = super().start(tag, attrs)
        self.depth = depth
        return element

    def end(self, tag: str) -> ET.Element:
        element = super().end(tag)
        self.depth -= 1
        return element


def parse_xml_bytes(
    content: bytes,
    *,
    allowed_root_names: set[str],
    allowed_namespace: str,
) -> ET.Element:
    """Parse XML after rejecting DTD/entity declarations and excessive depth."""

    parser = DefusedET.DefusedXMLParser(
        target=_DepthLimitedTreeBuilder(),
        forbid_dtd=True,
        forbid_entities=True,
        forbid_external=True,
    )
    try:
        root = ET.fromstring(content, parser=parser)
    except SecurityViolation:
        raise
    except DefusedXmlException as exc:
        raise SecurityViolation(
            "XML contains a forbidden DTD, entity, or external construct",
            stage="XML",
            evidence=[{"path": "content.xml", "error": type(exc).__name__}],
        ) from exc
    except (ET.ParseError, LookupError, ValueError, UnicodeError) as exc:
        raise ContractError(
            f"legacy XMind XML is malformed: {exc}",
            stage="XML",
            evidence=[{"path": "content.xml"}],
        ) from exc

    root_name = _local_name(root.tag)
    namespace = root.tag.split("}", 1)[0][1:] if str(root.tag).startswith("{") else ""
    if namespace != allowed_namespace or root_name not in allowed_root_names:
        raise ContractError(
            "legacy XMind XML uses an unsupported root element or namespace",
            stage="XML",
            evidence=[
                {
                    "path": "content.xml",
                    "root": root_name,
                    "namespace": namespace,
                }
            ],
        )
    return root


def serialize_xml(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
