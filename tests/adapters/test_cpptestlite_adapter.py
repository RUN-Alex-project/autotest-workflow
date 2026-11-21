from __future__ import annotations

import copy
import hashlib
import importlib
import inspect
import json
import re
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
ADAPTER_PATH = (
    ROOT / "autotest_workflow" / "adapters" / "cpptestlite_adapter.py"
)
ADAPTER_MODULE = "autotest_workflow.adapters.cpptestlite_adapter"

OH_ROOT = (
    Path(r"D:\jiangsongrun\Test\轻智能2.0\openharmony\接口测试穿刺")
    / "reference-sources"
)
SUITE_ROOT = (
    OH_ROOT
    / "test"
    / "xts"
    / "acts"
    / "startup_lite"
    / "syspara_posix"
)
SOURCE_PATH = SUITE_ROOT / "src" / "ParameterTest.cpp"
BUILD_GN = SUITE_ROOT / "BUILD.gn"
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
XDEVICE_README = OH_ROOT / "test" / "testfwk" / "xdevice" / "README_zh.md"

EXPECTED_HASHES = {
    "source": (
        "a5d93767df22804bb291d8a124042953a1ea8251711c8e873abc5fefc8ac91ca"
    ),
    "build_gn": (
        "cc8c728a8ffa0d505b13a641cc1dd1f8688be1d519f33a0fefe94942f8036cf2"
    ),
    "xdevice_driver": (
        "df6c3649838fa2c277fae00e28f781157111476010cee2f0eee54f99cf8fe478"
    ),
    "xdevice_readme": (
        "54a213d4a3a0f6e6ecd8acb0f246eb3586e1035f500206def8ef2972871a17be"
    ),
}
SUITE_NAME = "ActsParameterTest"
FIXTURE_NAME = "ParameterTest"
KNOWN_CASE = "SUB_START_Para_Setting_Legal_0010"
SUITE_ARTIFACT_ROLE = "suite_binary"
SUITE_ARTIFACT_RELATIVE = f"executor-artifacts/{SUITE_NAME}"
RUN_ID = "RUN-C11-CPPTESTLITE-STATIC"
RUN_STARTED = "2026-11-21T08:10:00Z"
RUN_FINISHED = "2026-11-21T08:10:10Z"
ENVIRONMENT_FINGERPRINT = "e" * 64
UNKNOWN_REVISION = "UNKNOWN-REFERENCE-SOURCES-NO-GIT"
NO_GIT_STATUS_DIGEST = (
    "70d8773a1c626a13adcbebf3bbb5ce8af1e29b1b054988d25401e009b54faaeb"
)
VALID_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<testsuites tests="1" failures="0" errors="0">\n'
    f'  <testsuite name="{FIXTURE_NAME}" tests="1" failures="0" errors="0">\n'
    f'    <testcase classname="{FIXTURE_NAME}" name="{KNOWN_CASE}" '
    'time="0.001" />\n'
    "  </testsuite>\n"
    "</testsuites>\n"
)
LEGACY_BUILD_TARGET_XML = VALID_XML.replace(FIXTURE_NAME, SUITE_NAME)


def _cpptestlite_xml_with_summary(
    location: str,
    attribute: str,
    value: int,
) -> str:
    root_summary = {
        "tests": 1,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "disabled": 0,
    }
    suite_summary = {
        "tests": 1,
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
        f'  <testsuite name="{FIXTURE_NAME}" '
        f'tests="{suite_summary["tests"]}" '
        f'failures="{suite_summary["failures"]}" '
        f'errors="{suite_summary["errors"]}" '
        f'skipped="{suite_summary["skipped"]}" '
        f'disabled="{suite_summary["disabled"]}">\n'
        f'    <testcase classname="{FIXTURE_NAME}" name="{KNOWN_CASE}" />\n'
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
            "autotest_workflow/adapters/cpptestlite_adapter.py does not exist",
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
    adapter_class = getattr(module, "CppTestLiteAdapter", None)
    if adapter_class is None:
        pytest.fail(
            "production-missing: CppTestLiteAdapter is not exported",
            pytrace=False,
        )
    return adapter_class


@pytest.fixture
def cpptestlite_adapter() -> Any:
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
    kind: str,
    **extra: Any,
) -> dict[str, Any]:
    assert path.is_file(), path
    return {
        "evidence_id": evidence_id,
        "relative_path": path.relative_to(OH_ROOT).as_posix(),
        "sha256": _sha256_file(path),
        "size_bytes": path.stat().st_size,
        "kind": kind,
        "executed": False,
        **extra,
    }


def _case() -> dict[str, Any]:
    return {
        "id": "TC_C11_CPPTESTLITE_SYSPARA",
        "automation_status": "automatable",
        "routing": {
            "test_surface": "native_api",
            "execution_target": "device",
            "runtime": "openharmony_small",
            "framework_hint": "CppTestLite",
        },
        "target_object": {
            "kind": "cpptestlite_suite",
            "identifier": SUITE_NAME,
            "relative_path": (
                "test/xts/acts/startup_lite/syspara_posix/BUILD.gn"
            ),
        },
        "test_data": {
            "repository_revision": UNKNOWN_REVISION,
            "source_file": (
                "test/xts/acts/startup_lite/syspara_posix/src/"
                "ParameterTest.cpp"
            ),
            "build_file": (
                "test/xts/acts/startup_lite/syspara_posix/BUILD.gn"
            ),
            "suite_name": SUITE_NAME,
            "xml_fixture_name": FIXTURE_NAME,
            "known_cases": [KNOWN_CASE],
            "product_name": "ipcamera",
            "device_kernel": "liteos",
            "device_id_masked": "OH-SMALL-****-C11",
            "xdevice_entry": (
                "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/"
                "cpp_driver_lite.py"
            ),
            "default_work_dir": (
                ".hi-super-dev/sdd/evidence/c11-cpptestlite"
            ),
        },
        "required_verification_level": "L3",
    }


