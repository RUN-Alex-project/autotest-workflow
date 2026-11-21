from __future__ import annotations

import copy
import hashlib
import importlib
import inspect
import json
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import pytest

from autotest_workflow.adapters.base import (
    AdapterMatch,
    AdapterResultRequired,
    ImplementationRules,
    RequiredInput,
    VerificationStep,
)
from autotest_workflow.adapters.registry import (
    ADAPTER_REGISTRY_VERSION,
    ADAPTERS_BY_ID,
)
from autotest_workflow.contracts.validation import get_schema_repository
from autotest_workflow.routing.rules import (
    ADAPTER_RULES_BY_ID,
    confidence_for,
)


pytestmark = pytest.mark.integration


ROOT = Path(__file__).resolve().parents[2]
ADAPTER_PATH = ROOT / "autotest_workflow" / "adapters" / "gtest_adapter.py"
ADAPTER_MODULE = "autotest_workflow.adapters.gtest_adapter"

WS_ROOT = Path(
    r"D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light"
)
TEST_CASES_ROOT = WS_ROOT / "test-cases-ai-light"
SMOKE_ROOT = WS_ROOT / "tools" / "test-fw-gtest"
SMOKE_SOURCE = SMOKE_ROOT / "cpp" / "examples" / "smoke_test.cpp"
SMOKE_CMAKE = SMOKE_ROOT / "cpp" / "CMakeLists.txt"
ARM_BINARY = (
    TEST_CASES_ROOT / "build" / "arm" / "bin" / "audio_interface_test"
)
ARM_SOURCE = TEST_CASES_ROOT / "cases_gtest" / "audio_interface_test.cpp"
OTHER_ARM_SOURCE = (
    TEST_CASES_ROOT / "cases_gtest" / "audio_spc003b010_board_test.cpp"
)
ARM_CMAKE = TEST_CASES_ROOT / "CMakeLists.txt"
DEVICE_BUILD_SCRIPT = TEST_CASES_ROOT / "scripts" / "build-gtest.sh"
ONTARGET_DRIVER = (
    SMOKE_ROOT / "python" / "fw_gtest_driver" / "ontarget.py"
)
C10_BUILD_CACHE = (
    ROOT
    / ".hi-super-dev"
    / "sdd"
    / "evidence"
    / "2026-11-21"
    / "c10"
    / "build-host"
    / "CMakeCache.txt"
)

HOST_REVISION = "c0a5cc554f53a835858a7de968d957916052eb35"
DEVICE_REVISION = "39d3555490698cf3c43e8dc67d54e31743d6036a"
EXPECTED_HASHES = {
    "smoke_source": (
        "3cb3ec8be7df8073e6fc61bac8d2c061811784afe89bc24dd655bda5a3fcc70a"
    ),
    "smoke_cmake": (
        "100108f2b9eaae4278b77ca9a970cd23e5966e58fccee5d7e2df94ff7c2673aa"
    ),
    "arm_binary": (
        "acd2ef7c7bb0b4b4b453347e66816f64ab9b90ddc080228c57cbf61ef8a64a63"
    ),
}
HOST_CASES = ("SmokeTest.FixtureRuns", "SmokeTest.StringContains")
DEVICE_CASE = "AcapTest.init_null_attr_returns_enullptr"
DEVICE_CASES = (
    DEVICE_CASE,
    "AcapTest.deinit_while_started_auto_stops_returns_success",
)
RUN_STARTED = "2026-11-21T08:00:00Z"
RUN_FINISHED = "2026-11-21T08:00:10Z"
RUN_ID = "RUN-C10-GTEST-HOST"
ENVIRONMENT_FINGERPRINT = "f" * 64
DEVICE_SERIAL = "COM-C11-CONTROLLED"
DEVICE_NFS_MOUNT = "192.0.2.10:/export"
VALID_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<testsuites tests="2" failures="0" errors="0" disabled="0">\n'
    '  <testsuite name="SmokeTest" tests="2" failures="0" errors="0">\n'
    '    <testcase classname="SmokeTest" name="FixtureRuns" '
    'file="examples/smoke_test.cpp" time="0.001" />\n'
    '    <testcase classname="SmokeTest" name="StringContains" '
    'file="examples/smoke_test.cpp" time="0.001" />\n'
    "  </testsuite>\n"
    "</testsuites>\n"
)
VALID_DEVICE_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<testsuites tests="2" failures="0" errors="0" disabled="0">\n'
    '  <testsuite name="AcapTest" tests="2" failures="0" errors="0">\n'
    '    <testcase classname="AcapTest" '
    'name="init_null_attr_returns_enullptr" time="0.001" />\n'
    '    <testcase classname="AcapTest" '
    'name="deinit_while_started_auto_stops_returns_success" '
    'time="0.001" />\n'
    "  </testsuite>\n"
    "</testsuites>\n"
)


def _host_xml_with_summary(
    location: str,
    attribute: str,
    value: int,
) -> str:
    root_summary = {
        "tests": len(HOST_CASES),
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "disabled": 0,
    }
    suite_summary = {
        "tests": len(HOST_CASES),
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "disabled": 0,
    }
    if location == "root":
        selected = root_summary
    elif location == "suite":
        selected = suite_summary
    else:
        raise AssertionError(location)
    selected[attribute] = value
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<testsuites tests="{root_summary["tests"]}" '
        f'failures="{root_summary["failures"]}" '
        f'errors="{root_summary["errors"]}" '
        f'skipped="{root_summary["skipped"]}" '
        f'disabled="{root_summary["disabled"]}">\n'
        '  <testsuite name="SmokeTest" '
        f'tests="{suite_summary["tests"]}" '
        f'failures="{suite_summary["failures"]}" '
        f'errors="{suite_summary["errors"]}" '
        f'skipped="{suite_summary["skipped"]}" '
        f'disabled="{suite_summary["disabled"]}">\n'
        '    <testcase classname="SmokeTest" name="FixtureRuns" />\n'
        '    <testcase classname="SmokeTest" name="StringContains" />\n'
        "  </testsuite>\n"
        "</testsuites>\n"
    )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write(path: Path, content: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8", newline="\n")
    else:
        path.write_bytes(content)
    return path


def _json(path: Path, payload: Mapping[str, Any]) -> Path:
    return _write(
        path,
        json.dumps(
            payload,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )


def _load_adapter_class() -> type[Any]:
    if not ADAPTER_PATH.is_file():
        pytest.fail(
            "production-missing: "
            "autotest_workflow/adapters/gtest_adapter.py does not exist",
            pytrace=False,
        )
    try:
        module = importlib.import_module(ADAPTER_MODULE)
    except ModuleNotFoundError as exc:
        pytest.fail(
            "production-import-dependency-missing: "
            f"{exc.name!r}; this is not classified as missing production",
            pytrace=False,
        )
    adapter_class = getattr(module, "GTestAdapter", None)
    if adapter_class is None:
        pytest.fail(
            "production-missing: GTestAdapter is not exported",
            pytrace=False,
        )
    return adapter_class


@pytest.fixture
def gtest_adapter() -> Any:
    return _load_adapter_class()()


def _required_keys(typed_dict: type[Any]) -> set[str]:
    return set(typed_dict.__required_keys__)


def _string_list(value: object) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, str) for item in value
    )


def _semantic_text(value: object) -> str:
    if isinstance(value, (set, frozenset)):
        value = sorted(value)
    rendered = json.dumps(value, ensure_ascii=True, sort_keys=True).casefold()
    return re.sub(r"[^a-z0-9]+", " ", rendered)


def _has_any(value: object, tokens: Sequence[str]) -> bool:
    text = _semantic_text(value)
    return any(
        re.search(
            rf"(?<![a-z0-9])"
            rf"{re.escape(re.sub(r'[^a-z0-9]+', ' ', token.casefold()).strip())}"
            rf"(?![a-z0-9])",
            text,
        )
        for token in tokens
    )


def _evidence(
    evidence_id: str,
    path: Path,
    *,
    repository_root: Path,
    kind: str,
    **extra: Any,
) -> dict[str, Any]:
    assert path.is_file(), path
    return {
        "evidence_id": evidence_id,
        "relative_path": path.relative_to(repository_root).as_posix(),
        "sha256": _sha256_file(path),
        "size_bytes": path.stat().st_size,
        "kind": kind,
        "executed": False,
        **extra,
    }


def _host_case() -> dict[str, Any]:
    return {
        "id": "TC_C10_GTEST_HOST_SMOKE",
        "automation_status": "automatable",
        "routing": {
            "test_surface": "native_api",
            "execution_target": "host",
            "runtime": "embedded_linux",
            "framework_hint": "gtest",
        },
        "target_object": {
            "kind": "gtest_binary",
            "identifier": "smoke_test",
            "relative_path": "cpp/examples/smoke_test.cpp",
        },
        "test_data": {
            "repository_revision": HOST_REVISION,
            "source_file": "cpp/examples/smoke_test.cpp",
            "cmake_source": "cpp",
            "build_option": "FW_GTEST_BUILD_EXAMPLES=ON",
            "expected_cases": list(HOST_CASES),
            "configure_timeout_seconds": 300,
            "build_timeout_seconds": 300,
            "execution_timeout_seconds": 60,
            "default_work_dir": ".hi-super-dev/sdd/evidence/c10-gtest",
        },
        "required_verification_level": "L2",
    }


