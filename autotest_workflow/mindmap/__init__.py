"""Stable XMind tree, notes, projection, and semantic comparison APIs."""

from __future__ import annotations

from .group_model import (
    MindmapTopic,
    build_group_tree,
    compare_semantic_documents,
    fast_schema_errors,
    load_document_for_mindmap,
    projection_context,
    semantic_document_from_design,
    validate_design_for_mindmap,
)
from .xmind_legacy import read_legacy_xmind
from .xmind_zen import read_zen_xmind

__all__ = [
    "MindmapTopic",
    "build_group_tree",
    "compare_semantic_documents",
    "fast_schema_errors",
    "load_document_for_mindmap",
    "projection_context",
    "read_legacy_xmind",
    "read_zen_xmind",
    "semantic_document_from_design",
    "validate_design_for_mindmap",
]