def _capability(
    *,
    status: str = "ready",
    missing: list[str] | None = None,
) -> dict[str, Any]:
    source = _evidence(
        "EV-CPPTEST-SOURCE",
        SOURCE_PATH,
        kind="implementation",
    )
    build = _evidence(
        "EV-CPPTEST-BUILD-GN",
        BUILD_GN,
        kind="config",
    )
    driver = _evidence(
        "EV-CPPTEST-XDEVICE-DRIVER",
        XDEVICE_DRIVER,
        kind="entrypoint",
        framework="xDevice+CppTestLite",
    )
    readme = _evidence(
        "EV-CPPTEST-XDEVICE-README",
        XDEVICE_README,
        kind="device",
        framework="xDevice",
    )
    return {
        "adapter_id": "cpptestlite",
        "adapter_version": ADAPTERS_BY_ID["cpptestlite"].adapter_version,
        "support_status": status,
        "implementation_evidence": [source, build],
        "golden_samples": [
            {
                **source,
                "suite_name": SUITE_NAME,
                "fixture_name": FIXTURE_NAME,
                "node_id": f"{FIXTURE_NAME}.{KNOWN_CASE}",
                "framework": "CppTestLite",
                "execution_target": "device",
            }
        ],
        "execution_entries": [
            {
                **build,
                "framework": "CppTestLite",
                "execution_target": "device",
                "target": SUITE_NAME,
                "argv": ["gn", "desc", ".", SUITE_NAME],
                "executed": False,
                "runtime_availability": "not_verified",
            },
            {
                **driver,
                "execution_target": "device",
                "runner": "xDevice+CppTestLite",
                "argv": [
                    "python",
                    "-m",
                    "xdevice",
                    "run",
                    "acts",
                    "-l",
                    SUITE_NAME,
                ],
                "executed": False,
                "runtime_availability": "not_verified",
            },
        ],
        "runtime_evidence": [
            {
                "evidence_id": "EV-CPPTEST-XDEVICE-PYTHON",
                **driver,
                "runtime": "python>=3.7.5",
                "availability": "not_verified",
            }
        ],
        "device_evidence": [
            {
                "evidence_id": "EV-CPPTEST-DEVICE-DOC",
                **readme,
                "device_label": "ipcamera",
                "transport": "serial",
                "availability": "not_verified",
            }
        ],
        "missing": list(missing or []),
        "conflicting": [],
        "evidence_refs": [
            {
                "evidence_id": item["evidence_id"],
                "relative_path": item["relative_path"],
                "sha256": item["sha256"],
            }
            for item in (source, build, driver, readme)
        ],
    }


def _repository(
    *,
    capability: Mapping[str, Any] | None = None,
    legacy_unknown_metadata: bool = False,
) -> dict[str, Any]:
    selected = copy.deepcopy(dict(capability or _capability()))
    repository_metadata: dict[str, Any] = {
        "requested_path": str(OH_ROOT),
        "resolved_path": str(OH_ROOT),
        "git_available": False,
        "git_head": None,
        "git_stable": True,
        "branch": None,
        "dirty": False,
        "status_digest": NO_GIT_STATUS_DIGEST,
        "remote_masked": None,
    }
    if legacy_unknown_metadata:
        repository_metadata.update(
            {
                "git_head": UNKNOWN_REVISION,
                "branch": None,
                "dirty": None,
                "status_digest": None,
            }
        )
    return {
        "schema_version": "1.0",
        "adapter_registry_version": ADAPTER_REGISTRY_VERSION,
        "adapter_versions": [
            {
                "adapter_id": "cpptestlite",
                "adapter_version": ADAPTERS_BY_ID[
                    "cpptestlite"
                ].adapter_version,
            }
        ],
        "source_design_path": "design_interface.json",
        "source_design_sha256": EXPECTED_HASHES["source"],
        "source_test_cases_path": "test_cases.json",
        "source_test_cases_sha256": EXPECTED_HASHES["build_gn"],
        "repository": repository_metadata,
        "capabilities": [selected],
        "evidence": [],
        "errors": [],
        "generated_at": "2026-11-21T00:00:00Z",
    }


def _route(
    case: Mapping[str, Any],
    capability: Mapping[str, Any],
) -> dict[str, Any]:
    routing = case["routing"]
    return {
        "adapter_id": "cpptestlite",
        "test_surface": routing["test_surface"],
        "execution_target": routing["execution_target"],
        "runtime": routing["runtime"],
        "framework": "CppTestLite",
        "runner": "xDevice+CppTestLite",
        "dependency_mode": "real",
        "support_status": capability["support_status"],
    }


def _execution_context(
    tmp_path: Path,
    *,
    case: Mapping[str, Any] | None = None,
    repository: Mapping[str, Any] | None = None,
    capability: Mapping[str, Any] | None = None,
    legacy_unknown_metadata: bool = False,
) -> dict[str, Any]:
    run_root = tmp_path / "run"
    run_root.mkdir(parents=True, exist_ok=True)
    selected_case = copy.deepcopy(dict(case or _case()))
    selected_repository = copy.deepcopy(
        dict(
            repository
            or _repository(
                legacy_unknown_metadata=legacy_unknown_metadata,
            )
        )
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
        "adapter_id": "cpptestlite",
        "route_kind": "single",
        "route": route,
        "routes_by_side": None,
        "comparison": None,
        "support_status": selected_capability["support_status"],
        "evidence_refs": [
            item["evidence_id"]
            for item in selected_capability["evidence_refs"]
        ],
        "reason_codes": ["cpptestlite_capability_ready"],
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
        "current_repository_head": UNKNOWN_REVISION,
        "current_repository_status_digest": selected_repository[
            "repository"
        ]["status_digest"],
        "run_root": str(run_root),
        "capability": selected_capability,
        "repository": probe,
    }


