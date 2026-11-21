from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import pytest

from autotest_workflow.adapters.cpptestlite_adapter import CppTestLiteAdapter
from autotest_workflow.adapters.gtest_adapter import GTestAdapter
from autotest_workflow.adapters.registry import (
    ADAPTER_REGISTRY_VERSION,
)
from autotest_workflow.adapters.uitest_adapter import UITestAdapter
from autotest_workflow.probe.repository import (
    preferred_test_node_ids,
    probe_repository,
)


pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL_PROBE_ROOT = (
    ROOT
    / ".hi-super-dev"
    / "sdd"
    / "evidence"
    / "2026-11-21"
    / "review-fix"
    / "final-review-red"
    / "probes"
)
PROBE_OUTPUT_PREFIX = "c10-c12-final-five-probes"
FORBIDDEN_PROBE_ROOTS = (
    ROOT / ".hi-super-dev" / "sdd" / "evidence",
    ROOT / "evidence",
)
WS_ROOT = Path(r"D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light")
HOST_ROOT = WS_ROOT / "tools" / "test-fw-gtest"
DEVICE_ROOT = WS_ROOT / "test-cases-ai-light"
OH_ROOT = (
    Path(r"D:\jiangsongrun\Test\轻智能2.0\openharmony\接口测试穿刺")
    / "reference-sources"
)
UI_ROOT = DEVICE_ROOT

HOST_CMAKE = HOST_ROOT / "cpp" / "CMakeLists.txt"
DEVICE_CMAKE = DEVICE_ROOT / "CMakeLists.txt"
CPP_SOURCE = (
    OH_ROOT
    / "test"
    / "xts"
    / "acts"
    / "startup_lite"
    / "syspara_posix"
    / "src"
    / "ParameterTest.cpp"
)
CPP_BUILD = (
    OH_ROOT
    / "test"
    / "xts"
    / "acts"
    / "startup_lite"
    / "syspara_posix"
    / "BUILD.gn"
)
CPP_TEST_JSON = (
    OH_ROOT
    / "test"
    / "xts"
    / "acts"
    / "startup_lite"
    / "syspara_posix"
    / "Test.json"
)
XDEVICE_DRIVER = (
    OH_ROOT
    / "test"
    / "testfwk"
    / "xdevice"
    / "plugins"
    / "ohos"
    / "src"
    / "ohos"
    / "drivers"
    / "cpp_driver_lite.py"
)

HOST_NODE = "cpp/examples/smoke_test.cpp::SmokeTest.FixtureRuns"
DEVICE_NODE = (
    "cases_gtest/audio_interface_test.cpp::"
    "AcapDevTest.deinit_while_started_auto_stops_returns_success"
)
CPP_FIXTURE = "ParameterTest"
CPP_CASE = "SUB_START_Para_Setting_Legal_0010"
CPP_NODE = (
    "test/xts/acts/startup_lite/syspara_posix/src/"
    f"ParameterTest.cpp::{CPP_FIXTURE}.{CPP_CASE}"
)
UI_NODE = (
    "cases_pytest/test_lvgl_gui.py::"
    "TestLvglGuiCpu::test_01_lvgl_cpu_below_threshold"
)
UNKNOWN_REVISION = "UNKNOWN-REFERENCE-SOURCES-NO-GIT"
DEVICE_RUN_ID = "RUN-C11-GTEST-REAL-STATIC"
CPP_RUN_ID = "RUN-C11-CPPTESTLITE-REAL-NOGIT"