def _device_case() -> dict[str, Any]:
    return {
        "id": "TC_C11_GTEST_DEVICE_STATIC",
        "automation_status": "automatable",
        "routing": {
            "test_surface": "native_api",
            "execution_target": "device",
            "runtime": "embedded_linux",
            "framework_hint": "gtest",
        },
        "target_object": {
            "kind": "arm_gtest_binary",
            "identifier": "audio_interface_test",
            "relative_path": "build/arm/bin/audio_interface_test",
        },
        "test_data": {
            "repository_revision": DEVICE_REVISION,
            "source_file": "cases_gtest/audio_interface_test.cpp",
            "cmake_source": ".",
            "expected_cases": list(DEVICE_CASES),
            "device_id_masked": "CV610-****-C11",
            "serial": DEVICE_SERIAL,
            "nfs_dir": "nfs",
            "nfs_mount": DEVICE_NFS_MOUNT,
            "run_id": RUN_ID,
            "default_work_dir": ".hi-super-dev/sdd/evidence/c11-gtest",
        },
        "required_verification_level": "L3",
    }


def _capability(*, target: str = "host") -> dict[str, Any]:
    if target == "host":
        smoke = _evidence(
            "EV-GTEST-SMOKE-SOURCE",
            SMOKE_SOURCE,
            repository_root=SMOKE_ROOT,
            kind="sample",
        )
        cmake = _evidence(
            "EV-GTEST-HOST-CMAKE",
            SMOKE_CMAKE,
            repository_root=SMOKE_ROOT,
            kind="config",
        )
        return {
            "adapter_id": "gtest",
            "adapter_version": ADAPTERS_BY_ID["gtest"].adapter_version,
            "support_status": "ready",
            "implementation_evidence": [
                {
                    **cmake,
                    "framework": "gtest",
                    "host_build_supported": True,
                },
            ],
            "golden_samples": [
                {
                    **smoke,
                    "node_id": HOST_CASES[0],
                    "framework": "gtest",
                    "execution_target": "host",
                },
                {
                    **smoke,
                    "evidence_id": "EV-GTEST-SMOKE-STRING",
                    "node_id": HOST_CASES[1],
                    "framework": "gtest",
                    "execution_target": "host",
                },
            ],
            "execution_entries": [
                {
                    "evidence_id": "EV-GTEST-HOST-ENTRY",
                    "relative_path": "cpp/CMakeLists.txt",
                    "framework": "gtest",
                    "execution_target": "host",
                    "argv": [
                        "cmake",
                        "-S",
                        "cpp",
                        "-DFW_GTEST_BUILD_EXAMPLES=ON",
                    ],
                    "sha256": cmake["sha256"],
                    "size_bytes": cmake["size_bytes"],
                    "executed": False,
                    "runtime_availability": "available",
                }
            ],
            "runtime_evidence": [
                {
                    "evidence_id": "EV-GTEST-CMAKE-RUNTIME",
                    **cmake,
                    "runtime": "cmake",
                    "availability": "not_verified",
                }
            ],
            "device_evidence": [],
            "missing": [],
            "conflicting": [],
            "evidence_refs": [
                {
                    "evidence_id": "EV-GTEST-SMOKE-SOURCE",
                    "relative_path": smoke["relative_path"],
                    "sha256": smoke["sha256"],
                },
                {
                    "evidence_id": "EV-GTEST-HOST-CMAKE",
                    "relative_path": cmake["relative_path"],
                    "sha256": cmake["sha256"],
                },
            ],
        }

    arm_binary = _evidence(
        "EV-GTEST-ARM-BINARY",
        ARM_BINARY,
        repository_root=TEST_CASES_ROOT,
        kind="sample",
        architecture="arm",
        executable_on_windows=False,
    )
    arm_source = _evidence(
        "EV-GTEST-ARM-SOURCE",
        ARM_SOURCE,
        repository_root=TEST_CASES_ROOT,
        kind="implementation",
    )
    arm_cmake = _evidence(
        "EV-GTEST-ARM-CMAKE",
        ARM_CMAKE,
        repository_root=TEST_CASES_ROOT,
        kind="config",
    )
    device_build = _evidence(
        "EV-GTEST-DEVICE-BUILD",
        DEVICE_BUILD_SCRIPT,
        repository_root=TEST_CASES_ROOT,
        kind="entrypoint",
    )
    return {
        "adapter_id": "gtest",
        "adapter_version": ADAPTERS_BY_ID["gtest"].adapter_version,
        "support_status": "ready",
        "implementation_evidence": [
            arm_source,
            {
                **arm_cmake,
                "framework": "gtest",
                "device_build_supported": True,
            },
        ],
        "golden_samples": [
            {
                **arm_source,
                "evidence_id": f"EV-GTEST-ARM-SAMPLE-{index}",
                "node_id": node_id,
                "framework": "gtest",
                "execution_target": "device",
            }
            for index, node_id in enumerate(DEVICE_CASES, 1)
        ],
        "execution_entries": [
            {
                "evidence_id": "EV-GTEST-DEVICE-ENTRY",
                **device_build,
                "framework": "gtest",
                "execution_target": "device",
                "runner": "on_target_gtest_driver",
                "argv": [
                    "bash",
                    "scripts/build-gtest.sh",
                ],
                "target": "audio_interface_test",
                "runtime_availability": "not_verified",
            },
        ],
        "runtime_evidence": [
            {
                "evidence_id": "EV-GTEST-TARGET-RUNTIME",
                **arm_binary,
                "runtime": "embedded_linux",
                "availability": "not_verified",
            },
        ],
        "device_evidence": [
            {
                "evidence_id": "EV-GTEST-DEVICE-STATIC",
                **arm_binary,
                "device_id_masked": "CV610-****-C11",
                "availability": "not_verified",
                "execution_claim": "static_registration_only",
            }
        ],
        "missing": [],
        "conflicting": [],
        "evidence_refs": [
            {
                "evidence_id": "EV-GTEST-ARM-SOURCE",
                "relative_path": arm_source["relative_path"],
                "sha256": _sha256_file(ARM_SOURCE),
            },
            {
                "evidence_id": "EV-GTEST-ARM-CMAKE",
                "relative_path": arm_cmake["relative_path"],
                "sha256": _sha256_file(ARM_CMAKE),
            },
        ],
    }