def _assert_step(step: object) -> dict[str, Any]:
    assert isinstance(step, dict), step
    assert _required_keys(VerificationStep) <= set(step), step
    assert isinstance(step["step_id"], str) and step["step_id"]
    assert step["level"] in {"L0", "L1", "L2", "L3"}
    assert _string_list(step["argv"]) and step["argv"]
    assert all(
        "\n" not in value and "\r" not in value
        for value in step["argv"]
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


def _without_suite_binary(raw: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(raw)
    evidence = result["execution_evidence"]
    evidence["artifact_bindings"] = [
        item
        for item in evidence["artifact_bindings"]
        if item.get("role") != SUITE_ARTIFACT_ROLE
    ]
    return result


def _xdevice_runtime_argv() -> list[str]:
    return [
        "python",
        "-m",
        "xdevice",
        "run",
        "acts",
        "-l",
        SUITE_NAME,
    ]


def _legacy_build_target_contract() -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
]:
    case = _case()
    case["test_data"]["xml_fixture_name"] = SUITE_NAME
    capability = _capability()
    capability["golden_samples"][0]["node_id"] = (
        f"{SUITE_NAME}.{KNOWN_CASE}"
    )
    capability["golden_samples"][0]["fixture_name"] = SUITE_NAME
    repository = _repository(
        capability=capability,
        legacy_unknown_metadata=True,
    )
    return case, repository, capability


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


def _raw_result(
    tmp_path: Path,
    *,
    kind: str,
    case: Mapping[str, Any] | None = None,
    repository: Mapping[str, Any] | None = None,
    capability: Mapping[str, Any] | None = None,
    xml: str | None = None,
    exit_code: int | None = 0,
    device_result: bool = False,
    product_run: bool = True,
    legacy_unknown_metadata: bool = False,
) -> dict[str, Any]:
    context = _execution_context(
        tmp_path,
        case=case,
        repository=repository,
        capability=capability,
        legacy_unknown_metadata=legacy_unknown_metadata,
    )
    selected_case = context["case"]
    selected_test_data = selected_case.get("test_data")
    fixture_name = (
        selected_test_data.get("xml_fixture_name")
        if isinstance(selected_test_data, Mapping)
        else None
    )
    if not isinstance(fixture_name, str) or not fixture_name:
        fixture_name = FIXTURE_NAME
    run_root = Path(context["run_root"]).resolve()
    stdout_path = run_root / "logs" / "xdevice.stdout.log"
    stderr_path = run_root / "logs" / "xdevice.stderr.log"
    xml_path = run_root / "reports" / "result" / "ActsParameterTest.xml"
    report_path = xml_path
    list_path = run_root / "reports" / "ActsParameterTest.list.txt"
    suite_binary_path = run_root / SUITE_ARTIFACT_RELATIVE
    _write(stdout_path, "[==========] 1 test from ActsParameterTest ran.\n")
    _write(stderr_path, "")
    _write(
        list_path,
        f"{FIXTURE_NAME}.\n  {KNOWN_CASE}\n",
    )
    _write(
        suite_binary_path,
        b"controlled-current-run-cpptestlite-suite-artifact\n",
    )
    if xml is not None:
        _write(xml_path, xml)
    evidence_paths = [
        str(stdout_path),
        str(stderr_path),
        str(list_path),
    ]
    if xml is not None:
        evidence_paths.extend([str(xml_path), str(report_path)])
    classification: dict[str, Any] = {"kind": kind}
    if kind == "timeout":
        classification["failure_class"] = "timeout"
    if kind == "unknown_nonzero":
        classification["failure_class"] = "unknown"
    if kind == "device_unavailable":
        classification["reason_code"] = "device_unavailable"
    raw: dict[str, Any] = {
        "execution_context": context,
        "contract_id": "CTR-C11-CPPTESTLITE",
        "vector_id": "VEC-C11-SYSPARA",
        "side": "single",
        "level": "L3",
        "attempt": 1,
        "argv": _xdevice_runtime_argv(),
        "cwd": str(run_root),
        "exit_code": exit_code,
        "started_at": RUN_STARTED,
        "finished_at": RUN_FINISHED,
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
        "xml_path": str(xml_path) if xml is not None else None,
        "report_path": str(report_path) if xml is not None else None,
        "evidence_paths": evidence_paths,
        "source_revision": UNKNOWN_REVISION,
        "environment_fingerprint": ENVIRONMENT_FINGERPRINT,
        "expected": f"{fixture_name}.{KNOWN_CASE}",
        "observed": "CppTestLite raw evidence candidate",
        "adapter_classification": classification,
        "execution_evidence": {
            "run_id": RUN_ID,
            "execution_kind": "product_test_run" if product_run else "list_tests",
            "product_run": product_run,
            "device_result": device_result,
            "xdevice_result": device_result,
            "list_tests_path": str(list_path),
            "listed_cases": [KNOWN_CASE],
            "build_target": SUITE_NAME,
            "device_id_masked": "OH-SMALL-****-C11",
            "artifact_bindings": [
                *_artifact_bindings(
                    run_root,
                    {
                        "stdout": stdout_path,
                        "stderr": stderr_path,
                        **(
                            {
                                "report": report_path,
                                "xml": xml_path,
                            }
                            if xml is not None
                            else {}
                        ),
                    },
                ),
                {
                    "role": SUITE_ARTIFACT_ROLE,
                    "path": suite_binary_path.relative_to(run_root).as_posix(),
                    "sha256": _sha256_file(suite_binary_path),
                    "run_id": RUN_ID,
                    "build_target": SUITE_NAME,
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
                    "expected": context[
                        "route_decision"
                    ]["source_probe_sha256"],
                    "observed": context[
                        "route_decision"
                    ]["source_probe_sha256"],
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


def test_adapter_is_stateless_and_constructs_without_arguments(
    cpptestlite_adapter: Any,
) -> None:
    second = _load_adapter_class()()
    case = _case()
    repository = _repository()
    assert cpptestlite_adapter.match(case, repository) == second.match(
        case,
        repository,
    )


def test_adapter_exposes_exact_six_protocol_methods(
    cpptestlite_adapter: Any,
) -> None:
    expected = {
        "match": ("case", "repository"),
        "probe": ("repository",),
        "required_inputs": ("case",),
        "implementation_rules": (),
        "verification_plan": ("case",),
        "normalize_result": ("raw",),
    }
    for name, parameters in expected.items():
        method = getattr(cpptestlite_adapter, name)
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


def test_match_real_openharmony_small_device_returns_typed_result(
    cpptestlite_adapter: Any,
) -> None:
    case = _case()
    result = cpptestlite_adapter.match(case, _repository())
    assert _required_keys(AdapterMatch) <= set(result)
    assert result["schema_version"] == "1.0"
    assert result["adapter_id"] == "cpptestlite"
    assert result["matched"] is True
    assert result["confidence"] == pytest.approx(
        confidence_for(case, ADAPTER_RULES_BY_ID["cpptestlite"])
    )
    assert _string_list(result["reason_codes"])
    assert "cpptestlite" in result["required_probe_sections"]


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda case: case["routing"].update(execution_target="host"),
            id="host-target",
        ),
        pytest.param(
            lambda case: case["routing"].update(runtime="embedded_linux"),
            id="wrong-runtime",
        ),
        pytest.param(
            lambda case: case["routing"].update(test_surface="cli"),
            id="wrong-surface",
        ),
        pytest.param(
            lambda case: case["test_data"].pop("suite_name"),
            id="missing-suite",
        ),
        pytest.param(
            lambda case: case["test_data"].pop("xdevice_entry"),
            id="missing-xdevice",
        ),
        pytest.param(
            lambda case: case["test_data"].pop("product_name"),
            id="missing-product",
        ),
    ],
)
def test_match_rejects_unsupported_or_incomplete_case(
    cpptestlite_adapter: Any,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    case = _case()
    mutation(case)
    result = cpptestlite_adapter.match(case, _repository())
    assert result["matched"] is False
    assert result["reason_codes"]


def test_match_rejects_missing_duplicate_and_wrong_capabilities(
    cpptestlite_adapter: Any,
) -> None:
    case = _case()
    missing = _repository()
    missing["capabilities"] = []
    duplicate = _repository()
    duplicate["capabilities"].append(copy.deepcopy(duplicate["capabilities"][0]))
    wrong = _repository()
    wrong["capabilities"][0]["adapter_id"] = "gtest"
    for repository in (missing, duplicate, wrong):
        result = cpptestlite_adapter.match(case, repository)
        assert result["matched"] is False
        assert result["reason_codes"]


def test_probe_returns_capability_deep_copy_without_input_mutation(
    cpptestlite_adapter: Any,
) -> None:
    repository = _repository()
    before = copy.deepcopy(repository)
    result = cpptestlite_adapter.probe(repository)
    assert result == before["capabilities"][0]
    assert result is not before["capabilities"][0]
    assert result["golden_samples"] is not before["capabilities"][0]["golden_samples"]
    result["runtime_evidence"].clear()
    assert repository == before


def test_real_no_git_shape_reaches_static_ready_plan_without_fake_revision(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path)
    repository_section = context["repository"]["repository"]
    assert repository_section["git_available"] is False
    assert repository_section["git_head"] is None
    assert repository_section["branch"] is None
    assert repository_section["dirty"] is False
    assert repository_section["status_digest"] == NO_GIT_STATUS_DIGEST
    assert context["current_repository_head"] == UNKNOWN_REVISION
    assert context["current_repository_status_digest"] == NO_GIT_STATUS_DIGEST
    assert context["case"]["test_data"]["repository_revision"] == UNKNOWN_REVISION
    assert repository_section["git_head"] != UNKNOWN_REVISION

    plan = cpptestlite_adapter.verification_plan(context)
    assert plan, context
    assert [step["level"] for step in plan] == ["L1", "L2", "L3"]
    l3 = plan[-1]
    assert l3["argv"] == _xdevice_runtime_argv()
    assert f"reports/result/{SUITE_NAME}.xml" in l3["artifacts"]


def test_required_inputs_returns_typed_actionable_records(
    cpptestlite_adapter: Any,
) -> None:
    records = cpptestlite_adapter.required_inputs(_case())
    assert records
    pairs = set()
    for item in records:
        assert _required_keys(RequiredInput) <= set(item)
        assert item["field"].startswith("/")
        assert item["message"]
        assert item["blocking"] is True
        pairs.add((item["code"], item["field"]))
    assert len(pairs) == len(records)
    codes = {item["code"] for item in records}
    assert _has_any(codes, ("product", "build", "gn", "target"))
    assert _has_any(codes, ("xdevice", "runner", "device"))
    assert _has_any(codes, ("report", "result", "output"))


def test_required_inputs_preserves_manual_and_blocked_separation(
    cpptestlite_adapter: Any,
) -> None:
    manual = _case()
    manual["automation_status"] = "manual"
    manual["automation_blockers"] = ["manual-review-required"]
    blocked = _case()
    blocked["automation_status"] = "blocked"
    blocked["automation_blockers"] = ["openharmony-product-not-authorized"]
    manual_records = cpptestlite_adapter.required_inputs(manual)
    blocked_records = cpptestlite_adapter.required_inputs(blocked)
    assert _has_any(manual_records, ("manual", "manual-review-required"))
    assert _has_any(
        blocked_records,
        ("blocked", "openharmony-product-not-authorized"),
    )
    assert not _has_any(manual_records, ("upstream", "blocked"))
    assert not _has_any(blocked_records, ("manual",))


def test_implementation_rules_use_real_cpptestlite_assets(
    cpptestlite_adapter: Any,
) -> None:
    rules = cpptestlite_adapter.implementation_rules()
    assert _required_keys(ImplementationRules) <= set(rules)
    assert rules["adapter_id"] == "cpptestlite"
    assert rules["schema_version"] == "1.0"
    serialized = json.dumps(rules, ensure_ascii=True)
    assert "test/xts/acts/startup_lite/syspara_posix" in serialized
    assert "BUILD.gn" in serialized
    assert SUITE_NAME in serialized
    assert _has_any(rules["forbidden_actions"], ("credential", "secret", "token"))
    assert _has_any(rules["forbidden_actions"], ("shell", "authorization"))
    assert _has_any(
        rules["forbidden_actions"],
        ("execute", "device", "build", "subprocess"),
    )


def test_plan_returns_typed_argv_cwd_env_timeout_and_artifacts(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path)
    before = copy.deepcopy(context)
    plan = cpptestlite_adapter.verification_plan(context)
    assert plan
    assert context == before
    for step in plan:
        _assert_step(step)
        assert step["on_missing"] in {"blocked", "not_run"}
        for argument in step["argv"]:
            assert not re.search(r"[;&|`]", argument), argument
    levels = [step["level"] for step in plan]
    assert levels == sorted(levels, key=("L0", "L1", "L2", "L3").index)
    assert {"L1", "L2", "L3"} <= set(levels)


def test_plan_cross_builds_real_suite_in_controlled_output(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path)
    plan = cpptestlite_adapter.verification_plan(context)
    serialized = json.dumps(plan, ensure_ascii=True)
    assert SUITE_NAME in serialized
    assert "ipcamera" in serialized
    assert _has_any(plan, ("gn", "ninja", "build", "product"))
    run_root = Path(context["run_root"]).resolve()
    for step in plan:
        if Path(step["cwd"]).is_absolute():
            cwd = Path(step["cwd"]).resolve()
            assert cwd.is_relative_to(run_root) or cwd == OH_ROOT.resolve()
        assert step["timeout_seconds"] <= 300
        for artifact in step["artifacts"]:
            assert artifact
            assert not Path(artifact).is_absolute()
            assert ".." not in Path(artifact).parts
            assert Path(artifact).as_posix() != (
                f"artifacts/cpptestlite/{SUITE_NAME}"
            )


def test_legacy_plannable_contract_exposes_real_xdevice_report_path(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    case, repository, capability = _legacy_build_target_contract()
    plan = cpptestlite_adapter.verification_plan(
        _execution_context(
            tmp_path,
            case=case,
            repository=repository,
            capability=capability,
        )
    )
    assert plan, "legacy fixture must expose the C-02 path defect directly"
    l2_artifacts = [
        artifact
        for step in plan
        if step["level"] == "L2"
        for artifact in step["artifacts"]
    ]
    assert f"artifacts/cpptestlite/{SUITE_NAME}" not in l2_artifacts
    l3 = [step for step in plan if step["level"] == "L3"]
    assert len(l3) == 1, l3
    assert f"reports/result/{SUITE_NAME}.xml" in l3[0]["artifacts"]


def test_plan_uses_real_xdevice_entry_only_for_device_step(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    plan = cpptestlite_adapter.verification_plan(_execution_context(tmp_path))
    device_steps = [step for step in plan if step["level"] == "L3"]
    assert len(device_steps) == 1
    text = json.dumps(device_steps[0], ensure_ascii=True)
    assert "xdevice" in text.casefold()
    assert SUITE_NAME in text
    assert _has_any(
        device_steps[0],
        ("device", "serial", "xdevice", "ipcamera"),
    )
    assert device_steps[0]["on_missing"] in {"blocked", "not_run"}
    assert device_steps[0]["argv"] == _xdevice_runtime_argv()
    assert Path(device_steps[0]["cwd"]).resolve() == (
        Path(_execution_context(tmp_path)["run_root"]).resolve()
    )
    assert device_steps[0]["artifacts"][0] == (
        f"reports/result/{SUITE_NAME}.xml"
    )
    assert not any(
        any(str(SOURCE_PATH) in argument for argument in step["argv"])
        for step in device_steps
    )


def test_plan_does_not_execute_build_xdevice_or_device(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("verification planning executed an external action")

    monkeypatch.setattr("subprocess.run", unexpected)
    monkeypatch.setattr("subprocess.Popen", unexpected)
    assert cpptestlite_adapter.verification_plan(_execution_context(tmp_path))


def test_plan_rejects_route_source_case_and_runtime_invalidation(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda context: context.update(route_kind="dual"),
        lambda context: context["route"].update(adapter_id="gtest"),
        lambda context: context["route"].update(runtime="embedded_linux"),
        lambda context: context["capability"].update(adapter_id="gtest"),
        lambda context: context["capability"].update(support_status="unknown"),
        lambda context: context["case"].update(id="TC_OTHER"),
        lambda context: context["case"]["test_data"].update(
            suite_name="ActsOtherTest"
        ),
        lambda context: context["case"]["test_data"].update(
            xdevice_entry="test/testfwk/xdevice/missing.py"
        ),
        lambda context: context["repository"].update(
            source_design_sha256="0" * 64
        ),
        lambda context: context["route_decision"]["cases"][0].update(
            decision="capability_gap"
        ),
    ]
    for mutation in mutations:
        context = _execution_context(tmp_path)
        mutation(context)
        assert cpptestlite_adapter.verification_plan(context) == []


def test_plan_rejects_incomplete_or_stale_static_evidence(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda context: context["capability"].update(
            missing=["build_artifact"]
        ),
        lambda context: context["capability"].update(
            conflicting=["xdevice_driver_conflict"]
        ),
        lambda context: context["capability"].update(device_evidence=[]),
        lambda context: context["capability"].update(runtime_evidence=[]),
        lambda context: context["capability"]["golden_samples"][0].update(
            sha256="0" * 64
        ),
        lambda context: context["capability"]["execution_entries"][0].update(
            relative_path=(
                "test/xts/acts/startup_lite/syspara_posix/missing.gn"
            )
        ),
        lambda context: context["capability"]["execution_entries"][1].update(
            runner="missing_xdevice_driver"
        ),
        lambda context: context["repository"].update(capabilities=[]),
    ]
    for mutation in mutations:
        context = _execution_context(tmp_path)
        mutation(context)
        assert cpptestlite_adapter.verification_plan(context) == []


def test_plan_rejects_each_missing_selected_record_hash(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _capability()
    records = _selected_hash_records(baseline)
    assert records
    unprotected: list[str] = []
    for section, index in records:
        capability = copy.deepcopy(baseline)
        record = capability[section][index]
        assert "sha256" in record, (section, index, record)
        record.pop("sha256")
        repository = _repository(capability=capability)
        context = _execution_context(
            tmp_path / f"{section}-{index}",
            repository=repository,
            capability=capability,
        )
        plan = cpptestlite_adapter.verification_plan(context)
        if plan:
            unprotected.append(f"{section}[{index}]")
    assert unprotected == []


def test_real_source_build_and_xdevice_evidence_hashes_match(
    cpptestlite_adapter: Any,
) -> None:
    capability = cpptestlite_adapter.probe(_repository())
    records = [
        *capability["implementation_evidence"],
        *capability["golden_samples"],
        *capability["execution_entries"],
        *capability["runtime_evidence"],
        *capability["device_evidence"],
        *capability["evidence_refs"],
    ]
    by_path = {
        item["relative_path"]: item["sha256"]
        for item in records
        if isinstance(item, Mapping)
        and isinstance(item.get("relative_path"), str)
        and isinstance(item.get("sha256"), str)
    }
    assert by_path[SOURCE_PATH.relative_to(OH_ROOT).as_posix()] == (
        EXPECTED_HASHES["source"]
    )
    assert by_path[BUILD_GN.relative_to(OH_ROOT).as_posix()] == (
        EXPECTED_HASHES["build_gn"]
    )
    assert by_path[XDEVICE_DRIVER.relative_to(OH_ROOT).as_posix()] == (
        EXPECTED_HASHES["xdevice_driver"]
    )
    assert by_path[XDEVICE_README.relative_to(OH_ROOT).as_posix()] == (
        EXPECTED_HASHES["xdevice_readme"]
    )


def test_real_source_build_and_driver_declare_expected_static_entries(
    cpptestlite_adapter: Any,
) -> None:
    source_text = SOURCE_PATH.read_text(encoding="utf-8")
    build_text = BUILD_GN.read_text(encoding="utf-8")
    driver_text = XDEVICE_DRIVER.read_text(encoding="utf-8")
    assert _sha256_file(SOURCE_PATH) == EXPECTED_HASHES["source"]
    assert _sha256_file(BUILD_GN) == EXPECTED_HASHES["build_gn"]
    assert _sha256_file(XDEVICE_DRIVER) == EXPECTED_HASHES["xdevice_driver"]
    assert f'HWTEST_F(ParameterTest, {KNOWN_CASE}' in source_text
    assert f'hcpptest_suite("{SUITE_NAME}")' in build_text
    assert "CppTestDriver" in driver_text
    assert "--gtest_list_tests" in driver_text
    assert "run_cpp_test" in driver_text
    capability = cpptestlite_adapter.probe(_repository())
    assert all(
        entry.get("executed") is False
        for entry in capability["execution_entries"]
    )
    assert all(
        evidence.get("availability") == "not_verified"
        for evidence in capability["device_evidence"]
    )


def test_real_parameter_fixture_is_distinct_from_build_target(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    source_text = SOURCE_PATH.read_text(encoding="utf-8")
    build_text = BUILD_GN.read_text(encoding="utf-8")
    assert f"HWTEST_F({FIXTURE_NAME}, {KNOWN_CASE}" in source_text
    assert f'hcpptest_suite("{SUITE_NAME}")' in build_text

    capability = cpptestlite_adapter.probe(_repository())
    samples = capability["golden_samples"]
    assert samples
    assert all(
        sample["node_id"].startswith(f"{FIXTURE_NAME}.")
        for sample in samples
    )
    assert all(
        sample["node_id"] != f"{SUITE_NAME}.{KNOWN_CASE}"
        for sample in samples
    )
    assert capability["execution_entries"][0]["target"] == SUITE_NAME

    raw = _raw_result(
        tmp_path,
        kind="passed",
        xml=VALID_XML,
        device_result=True,
    )
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result
    assert result["expected"] == f"{FIXTURE_NAME}.{KNOWN_CASE}"


def test_normalize_missing_device_result_is_not_run(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="passed",
        xml=VALID_XML,
        device_result=False,
    )
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] == "not_run"
    assert result["failure_class"] is None
    assert result["reason_code"]
    assert _has_any(result, ("device", "xdevice", "result", "not_run", "missing"))


def test_normalize_complete_device_result_is_positive_control(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="passed",
        xml=VALID_XML,
        device_result=True,
    )
    assert type(raw["exit_code"]) is int
    assert raw["exit_code"] == 0
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result
    assert result["device_id_masked"] == _case()["test_data"][
        "device_id_masked"
    ]
    assert result["expected"] == f"{FIXTURE_NAME}.{KNOWN_CASE}"


@pytest.mark.parametrize(
    "unplanned_path",
    [
        pytest.param("reports/xdevice-report.json", id="unplanned-json"),
        pytest.param("reports/result/OtherTest.xml", id="wrong-suite-xml"),
    ],
)
def test_report_binding_must_equal_planned_xdevice_xml(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    unplanned_path: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="passed",
        xml=VALID_XML,
        device_result=True,
    )
    baseline = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert baseline["verdict"] == "passed", baseline

    run_root = Path(raw["execution_context"]["run_root"]).resolve()
    planned_xml = run_root / "reports" / "result" / f"{SUITE_NAME}.xml"
    assert Path(raw["xml_path"]).resolve() == planned_xml.resolve()
    assert Path(raw["report_path"]).resolve() == planned_xml.resolve()
    assert _artifact_binding(raw, "report")["path"] == (
        f"reports/result/{SUITE_NAME}.xml"
    )
    assert _artifact_binding(raw, "xml")["path"] == (
        f"reports/result/{SUITE_NAME}.xml"
    )

    unplanned = run_root / unplanned_path
    _write(unplanned, VALID_XML)
    raw["report_path"] = str(unplanned)
    raw["evidence_paths"].append(str(unplanned))
    binding = _artifact_binding(raw, "report")
    binding["path"] = unplanned.relative_to(run_root).as_posix()
    binding["sha256"] = _sha256_file(unplanned)
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert _has_any(result, ("report", "xml", "path", "artifact", "planned"))


@pytest.mark.parametrize(
    ("location", "attribute", "value"),
    [
        pytest.param("root", "failures", 1, id="root-failures"),
        pytest.param("root", "errors", 1, id="root-errors"),
        pytest.param("root", "skipped", 1, id="root-skipped"),
        pytest.param("root", "disabled", 1, id="root-disabled"),
        pytest.param("root", "tests", 0, id="root-tests-low"),
        pytest.param("root", "tests", 2, id="root-tests-high"),
        pytest.param("suite", "failures", 1, id="suite-failures"),
        pytest.param("suite", "errors", 1, id="suite-errors"),
        pytest.param("suite", "skipped", 1, id="suite-skipped"),
        pytest.param("suite", "disabled", 1, id="suite-disabled"),
        pytest.param("suite", "tests", 0, id="suite-tests-low"),
        pytest.param("suite", "tests", 2, id="suite-tests-high"),
    ],
)
def test_normalize_contradictory_xml_summary_never_passes_without_failure_child(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    location: str,
    attribute: str,
    value: int,
) -> None:
    xml = _cpptestlite_xml_with_summary(location, attribute, value)
    assert "<failure" not in xml
    assert "<error" not in xml
    assert "<skipped" not in xml
    raw = _raw_result(
        tmp_path / f"{location}-{attribute}-{value}",
        kind="passed",
        xml=xml,
        device_result=True,
    )
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert result["reason_code"], result


@pytest.mark.parametrize(
    "kind",
    ["malformed_xml", "device_unavailable"],
)
def test_normalize_non_passed_kind_with_legacy_valid_xml_cannot_pass(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    kind: str,
) -> None:
    case, repository, capability = _legacy_build_target_contract()
    raw = _without_suite_binary(
        _raw_result(
            tmp_path / kind,
            kind=kind,
            case=case,
            repository=repository,
            capability=capability,
            xml=LEGACY_BUILD_TARGET_XML,
            device_result=True,
        )
    )
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert result["reason_code"], result


@pytest.mark.parametrize("level", ["L0", "L1", "L2"])
def test_normalize_cpptestlite_pass_requires_exact_l3(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    level: str,
) -> None:
    case, repository, capability = _legacy_build_target_contract()
    raw = _without_suite_binary(
        _raw_result(
            tmp_path / level,
            kind="passed",
            case=case,
            repository=repository,
            capability=capability,
            xml=LEGACY_BUILD_TARGET_XML,
            device_result=True,
        )
    )
    raw["level"] = level
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] != "passed", result
    assert result["reason_code"], result


def test_pass_binds_argv_cwd_and_current_suite_binary(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _raw_result(
        tmp_path / "baseline",
        kind="passed",
        xml=VALID_XML,
        device_result=True,
    )
    assert cpptestlite_adapter.normalize_result(baseline)["verdict"] == "passed"

    run_root = Path(baseline["execution_context"]["run_root"]).resolve()
    alternate_cwd = run_root / "alternate"
    alternate_cwd.mkdir()
    mutations: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
        (
            "argv-runner",
            lambda raw: raw["argv"].__setitem__(0, "unrelated-runner"),
        ),
        (
            "argv-target",
            lambda raw: raw["argv"].__setitem__(-1, "ActsWrongTest"),
        ),
        (
            "cwd",
            lambda raw: raw.__setitem__("cwd", str(alternate_cwd)),
        ),
        (
            "suite-run-id",
            lambda raw: _artifact_binding(
                raw,
                SUITE_ARTIFACT_ROLE,
            ).__setitem__("run_id", "RUN-STALE"),
        ),
        (
            "suite-build-target",
            lambda raw: _artifact_binding(
                raw,
                SUITE_ARTIFACT_ROLE,
            ).__setitem__("build_target", "ActsWrongTest"),
        ),
        (
            "suite-hash",
            lambda raw: _artifact_binding(
                raw,
                SUITE_ARTIFACT_ROLE,
            ).__setitem__("sha256", "0" * 64),
        ),
    ]
    loopholes: list[str] = []
    for name, mutate in mutations:
        raw = copy.deepcopy(baseline)
        mutate(raw)
        result = _assert_result(cpptestlite_adapter.normalize_result(raw))
        if result["verdict"] == "passed":
            loopholes.append(name)
    assert loopholes == []

    raw = copy.deepcopy(baseline)
    binding = _artifact_binding(raw, SUITE_ARTIFACT_ROLE)
    binding["path"] = SOURCE_PATH.relative_to(OH_ROOT).as_posix()
    binding["sha256"] = _sha256_file(SOURCE_PATH)
    if cpptestlite_adapter.normalize_result(raw)["verdict"] == "passed":
        loopholes.append("suite-path")
    assert loopholes == []


@pytest.mark.parametrize(
    ("execution_kind", "failure_class"),
    [
        pytest.param("future_execution_kind", None, id="unknown-kind"),
        pytest.param("", None, id="empty-kind"),
        pytest.param("product_test_run", "timeout", id="contradictory-failure"),
    ],
)
def test_cpptestlite_pass_requires_exact_product_execution_metadata(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    execution_kind: str,
    failure_class: str | None,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="passed",
        xml=VALID_XML,
        device_result=True,
        legacy_unknown_metadata=True,
    )
    baseline = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert baseline["verdict"] == "passed", baseline
    raw["execution_evidence"]["execution_kind"] = execution_kind
    if failure_class is not None:
        raw["adapter_classification"]["failure_class"] = failure_class
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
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
def test_cpptestlite_pass_does_not_filter_invalid_raw_argv_elements(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    invalid_element: object,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="passed",
        xml=VALID_XML,
        device_result=True,
        legacy_unknown_metadata=True,
    )
    baseline = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert baseline["verdict"] == "passed", baseline
    raw["argv"].append(copy.deepcopy(invalid_element))
    try:
        result = cpptestlite_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"invalid argv escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    assert checked["verdict"] != "passed", checked
    assert checked["reason_code"], checked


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
    cpptestlite_adapter: Any,
    tmp_path: Path,
    variant: str,
) -> None:
    raw = _raw_result(
        tmp_path / variant,
        kind="passed",
        xml=VALID_XML,
        device_result=True,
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

    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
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
    cpptestlite_adapter: Any,
    tmp_path: Path,
    field: str,
    value: object,
    set_failure_kind: bool,
) -> None:
    case, repository, capability = _legacy_build_target_contract()
    raw = _without_suite_binary(
        _raw_result(
            tmp_path,
            kind="passed",
            case=case,
            repository=repository,
            capability=capability,
            xml=LEGACY_BUILD_TARGET_XML,
            device_result=True,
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
        result = cpptestlite_adapter.normalize_result(raw)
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
        pytest.param("sample-framework", [], id="sample-framework-array"),
        pytest.param("sample-framework", {}, id="sample-framework-object"),
        pytest.param("repository-git-head", [], id="git-head-array"),
        pytest.param("repository-git-head", {}, id="git-head-object"),
    ],
)
def test_public_match_and_plan_reject_structured_probe_or_sample_enums(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    capability = _capability()
    if field == "sample-framework":
        capability["golden_samples"][0]["framework"] = copy.deepcopy(value)
    elif field != "repository-git-head":
        raise AssertionError(field)
    repository = _repository(capability=capability)
    if field == "repository-git-head":
        repository["repository"]["git_head"] = copy.deepcopy(value)
    case = _case()
    try:
        match = cpptestlite_adapter.match(case, repository)
        plan = cpptestlite_adapter.verification_plan(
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
        pytest.param("sample-framework", [], id="sample-framework-array"),
        pytest.param("sample-framework", {}, id="sample-framework-object"),
        pytest.param("repository-git-head", [], id="git-head-array"),
        pytest.param("repository-git-head", {}, id="git-head-object"),
    ],
)
def test_normalize_structured_probe_or_sample_enums_returns_blocked(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="passed",
        xml=VALID_XML,
        device_result=True,
    )
    if field == "sample-framework":
        raw["execution_context"]["capability"]["golden_samples"][0][
            "framework"
        ] = copy.deepcopy(value)
    elif field == "repository-git-head":
        raw["execution_context"]["repository"]["repository"]["git_head"] = (
            copy.deepcopy(value)
        )
    else:
        raise AssertionError(field)
    try:
        result = cpptestlite_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"{field} escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    assert checked["verdict"] in {"blocked", "not_run"}, checked
    assert checked["failure_class"] is None, checked
    assert checked["reason_code"], checked


def test_normalize_wrong_device_id_cannot_pass(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="passed",
        xml=VALID_XML,
        device_result=True,
    )
    raw["execution_evidence"]["device_id_masked"] = "OH-SMALL-****-WRONG"
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] in {"not_run", "blocked"}, result
    assert _has_any(result, ("device", "mismatch", "target"))


def test_normalize_artifact_run_ids_are_bound(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _raw_result(
        tmp_path / "baseline",
        kind="passed",
        xml=VALID_XML,
        device_result=True,
    )
    assert cpptestlite_adapter.normalize_result(baseline)["verdict"] == "passed"
    roles = [
        item["role"]
        for item in baseline["execution_evidence"]["artifact_bindings"]
    ]
    assert set(roles) == {
        "stdout",
        "stderr",
        "xml",
        "report",
        SUITE_ARTIFACT_ROLE,
    }

    loopholes: list[str] = []
    for role in roles:
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role)["run_id"] = "RUN-STALE-C11"
        if cpptestlite_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(role)
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role).pop("run_id")
        if cpptestlite_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:missing")
    raw = copy.deepcopy(baseline)
    raw["execution_evidence"]["run_id"] = "RUN-STALE-C11"
    if cpptestlite_adapter.normalize_result(raw)["verdict"] == "passed":
        loopholes.append("execution_evidence.run_id")
    assert loopholes == []


def test_normalize_actual_artifact_hashes_are_bound(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _raw_result(
        tmp_path / "baseline",
        kind="passed",
        xml=VALID_XML,
        device_result=True,
    )
    assert cpptestlite_adapter.normalize_result(baseline)["verdict"] == "passed"
    roles = [
        item["role"]
        for item in baseline["execution_evidence"]["artifact_bindings"]
    ]
    loopholes: list[str] = []
    for role in roles:
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role)["sha256"] = "0" * 64
        if cpptestlite_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:declared")
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role).pop("sha256")
        if cpptestlite_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:missing")

        raw = copy.deepcopy(baseline)
        run_root = Path(raw["execution_context"]["run_root"]).resolve()
        artifact_path = run_root / _artifact_binding(raw, role)["path"]
        with artifact_path.open("ab") as handle:
            handle.write(b"\n")
        if cpptestlite_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:bytes-changed")
    assert loopholes == []


def test_normalize_list_tests_or_missing_xml_is_never_passed(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    list_only = _raw_result(
        tmp_path / "list",
        kind="list_tests_passed",
        xml=None,
        device_result=False,
        product_run=False,
    )
    missing_xml = _raw_result(
        tmp_path / "missing-xml",
        kind="passed",
        xml=None,
        device_result=True,
    )
    for raw in (list_only, missing_xml):
        result = _assert_result(cpptestlite_adapter.normalize_result(raw))
        assert result["verdict"] != "passed"
        assert result["reason_code"]
        assert _has_any(result, ("list", "xml", "device", "result", "missing"))


@pytest.mark.parametrize(
    ("kind", "xml", "exit_code", "expected_verdicts", "tokens"),
    [
        pytest.param(
            "test_assertion_failed",
            (
                '<testsuites tests="1" failures="1" errors="0">'
                f'<testsuite name="{SUITE_NAME}" tests="1" '
                'failures="1" errors="0">'
                f'<testcase name="{KNOWN_CASE}">'
                "<failure>assert</failure></testcase>"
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
            9,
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
def test_normalize_failure_classes_fail_closed(
    cpptestlite_adapter: Any,
    tmp_path: Path,
    kind: str,
    xml: str | None,
    exit_code: int,
    expected_verdicts: set[str],
    tokens: Sequence[str],
) -> None:
    raw = _raw_result(
        tmp_path,
        kind=kind,
        xml=xml,
        exit_code=exit_code,
        device_result=True,
    )
    result = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert result["verdict"] in expected_verdicts
    assert _has_any(result, tokens), result


def test_normalize_external_entity_or_wrong_suite_never_passes(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    xxe = (
        '<!DOCTYPE testsuites [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        '<testsuites tests="1" failures="0" errors="0">'
        f'<testsuite name="{SUITE_NAME}" tests="1" failures="0" errors="0">'
        f'<testcase name="{KNOWN_CASE}">&xxe;</testcase>'
        "</testsuite></testsuites>"
    )
    wrong_suite = VALID_XML.replace(FIXTURE_NAME, "ActsWrongTest")
    for xml in (xxe, wrong_suite):
        raw = _raw_result(
            tmp_path / str(len(xml)),
            kind="passed",
            xml=xml,
            device_result=True,
        )
        result = _assert_result(cpptestlite_adapter.normalize_result(raw))
        assert result["verdict"] != "passed"
        assert result["reason_code"]


def test_normalize_is_input_readonly_and_result_ids_are_coordinate_bound(
    cpptestlite_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="device_unavailable",
        exit_code=None,
    )
    before = copy.deepcopy(raw)
    first = _assert_result(cpptestlite_adapter.normalize_result(raw))
    repeated = _assert_result(cpptestlite_adapter.normalize_result(raw))
    assert raw == before
    assert first["result_id"] == repeated["result_id"]
    other = copy.deepcopy(raw)
    other["vector_id"] = "VEC-C11-OTHER"
    second = _assert_result(cpptestlite_adapter.normalize_result(other))
    assert first["result_id"] != second["result_id"]
    for result in (first, repeated, second):
        assert result["verdict"] == "not_run"
        assert result["failure_class"] is None
        assert result["reason_code"]