@dataclass(frozen=True)
class RealProbeSession:
    artifacts_root: Path
    probes: dict[str, dict[str, Any]]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            value,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def _case(
    *,
    case_id: str,
    surface: str,
    target: str,
    runtime: str,
    framework: str,
    node_id: str,
    source_file: str,
    revision: str | None,
    expected_cases: list[str] | None = None,
    known_cases: list[str] | None = None,
    target_object: Mapping[str, Any] | None = None,
    test_data_extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    test_data: dict[str, Any] = {
        "repository_revision": revision,
        "node_id": node_id,
        "source_file": source_file,
        "default_work_dir": ".hi-super-dev/sdd/evidence/integration-probe",
    }
    if expected_cases is not None:
        test_data["expected_cases"] = expected_cases
    if known_cases is not None:
        test_data["known_cases"] = known_cases
    if test_data_extra is not None:
        test_data.update(test_data_extra)
    selected = {
        "id": case_id,
        "automation_status": "automatable",
        "routing": {
            "test_surface": surface,
            "execution_target": target,
            "runtime": runtime,
            "framework_hint": framework,
        },
        "target_object": {
            "kind": "test_node",
            "identifier": case_id,
            "relative_path": source_file,
        },
        "test_data": test_data,
        "required_verification_level": "L2" if target == "host" else "L3",
    }
    if target_object is not None:
        selected["target_object"].update(target_object)
    return selected


def _cases() -> dict[str, dict[str, Any]]:
    return {
        "host": _case(
            case_id="TC_C10_REAL_PRODUCER_HOST",
            surface="native_api",
            target="host",
            runtime="embedded_linux",
            framework="gtest",
            node_id=HOST_NODE,
            source_file="cpp/examples/smoke_test.cpp",
            revision="c0a5cc554f53a835858a7de968d957916052eb35",
            expected_cases=[
                "SmokeTest.FixtureRuns",
                "SmokeTest.StringContains",
            ],
        ),
        "device": _case(
            case_id="TC_C11_REAL_PRODUCER_DEVICE",
            surface="native_api",
            target="device",
            runtime="embedded_linux",
            framework="gtest",
            node_id=DEVICE_NODE,
            source_file="cases_gtest/audio_interface_test.cpp",
            revision="39d3555490698cf3c43e8dc67d54e31743d6036a",
            expected_cases=[
                "AcapDevTest.deinit_while_started_auto_stops_returns_success",
            ],
            target_object={
                "kind": "arm_gtest_binary",
                "identifier": "audio_interface_test",
                "relative_path": "build/arm/bin/audio_interface_test",
            },
            test_data_extra={
                "device_id_masked": "CV610-****-REAL-C11",
                "serial": "COM-C11-REAL-CONTROLLED",
                "nfs_dir": "nfs",
                "nfs_mount": "192.0.2.11:/export",
                "run_id": DEVICE_RUN_ID,
            },
        ),
        "cpptestlite": _case(
            case_id="TC_C11_REAL_PRODUCER_CPPTESTLITE",
            surface="native_api",
            target="device",
            runtime="openharmony_small",
            framework="CppTestLite",
            node_id=CPP_NODE,
            source_file=(
                "test/xts/acts/startup_lite/syspara_posix/src/"
                "ParameterTest.cpp"
            ),
            revision=UNKNOWN_REVISION,
            known_cases=[CPP_CASE],
            target_object={
                "kind": "cpptestlite_suite",
                "identifier": "ActsParameterTest",
                "relative_path": (
                    "test/xts/acts/startup_lite/syspara_posix/BUILD.gn"
                ),
            },
            test_data_extra={
                "suite_name": "ActsParameterTest",
                "xml_fixture_name": CPP_FIXTURE,
                "product_name": "ipcamera",
                "device_kernel": "liteos",
                "device_id_masked": "OH-SMALL-****-REAL-C11",
                "xdevice_entry": (
                    "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/"
                    "cpp_driver_lite.py"
                ),
                "run_id": CPP_RUN_ID,
            },
        ),
        "uitest": _case(
            case_id="TC_GUI_034",
            surface="ui",
            target="device",
            runtime="embedded_linux",
            framework="uitest",
            node_id=UI_NODE,
            source_file="cases_pytest/test_lvgl_gui.py",
            revision="39d3555490698cf3c43e8dc67d54e31743d6036a",
        ),
    }


@pytest.fixture(scope="session")
def real_probe_session(
    tmp_path_factory: pytest.TempPathFactory,
) -> RealProbeSession:
    cases = _cases()
    artifacts_root = tmp_path_factory.mktemp(PROBE_OUTPUT_PREFIX).resolve()
    pytest_base = tmp_path_factory.getbasetemp().resolve()
    assert artifacts_root.is_relative_to(pytest_base), artifacts_root
    assert artifacts_root != HISTORICAL_PROBE_ROOT.resolve()
    assert all(
        not artifacts_root.is_relative_to(path.resolve())
        for path in FORBIDDEN_PROBE_ROOTS
    )
    inputs = {
        "host": HOST_ROOT,
        "device": DEVICE_ROOT,
        "cpptestlite": OH_ROOT,
        "uitest": UI_ROOT,
    }
    result: dict[str, dict[str, Any]] = {}
    for adapter_id in ("host", "device", "cpptestlite", "uitest"):
        probes = preferred_test_node_ids([cases[adapter_id]])
        assert probes == [cases[adapter_id]["test_data"]["node_id"]]
        selected_adapter = "gtest" if adapter_id in {"host", "device"} else adapter_id
        probe = probe_repository(
            inputs[adapter_id],
            [selected_adapter],
            preferred_nodes=probes,
            max_files=5000,
            max_file_bytes=2 * 1024 * 1024,
            timeout_seconds=300,
        )
        _write_json(artifacts_root / f"{adapter_id}-probe.json", probe)
        result[adapter_id] = probe
    return RealProbeSession(artifacts_root=artifacts_root, probes=result)


@pytest.fixture(scope="session")
def real_probes(
    real_probe_session: RealProbeSession,
) -> dict[str, dict[str, Any]]:
    return real_probe_session.probes


def test_real_probe_fixture_uses_unique_temporary_artifacts_directory(
    real_probe_session: RealProbeSession,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    artifacts_root = real_probe_session.artifacts_root
    assert artifacts_root.is_dir()
    assert artifacts_root.name.startswith(PROBE_OUTPUT_PREFIX)
    assert artifacts_root.is_relative_to(
        tmp_path_factory.getbasetemp().resolve()
    )
    assert artifacts_root != HISTORICAL_PROBE_ROOT.resolve()
    assert all(
        not artifacts_root.is_relative_to(path.resolve())
        for path in FORBIDDEN_PROBE_ROOTS
    )
    probe_files = sorted(artifacts_root.glob("*-probe.json"))
    assert [path.name for path in probe_files] == [
        "cpptestlite-probe.json",
        "device-probe.json",
        "host-probe.json",
        "uitest-probe.json",
    ]
    assert all(path.is_relative_to(artifacts_root) for path in probe_files)
    assert all(path.is_file() for path in probe_files)


def _capability(
    probe: Mapping[str, Any],
    adapter_id: str,
) -> Mapping[str, Any]:
    matches = [
        item
        for item in probe.get("capabilities", [])
        if isinstance(item, Mapping) and item.get("adapter_id") == adapter_id
    ]
    assert len(matches) == 1, matches
    return matches[0]


def _evidence_records(
    capability: Mapping[str, Any],
) -> list[Mapping[str, Any]]:
    records: list[Mapping[str, Any]] = []
    for section in (
        "implementation_evidence",
        "golden_samples",
        "execution_entries",
        "runtime_evidence",
        "device_evidence",
        "evidence_refs",
    ):
        values = capability.get(section)
        if isinstance(values, list):
            records.extend(
                item for item in values if isinstance(item, Mapping)
            )
    return records


def _assert_file_evidence(
    capability: Mapping[str, Any],
    *,
    root: Path,
    path: Path,
) -> None:
    relative = path.relative_to(root).as_posix()
    matches = [
        record
        for record in _evidence_records(capability)
        if record.get("relative_path") == relative
    ]
    assert matches, relative
    assert {record.get("sha256") for record in matches} == {_sha256(path)}


def _context(
    tmp_path: Path,
    *,
    probe: Mapping[str, Any],
    case: Mapping[str, Any],
    adapter_id: str,
) -> dict[str, Any]:
    selected = copy.deepcopy(dict(_capability(probe, adapter_id)))
    repository = copy.deepcopy(dict(probe))
    run_root = tmp_path / "run"
    run_root.mkdir(parents=True)
    design_path = _write_json(tmp_path / "design_interface.json", case)
    test_cases_path = _write_json(
        tmp_path / "test_cases.json",
        {"test_cases": [case]},
    )
    repository["source_design_path"] = str(design_path)
    repository["source_design_sha256"] = _sha256(design_path)
    repository["source_test_cases_path"] = str(test_cases_path)
    repository["source_test_cases_sha256"] = _sha256(test_cases_path)
    probe_path = _write_json(tmp_path / "probe.json", repository)
    routing = case["routing"]
    runner = {
        "gtest": (
            "on_target_gtest_driver"
            if routing["execution_target"] == "device"
            else "fw_gtest_driver"
        ),
        "cpptestlite": "xDevice+CppTestLite",
        "uitest": "uitest_runner",
    }[adapter_id]
    route = {
        "adapter_id": adapter_id,
        "test_surface": routing["test_surface"],
        "execution_target": routing["execution_target"],
        "runtime": routing["runtime"],
        "framework": routing["framework_hint"],
        "runner": runner,
        "dependency_mode": "real",
        "support_status": selected["support_status"],
    }
    refs = [
        item["evidence_id"]
        for item in selected.get("evidence_refs", [])
        if isinstance(item, Mapping) and isinstance(item.get("evidence_id"), str)
    ]
    route_case = {
        "case_id": case["id"],
        "decision": "routed",
        "adapter_id": adapter_id,
        "route_kind": "single",
        "route": route,
        "routes_by_side": None,
        "comparison": None,
        "support_status": selected["support_status"],
        "evidence_refs": refs,
        "reason_codes": [f"{adapter_id}_real_probe"],
        "required_inputs": [],
        "errors": [],
    }
    decision = {
        "schema_version": "1.0",
        "source_design_sha256": repository["source_design_sha256"],
        "source_test_cases_sha256": repository["source_test_cases_sha256"],
        "source_probe_sha256": _sha256(probe_path),
        "adapter_registry_version": ADAPTER_REGISTRY_VERSION,
        "source_document_status": "final",
        "validation_mode": "formal",
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "assumptions": [],
        "open_items": [],
        "cases": [route_case],
        "summary": {
            "total": 1,
            "routed": 1,
            "capability_gap": 0,
            "blocked": 0,
        },
        "generated_at": "2026-11-21T00:00:00Z",
    }
    decision_path = _write_json(tmp_path / "route_decision.json", decision)
    repository_meta = repository["repository"]
    current_head = repository_meta["git_head"]
    if adapter_id == "cpptestlite" and repository_meta.get("git_available") is False:
        current_head = UNKNOWN_REVISION
    return {
        "case": copy.deepcopy(dict(case)),
        "route_kind": "single",
        "route": route,
        "routes_by_side": None,
        "comparison": None,
        "route_decision": decision,
        "route_decision_path": str(decision_path),
        "probe_path": str(probe_path),
        "current_repository_head": current_head,
        "current_repository_status_digest": repository["repository"][
            "status_digest"
        ],
        "run_root": str(run_root),
        "capability": selected,
        "repository": repository,
    }


@pytest.mark.parametrize(
    ("probe_key", "repository_root", "cmake_path"),
    [
        ("host", HOST_ROOT, HOST_CMAKE),
        ("device", DEVICE_ROOT, DEVICE_CMAKE),
    ],
    ids=["host", "device"],
)
def test_real_gtest_capabilities_evidence_tracked_cmake_sources(
    real_probes: dict[str, dict[str, Any]],
    probe_key: str,
    repository_root: Path,
    cmake_path: Path,
) -> None:
    capability = _capability(real_probes[probe_key], "gtest")
    _assert_file_evidence(
        capability,
        root=repository_root,
        path=cmake_path,
    )


def test_real_c07_host_probe_reaches_adapter_with_cmake_and_plan(
    real_probes: dict[str, dict[str, Any]],
    tmp_path: Path,
) -> None:
    case = _cases()["host"]
    probe = real_probes["host"]
    capability = _capability(probe, "gtest")
    adapter = GTestAdapter()
    selected = adapter.probe(probe)
    assert selected == capability
    assert selected["support_status"] == "ready", selected
    nodes = {
        item.get("node_id")
        for item in selected["golden_samples"]
        if isinstance(item, Mapping)
    }
    assert nodes == {"SmokeTest.FixtureRuns", "SmokeTest.StringContains"}

    plan = adapter.verification_plan(
        _context(
            tmp_path,
            probe=probe,
            case=case,
            adapter_id="gtest",
        )
    )
    assert plan
    assert [step["level"] for step in plan] == ["L1", "L2", "L2", "L2"]
    assert any(
        "--gtest_filter=SmokeTest.FixtureRuns:SmokeTest.StringContains"
        in step["argv"]
        for step in plan
    )


def test_real_gtest_device_is_static_ready_with_source_samples(
    real_probes: dict[str, dict[str, Any]],
) -> None:
    probe = real_probes["device"]
    capability = _capability(probe, "gtest")
    assert capability["support_status"] == "ready", capability
    assert capability["missing"] == [], capability
    assert all(
        item.get("availability") == "not_verified"
        for item in capability["runtime_evidence"]
        if isinstance(item, Mapping)
    )
    sample_nodes = {
        item.get("node_id")
        for item in capability["golden_samples"]
        if isinstance(item, Mapping)
    }
    assert sample_nodes
    assert all(
        isinstance(node, str) and node.count(".") == 1
        for node in sample_nodes
    )
    assert {
        item.get("relative_path")
        for item in capability["golden_samples"]
        if isinstance(item, Mapping)
    } == {"cases_gtest/audio_interface_test.cpp"}
    assert all(
        ".cpp" in str(item.get("relative_path"))
        for item in capability["golden_samples"]
        if isinstance(item, Mapping)
    )


def test_real_gtest_device_selects_build_gtest_not_bootstrap(
    real_probes: dict[str, dict[str, Any]],
) -> None:
    capability = _capability(real_probes["device"], "gtest")
    entries = [
        item
        for item in capability["execution_entries"]
        if isinstance(item, Mapping)
    ]
    assert any(
        item.get("relative_path") == "scripts/build-gtest.sh"
        for item in entries
    )
    assert not any(
        item.get("relative_path") == "scripts/bootstrap.sh"
        for item in entries
    )
    build_entry = next(
        item
        for item in entries
        if item.get("relative_path") == "scripts/build-gtest.sh"
    )
    assert build_entry["argv"] == ["bash", "scripts/build-gtest.sh"]


def test_real_gtest_device_producer_reaches_plan_with_target_binary(
    real_probes: dict[str, dict[str, Any]],
    tmp_path: Path,
) -> None:
    case = _cases()["device"]
    probe = real_probes["device"]
    capability = _capability(probe, "gtest")
    sample_nodes = {
        item.get("node_id")
        for item in capability["golden_samples"]
        if isinstance(item, Mapping)
    }
    case["test_data"]["expected_cases"] = sorted(sample_nodes)
    adapter = GTestAdapter()
    context = _context(
        tmp_path,
        probe=probe,
        case=case,
        adapter_id="gtest",
    )
    required = adapter.required_inputs(case)
    assert _semantic(required, ("device", "serial", "nfs", "runner"))
    plan = adapter.verification_plan(context)
    assert [step["level"] for step in plan] == ["L1", "L2", "L3"], plan
    l2 = plan[1]
    binary_artifact = "build-arm/bin/audio_interface_test"
    assert binary_artifact in l2["artifacts"]
    assert not any(
        artifact.endswith(".cpp")
        for step in plan
        for artifact in step["artifacts"]
    )
    l3 = plan[2]
    binary = Path(l3["argv"][l3["argv"].index("--binary") + 1])
    assert binary.name == "audio_interface_test"
    assert binary.suffix != ".cpp"
    assert [
        l3["argv"][index + 1]
        for index, value in enumerate(l3["argv"])
        if value == "--case"
    ] == sorted(sample_nodes)


def test_real_cpptestlite_is_static_ready_without_l3(
    real_probes: dict[str, dict[str, Any]],
) -> None:
    assert CPP_SOURCE.is_file(), CPP_SOURCE
    assert _sha256(CPP_SOURCE) == (
        "a5d93767df22804bb291d8a124042953"
        "a1ea8251711c8e873abc5fefc8ac91ca"
    )
    capability = _capability(real_probes["cpptestlite"], "cpptestlite")
    samples = capability["golden_samples"]
    assert samples
    assert samples[0]["relative_path"] == (
        "test/xts/acts/startup_lite/syspara_posix/src/ParameterTest.cpp"
    )
    assert samples[0]["node_id"] == f"{CPP_FIXTURE}.{CPP_CASE}"
    assert capability["support_status"] == "ready", capability
    assert capability["missing"] == [], capability
    assert all(
        item.get("availability") == "not_verified"
        for item in capability["runtime_evidence"]
        if isinstance(item, Mapping)
    )
    repository = real_probes["cpptestlite"]["repository"]
    assert repository["git_available"] is False
    assert repository["git_head"] is None
    assert repository["branch"] is None
    assert repository["dirty"] is False
    assert isinstance(repository["status_digest"], str)
    _assert_file_evidence(capability, root=OH_ROOT, path=CPP_SOURCE)
    _assert_file_evidence(capability, root=OH_ROOT, path=CPP_BUILD)
    _assert_file_evidence(capability, root=OH_ROOT, path=CPP_TEST_JSON)
    _assert_file_evidence(capability, root=OH_ROOT, path=XDEVICE_DRIVER)


def test_real_cpptestlite_uses_xdevice_cli_not_driver_script(
    real_probes: dict[str, dict[str, Any]],
) -> None:
    capability = _capability(real_probes["cpptestlite"], "cpptestlite")
    driver_entries = [
        item
        for item in capability["execution_entries"]
        if isinstance(item, Mapping)
        and item.get("relative_path")
        == XDEVICE_DRIVER.relative_to(OH_ROOT).as_posix()
    ]
    assert len(driver_entries) == 1, driver_entries
    entry = driver_entries[0]
    assert entry["argv"] == [
        "python",
        "-m",
        "xdevice",
        "run",
        "acts",
        "-l",
        "ActsParameterTest",
    ]
    assert entry["argv"][-1] == "ActsParameterTest"
    assert not any(
        Path(value).name == "cpp_driver_lite.py"
        for value in entry["argv"]
    )


def test_real_cpptestlite_no_git_probe_reaches_controlled_ready_plan(
    real_probes: dict[str, dict[str, Any]],
    tmp_path: Path,
) -> None:
    case = _cases()["cpptestlite"]
    probe = real_probes["cpptestlite"]
    capability = _capability(probe, "cpptestlite")
    adapter = CppTestLiteAdapter()
    context = _context(
        tmp_path,
        probe=probe,
        case=case,
        adapter_id="cpptestlite",
    )
    repository = context["repository"]["repository"]
    assert repository["git_available"] is False
    assert repository["git_head"] is None
    assert context["current_repository_head"] == UNKNOWN_REVISION
    assert context["current_repository_status_digest"] == repository[
        "status_digest"
    ]
    assert case["test_data"]["repository_revision"] == UNKNOWN_REVISION
    plan = adapter.verification_plan(context)
    assert [step["level"] for step in plan] == ["L1", "L2", "L3"], plan
    l3 = plan[2]
    assert l3["argv"] == [
        "python",
        "-m",
        "xdevice",
        "run",
        "acts",
        "-l",
        "ActsParameterTest",
    ]
    assert "reports/result/ActsParameterTest.xml" in l3["artifacts"]
    assert capability["support_status"] == "ready"
    assert any(
        record.get("relative_path")
        == XDEVICE_DRIVER.relative_to(OH_ROOT).as_posix()
        for record in capability["execution_entries"]
        if isinstance(record, Mapping)
    )


def test_real_ui_probe_remains_capability_gap_without_ready_synthesis(
    real_probes: dict[str, dict[str, Any]],
    tmp_path: Path,
) -> None:
    probe = real_probes["uitest"]
    case = _cases()["uitest"]
    capability = _capability(probe, "uitest")
    adapter = UITestAdapter()
    assert capability["support_status"] == "skeleton", capability
    assert set(capability["missing"]) == {
        "UI test implementation or helper source",
        "UI executable test sample",
        "statically supported UI runner entry",
    }
    match = adapter.match(case, probe)
    assert match["matched"] is False, match
    context = _context(
        tmp_path,
        probe=probe,
        case=case,
        adapter_id="uitest",
    )
    assert adapter.verification_plan(context) == []


def _semantic(value: object, tokens: tuple[str, ...]) -> bool:
    text = json.dumps(value, ensure_ascii=True).casefold()
    return all(token in text for token in tokens)
