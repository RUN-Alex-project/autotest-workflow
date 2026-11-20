"""Canonical built-in adapter metadata.

This module intentionally contains metadata only. Adapter probing and routing
behavior belongs to the probe/routing layers; C08 can consume the same table
without creating a second source of adapter IDs or versions.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Iterable, Mapping


ADAPTER_REGISTRY_VERSION: Final = "1.0"


@dataclass(frozen=True, slots=True)
class AdapterMetadata:
    adapter_id: str
    adapter_version: str


BUILTIN_ADAPTERS: Final[tuple[AdapterMetadata, ...]] = (
    AdapterMetadata("pytest", "1.0"),
    AdapterMetadata("gtest", "1.0"),
    AdapterMetadata("uitest", "1.0"),
    AdapterMetadata("hypium_ui", "1.0"),
    AdapterMetadata("node_js", "1.0"),
    AdapterMetadata("js_binding_host", "1.0"),
    AdapterMetadata("jsunit_lite", "1.0"),
    AdapterMetadata("cpptestlite", "1.0"),
    AdapterMetadata("arkts", "1.0"),
    AdapterMetadata("cross_contract", "1.0"),
)

BUILTIN_ADAPTER_IDS: Final[tuple[str, ...]] = tuple(
    item.adapter_id for item in BUILTIN_ADAPTERS
)

ADAPTERS_BY_ID: Final[Mapping[str, AdapterMetadata]] = MappingProxyType(
    {item.adapter_id: item for item in BUILTIN_ADAPTERS}
)


def is_builtin_adapter(adapter_id: str) -> bool:
    return adapter_id in ADAPTERS_BY_ID


def ordered_adapter_ids(adapter_ids: Iterable[str]) -> tuple[str, ...]:
    """Return registered IDs in canonical order, preserving one entry each."""

    selected = set(adapter_ids)
    return tuple(item.adapter_id for item in BUILTIN_ADAPTERS if item.adapter_id in selected)


def adapter_versions_for(adapter_ids: Iterable[str]) -> list[dict[str, str]]:
    ordered = ordered_adapter_ids(adapter_ids)
    return [
        {
            "adapter_id": adapter_id,
            "adapter_version": ADAPTERS_BY_ID[adapter_id].adapter_version,
        }
        for adapter_id in ordered
    ]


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