def _repository(
    *,
    target: str = "host",
    capability: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if target not in {"host", "device"}:
        raise ValueError(f"unsupported GTest target: {target}")
    selected = copy.deepcopy(
        dict(capability or _capability(target=target))
    )
    if target == "device":
        repository_root = TEST_CASES_ROOT
        revision = DEVICE_REVISION
        source_path = ARM_SOURCE
        config_path = ARM_CMAKE
    else:
        repository_root = SMOKE_ROOT
        revision = HOST_REVISION
        source_path = SMOKE_SOURCE
        config_path = SMOKE_CMAKE
    return {
        "schema_version": "1.0",
        "adapter_registry_version": ADAPTER_REGISTRY_VERSION,
        "adapter_versions": [
            {
                "adapter_id": "gtest",
                "adapter_version": ADAPTERS_BY_ID["gtest"].adapter_version,
            }
        ],
        "source_design_path": "design_interface.json",
        "source_design_sha256": _sha256_file(source_path),
        "source_test_cases_path": "test_cases.json",
        "source_test_cases_sha256": _sha256_file(config_path),
        "repository": {
            "requested_path": str(repository_root),
            "resolved_path": str(repository_root),
            "git_head": revision,
            "branch": "main",
            "dirty": False,
            "status_digest": (
                "e3b0c44298fc1c149afbf4c8996fb924"
                "27ae41e4649b934ca495991b7852b855"
            ),
            "remote_masked": (
                "https://gitcode.com/run_autotest/test-fw-gtest"
                if target == "host"
                else "https://gitcode.com/run_autotest/test-cases-ai-light"
            ),
        },
        "capabilities": [selected],
        "evidence": [],
        "errors": [],
        "generated_at": "2026-11-21T00:00:00Z",
    }


def _route(
    case: Mapping[str, Any],
    capability: Mapping[str, Any],
) -> dict[str, Any]:
    route = case["routing"]
    return {
        "adapter_id": "gtest",
        "test_surface": route["test_surface"],
        "execution_target": route["execution_target"],
        "runtime": route["runtime"],
        "framework": "gtest",
        "runner": (
            "on_target_gtest_driver"
            if route["execution_target"] == "device"
            else "fw_gtest_driver"
        ),
        "dependency_mode": (
            "real" if route["execution_target"] == "device" else "gmock"
        ),
        "support_status": capability["support_status"],
    }


def _execution_context(
    tmp_path: Path,
    *,
    case: Mapping[str, Any] | None = None,
    repository: Mapping[str, Any] | None = None,
    capability: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    run_root = tmp_path / "run"
    run_root.mkdir(parents=True, exist_ok=True)
    selected_case = copy.deepcopy(dict(case or _host_case()))
    target = selected_case["routing"]["execution_target"]
    selected_repository = copy.deepcopy(
        dict(repository or _repository(target=target))
    )
    selected_capability = copy.deepcopy(
        dict(capability or selected_repository["capabilities"][0])
    )
    design_path = _json(tmp_path / "design_interface.json", selected_case)
    test_cases_path = _json(
        tmp_path / "test_cases.json",
        {"test_cases": [selected_case]},
    )
    probe = copy.deepcopy(selected_repository)
    probe["source_design_path"] = str(design_path)
    probe["source_design_sha256"] = _sha256_file(design_path)
    probe["source_test_cases_path"] = str(test_cases_path)
    probe["source_test_cases_sha256"] = _sha256_file(test_cases_path)
    probe_path = _json(tmp_path / "probe.json", probe)
    route = _route(selected_case, selected_capability)
    route_case = {
        "case_id": selected_case["id"],
        "decision": "routed",
        "adapter_id": "gtest",
        "route_kind": "single",
        "route": route,
        "routes_by_side": None,
        "comparison": None,
        "support_status": selected_capability["support_status"],
        "evidence_refs": [
            item["evidence_id"]
            for item in selected_capability["golden_samples"]
            if isinstance(item, Mapping) and item.get("evidence_id")
        ],
        "reason_codes": ["gtest_capability_ready"],
        "required_inputs": [],
        "errors": [],
    }
    route_decision = {
        "schema_version": "1.0",
        "source_design_sha256": probe["source_design_sha256"],
        "source_test_cases_sha256": probe["source_test_cases_sha256"],
        "source_probe_sha256": _sha256_file(probe_path),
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
    route_path = _json(tmp_path / "route_decision.json", route_decision)
    return {
        "case": selected_case,
        "route_kind": "single",
        "route": route,
        "routes_by_side": None,
        "comparison": None,
        "route_decision": route_decision,
        "route_decision_path": str(route_path),
        "probe_path": str(probe_path),
        "current_repository_head": probe["repository"]["git_head"],
        "current_repository_status_digest": probe["repository"]["status_digest"],
        "run_root": str(run_root),
        "capability": selected_capability,
        "repository": probe,
    }


def _assert_step(step: object) -> dict[str, Any]:
    assert isinstance(step, dict), step
    assert _required_keys(VerificationStep) <= set(step), step
    assert isinstance(step["step_id"], str) and step["step_id"]
    assert step["level"] in {"L0", "L1", "L2", "L3"}
    assert _string_list(step["argv"])
    assert step["argv"]
    assert all(
        "\n" not in item and "\r" not in item
        for item in step["argv"]
    )
    assert isinstance(step["cwd"], str) and step["cwd"]
    assert isinstance(step["timeout_seconds"], int)
    assert 1 <= step["timeout_seconds"] <= 300
    assert _string_list(step["preconditions"])
    assert _string_list(step["artifacts"])
    assert isinstance(step["env"], dict)
    assert all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in step["env"].items()
    )
    assert step["on_missing"] in {"blocked", "not_run", "fail"}
    return step


def _assert_result(result: object) -> dict[str, Any]:
    assert isinstance(result, dict), result
    errors = get_schema_repository().errors(
        "adapter-result-1.0.schema.json",
        result,
    )
    assert errors == [], [
        (list(error.absolute_path), str(error.validator), str(error.message))
        for error in errors
    ]
    assert _required_keys(AdapterResultRequired) <= set(result)
    return result


def _artifact_bindings(
    run_root: Path,
    artifacts: Mapping[str, Path],
) -> list[dict[str, Any]]:
    bindings: list[dict[str, Any]] = []
    for role, path in artifacts.items():
        assert path.is_file(), path
        bindings.append(
            {
                "role": role,
                "path": path.relative_to(run_root).as_posix(),
                "sha256": _sha256_file(path),
                "run_id": RUN_ID,
            }
        )
    return bindings


def _artifact_binding(raw: dict[str, Any], role: str) -> dict[str, Any]:
    bindings = raw["execution_evidence"]["artifact_bindings"]
    matches = [
        item
        for item in bindings
        if isinstance(item, Mapping) and item.get("role") == role
    ]
    assert len(matches) == 1, (role, bindings)
    return matches[0]


def _without_product_binding(
    raw: dict[str, Any],
    *,
    role: str = "binary",
) -> dict[str, Any]:
    result = copy.deepcopy(raw)
    evidence = result["execution_evidence"]
    evidence["artifact_bindings"] = [
        item
        for item in evidence["artifact_bindings"]
        if item.get("role") != role
    ]
    return result


def _refresh_artifact_binding(raw: dict[str, Any], role: str) -> None:
    binding = _artifact_binding(raw, role)
    run_root = Path(raw["execution_context"]["run_root"]).resolve()
    path = run_root / str(binding["path"])
    binding["sha256"] = _sha256_file(path)


def _selected_hash_records(
    capability: Mapping[str, Any],
) -> list[tuple[str, int]]:
    locations: list[tuple[str, int]] = []
    for section in (
        "implementation_evidence",
        "golden_samples",
        "execution_entries",
        "runtime_evidence",
        "device_evidence",
        "evidence_refs",
    ):
        values = capability.get(section)
        if not isinstance(values, list):
            continue
        for index, record in enumerate(values):
            if (
                isinstance(record, Mapping)
                and isinstance(record.get("relative_path"), str)
            ):
                locations.append((section, index))
    return locations


def _copy_build_artifact(source: Path, destination: Path) -> Path:
    assert source.is_file(), source
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return destination


def _host_runtime_argv(run_root: Path, xml_path: Path) -> list[str]:
    executable = run_root / "build-host" / "bin" / "Debug" / "fw_gtest_smoke.exe"
    return [
        str(executable),
        (
            "--gtest_filter="
            f"{HOST_CASES[0]}:{HOST_CASES[1]}"
        ),
        f"--gtest_output=xml:{xml_path}",
    ]


def _device_runtime_argv(
    run_root: Path,
    case: Mapping[str, Any],
    nodes: Sequence[str],
) -> list[str]:
    test_data = case["test_data"]
    binary_name = case["target_object"]["identifier"]
    local_binary = (
        run_root
        / "build-arm"
        / "bin"
        / binary_name
    )
    nfs_dir = Path(test_data["nfs_dir"])
    if not nfs_dir.is_absolute():
        nfs_dir = run_root / nfs_dir
    argv = [
        "python",
        "-m",
        "fw_gtest_driver.ontarget",
        "--binary",
        str(local_binary),
        "--serial",
        test_data["serial"],
        "--nfs-dir",
        str(nfs_dir),
        "--nfs-mount",
        test_data["nfs_mount"],
        "--run-id",
        test_data["run_id"],
    ]
    for node in nodes:
        argv.extend(["--case", node])
    return argv


def _raw_result(
    tmp_path: Path,
    *,
    case: Mapping[str, Any],
    kind: str,
    level: str = "L2",
    xml: str | None = None,
    exit_code: int | None = 0,
    product_run: bool = True,
    device_result: bool = True,
) -> dict[str, Any]:
    context = _execution_context(tmp_path, case=case)
    run_root = Path(context["run_root"]).resolve()
    stdout_path = run_root / "logs" / "gtest.stdout.log"
    stderr_path = run_root / "logs" / "gtest.stderr.log"
    xml_path = run_root / "reports" / "gtest.xml"
    report_path = run_root / "reports" / "gtest-report.json"
    list_path = run_root / "reports" / "gtest-list.txt"
    _write(stdout_path, "[==========] 2 tests from 1 test suite ran.\n[  PASSED  ] 2 tests.\n")
    _write(stderr_path, "")
    _write(
        list_path,
        (
            "SmokeTest.\n  FixtureRuns\n  StringContains\n"
            if case["routing"]["execution_target"] == "host"
            else "AcapTest.\n"
            + "".join(f"  {node.split('.', 1)[1]}\n" for node in DEVICE_CASES)
        ),
    )
    if xml is not None:
        _write(xml_path, xml)
    _json(
        report_path,
        {
            "run_id": RUN_ID,
            "case_id": case["id"],
            "kind": kind,
        },
    )
    raw_expected_nodes = case["test_data"].get("expected_cases")
    expected_nodes = (
        list(raw_expected_nodes)
        if isinstance(raw_expected_nodes, list)
        and all(isinstance(item, str) for item in raw_expected_nodes)
        else list(HOST_CASES)
    )
    target = case["routing"]["execution_target"]
    if target == "host":
        product_binary = _copy_build_artifact(
            C10_BUILD_CACHE.parent
            / "bin"
            / "Debug"
            / "fw_gtest_smoke.exe",
            run_root
            / "build-host"
            / "bin"
            / "Debug"
            / "fw_gtest_smoke.exe",
        )
        argv = _host_runtime_argv(run_root, xml_path)
    else:
        binary_name = case["target_object"]["identifier"]
        product_binary = _copy_build_artifact(
            ARM_BINARY,
            run_root
            / "build-arm"
            / "bin"
            / binary_name,
        )
        argv = _device_runtime_argv(run_root, case, expected_nodes)
    evidence_paths = [
        str(stdout_path),
        str(stderr_path),
        str(list_path),
        str(report_path),
    ]
    if xml is not None:
        evidence_paths.append(str(xml_path))
    classification = {"kind": kind}
    if kind == "timeout":
        classification["failure_class"] = "timeout"
    if kind == "unknown_nonzero":
        classification["failure_class"] = "unknown"
    if kind == "device_unavailable":
        classification["reason_code"] = "device_unavailable"
    raw: dict[str, Any] = {
        "execution_context": context,
        "contract_id": "CTR-C10-GTEST",
        "vector_id": (
            "VEC-C11-ARM-STATIC"
            if target == "device"
            else "VEC-C10-HOST"
        ),
        "side": "single",
        "level": level,
        "attempt": 1,
        "argv": argv,
        "cwd": str(run_root),
        "exit_code": exit_code,
        "started_at": RUN_STARTED,
        "finished_at": RUN_FINISHED,
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
        "xml_path": str(xml_path) if xml is not None else None,
        "report_path": str(report_path),
        "evidence_paths": evidence_paths,
        "source_revision": context["repository"]["repository"]["git_head"],
        "environment_fingerprint": ENVIRONMENT_FINGERPRINT,
        "expected": " | ".join(expected_nodes),
        "observed": "GTest adapter evidence candidate",
        "adapter_classification": classification,
        "execution_evidence": {
            "run_id": RUN_ID,
            "execution_kind": "product_test_run" if product_run else "list_tests",
            "list_tests_path": str(list_path),
            "listed_cases": expected_nodes,
            "product_run": product_run,
            "device_result": device_result,
            "expected_cases": list(expected_nodes),
            "device_id_masked": (
                case["test_data"].get("device_id_masked")
                if isinstance(case.get("test_data"), Mapping)
                else None
            ),
            "artifact_bindings": [
                *_artifact_bindings(
                    run_root,
                    {
                        "stdout": stdout_path,
                        "stderr": stderr_path,
                        "report": report_path,
                        **({"xml": xml_path} if xml is not None else {}),
                    },
                ),
                {
                    "role": "binary",
                    "path": product_binary.relative_to(run_root).as_posix(),
                    "sha256": _sha256_file(product_binary),
                    "run_id": RUN_ID,
                },
            ],
            "binding": {
                "source_design_sha256": {
                    "expected": context["repository"]["source_design_sha256"],
                    "observed": context["repository"]["source_design_sha256"],
                },
                "source_test_cases_sha256": {
                    "expected": context[
                        "repository"
                    ]["source_test_cases_sha256"],
                    "observed": context[
                        "repository"
                    ]["source_test_cases_sha256"],
                },
                "source_probe_sha256": {
                    "expected": context["route_decision"]["source_probe_sha256"],
                    "observed": context["route_decision"]["source_probe_sha256"],
                },
                "source_route_sha256": {
                    "expected": _sha256_file(
                        Path(context["route_decision_path"])
                    ),
                    "observed": _sha256_file(
                        Path(context["route_decision_path"])
                    ),
                },
            },
        },
    }
    return raw


def _valid_device_raw(tmp_path: Path) -> dict[str, Any]:
    return _raw_result(
        tmp_path,
        case=_device_case(),
        kind="passed",
        level="L3",
        xml=VALID_DEVICE_XML,
        device_result=True,
    )


def test_adapter_is_stateless_and_constructs_without_arguments(
    gtest_adapter: Any,
) -> None:
    second = _load_adapter_class()()
    case = _host_case()
    repository = _repository()
    assert gtest_adapter.match(case, repository) == second.match(case, repository)


def test_adapter_exposes_exact_six_protocol_methods(gtest_adapter: Any) -> None:
    expected = {
        "match": ("case", "repository"),
        "probe": ("repository",),
        "required_inputs": ("case",),
        "implementation_rules": (),
        "verification_plan": ("case",),
        "normalize_result": ("raw",),
    }
    for name, parameters in expected.items():
        method = getattr(gtest_adapter, name)
        assert callable(method)
        actual = tuple(
            item.name
            for item in inspect.signature(method).parameters.values()
            if item.kind in {
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            }
        )
        assert actual == parameters, (name, actual)


def test_match_host_returns_typed_deterministic_result(
    gtest_adapter: Any,
) -> None:
    case = _host_case()
    repository = _repository()
    result = gtest_adapter.match(case, repository)
    assert isinstance(result, dict)
    assert _required_keys(AdapterMatch) <= set(result)
    assert result["schema_version"] == "1.0"
    assert result["adapter_id"] == "gtest"
    assert result["matched"] is True
    assert result["confidence"] == pytest.approx(
        confidence_for(case, ADAPTER_RULES_BY_ID["gtest"])
    )
    assert _string_list(result["reason_codes"])
    assert _string_list(result["evidence_refs"])
    assert _string_list(result["required_probe_sections"])


def test_match_device_selects_same_unique_gtest_capability(
    gtest_adapter: Any,
) -> None:
    case = _device_case()
    result = gtest_adapter.match(case, _repository(target="device"))
    assert result["matched"] is True
    assert result["adapter_id"] == "gtest"
    assert "gtest" in result["required_probe_sections"]
    assert _has_any(result["reason_codes"], ("device", "gtest", "ready"))


def test_match_rejects_non_entry_or_incomplete_host_case(
    gtest_adapter: Any,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda case: case["routing"].update(test_surface="cli"),
        lambda case: case["routing"].update(runtime="generic"),
        lambda case: case.update(automation_status="manual"),
        lambda case: case.update(automation_status="blocked"),
        lambda case: case.pop("routing"),
        lambda case: case["test_data"].update(
            expected_cases=["SmokeTest.FixtureRuns"]
        ),
    ]
    for mutation in mutations:
        case = _host_case()
        mutation(case)
        result = gtest_adapter.match(case, _repository())
        assert result["matched"] is False, result
        assert result["reason_codes"], result


def test_match_rejects_missing_duplicate_or_wrong_capability(
    gtest_adapter: Any,
) -> None:
    case = _host_case()
    missing = _repository()
    missing["capabilities"] = []
    duplicate = _repository()
    duplicate["capabilities"].append(copy.deepcopy(duplicate["capabilities"][0]))
    wrong = _repository()
    wrong["capabilities"][0]["adapter_id"] = "pytest"
    for repository in (missing, duplicate, wrong):
        result = gtest_adapter.match(case, repository)
        assert result["matched"] is False
        assert result["reason_codes"]


def test_probe_returns_unique_gtest_capability_deep_copy(
    gtest_adapter: Any,
) -> None:
    repository = _repository()
    before = copy.deepcopy(repository)
    result = gtest_adapter.probe(repository)
    assert result == before["capabilities"][0]
    assert result is not before["capabilities"][0]
    assert result["golden_samples"] is not before["capabilities"][0]["golden_samples"]
    result["golden_samples"].clear()
    assert repository == before


def test_match_and_probe_do_not_mutate_real_snapshot_inputs(
    gtest_adapter: Any,
) -> None:
    case = _host_case()
    repository = _repository()
    case_before = copy.deepcopy(case)
    repository_before = copy.deepcopy(repository)
    gtest_adapter.match(case, repository)
    gtest_adapter.probe(repository)
    assert case == case_before
    assert repository == repository_before


def test_required_inputs_returns_typed_host_records(
    gtest_adapter: Any,
) -> None:
    result = gtest_adapter.required_inputs(_host_case())
    assert isinstance(result, list) and result
    codes = set()
    for item in result:
        assert isinstance(item, dict)
        assert _required_keys(RequiredInput) <= set(item)
        assert item["blocking"] is True
        assert item["field"].startswith("/")
        assert item["message"]
        codes.add(item["code"])
    assert _has_any(codes, ("cmake", "toolchain", "build"))
    assert _has_any(codes, ("run", "output", "root"))
    assert _has_any(codes, ("case", "node", "expected"))


def test_required_inputs_device_adds_device_runtime_and_transfer(
    gtest_adapter: Any,
) -> None:
    records = gtest_adapter.required_inputs(_device_case())
    codes = {item["code"] for item in records}
    assert _has_any(codes, ("device", "serial", "target"))
    assert _has_any(codes, ("transfer", "deploy", "driver", "xdevice"))
    assert _has_any(codes, ("artifact", "binary", "hash"))


def test_implementation_rules_use_real_gtest_assets_and_safe_scope(
    gtest_adapter: Any,
) -> None:
    rules = gtest_adapter.implementation_rules()
    assert _required_keys(ImplementationRules) <= set(rules)
    assert rules["schema_version"] == "1.0"
    assert rules["adapter_id"] == "gtest"
    assert "cpp/examples/smoke_test.cpp" in json.dumps(rules)
    assert _has_any(rules["forbidden_actions"], ("credential", "secret", "token"))
    assert _has_any(rules["forbidden_actions"], ("shell", "authorization", "device"))
    assert _has_any(
        rules["forbidden_actions"],
        ("execute", "build", "device", "subprocess"),
    )
    assert 1 <= rules["max_files_per_case"] <= 200


def test_host_plan_returns_typed_ordered_argv_arrays(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path)
    before = copy.deepcopy(context)
    plan = gtest_adapter.verification_plan(context)
    assert isinstance(plan, list) and plan
    for step in plan:
        _assert_step(step)
        assert step["on_missing"] == "blocked"
        for argument in step["argv"]:
            assert not re.search(r"[;&|`]", argument), argument
    assert context == before
    levels = [step["level"] for step in plan]
    assert levels == sorted(levels, key=("L0", "L1", "L2", "L3").index)
    assert {"L1", "L2"} <= set(levels)


def test_host_plan_configures_and_builds_smoke_with_controlled_output(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path)
    plan = gtest_adapter.verification_plan(context)
    plan_text = json.dumps(plan, ensure_ascii=True)
    assert "FW_GTEST_BUILD_EXAMPLES=ON" in plan_text
    assert "smoke_test" in plan_text
    assert "cmake" in plan_text
    assert _has_any(plan, ("build", "configure"))
    run_root = Path(context["run_root"]).resolve()
    for step in plan:
        cwd = Path(step["cwd"])
        if cwd.is_absolute():
            assert cwd.is_relative_to(run_root) or cwd == SMOKE_ROOT.resolve()
        for artifact in step["artifacts"]:
            path = Path(artifact)
            assert not path.is_absolute()
            assert ".." not in path.parts


def test_host_plan_uses_real_cpp_source_and_matches_fresh_cache(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path)
    plan = gtest_adapter.verification_plan(context)
    configure_steps = [
        step
        for step in plan
        if "-S" in step["argv"] and "cmake" in step["argv"][0].casefold()
    ]
    assert len(configure_steps) == 1, configure_steps
    argv = configure_steps[0]["argv"]
    source = Path(argv[argv.index("-S") + 1]).resolve()
    expected_source = (SMOKE_ROOT / "cpp").resolve()
    assert source == expected_source
    assert (source / "CMakeLists.txt").is_file()

    assert C10_BUILD_CACHE.is_file(), C10_BUILD_CACHE
    cache_lines = C10_BUILD_CACHE.read_text(
        encoding="utf-8"
    ).splitlines()
    cache_home = next(
        line.split("=", 1)[1]
        for line in cache_lines
        if line.startswith("CMAKE_HOME_DIRECTORY:")
    )
    assert Path(cache_home).resolve() == source


def test_host_plan_configures_builds_lists_and_runs_exact_smoke_cases(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path)
    run_root = Path(context["run_root"]).resolve()
    plan = gtest_adapter.verification_plan(context)
    assert [step["level"] for step in plan] == ["L1", "L2", "L2", "L2"]

    list_steps = [
        step
        for step in plan
        if any("--gtest_list_tests" in value for value in step["argv"])
    ]
    assert len(list_steps) == 1
    text = json.dumps(list_steps[0], ensure_ascii=True)
    assert HOST_CASES[0] in text
    assert HOST_CASES[1] in text
    assert "--gtest_list_tests" in list_steps[0]["argv"]
    assert _has_any(list_steps[0]["artifacts"], ("list", "registration", "stdout"))
    assert _has_any(list_steps[0]["preconditions"], ("list", "build", "binary"))

    product_runs = [
        step
        for step in plan
        if any(
            "gtest_filter=" in value and "gtest_output=" not in value
            for value in step["argv"]
        )
    ]
    assert len(product_runs) == 1, product_runs
    run = product_runs[0]
    assert run["level"] == "L2"
    assert Path(run["cwd"]).resolve() == run_root
    expected_executable = (
        run_root / "build-host" / "bin" / "Debug" / "fw_gtest_smoke.exe"
    )
    assert Path(run["argv"][0]).resolve() == expected_executable
    filters = [value for value in run["argv"] if value.startswith("--gtest_filter=")]
    assert filters == [
        f"--gtest_filter={HOST_CASES[0]}:{HOST_CASES[1]}"
    ]
    outputs = [
        value for value in run["argv"] if value.startswith("--gtest_output=xml:")
    ]
    assert len(outputs) == 1
    output_path = Path(outputs[0].split(":", 1)[1]).resolve()
    assert output_path.is_relative_to(run_root)
    assert output_path.suffix == ".xml"


def test_device_plan_is_static_cross_build_and_on_target_only(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path, case=_device_case())
    before = copy.deepcopy(context)
    plan = gtest_adapter.verification_plan(context)
    assert plan
    assert context == before
    text = json.dumps(plan, ensure_ascii=True)
    assert "audio_interface_test" in text
    assert _has_any(plan, ("device", "target", "on_target"))
    assert _has_any(plan, ("transfer", "deploy", "driver"))
    assert not any(
        step["argv"][0] == str(ARM_BINARY)
        for step in plan
    )
    assert all(step["on_missing"] == "blocked" for step in plan)


def test_device_plan_binds_binary_to_current_l2_cross_build_artifact(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path, case=_device_case())
    plan = gtest_adapter.verification_plan(context)
    l2_steps = [step for step in plan if step["level"] == "L2"]
    assert len(l2_steps) == 1, l2_steps
    artifacts = [
        Path(value)
        for value in l2_steps[0]["artifacts"]
        if Path(value).name == "audio_interface_test"
    ]
    assert len(artifacts) == 1, l2_steps[0]["artifacts"]
    artifact = artifacts[0]
    assert not artifact.is_absolute()
    assert artifact.as_posix() == "build-arm/bin/audio_interface_test"

    l3_steps = [step for step in plan if step["level"] == "L3"]
    assert len(l3_steps) == 1, l3_steps
    argv = l3_steps[0]["argv"]
    binary = Path(argv[argv.index("--binary") + 1]).resolve()
    expected = (Path(context["run_root"]).resolve() / artifact).resolve()
    assert binary == expected
    assert binary != ARM_BINARY.resolve()
    assert argv.count("--case") == len(DEVICE_CASES)
    planned_cases = [
        argv[index + 1]
        for index, value in enumerate(argv)
        if value == "--case"
    ]
    assert planned_cases == list(DEVICE_CASES)


def test_device_plan_uses_source_samples_and_target_object_binary_identity(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path, case=_device_case())
    samples = context["capability"]["golden_samples"]
    assert {sample["relative_path"] for sample in samples} == {
        "cases_gtest/audio_interface_test.cpp"
    }
    assert {sample["sha256"] for sample in samples} == {
        _sha256_file(ARM_SOURCE)
    }
    assert all(sample["relative_path"].endswith(".cpp") for sample in samples)

    plan = gtest_adapter.verification_plan(context)
    assert plan
    l2 = [step for step in plan if step["level"] == "L2"]
    assert len(l2) == 1, l2
    assert l2[0]["artifacts"][-1] == "build-arm/bin/audio_interface_test"
    assert not l2[0]["artifacts"][-1].endswith(".cpp")

    l3 = [step for step in plan if step["level"] == "L3"]
    assert len(l3) == 1, l3
    argv = l3[0]["argv"]
    binary = Path(argv[argv.index("--binary") + 1])
    assert binary.name == "audio_interface_test"
    assert binary.suffix != ".cpp"
    assert [
        argv[index + 1]
        for index, item in enumerate(argv)
        if item == "--case"
    ] == list(DEVICE_CASES)


@pytest.mark.parametrize("mutation", ["different-source", "different-hash"])
def test_device_plan_rejects_samples_without_one_source_and_binary_identity(
    gtest_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    capability = _capability(target="device")
    sample = capability["golden_samples"][1]
    if mutation == "different-source":
        sample["relative_path"] = OTHER_ARM_SOURCE.relative_to(
            TEST_CASES_ROOT
        ).as_posix()
        sample["sha256"] = _sha256_file(OTHER_ARM_SOURCE)
    elif mutation == "different-hash":
        sample["sha256"] = "0" * 64
    else:
        raise AssertionError(mutation)
    repository = _repository(target="device", capability=capability)
    context = _execution_context(
        tmp_path,
        case=_device_case(),
        repository=repository,
        capability=capability,
    )
    assert gtest_adapter.verification_plan(context) == []


def test_single_sample_device_plan_uses_real_cmake_runtime_output(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    case = _device_case()
    case["test_data"]["expected_cases"] = [DEVICE_CASE]
    capability = _capability(target="device")
    capability["golden_samples"] = capability["golden_samples"][:1]
    repository = _repository(target="device", capability=capability)
    context = _execution_context(
        tmp_path,
        case=case,
        repository=repository,
        capability=capability,
    )
    plan = gtest_adapter.verification_plan(context)
    assert plan, (
        "single-sample device fixture must be planneable before C-02 "
        "artifact assertions"
    )
    l2 = [step for step in plan if step["level"] == "L2"]
    assert len(l2) == 1, l2
    assert l2[0]["artifacts"] == [
        "logs/gtest-arm-build.log",
        "build-arm/bin/audio_interface_test",
    ]


def test_device_plan_uses_only_real_ontarget_parser_options(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    assert ONTARGET_DRIVER.is_file(), ONTARGET_DRIVER
    parser_source = ONTARGET_DRIVER.read_text(encoding="utf-8")
    for option in (
        "--binary",
        "--case",
        "--serial",
        "--nfs-dir",
        "--nfs-mount",
        "--run-id",
    ):
        assert f"p.add_argument('{option}'" in parser_source
    assert "action='append'" in parser_source
    assert "--device" not in parser_source
    assert "--device-path" not in parser_source

    plan = gtest_adapter.verification_plan(
        _execution_context(tmp_path, case=_device_case())
    )
    device_steps = [step for step in plan if step["level"] == "L3"]
    assert len(device_steps) == 1, plan
    device = device_steps[0]
    options = {
        value
        for value in device["argv"]
        if value.startswith("--")
    }
    assert options <= {
        "--binary",
        "--case",
        "--serial",
        "--nfs-dir",
        "--nfs-mount",
        "--run-id",
    }


def test_plan_rejects_route_capability_case_and_source_mismatch(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda context: context.update(route_kind="dual"),
        lambda context: context["route"].update(adapter_id="pytest"),
        lambda context: context["route"].update(
            execution_target="device",
            runtime="generic",
        ),
        lambda context: context["capability"].update(adapter_id="pytest"),
        lambda context: context["capability"].update(support_status="skeleton"),
        lambda context: context["case"].update(id="TC_MISMATCHED_CASE"),
        lambda context: context["case"]["test_data"].update(
            repository_revision="0" * 40
        ),
        lambda context: context["repository"].update(
            source_design_sha256="0" * 64
        ),
        lambda context: context["route_decision"]["cases"][0].update(
            decision="blocked"
        ),
        lambda context: context["route_decision"].update(
            source_probe_sha256="0" * 64
        ),
    ]
    for mutation in mutations:
        context = _execution_context(tmp_path)
        mutation(context)
        assert gtest_adapter.verification_plan(context) == []


def test_plan_rejects_stale_or_missing_selected_evidence(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda context: context["capability"]["golden_samples"][0].pop(
            "sha256"
        ),
        lambda context: context["capability"]["golden_samples"][0].update(
            node_id="SmokeTest.Unexpected"
        ),
        lambda context: context["capability"]["golden_samples"][0].update(
            relative_path="cpp/examples/missing.cpp"
        ),
        lambda context: context["capability"]["execution_entries"][0].update(
            relative_path="cpp/missing.cmake"
        ),
        lambda context: context["capability"].update(
            missing=["runtime_evidence"]
        ),
        lambda context: context["capability"].update(
            conflicting=["host_build_unavailable"]
        ),
        lambda context: context["capability"].update(runtime_evidence=[]),
        lambda context: context["repository"].update(capabilities=[]),
    ]
    for mutation in mutations:
        context = _execution_context(tmp_path)
        mutation(context)
        assert gtest_adapter.verification_plan(context) == []


@pytest.mark.parametrize("target", ["host", "device"])
def test_plan_rejects_each_missing_selected_record_hash(
    gtest_adapter: Any,
    tmp_path: Path,
    target: str,
) -> None:
    baseline = _capability(target=target)
    records = _selected_hash_records(baseline)
    assert records
    unprotected: list[str] = []
    for section, index in records:
        capability = copy.deepcopy(baseline)
        record = capability[section][index]
        assert "sha256" in record, (section, index, record)
        record.pop("sha256")
        repository = _repository(target=target, capability=capability)
        context = _execution_context(
            tmp_path / f"{target}-{section}-{index}",
            case=_device_case() if target == "device" else _host_case(),
            repository=repository,
            capability=capability,
        )
        plan = gtest_adapter.verification_plan(context)
        if plan:
            unprotected.append(f"{section}[{index}]")
    assert unprotected == []


def test_plan_does_not_execute_processes_or_touch_real_repositories(
    gtest_adapter: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("verification planning executed a process")

    monkeypatch.setattr("subprocess.run", unexpected)
    monkeypatch.setattr("subprocess.Popen", unexpected)
    assert gtest_adapter.verification_plan(_execution_context(tmp_path))


def test_normalize_valid_host_xml_with_two_cases_passes(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    case = _host_case()
    raw = _raw_result(
        tmp_path,
        case=case,
        kind="passed",
        xml=VALID_XML,
    )
    before = copy.deepcopy(raw)
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert raw == before
    assert result["verdict"] == "passed"
    assert result["failure_class"] is None
    assert result["reason_code"] is None
    assert result["case_id"] == case["id"]
    assert result["level"] == "L2"
    for name in HOST_CASES:
        assert name in result["expected"], result
    assert type(raw["exit_code"]) is int
    assert raw["exit_code"] == 0


@pytest.mark.parametrize(
    ("location", "attribute", "value"),
    [
        pytest.param("root", "failures", 1, id="root-failures"),
        pytest.param("root", "errors", 1, id="root-errors"),
        pytest.param("root", "skipped", 1, id="root-skipped"),
        pytest.param("root", "disabled", 1, id="root-disabled"),
        pytest.param("root", "tests", 1, id="root-tests-low"),
        pytest.param("root", "tests", 3, id="root-tests-high"),
        pytest.param("suite", "failures", 1, id="suite-failures"),
        pytest.param("suite", "errors", 1, id="suite-errors"),
        pytest.param("suite", "skipped", 1, id="suite-skipped"),
        pytest.param("suite", "disabled", 1, id="suite-disabled"),
        pytest.param("suite", "tests", 1, id="suite-tests-low"),
        pytest.param("suite", "tests", 3, id="suite-tests-high"),
    ],
)
def test_normalize_contradictory_xml_summary_never_passes_without_failure_child(
    gtest_adapter: Any,
    tmp_path: Path,
    location: str,
    attribute: str,
    value: int,
) -> None:
    xml = _host_xml_with_summary(location, attribute, value)
    assert "<failure" not in xml
    assert "<error" not in xml
    assert "<skipped" not in xml
    raw = _raw_result(
        tmp_path / f"{location}-{attribute}-{value}",
        case=_host_case(),
        kind="passed",
        xml=xml,
    )
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert result["reason_code"], result


@pytest.mark.parametrize(
    "kind",
    ["malformed_xml", "device_unavailable"],
)
def test_normalize_truthful_non_passed_kind_with_valid_xml_cannot_pass(
    gtest_adapter: Any,
    tmp_path: Path,
    kind: str,
) -> None:
    raw = _without_product_binding(
        _raw_result(
            tmp_path / kind,
            case=_host_case(),
            kind=kind,
            xml=VALID_XML,
        )
    )
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert result["reason_code"], result


@pytest.mark.parametrize("level", ["L0", "L1", "L3"])
def test_normalize_host_pass_requires_exact_l2(
    gtest_adapter: Any,
    tmp_path: Path,
    level: str,
) -> None:
    raw = _without_product_binding(
        _raw_result(
            tmp_path / level,
            case=_host_case(),
            kind="passed",
            level=level,
            xml=VALID_XML,
        )
    )
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert result["reason_code"], result


@pytest.mark.parametrize("level", ["L0", "L1", "L2"])
def test_normalize_device_pass_requires_exact_l3(
    gtest_adapter: Any,
    tmp_path: Path,
    level: str,
) -> None:
    raw = _without_product_binding(
        _raw_result(
            tmp_path / level,
            case=_device_case(),
            kind="passed",
            level=level,
            xml=VALID_DEVICE_XML,
            device_result=True,
        )
    )
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert result["reason_code"], result


def test_host_pass_binds_exact_product_argv_cwd_and_binary(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _raw_result(
        tmp_path / "baseline",
        case=_host_case(),
        kind="passed",
        xml=VALID_XML,
    )
    assert gtest_adapter.normalize_result(baseline)["verdict"] == "passed"

    run_root = Path(baseline["execution_context"]["run_root"]).resolve()
    alternate_cwd = run_root / "alternate"
    alternate_cwd.mkdir()
    mutations: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
        (
            "binary",
            lambda raw: raw["argv"].__setitem__(
                0,
                str(run_root / "reports" / "gtest-report.json"),
            ),
        ),
        (
            "filter",
            lambda raw: raw["argv"].__setitem__(
                1,
                f"--gtest_filter={HOST_CASES[0]}",
            ),
        ),
        (
            "xml-output",
            lambda raw: raw["argv"].__setitem__(
                2,
                f"--gtest_output=xml:{alternate_cwd / 'other.xml'}",
            ),
        ),
        (
            "cwd",
            lambda raw: raw.__setitem__("cwd", str(alternate_cwd)),
        ),
    ]
    loopholes: list[str] = []
    for name, mutate in mutations:
        raw = copy.deepcopy(baseline)
        mutate(raw)
        result = _assert_result(gtest_adapter.normalize_result(raw))
        if result["verdict"] == "passed":
            loopholes.append(name)
    assert loopholes == []


@pytest.mark.parametrize(
    ("execution_kind", "failure_class"),
    [
        pytest.param("future_execution_kind", None, id="unknown-kind"),
        pytest.param("", None, id="empty-kind"),
        pytest.param("product_test_run", "timeout", id="contradictory-failure"),
    ],
)
def test_native_pass_requires_exact_product_execution_metadata(
    gtest_adapter: Any,
    tmp_path: Path,
    execution_kind: str,
    failure_class: str | None,
) -> None:
    raw = _raw_result(
        tmp_path,
        case=_host_case(),
        kind="passed",
        xml=VALID_XML,
    )
    baseline = _assert_result(gtest_adapter.normalize_result(raw))
    assert baseline["verdict"] == "passed", baseline
    raw["execution_evidence"]["execution_kind"] = execution_kind
    if failure_class is not None:
        raw["adapter_classification"]["failure_class"] = failure_class
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert result["reason_code"], result


@pytest.mark.parametrize(
    "invalid_element",
    [
        pytest.param(None, id="null"),
        pytest.param({"unexpected": True}, id="object"),
        pytest.param(["nested"], id="array"),
        pytest.param("", id="empty-string"),
    ],
)
def test_native_pass_does_not_filter_invalid_raw_argv_elements(
    gtest_adapter: Any,
    tmp_path: Path,
    invalid_element: object,
) -> None:
    raw = _raw_result(
        tmp_path,
        case=_host_case(),
        kind="passed",
        xml=VALID_XML,
    )
    baseline = _assert_result(gtest_adapter.normalize_result(raw))
    assert baseline["verdict"] == "passed", baseline
    raw["argv"].append(copy.deepcopy(invalid_element))
    try:
        result = gtest_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"invalid argv escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    assert checked["verdict"] != "passed", checked
    assert checked["reason_code"], checked


def test_device_pass_binds_exact_ontarget_argv_cwd_and_l2_binary(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _valid_device_raw(tmp_path / "baseline")
    assert gtest_adapter.normalize_result(baseline)["verdict"] == "passed"

    run_root = Path(baseline["execution_context"]["run_root"]).resolve()
    alternate_cwd = run_root / "alternate"
    alternate_cwd.mkdir()
    mutations: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
        (
            "binary",
            lambda raw: raw["argv"].__setitem__(
                raw["argv"].index("--binary") + 1,
                str(ARM_BINARY),
            ),
        ),
        (
            "serial",
            lambda raw: raw["argv"].__setitem__(
                raw["argv"].index("--serial") + 1,
                "COM-DIFFERENT",
            ),
        ),
        (
            "case",
            lambda raw: raw["argv"].__setitem__(
                raw["argv"].index("--case") + 1,
                "AcapTest.unexpected_node",
            ),
        ),
        (
            "cwd",
            lambda raw: raw.__setitem__("cwd", str(alternate_cwd)),
        ),
    ]
    loopholes: list[str] = []
    for name, mutate in mutations:
        raw = copy.deepcopy(baseline)
        mutate(raw)
        result = _assert_result(gtest_adapter.normalize_result(raw))
        if result["verdict"] == "passed":
            loopholes.append(name)
    assert loopholes == []

    raw = copy.deepcopy(baseline)
    binding = _artifact_binding(raw, "binary")
    binding["path"] = ARM_BINARY.relative_to(TEST_CASES_ROOT).as_posix()
    binding["sha256"] = _sha256_file(ARM_BINARY)
    if gtest_adapter.normalize_result(raw)["verdict"] == "passed":
        loopholes.append("artifact-not-current-run")
    assert loopholes == []


@pytest.mark.parametrize(
    "variant",
    [
        "absent",
        "none",
        "string-zero",
        "boolean",
        "nonzero",
        "unknown-classification",
    ],
)
def test_normalize_invalid_exit_or_unknown_classification_fails_closed(
    gtest_adapter: Any,
    tmp_path: Path,
    variant: str,
) -> None:
    raw = _raw_result(
        tmp_path / variant,
        case=_host_case(),
        kind="passed",
        xml=VALID_XML,
    )
    if variant == "absent":
        raw.pop("exit_code")
    elif variant == "none":
        raw["exit_code"] = None
    elif variant == "string-zero":
        raw["exit_code"] = "0"
    elif variant == "boolean":
        raw["exit_code"] = True
    elif variant == "nonzero":
        raw["exit_code"] = 2
    elif variant == "unknown-classification":
        raw["adapter_classification"]["kind"] = "future_unknown_kind"
    else:
        raise AssertionError(variant)

    result = _assert_result(gtest_adapter.normalize_result(raw))
    expected = (
        {"infrastructure_failed"}
        if variant == "nonzero"
        else {"not_run", "blocked"}
    )
    assert result["verdict"] in expected, result
    assert result["reason_code"], result


@pytest.mark.parametrize(
    ("field", "value", "set_failure_kind"),
    [
        ("side", [], False),
        ("level", {}, False),
        ("adapter_classification.kind", [], False),
        ("adapter_classification.failure_class", {}, True),
        ("execution_evidence.execution_kind", [], False),
    ],
)
def test_normalize_malformed_json_enum_types_never_raise(
    gtest_adapter: Any,
    tmp_path: Path,
    field: str,
    value: object,
    set_failure_kind: bool,
) -> None:
    raw = _without_product_binding(
        _raw_result(
            tmp_path,
            case=_host_case(),
            kind="passed",
            xml=VALID_XML,
        )
    )
    if set_failure_kind:
        raw["adapter_classification"]["kind"] = "test_assertion_failed"
    target: dict[str, Any] = raw
    parts = field.split(".")
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = value
    try:
        result = gtest_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"{field} escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    assert checked["verdict"] != "passed", checked
    assert checked["reason_code"], checked


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("target-object-kind", [], id="target-kind-array"),
        pytest.param("target-object-kind", {}, id="target-kind-object"),
        pytest.param("sample-framework", [], id="sample-framework-array"),
        pytest.param("sample-framework", {}, id="sample-framework-object"),
    ],
)
def test_public_match_and_plan_reject_structured_case_or_sample_enums(
    gtest_adapter: Any,
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    if field == "target-object-kind":
        case = _device_case()
        case["target_object"]["kind"] = copy.deepcopy(value)
        capability = _capability(target="device")
        target = "device"
    elif field == "sample-framework":
        case = _host_case()
        capability = _capability()
        capability["golden_samples"][0]["framework"] = copy.deepcopy(value)
        target = "host"
    else:
        raise AssertionError(field)
    repository = _repository(target=target, capability=capability)
    try:
        match = gtest_adapter.match(case, repository)
        plan = gtest_adapter.verification_plan(
            _execution_context(
                tmp_path,
                case=case,
                repository=repository,
                capability=capability,
            )
        )
    except Exception as exc:
        pytest.fail(
            f"{field} escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    assert match["matched"] is False, match
    assert match["reason_codes"], match
    assert plan == [], plan


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("target-object-kind", [], id="target-kind-array"),
        pytest.param("target-object-kind", {}, id="target-kind-object"),
        pytest.param("sample-framework", [], id="sample-framework-array"),
        pytest.param("sample-framework", {}, id="sample-framework-object"),
    ],
)
def test_normalize_structured_case_or_sample_enums_returns_blocked(
    gtest_adapter: Any,
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    if field == "target-object-kind":
        raw = _valid_device_raw(tmp_path)
        raw["execution_context"]["case"]["target_object"]["kind"] = (
            copy.deepcopy(value)
        )
    elif field == "sample-framework":
        raw = _raw_result(
            tmp_path,
            case=_host_case(),
            kind="passed",
            xml=VALID_XML,
        )
        raw["execution_context"]["capability"]["golden_samples"][0][
            "framework"
        ] = copy.deepcopy(value)
    else:
        raise AssertionError(field)
    try:
        result = gtest_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"{field} escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    assert checked["verdict"] in {"blocked", "not_run"}, checked
    assert checked["failure_class"] is None, checked
    assert checked["reason_code"], checked


def test_normalize_artifact_run_ids_are_bound(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _raw_result(
        tmp_path / "baseline",
        case=_host_case(),
        kind="passed",
        xml=VALID_XML,
    )
    assert gtest_adapter.normalize_result(baseline)["verdict"] == "passed"
    roles = [
        item["role"]
        for item in baseline["execution_evidence"]["artifact_bindings"]
    ]
    assert set(roles) == {"stdout", "stderr", "xml", "report", "binary"}

    run_id_loopholes: list[str] = []
    for role in roles:
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role)["run_id"] = "RUN-STALE-C10"
        if gtest_adapter.normalize_result(raw)["verdict"] == "passed":
            run_id_loopholes.append(role)
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role).pop("run_id")
        if gtest_adapter.normalize_result(raw)["verdict"] == "passed":
            run_id_loopholes.append(f"{role}:missing")
    raw = copy.deepcopy(baseline)
    raw["execution_evidence"]["run_id"] = "RUN-STALE-C10"
    if gtest_adapter.normalize_result(raw)["verdict"] == "passed":
        run_id_loopholes.append("execution_evidence.run_id")
    assert run_id_loopholes == []


def test_normalize_actual_artifact_hashes_are_bound(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _raw_result(
        tmp_path / "baseline",
        case=_host_case(),
        kind="passed",
        xml=VALID_XML,
    )
    assert gtest_adapter.normalize_result(baseline)["verdict"] == "passed"
    roles = [
        item["role"]
        for item in baseline["execution_evidence"]["artifact_bindings"]
    ]
    hash_loopholes: list[str] = []
    for role in roles:
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role)["sha256"] = "0" * 64
        if gtest_adapter.normalize_result(raw)["verdict"] == "passed":
            hash_loopholes.append(f"{role}:declared")
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role).pop("sha256")
        if gtest_adapter.normalize_result(raw)["verdict"] == "passed":
            hash_loopholes.append(f"{role}:missing")

        raw = copy.deepcopy(baseline)
        run_root = Path(raw["execution_context"]["run_root"]).resolve()
        binding = _artifact_binding(raw, role)
        artifact_path = run_root / binding["path"]
        with artifact_path.open("ab") as handle:
            handle.write(b"\n")
        if gtest_adapter.normalize_result(raw)["verdict"] == "passed":
            hash_loopholes.append(f"{role}:bytes-changed")
    assert hash_loopholes == []


def test_normalize_list_tests_alone_is_never_passed(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        case=_host_case(),
        kind="list_tests_passed",
        xml=None,
        product_run=False,
    )
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] != "passed"
    assert result["reason_code"]
    assert _has_any(result, ("list", "execution", "product", "not_run", "blocked"))


@pytest.mark.parametrize(
    ("kind", "xml", "exit_code", "expected_verdicts", "tokens"),
    [
        pytest.param(
            "test_assertion_failed",
            (
                '<testsuites tests="2" failures="1" errors="0">'
                '<testsuite name="SmokeTest" tests="2" failures="1" errors="0">'
                '<testcase name="FixtureRuns"><failure>assert</failure></testcase>'
                '<testcase name="StringContains" />'
                "</testsuite></testsuites>"
            ),
            1,
            {"test_failed"},
            ("test", "failed", "assert"),
            id="test-failure",
        ),
        pytest.param(
            "timeout",
            None,
            124,
            {"infrastructure_failed"},
            ("timeout", "infrastructure"),
            id="timeout",
        ),
        pytest.param(
            "unknown_nonzero",
            None,
            7,
            {"infrastructure_failed"},
            ("unknown", "infrastructure"),
            id="unknown-nonzero",
        ),
        pytest.param(
            "malformed_xml",
            "<testsuites>",
            0,
            {"not_run", "blocked"},
            ("xml", "malformed", "not_run", "blocked"),
            id="malformed-xml",
        ),
    ],
)
def test_normalize_raw_failure_classes_fail_closed(
    gtest_adapter: Any,
    tmp_path: Path,
    kind: str,
    xml: str | None,
    exit_code: int,
    expected_verdicts: set[str],
    tokens: Sequence[str],
) -> None:
    raw = _raw_result(
        tmp_path,
        case=_host_case(),
        kind=kind,
        xml=xml,
        exit_code=exit_code,
    )
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] in expected_verdicts, result
    assert _has_any(result, tokens), result


def test_normalize_missing_evidence_or_one_expected_case_never_passes(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    missing = _raw_result(
        tmp_path / "missing",
        case=_host_case(),
        kind="passed",
        xml=None,
    )
    missing["evidence_paths"] = []
    one_case_xml = VALID_XML.replace(
        '    <testcase classname="SmokeTest" name="StringContains" '
        'file="examples/smoke_test.cpp" time="0.001" />\n',
        "",
    ).replace(
        'tests="2" failures="0" errors="0">\n'
        '  <testsuite name="SmokeTest" tests="2"',
        'tests="1" failures="0" errors="0">\n'
        '  <testsuite name="SmokeTest" tests="1"',
    )
    incomplete = _raw_result(
        tmp_path / "incomplete",
        case=_host_case(),
        kind="passed",
        xml=one_case_xml,
    )
    for raw in (missing, incomplete):
        result = _assert_result(gtest_adapter.normalize_result(raw))
        assert result["verdict"] != "passed"
        assert result["reason_code"]


def test_normalize_device_claim_without_device_result_is_not_run(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        case=_device_case(),
        kind="passed",
        level="L3",
        xml=None,
        device_result=False,
    )
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] == "not_run"
    assert result["failure_class"] is None
    assert result["reason_code"]
    assert _has_any(result, ("device", "result", "not_run", "missing"))
    assert result["verdict"] != "passed"


def test_normalize_valid_device_result_binds_case_sample_and_device(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _valid_device_raw(tmp_path)
    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result
    assert result["device_id_masked"] == _device_case()["test_data"][
        "device_id_masked"
    ]
    assert DEVICE_CASE in result["expected"]


@pytest.mark.parametrize("mismatch", ["expected-node", "device-id"])
def test_normalize_wrong_expected_node_or_device_cannot_pass(
    gtest_adapter: Any,
    tmp_path: Path,
    mismatch: str,
) -> None:
    raw = _valid_device_raw(tmp_path / mismatch)
    if mismatch == "expected-node":
        wrong_case = "AcapTest.unexpected_node"
        xml_path = Path(raw["xml_path"])
        _write(
            xml_path,
            VALID_DEVICE_XML.replace(
                'name="init_null_attr_returns_enullptr"',
                'name="unexpected_node"',
            ),
        )
        _refresh_artifact_binding(raw, "xml")
        raw["expected"] = wrong_case
        raw["execution_evidence"]["expected_cases"] = [wrong_case]
    elif mismatch == "device-id":
        raw["execution_evidence"]["device_id_masked"] = "CV610-****-WRONG"
    else:
        raise AssertionError(mismatch)

    result = _assert_result(gtest_adapter.normalize_result(raw))
    assert result["verdict"] in {"not_run", "blocked"}, result
    assert _has_any(
        result,
        ("expected", "target", "case", "device", "mismatch"),
    )


def test_normalize_rejects_external_entity_xml(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    xml = (
        '<!DOCTYPE testsuites [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        '<testsuites tests="2" failures="0" errors="0">'
        '<testsuite name="SmokeTest" tests="2" failures="0" errors="0">'
        '<testcase name="FixtureRuns">&xxe;</testcase>'
        '<testcase name="StringContains" />'
        "</testsuite></testsuites>"
    )
    result = _assert_result(
        gtest_adapter.normalize_result(
            _raw_result(
                tmp_path,
                case=_host_case(),
                kind="passed",
                xml=xml,
            )
        )
    )
    assert result["verdict"] != "passed"
    assert _has_any(result, ("xml", "safe", "blocked", "not_run"))


def test_plan_preserves_environment_timeout_and_artifact_contract(
    gtest_adapter: Any,
    tmp_path: Path,
) -> None:
    plan = gtest_adapter.verification_plan(_execution_context(tmp_path))
    assert plan
    allowed_env = {
        "CTEST_OUTPUT_ON_FAILURE",
        "GTEST_OUTPUT",
        "TEMP",
        "TMP",
        "TMPDIR",
    }
    for step in plan:
        assert set(step["env"]) <= allowed_env, step["env"]
        assert 1 <= step["timeout_seconds"] <= 300
        assert step["timeout_seconds"] <= max(
            context_timeout
            for context_timeout in (
                _host_case()["test_data"]["configure_timeout_seconds"],
                _host_case()["test_data"]["build_timeout_seconds"],
                _host_case()["test_data"]["execution_timeout_seconds"],
            )
        )
        for artifact in step["artifacts"]:
            assert artifact
            assert not Path(artifact).is_absolute()


def test_arm_binary_evidence_is_static_and_hashes_are_current(
    gtest_adapter: Any,
) -> None:
    capability = gtest_adapter.probe(_repository(target="device"))
    records = [
        *capability["golden_samples"],
        *capability["device_evidence"],
        *capability["evidence_refs"],
    ]
    binary_records = [
        item
        for item in records
        if item.get("relative_path")
        == ARM_BINARY.relative_to(TEST_CASES_ROOT).as_posix()
    ]
    assert binary_records
    assert all(item["sha256"] == EXPECTED_HASHES["arm_binary"] for item in binary_records)
    assert all(
        item.get("executed") is not True
        for item in binary_records
        if "executed" in item
    )
    assert not any(
        item.get("execution_claim") == "executed"
        for item in binary_records
    )


def test_real_evidence_paths_and_golden_nodes_are_frozen(
    gtest_adapter: Any,
) -> None:
    assert _sha256_file(SMOKE_SOURCE) == EXPECTED_HASHES["smoke_source"]
    assert _sha256_file(SMOKE_CMAKE) == EXPECTED_HASHES["smoke_cmake"]
    capability = gtest_adapter.probe(_repository())
    nodes = {
        item.get("node_id")
        for item in capability["golden_samples"]
        if item.get("execution_target") == "host"
    }
    assert set(HOST_CASES) <= nodes
    assert SMOKE_SOURCE.is_file()
    assert ARM_BINARY.is_file()
