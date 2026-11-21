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
ADAPTER_PATH = ROOT / "autotest_workflow" / "adapters" / "uitest_adapter.py"
ADAPTER_MODULE = "autotest_workflow.adapters.uitest_adapter"

TEST_CASES_ROOT = Path(
    r"D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light"
    r"\test-cases-ai-light"
)
UI_SOURCE = TEST_CASES_ROOT / "cases_pytest" / "test_lvgl_gui.py"
TARGET_REVISION = "39d3555490698cf3c43e8dc67d54e31743d6036a"
SOURCE_HASH = (
    "debed3fa2e66091c1fb4594b1ce6dc918435895d8b09fcdeb66aa641abd9f94a"
)
CASE_ID = "TC_GUI_034"
NODE_ID = (
    "cases_pytest/test_lvgl_gui.py::"
    "TestLvglGuiCpu::test_01_lvgl_cpu_below_threshold"
)
GAP_CODES = {
    "ui_runner",
    "ui_control_backend",
    "ui_result_backend",
}
RUN_ID = "RUN-C12-UI-GAP"
RUN_STARTED = "2026-11-21T08:20:00Z"
RUN_FINISHED = "2026-11-21T08:20:10Z"
ENVIRONMENT_FINGERPRINT = "d" * 64
READY_CASE_ID = "TC_UI_REVIEW_FIX_READY"
READY_NODE_ID = (
    "cases_pytest/test_ui_backend_control.py::"
    "test_ready_backend_controls_scene"
)
READY_RUNNER_ID = "controlled-ui-runner"
READY_RUNNER_VERSION = "1.0.0"
READY_CONTROL_ID = "controlled-ui-control"
READY_CONTROL_VERSION = "1.0.0"
READY_RESULT_ID = "controlled-ui-result"
READY_RESULT_VERSION = "1.0.0"
READY_RESULT_SOURCE = "accessibility_tree"
READY_ASSERTION_MODE = "tree_text_equals"
READY_DEVICE_ID = "CV610-****-READY"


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
            "autotest_workflow/adapters/uitest_adapter.py does not exist",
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
    adapter_class = getattr(module, "UITestAdapter", None)
    if adapter_class is None:
        pytest.fail(
            "production-missing: UITestAdapter is not exported",
            pytrace=False,
        )
    return adapter_class


@pytest.fixture
def uitest_adapter() -> Any:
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


def _case() -> dict[str, Any]:
    return {
        "id": CASE_ID,
        "automation_status": "automatable",
        "routing": {
            "test_surface": "ui",
            "execution_target": "device",
            "runtime": "embedded_linux",
            "framework_hint": "uitest",
        },
        "target_object": {
            "kind": "ui_application",
            "identifier": "square_lcd_sample",
            "relative_path": (
                "cases_pytest/test_lvgl_gui.py::"
                "TestLvglGuiCpu::test_01_lvgl_cpu_below_threshold"
            ),
        },
        "test_data": {
            "repository_revision": TARGET_REVISION,
            "node_id": NODE_ID,
            "source_file": "cases_pytest/test_lvgl_gui.py",
            "current_execution_model": "pytest_serial_cpu_probe",
            "ui_observation": "LVGL CPU below 10 percent",
            "default_work_dir": ".hi-super-dev/sdd/evidence/c12-ui",
        },
        "required_verification_level": "L3",
    }


def _ready_case() -> dict[str, Any]:
    return {
        "id": READY_CASE_ID,
        "automation_status": "automatable",
        "routing": {
            "test_surface": "ui",
            "execution_target": "device",
            "runtime": "embedded_linux",
            "framework_hint": "uitest",
        },
        "target_object": {
            "kind": "ui_application",
            "identifier": "controlled_ui_scene",
            "relative_path": "cases_pytest/test_ui_backend_control.py",
        },
        "test_data": {
            "repository_revision": TARGET_REVISION,
            "node_id": READY_NODE_ID,
            "source_file": "cases_pytest/test_ui_backend_control.py",
            "current_execution_model": "dedicated_ui_automation",
            "ui_observation": "status label equals ready",
            "device_id_masked": READY_DEVICE_ID,
            "default_work_dir": ".hi-super-dev/sdd/evidence/ui-review-fix",
        },
        "required_verification_level": "L3",
    }


