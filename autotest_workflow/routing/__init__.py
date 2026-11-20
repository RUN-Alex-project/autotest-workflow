"""Deterministic single-entry routing for C08."""

from .engine import build_route_decision, route_cases
from .rules import (
    ADAPTER_RULES,
    ADAPTER_RULES_BY_ID,
    AdapterRule,
    MIN_CONFIDENCE,
    MIN_CONFIDENCE_LEAD,
    SINGLE_SURFACES,
    SUPPORT_PRIORITY,
    confidence_for,
    exact_hint_matches,
    rules_for_surface,
)


__all__ = [
    "ADAPTER_RULES",
    "ADAPTER_RULES_BY_ID",
    "AdapterRule",
    "MIN_CONFIDENCE",
    "MIN_CONFIDENCE_LEAD",
    "SINGLE_SURFACES",
    "SUPPORT_PRIORITY",
    "build_route_decision",
    "confidence_for",
    "exact_hint_matches",
    "route_cases",
    "rules_for_surface",
]
