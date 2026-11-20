"""Built-in adapter metadata."""

from __future__ import annotations

from .registry import (
    ADAPTERS_BY_ID,
    ADAPTER_REGISTRY_VERSION,
    AdapterMetadata,
    BUILTIN_ADAPTERS,
    BUILTIN_ADAPTER_IDS,
    adapter_versions_for,
    is_builtin_adapter,
    ordered_adapter_ids,
)

__all__ = [
    "ADAPTERS_BY_ID",
    "ADAPTER_REGISTRY_VERSION",
    "AdapterMetadata",
    "BUILTIN_ADAPTERS",
    "BUILTIN_ADAPTER_IDS",
    "adapter_versions_for",
    "is_builtin_adapter",
    "ordered_adapter_ids",
]
