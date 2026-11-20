"""Deterministic single-entry routing rules for C08."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


SUPPORT_PRIORITY = {
    "ready": 3,
    "skeleton": 2,
    "unsupported": 1,
    "unknown": 0,
}

MIN_CONFIDENCE = 0.60
MIN_CONFIDENCE_LEAD = 0.10

SINGLE_SURFACES = frozenset(
    {"cli", "native_api", "js_api", "ui", "scenario"}
)


@dataclass(frozen=True, slots=True)
class AdapterRule:
    adapter_id: str
    test_surfaces: frozenset[str]
    execution_targets: frozenset[str]
    runtimes: frozenset[str]
    framework: str
    host_runner: str
    device_runner: str
    host_dependency_mode: str
    device_dependency_mode: str
    hint_aliases: tuple[str, ...] = ()

    def runner_for(self, execution_target: str) -> str:
        return (
            self.device_runner
            if execution_target == "device"
            else self.host_runner
        )

    def dependency_mode_for(self, execution_target: str) -> str:
        return (
            self.device_dependency_mode
            if execution_target == "device"
            else self.host_dependency_mode
        )

    def hint_names(self) -> frozenset[str]:
        return frozenset(
            {
                self.adapter_id.casefold(),
                self.framework.casefold(),
                *(alias.casefold() for alias in self.hint_aliases),
            }
        )


ADAPTER_RULES: tuple[AdapterRule, ...] = (
    AdapterRule(
        adapter_id="pytest",
        test_surfaces=frozenset({"cli", "scenario"}),
        execution_targets=frozenset({"host", "device"}),
        runtimes=frozenset({"generic", "embedded_linux"}),
        framework="pytest",
        host_runner="pytest",
        device_runner="pytest",
        host_dependency_mode="real",
        device_dependency_mode="real",
        hint_aliases=("py.test",),
    ),
    AdapterRule(
        adapter_id="gtest",
        test_surfaces=frozenset({"native_api"}),
        execution_targets=frozenset({"host", "device"}),
        runtimes=frozenset({"embedded_linux"}),
        framework="gtest",
        host_runner="fw_gtest_driver",
        device_runner="on_target_gtest_driver",
        host_dependency_mode="gmock",
        device_dependency_mode="real",
        hint_aliases=("googletest", "google_test", "gtest"),
    ),
    AdapterRule(
        adapter_id="cpptestlite",
        test_surfaces=frozenset({"native_api"}),
        execution_targets=frozenset({"device"}),
        runtimes=frozenset({"openharmony_small"}),
        framework="CppTestLite",
        host_runner="CppTestLite",
        device_runner="xDevice+CppTestLite",
        host_dependency_mode="fake",
        device_dependency_mode="real",
        hint_aliases=("cpptest_lite",),
    ),
    AdapterRule(
        adapter_id="node_js",
        test_surfaces=frozenset({"js_api"}),
        execution_targets=frozenset({"host"}),
        runtimes=frozenset({"generic"}),
        framework="node_js",
        host_runner="node_js_runner",
        device_runner="node_js_runner",
        host_dependency_mode="module_stub",
        device_dependency_mode="real",
        hint_aliases=("node", "nodejs", "jest", "mocha", "vitest"),
    ),
    AdapterRule(
        adapter_id="js_binding_host",
        test_surfaces=frozenset({"js_api"}),
        execution_targets=frozenset({"host"}),
        runtimes=frozenset({"generic"}),
        framework="binding_host",
        host_runner="binding_host_runner",
        device_runner="binding_host_runner",
        host_dependency_mode="fake",
        device_dependency_mode="real",
        hint_aliases=(
            "js_binding",
            "binding_host",
            "jsi",
            "napi",
            "n-api",
        ),
    ),
    AdapterRule(
        adapter_id="jsunit_lite",
        test_surfaces=frozenset({"js_api"}),
        execution_targets=frozenset({"device"}),
        runtimes=frozenset({"openharmony_small"}),
        framework="jsunit_lite",
        host_runner="jsunit_lite",
        device_runner="jsunit_lite+xDevice",
        host_dependency_mode="fake",
        device_dependency_mode="real",
        hint_aliases=("jsunit",),
    ),
    AdapterRule(
        adapter_id="arkts",
        test_surfaces=frozenset({"js_api"}),
        execution_targets=frozenset({"device"}),
        runtimes=frozenset({"openharmony_standard"}),
        framework="hypium",
        host_runner="hypium",
        device_runner="arkxtest+xDevice",
        host_dependency_mode="fake",
        device_dependency_mode="real",
        hint_aliases=("arkxtest", "arkts_api", "@ohos/hypium"),
    ),
    AdapterRule(
        adapter_id="uitest",
        test_surfaces=frozenset({"ui"}),
        execution_targets=frozenset({"device"}),
        runtimes=frozenset({"embedded_linux", "android", "ios"}),
        framework="uitest",
        host_runner="uitest_runner",
        device_runner="uitest_runner",
        host_dependency_mode="real",
        device_dependency_mode="real",
        hint_aliases=("appium", "uiautomator"),
    ),
    AdapterRule(
        adapter_id="hypium_ui",
        test_surfaces=frozenset({"ui"}),
        execution_targets=frozenset({"device"}),
        runtimes=frozenset({"openharmony_standard"}),
        framework="hypium",
        host_runner="UiDriver+hdc",
        device_runner="UiDriver+hdc",
        host_dependency_mode="real",
        device_dependency_mode="real",
        hint_aliases=("hypium_ui", "uidriver", "ui_driver"),
    ),
)

ADAPTER_RULES_BY_ID = {
    rule.adapter_id: rule for rule in ADAPTER_RULES
}


def rules_for_surface(test_surface: object) -> tuple[AdapterRule, ...]:
    if not isinstance(test_surface, str):
        return ()
    return tuple(
        rule
        for rule in ADAPTER_RULES
        if test_surface in rule.test_surfaces
    )


def confidence_for(
    case: Mapping[str, Any],
    rule: AdapterRule,
) -> float:
    """Return a deterministic evidence-shape score in [0, 1].

    Framework hints are deliberately excluded. They are a tie-break input
    only after support status and confidence have been evaluated.
    """

    routing = case.get("routing")
    if not isinstance(routing, Mapping):
        return 0.0

    test_surface = routing.get("test_surface")
    execution_target = routing.get("execution_target")
    runtime = routing.get("runtime")
    if test_surface not in rule.test_surfaces:
        return 0.0

    score = 0.45
    if execution_target in rule.execution_targets:
        score += 0.20
    elif execution_target != "unknown":
        return 0.0
    else:
        score -= 0.20

    if runtime in rule.runtimes:
        score += 0.30
    elif runtime != "unknown":
        return 0.0
    else:
        score -= 0.20

    return round(max(0.0, min(1.0, score)), 2)


def exact_hint_matches(rule: AdapterRule, hint: object) -> bool:
    if not isinstance(hint, str) or not hint.strip():
        return False
    return hint.strip().casefold() in rule.hint_names()


__all__ = [
    "ADAPTER_RULES",
    "ADAPTER_RULES_BY_ID",
    "AdapterRule",
    "MIN_CONFIDENCE",
    "MIN_CONFIDENCE_LEAD",
    "SINGLE_SURFACES",
    "SUPPORT_PRIORITY",
    "confidence_for",
    "exact_hint_matches",
    "rules_for_surface",
]