def _evidence_file(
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


def _ready_capability(
    repository_root: Path,
    *,
    result_source: str = READY_RESULT_SOURCE,
    include_node_id: bool = True,
    resolved_runner_argv: bool = False,
) -> dict[str, Any]:
    runner_path = _write(
        repository_root / "ui_runner.py",
        "#!/usr/bin/env python3\nprint('controlled ui runner')\n",
    )
    control_path = _write(
        repository_root / "ui_control.py",
        "OPERATIONS = ('launch', 'tap', 'wait', 'close', 'swipe')\n",
    )
    result_path = _write(
        repository_root / "ui_result.py",
        "RESULT_SOURCE = 'accessibility_tree'\n",
    )
    device_path = _json(
        repository_root / "device_profile.json",
        {"target": "controlled-ui-device", "transport": "usb"},
    )
    source_path = _write(
        repository_root / "cases_pytest" / "test_ui_backend_control.py",
        "def test_ready_backend_controls_scene():\n    assert True\n",
    )
    runner = _evidence_file(
        "EV-UI-RUNNER",
        runner_path,
        repository_root=repository_root,
        kind="ui_runner",
        framework="uitest",
        execution_target="device",
        dedicated_ui_runner=True,
        runner_id=READY_RUNNER_ID,
        runner_version=READY_RUNNER_VERSION,
        argv=[
            "python",
            (
                str(runner_path.resolve())
                if resolved_runner_argv
                else "{runner_path}"
            ),
            "--node",
            "{node_id}",
        ],
        report_artifact="reports/ui-result.json",
        artifacts=["artifacts/ui-runner.trace.json"],
        availability="available",
    )
    control = _evidence_file(
        "EV-UI-CONTROL",
        control_path,
        repository_root=repository_root,
        kind="runtime",
        availability="documented",
        ui_control_backend={
            "backend_id": READY_CONTROL_ID,
            "version": READY_CONTROL_VERSION,
            "operations": ["launch", "tap", "wait", "close", "swipe"],
            "locator_modes": ["test_id"],
            "availability": "documented",
        },
    )
    result = _evidence_file(
        "EV-UI-RESULT",
        result_path,
        repository_root=repository_root,
        kind="runtime",
        availability="documented",
        ui_result_backend={
            "backend_id": READY_RESULT_ID,
            "version": READY_RESULT_VERSION,
            "result_sources": [result_source],
            "assertion_modes": [READY_ASSERTION_MODE],
            "report_schema": "ui-result-1.0",
            "artifacts": ["artifacts/ui-result.trace.json"],
            "availability": "documented",
        },
    )
    device = _evidence_file(
        "EV-UI-DEVICE",
        device_path,
        repository_root=repository_root,
        kind="device",
        device_label="controlled-ui-device",
        transport="usb",
        availability="documented",
    )
    source = _evidence_file(
        "EV-UI-SOURCE",
        source_path,
        repository_root=repository_root,
        kind="implementation",
    )
    refs = [
        {
            "evidence_id": item["evidence_id"],
            "relative_path": item["relative_path"],
            "sha256": item["sha256"],
        }
        for item in (runner, control, result, device, source)
    ]
    return {
        "adapter_id": "uitest",
        "adapter_version": ADAPTERS_BY_ID["uitest"].adapter_version,
        "support_status": "ready",
        "implementation_evidence": [source],
        "golden_samples": [
            {
                **source,
                "evidence_id": "EV-UI-GOLDEN",
                "case_id": READY_CASE_ID,
                **({"node_id": READY_NODE_ID} if include_node_id else {}),
                "framework": "uitest",
                "execution_target": "device",
            }
        ],
        "execution_entries": [runner],
        "runtime_evidence": [control, result],
        "device_evidence": [device],
        "missing": [],
        "conflicting": [],
        "evidence_refs": refs,
    }


def _mutate_ui_availability(
    capability: dict[str, Any],
    location: str,
    value: object,
) -> None:
    if location.startswith("control-"):
        section = "runtime_evidence"
        index = 0
        nested_key = "ui_control_backend"
        field = location.removeprefix("control-")
    elif location.startswith("result-"):
        section = "runtime_evidence"
        index = 1
        nested_key = "ui_result_backend"
        field = location.removeprefix("result-")
    elif location.startswith("device-"):
        section = "device_evidence"
        index = 0
        nested_key = None
        field = location.removeprefix("device-")
    else:
        raise AssertionError(location)
    record = capability[section][index]
    nested = record.get(nested_key) if nested_key is not None else None
    target = nested if isinstance(nested, dict) else record
    if field == "status":
        record.pop("availability", None)
        if isinstance(nested, dict):
            nested.pop("availability", None)
    elif field != "availability":
        raise AssertionError(location)
    target[field] = copy.deepcopy(value)


def _ready_repository(
    capability: Mapping[str, Any],
    repository_root: Path,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "adapter_registry_version": ADAPTER_REGISTRY_VERSION,
        "adapter_versions": [
            {
                "adapter_id": "uitest",
                "adapter_version": ADAPTERS_BY_ID["uitest"].adapter_version,
            }
        ],
        "source_design_path": "design_interface.json",
        "source_design_sha256": SOURCE_HASH,
        "source_test_cases_path": "test_cases.json",
        "source_test_cases_sha256": SOURCE_HASH,
        "repository": {
            "requested_path": str(repository_root),
            "resolved_path": str(repository_root),
            "git_head": TARGET_REVISION,
            "branch": "main",
            "dirty": False,
            "status_digest": (
                "e3b0c44298fc1c149afbf4c8996fb924"
                "27ae41e4649b934ca495991b7852b855"
            ),
            "remote_masked": None,
        },
        "capabilities": [copy.deepcopy(dict(capability))],
        "evidence": [],
        "errors": [],
        "generated_at": "2026-11-21T00:00:00Z",
    }


def _source_evidence() -> dict[str, Any]:
    assert UI_SOURCE.is_file(), UI_SOURCE
    return {
        "evidence_id": "EV-UI-TC-GUI-034-SERIAL",
        "relative_path": "cases_pytest/test_lvgl_gui.py",
        "sha256": _sha256_file(UI_SOURCE),
        "size_bytes": UI_SOURCE.stat().st_size,
        "kind": "serial_scenario",
        "node_id": NODE_ID,
        "execution_model": "pytest_serial_cpu_probe",
        "has_dedicated_runner": False,
        "has_ui_control_backend": False,
        "has_ui_result_backend": False,
        "executed": False,
    }


def _capability(
    *,
    status: str = "skeleton",
    missing: Sequence[str] = tuple(sorted(GAP_CODES)),
) -> dict[str, Any]:
    source = _source_evidence()
    return {
        "adapter_id": "uitest",
        "adapter_version": ADAPTERS_BY_ID["uitest"].adapter_version,
        "support_status": status,
        "implementation_evidence": [source],
        "golden_samples": [
            {
                **source,
                "evidence_id": "EV-UI-TC-GUI-034-GOLDEN",
                "case_id": CASE_ID,
                "framework": "pytest_serial",
                "execution_target": "device",
                "acceptance_role": "scene_input_only",
            }
        ],
        "execution_entries": [
            {
                "evidence_id": "EV-UI-SERIAL-ENTRY",
                "relative_path": "cases_pytest/test_lvgl_gui.py",
                "framework": "pytest",
                "runner": "pytest",
                "execution_target": "device",
                "argv": ["python", "-m", "pytest", NODE_ID],
                "executed": False,
                "runtime_availability": "not_verified",
                "dedicated_ui_runner": False,
            }
        ],
        "runtime_evidence": [
            {
                "evidence_id": "EV-UI-SERIAL-FIXTURES",
                "runtime": "pytest serial_command + serial_read_until",
                "availability": "not_verified",
                "ui_control_backend": False,
                "ui_result_backend": False,
            }
        ],
        "device_evidence": [
            {
                "evidence_id": "EV-UI-DEVICE-SCENE",
                "device_label": "CV610 LVGL square display",
                "transport": "serial",
                "availability": "not_verified",
                "ui_result_backend": False,
            }
        ],
        "missing": list(missing),
        "conflicting": [],
        "evidence_refs": [
            {
                "evidence_id": source["evidence_id"],
                "relative_path": source["relative_path"],
                "sha256": source["sha256"],
            }
        ],
    }


def _repository(
    *,
    capability: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    selected = copy.deepcopy(dict(capability or _capability()))
    return {
        "schema_version": "1.0",
        "adapter_registry_version": ADAPTER_REGISTRY_VERSION,
        "adapter_versions": [
            {
                "adapter_id": "uitest",
                "adapter_version": ADAPTERS_BY_ID["uitest"].adapter_version,
            }
        ],
        "source_design_path": "design_interface.json",
        "source_design_sha256": SOURCE_HASH,
        "source_test_cases_path": "test_cases.json",
        "source_test_cases_sha256": SOURCE_HASH,
        "repository": {
            "requested_path": str(TEST_CASES_ROOT),
            "resolved_path": str(TEST_CASES_ROOT),
            "git_head": TARGET_REVISION,
            "branch": "main",
            "dirty": False,
            "status_digest": (
                "e3b0c44298fc1c149afbf4c8996fb924"
                "27ae41e4649b934ca495991b7852b855"
            ),
            "remote_masked": "https://gitcode.com/run_autotest/test-cases-ai-light",
        },
        "capabilities": [selected],
        "evidence": [],
        "errors": [],
        "generated_at": "2026-11-21T00:00:00Z",
    }


def _route_capability_gap(
    case: Mapping[str, Any],
    capability: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "adapter_id": "uitest",
        "test_surface": "ui",
        "execution_target": "device",
        "runtime": "embedded_linux",
        "framework": "uitest",
        "runner": "uitest_runner",
        "dependency_mode": "real",
        "support_status": capability["support_status"],
    }


def _route_ready() -> dict[str, Any]:
    return {
        "adapter_id": "uitest",
        "test_surface": "ui",
        "execution_target": "device",
        "runtime": "embedded_linux",
        "framework": "uitest",
        "runner": "uitest_runner",
        "dependency_mode": "real",
        "support_status": "ready",
    }


def _execution_context(
    tmp_path: Path,
    *,
    case: Mapping[str, Any] | None = None,
    repository: Mapping[str, Any] | None = None,
    capability: Mapping[str, Any] | None = None,
    routed: bool = False,
) -> dict[str, Any]:
    run_root = tmp_path / "run"
    run_root.mkdir(parents=True, exist_ok=True)
    selected_case = copy.deepcopy(dict(case or _case()))
    selected_repository = copy.deepcopy(
        dict(repository or _repository())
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
    if routed:
        route = _route_ready()
        route_case = {
            "case_id": selected_case["id"],
            "decision": "routed",
            "adapter_id": "uitest",
            "route_kind": "single",
            "route": route,
            "routes_by_side": None,
            "comparison": None,
            "support_status": "ready",
            "evidence_refs": [
                item["evidence_id"]
                for item in selected_capability["evidence_refs"]
            ],
            "reason_codes": ["uitest_capability_ready"],
            "required_inputs": [],
            "errors": [],
        }
    else:
        route = _route_capability_gap(selected_case, selected_capability)
        route_case = {
            "case_id": selected_case["id"],
            "decision": "capability_gap",
            "adapter_id": "uitest",
            "route_kind": None,
            "route": None,
            "routes_by_side": None,
            "comparison": None,
            "support_status": "skeleton",
            "evidence_refs": [
                item["evidence_id"]
                for item in selected_capability["evidence_refs"]
            ],
            "reason_codes": [
                "support_skeleton",
                "missing_ui_runner",
                "missing_ui_control_backend",
                "missing_ui_result_backend",
            ],
            "required_inputs": [
                {
                    "code": code,
                    "field": f"/capability/{code}",
                    "message": f"{code} evidence is required",
                    "blocking": True,
                }
                for code in sorted(GAP_CODES)
            ],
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
            "routed": 1 if routed else 0,
            "capability_gap": 0 if routed else 1,
            "blocked": 0,
        },
        "generated_at": "2026-11-21T00:00:00Z",
    }
    route_path = _json(tmp_path / "route_decision.json", route_decision)
    return {
        "case": selected_case,
        "route_kind": "single" if routed else None,
        "route": route if routed else None,
        "routes_by_side": None,
        "comparison": None,
        "route_decision": route_decision,
        "route_decision_path": str(route_path),
        "probe_path": str(probe_path),
        "current_repository_head": TARGET_REVISION,
        "current_repository_status_digest": probe["repository"]["status_digest"],
        "run_root": str(run_root),
        "capability": selected_capability,
        "repository": probe,
        "candidate_route": route,
    }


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


def _ready_context(
    tmp_path: Path,
    *,
    result_source: str = READY_RESULT_SOURCE,
    include_node_id: bool = True,
    resolved_runner_argv: bool = True,
) -> dict[str, Any]:
    repository_root = tmp_path / "ui-repository"
    repository_root.mkdir(parents=True, exist_ok=True)
    capability = _ready_capability(
        repository_root,
        result_source=result_source,
        include_node_id=include_node_id,
        resolved_runner_argv=resolved_runner_argv,
    )
    repository = _ready_repository(capability, repository_root)
    return _execution_context(
        tmp_path,
        case=_ready_case(),
        repository=repository,
        capability=capability,
        routed=True,
    )


def _ready_raw_result(
    tmp_path: Path,
    *,
    kind: str = "ui_passed",
    exit_code: int = 0,
    result_source: str = READY_RESULT_SOURCE,
    include_node_id: bool = True,
    resolved_runner_argv: bool = True,
) -> dict[str, Any]:
    context = _ready_context(
        tmp_path,
        result_source=result_source,
        include_node_id=include_node_id,
        resolved_runner_argv=resolved_runner_argv,
    )
    run_root = Path(context["run_root"]).resolve()
    stdout_path = run_root / "logs" / "ui.stdout.log"
    stderr_path = run_root / "logs" / "ui.stderr.log"
    report_path = run_root / "reports" / "ui-result.json"
    control_tree_path = run_root / "artifacts" / "control-tree.json"
    tree_sources = {
        "accessibility",
        "accessibility_tree",
        "test_id",
        "ui_tree",
    }
    if result_source in tree_sources:
        result_source_path = control_tree_path
    else:
        suffix = ".png" if "screenshot" in result_source else ".json"
        result_source_path = run_root / "artifacts" / f"assertion-source{suffix}"
    _write(
        stdout_path,
        "controlled UI automation completed\n",
    )
    _write(stderr_path, "")
    _json(
        control_tree_path,
        {
            "run_id": RUN_ID,
            "nodes": [
                {
                    "locator": "status_label",
                    "text": "ready",
                }
            ],
        },
    )
    _json(
        report_path,
        {
            "run_id": RUN_ID,
            "case_id": READY_CASE_ID,
            "kind": kind,
        },
    )
    if result_source_path != control_tree_path:
        if result_source_path.suffix == ".png":
            _write(result_source_path, b"\x89PNG\r\n\x1a\n")
        else:
            _json(
                result_source_path,
                {
                    "run_id": RUN_ID,
                    "visual_digest": READY_NODE_ID,
                },
            )
    control_tree_hash = _sha256_file(control_tree_path)
    result_source_hash = _sha256_file(result_source_path)
    attachments = [
        {
            "kind": "ui_tree",
            "path": str(control_tree_path),
            "sha256": control_tree_hash,
            "run_id": RUN_ID,
        }
    ]
    artifact_paths = {
        "stdout": stdout_path,
        "stderr": stderr_path,
        "report": report_path,
        "attachment:ui_tree": control_tree_path,
    }
    if result_source_path != control_tree_path:
        attachments.append(
            {
                "kind": "result_source",
                "path": str(result_source_path),
                "sha256": result_source_hash,
                "run_id": RUN_ID,
            }
        )
        artifact_paths["attachment:result_source"] = result_source_path
    runner = context["capability"]["execution_entries"][0]
    runner_root = Path(
        context["repository"]["repository"]["resolved_path"]
    ).resolve()
    runner_path = (runner_root / runner["relative_path"]).resolve()
    argv = [
        value.replace("{runner_path}", str(runner_path))
        .replace("{node_id}", READY_NODE_ID)
        .replace("{case_id}", READY_CASE_ID)
        for value in runner["argv"]
    ]
    raw: dict[str, Any] = {
        "execution_context": context,
        "contract_id": "CTR-C12-UI-READY",
        "vector_id": "VEC-UI-READY-001",
        "side": "single",
        "level": "L3",
        "attempt": 1,
        "argv": argv,
        "cwd": str(run_root),
        "exit_code": exit_code,
        "started_at": RUN_STARTED,
        "finished_at": RUN_FINISHED,
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
        "xml_path": None,
        "report_path": str(report_path),
        "evidence_paths": [
            str(stdout_path),
            str(stderr_path),
            str(report_path),
            str(control_tree_path),
            *(
                [str(result_source_path)]
                if result_source_path != control_tree_path
                else []
            ),
        ],
        "attachments": attachments,
        "source_revision": TARGET_REVISION,
        "environment_fingerprint": ENVIRONMENT_FINGERPRINT,
        "expected": "status_label equals ready",
        "observed": "controlled UI automation returned a matching tree",
        "adapter_classification": {"kind": kind},
        "execution_evidence": {
            "run_id": RUN_ID,
            "execution_kind": "ui_automation",
            "device_result": True,
            "device_id_masked": READY_DEVICE_ID,
            "artifact_bindings": _artifact_bindings(run_root, artifact_paths),
            "ui_runner": {
                "runner_id": READY_RUNNER_ID,
                "runner_version": READY_RUNNER_VERSION,
                "argv": argv,
                "report_artifact": "reports/ui-result.json",
            },
            "ui_control_backend": {
                "backend_id": READY_CONTROL_ID,
                "version": READY_CONTROL_VERSION,
                "operations": ["launch", "tap", "wait", "close", "swipe"],
                "locator_modes": ["test_id"],
            },
            "ui_result_backend": {
                "backend_id": READY_RESULT_ID,
                "version": READY_RESULT_VERSION,
                "result_sources": [result_source],
                "assertion_modes": [READY_ASSERTION_MODE],
                "report_schema": "ui-result-1.0",
            },
            "ui_result": {
                "assertion_modes": [READY_ASSERTION_MODE],
                "control_tree": {
                    "path": str(control_tree_path),
                    "sha256": control_tree_hash,
                    "run_id": RUN_ID,
                },
                "assertions": [
                    {
                        "source": result_source,
                        "locator": "status_label",
                        "observed": "ready",
                        "passed": True,
                        "evidence_path": str(result_source_path),
                    }
                ],
                "controls": [
                    {
                        "action": "tap",
                        "confirmed": True,
                        "locator": "status_label",
                        "evidence_path": str(control_tree_path),
                    }
                ],
                "result_source": {
                    "kind": result_source,
                    "deterministic": True,
                    "sha256": result_source_hash,
                    "path": str(result_source_path),
                },
            },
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


def _raw_result(
    tmp_path: Path,
    *,
    kind: str,
    exit_code: int | None = 0,
    cpu: float | None = 8.0,
    include_backend: bool = False,
    include_screenshot: bool = False,
) -> dict[str, Any]:
    context = _execution_context(tmp_path)
    run_root = Path(context["run_root"]).resolve()
    stdout_path = run_root / "logs" / "tc_gui_034.stdout.log"
    stderr_path = run_root / "logs" / "tc_gui_034.stderr.log"
    serial_path = run_root / "logs" / "serial.log"
    report_path = run_root / "reports" / "ui-result.json"
    screenshot_path = run_root / "artifacts" / "screen.png"
    _write(
        stdout_path,
        (
            "TC_GUI_034 serial CPU probe completed\n"
            f"TOPCPU:{cpu if cpu is not None else 'UNKNOWN'}\n"
            "GUIEND:$?\n"
        ),
    )
    _write(stderr_path, "")
    _write(
        serial_path,
        (
            "TEST_FD:serial_command\n"
            "TEST_FD:serial_read_until\n"
            f"TOPCPU:{cpu if cpu is not None else 'UNKNOWN'}\n"
        ),
    )
    if include_backend:
        _write(
            report_path,
            '{"control_backend":"fake","result_backend":"fake"}\n',
        )
    if include_screenshot:
        _write(screenshot_path, b"\x89PNG\r\n\x1a\n")
    evidence_paths = [str(stdout_path), str(stderr_path), str(serial_path)]
    if include_backend:
        evidence_paths.append(str(report_path))
    if include_screenshot:
        evidence_paths.append(str(screenshot_path))
    classification: dict[str, Any] = {"kind": kind}
    if kind == "timeout":
        classification["failure_class"] = "timeout"
    if kind == "unknown_nonzero":
        classification["failure_class"] = "unknown"
    if kind == "ui_assertion_failed":
        classification["failure_class"] = "assertion_error"
    if kind == "capability_gap":
        classification["reason_code"] = "missing_ui_control_backend"
    return {
        "execution_context": context,
        "contract_id": "CTR-C12-UI",
        "vector_id": "VEC-TC-GUI-034",
        "side": "single",
        "level": "L3",
        "attempt": 1,
        "argv": ["python", "-m", "pytest", NODE_ID],
        "cwd": str(run_root),
        "exit_code": exit_code,
        "started_at": RUN_STARTED,
        "finished_at": RUN_FINISHED,
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
        "xml_path": None,
        "evidence_paths": evidence_paths,
        "source_revision": TARGET_REVISION,
        "environment_fingerprint": ENVIRONMENT_FINGERPRINT,
        "expected": "A dedicated UI backend controls the scene and returns UI evidence",
        "observed": "The real scene is a serial CPU sampling pytest scenario",
        "attachments": [
            {
                "kind": "serial_log",
                "path": str(serial_path),
                "sha256": _sha256_file(serial_path),
            }
        ],
        "adapter_classification": classification,
        "execution_evidence": {
            "run_id": RUN_ID,
            "execution_kind": "serial_cpu_probe",
            "ui_runner": None,
            "ui_control_backend": "fake" if include_backend else None,
            "ui_result_backend": "fake" if include_backend else None,
            "ui_result": None,
            "screen_capture": str(screenshot_path) if include_screenshot else None,
            "device_id_masked": "CV610-****-C12",
            "cpu_percent": cpu,
            "device_result": False,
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


def test_adapter_is_stateless_and_constructs_without_arguments(
    uitest_adapter: Any,
) -> None:
    second = _load_adapter_class()()
    case = _case()
    repository = _repository()
    assert uitest_adapter.match(case, repository) == second.match(
        case,
        repository,
    )


def test_adapter_exposes_exact_six_protocol_methods(uitest_adapter: Any) -> None:
    expected = {
        "match": ("case", "repository"),
        "probe": ("repository",),
        "required_inputs": ("case",),
        "implementation_rules": (),
        "verification_plan": ("case",),
        "normalize_result": ("raw",),
    }
    for name, parameters in expected.items():
        method = getattr(uitest_adapter, name)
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


def test_match_recognizes_real_ui_case_but_not_as_ready(
    uitest_adapter: Any,
) -> None:
    case = _case()
    result = uitest_adapter.match(case, _repository())
    assert _required_keys(AdapterMatch) <= set(result)
    assert result["schema_version"] == "1.0"
    assert result["adapter_id"] == "uitest"
    assert result["confidence"] == pytest.approx(
        confidence_for(case, ADAPTER_RULES_BY_ID["uitest"])
    )
    assert result["matched"] is False
    assert _has_any(
        result["reason_codes"],
        ("capability_gap", "skeleton", "missing", "not_ready"),
    )
    assert _string_list(result["reason_codes"])
    assert _string_list(result["evidence_refs"])


def test_match_rejects_non_ui_non_device_and_manual_cases(
    uitest_adapter: Any,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda case: case["routing"].update(test_surface="native_api"),
        lambda case: case["routing"].update(execution_target="host"),
        lambda case: case["routing"].update(runtime="generic"),
        lambda case: case.update(automation_status="manual"),
        lambda case: case.update(automation_status="blocked"),
        lambda case: case.pop("routing"),
    ]
    for mutation in mutations:
        case = _case()
        mutation(case)
        result = uitest_adapter.match(case, _repository())
        assert result["matched"] is False, result
        assert result["reason_codes"], result


def test_match_rejects_wrong_missing_or_duplicate_capability(
    uitest_adapter: Any,
) -> None:
    case = _case()
    missing = _repository()
    missing["capabilities"] = []
    duplicate = _repository()
    duplicate["capabilities"].append(copy.deepcopy(duplicate["capabilities"][0]))
    wrong = _repository()
    wrong["capabilities"][0]["adapter_id"] = "hypium_ui"
    for repository in (missing, duplicate, wrong):
        result = uitest_adapter.match(case, repository)
        assert result["matched"] is False
        assert result["reason_codes"]


def test_probe_returns_unique_ui_capability_deep_copy(
    uitest_adapter: Any,
) -> None:
    repository = _repository()
    before = copy.deepcopy(repository)
    result = uitest_adapter.probe(repository)
    assert result == before["capabilities"][0]
    assert result is not before["capabilities"][0]
    assert result["execution_entries"] is not before[
        "capabilities"
    ][0]["execution_entries"]
    result["missing"].clear()
    assert repository == before


def test_match_probe_and_required_inputs_do_not_mutate_inputs(
    uitest_adapter: Any,
) -> None:
    case = _case()
    repository = _repository()
    case_before = copy.deepcopy(case)
    repository_before = copy.deepcopy(repository)
    uitest_adapter.match(case, repository)
    uitest_adapter.probe(repository)
    uitest_adapter.required_inputs(case)
    assert case == case_before
    assert repository == repository_before


def test_required_inputs_returns_stable_typed_capability_gap(
    uitest_adapter: Any,
) -> None:
    records = uitest_adapter.required_inputs(_case())
    assert records
    codes = set()
    for item in records:
        assert _required_keys(RequiredInput) <= set(item)
        assert item["field"].startswith("/")
        assert item["message"]
        assert item["blocking"] is True
        codes.add(item["code"])
    assert GAP_CODES <= codes
    assert _has_any(codes, ("ui", "runner"))
    assert _has_any(codes, ("ui", "control", "backend"))
    assert _has_any(codes, ("ui", "result", "backend"))


def test_required_inputs_preserves_manual_and_blocked_reasons(
    uitest_adapter: Any,
) -> None:
    manual = _case()
    manual["automation_status"] = "manual"
    manual["automation_blockers"] = ["visual-review-required"]
    blocked = _case()
    blocked["automation_status"] = "blocked"
    blocked["automation_blockers"] = ["ui-backend-not-approved"]
    manual_records = uitest_adapter.required_inputs(manual)
    blocked_records = uitest_adapter.required_inputs(blocked)
    assert _has_any(manual_records, ("manual", "visual-review-required"))
    assert _has_any(blocked_records, ("blocked", "ui-backend-not-approved"))
    assert not _has_any(manual_records, ("upstream", "blocked"))
    assert not _has_any(blocked_records, ("manual",))


def test_implementation_rules_do_not_create_or_claim_a_ui_framework(
    uitest_adapter: Any,
) -> None:
    rules = uitest_adapter.implementation_rules()
    assert _required_keys(ImplementationRules) <= set(rules)
    assert rules["adapter_id"] == "uitest"
    assert rules["schema_version"] == "1.0"
    assert rules["target_roots"] == []
    assert rules["template_ids"] == []
    assert rules["fixture_ids"] == []
    assert _has_any(
        rules["forbidden_actions"],
        ("appium", "uiautomator", "invent", "framework"),
    )
    assert _has_any(
        rules["forbidden_actions"],
        ("serial", "cpu", "fallback", "sufficient"),
    )
    assert _has_any(
        rules["forbidden_actions"],
        ("device", "execute", "install", "external"),
    )


def test_implementation_rules_identify_real_scene_as_input_only(
    uitest_adapter: Any,
) -> None:
    rules = uitest_adapter.implementation_rules()
    serialized = json.dumps(rules, ensure_ascii=True)
    assert "cases_pytest/test_lvgl_gui.py" in serialized
    assert CASE_ID in serialized
    assert _has_any(rules, ("scene", "input", "baseline", "gap"))
    assert "target_roots" in rules and rules["target_roots"] == []


def test_capability_gap_plan_contains_no_fake_device_commands(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path)
    before = copy.deepcopy(context)
    plan = uitest_adapter.verification_plan(context)
    assert plan == []
    assert context == before


def test_plan_cannot_upgrade_serial_scene_to_ready_from_labels(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda context: context["capability"].update(
            support_status="ready"
        ),
        lambda context: context["capability"].update(missing=[]),
        lambda context: context["capability"].update(
            runtime_evidence=[],
            device_evidence=[],
        ),
        lambda context: context["capability"]["execution_entries"][0].update(
            dedicated_ui_runner=True,
            framework="uitest",
        ),
        lambda context: context["capability"]["runtime_evidence"][0].update(
            ui_control_backend=True,
        ),
    ]
    for mutation in mutations:
        context = _execution_context(tmp_path)
        mutation(context)
        assert uitest_adapter.verification_plan(context) == []


def test_plan_rejects_route_source_and_capability_invalidation(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda context: context["route_decision"]["cases"][0].update(
            adapter_id="hypium_ui"
        ),
        lambda context: context["route_decision"]["cases"][0].update(
            decision="routed"
        ),
        lambda context: context["case"]["routing"].update(
            test_surface="native_api"
        ),
        lambda context: context["capability"].update(adapter_id="gtest"),
        lambda context: context["repository"].update(
            source_design_sha256="0" * 64
        ),
        lambda context: context["repository"].update(capabilities=[]),
        lambda context: context["route_decision"].update(
            source_probe_sha256="0" * 64
        ),
    ]
    for mutation in mutations:
        context = _execution_context(tmp_path)
        mutation(context)
        assert uitest_adapter.verification_plan(context) == []


def test_plan_rejects_missing_execution_context_binding(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    for key in (
        "route_decision",
        "route_decision_path",
        "probe_path",
        "current_repository_head",
        "run_root",
        "capability",
        "repository",
    ):
        context = _execution_context(tmp_path)
        context.pop(key)
        assert uitest_adapter.verification_plan(context) == []


def test_plan_does_not_execute_ui_or_device_actions(
    uitest_adapter: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("UI planning executed an external action")

    monkeypatch.setattr("subprocess.run", unexpected)
    monkeypatch.setattr("subprocess.Popen", unexpected)
    assert uitest_adapter.verification_plan(_execution_context(tmp_path)) == []


def test_ready_ui_capability_with_real_files_plans_and_passes(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _ready_context(tmp_path / "plan")
    match = uitest_adapter.match(context["case"], context["repository"])
    assert match["matched"] is True, match
    plan = uitest_adapter.verification_plan(context)
    assert len(plan) == 1, plan
    assert plan[0]["level"] == "L3"
    assert READY_NODE_ID in plan[0]["argv"]

    raw = _ready_raw_result(tmp_path / "result")
    result = _assert_result(uitest_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result
    assert result["device_id_masked"] == READY_DEVICE_ID


def test_ui_plan_resolves_runner_provenance_to_read_only_absolute_script(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _ready_context(
        tmp_path,
        resolved_runner_argv=False,
    )
    repository_root = Path(
        context["repository"]["repository"]["resolved_path"]
    ).resolve()
    runner_path = (repository_root / "ui_runner.py").resolve()
    runner_hash = _sha256_file(runner_path)
    plan = uitest_adapter.verification_plan(context)
    assert len(plan) == 1, plan
    step = plan[0]
    runner_args = [
        value
        for value in step["argv"]
        if value == "{runner_path}" or "ui_runner.py" in value
    ]
    assert len(runner_args) == 1, step["argv"]
    assert Path(runner_args[0]).is_absolute()
    resolved = Path(runner_args[0]).resolve()
    assert resolved.is_absolute()
    assert resolved == runner_path
    assert resolved.is_file()
    assert resolved.is_relative_to(repository_root)
    assert not resolved.is_relative_to(Path(context["run_root"]).resolve())
    assert "{runner_path}" not in step["argv"]
    assert _sha256_file(runner_path) == runner_hash
    for artifact in step["artifacts"]:
        path = Path(artifact)
        assert not path.is_absolute(), artifact
        assert ".." not in path.parts, artifact


@pytest.mark.parametrize("location", ["runner", "report", "result-backend"])
@pytest.mark.parametrize(
    "unsafe",
    [
        "C:/outside/ui.trace.json",
        "C:outside/ui.trace.json",
        "../outside/ui.trace.json",
    ],
)
def test_all_ui_plan_artifacts_must_be_safe_run_relative_paths(
    uitest_adapter: Any,
    tmp_path: Path,
    location: str,
    unsafe: str,
) -> None:
    path_id = hashlib.sha256(unsafe.encode("utf-8")).hexdigest()[:12]
    root = tmp_path / location / path_id / "ui-repository"
    root.mkdir(parents=True, exist_ok=True)
    capability = _ready_capability(root)
    if location == "runner":
        capability["execution_entries"][0]["artifacts"] = [unsafe]
    elif location == "report":
        capability["execution_entries"][0]["report_artifact"] = unsafe
    elif location == "result-backend":
        capability["runtime_evidence"][1]["ui_result_backend"]["artifacts"] = [
            unsafe
        ]
    else:
        raise AssertionError(location)
    repository = _ready_repository(capability, root)
    match = uitest_adapter.match(_ready_case(), repository)
    context = _execution_context(
        tmp_path / "context",
        case=_ready_case(),
        repository=repository,
        capability=capability,
        routed=True,
    )
    plan = uitest_adapter.verification_plan(context)
    assert match["matched"] is False, (location, unsafe, match)
    assert plan == [], (location, unsafe, plan)


def test_every_ui_control_requires_current_tree_locator_and_evidence(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _ready_raw_result(tmp_path / "baseline")
    assert uitest_adapter.normalize_result(baseline)["verdict"] == "passed"
    run_root = Path(baseline["execution_context"]["run_root"]).resolve()
    other_tree = run_root / "artifacts" / "other-ui-tree.json"
    _json(
        other_tree,
        {
            "run_id": RUN_ID,
            "nodes": [{"locator": "status_label", "text": "ready"}],
        },
    )
    mutations: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
        (
            "missing-evidence-path",
            lambda raw: raw["execution_evidence"]["ui_result"][
                "controls"
            ][0].pop("evidence_path"),
        ),
        (
            "missing-locator",
            lambda raw: raw["execution_evidence"]["ui_result"][
                "controls"
            ][0].pop("locator"),
        ),
        (
            "unknown-locator",
            lambda raw: raw["execution_evidence"]["ui_result"][
                "controls"
            ][0].__setitem__("locator", "not_in_current_tree"),
        ),
        (
            "different-tree",
            lambda raw: raw["execution_evidence"]["ui_result"][
                "controls"
            ][0].__setitem__("evidence_path", str(other_tree)),
        ),
    ]
    loopholes: list[str] = []
    for name, mutate in mutations:
        raw = copy.deepcopy(baseline)
        mutate(raw)
        result = _assert_result(uitest_adapter.normalize_result(raw))
        if result["verdict"] == "passed":
            loopholes.append(name)
    assert loopholes == []


@pytest.mark.parametrize(
    "result_source",
    ["deterministic_screenshot", "screenshot_hash", "visual_hash"],
)
def test_non_tree_assertion_sources_require_independent_current_control_tree(
    uitest_adapter: Any,
    tmp_path: Path,
    result_source: str,
) -> None:
    raw = _ready_raw_result(
        tmp_path,
        result_source=result_source,
    )
    control_tree = raw["execution_evidence"]["ui_result"]["control_tree"]
    control = raw["execution_evidence"]["ui_result"]["controls"][0]
    result_source_record = raw["execution_evidence"]["ui_result"][
        "result_source"
    ]
    run_root = Path(raw["execution_context"]["run_root"]).resolve()
    control_tree_path = Path(control_tree["path"]).resolve()
    assert control_tree_path.is_relative_to(run_root)
    assert control_tree_path.is_file()
    assert control_tree["sha256"] == _sha256_file(control_tree_path)
    assert control_tree["run_id"] == RUN_ID
    tree_document = json.loads(
        control_tree_path.read_text(encoding="utf-8")
    )
    assert tree_document["run_id"] == RUN_ID
    assert any(
        node.get("locator") == "status_label"
        for node in tree_document["nodes"]
        if isinstance(node, Mapping)
    )
    assert Path(control_tree["path"]).resolve() != Path(
        result_source_record["path"]
    ).resolve()
    assert Path(control["evidence_path"]).resolve() == Path(
        control_tree["path"]
    ).resolve()
    result = _assert_result(uitest_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize(
    "result_source",
    ["deterministic_screenshot", "screenshot_hash", "visual_hash"],
)
def test_non_tree_assertion_source_cannot_bypass_control_tree_or_locator(
    uitest_adapter: Any,
    tmp_path: Path,
    result_source: str,
) -> None:
    loopholes: list[str] = []
    mutations = (
        "missing-tree",
        "source-as-control-evidence",
        "unknown-locator",
        "stale-tree-hash",
        "stale-tree-run-id",
    )
    for mutation in mutations:
        raw = _ready_raw_result(
            tmp_path / mutation,
            result_source=result_source,
        )
        ui_result = raw["execution_evidence"]["ui_result"]
        result_source_record = ui_result["result_source"]
        ui_result["controls"][0]["evidence_path"] = result_source_record["path"]
        if mutation == "missing-tree":
            ui_result.pop("control_tree")
        elif mutation == "source-as-control-evidence":
            pass
        elif mutation == "unknown-locator":
            ui_result["controls"][0]["locator"] = (
                "locator_absent_from_current_control_tree"
            )
        elif mutation == "stale-tree-hash":
            ui_result["control_tree"]["sha256"] = "0" * 64
        elif mutation == "stale-tree-run-id":
            ui_result["control_tree"]["run_id"] = "RUN-STALE-CONTROL-TREE"
        else:
            raise AssertionError(mutation)
        result = _assert_result(uitest_adapter.normalize_result(raw))
        if result["verdict"] == "passed":
            loopholes.append(mutation)
    assert loopholes == []


def test_match_rejects_real_serial_scene_even_when_ready_capability_exists(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _ready_context(tmp_path)
    match = uitest_adapter.match(_case(), context["repository"])
    assert match["matched"] is False, match
    assert _has_any(
        match["reason_codes"],
        ("serial", "case", "evidence", "binding", "scene"),
    )


def test_match_plan_and_result_require_mandatory_golden_sample_node_id(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    root = tmp_path / "ui-repository"
    root.mkdir(parents=True)
    capability = _ready_capability(root, include_node_id=False)
    assert capability["golden_samples"][0]["case_id"] == READY_CASE_ID
    assert "node_id" not in capability["golden_samples"][0]
    repository = _ready_repository(capability, root)
    match = uitest_adapter.match(_ready_case(), repository)
    context = _execution_context(
        tmp_path / "context",
        case=_ready_case(),
        repository=repository,
        capability=capability,
        routed=True,
    )
    plan = uitest_adapter.verification_plan(context)
    result = _assert_result(
        uitest_adapter.normalize_result(
            _ready_raw_result(
                tmp_path / "result",
                include_node_id=False,
            )
        )
    )

    loopholes: list[str] = []
    if match["matched"] is True:
        loopholes.append("match")
    if plan:
        loopholes.append("plan")
    if result["verdict"] == "passed":
        loopholes.append("result")
    assert loopholes == []


def test_ui_report_artifact_must_be_safe_and_equal_actual_raw_path(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    for index, unsafe in enumerate(("../ui-result.json", "C:/outside/ui-result.json")):
        root = tmp_path / f"unsafe-{index}" / "ui-repository"
        root.mkdir(parents=True)
        capability = _ready_capability(root)
        capability["execution_entries"][0]["report_artifact"] = unsafe
        repository = _ready_repository(capability, root)
        match = uitest_adapter.match(_ready_case(), repository)
        assert match["matched"] is False, (unsafe, match)
        context = _execution_context(
            tmp_path / f"unsafe-context-{index}",
            case=_ready_case(),
            repository=repository,
            capability=capability,
            routed=True,
        )
        assert uitest_adapter.verification_plan(context) == []

    baseline = _ready_raw_result(tmp_path / "raw-path")
    assert uitest_adapter.normalize_result(baseline)["verdict"] == "passed"
    run_root = Path(baseline["execution_context"]["run_root"]).resolve()
    declared_report = run_root / "reports" / "ui-result.json"
    actual_report = run_root / "reports" / "ui-result-other.json"
    _write(actual_report, declared_report.read_bytes())
    baseline["report_path"] = str(actual_report)
    baseline["evidence_paths"] = [
        str(actual_report)
        if Path(value).resolve() == declared_report.resolve()
        else value
        for value in baseline["evidence_paths"]
    ]
    binding = _artifact_binding(baseline, "report")
    binding["path"] = actual_report.relative_to(run_root).as_posix()
    binding["sha256"] = _sha256_file(actual_report)
    result = _assert_result(uitest_adapter.normalize_result(baseline))
    assert result["verdict"] != "passed", result
    assert _has_any(result, ("report", "path", "artifact", "mismatch"))


@pytest.mark.parametrize(
    "nested_kind",
    ["ui_runner", "ui_control_backend", "ui_result_backend"],
)
def test_invalid_nested_ui_provenance_never_falls_back_to_parent(
    uitest_adapter: Any,
    tmp_path: Path,
    nested_kind: str,
) -> None:
    root = tmp_path / nested_kind / "ui-repository"
    root.mkdir(parents=True)
    capability = _ready_capability(root)
    if nested_kind == "ui_runner":
        record = capability["execution_entries"][0]
        nested = {
            "runner_id": record["runner_id"],
            "runner_version": record["runner_version"],
            "argv": record["argv"],
            "report_artifact": record["report_artifact"],
        }
    elif nested_kind == "ui_control_backend":
        record = capability["runtime_evidence"][0]
        nested = copy.deepcopy(record["ui_control_backend"])
    else:
        record = capability["runtime_evidence"][1]
        nested = copy.deepcopy(record["ui_result_backend"])
    nested.update(
        {
            "relative_path": f"missing-{nested_kind}.py",
            "sha256": "0" * 64,
        }
    )
    record[nested_kind] = nested
    repository = _ready_repository(capability, root)
    match = uitest_adapter.match(_ready_case(), repository)
    assert match["matched"] is False, (nested_kind, match)
    context = _execution_context(
        tmp_path / nested_kind,
        case=_ready_case(),
        repository=repository,
        capability=capability,
        routed=True,
    )
    assert uitest_adapter.verification_plan(context) == []


def test_serial_proxy_uses_complete_tokens_not_arbitrary_substrings(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    case = _ready_case()
    case["test_data"]["current_execution_model"] = "serialless_ui"
    root = tmp_path / "ui-repository"
    root.mkdir(parents=True)
    capability = _ready_capability(root)
    repository = _ready_repository(capability, root)
    match = uitest_adapter.match(case, repository)
    assert match["matched"] is True, match
    context = _execution_context(
        tmp_path,
        case=case,
        repository=repository,
        capability=capability,
        routed=True,
    )
    assert uitest_adapter.verification_plan(context)

    for execution_model in ("serial", "pytest_serial_cpu_probe"):
        serial_case = _ready_case()
        serial_case["test_data"]["current_execution_model"] = execution_model
        serial_match = uitest_adapter.match(serial_case, repository)
        assert serial_match["matched"] is False, (
            execution_model,
            serial_match,
        )


def test_ui_capability_provenance_requires_real_matching_file_bytes(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    mutations: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
        (
            "runner-missing",
            lambda cap: cap["execution_entries"][0].update(
                relative_path="missing_runner.py"
            ),
        ),
        (
            "runner-wrong-digest",
            lambda cap: cap["execution_entries"][0].update(
                sha256="0" * 64
            ),
        ),
        (
            "control-missing",
            lambda cap: cap["runtime_evidence"][0].update(
                relative_path="missing_control.py"
            ),
        ),
        (
            "control-wrong-digest",
            lambda cap: cap["runtime_evidence"][0].update(
                sha256="0" * 64
            ),
        ),
        (
            "result-missing",
            lambda cap: cap["runtime_evidence"][1].update(
                relative_path="missing_result.py"
            ),
        ),
        (
            "result-wrong-digest",
            lambda cap: cap["runtime_evidence"][1].update(
                sha256="0" * 64
            ),
        ),
        (
            "device-missing",
            lambda cap: cap["device_evidence"][0].update(
                relative_path="missing_device.json"
            ),
        ),
        (
            "device-wrong-digest",
            lambda cap: cap["device_evidence"][0].update(
                sha256="0" * 64
            ),
        ),
        (
            "config-hash-without-file",
            lambda cap: (
                cap["execution_entries"][0].pop("relative_path"),
                cap["execution_entries"][0].pop("sha256"),
                cap["execution_entries"][0].update(
                    config_sha256="0" * 64
                ),
            ),
        ),
    ]
    match_loopholes: list[str] = []
    plan_loopholes: list[str] = []
    for name, mutate in mutations:
        root = tmp_path / name / "ui-repository"
        root.mkdir(parents=True, exist_ok=True)
        capability = _ready_capability(root)
        mutate(capability)
        repository = _ready_repository(capability, root)
        context = _execution_context(
            tmp_path / name,
            case=_ready_case(),
            repository=repository,
            capability=capability,
            routed=True,
        )
        match = uitest_adapter.match(_ready_case(), repository)
        if match["matched"] is True:
            match_loopholes.append(name)
        if uitest_adapter.verification_plan(context):
            plan_loopholes.append(name)
    assert match_loopholes == []
    assert plan_loopholes == []


@pytest.mark.parametrize(
    "location",
    [
        "control-availability",
        "control-status",
        "result-availability",
        "result-status",
        "device-availability",
        "device-status",
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        pytest.param([], id="array"),
        pytest.param({}, id="object"),
    ],
)
def test_public_match_and_plan_reject_structured_ui_availability(
    uitest_adapter: Any,
    tmp_path: Path,
    location: str,
    value: object,
) -> None:
    root = tmp_path / location / "ui-repository"
    root.mkdir(parents=True, exist_ok=True)
    capability = _ready_capability(root)
    _mutate_ui_availability(capability, location, value)
    repository = _ready_repository(capability, root)
    case = _ready_case()
    try:
        match = uitest_adapter.match(case, repository)
        plan = uitest_adapter.verification_plan(
            _execution_context(
                tmp_path / location,
                case=case,
                repository=repository,
                capability=capability,
                routed=True,
            )
        )
    except Exception as exc:
        pytest.fail(
            f"{location} escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    assert match["matched"] is False, match
    assert match["reason_codes"], match
    assert plan == [], plan


@pytest.mark.parametrize(
    "location",
    [
        "control-availability",
        "control-status",
        "result-availability",
        "result-status",
        "device-availability",
        "device-status",
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        pytest.param([], id="array"),
        pytest.param({}, id="object"),
    ],
)
def test_normalize_structured_ui_availability_returns_blocked(
    uitest_adapter: Any,
    tmp_path: Path,
    location: str,
    value: object,
) -> None:
    raw = _ready_raw_result(tmp_path)
    _mutate_ui_availability(
        raw["execution_context"]["capability"],
        location,
        value,
    )
    try:
        result = uitest_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"{location} escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    assert checked["verdict"] in {"blocked", "not_run"}, checked
    assert checked["failure_class"] is None, checked
    assert checked["reason_code"], checked


def test_normalize_serial_cpu_claim_is_not_a_ui_pass(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="serial_cpu_passed",
        exit_code=0,
        cpu=8.0,
    )
    before = copy.deepcopy(raw)
    result = _assert_result(uitest_adapter.normalize_result(raw))
    assert raw == before
    assert result["verdict"] != "passed"
    assert result["reason_code"]
    assert _has_any(
        result,
        ("ui", "runner", "control", "result", "backend", "capability"),
    )


def test_ready_ui_result_must_match_capability_device_and_current_run(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _ready_raw_result(tmp_path / "baseline")
    assert uitest_adapter.normalize_result(baseline)["verdict"] == "passed"
    mutations: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
        (
            "runner-id",
            lambda raw: raw["execution_evidence"]["ui_runner"].update(
                runner_id="different-ui-runner"
            ),
        ),
        (
            "runner-argv",
            lambda raw: raw["execution_evidence"]["ui_runner"].update(
                argv=["python", "different_runner.py"]
            ),
        ),
        (
            "control-id",
            lambda raw: raw["execution_evidence"][
                "ui_control_backend"
            ].update(backend_id="different-ui-control"),
        ),
        (
            "control-operations",
            lambda raw: raw["execution_evidence"][
                "ui_control_backend"
            ].update(operations=["close"]),
        ),
        (
            "result-id",
            lambda raw: raw["execution_evidence"][
                "ui_result_backend"
            ].update(backend_id="different-ui-result"),
        ),
        (
            "result-source",
            lambda raw: raw["execution_evidence"]["ui_result"][
                "result_source"
            ].update(kind="test_id"),
        ),
        (
            "assertion-mode",
            lambda raw: raw["execution_evidence"]["ui_result"].update(
                assertion_modes=["unexpected_assertion"]
            ),
        ),
        (
            "report-schema",
            lambda raw: raw["execution_evidence"][
                "ui_result_backend"
            ].update(report_schema="different-ui-result-schema"),
        ),
        (
            "device-id",
            lambda raw: raw["execution_evidence"].update(
                device_id_masked="CV610-****-WRONG"
            ),
        ),
    ]
    loopholes: list[str] = []
    for name, mutate in mutations:
        raw = copy.deepcopy(baseline)
        mutate(raw)
        result = uitest_adapter.normalize_result(raw)
        if result["verdict"] == "passed":
            loopholes.append(name)
    assert loopholes == []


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
    uitest_adapter: Any,
    tmp_path: Path,
    field: str,
    value: object,
    set_failure_kind: bool,
) -> None:
    raw = _ready_raw_result(tmp_path)
    if set_failure_kind:
        raw["adapter_classification"]["kind"] = "ui_assertion_failed"
    target: dict[str, Any] = raw
    parts = field.split(".")
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = value
    try:
        result = uitest_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"{field} escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    assert checked["verdict"] != "passed", checked
    assert checked["reason_code"], checked


@pytest.mark.parametrize(
    "invalid_element",
    [
        pytest.param(None, id="null"),
        pytest.param({"unexpected": True}, id="object"),
        pytest.param(["nested"], id="array"),
        pytest.param("", id="empty-string"),
    ],
)
def test_ui_pass_does_not_filter_invalid_raw_argv_elements(
    uitest_adapter: Any,
    tmp_path: Path,
    invalid_element: object,
) -> None:
    raw = _ready_raw_result(tmp_path)
    baseline = _assert_result(uitest_adapter.normalize_result(raw))
    assert baseline["verdict"] == "passed", baseline
    raw["argv"].append(copy.deepcopy(invalid_element))
    try:
        result = uitest_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"invalid argv escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    assert checked["verdict"] != "passed", checked
    assert checked["reason_code"], checked


def test_ui_artifact_run_ids_and_attachment_ids_are_bound(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _ready_raw_result(tmp_path / "baseline")
    assert uitest_adapter.normalize_result(baseline)["verdict"] == "passed"
    roles = [
        item["role"]
        for item in baseline["execution_evidence"]["artifact_bindings"]
    ]
    assert set(roles) == {
        "stdout",
        "stderr",
        "report",
        "attachment:ui_tree",
    }
    loopholes: list[str] = []
    for role in roles:
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role)["run_id"] = "RUN-STALE-C12"
        if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(role)
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role).pop("run_id")
        if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:missing")
    raw = copy.deepcopy(baseline)
    raw["execution_evidence"]["run_id"] = "RUN-STALE-C12"
    if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
        loopholes.append("execution_evidence.run_id")
    raw = copy.deepcopy(baseline)
    raw["attachments"][0]["run_id"] = "RUN-STALE-C12"
    if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
        loopholes.append("attachment.run_id")
    raw = copy.deepcopy(baseline)
    raw["attachments"][0].pop("run_id")
    if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
        loopholes.append("attachment.run_id:missing")
    assert loopholes == []


def test_ui_actual_artifact_and_attachment_hashes_are_bound(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _ready_raw_result(tmp_path / "baseline")
    assert uitest_adapter.normalize_result(baseline)["verdict"] == "passed"
    roles = [
        item["role"]
        for item in baseline["execution_evidence"]["artifact_bindings"]
    ]
    loopholes: list[str] = []
    for role in roles:
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role)["sha256"] = "0" * 64
        if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:declared")
        raw = copy.deepcopy(baseline)
        _artifact_binding(raw, role).pop("sha256")
        if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:missing")

        raw = copy.deepcopy(baseline)
        run_root = Path(raw["execution_context"]["run_root"]).resolve()
        artifact_path = run_root / _artifact_binding(raw, role)["path"]
        with artifact_path.open("ab") as handle:
            handle.write(b"\n")
        if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:bytes-changed")
    raw = copy.deepcopy(baseline)
    raw["attachments"][0]["sha256"] = "0" * 64
    if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
        loopholes.append("attachment.sha256")
    raw = copy.deepcopy(baseline)
    raw["attachments"][0].pop("sha256")
    if uitest_adapter.normalize_result(raw)["verdict"] == "passed":
        loopholes.append("attachment.sha256:missing")
    assert loopholes == []


def test_normalize_exit_zero_or_screenshot_without_backend_is_not_passed(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    exit_zero = _raw_result(
        tmp_path / "exit-zero",
        kind="process_exit_only",
        exit_code=0,
    )
    screenshot = _raw_result(
        tmp_path / "screenshot",
        kind="screenshot_only",
        exit_code=0,
        include_screenshot=True,
    )
    for raw in (exit_zero, screenshot):
        result = _assert_result(uitest_adapter.normalize_result(raw))
        assert result["verdict"] != "passed"
        assert result["reason_code"]


def test_normalize_fake_backend_names_do_not_become_evidence(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="claimed_ui_passed",
        exit_code=0,
        include_backend=True,
    )
    result = _assert_result(uitest_adapter.normalize_result(raw))
    assert result["verdict"] != "passed"
    assert result["reason_code"]
    serialized = json.dumps(result, ensure_ascii=True).casefold()
    assert "fake" not in serialized or result["verdict"] != "passed"


def test_normalize_capability_gap_is_blocked_or_not_run(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="capability_gap",
        exit_code=None,
        cpu=None,
    )
    result = _assert_result(uitest_adapter.normalize_result(raw))
    assert result["verdict"] in {"blocked", "not_run"}
    assert result["failure_class"] is None
    assert result["reason_code"]
    assert GAP_CODES & set(
        re.findall(r"[a-z]+(?:_[a-z]+)+", result["reason_code"])
    ) or _has_any(result, ("ui", "runner", "control", "result", "backend"))


def test_normalize_timeout_and_unknown_nonzero_are_infrastructure(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    timeout_raw = _raw_result(
        tmp_path / "timeout",
        kind="timeout",
        exit_code=124,
        cpu=None,
    )
    unknown_raw = _raw_result(
        tmp_path / "unknown",
        kind="unknown_nonzero",
        exit_code=7,
        cpu=None,
    )
    timeout = _assert_result(uitest_adapter.normalize_result(timeout_raw))
    unknown = _assert_result(uitest_adapter.normalize_result(unknown_raw))
    assert timeout["verdict"] == "infrastructure_failed"
    assert timeout["failure_class"] == "timeout"
    assert unknown["verdict"] == "infrastructure_failed"
    assert unknown["failure_class"] == "unknown"
    assert unknown["verdict"] != "product_failed"


def test_normalize_serial_ui_assertion_failure_is_not_run_or_blocked(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="ui_assertion_failed",
        exit_code=1,
        cpu=12.0,
    )
    result = _assert_result(uitest_adapter.normalize_result(raw))
    assert result["verdict"] in {"not_run", "blocked"}, result
    assert result["verdict"] != "test_failed"
    assert result["failure_class"] is None
    assert _has_any(
        result,
        ("serial", "cpu", "probe", "automation", "not_ui"),
    )


def test_normalize_result_ids_are_deterministic_and_coordinate_bound(
    uitest_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        kind="capability_gap",
        exit_code=None,
        cpu=None,
    )
    first = _assert_result(uitest_adapter.normalize_result(raw))
    repeated = _assert_result(uitest_adapter.normalize_result(raw))
    other = copy.deepcopy(raw)
    other["vector_id"] = "VEC-TC-GUI-034-RETRY"
    second = _assert_result(uitest_adapter.normalize_result(other))
    assert first["result_id"] == repeated["result_id"]
    assert first["result_id"] != second["result_id"]
    assert first["verdict"] != "passed"
    assert second["verdict"] != "passed"


def test_real_tc_gui_034_source_is_serial_scene_input_only(
    uitest_adapter: Any,
) -> None:
    assert _sha256_file(UI_SOURCE) == SOURCE_HASH
    source = UI_SOURCE.read_text(encoding="utf-8")
    assert "TC_GUI_034" in source
    assert "serial_command" in source
    assert "serial_read_until" in source
    assert "clean_buffer" in source
    assert "TOPCPU:" in source
    assert "top -bn2" in source
    for missing_token in (
        "appium",
        "uiautomator",
        "UiDriver",
        "screenshot",
        "ui_control_backend",
        "ui_result_backend",
    ):
        assert missing_token.casefold() not in source.casefold()
    capability = uitest_adapter.probe(_repository())
    assert capability["support_status"] == "skeleton"
    assert capability["missing"]
    assert capability["golden_samples"][0]["acceptance_role"] == (
        "scene_input_only"
    )


def test_real_capability_names_exact_missing_ui_backend(
    uitest_adapter: Any,
) -> None:
    capability = uitest_adapter.probe(_repository())
    missing_text = _semantic_text(capability["missing"])
    assert _has_any(missing_text, ("runner",))
    assert _has_any(missing_text, ("control", "backend"))
    assert _has_any(missing_text, ("result", "backend"))
    assert all(
        item.get("availability") == "not_verified"
        for item in capability["runtime_evidence"]
        if "availability" in item
    )
    entry = capability["execution_entries"][0]
    assert entry["framework"] == "pytest"
    assert entry["dedicated_ui_runner"] is False
    assert entry["executed"] is False
