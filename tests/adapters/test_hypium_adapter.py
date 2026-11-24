from __future__ import annotations

import copy
import hashlib
import importlib
import inspect
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Mapping

import pytest

from autotest_workflow.adapters.base import (
    AdapterMatch,
    AdapterResultRequired,
    ImplementationRules,
    RequiredInput,
    VerificationStep,
)
from autotest_workflow.adapters.registry import ADAPTER_REGISTRY_VERSION
from autotest_workflow.contracts.validation import get_schema_repository


pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_ROOT = ROOT / "tests" / "fixtures" / "hypium" / "reference"
REFERENCE_EVIDENCE_ROOT = (
    ROOT / "tests" / "fixtures" / "hypium" / "reference-evidence"
)
ADAPTER_PATH = ROOT / "autotest_workflow" / "adapters" / "hypium_adapter.py"
ADAPTER_MODULE = "autotest_workflow.adapters.hypium_adapter"
EVIDENCE_PATH = (
    ROOT / "autotest_workflow" / "adapters" / "hypium_evidence.py"
)
EVIDENCE_MODULE = "autotest_workflow.adapters.hypium_evidence"
VERIFICATION_DOC = (
    ROOT / "docs" / "testing"
    / "2026-11-24-c13-hypium-adapter-verification.md"
)
THIRD_REVIEW_TEST_DOC = (
    ROOT / "docs" / "testing"
    / "2026-11-24-c13-third-review-tests.md"
)
THIRD_REVIEW_FINDINGS = (
    "CR-V3-1",
    "CR-V3-2",
    "CR-V3-3",
    "CR-V3-4",
    "IM-V3-1",
    "IM-V3-2",
    "MI-V3-1",
)

SOURCE_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/"
    "UitestUiWindow.test.ets"
)
OH_PACKAGE_REL = "test/xts/acts/testfwk/uitest/oh-package.json5"
BUILD_GN_REL = "test/xts/acts/testfwk/uitest/BUILD.gn"
TEST_JSON_REL = "test/xts/acts/testfwk/uitest/Test.json"
MODULE_REL = "test/xts/acts/testfwk/uitest/entry/src/ohosTest/module.json5"
TEST_ABILITY_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
    "testability/TestAbility.ets"
)
TEST_RUNNER_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
    "testrunner/OpenHarmonyTestRunner.ts"
)
XDEVICE_DRIVER_REL = (
    "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/"
    "oh_jsunit_driver.py"
)

CASE_NODE = "uitestUiWindowTest#testApi9_UiWindow_getBundleName"
DESCRIBE = "uitestUiWindowTest"
IT = "testApi9_UiWindow_getBundleName"
CASE_ID = "TC_C13_HYPIUM_UI_WINDOW_BUNDLE"
CONTRACT_ID = "CONTRACT-C13-HYPIUM-UI"
VECTOR_ID = "VECTOR-C13-HYPIUM-UI-SINGLE"
BUNDLE_NAME = "com.uitest.acts"
MODULE_NAME = "entry_test"
HYPIUM_VERSION = "1.0.11"
TEST_ABILITY = "TestAbility"
RUNNER = "UiDriver+hdc"
TEST_RUNNER = "OpenHarmonyTestRunner"
DRIVER_TYPE = "OHJSUnitTest"
PRODUCT_NAME = "controlled_standard_product"
SDK_FINGERPRINT = "a" * 64
STATUS_DIGEST = "b" * 64
ENVIRONMENT_FINGERPRINT = "c" * 64
UNKNOWN_REVISION = "UNKNOWN-REFERENCE-SOURCES-NO-GIT"
RUN_ID = "RUN-C13-HYPIUM-CONTROLLED"
BUILD_RUN_ID_RE = re.compile(r"^C13-BUILD-[0-9a-f]{12}$")
RUN_STARTED_AT = "2026-11-24T10:00:00Z"
RUN_FINISHED_AT = "2026-11-24T10:00:10Z"
APPROVED_BUILD_TIMEOUT_SECONDS = 3600
RUN_STARTED_XML = "2026-11-24 10:00:01"
RUN_FINISHED_XML = "2026-11-24 10:00:09"
ROOT_TIMESTAMP_XML = "2026-11-24T10:00:01.000"
SUITE_TIMESTAMP_XML = "2026-11-24T10:00:01.100"
CASE_TIMESTAMP_XML = "2026-11-24T10:00:02.000"
DEVICE_SN = "C13-SERIAL-0001"
DEVICE_ID = "OH-STANDARD-****-C13"
HDC_TARGET = "192.0.2.13:8710"
UI_EXPECTED_BUNDLE = "com.uitestScene.acts"
BUILD_ENTRY = "./build.sh"
BUILD_TARGET = "ActsUiTest"
XDEVICE_ARGV = [
    "python",
    "-m",
    "xdevice",
    "run",
    "acts",
    "-l",
    "ActsUiTest",
    "-ta",
    f"class:{CASE_NODE}",
    "-sn",
    DEVICE_SN,
    "-rp",
    RUN_ID,
]
XDEVICE_TEMPLATE_ARGV = [
    "python",
    "-m",
    "xdevice",
    "run",
    "acts",
    "-l",
    "ActsUiTest",
    "-ta",
    f"class:{CASE_NODE}",
    "-sn",
    "<validated-device-sn>",
    "-rp",
    "<run-id>",
]
HAP_NAMES = (
    "ActsUiTest.hap",
    "ActsUiTestScene.hap",
    "ActsUiTestEntry.hap",
)
REQUIRED_INPUT_CODES = (
    "hypium_product_sdk",
    "hypium_signing_permission_config",
    "hypium_build_artifacts",
    "hypium_device",
    "hypium_hdc_transport",
    "hypium_result_backend",
)
REPORT_ROOT_REL = f"reports/{RUN_ID}"
REPORT_REL = f"{REPORT_ROOT_REL}/result/{MODULE_NAME}.xml"
TASK_LOG_REL = f"{REPORT_ROOT_REL}/log/task_log.log"
LEGACY_TASK_LOG_REL = "logs/xdevice.task.log"
STDOUT_REL = "logs/xdevice.stdout.log"
STDERR_REL = "logs/xdevice.stderr.log"
BUILD_LOG_REL = "logs/build.log"
BUILD_MANIFEST_REL = "artifacts/build-manifest.json"
HAP_MANIFEST_REL = "artifacts/hap-manifest.json"
BUILD_RECEIPT_REL = "artifacts/build-execution.json"
STAGE_MANIFEST_REL = "artifacts/stage-manifest.json"
DUMP_LAYOUT_REL = "captures/dumpLayout.raw.json"
CAPTURE_MANIFEST_REL = "captures/dumpLayout.capture.json"
STAGED_SOURCE_REL = "source-root"
REFERENCE_XML_PATH = REFERENCE_EVIDENCE_ROOT / "ActsBootstrapTest.xml"
REFERENCE_DUMP_SOURCE_PATH = (
    REFERENCE_EVIDENCE_ROOT / "ui_driver_test.cpp"
)
REQUIRED_SOURCE_ROOT_PATHS = (
    ".gn",
    "build.sh",
    "build/hb/main.py",
    "build/scripts/tools_checker.py",
)
UNLIMITED_INT_NORMALIZE_SCRIPT = r"""
import json
import sys
from pathlib import Path

from autotest_workflow.adapters.hypium_adapter import HypiumAdapter

raw = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
result = HypiumAdapter().normalize_result(raw)
print(
    json.dumps(
        {
            "digit_limit": sys.get_int_max_str_digits(),
            "failure_class": result.get("failure_class"),
            "reason_code": result.get("reason_code"),
            "verdict": result.get("verdict"),
        },
        ensure_ascii=True,
        sort_keys=True,
    )
)
"""
OVERSIZED_INTEGER_MARKER = "__C13_OVERSIZED_INTEGER_MARKER__"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_tree_digest(
    root: Path,
    *,
    exclude_top_level_out: bool = False,
) -> tuple[str, int]:
    resolved_root = root.resolve()
    records: list[tuple[str, Path]] = []
    for current, directory_names, file_names in os.walk(
        resolved_root,
        topdown=True,
        followlinks=False,
    ):
        current_path = Path(current)
        directory_names[:] = sorted(
            name
            for name in directory_names
            if name != ".git"
            and not (
                exclude_top_level_out
                and current_path == resolved_root
                and name == "out"
            )
        )
        for name in sorted(file_names):
            if name == ".git":
                continue
            path = current_path / name
            if path.is_file() and not path.is_symlink():
                records.append(
                    (path.relative_to(resolved_root).as_posix(), path)
                )
    digest = hashlib.sha256()
    for relative_path, path in sorted(records, key=lambda item: item[0]):
        digest.update(relative_path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(path.stat().st_size).encode("ascii"))
        digest.update(b"\0")
        digest.update(_sha256_file(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest(), len(records)


def _write(path: Path, content: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8", newline="\n")
    else:
        path.write_bytes(content)
    return path


def _json(path: Path, value: Mapping[str, Any]) -> Path:
    return _write(
        path,
        json.dumps(
            value,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )


def _directory_link(link: Path, target: Path, *, kind: str) -> None:
    assert kind in {"symlink", "junction"}
    assert not link.exists()
    target.mkdir(parents=True, exist_ok=True)
    link.parent.mkdir(parents=True, exist_ok=True)
    if kind == "junction" and os.name == "nt":
        completed = subprocess.run(
            [
                "cmd.exe",
                "/d",
                "/c",
                "mklink",
                "/J",
                str(link.resolve()),
                str(target.resolve()),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert completed.returncode == 0, (
            completed.stdout,
            completed.stderr,
        )
        assert link.is_dir()
    else:
        link.symlink_to(target, target_is_directory=True)


def _load_adapter_class() -> type[Any]:
    if not ADAPTER_PATH.is_file():
        pytest.fail(
            "production-missing: "
            "autotest_workflow/adapters/hypium_adapter.py does not exist",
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
    adapter_class = getattr(module, "HypiumAdapter", None)
    if adapter_class is None:
        pytest.fail(
            "production-missing: HypiumAdapter is not exported",
            pytrace=False,
        )
    return adapter_class


@pytest.fixture
def hypium_adapter() -> Any:
    return _load_adapter_class()()


def _load_evidence_module() -> Any:
    if not EVIDENCE_PATH.is_file():
        pytest.fail(
            "production-missing: "
            "autotest_workflow/adapters/hypium_evidence.py does not exist",
            pytrace=False,
        )
    return importlib.import_module(EVIDENCE_MODULE)


def _controlled_build_process(
    tmp_path: Path,
    run_root: Path,
    *,
    hap_names: tuple[str, ...] = HAP_NAMES,
    exit_code: int = 0,
) -> Path:
    script = [
        "import pathlib",
        "import sys",
        "",
        "cwd = pathlib.Path.cwd()",
        f"marker_root = pathlib.Path({str(run_root.resolve())!r})",
        '(marker_root / "build-argv.txt").write_text(',
        '    "\\n".join(sys.argv[1:]) + "\\n", encoding="utf-8"',
        ")",
        'print("controlled-build-stdout")',
        'print("controlled-build-stderr", file=sys.stderr)',
    ]
    if hap_names:
        script.extend(
            [
                f'output = cwd / "out" / {PRODUCT_NAME!r} / '
                '"packages" / "phone"',
                "output.mkdir(parents=True, exist_ok=True)",
            ]
        )
        for index, name in enumerate(hap_names, start=1):
            payload = f"controlled-hap-{index}:{name}\n".encode()
            script.append(
                f"(output / {name!r}).write_bytes({payload!r})"
            )
    script.extend(
        [
            '(marker_root / "build-ran.txt").write_text('
            '"controlled-child-process\\n", encoding="utf-8")',
            f"raise SystemExit({exit_code})",
            "",
        ]
    )
    return _write(
        tmp_path / "controlled-build-process.py",
        "\n".join(script),
    )


def _stage_source_for_test(
    evidence_module: Any,
    source_root: Path,
    run_root: Path,
    expected_tree_sha256: str,
) -> Mapping[str, Any]:
    parameters = inspect.signature(
        evidence_module.stage_source
    ).parameters
    if "expected_tree_sha256" in parameters:
        return evidence_module.stage_source(
            source_root=str(source_root),
            run_root=str(run_root),
            expected_tree_sha256=expected_tree_sha256,
        )
    return evidence_module.stage_source(
        str(source_root),
        str(run_root),
    )


def _execute_real_build(
    tmp_path: Path,
    approved: Mapping[str, Any],
    run_root: Path,
    *,
    hap_names: tuple[str, ...] = HAP_NAMES,
    exit_code: int = 0,
    timeout_seconds: float | int = APPROVED_BUILD_TIMEOUT_SECONDS,
) -> Mapping[str, Any] | None:
    evidence_module = _load_evidence_module()
    build = approved["build"]
    source_root = Path(build["source_root"]).resolve()
    tree_digest, file_count = _canonical_tree_digest(source_root)
    if (
        build.get("source_tree_sha256") != tree_digest
        or build.get("source_file_count") != file_count
    ):
        pytest.fail(
            "approved build inputs do not bind the current source tree digest"
        )
    _stage_source_for_test(
        evidence_module,
        source_root,
        run_root.resolve(),
        tree_digest,
    )
    harness = _controlled_build_process(
        tmp_path,
        run_root,
        hap_names=hap_names,
        exit_code=exit_code,
    )

    def controlled_process_argv(
        logical_argv: list[str],
    ) -> list[str]:
        return [
            sys.executable,
            str(harness.resolve()),
            *logical_argv,
        ]

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(
            evidence_module,
            "_process_build_argv",
            controlled_process_argv,
        )
        parameters = inspect.signature(
            evidence_module.execute_build
        ).parameters
        timeout_arguments = (
            {"timeout_seconds": timeout_seconds}
            if "timeout_seconds" in parameters
            else {}
        )
        return_code, manifest = evidence_module.execute_build(
            str(run_root.resolve()),
            RUN_ID,
            PRODUCT_NAME,
            BUILD_TARGET,
            **timeout_arguments,
        )
    if exit_code == 0:
        assert return_code == 0
    return manifest


def _required_keys(typed_dict: type[Any]) -> set[str]:
    return set(typed_dict.__required_keys__)


def _string_list(value: object, *, nonempty: bool = False) -> bool:
    return (
        isinstance(value, list)
        and (bool(value) or not nonempty)
        and all(isinstance(item, str) and item for item in value)
    )


def _record(
    root: Path,
    relative_path: str,
    evidence_id: str,
    kind: str,
    **extra: Any,
) -> dict[str, Any]:
    path = root / relative_path
    assert path.is_file(), path
    return {
        "evidence_id": evidence_id,
        "relative_path": relative_path,
        "sha256": _sha256_file(path),
        "size_bytes": path.stat().st_size,
        "kind": kind,
        "executed": False,
        **extra,
    }


def _workspace(tmp_path: Path) -> Path:
    assert REFERENCE_ROOT.is_dir(), REFERENCE_ROOT
    root = tmp_path / "hypium-reference"
    root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REFERENCE_ROOT, root)
    evidence_root = root.parent / "reference-evidence"
    shutil.copytree(REFERENCE_EVIDENCE_ROOT, evidence_root)
    assert not (root / ".git").exists()
    return root


def _build_source_root(tmp_path: Path) -> Path:
    root = tmp_path / "openharmony-source"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REFERENCE_ROOT / "build.sh", root / "build.sh")
    for relative_path, content in {
        ".gn": "# C13 controlled OpenHarmony structure fixture\n",
        "build/hb/main.py": "# C13 controlled hb entry marker\n",
        "build/scripts/tools_checker.py": (
            "# C13 controlled tools_checker marker\n"
        ),
    }.items():
        _write(root / relative_path, content)
    assert not (root / "prebuilts").exists()
    return root


def _case() -> dict[str, Any]:
    return {
        "id": CASE_ID,
        "automation_status": "automatable",
        "routing": {
            "test_surface": "ui",
            "execution_target": "device",
            "runtime": "openharmony_standard",
            "framework_hint": "hypium_ui",
        },
        "target_object": {
            "kind": "openharmony_hypium_ui_case",
            "identifier": CASE_NODE,
            "relative_path": SOURCE_REL,
        },
        "test_data": {
            "repository_revision": UNKNOWN_REVISION,
            "node_id": CASE_NODE,
            "source_file": SOURCE_REL,
            "bundle_name": BUNDLE_NAME,
            "module_name": MODULE_NAME,
            "hypium_version": HYPIUM_VERSION,
            "test_ability": TEST_ABILITY,
            "test_runner": TEST_RUNNER,
            "xdevice_driver_type": DRIVER_TYPE,
            "install_artifacts": list(HAP_NAMES),
            "ui_observation": UI_EXPECTED_BUNDLE,
        },
        "required_verification_level": "L3",
    }


def _capability(root: Path) -> dict[str, Any]:
    source = _record(
        root,
        SOURCE_REL,
        "EV-C13-SOURCE",
        "implementation",
        node_id=CASE_NODE,
        describe=DESCRIBE,
        it=IT,
        framework="hypium",
        test_surface="ui",
        execution_target="device",
        runtime="openharmony_standard",
        bundle_name=BUNDLE_NAME,
        module_name=MODULE_NAME,
        hypium_version=HYPIUM_VERSION,
        test_ability=TEST_ABILITY,
        test_runner=TEST_RUNNER,
        xdevice_driver_type=DRIVER_TYPE,
        ui_operation="Driver.create/findWindow/getBundleName",
        install_artifacts=list(HAP_NAMES),
    )
    dependency = _record(
        root,
        OH_PACKAGE_REL,
        "EV-C13-DEPENDENCY",
        "dependency",
        dependency_name="@ohos/hypium",
        dependency_version=HYPIUM_VERSION,
    )
    module = _record(
        root,
        MODULE_REL,
        "EV-C13-MODULE",
        "module_config",
        bundle_name=BUNDLE_NAME,
        module_name=MODULE_NAME,
        test_ability=TEST_ABILITY,
    )
    build_gn = _record(
        root,
        BUILD_GN_REL,
        "EV-C13-BUILD-GN",
        "build_config",
        build_target="ActsUiTest",
        install_artifacts=list(HAP_NAMES),
    )
    test_json = _record(
        root,
        TEST_JSON_REL,
        "EV-C13-TEST-JSON",
        "test_config",
        bundle_name=BUNDLE_NAME,
        module_name=MODULE_NAME,
        driver_type=DRIVER_TYPE,
        install_artifacts=list(HAP_NAMES),
    )
    test_ability = _record(
        root,
        TEST_ABILITY_REL,
        "EV-C13-TEST-ABILITY",
        "test_ability",
        test_ability=TEST_ABILITY,
        hypium_api="Hypium.hypiumTest",
    )
    test_runner = _record(
        root,
        TEST_RUNNER_REL,
        "EV-C13-TEST-RUNNER",
        "test_runner",
        test_runner=TEST_RUNNER,
        test_ability=TEST_ABILITY,
    )
    driver = _record(
        root,
        XDEVICE_DRIVER_REL,
        "EV-C13-XDEVICE-DRIVER",
        "xdevice_driver",
        driver_type=DRIVER_TYPE,
        driver_class="OHJSUnitTestDriver",
        report_convention=f"reports/<run-id>/result/{MODULE_NAME}.xml",
    )
    execution = {
        "evidence_id": test_json["evidence_id"],
        "relative_path": TEST_JSON_REL,
        "sha256": test_json["sha256"],
        "kind": "execution",
        "execution_kind": "hypium_ui_automation",
        "framework": "hypium",
        "runner": RUNNER,
        "driver_type": DRIVER_TYPE,
        "bundle_name": BUNDLE_NAME,
        "module_name": MODULE_NAME,
        "case_node": CASE_NODE,
        "argv": list(XDEVICE_TEMPLATE_ARGV),
        "cwd": ".",
        "executed": False,
        "runtime_availability": "not_verified",
        "artifacts": list(HAP_NAMES),
        "source_evidence_refs": [
            {
                "evidence_id": item["evidence_id"],
                "relative_path": item["relative_path"],
                "sha256": item["sha256"],
            }
            for item in (test_json, test_runner, driver)
        ],
    }
    driver_entry = {
        "evidence_id": driver["evidence_id"],
        "relative_path": XDEVICE_DRIVER_REL,
        "sha256": driver["sha256"],
        "kind": "xdevice_driver",
        "framework": "hypium",
        "runner": RUNNER,
        "driver_type": DRIVER_TYPE,
        "driver_class": "OHJSUnitTestDriver",
        "executed": False,
        "runtime_availability": "not_verified",
    }
    runtime = [
        {
            **test_ability,
            "runtime": "openharmony_standard",
            "framework": "hypium",
            "availability": "not_verified",
        },
        {
            **test_runner,
            "runtime": "openharmony_standard",
            "framework": "hypium",
            "availability": "not_verified",
        },
    ]
    device = [
        {
            **test_json,
            "kind": "static_device_runner",
            "driver_type": DRIVER_TYPE,
            "transport": "hdc",
            "availability": "not_verified",
            "execution_claim": "static_registration_only",
        }
    ]
    records = [
        source,
        dependency,
        module,
        build_gn,
        test_json,
        test_ability,
        test_runner,
        driver,
    ]
    evidence_refs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in records:
        evidence_id = item["evidence_id"]
        if evidence_id in seen:
            continue
        seen.add(evidence_id)
        evidence_refs.append(
            {
                "evidence_id": evidence_id,
                "relative_path": item["relative_path"],
                "sha256": item["sha256"],
            }
        )
    return {
        "adapter_id": "hypium_ui",
        "adapter_version": "1.0",
        "support_status": "ready",
        "implementation_evidence": [build_gn, test_json],
        "golden_samples": [source],
        "execution_entries": [execution, driver_entry],
        "runtime_evidence": runtime,
        "device_evidence": device,
        "readiness": {
            "discovery": {"status": "ready", "reason_codes": []},
            "build": {
                "status": "not_ready",
                "reason_codes": [
                    "hypium_product_sdk",
                    "hypium_signing_permission_config",
                ],
            },
            "run": {
                "status": "not_ready",
                "reason_codes": [
                    "hypium_build_artifacts",
                    "hypium_device",
                    "hypium_hdc_transport",
                    "hypium_result_backend",
                ],
            },
        },
        "missing": [],
        "conflicting": [],
        "evidence_refs": evidence_refs,
    }


def _repository(root: Path, capability: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "adapter_registry_version": ADAPTER_REGISTRY_VERSION,
        "adapter_versions": [
            {"adapter_id": "hypium_ui", "adapter_version": "1.0"}
        ],
        "repository": {
            "requested_path": str(root),
            "resolved_path": str(root),
            "git_head": None,
            "branch": None,
            "dirty": False,
            "status_digest": STATUS_DIGEST,
            "remote_masked": None,
            "git_available": False,
            "git_stable": True,
        },
        "capabilities": [copy.deepcopy(dict(capability))],
        "evidence": [],
        "errors": [],
        "generated_at": "2026-11-24T00:00:00Z",
    }


def _route(case: Mapping[str, Any]) -> dict[str, Any]:
    routing = case["routing"]
    return {
        "adapter_id": "hypium_ui",
        "test_surface": routing["test_surface"],
        "execution_target": routing["execution_target"],
        "runtime": routing["runtime"],
        "framework": "hypium",
        "runner": RUNNER,
        "dependency_mode": "real",
        "support_status": "ready",
    }


def _build_approval(
    root: Path,
    build_root: Path,
    run_root: Path,
) -> dict[str, Any]:
    reference_build_script = REFERENCE_ROOT / "build.sh"
    build_script = build_root / "build.sh"
    assert reference_build_script.is_file(), reference_build_script
    assert build_script.is_file(), build_script
    assert _sha256_file(build_script) == _sha256_file(reference_build_script)
    signing = _json(
        root / "build" / "approval" / "signing-profile.json",
        {
            "approved": True,
            "product": PRODUCT_NAME,
            "purpose": "controlled C13 fixture",
        },
    )
    permission_config = root / MODULE_REL
    build_output = (
        run_root
        / STAGED_SOURCE_REL
        / "out"
        / PRODUCT_NAME
        / "packages"
        / "phone"
    )
    source_tree_sha256, source_file_count = _canonical_tree_digest(
        build_root
    )
    return {
        "product_sdk": {
            "approved": True,
            "product_name": PRODUCT_NAME,
            "sdk_fingerprint": SDK_FINGERPRINT,
        },
        "signing_permission": {
            "approved": True,
            "signing_profile": {
                "relative_path": signing.relative_to(root).as_posix(),
                "sha256": _sha256_file(signing),
            },
            "permission_config": {
                "relative_path": MODULE_REL,
                "sha256": _sha256_file(permission_config),
            },
        },
        "build": {
            "approved": True,
            "source_root": str(build_root.resolve()),
            "build_root": str(build_root.resolve()),
            "build_entry": [BUILD_ENTRY],
            "target": BUILD_TARGET,
            "timeout_seconds": APPROVED_BUILD_TIMEOUT_SECONDS,
            "output_root": str(build_output),
            "source_tree_sha256": source_tree_sha256,
            "source_file_count": source_file_count,
            "log_path": BUILD_LOG_REL,
            "manifest_path": BUILD_MANIFEST_REL,
            "completed": False,
        },
    }


def _bind_real_build_result(
    approval: Mapping[str, Any],
    run_root: Path,
) -> dict[str, Any]:
    updated = copy.deepcopy(dict(approval))
    build = updated["build"]
    manifest_path = run_root / BUILD_MANIFEST_REL
    hap_manifest_path = run_root / HAP_MANIFEST_REL
    stage_manifest_path = run_root / STAGE_MANIFEST_REL
    receipt_path = run_root / BUILD_RECEIPT_REL
    build_log = run_root / BUILD_LOG_REL
    build_manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )
    stage_manifest = json.loads(
        stage_manifest_path.read_text(encoding="utf-8")
    )
    hap_artifacts = build_manifest["hap_artifacts"]
    build["completed"] = True
    build["exit_code"] = 0
    build["hap_artifacts"] = hap_artifacts
    build["output_root"] = build_manifest["output_root"]
    build["hap_manifest_path"] = HAP_MANIFEST_REL
    build["hap_manifest_sha256"] = _sha256_file(hap_manifest_path)
    build["manifest_sha256"] = _sha256_file(manifest_path)
    build["log_sha256"] = _sha256_file(build_log)
    build["stage_manifest_path"] = STAGE_MANIFEST_REL
    build["stage_manifest_sha256"] = _sha256_file(stage_manifest_path)
    build["build_receipt_path"] = BUILD_RECEIPT_REL
    build["build_receipt_sha256"] = _sha256_file(receipt_path)
    build["source_tree_sha256"] = stage_manifest.get(
        "source_tree_sha256",
        build["source_tree_sha256"],
    )
    build["source_file_count"] = stage_manifest.get(
        "file_count",
        build["source_file_count"],
    )
    return updated


def _run_approval(
    approval: Mapping[str, Any],
    run_root: Path,
) -> dict[str, Any]:
    updated = copy.deepcopy(dict(approval))
    haps = updated["build"]["hap_artifacts"]
    updated["run"] = {
        "authorized": True,
        "run_id": RUN_ID,
        "device": {
            "authorized": True,
            "sn": DEVICE_SN,
            "id_masked": DEVICE_ID,
            "runtime": "openharmony_standard",
        },
        "hdc_transport": {
            "available": True,
            "kind": "tcp",
            "target": HDC_TARGET,
        },
        "hap_artifacts": copy.deepcopy(haps),
        "result_backend": {
            "available": True,
            "kind": "xdevice_result_xml",
            "report_root": REPORT_ROOT_REL,
            "report_path": REPORT_REL,
            "naive_timestamp_offset": "Z",
        },
        "build_manifest_path": BUILD_MANIFEST_REL,
        "build_manifest_sha256": updated["build"]["manifest_sha256"],
        "hap_manifest_path": HAP_MANIFEST_REL,
        "hap_manifest_sha256": updated["build"]["hap_manifest_sha256"],
        "stage_manifest_path": STAGE_MANIFEST_REL,
        "stage_manifest_sha256": updated["build"][
            "stage_manifest_sha256"
        ],
        "build_receipt_path": BUILD_RECEIPT_REL,
        "build_receipt_sha256": updated["build"][
            "build_receipt_sha256"
        ],
        "output_root": updated["build"]["output_root"],
        "stdout_path": STDOUT_REL,
        "stderr_path": STDERR_REL,
        "task_log_path": TASK_LOG_REL,
        "dump_layout_path": DUMP_LAYOUT_REL,
        "capture_manifest_path": CAPTURE_MANIFEST_REL,
        "run_root": str(run_root),
    }
    return updated


def _execution_context(
    tmp_path: Path,
    *,
    case: Mapping[str, Any] | None = None,
    capability: Mapping[str, Any] | None = None,
    repository: Mapping[str, Any] | None = None,
    include_build: bool = False,
    include_build_result: bool = False,
    include_run: bool = False,
) -> dict[str, Any]:
    root = _workspace(tmp_path)
    build_root = _build_source_root(tmp_path)
    selected_case = copy.deepcopy(dict(case or _case()))
    selected_capability = copy.deepcopy(
        dict(capability or _capability(root))
    )
    selected_repository = copy.deepcopy(
        dict(repository or _repository(root, selected_capability))
    )
    run_root = tmp_path / "run"
    run_root.mkdir(parents=True, exist_ok=True)
    approved_inputs: dict[str, Any] | None = None
    if include_build or include_build_result or include_run:
        approved_inputs = _build_approval(root, build_root, run_root)
    if include_build_result or include_run:
        assert approved_inputs is not None
        _execute_real_build(
            tmp_path,
            approved_inputs,
            run_root,
        )
        approved_inputs = _bind_real_build_result(
            approved_inputs,
            run_root,
        )
    if include_run:
        assert approved_inputs is not None
        approved_inputs = _run_approval(approved_inputs, run_root)
    selected_case["test_data"]["approved_inputs"] = copy.deepcopy(
        approved_inputs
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
    route = _route(selected_case)
    route_case = {
        "case_id": selected_case["id"],
        "decision": "routed",
        "adapter_id": "hypium_ui",
        "route_kind": "single",
        "route": route,
        "routes_by_side": None,
        "comparison": None,
        "support_status": "ready",
        "evidence_refs": [
            item["evidence_id"]
            for item in selected_capability["evidence_refs"]
        ],
        "reason_codes": ["hypium_discovery_ready"],
        "required_inputs": list(REQUIRED_INPUT_CODES),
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
        "generated_at": "2026-11-24T00:00:00Z",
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
        "current_repository_status_digest": STATUS_DIGEST,
        "run_root": str(run_root),
        "capability": selected_capability,
        "repository": probe,
        "approved_inputs": copy.deepcopy(approved_inputs),
    }


def _assert_match(value: object) -> dict[str, Any]:
    assert isinstance(value, dict), value
    assert _required_keys(AdapterMatch) <= set(value), value
    assert value["schema_version"] == "1.0"
    assert value["adapter_id"] == "hypium_ui"
    assert isinstance(value["matched"], bool)
    assert isinstance(value["confidence"], (int, float))
    assert 0.0 <= float(value["confidence"]) <= 1.0
    assert _string_list(value["reason_codes"])
    assert _string_list(value["evidence_refs"])
    assert _string_list(value["required_probe_sections"])
    return value


def _assert_step(step: object) -> dict[str, Any]:
    assert isinstance(step, dict), step
    assert _required_keys(VerificationStep) <= set(step), step
    assert isinstance(step["step_id"], str) and step["step_id"]
    assert step["level"] in {"L0", "L1", "L2", "L3"}
    assert _string_list(step["argv"], nonempty=True), step
    assert all(
        "\n" not in value and "\r" not in value
        for value in step["argv"]
    )
    assert isinstance(step["cwd"], str) and step["cwd"]
    assert type(step["timeout_seconds"]) is int
    assert 1 <= step["timeout_seconds"] <= 3600
    assert _string_list(step["preconditions"])
    assert _string_list(step["artifacts"])
    assert isinstance(step["env"], dict)
    assert all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in step["env"].items()
    )
    assert step["on_missing"] in {"blocked", "not_run", "fail"}
    return step


def _assert_result(value: object) -> dict[str, Any]:
    assert isinstance(value, dict), value
    errors = get_schema_repository().errors(
        "adapter-result-1.0.schema.json",
        value,
    )
    assert errors == [], [
        (list(error.absolute_path), str(error.validator), str(error.message))
        for error in errors
    ]
    assert _required_keys(AdapterResultRequired) <= set(value)
    return value


def _xdevice_xml(
    *,
    tests: int = 1,
    failures: int = 0,
    errors: int = 0,
    disabled: int = 0,
    root_skipped: int | None = None,
    suite_skipped: int | None = None,
    ignored: int = 0,
    unavailable: int = 0,
    case_status: str = "run",
    case_result: str = "completed",
    test_type: str = DRIVER_TYPE,
    extra_case: bool = False,
    failure_element: bool = False,
    error_element: bool = False,
    skipped_element: bool = False,
    starttime: str = RUN_STARTED_XML,
    endtime: str = RUN_FINISHED_XML,
    timestamp: str = ROOT_TIMESTAMP_XML,
    suite_timestamp: str = SUITE_TIMESTAMP_XML,
    case_timestamp: str = CASE_TIMESTAMP_XML,
    devices: str | None = None,
) -> str:
    root = ET.Element(
        "testsuites",
        {
            "tests": str(tests),
            "failures": str(failures),
            "disabled": str(disabled),
            "errors": str(errors),
            "time": "0.38",
            "timestamp": timestamp,
            "name": "AllTests",
            "starttime": starttime,
            "endtime": endtime,
            "repeat": "1",
            "round": "1",
            "test_type": test_type,
            "devices": (
                devices
                if devices is not None
                else json.dumps(
                    [
                        {
                            "sn": DEVICE_SN,
                            "model": "controlled",
                            "platform": "OpenHarmony",
                        }
                    ],
                    separators=(",", ":"),
                )
            ),
        },
    )
    if root_skipped is not None:
        root.attrib["skipped"] = str(root_skipped)
    if ignored:
        root.attrib["ignored"] = str(ignored)
    if unavailable:
        root.attrib["unavailable"] = str(unavailable)
    suite_attributes = {
        "name": MODULE_NAME,
        "tests": str(tests),
        "failures": str(failures),
        "disabled": str(disabled),
        "errors": str(errors),
        "time": "0.38",
        "timestamp": suite_timestamp,
    }
    if suite_skipped is not None:
        suite_attributes["skipped"] = str(suite_skipped)
    if ignored:
        suite_attributes["ignored"] = str(ignored)
    if unavailable:
        suite_attributes["unavailable"] = str(unavailable)
    suite = ET.SubElement(root, "testsuite", suite_attributes)

    def add_case(classname: str, name: str) -> ET.Element:
        attributes = {
            "classname": classname,
            "name": name,
            "status": case_status,
            "result": case_result,
            "time": "0.25",
            "timestamp": case_timestamp,
        }
        if ignored:
            attributes["ignored"] = str(ignored)
        if unavailable:
            attributes["unavailable"] = str(unavailable)
        node = ET.SubElement(suite, "testcase", attributes)
        if failure_element:
            ET.SubElement(node, "failure", {"message": "assertion failed"})
        if error_element:
            ET.SubElement(node, "error", {"message": "runner error"})
        if skipped_element:
            ET.SubElement(node, "skipped", {"message": "not executed"})
        return node

    add_case(DESCRIBE, IT)
    if extra_case:
        add_case(DESCRIBE, "testOtherCase")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        + ET.tostring(root, encoding="unicode")
        + "\n"
    )


def _reference_shaped_xdevice_xml(
    *,
    device_sn: str = DEVICE_SN,
    starttime: str = RUN_STARTED_XML,
    endtime: str = RUN_FINISHED_XML,
    timestamp: str = ROOT_TIMESTAMP_XML,
    suite_timestamp: str = SUITE_TIMESTAMP_XML,
    case_timestamp: str = CASE_TIMESTAMP_XML,
    malformed_devices: bool = False,
) -> str:
    assert REFERENCE_XML_PATH.is_file(), REFERENCE_XML_PATH
    root = ET.parse(REFERENCE_XML_PATH).getroot()
    devices = root.attrib["devices"]
    assert devices.startswith("<![CDATA[")
    assert "local_COM12" in devices
    devices = devices.replace("local_COM12", device_sn)
    if malformed_devices:
        devices = devices.removeprefix("<![CDATA[")
    root.attrib.update(
        {
            "tests": "1",
            "failures": "0",
            "disabled": "0",
            "errors": "0",
            "timestamp": timestamp,
            "starttime": starttime,
            "endtime": endtime,
            "test_type": DRIVER_TYPE,
            "devices": devices,
        }
    )
    suites = root.findall("testsuite")
    assert len(suites) == 1
    suite = suites[0]
    suite.attrib.update(
        {
            "name": MODULE_NAME,
            "tests": "1",
            "failures": "0",
            "disabled": "0",
            "skipped": "0",
            "errors": "0",
            "timestamp": suite_timestamp,
        }
    )
    for case in list(suite):
        suite.remove(case)
    ET.SubElement(
        suite,
        "testcase",
        {
            "classname": DESCRIBE,
            "name": IT,
            "status": "run",
            "result": "completed",
            "time": "0.25",
            "timestamp": case_timestamp,
        },
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        + ET.tostring(root, encoding="unicode")
        + "\n"
    )


def _dump_layout_payload(
    *,
    bundle_name: str = UI_EXPECTED_BUNDLE,
) -> dict[str, Any]:
    return {
        "attributes": {
            "windowId": "12",
            "bundleName": bundle_name,
            "componentType": "Root",
            "accessibilityId": "1",
            "content": "Window",
            "rectInScreen": "0,0,100,100",
        },
        "children": [
            {
                "attributes": {
                    "windowId": "12",
                    "bundleName": bundle_name,
                    "componentType": "List",
                    "accessibilityId": "2",
                    "content": "List",
                    "rectInScreen": "0,0,100,100",
                },
                "children": [
                    {
                        "attributes": {
                            "windowId": "12",
                            "bundleName": bundle_name,
                            "componentType": "Text",
                            "accessibilityId": "3",
                            "content": "Text List",
                            "rectInScreen": "0,0,100,100",
                        },
                        "children": [],
                    }
                ],
            },
            {
                "attributes": {
                    "windowId": "13",
                    "bundleName": BUNDLE_NAME,
                    "componentType": "Window",
                    "accessibilityId": "4",
                    "content": "Test Runner",
                    "rectInScreen": "0,0,50,50",
                },
                "children": [],
            },
        ],
    }


def _capture_manifest(
    raw_dump_sha256: str,
    task_log_sha256: str,
    *,
    run_id: str = RUN_ID,
    device_id_masked: str = DEVICE_ID,
    case_node: str = CASE_NODE,
    raw_path: str = DUMP_LAYOUT_REL,
    task_log_path: str = TASK_LOG_REL,
    naive_timestamp_offset: str = "Z",
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "manifest_kind": "uitest_dump_layout_capture",
        "tool": "uitest dumpLayout",
        "run_id": run_id,
        "device_id_masked": device_id_masked,
        "bundle_name": BUNDLE_NAME,
        "module_name": MODULE_NAME,
        "case_node": case_node,
        "task_log_path": task_log_path,
        "task_log_sha256": task_log_sha256,
        "raw_path": raw_path,
        "raw_sha256": raw_dump_sha256,
        "captured_at": "2026-11-24T10:00:08Z",
        "naive_timestamp_offset": naive_timestamp_offset,
        "query": {
            "operation": "findWindow",
            "bundle_name": UI_EXPECTED_BUNDLE,
        },
        "observation": {
            "bundle_name": UI_EXPECTED_BUNDLE,
        },
        "assertion": {
            "expected": UI_EXPECTED_BUNDLE,
            "actual": UI_EXPECTED_BUNDLE,
            "passed": True,
        },
    }


def _record_by_path(
    capability: Mapping[str, Any],
    relative_path: str,
) -> Mapping[str, Any]:
    stack: list[Any] = [capability]
    while stack:
        value = stack.pop()
        if isinstance(value, Mapping):
            if value.get("relative_path") == relative_path:
                return value
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
    raise AssertionError(f"record not found: {relative_path}")


def _context_repository_root(context: Mapping[str, Any]) -> Path:
    repository = context["repository"]
    section = repository.get("repository", repository)
    assert isinstance(section, Mapping)
    resolved = section.get("resolved_path")
    assert isinstance(resolved, str) and resolved
    return Path(resolved)


def _raw_result(
    tmp_path: Path,
    *,
    include_build: bool = True,
    include_build_result: bool = True,
    include_run: bool = True,
    attempt: int = 1,
) -> dict[str, Any]:
    context = _execution_context(
        tmp_path,
        include_build=include_build,
        include_build_result=include_build_result,
        include_run=include_run,
    )
    run_root = Path(context["run_root"]).resolve()
    _write(run_root / STDOUT_REL, "[xdevice] completed\n")
    _write(run_root / STDERR_REL, "")
    task_log_path = _write(
        run_root / TASK_LOG_REL,
        "[xdevice] selected ActsUiTest\n"
        "[2026-11-24 10:00:08] uitest dumpLayout\n"
        + json.dumps(
            _dump_layout_payload(),
            ensure_ascii=True,
            separators=(",", ":"),
        )
        + "\n",
    )
    _write(run_root / REPORT_REL, _xdevice_xml())
    raw_dump_path = _write(
        run_root / DUMP_LAYOUT_REL,
        json.dumps(
            _dump_layout_payload(),
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    capture_manifest = _capture_manifest(
        _sha256_file(raw_dump_path),
        _sha256_file(task_log_path),
    )
    capture_manifest_path = _json(
        run_root / CAPTURE_MANIFEST_REL,
        capture_manifest,
    )
    approved_inputs = context["approved_inputs"]
    assert isinstance(approved_inputs, dict)
    hap_records = copy.deepcopy(
        approved_inputs["run"]["hap_artifacts"]
    )
    artifact_bindings = []
    for role, relative_path in (
        ("stdout", STDOUT_REL),
        ("stderr", STDERR_REL),
        ("task_log", TASK_LOG_REL),
        ("result_xml", REPORT_REL),
        ("stage_manifest", STAGE_MANIFEST_REL),
        ("build_receipt", BUILD_RECEIPT_REL),
        ("build_manifest", BUILD_MANIFEST_REL),
        ("hap_manifest", HAP_MANIFEST_REL),
        ("dump_layout", DUMP_LAYOUT_REL),
        ("capture_manifest", CAPTURE_MANIFEST_REL),
    ):
        path = run_root / relative_path
        artifact_bindings.append(
            {
                "role": role,
                "path": relative_path,
                "sha256": _sha256_file(path),
                "run_id": RUN_ID,
            }
        )
    sample_record = _record_by_path(
        context["capability"],
        SOURCE_REL,
    )
    driver_record = _record_by_path(
        context["capability"],
        XDEVICE_DRIVER_REL,
    )
    source_bindings = {
        "design": {
            "expected": context["repository"]["source_design_sha256"],
            "observed": context["repository"]["source_design_sha256"],
        },
        "test_cases": {
            "expected": context["repository"]["source_test_cases_sha256"],
            "observed": context["repository"]["source_test_cases_sha256"],
        },
        "probe": {
            "expected": context["route_decision"]["source_probe_sha256"],
            "observed": context["route_decision"]["source_probe_sha256"],
        },
        "route": {
            "expected": _sha256_file(
                Path(context["route_decision_path"])
            ),
            "observed": _sha256_file(
                Path(context["route_decision_path"])
            ),
        },
        "golden_sample": {
            "expected": sample_record["sha256"],
            "observed": sample_record["sha256"],
        },
        "xdevice_driver": {
            "expected": driver_record["sha256"],
            "observed": driver_record["sha256"],
        },
        "repository_identity": {
            "expected": UNKNOWN_REVISION,
            "observed": UNKNOWN_REVISION,
        },
    }
    attachments = [
        {
            "role": "dump_layout",
            "path": DUMP_LAYOUT_REL,
            "sha256": _sha256_file(raw_dump_path),
            "run_id": RUN_ID,
            "device_id_masked": DEVICE_ID,
        },
        {
            "role": "capture_manifest",
            "path": CAPTURE_MANIFEST_REL,
            "sha256": _sha256_file(capture_manifest_path),
            "run_id": RUN_ID,
            "device_id_masked": DEVICE_ID,
        },
    ]
    return {
        "case_id": CASE_ID,
        "contract_id": CONTRACT_ID,
        "vector_id": VECTOR_ID,
        "side": "native",
        "level": "L3",
        "attempt": attempt,
        "source_revision": UNKNOWN_REVISION,
        "environment_fingerprint": ENVIRONMENT_FINGERPRINT,
        "expected": UI_EXPECTED_BUNDLE,
        "observed": UI_EXPECTED_BUNDLE,
        "argv": list(XDEVICE_ARGV),
        "cwd": str(run_root),
        "exit_code": 0,
        "started_at": RUN_STARTED_AT,
        "finished_at": RUN_FINISHED_AT,
        "stdout_path": STDOUT_REL,
        "stderr_path": STDERR_REL,
        "task_log_path": TASK_LOG_REL,
        "xml_path": REPORT_REL,
        "report_root": REPORT_ROOT_REL,
        "dump_layout_path": DUMP_LAYOUT_REL,
        "capture_manifest_path": CAPTURE_MANIFEST_REL,
        "evidence_paths": [
            STDOUT_REL,
            STDERR_REL,
            TASK_LOG_REL,
            REPORT_REL,
            STAGE_MANIFEST_REL,
            BUILD_RECEIPT_REL,
            BUILD_MANIFEST_REL,
            HAP_MANIFEST_REL,
            DUMP_LAYOUT_REL,
            CAPTURE_MANIFEST_REL,
        ],
        "adapter_classification": {
            "kind": "hypium_ui_passed",
            "failure_class": None,
            "reason_code": None,
        },
        "execution_context": context,
        "execution_evidence": {
            "run_id": RUN_ID,
            "execution_kind": "hypium_ui_automation",
            "completed": True,
            "async_state": "completed",
            "case_node": CASE_NODE,
            "case_filter": f"class:{CASE_NODE}",
            "bundle_name": BUNDLE_NAME,
            "module_name": MODULE_NAME,
            "hypium_version": HYPIUM_VERSION,
            "test_ability": TEST_ABILITY,
            "test_runner": TEST_RUNNER,
            "runner": RUNNER,
            "driver_type": DRIVER_TYPE,
            "product_name": PRODUCT_NAME,
            "device_id_masked": DEVICE_ID,
            "hdc_transport": "authorized",
            "route": _route(_case()),
            "source_revision": UNKNOWN_REVISION,
            "environment_fingerprint": ENVIRONMENT_FINGERPRINT,
            "hap_artifacts": hap_records,
            "stage_manifest_path": STAGE_MANIFEST_REL,
            "stage_manifest_sha256": approved_inputs["build"][
                "stage_manifest_sha256"
            ],
            "build_receipt_path": BUILD_RECEIPT_REL,
            "build_receipt_sha256": approved_inputs["build"][
                "build_receipt_sha256"
            ],
            "output_root": approved_inputs["build"]["output_root"],
            "build_manifest_path": BUILD_MANIFEST_REL,
            "build_manifest_sha256": approved_inputs["build"][
                "manifest_sha256"
            ],
            "hap_manifest_path": HAP_MANIFEST_REL,
            "hap_manifest_sha256": approved_inputs["build"][
                "hap_manifest_sha256"
            ],
            "argv": list(XDEVICE_ARGV),
            "cwd": str(run_root),
            "report_root": REPORT_ROOT_REL,
            "xml_path": REPORT_REL,
            "stdout_path": STDOUT_REL,
            "stderr_path": STDERR_REL,
            "task_log_path": TASK_LOG_REL,
            "dump_layout_path": DUMP_LAYOUT_REL,
            "capture_manifest_path": CAPTURE_MANIFEST_REL,
            "result_backend": {
                "kind": "xdevice_result_xml",
                "report_root": REPORT_ROOT_REL,
                "report_path": REPORT_REL,
                "available": True,
                "naive_timestamp_offset": "Z",
            },
            "artifact_bindings": artifact_bindings,
        },
        "ui_evidence": {
            "capture_manifest_path": CAPTURE_MANIFEST_REL,
            "dump_layout_path": DUMP_LAYOUT_REL,
        },
        "source_bindings": source_bindings,
        "attachments": attachments,
    }


def _bind_naive_offset(
    raw: dict[str, Any],
    *,
    naive_timestamp_offset: str = "+08:00",
    timestamp_style: str = "space",
) -> dict[str, Any]:
    assert timestamp_style in {"space", "T"}
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    approved = context["case"]["test_data"]["approved_inputs"]
    approved["run"]["result_backend"][
        "naive_timestamp_offset"
    ] = naive_timestamp_offset
    raw["execution_evidence"]["result_backend"][
        "naive_timestamp_offset"
    ] = naive_timestamp_offset
    separator = " " if timestamp_style == "space" else "T"
    xml = _xdevice_xml(
        starttime=f"2026-11-24{separator}18:00:01",
        endtime=f"2026-11-24{separator}18:00:09",
        timestamp=f"2026-11-24T18:00:01.000",
        suite_timestamp="2026-11-24T18:00:01.100",
        case_timestamp="2026-11-24T18:00:02.000",
    )
    xml_path = _write(run_root / REPORT_REL, xml)
    _artifact_binding(raw, "result_xml")["sha256"] = _sha256_file(xml_path)
    task_timestamp = f"2026-11-24{separator}18:00:08.000"
    task_log = _write(
        run_root / TASK_LOG_REL,
        f"[xdevice] selected ActsUiTest\n"
        f"[{task_timestamp}] [ShellKit] uitest dumpLayout\n"
        f"[{task_timestamp}] "
        + json.dumps(
            _dump_layout_payload(),
            ensure_ascii=True,
            separators=(",", ":"),
        )
        + "\n",
    )
    capture_path = run_root / CAPTURE_MANIFEST_REL
    capture = json.loads(capture_path.read_text(encoding="utf-8"))
    capture["task_log_sha256"] = _sha256_file(task_log)
    capture["captured_at"] = "2026-11-24T10:00:08Z"
    capture["naive_timestamp_offset"] = naive_timestamp_offset
    _json(capture_path, capture)
    _artifact_binding(raw, "task_log")["sha256"] = _sha256_file(task_log)
    _artifact_binding(raw, "capture_manifest")["sha256"] = _sha256_file(
        capture_path
    )
    for attachment in raw["attachments"]:
        if attachment["role"] == "capture_manifest":
            attachment["sha256"] = _sha256_file(capture_path)
    return raw


def _resynchronize_build_artifact_hashes(
    raw: dict[str, Any],
) -> dict[str, Any]:
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    approved = context["case"]["test_data"]["approved_inputs"]
    build = approved["build"]
    run = approved["run"]
    execution = raw["execution_evidence"]
    stage_path = run_root / STAGE_MANIFEST_REL
    hap_manifest_path = run_root / HAP_MANIFEST_REL
    receipt_path = run_root / BUILD_RECEIPT_REL
    build_manifest_path = run_root / BUILD_MANIFEST_REL

    stage_hash = _sha256_file(stage_path)
    hap_manifest_hash = _sha256_file(hap_manifest_path)
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["stage_manifest_path"] = STAGE_MANIFEST_REL
    receipt["stage_manifest_sha256"] = stage_hash
    receipt["hap_manifest_path"] = HAP_MANIFEST_REL
    receipt["hap_manifest_sha256"] = hap_manifest_hash
    _json(receipt_path, receipt)
    receipt_hash = _sha256_file(receipt_path)

    build_manifest = json.loads(
        build_manifest_path.read_text(encoding="utf-8")
    )
    build_manifest["stage_manifest_path"] = STAGE_MANIFEST_REL
    build_manifest["stage_manifest_sha256"] = stage_hash
    build_manifest["hap_manifest_path"] = HAP_MANIFEST_REL
    build_manifest["hap_manifest_sha256"] = hap_manifest_hash
    build_manifest["build_receipt_path"] = BUILD_RECEIPT_REL
    build_manifest["build_receipt_sha256"] = receipt_hash
    _json(build_manifest_path, build_manifest)
    build_manifest_hash = _sha256_file(build_manifest_path)

    build["stage_manifest_path"] = STAGE_MANIFEST_REL
    build["stage_manifest_sha256"] = stage_hash
    build["hap_manifest_path"] = HAP_MANIFEST_REL
    build["hap_manifest_sha256"] = hap_manifest_hash
    build["build_receipt_path"] = BUILD_RECEIPT_REL
    build["build_receipt_sha256"] = receipt_hash
    build["manifest_sha256"] = build_manifest_hash
    run["stage_manifest_path"] = STAGE_MANIFEST_REL
    run["stage_manifest_sha256"] = stage_hash
    run["hap_manifest_path"] = HAP_MANIFEST_REL
    run["hap_manifest_sha256"] = hap_manifest_hash
    run["build_receipt_path"] = BUILD_RECEIPT_REL
    run["build_receipt_sha256"] = receipt_hash
    run["build_manifest_sha256"] = build_manifest_hash
    execution["stage_manifest_path"] = STAGE_MANIFEST_REL
    execution["stage_manifest_sha256"] = stage_hash
    execution["hap_manifest_path"] = HAP_MANIFEST_REL
    execution["hap_manifest_sha256"] = hap_manifest_hash
    execution["build_receipt_path"] = BUILD_RECEIPT_REL
    execution["build_receipt_sha256"] = receipt_hash
    execution["build_manifest_sha256"] = build_manifest_hash
    for role, digest in {
        "stage_manifest": stage_hash,
        "build_receipt": receipt_hash,
        "build_manifest": build_manifest_hash,
        "hap_manifest": hap_manifest_hash,
    }.items():
        _artifact_binding(raw, role)["sha256"] = digest
    return raw


def _bind_hap_records(
    raw: dict[str, Any],
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    approved = context["case"]["test_data"]["approved_inputs"]
    raw["execution_evidence"]["hap_artifacts"] = copy.deepcopy(records)
    approved["build"]["hap_artifacts"] = copy.deepcopy(records)
    approved["run"]["hap_artifacts"] = copy.deepcopy(records)
    for relative_path in (HAP_MANIFEST_REL, BUILD_MANIFEST_REL):
        path = run_root / relative_path
        value = json.loads(path.read_text(encoding="utf-8"))
        value["hap_artifacts"] = copy.deepcopy(records)
        _json(path, value)
    return _resynchronize_build_artifact_hashes(raw)


def _bind_real_git_identity(raw: dict[str, Any]) -> dict[str, Any]:
    context = raw["execution_context"]
    root = _context_repository_root(context)
    subprocess.run(
        ["git", "init", "--quiet"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "C13 Test"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "c13-test@example.invalid"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "add", "."],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--quiet", "--no-gpg-sign", "-m", "fixture"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain=v1"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    branch = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    status_digest = _sha256_text(status)
    repository = context["repository"]
    identity = {
        "git_head": head,
        "branch": branch,
        "dirty": bool(status),
        "status_digest": status_digest,
        "git_available": True,
        "git_stable": True,
    }
    repository.update(identity)
    repository_section = repository.get("repository")
    assert isinstance(repository_section, dict)
    repository_section.update(identity)
    context["current_repository_head"] = head
    context["current_repository_status_digest"] = status_digest
    raw["source_revision"] = head
    raw["source_bindings"]["repository_identity"] = {
        "expected": head,
        "observed": head,
    }
    raw["execution_evidence"]["source_revision"] = head
    probe_path = Path(context["probe_path"])
    _json(probe_path, repository)
    probe_sha256 = _sha256_file(probe_path)
    context["route_decision"]["source_probe_sha256"] = probe_sha256
    route_path = Path(context["route_decision_path"])
    _json(route_path, context["route_decision"])
    route_sha256 = _sha256_file(route_path)
    raw["source_bindings"]["probe"] = {
        "expected": probe_sha256,
        "observed": probe_sha256,
    }
    raw["source_bindings"]["route"] = {
        "expected": route_sha256,
        "observed": route_sha256,
    }
    return raw


def _artifact_binding(
    raw: Mapping[str, Any],
    role: str,
) -> dict[str, Any]:
    bindings = raw["execution_evidence"]["artifact_bindings"]
    return next(item for item in bindings if item["role"] == role)


def _replace_result_xml(
    raw: dict[str, Any],
    content: str,
) -> Path:
    run_root = Path(raw["execution_context"]["run_root"])
    path = _write(run_root / REPORT_REL, content)
    _artifact_binding(raw, "result_xml")["sha256"] = _sha256_file(path)
    return path


def _normalize_with_unlimited_int_digits(
    tmp_path: Path,
    raw: Mapping[str, Any],
) -> dict[str, Any]:
    raw_path = _json(tmp_path / "unlimited-int-normalize-input.json", raw)
    environment = os.environ.copy()
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        str(ROOT)
        if not existing
        else str(ROOT) + os.pathsep + existing
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "int_max_str_digits=0",
            "-c",
            UNLIMITED_INT_NORMALIZE_SCRIPT,
            str(raw_path),
        ],
        cwd=ROOT,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, (
        completed.returncode,
        completed.stdout,
        completed.stderr,
    )
    value = json.loads(completed.stdout)
    assert value["digit_limit"] == 0, completed.stdout
    return value


def _write_oversized_json_integer(
    path: Path,
    value: Mapping[str, Any],
    key: str,
) -> Path:
    payload = copy.deepcopy(dict(value))
    payload[key] = OVERSIZED_INTEGER_MARKER
    content = (
        json.dumps(
            payload,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    marker_literal = json.dumps(OVERSIZED_INTEGER_MARKER)
    assert content.count(marker_literal) == 1
    return _write(
        path,
        content.replace(marker_literal, "9" * 5000),
    )


def _normalize_without_exception(
    hypium_adapter: Any,
    raw: Mapping[str, Any],
) -> dict[str, Any]:
    try:
        return _assert_result(hypium_adapter.normalize_result(raw))
    except Exception as exc:
        pytest.fail(
            "normalize_result raised instead of returning a result: "
            f"{type(exc).__name__}: {exc}",
            pytrace=False,
        )


def _nested_mapping(
    value: dict[str, Any],
    path: str,
    *,
    create: bool = False,
) -> dict[str, Any]:
    current = value
    parts = path.split(".")
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            if not create:
                raise AssertionError(f"missing mapping path: {path}")
            child = {}
            current[part] = child
        current = child
    return current


def _set_path(value: dict[str, Any], path: str, replacement: Any) -> None:
    parent = _nested_mapping(value, path, create=True)
    parent[path.rsplit(".", 1)[-1]] = replacement


def _assert_not_passed(result: Mapping[str, Any]) -> None:
    assert result["verdict"] != "passed", result
    assert result["failure_class"] is None, result
    assert isinstance(result["reason_code"], str) and result["reason_code"]


def _contains_artifact(
    artifacts: list[str],
    base: Path,
    relative_path: str,
) -> bool:
    expected = (base / relative_path).resolve()
    for value in artifacts:
        candidate = Path(value)
        if candidate == Path(relative_path):
            return True
        resolved = (
            candidate.resolve()
            if candidate.is_absolute()
            else (base / candidate).resolve()
        )
        if resolved == expected:
            return True
    return False


def _evidence_steps(
    plan: list[dict[str, Any]],
    command: str,
) -> list[dict[str, Any]]:
    return [
        step
        for step in plan
        if EVIDENCE_MODULE in step["argv"]
        and command in step["argv"]
    ]


def _evidence_step(
    plan: list[dict[str, Any]],
    command: str,
) -> dict[str, Any]:
    matches = _evidence_steps(plan, command)
    assert len(matches) == 1, plan
    return matches[0]


def _argv_option(argv: list[str], option: str) -> str:
    assert argv.count(option) == 1, argv
    index = argv.index(option)
    assert index + 1 < len(argv), argv
    return argv[index + 1]


def test_adapter_exports_exact_six_method_stateless_protocol(
    hypium_adapter: Any,
) -> None:
    class_type = type(hypium_adapter)
    expected = {
        "match": ("case", "repository"),
        "probe": ("repository",),
        "required_inputs": ("case",),
        "implementation_rules": (),
        "verification_plan": ("case",),
        "normalize_result": ("raw",),
    }
    for method_name, names in expected.items():
        method = getattr(class_type, method_name, None)
        assert callable(method), method_name
        parameters = list(inspect.signature(method).parameters.values())
        assert tuple(parameter.name for parameter in parameters) == names
        assert all(
            parameter.default is inspect.Parameter.empty
            for parameter in parameters
        )
    public_methods = {
        name
        for name in dir(class_type)
        if not name.startswith("_")
        and callable(getattr(class_type, name))
    }
    assert public_methods == set(expected)
    assert getattr(class_type, "__slots__", None) == ()
    with pytest.raises(AttributeError):
        hypium_adapter.unexpected_state = True


def test_verification_plan_uses_the_c09_c12_execution_context_envelope(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    method = type(hypium_adapter).verification_plan
    parameters = list(inspect.signature(method).parameters.values())
    assert tuple(parameter.name for parameter in parameters) == ("case",)
    assert parameters[0].default is inspect.Parameter.empty
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )
    assert hypium_adapter.verification_plan(context)
    assert hypium_adapter.verification_plan(context["case"]) == []


def test_match_accepts_exact_hypium_ui_coordinates(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path)
    capability = _capability(root)
    repository = _repository(root, capability)
    match = _assert_match(hypium_adapter.match(_case(), repository))
    assert match["matched"] is True, match
    assert match["confidence"] > 0
    assert "hypium_discovery_ready" in match["reason_codes"]
    assert {
        "capabilities",
        "golden_samples",
        "execution_entries",
        "runtime_evidence",
        "device_evidence",
    } <= set(match["required_probe_sections"])
    assert match["evidence_refs"] == [
        item["evidence_id"] for item in capability["evidence_refs"]
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("test_surface", "js_api"),
        ("execution_target", "host"),
        ("runtime", "embedded_linux"),
        ("framework_hint", "uitest"),
    ],
)
def test_match_rejects_non_hypium_ui_routes(
    hypium_adapter: Any,
    tmp_path: Path,
    field: str,
    value: str,
) -> None:
    root = _workspace(tmp_path)
    repository = _repository(root, _capability(root))
    case = _case()
    case["routing"][field] = value
    match = _assert_match(hypium_adapter.match(case, repository))
    assert match["matched"] is False
    assert match["reason_codes"]


def test_match_rejects_wrong_case_module_bundle_and_runner(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path)
    repository = _repository(root, _capability(root))
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda case: case["test_data"].update(node_id="wrong#case"),
        lambda case: case["test_data"].update(source_file="missing.ets"),
        lambda case: case["test_data"].update(bundle_name="wrong.bundle"),
        lambda case: case["test_data"].update(module_name="wrong_module"),
        lambda case: case["test_data"].update(hypium_version="9.9.9"),
        lambda case: case["test_data"].update(test_runner="WrongRunner"),
        lambda case: case["test_data"].update(
            xdevice_driver_type="WrongDriver"
        ),
    ]
    loopholes: list[int] = []
    for index, mutate in enumerate(mutations):
        case = _case()
        case["test_data"]["source_file"] = SOURCE_REL
        mutate(case)
        if hypium_adapter.match(case, repository)["matched"] is True:
            loopholes.append(index)
    assert loopholes == []


def test_probe_returns_unique_hypium_capability_as_deep_copy(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path)
    capability = _capability(root)
    repository = _repository(root, capability)
    before = copy.deepcopy(repository)
    first = hypium_adapter.probe(repository)
    assert first == capability
    first["golden_samples"][0]["node_id"] = "mutated"
    first["execution_entries"][0]["argv"].append("--mutated")
    second = hypium_adapter.probe(repository)
    assert second == capability
    assert repository == before


def test_probe_rejects_missing_duplicate_and_wrong_capabilities(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path)
    capability = _capability(root)
    repository = _repository(root, capability)
    missing = copy.deepcopy(repository)
    missing["capabilities"] = []
    duplicate = copy.deepcopy(repository)
    duplicate["capabilities"].append(copy.deepcopy(capability))
    wrong = copy.deepcopy(repository)
    wrong["capabilities"][0]["adapter_id"] = "uitest"
    assert hypium_adapter.probe(missing) == {}
    assert hypium_adapter.probe(duplicate) == {}
    assert hypium_adapter.probe(wrong) == {}


def test_discovery_is_ready_while_build_and_run_remain_not_verified(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path)
    capability = hypium_adapter.probe(
        _repository(root, _capability(root))
    )
    assert capability["support_status"] == "ready"
    assert capability["readiness"]["discovery"] == {
        "status": "ready",
        "reason_codes": [],
    }
    assert capability["readiness"]["build"]["status"] == "not_ready"
    assert capability["readiness"]["run"]["status"] == "not_ready"
    assert capability["missing"] == []
    assert all(
        item["availability"] == "not_verified"
        for section in ("runtime_evidence", "device_evidence")
        for item in capability[section]
    )
    assert capability["golden_samples"][0]["node_id"] == CASE_NODE
    assert capability["golden_samples"][0]["describe"] == DESCRIBE
    assert capability["golden_samples"][0]["it"] == IT


def test_required_inputs_are_six_exact_typed_blocking_codes(
    hypium_adapter: Any,
) -> None:
    required = hypium_adapter.required_inputs(_case())
    assert isinstance(required, list)
    assert {item["code"] for item in required} == set(REQUIRED_INPUT_CODES)
    assert len(required) == len(REQUIRED_INPUT_CODES)
    for item in required:
        assert _required_keys(RequiredInput) <= set(item)
        assert item["blocking"] is True
        assert item["field"].startswith("/")
        assert isinstance(item["message"], str) and item["message"]


def test_implementation_rules_do_not_generate_c14_or_device_actions(
    hypium_adapter: Any,
) -> None:
    rules = hypium_adapter.implementation_rules()
    assert isinstance(rules, dict)
    assert _required_keys(ImplementationRules) <= set(rules)
    assert rules["schema_version"] == "1.0"
    assert rules["adapter_id"] == "hypium_ui"
    assert rules["required_capabilities"]
    assert rules["max_files_per_case"] > 0
    forbidden = " ".join(rules["forbidden_actions"]).casefold()
    for token in ("build", "hdc", "device", "ui"):
        assert token in forbidden
    generated = " ".join(
        rules["template_ids"] + rules["fixture_ids"]
    ).casefold()
    assert "c14" not in generated
    assert "pencil" not in generated
    assert "lvgl" not in generated


@pytest.mark.parametrize(
    "missing_gate",
    [
        "product_sdk",
        "signing_permission",
        "build",
        "build_entry",
        "sdk_fingerprint",
        "output_root",
        "source_tree_sha256",
        "log_path",
        "manifest_path",
    ],
)
def test_plan_emits_nothing_without_all_approved_build_inputs(
    hypium_adapter: Any,
    tmp_path: Path,
    missing_gate: str,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=False,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    if missing_gate == "product_sdk":
        approved.pop("product_sdk", None)
    elif missing_gate == "signing_permission":
        approved.pop("signing_permission", None)
    elif missing_gate == "build":
        approved.pop("build", None)
    elif missing_gate == "build_entry":
        approved["build"].pop("build_entry", None)
    elif missing_gate == "sdk_fingerprint":
        approved["product_sdk"].pop("sdk_fingerprint", None)
    elif missing_gate == "output_root":
        approved["build"].pop("output_root", None)
    elif missing_gate == "source_tree_sha256":
        approved["build"].pop("source_tree_sha256", None)
    elif missing_gate == "log_path":
        approved["build"].pop("log_path", None)
    elif missing_gate == "manifest_path":
        approved["build"].pop("manifest_path", None)
    assert hypium_adapter.verification_plan(context) == []


def test_approved_build_plan_is_data_only_l1_l2_without_l3(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=False,
    )
    before = copy.deepcopy(context)
    plan = hypium_adapter.verification_plan(context)
    assert context == before
    checked = [_assert_step(step) for step in plan]
    assert [step["level"] for step in checked] == ["L1", "L2", "L2"]
    assert not any(step["level"] == "L3" for step in checked)
    build = context["case"]["test_data"]["approved_inputs"]["build"]
    stage_step = _evidence_step(checked, "stage")
    build_step = _evidence_step(checked, "build")
    assert checked.index(stage_step) < checked.index(build_step)
    assert _evidence_steps(checked, "build-manifest") == []
    assert str(Path(build["source_root"]).resolve()) in stage_step["argv"]
    assert str(Path(context["run_root"]).resolve()) in stage_step["argv"]
    build_run_id = _argv_option(build_step["argv"], "--run-id")
    assert BUILD_RUN_ID_RE.fullmatch(build_run_id), build_run_id
    replayed = [
        _assert_step(step)
        for step in hypium_adapter.verification_plan(context)
    ]
    replayed_build = _evidence_step(replayed, "build")
    assert _argv_option(replayed_build["argv"], "--run-id") == build_run_id
    for expected in (PRODUCT_NAME, BUILD_TARGET):
        assert expected in build_step["argv"]
    run_root = Path(context["run_root"])
    assert _contains_artifact(
        build_step["artifacts"],
        run_root,
        BUILD_LOG_REL,
    )
    assert _contains_artifact(
        build_step["artifacts"],
        run_root,
        BUILD_MANIFEST_REL,
    )
    assert _contains_artifact(
        build_step["artifacts"],
        run_root,
        BUILD_RECEIPT_REL,
    )
    assert all(
        "\n" not in value and "\r" not in value
        for value in build_step["argv"]
    )


def test_stage_plan_forwards_the_approved_source_tree_digest(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=False,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    tree_digest, file_count = _canonical_tree_digest(
        Path(approved["build"]["source_root"])
    )
    approved["build"]["source_tree_sha256"] = tree_digest
    approved["build"]["source_file_count"] = file_count
    plan = [
        _assert_step(step)
        for step in hypium_adapter.verification_plan(context)
    ]
    stage = _evidence_step(plan, "stage")
    assert (
        _argv_option(stage["argv"], "--expected-tree-sha256")
        == tree_digest
    )
    build = _evidence_step(plan, "build")
    assert f"source_tree_sha256={tree_digest}" in build["preconditions"]


def test_l2_plan_runs_the_logging_build_executor_not_a_bare_script(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=False,
    )
    plan = [
        _assert_step(step)
        for step in hypium_adapter.verification_plan(context)
    ]
    build = _evidence_step(plan, "build")
    assert build["level"] == "L2"
    assert not any(
        step["argv"][0] == BUILD_ENTRY
        for step in plan
        if step["level"] == "L2"
    ), plan
    run_root = Path(context["run_root"])
    build_run_id = _argv_option(build["argv"], "--run-id")
    assert BUILD_RUN_ID_RE.fullmatch(build_run_id), build_run_id
    replayed = [
        _assert_step(step)
        for step in hypium_adapter.verification_plan(context)
    ]
    replayed_build = _evidence_step(replayed, "build")
    assert _argv_option(replayed_build["argv"], "--run-id") == build_run_id
    for argument in (
        str(run_root.resolve()),
        PRODUCT_NAME,
        BUILD_TARGET,
    ):
        assert argument in build["argv"]
    for artifact in (
        BUILD_LOG_REL,
        STAGE_MANIFEST_REL,
        BUILD_RECEIPT_REL,
        BUILD_MANIFEST_REL,
        HAP_MANIFEST_REL,
    ):
        assert _contains_artifact(
            build["artifacts"],
            run_root,
            artifact,
        )


def test_l2_plan_forwards_the_build_timeout_to_the_executor(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    plan = [
        _assert_step(step)
        for step in hypium_adapter.verification_plan(context)
    ]
    build = _evidence_step(plan, "build")
    assert build["timeout_seconds"] == 3600
    assert _argv_option(build["argv"], "--timeout-seconds") == "3600"
    approved = context["case"]["test_data"]["approved_inputs"]["build"]
    assert approved["timeout_seconds"] == APPROVED_BUILD_TIMEOUT_SECONDS


@pytest.mark.parametrize(
    "timeout_seconds",
    [None, 60, 0.2, 3601, "3600", True],
)
def test_plan_requires_the_approved_build_timeout_to_be_exactly_3600(
    hypium_adapter: Any,
    tmp_path: Path,
    timeout_seconds: object,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    approved = context["case"]["test_data"]["approved_inputs"]["build"]
    if timeout_seconds is None:
        approved.pop("timeout_seconds", None)
    else:
        approved["timeout_seconds"] = timeout_seconds
    plan = hypium_adapter.verification_plan(context)
    assert not any(step["level"] == "L2" for step in plan), plan


@pytest.mark.parametrize("timeout_seconds", [60, 0.2, 3601])
def test_result_requires_receipt_timeout_to_match_approved_build_timeout(
    hypium_adapter: Any,
    tmp_path: Path,
    timeout_seconds: float | int,
) -> None:
    raw = _raw_result(tmp_path)
    receipt_path = (
        Path(raw["execution_context"]["run_root"]) / BUILD_RECEIPT_REL
    )
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["timeout_seconds"] = timeout_seconds
    _json(receipt_path, receipt)
    _resynchronize_build_artifact_hashes(raw)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize("timeout_seconds", [60, 0.2, 3601])
def test_result_requires_manifest_timeout_to_match_approved_build_timeout(
    hypium_adapter: Any,
    tmp_path: Path,
    timeout_seconds: float | int,
) -> None:
    raw = _raw_result(tmp_path)
    manifest_path = (
        Path(raw["execution_context"]["run_root"]) / BUILD_MANIFEST_REL
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["timeout_seconds"] = timeout_seconds
    _json(manifest_path, manifest)
    _resynchronize_build_artifact_hashes(raw)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


def test_successful_l3_chain_binds_the_approved_3600_second_timeout(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    approved = context["case"]["test_data"]["approved_inputs"]
    receipt = json.loads(
        (run_root / BUILD_RECEIPT_REL).read_text(encoding="utf-8")
    )
    manifest = json.loads(
        (run_root / BUILD_MANIFEST_REL).read_text(encoding="utf-8")
    )
    assert approved["build"]["timeout_seconds"] == (
        APPROVED_BUILD_TIMEOUT_SECONDS
    )
    assert receipt["timeout_seconds"] == APPROVED_BUILD_TIMEOUT_SECONDS
    assert manifest.get("timeout_seconds") == (
        APPROVED_BUILD_TIMEOUT_SECONDS
    )
    result = _assert_result(hypium_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result


def test_l2_uses_the_reference_build_script_bytes_in_an_isolated_root(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    build = context["case"]["test_data"]["approved_inputs"]["build"]
    build_script = Path(build["build_root"]) / BUILD_ENTRY.removeprefix("./")
    assert Path(build["source_root"]).resolve() == Path(
        build["build_root"]
    ).resolve()
    assert _sha256_file(build_script) == _sha256_file(
        REFERENCE_ROOT / "build.sh"
    )
    assert Path(build["build_root"]).resolve() != ROOT.resolve()
    assert Path(build["build_root"]).resolve() != REFERENCE_ROOT.resolve()
    for relative_path in REQUIRED_SOURCE_ROOT_PATHS:
        assert (Path(build["build_root"]) / relative_path).is_file()
    assert not (Path(build["build_root"]) / "prebuilts").exists()
    assert Path(build["output_root"]).resolve() == (
        Path(context["run_root"])
        / STAGED_SOURCE_REL
        / "out"
        / PRODUCT_NAME
        / "packages"
        / "phone"
    ).resolve()
    assert not Path(build["output_root"]).exists()
    plan = hypium_adapter.verification_plan(context)
    checked = [_assert_step(step) for step in plan]
    assert [item["level"] for item in checked] == ["L1", "L2", "L2"]
    assert _evidence_step(checked, "stage")["level"] == "L2"
    assert _evidence_step(checked, "build")["level"] == "L2"
    assert _evidence_steps(checked, "build-manifest") == []


@pytest.mark.parametrize("relative_path", REQUIRED_SOURCE_ROOT_PATHS)
def test_l2_rejects_a_source_root_missing_required_structure(
    hypium_adapter: Any,
    tmp_path: Path,
    relative_path: str,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    build_root = Path(
        context["case"]["test_data"]["approved_inputs"]["build"]["build_root"]
    )
    (build_root / relative_path).unlink()
    plan = [_assert_step(step) for step in hypium_adapter.verification_plan(context)]
    assert _evidence_steps(plan, "build") == []
    assert not any(
        step["argv"]
        == [
            BUILD_ENTRY,
            "--product-name",
            PRODUCT_NAME,
            "--build-target",
            BUILD_TARGET,
        ]
        for step in plan
    ), plan


def test_l2_rejects_a_self_made_build_script_with_real_looking_markers(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    build_root = Path(
        context["case"]["test_data"]["approved_inputs"]["build"]["build_root"]
    )
    _write(
        build_root / "build.sh",
        "#!/bin/sh\n"
        "SOURCE_ROOT_DIR=.\n"
        "python build/hb/main.py \"$@\"\n",
    )
    plan = hypium_adapter.verification_plan(context)
    checked = [_assert_step(step) for step in plan]
    assert _evidence_steps(checked, "build") == []
    assert not any(step["level"] == "L2" for step in plan), plan


@pytest.mark.parametrize(
    "entry",
    [
        ["python", "build.sh"],
        ["bash", "./build.sh"],
        ["./custom-wrapper", "--product-name", PRODUCT_NAME],
        ["./build.sh", "--output-root", "elsewhere"],
        ["./build.sh", "--sdk-fingerprint", SDK_FINGERPRINT],
    ],
)
def test_l2_rejects_arbitrary_or_forged_build_entries(
    hypium_adapter: Any,
    tmp_path: Path,
    entry: list[str],
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    approved = context["case"]["test_data"]["approved_inputs"]
    approved["build"]["build_entry"] = entry
    plan = hypium_adapter.verification_plan(context)
    checked = [_assert_step(step) for step in plan]
    assert _evidence_steps(checked, "build") == []
    assert not any(item["level"] == "L2" for item in plan), plan


@pytest.mark.parametrize("kind", ["parent", "absolute", "symlink"])
def test_l2_build_entry_cannot_escape_the_isolated_build_root(
    hypium_adapter: Any,
    tmp_path: Path,
    kind: str,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    approved = context["case"]["test_data"]["approved_inputs"]
    build_root = Path(approved["build"]["build_root"])
    outside = _write(
        tmp_path / "outside" / "build.sh",
        "#!/bin/sh\nexit 0\n",
    )
    if kind == "parent":
        entry = "../../outside/build.sh"
    elif kind == "absolute":
        entry = str(outside.resolve())
    else:
        link = build_root / "build-link.sh"
        link.symlink_to(outside)
        entry = "./build-link.sh"
    approved["build"]["build_entry"] = [entry]
    plan = hypium_adapter.verification_plan(context)
    checked = [_assert_step(step) for step in plan]
    assert _evidence_steps(checked, "build") == []
    assert not any(item["level"] == "L2" for item in plan), plan


@pytest.mark.parametrize("git_marker", ["directory", "file"])
def test_l2_accepts_normal_git_metadata_and_excludes_it_from_tree_identity(
    hypium_adapter: Any,
    tmp_path: Path,
    git_marker: str,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    approved = context["case"]["test_data"]["approved_inputs"]
    build_root = Path(approved["build"]["build_root"])
    if git_marker == "directory":
        _write(build_root / ".git" / "objects" / "metadata", "git-dir\n")
    else:
        _write(build_root / ".git", "gitdir: ../worktrees/c13\n")
    tree_digest, file_count = _canonical_tree_digest(build_root)
    approved["build"]["source_tree_sha256"] = tree_digest
    approved["build"]["source_file_count"] = file_count
    plan = hypium_adapter.verification_plan(context)
    checked = [_assert_step(step) for step in plan]
    assert [item["level"] for item in checked] == ["L1", "L2", "L2"]
    stage = _evidence_step(checked, "stage")
    assert _argv_option(stage["argv"], "--expected-tree-sha256") == tree_digest
    assert _evidence_step(checked, "build")["level"] == "L2"


def test_l2_rejects_a_shared_test_repository_as_build_root(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    approved = context["case"]["test_data"]["approved_inputs"]
    shared_root = _context_repository_root(context)
    for relative_path in (".gn", "build/hb/main.py", "build/scripts/tools_checker.py"):
        _write(shared_root / relative_path, f"{relative_path}\n")
    tree_digest, file_count = _canonical_tree_digest(shared_root)
    approved["build"]["source_root"] = str(shared_root.resolve())
    approved["build"]["build_root"] = str(shared_root.resolve())
    approved["build"]["source_tree_sha256"] = tree_digest
    approved["build"]["source_file_count"] = file_count
    plan = hypium_adapter.verification_plan(context)
    checked = [_assert_step(step) for step in plan]
    assert _evidence_steps(checked, "build") == []
    assert not any(item["level"] == "L2" for item in plan), plan


def test_l2_rejects_mismatched_source_and_build_roots(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    approved = context["case"]["test_data"]["approved_inputs"]
    build_root = Path(approved["build"]["build_root"])
    alternate_source = tmp_path / "alternate-source-root"
    shutil.copytree(build_root, alternate_source)
    _write(alternate_source / "vendor" / "c13" / "source-only.txt", "source\n")
    tree_digest, file_count = _canonical_tree_digest(alternate_source)
    approved["build"]["source_root"] = str(alternate_source.resolve())
    approved["build"]["source_tree_sha256"] = tree_digest
    approved["build"]["source_file_count"] = file_count
    plan = hypium_adapter.verification_plan(context)
    checked = [_assert_step(step) for step in plan]
    assert _evidence_steps(checked, "build") == []
    assert not any(item["level"] == "L2" for item in plan), plan


def test_l2_rejects_output_or_logs_outside_the_run_root(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    for field in ("output_root", "log_path", "manifest_path"):
        context = _execution_context(tmp_path / field, include_build=True)
        approved = context["case"]["test_data"]["approved_inputs"]
        approved["build"][field] = str(tmp_path / field / "outside")
        plan = hypium_adapter.verification_plan(context)
        checked = [_assert_step(step) for step in plan]
        assert _evidence_steps(checked, "build") == []
        assert not any(item["level"] == "L2" for item in plan), plan


def test_l3_plan_requires_current_device_hap_hdc_and_result_backend(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )
    plan = [
        _assert_step(step)
        for step in hypium_adapter.verification_plan(context)
    ]
    assert [step["level"] for step in plan] == [
        "L1",
        "L2",
        "L2",
        "L3",
        "L3",
    ]
    stage = _evidence_step(plan, "stage")
    build = _evidence_step(plan, "build")
    capture = _evidence_step(plan, "capture")
    assert stage["level"] == "L2"
    assert build["level"] == "L2"
    assert capture["level"] == "L3"
    assert plan.index(stage) < plan.index(build)
    assert _evidence_steps(plan, "build-manifest") == []
    xdevice_steps = [step for step in plan if step["argv"] == XDEVICE_ARGV]
    assert len(xdevice_steps) == 1, plan
    xdevice = xdevice_steps[0]
    l3_text = json.dumps([xdevice, capture], ensure_ascii=True)
    assert xdevice["cwd"] == str(Path(context["run_root"]).resolve())
    for expected in (
        CASE_NODE,
        BUNDLE_NAME,
        MODULE_NAME,
        DEVICE_SN,
        DEVICE_ID,
        HDC_TARGET,
    ):
        assert expected in l3_text
    sample = _record_by_path(context["capability"], SOURCE_REL)
    driver = _record_by_path(context["capability"], XDEVICE_DRIVER_REL)
    assert sample["sha256"] in l3_text
    assert driver["sha256"] in l3_text
    assert plan.index(xdevice) < plan.index(capture)
    for artifact in (
        REPORT_REL,
        STDOUT_REL,
        STDERR_REL,
        TASK_LOG_REL,
        BUILD_MANIFEST_REL,
        HAP_MANIFEST_REL,
        STAGE_MANIFEST_REL,
        BUILD_RECEIPT_REL,
        DUMP_LAYOUT_REL,
        CAPTURE_MANIFEST_REL,
    ):
        assert _contains_artifact(
            xdevice["artifacts"] + capture["artifacts"],
            Path(context["run_root"]),
            artifact,
        )
    assert all(
        step["on_missing"] in {"blocked", "not_run"}
        for step in (xdevice, capture)
    )
    assert "-tc" not in xdevice["argv"]
    assert "-d" not in xdevice["argv"]
    assert TASK_LOG_REL in json.dumps(plan, ensure_ascii=True)
    assert LEGACY_TASK_LOG_REL not in json.dumps(plan, ensure_ascii=True)
    assert (
        _argv_option(capture["argv"], "--naive-timestamp-offset")
        == "Z"
    )


def test_capture_plan_uses_the_approved_naive_timestamp_offset(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    approved["run"]["result_backend"][
        "naive_timestamp_offset"
    ] = "+08:00"
    plan = [
        _assert_step(step)
        for step in hypium_adapter.verification_plan(context)
    ]
    capture = _evidence_step(plan, "capture")
    assert (
        _argv_option(capture["argv"], "--naive-timestamp-offset")
        == "+08:00"
    )


@pytest.mark.parametrize(
    "field",
    [
        "run.authorized",
        "run.device.authorized",
        "run.device.sn",
        "run.device.id_masked",
        "run.hdc_transport.available",
        "run.hdc_transport.target",
        "run.result_backend.available",
        "run.result_backend.kind",
        "run.result_backend.report_root",
        "run.result_backend.report_path",
        "run.result_backend.naive_timestamp_offset",
        "run.run_id",
        "run.stdout_path",
        "run.stderr_path",
        "run.task_log_path",
        "run.build_manifest_path",
        "run.build_manifest_sha256",
        "run.hap_manifest_path",
        "run.hap_manifest_sha256",
        "run.stage_manifest_path",
        "run.stage_manifest_sha256",
        "run.build_receipt_path",
        "run.build_receipt_sha256",
        "run.output_root",
        "run.dump_layout_path",
        "run.capture_manifest_path",
    ],
)
def test_plan_rejects_missing_or_wrong_run_prerequisites(
    hypium_adapter: Any,
    tmp_path: Path,
    field: str,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    parent = _nested_mapping(approved, field)
    leaf = field.rsplit(".", 1)[-1]
    parent[leaf] = (
        False
        if leaf in {"authorized", "available"}
        else ""
    )
    plan = hypium_adapter.verification_plan(context)
    assert not any(step["level"] == "L3" for step in plan), plan


def test_l3_plan_declares_the_real_xdevice_task_log_path(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )
    plan = [
        _assert_step(step)
        for step in hypium_adapter.verification_plan(context)
    ]
    task_log_steps = [
        step
        for step in plan
        if _contains_artifact(
            step["artifacts"],
            Path(context["run_root"]),
            TASK_LOG_REL,
        )
    ]
    assert len(task_log_steps) == 1, plan
    plan_text = json.dumps(plan, ensure_ascii=True)
    assert TASK_LOG_REL in plan_text
    assert LEGACY_TASK_LOG_REL not in plan_text


def test_l3_plan_rejects_the_legacy_xdevice_task_log_path(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    approved["run"]["task_log_path"] = LEGACY_TASK_LOG_REL
    plan = hypium_adapter.verification_plan(context)
    assert not any(step["level"] == "L3" for step in plan), plan


@pytest.mark.parametrize(
    "run_id",
    [
        "../../outside",
        "/absolute",
        "\\absolute",
        "C:\\drive",
        "C:/drive",
        ".",
        "..",
        "RUN/child",
        "RUN\\child",
        "RUN child",
        "",
        "-leading",
        "_leading",
        ".leading",
        "a" * 129,
    ],
)
def test_l3_plan_rejects_unsafe_run_id_path_components_before_output(
    hypium_adapter: Any,
    tmp_path: Path,
    run_id: str,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    run = approved["run"]
    run["run_id"] = run_id
    report_root = f"reports/{run_id}"
    run["result_backend"]["report_root"] = report_root
    run["result_backend"]["report_path"] = (
        f"{report_root}/result/{MODULE_NAME}.xml"
    )
    run["task_log_path"] = f"{report_root}/log/task_log.log"
    plan = hypium_adapter.verification_plan(context)
    assert not any(step["level"] == "L3" for step in plan), plan
    run_root = Path(context["run_root"]).resolve()
    for step in plan:
        if step["level"] != "L3":
            continue
        for artifact in step["artifacts"]:
            candidate = Path(artifact)
            resolved = (
                candidate.resolve()
                if candidate.is_absolute()
                else (run_root / candidate).resolve()
            )
            assert resolved.is_relative_to(run_root), (run_id, step)


def test_plan_requires_route_and_probe_files_to_equal_in_memory_mappings(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    route_context = _execution_context(
        tmp_path / "route",
        include_build=True,
    )
    route_payload = copy.deepcopy(route_context["route_decision"])
    route_payload["validation_mode"] = "conflicting-on-disk-value"
    _json(Path(route_context["route_decision_path"]), route_payload)
    assert not any(
        item["level"] == "L2"
        for item in hypium_adapter.verification_plan(route_context)
    )

    probe_context = _execution_context(
        tmp_path / "probe",
        include_build=True,
    )
    probe_path = Path(probe_context["probe_path"])
    probe_payload = json.loads(probe_path.read_text(encoding="utf-8"))
    probe_payload["generated_at"] = "2026-11-24T00:00:01Z"
    _json(probe_path, probe_payload)
    probe_context["route_decision"]["source_probe_sha256"] = _sha256_file(
        probe_path
    )
    _json(
        Path(probe_context["route_decision_path"]),
        probe_context["route_decision"],
    )
    assert not any(
        item["level"] == "L2"
        for item in hypium_adapter.verification_plan(probe_context)
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "route-schema",
        "route-adapter",
        "probe-schema",
        "probe-adapter-registry",
        "probe-adapter-version",
    ],
)
def test_plan_rejects_invalid_route_or_probe_file_schema_crosslinks(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    context = _execution_context(tmp_path, include_build=True)
    route_payload = copy.deepcopy(context["route_decision"])
    probe_payload = copy.deepcopy(context["repository"])
    if mutation == "route-schema":
        route_payload["schema_version"] = "2.0"
    elif mutation == "route-adapter":
        route_payload["cases"][0]["adapter_id"] = "uitest"
    elif mutation == "probe-schema":
        probe_payload["schema_version"] = "2.0"
    elif mutation == "probe-adapter-registry":
        probe_payload["adapter_registry_version"] = "9.9"
    else:
        probe_payload["adapter_versions"][0]["adapter_version"] = "9.9"
    if mutation.startswith("route"):
        _json(Path(context["route_decision_path"]), route_payload)
    else:
        probe_path = Path(context["probe_path"])
        _json(probe_path, probe_payload)
        context["route_decision"]["source_probe_sha256"] = _sha256_file(
            probe_path
        )
        _json(
            Path(context["route_decision_path"]),
            context["route_decision"],
        )
    plan = hypium_adapter.verification_plan(context)
    assert not any(item["level"] == "L2" for item in plan), plan


def test_plan_rejects_stale_discovery_case_and_route_sources(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    mutations: list[Callable[[dict[str, Any]], None]] = [
        lambda context: context["capability"]["golden_samples"][0].update(
            sha256="0" * 64
        ),
        lambda context: context["capability"]["golden_samples"][0].update(
            node_id="wrong#case"
        ),
        lambda context: context["capability"]["execution_entries"][0].update(
            relative_path="missing/Test.json"
        ),
        lambda context: context["case"]["test_data"].update(
            node_id="wrong#case"
        ),
        lambda context: context["route"].update(adapter_id="uitest"),
        lambda context: context["route"].update(runtime="embedded_linux"),
        lambda context: context["route"].update(runner="uitest_runner"),
        lambda context: context["repository"].update(
            source_design_sha256="0" * 64
        ),
        lambda context: context["route_decision"].update(
            source_probe_sha256="0" * 64
        ),
    ]
    loopholes: list[int] = []
    for index, mutate in enumerate(mutations):
        context = _execution_context(
            tmp_path / str(index),
            include_build=True,
            include_run=True,
        )
        mutate(context)
        if hypium_adapter.verification_plan(context):
            loopholes.append(index)
    assert loopholes == []


def test_plan_rejects_stale_hap_bytes_and_run_ids_only_for_l3(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    haps = approved["run"]["hap_artifacts"]
    assert len(haps) == 3
    haps[0]["sha256"] = "0" * 64
    plan = hypium_adapter.verification_plan(context)
    assert [step["level"] for step in plan] == ["L1", "L2", "L2"]

    context = _execution_context(
        tmp_path / "missing",
        include_build=True,
        include_run=True,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    haps = approved["run"]["hap_artifacts"]
    (Path(context["run_root"]) / haps[1]["path"]).unlink()
    plan = hypium_adapter.verification_plan(context)
    assert [step["level"] for step in plan] == ["L1", "L2", "L2"]

    context = _execution_context(
        tmp_path / "stale-run",
        include_build=True,
        include_run=True,
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    approved["run"]["hap_artifacts"][2]["run_id"] = "RUN-STALE"
    plan = hypium_adapter.verification_plan(context)
    assert [step["level"] for step in plan] == ["L1", "L2", "L2"]


def test_plan_never_scans_executes_or_accesses_device(
    hypium_adapter: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = _execution_context(
        tmp_path,
        include_build=True,
        include_run=True,
    )

    def denied(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"planning attempted forbidden action: {args}")

    monkeypatch.setattr(subprocess, "run", denied)
    monkeypatch.setattr(subprocess, "Popen", denied)
    monkeypatch.setattr(os, "system", denied)
    monkeypatch.setattr(os, "popen", denied)
    monkeypatch.setattr(os, "scandir", denied)
    monkeypatch.setattr(os, "walk", denied)
    adapter_module = importlib.import_module(ADAPTER_MODULE)
    if hasattr(adapter_module, "probe_repository"):
        monkeypatch.setattr(adapter_module, "probe_repository", denied)
    plan = hypium_adapter.verification_plan(context)
    assert [step["level"] for step in plan] == [
        "L1",
        "L2",
        "L2",
        "L3",
        "L3",
    ]


@pytest.mark.parametrize("attempt", [1, 2, 100])
def test_positive_l3_result_passes_with_schema_and_exact_coordinates(
    hypium_adapter: Any,
    tmp_path: Path,
    attempt: int,
) -> None:
    raw = _raw_result(tmp_path, attempt=attempt)
    run_root = Path(raw["execution_context"]["run_root"])
    approved_build = raw["execution_context"]["case"]["test_data"][
        "approved_inputs"
    ]["build"]
    output_root = Path(approved_build["output_root"]).resolve(strict=True)
    staged = run_root / STAGED_SOURCE_REL
    stage_manifest_path = run_root / STAGE_MANIFEST_REL
    receipt_path = run_root / BUILD_RECEIPT_REL
    hap_manifest_path = run_root / HAP_MANIFEST_REL
    build_manifest_path = run_root / BUILD_MANIFEST_REL
    assert (run_root / "build-ran.txt").read_text(
        encoding="utf-8"
    ) == "controlled-child-process\n"
    assert not (staged / "build-ran.txt").exists()
    assert not (staged / "build-argv.txt").exists()
    staged_digest = _canonical_tree_digest(
        staged,
        exclude_top_level_out=True,
    )
    stage_manifest = json.loads(
        stage_manifest_path.read_text(encoding="utf-8")
    )
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    hap_manifest = json.loads(
        hap_manifest_path.read_text(encoding="utf-8")
    )
    build_manifest = json.loads(
        build_manifest_path.read_text(encoding="utf-8")
    )
    assert approved_build["timeout_seconds"] == (
        APPROVED_BUILD_TIMEOUT_SECONDS
    )
    assert receipt.get("timeout_seconds") == APPROVED_BUILD_TIMEOUT_SECONDS
    assert build_manifest.get("timeout_seconds") == (
        APPROVED_BUILD_TIMEOUT_SECONDS
    )
    assert stage_manifest.get("source_tree_sha256") == approved_build[
        "source_tree_sha256"
    ]
    assert stage_manifest.get("file_count") == approved_build[
        "source_file_count"
    ]
    assert staged_digest == (
        stage_manifest.get("source_tree_sha256"),
        stage_manifest.get("file_count"),
    )
    assert receipt.get("stage_manifest_path") == STAGE_MANIFEST_REL
    assert receipt.get("stage_manifest_sha256") == _sha256_file(
        stage_manifest_path
    )
    assert receipt.get("hap_manifest_path") == HAP_MANIFEST_REL
    assert receipt.get("hap_manifest_sha256") == _sha256_file(
        hap_manifest_path
    )
    assert (
        Path(receipt.get("output_root", run_root / "missing")).resolve(
            strict=False
        )
        == output_root
    )
    assert build_manifest.get("build_receipt_path") == BUILD_RECEIPT_REL
    assert build_manifest.get("build_receipt_sha256") == _sha256_file(
        receipt_path
    )
    assert (
        Path(
            build_manifest.get("output_root", run_root / "missing")
        ).resolve(strict=False)
        == output_root
    )
    assert hap_manifest["hap_artifacts"] == build_manifest["hap_artifacts"]
    for record in build_manifest["hap_artifacts"]:
        hap_path = (run_root / record["path"]).resolve(strict=True)
        assert hap_path.parent == output_root
        assert record["size_bytes"] == hap_path.stat().st_size
        assert type(record["size_bytes"]) is int
    bindings = {
        item["role"]: item
        for item in raw["execution_evidence"]["artifact_bindings"]
    }
    assert bindings["stage_manifest"]["path"] == STAGE_MANIFEST_REL
    assert bindings["build_receipt"]["path"] == BUILD_RECEIPT_REL
    assert set(raw["evidence_paths"]) >= {
        STAGE_MANIFEST_REL,
        BUILD_RECEIPT_REL,
        HAP_MANIFEST_REL,
        BUILD_MANIFEST_REL,
    }
    assert len(raw["evidence_paths"]) == len(set(raw["evidence_paths"]))
    result = _assert_result(hypium_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result
    assert result["adapter_id"] == "hypium_ui"
    assert result["route_kind"] == "single"
    assert result["case_id"] == CASE_ID
    assert result["contract_id"] == CONTRACT_ID
    assert result["vector_id"] == VECTOR_ID
    assert result["side"] == "native"
    assert result["level"] == "L3"
    assert result["attempt"] == attempt
    assert result["exit_code"] == 0
    assert result["xml_path"] == REPORT_REL
    assert result["device_id_masked"] == DEVICE_ID
    assert result["observed"] == UI_EXPECTED_BUNDLE
    attachments = result["attachments"]
    assert isinstance(attachments, list)
    roles = {item["role"] for item in attachments}
    assert {"dump_layout", "capture_manifest"} <= roles
    dump_attachment = next(
        item for item in attachments if item["role"] == "dump_layout"
    )
    assert dump_attachment == raw["attachments"][0]


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("side", "js"),
        ("side", "single"),
        ("level", "L2"),
        ("route_kind", "dual"),
        ("execution_evidence.execution_kind", "product_test_run"),
        ("execution_evidence.execution_kind", "hypium_build"),
        ("execution_evidence.runner", "uitest_runner"),
        ("execution_evidence.test_ability", "WrongAbility"),
        ("execution_evidence.test_runner", "WrongRunner"),
    ],
)
def test_result_requires_exact_l3_native_single_hypium_ui_coordinates(
    hypium_adapter: Any,
    tmp_path: Path,
    path: str,
    value: object,
) -> None:
    raw = _raw_result(tmp_path)
    _set_path(raw, path, value)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "path",
    [
        "case_id",
        "execution_context.case.id",
        "execution_context.case.test_data.node_id",
        "execution_evidence.case_node",
        "execution_evidence.case_filter",
        "execution_evidence.bundle_name",
        "execution_evidence.module_name",
        "execution_evidence.hypium_version",
    ],
)
def test_result_requires_current_case_bundle_module_and_hypium(
    hypium_adapter: Any,
    tmp_path: Path,
    path: str,
) -> None:
    raw = _raw_result(tmp_path)
    _set_path(raw, path, "WRONG-VALUE")
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "path",
    [
        "execution_evidence.device_id_masked",
        "execution_evidence.hdc_transport",
        "execution_context.case.test_data.approved_inputs.run.device.id_masked",
        "execution_context.case.test_data.approved_inputs.run.hdc_transport.target",
    ],
)
def test_result_requires_authorized_current_device_and_hdc_transport(
    hypium_adapter: Any,
    tmp_path: Path,
    path: str,
) -> None:
    raw = _raw_result(tmp_path)
    _set_path(raw, path, "WRONG-OR-UNAUTHORIZED")
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("mutation", ["missing", "hash", "run-id", "name"])
def test_result_requires_each_current_hap_byte_and_run_binding(
    hypium_adapter: Any,
    tmp_path: Path,
    index: int,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    haps = raw["execution_evidence"]["hap_artifacts"]
    if mutation == "missing":
        (
            Path(raw["execution_context"]["run_root"])
            / haps[index]["path"]
        ).unlink()
    elif mutation == "hash":
        haps[index]["sha256"] = "0" * 64
    elif mutation == "run-id":
        haps[index]["run_id"] = "RUN-STALE"
    else:
        haps[index]["name"] = "Wrong.hap"
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


def test_result_rejects_a_hap_replaced_after_the_build_receipt(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    record = raw["execution_evidence"]["hap_artifacts"][0]
    hap_path = run_root / record["path"]
    original_size = hap_path.stat().st_size
    replacement = b"x" * original_size
    hap_path.write_bytes(replacement)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize("mutation", ["missing", "replaced"])
def test_result_requires_the_current_approved_staged_build_script(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    build_script = run_root / STAGED_SOURCE_REL / "build.sh"
    if mutation == "missing":
        build_script.unlink()
    else:
        build_script.write_bytes(
            build_script.read_bytes() + b"\n# replaced after build\n"
        )
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    "mutation",
    ["changed", "added", "deleted", "nested-out-added"],
)
def test_result_rejects_staged_source_changes_after_build(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    staged = run_root / STAGED_SOURCE_REL
    if mutation == "changed":
        _write(
            staged / "build" / "scripts" / "tools_checker.py",
            "changed after the controlled build\n",
        )
    elif mutation == "added":
        _write(
            staged / "build" / "after-build.txt",
            "added after the controlled build\n",
        )
    elif mutation == "nested-out-added":
        _write(
            staged / "vendor" / "out" / "after-build.txt",
            "nested out is source, not the top-level build output\n",
        )
    else:
        (staged / "build" / "scripts" / "tools_checker.py").unlink()
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    "record_source",
    ["approved-build", "approved-run", "execution-evidence"],
)
@pytest.mark.parametrize("size_value", [True, False, 0, -1, "1", None])
def test_hap_record_validator_requires_current_non_boolean_size(
    tmp_path: Path,
    record_source: str,
    size_value: object,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    approved = context["case"]["test_data"]["approved_inputs"]
    if record_source == "approved-build":
        records = approved["build"]["hap_artifacts"]
    elif record_source == "approved-run":
        records = approved["run"]["hap_artifacts"]
    else:
        records = raw["execution_evidence"]["hap_artifacts"]
    mutated = copy.deepcopy(records)
    if size_value is None:
        mutated[0].pop("size_bytes")
    else:
        mutated[0]["size_bytes"] = size_value
    adapter_module = importlib.import_module(ADAPTER_MODULE)
    validator = getattr(adapter_module, "_hap_records_valid", None)
    assert callable(validator), "production HAP record validator is missing"
    assert validator(
        copy.deepcopy(records),
        Path(context["run_root"]),
        run_id=RUN_ID,
    )
    assert not validator(
        mutated,
        Path(context["run_root"]),
        run_id=RUN_ID,
    )


@pytest.mark.parametrize(
    ("binding", "side"),
    [
        ("design", "observed"),
        ("test_cases", "observed"),
        ("probe", "observed"),
        ("route", "observed"),
        ("golden_sample", "observed"),
        ("xdevice_driver", "observed"),
    ],
)
def test_result_requires_current_source_sample_and_driver_hash_bindings(
    hypium_adapter: Any,
    tmp_path: Path,
    binding: str,
    side: str,
) -> None:
    raw = _raw_result(tmp_path)
    raw["source_bindings"][binding][side] = "0" * 64
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "identity-mismatch",
        "fabricated-git-head",
        "missing-source-revision",
        "wrong-source-revision",
        "reference-git-available",
        "reference-git-unstable",
        "fabricated-real-git-without-availability",
    ],
)
def test_result_rejects_fabricated_or_stale_repository_identity(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    if mutation == "identity-mismatch":
        raw["source_bindings"]["repository_identity"]["observed"] = (
            "4" * 40
        )
    elif mutation == "fabricated-git-head":
        raw["source_bindings"]["repository_identity"]["observed"] = (
            "4a48bef59dcbe0c3513a0644fc82d49abeee7909"
        )
    elif mutation == "missing-source-revision":
        raw.pop("source_revision", None)
    elif mutation == "reference-git-available":
        raw["execution_context"]["repository"]["git_available"] = True
    elif mutation == "reference-git-unstable":
        raw["execution_context"]["repository"]["git_stable"] = False
    elif mutation == "fabricated-real-git-without-availability":
        fabricated = "4" * 40
        raw["source_revision"] = fabricated
        raw["source_bindings"]["repository_identity"] = {
            "expected": fabricated,
            "observed": fabricated,
        }
        raw["execution_context"]["current_repository_head"] = fabricated
        raw["execution_context"]["repository"].update(
            {
                "git_head": fabricated,
                "git_available": False,
                "git_stable": True,
            }
        )
    else:
        raw["source_revision"] = "0" * 40
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


def test_captured_xdevice_reference_has_real_success_shape() -> None:
    assert REFERENCE_XML_PATH.is_file()
    raw_xml = REFERENCE_XML_PATH.read_text(encoding="utf-8")
    assert "&lt;![CDATA[" in raw_xml
    assert "&quot;sn&quot;:&quot;local_COM12&quot;" in raw_xml
    root = ET.parse(REFERENCE_XML_PATH).getroot()
    assert root.tag == "testsuites"
    assert "skipped" not in root.attrib
    assert root.attrib["devices"].startswith("<![CDATA[")
    suites = root.findall("testsuite")
    cases = root.findall(".//testcase")
    assert len(suites) >= 1
    assert cases
    assert all(suite.attrib.get("skipped") in {None, "0"} for suite in suites)
    assert all(
        case.attrib.get("status") == "run"
        and case.attrib.get("result") == "completed"
        for case in cases
    )


def test_result_accepts_reference_shaped_escaped_cdata_devices(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    xml = _reference_shaped_xdevice_xml()
    assert "&lt;![CDATA[" in xml
    assert f"&quot;sn&quot;:&quot;{DEVICE_SN}&quot;" in xml
    _replace_result_xml(raw, xml)
    result = _normalize_without_exception(hypium_adapter, raw)
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize(
    "mutation",
    ["wrong-sn", "stale", "malformed-cdata"],
)
def test_result_rejects_reference_shaped_device_encoding_negatives(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    if mutation == "wrong-sn":
        xml = _reference_shaped_xdevice_xml(
            device_sn="WRONG-DEVICE-SN",
        )
    elif mutation == "stale":
        xml = _reference_shaped_xdevice_xml(
            starttime="2026-09-09 20:56:13",
            endtime="2026-09-09 20:58:36",
            timestamp="2026-09-09T20:58:22.016",
            suite_timestamp="2026-09-09T20:58:22.017",
            case_timestamp="2026-09-09T20:58:22.017",
        )
    else:
        xml = _reference_shaped_xdevice_xml(
            malformed_devices=True,
        )
    _replace_result_xml(raw, xml)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    ("root_skipped", "suite_skipped"),
    [(None, None), (None, 0), (0, None), (0, 0)],
)
def test_result_accepts_real_xdevice_xml_without_required_root_skipped(
    hypium_adapter: Any,
    tmp_path: Path,
    root_skipped: int | None,
    suite_skipped: int | None,
) -> None:
    raw = _raw_result(tmp_path)
    xml_path = Path(raw["execution_context"]["run_root"]) / REPORT_REL
    _write(
        xml_path,
        _xdevice_xml(
            root_skipped=root_skipped,
            suite_skipped=suite_skipped,
        ),
    )
    _artifact_binding(raw, "result_xml")["sha256"] = _sha256_file(xml_path)
    result = _assert_result(hypium_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize(
    "mutation",
    [
        "malformed",
        "extra-case",
        "summary-failure",
        "summary-error",
        "root-skip",
        "suite-skip",
        "summary-disabled",
        "root-ignored",
        "case-ignored",
        "unavailable",
        "status-not-run",
        "result-failed",
        "wrong-test-type",
        "wrong-device-metadata",
        "failure-element",
        "error-element",
        "skipped-element",
        "wrong-case",
        "inconsistent-summary",
    ],
)
def test_result_xdevice_xml_requires_exact_success_and_zero_excluded_outcomes(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    xml_path = Path(raw["execution_context"]["run_root"]) / REPORT_REL
    if mutation == "malformed":
        xml = "<not-closed>"
    elif mutation == "extra-case":
        xml = _xdevice_xml(tests=2, extra_case=True)
    elif mutation == "summary-failure":
        xml = _xdevice_xml(failures=1)
    elif mutation == "summary-error":
        xml = _xdevice_xml(errors=1)
    elif mutation == "root-skip":
        xml = _xdevice_xml(root_skipped=1)
    elif mutation == "suite-skip":
        xml = _xdevice_xml(suite_skipped=1)
    elif mutation == "summary-disabled":
        xml = _xdevice_xml(disabled=1)
    elif mutation == "root-ignored":
        xml = _xdevice_xml(ignored=1)
    elif mutation == "case-ignored":
        xml = _xdevice_xml()
        parsed = ET.fromstring(xml)
        parsed.find(".//testcase").attrib["ignored"] = "1"
        xml = ET.tostring(parsed, encoding="unicode")
    elif mutation == "unavailable":
        xml = _xdevice_xml(unavailable=1)
    elif mutation == "status-not-run":
        xml = _xdevice_xml(case_status="error")
    elif mutation == "result-failed":
        xml = _xdevice_xml(case_result="failed")
    elif mutation == "wrong-test-type":
        xml = _xdevice_xml(test_type="CppTestLite")
    elif mutation == "wrong-device-metadata":
        parsed = ET.fromstring(_xdevice_xml())
        devices = json.loads(parsed.attrib["devices"])
        devices[0]["sn"] = "WRONG-DEVICE-SN"
        parsed.attrib["devices"] = json.dumps(
            devices,
            separators=(",", ":"),
        )
        xml = ET.tostring(parsed, encoding="unicode")
    elif mutation == "failure-element":
        xml = _xdevice_xml(failure_element=True)
    elif mutation == "error-element":
        xml = _xdevice_xml(error_element=True)
    elif mutation == "skipped-element":
        xml = _xdevice_xml(skipped_element=True)
    elif mutation == "wrong-case":
        parsed = ET.fromstring(_xdevice_xml())
        parsed.find(".//testcase").attrib["name"] = "wrongCase"
        xml = ET.tostring(parsed, encoding="unicode")
    else:
        parsed = ET.fromstring(_xdevice_xml())
        parsed.attrib["tests"] = "2"
        xml = ET.tostring(parsed, encoding="unicode")
    _write(xml_path, xml)
    _artifact_binding(raw, "result_xml")["sha256"] = _sha256_file(xml_path)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "attribute",
    ["failures", "errors", "failure", "error"],
)
@pytest.mark.parametrize(
    "value",
    ["1", "-1", "1.0", "not-a-number"],
)
def test_result_rejects_invalid_selected_case_failure_error_attributes(
    hypium_adapter: Any,
    tmp_path: Path,
    attribute: str,
    value: str,
) -> None:
    raw = _raw_result(tmp_path)
    parsed = ET.fromstring(_xdevice_xml(failures=0, errors=0))
    case = parsed.find(".//testcase")
    assert case is not None
    case.attrib[attribute] = value
    _replace_result_xml(
        raw,
        ET.tostring(parsed, encoding="unicode"),
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    "attribute",
    ["failures", "errors", "failure", "error"],
)
@pytest.mark.parametrize("value", [None, "0"])
def test_result_accepts_absent_or_zero_selected_case_failure_error_attributes(
    hypium_adapter: Any,
    tmp_path: Path,
    attribute: str,
    value: str | None,
) -> None:
    raw = _raw_result(tmp_path)
    parsed = ET.fromstring(_xdevice_xml(failures=0, errors=0))
    case = parsed.find(".//testcase")
    assert case is not None
    if value is not None:
        case.attrib[attribute] = value
    _replace_result_xml(
        raw,
        ET.tostring(parsed, encoding="unicode"),
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize("level", ["root", "suite"])
@pytest.mark.parametrize("attribute", ["failure", "error"])
@pytest.mark.parametrize("value", ["1", "-1", "1.0", "not-a-number"])
def test_result_rejects_invalid_root_or_suite_singular_outcomes(
    hypium_adapter: Any,
    tmp_path: Path,
    level: str,
    attribute: str,
    value: str,
) -> None:
    raw = _raw_result(tmp_path)
    parsed = ET.fromstring(_xdevice_xml(failures=0, errors=0))
    selected = parsed if level == "root" else parsed.find("testsuite")
    assert selected is not None
    selected.attrib[attribute] = value
    _replace_result_xml(
        raw,
        ET.tostring(parsed, encoding="unicode"),
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize("level", ["root", "suite"])
@pytest.mark.parametrize("attribute", ["failure", "error"])
@pytest.mark.parametrize("value", [None, "0"])
def test_result_accepts_absent_or_zero_root_or_suite_singular_outcomes(
    hypium_adapter: Any,
    tmp_path: Path,
    level: str,
    attribute: str,
    value: str | None,
) -> None:
    raw = _raw_result(tmp_path)
    parsed = ET.fromstring(_xdevice_xml(failures=0, errors=0))
    selected = parsed if level == "root" else parsed.find("testsuite")
    assert selected is not None
    if value is not None:
        selected.attrib[attribute] = value
    _replace_result_xml(
        raw,
        ET.tostring(parsed, encoding="unicode"),
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize("level", ["root", "suite", "testcase"])
def test_result_oversized_outcome_counter_returns_schema_shaped_non_pass(
    hypium_adapter: Any,
    tmp_path: Path,
    level: str,
) -> None:
    raw = _raw_result(tmp_path)
    parsed = ET.fromstring(_xdevice_xml(failures=0, errors=0))
    if level == "root":
        selected = parsed
    elif level == "suite":
        selected = parsed.find("testsuite")
    else:
        selected = parsed.find(".//testcase")
    assert selected is not None
    selected.attrib["failures"] = "9" * 5000

    _replace_result_xml(
        raw,
        ET.tostring(parsed, encoding="unicode"),
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)
    assert result["reason_code"] in {
        "hypium_xdevice_result_summary_invalid",
        "hypium_xdevice_result_excluded_case",
    }


@pytest.mark.parametrize("level", ["root", "suite", "testcase"])
@pytest.mark.parametrize(
    ("value", "expected_pass", "requires_bound_rejection"),
    [
        ("0", True, False),
        ("1", False, False),
        ("0" * 18, True, False),
        ("0" * 19, False, True),
        ("0" * 5000, False, True),
        ("9" * 5000, False, True),
    ],
    ids=[
        "ordinary-zero",
        "ordinary-one",
        "maximum-18-zeroes",
        "over-limit-19-zeroes",
        "oversized-zeroes",
        "oversized-nines",
    ],
)
def test_result_unlimited_int_digits_enforces_18_digit_failure_bound(
    tmp_path: Path,
    level: str,
    value: str,
    expected_pass: bool,
    requires_bound_rejection: bool,
) -> None:
    raw = _raw_result(tmp_path)
    parsed = ET.fromstring(_xdevice_xml(failures=0, errors=0))
    if level == "root":
        selected = parsed
    elif level == "suite":
        selected = parsed.find("testsuite")
    else:
        selected = parsed.find(".//testcase")
    assert selected is not None
    selected.attrib["failures"] = value
    _replace_result_xml(
        raw,
        ET.tostring(parsed, encoding="unicode"),
    )

    result = _normalize_with_unlimited_int_digits(tmp_path, raw)
    if expected_pass:
        assert result["verdict"] == "passed", result
        return
    _assert_not_passed(result)
    if requires_bound_rejection:
        assert result["reason_code"] in {
            "hypium_xdevice_result_summary_invalid",
            "hypium_xdevice_result_excluded_case",
        }


def test_result_rejects_unknown_xml_encoding_without_raising(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    xml = _xdevice_xml().replace(
        'encoding="UTF-8"',
        'encoding="does-not-exist"',
        1,
    )
    assert 'encoding="does-not-exist"' in xml
    _replace_result_xml(raw, xml)

    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)
    assert result["reason_code"] == "hypium_xdevice_result_malformed"


@pytest.mark.parametrize("source", ["probe", "route", "dump-layout"])
def test_result_rejects_oversized_numeric_json_without_raising(
    hypium_adapter: Any,
    tmp_path: Path,
    source: str,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    expected_reason = (
        "hypium_dump_layout_malformed"
        if source == "dump-layout"
        else "hypium_plan_context_stale"
    )

    if source == "probe":
        probe_path = Path(context["probe_path"])
        _write_oversized_json_integer(
            probe_path,
            context["repository"],
            "_c13_oversized_integer",
        )
        context["route_decision"]["source_probe_sha256"] = _sha256_file(
            probe_path
        )
        _json(
            Path(context["route_decision_path"]),
            context["route_decision"],
        )
    elif source == "route":
        _write_oversized_json_integer(
            Path(context["route_decision_path"]),
            context["route_decision"],
            "_c13_oversized_integer",
        )
    else:
        run_root = Path(context["run_root"])
        dump_path = run_root / DUMP_LAYOUT_REL
        payload = json.loads(dump_path.read_text(encoding="utf-8"))
        _write_oversized_json_integer(
            dump_path,
            payload,
            "_c13_oversized_integer",
        )
        dump_hash = _sha256_file(dump_path)
        _artifact_binding(raw, "dump_layout")["sha256"] = dump_hash
        next(
            item
            for item in raw["attachments"]
            if item["role"] == "dump_layout"
        )["sha256"] = dump_hash
        capture_path = run_root / CAPTURE_MANIFEST_REL
        capture = json.loads(capture_path.read_text(encoding="utf-8"))
        capture["raw_sha256"] = dump_hash
        _json(capture_path, capture)
        capture_hash = _sha256_file(capture_path)
        _artifact_binding(raw, "capture_manifest")["sha256"] = capture_hash
        next(
            item
            for item in raw["attachments"]
            if item["role"] == "capture_manifest"
        )["sha256"] = capture_hash

    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)
    assert result["reason_code"] == expected_reason, result


def test_result_keeps_normal_outcome_counter_values(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    result = _normalize_without_exception(hypium_adapter, raw)
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize(
    ("summary_attribute", "reason"),
    [("failures", "failure"), ("skipped", "skip")],
)
def test_result_rejects_a_nested_suite_hiding_an_excluded_summary(
    hypium_adapter: Any,
    tmp_path: Path,
    summary_attribute: str,
    reason: str,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    xml_path = run_root / REPORT_REL
    parsed = ET.fromstring(_xdevice_xml())
    direct_suite = parsed.find("testsuite")
    assert direct_suite is not None
    nested = ET.SubElement(
        direct_suite,
        "testsuite",
        {
            "name": f"hidden-{reason}",
            "tests": "0",
            "failures": "0",
            "errors": "0",
            "disabled": "0",
            summary_attribute: "1",
        },
    )
    nested.text = "nested summary must not be ignored"
    _write(xml_path, ET.tostring(parsed, encoding="unicode"))
    _artifact_binding(raw, "result_xml")["sha256"] = _sha256_file(xml_path)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    "unexpected",
    [
        "namespaced-failure",
        "namespaced-skipped",
        "namespaced-nested-suite",
        "standard-other-element",
    ],
)
def test_result_rejects_xml_elements_outside_the_closed_vocabulary(
    hypium_adapter: Any,
    tmp_path: Path,
    unexpected: str,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    xml_path = run_root / REPORT_REL
    parsed = ET.fromstring(_xdevice_xml())
    suite = parsed.find("testsuite")
    assert suite is not None
    case = parsed.find(".//testcase")
    assert case is not None
    if unexpected == "namespaced-failure":
        ET.SubElement(case, "{urn:hidden}failure", {"message": "hidden"})
    elif unexpected == "namespaced-skipped":
        ET.SubElement(case, "{urn:hidden}skipped", {"message": "hidden"})
    elif unexpected == "namespaced-nested-suite":
        ET.SubElement(suite, "{urn:hidden}testsuite", {"tests": "0"})
    else:
        ET.SubElement(suite, "properties")
    _write(xml_path, ET.tostring(parsed, encoding="unicode"))
    _artifact_binding(raw, "result_xml")["sha256"] = _sha256_file(xml_path)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    "mutation",
    [
        "root-starttime-september",
        "root-endtime-september",
        "root-timestamp-september",
        "suite-timestamp-september",
        "case-timestamp-september",
        "root-start-before-run",
        "root-end-after-run",
        "case-before-run",
        "case-after-run",
        "case-timestamp-invalid",
    ],
)
def test_result_xdevice_xml_timestamps_must_stay_inside_the_current_run(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    xml_path = Path(raw["execution_context"]["run_root"]) / REPORT_REL
    kwargs: dict[str, str] = {}
    if mutation == "root-starttime-september":
        kwargs["starttime"] = "2026-09-09 20:56:13"
    elif mutation == "root-endtime-september":
        kwargs["endtime"] = "2026-09-09 20:58:36"
    elif mutation == "root-timestamp-september":
        kwargs["timestamp"] = "2026-09-09T20:58:22.016"
    elif mutation == "suite-timestamp-september":
        kwargs["suite_timestamp"] = "2026-09-09T20:58:22.017"
    elif mutation == "case-timestamp-september":
        kwargs["case_timestamp"] = "2026-09-09T20:58:22.017"
    elif mutation == "root-start-before-run":
        kwargs["starttime"] = "2026-11-24 09:59:59"
    elif mutation == "root-end-after-run":
        kwargs["endtime"] = "2026-11-24 10:00:11"
    elif mutation == "case-before-run":
        kwargs["case_timestamp"] = "2026-11-24T09:59:59.999"
    elif mutation == "case-after-run":
        kwargs["case_timestamp"] = "2026-11-24T10:00:10.001"
    else:
        kwargs["case_timestamp"] = "not-a-time"
    _write(xml_path, _xdevice_xml(**kwargs))
    _artifact_binding(raw, "result_xml")["sha256"] = _sha256_file(xml_path)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "field",
    [
        "starttime",
        "endtime",
        "timestamp",
        "suite_timestamp",
        "case_timestamp",
    ],
)
def test_result_rejects_date_only_xdevice_timestamps(
    hypium_adapter: Any,
    tmp_path: Path,
    field: str,
) -> None:
    raw = _raw_result(tmp_path)
    raw["started_at"] = "2026-11-24T00:00:00Z"
    raw["finished_at"] = "2026-11-24T23:59:59Z"
    kwargs = {
        "starttime": "2026-11-24 00:00:01",
        "endtime": "2026-11-24 23:59:59",
        "timestamp": "2026-11-24T00:00:01.000",
        "suite_timestamp": "2026-11-24T00:00:01.100",
        "case_timestamp": "2026-11-24T00:00:02.000",
    }
    kwargs[field] = "2026-11-24"
    _replace_result_xml(
        raw,
        _xdevice_xml(**kwargs),
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize("separator", [" ", "T"])
def test_result_rejects_xdevice_root_start_after_end(
    hypium_adapter: Any,
    tmp_path: Path,
    separator: str,
) -> None:
    raw = _raw_result(tmp_path)
    _replace_result_xml(
        raw,
        _xdevice_xml(
            starttime=f"2026-11-24{separator}10:00:08",
            endtime=f"2026-11-24{separator}10:00:02",
        ),
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize("separator", [" ", "T"])
def test_result_accepts_ordered_full_datetime_xdevice_interval(
    hypium_adapter: Any,
    tmp_path: Path,
    separator: str,
) -> None:
    raw = _raw_result(tmp_path)
    _replace_result_xml(
        raw,
        _xdevice_xml(
            starttime=f"2026-11-24{separator}10:00:01",
            endtime=f"2026-11-24{separator}10:00:09",
        ),
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize("timestamp_style", ["space", "T"])
def test_result_applies_non_utc_offset_to_naive_xdevice_timestamps(
    hypium_adapter: Any,
    tmp_path: Path,
    timestamp_style: str,
) -> None:
    raw = _bind_naive_offset(
        _raw_result(tmp_path),
        naive_timestamp_offset="+08:00",
        timestamp_style=timestamp_style,
    )
    result = _normalize_without_exception(hypium_adapter, raw)
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize(
    "mutation",
    [
        "run-offset-missing",
        "execution-offset-missing",
        "execution-offset-mismatch",
        "invalid-offset",
    ],
)
def test_result_requires_the_same_valid_naive_timestamp_offset(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _bind_naive_offset(_raw_result(tmp_path))
    approved = raw["execution_context"]["case"]["test_data"][
        "approved_inputs"
    ]
    execution_backend = raw["execution_evidence"]["result_backend"]
    if mutation == "run-offset-missing":
        approved["run"]["result_backend"].pop(
            "naive_timestamp_offset",
            None,
        )
    elif mutation == "execution-offset-missing":
        execution_backend.pop("naive_timestamp_offset", None)
    elif mutation == "execution-offset-mismatch":
        execution_backend["naive_timestamp_offset"] = "-05:00"
    else:
        approved["run"]["result_backend"][
            "naive_timestamp_offset"
        ] = "+8:00"
        execution_backend["naive_timestamp_offset"] = "+8:00"
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


def test_result_xdevice_xml_parser_does_not_expand_external_entities(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    secret = _write(run_root / "reports" / "secret.txt", "C13-SECRET")
    xml = (
        "<?xml version=\"1.0\"?>\n"
        "<!DOCTYPE testsuite [\n"
        f"  <!ENTITY xxe SYSTEM \"{secret.as_uri()}\">\n"
        "]>\n"
        f"<testsuite tests=\"1\" failures=\"0\" errors=\"0\" "
        f"skipped=\"0\"><testcase classname=\"{DESCRIBE}\" "
        f"name=\"{IT}\">&xxe;</testcase></testsuite>\n"
    )
    xml_path = run_root / REPORT_REL
    _write(xml_path, xml)
    _artifact_binding(raw, "result_xml")["sha256"] = _sha256_file(xml_path)
    result = _assert_result(hypium_adapter.normalize_result(raw))
    _assert_not_passed(result)
    assert "C13-SECRET" not in json.dumps(result, ensure_ascii=True)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("execution_evidence.async_state", "in_progress"),
        ("execution_evidence.async_state", "pending"),
        ("execution_evidence.completed", False),
        ("execution_evidence.completed", "true"),
    ],
)
def test_result_requires_completed_async_hypium_execution(
    hypium_adapter: Any,
    tmp_path: Path,
    path: str,
    value: object,
) -> None:
    raw = _raw_result(tmp_path)
    _set_path(raw, path, value)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


def test_real_ui_driver_dump_reference_uses_attributes_and_children() -> None:
    source = REFERENCE_DUMP_SOURCE_PATH.read_text(encoding="utf-8")
    assert '"attributes"' in source
    assert '"children"' in source
    assert '"bundleName"' in source
    assert 'out["children"][0]' in source
    assert '["attributes"]["bundleName"]' in source
    payload = _dump_layout_payload()
    assert set(payload) == {"attributes", "children"}
    assert all(set(child) == {"attributes", "children"} for child in payload["children"])
    assert all("bundleName" in child["attributes"] for child in payload["children"])


def test_dump_metadata_belongs_only_in_capture_manifest() -> None:
    payload = _dump_layout_payload()
    manifest = _capture_manifest("a" * 64, "b" * 64)
    for metadata in ("run_id", "device_id_masked", "case_node", "completed"):
        assert metadata not in payload
    assert manifest["run_id"] == RUN_ID
    assert manifest["device_id_masked"] == DEVICE_ID
    assert manifest["case_node"] == CASE_NODE
    assert manifest["raw_sha256"] == "a" * 64
    assert manifest["task_log_path"] == TASK_LOG_REL
    assert manifest["task_log_sha256"] == "b" * 64


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-raw",
        "missing-capture-manifest",
        "legacy-wrapper",
        "missing-attributes",
        "missing-children",
        "missing-window-bundle",
        "wrong-observation",
        "capture-wrong-run-id",
        "capture-wrong-device",
        "capture-wrong-bundle",
        "capture-wrong-module",
        "capture-wrong-case",
        "capture-wrong-task-log-path",
        "capture-wrong-task-log-hash",
        "capture-wrong-raw-path",
        "capture-wrong-raw-hash",
        "ui-capture-path",
        "ui-dump-path",
        "capture-stale-time",
        "capture-missing-query",
        "capture-missing-observation",
        "assertion-failed",
    ],
)
def test_result_requires_real_dump_layout_and_separate_capture_manifest(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    dump_path = run_root / DUMP_LAYOUT_REL
    capture_path = run_root / CAPTURE_MANIFEST_REL
    payload = json.loads(dump_path.read_text(encoding="utf-8"))
    capture = json.loads(capture_path.read_text(encoding="utf-8"))
    if mutation == "missing-raw":
        dump_path.unlink()
    elif mutation == "missing-capture-manifest":
        capture_path.unlink()
    elif mutation == "legacy-wrapper":
        payload = {
            "completed": True,
            "run_id": RUN_ID,
            "device_id_masked": DEVICE_ID,
            "windows": [{"bundleName": UI_EXPECTED_BUNDLE}],
            "ui_tree": {"bundleName": UI_EXPECTED_BUNDLE},
        }
    elif mutation == "missing-attributes":
        payload.pop("attributes", None)
    elif mutation == "missing-children":
        payload.pop("children", None)
    elif mutation == "missing-window-bundle":
        payload["children"][0]["attributes"].pop("bundleName", None)
    elif mutation == "wrong-observation":
        payload["children"][0]["attributes"]["bundleName"] = "wrong.bundle"
    elif mutation == "capture-wrong-run-id":
        capture["run_id"] = "RUN-STALE"
    elif mutation == "capture-wrong-device":
        capture["device_id_masked"] = "WRONG-DEVICE"
    elif mutation == "capture-wrong-bundle":
        capture["bundle_name"] = "wrong.bundle"
    elif mutation == "capture-wrong-module":
        capture["module_name"] = "wrong_module"
    elif mutation == "capture-wrong-case":
        capture["case_node"] = "wrong#case"
    elif mutation == "capture-wrong-task-log-path":
        capture["task_log_path"] = LEGACY_TASK_LOG_REL
    elif mutation == "capture-wrong-task-log-hash":
        capture["task_log_sha256"] = "0" * 64
    elif mutation == "capture-wrong-raw-path":
        capture["raw_path"] = "captures/other.json"
    elif mutation == "capture-wrong-raw-hash":
        capture["raw_sha256"] = "0" * 64
    elif mutation == "ui-capture-path":
        raw["ui_evidence"]["capture_manifest_path"] = (
            "captures/other-capture.json"
        )
    elif mutation == "ui-dump-path":
        raw["ui_evidence"]["dump_layout_path"] = "captures/other-dump.json"
    elif mutation == "capture-stale-time":
        capture["captured_at"] = "2026-11-24T09:59:59Z"
    elif mutation == "capture-missing-query":
        capture.pop("query", None)
    elif mutation == "capture-missing-observation":
        capture.pop("observation", None)
    elif mutation == "assertion-failed":
        capture["assertion"]["passed"] = False
    if dump_path.exists():
        _json(dump_path, payload)
        dump_hash = _sha256_file(dump_path)
        _artifact_binding(raw, "dump_layout")["sha256"] = dump_hash
        next(
            item
            for item in raw["attachments"]
            if item["role"] == "dump_layout"
        )["sha256"] = dump_hash
        if mutation != "capture-wrong-raw-hash":
            capture["raw_sha256"] = dump_hash
    if capture_path.exists():
        _json(capture_path, capture)
        capture_hash = _sha256_file(capture_path)
        _artifact_binding(raw, "capture_manifest")["sha256"] = capture_hash
        next(
            item
            for item in raw["attachments"]
            if item["role"] == "capture_manifest"
        )["sha256"] = capture_hash
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("case_id", []),
        ("level", {}),
        ("attempt", True),
        ("exit_code", True),
        ("execution_evidence", []),
        ("execution_evidence.completed", "yes"),
        ("execution_evidence.hap_artifacts", {}),
        ("execution_evidence.artifact_bindings", {}),
        ("ui_evidence", []),
        ("source_bindings", []),
        ("attachments", {}),
        ("execution_context", []),
    ],
)
def test_malformed_json_types_never_raise_and_never_false_pass(
    hypium_adapter: Any,
    tmp_path: Path,
    path: str,
    value: object,
) -> None:
    raw = _raw_result(tmp_path)
    _set_path(raw, path, value)
    try:
        result = hypium_adapter.normalize_result(raw)
    except Exception as exc:
        pytest.fail(
            f"{path} escaped as {type(exc).__name__}: {exc}",
            pytrace=False,
        )
    checked = _assert_result(result)
    _assert_not_passed(checked)


def test_result_rejects_scalar_concatenated_evidence_paths(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    evidence_paths = raw["evidence_paths"]
    assert isinstance(evidence_paths, list)
    raw["evidence_paths"] = "".join(str(item) for item in evidence_paths)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    "mutation",
    ["mixed-list", "duplicate-entry", "empty-entry"],
)
def test_result_requires_unique_non_empty_string_evidence_paths(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    evidence_paths = list(raw["evidence_paths"])
    if mutation == "mixed-list":
        evidence_paths.append(42)
    elif mutation == "duplicate-entry":
        evidence_paths.append(evidence_paths[0])
    else:
        evidence_paths.append("")
    raw["evidence_paths"] = evidence_paths
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    "kind",
    [
        "build_passed",
        "hdc_install_passed",
        "screenshot_only",
        "console_only",
        "xdevice_xml_summary_only",
        "self_reported_passed",
    ],
)
def test_non_ui_automation_kinds_never_become_ui_pass(
    hypium_adapter: Any,
    tmp_path: Path,
    kind: str,
) -> None:
    raw = _raw_result(tmp_path)
    raw["adapter_classification"]["kind"] = kind
    if kind in {"build_passed", "hdc_install_passed"}:
        raw["execution_evidence"]["execution_kind"] = kind
    if kind in {"screenshot_only", "console_only"}:
        raw.pop("ui_evidence", None)
        raw.pop("xml_path", None)
    if kind == "xdevice_xml_summary_only":
        raw.pop("dump_layout_path", None)
        raw["execution_evidence"].pop("dump_layout_path", None)
        raw.pop("ui_evidence", None)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-failure-class",
        "missing-reason-code",
        "extra-key",
        "non-null-failure-class",
        "non-null-reason-code",
    ],
)
def test_result_requires_exact_non_contradictory_classification(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    classification = raw["adapter_classification"]
    if mutation == "missing-failure-class":
        classification.pop("failure_class")
    elif mutation == "missing-reason-code":
        classification.pop("reason_code")
    elif mutation == "extra-key":
        classification["failure_detail"] = "contradictory"
    elif mutation == "non-null-failure-class":
        classification["failure_class"] = "product failure"
    else:
        classification["reason_code"] = "hidden_reason"
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("verdict", "failed"),
        ("verdict", "blocked"),
        ("verdict", "not_run"),
        ("failure_class", "product failure"),
        ("reason_code", "hidden_reason"),
    ],
)
def test_result_rejects_contradictory_top_level_classification(
    hypium_adapter: Any,
    tmp_path: Path,
    path: str,
    value: object,
) -> None:
    raw = _raw_result(tmp_path)
    raw[path] = value
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize("top_level", ["absent", "passed-null"])
def test_result_accepts_absent_or_explicit_pass_top_level_classification(
    hypium_adapter: Any,
    tmp_path: Path,
    top_level: str,
) -> None:
    raw = _raw_result(tmp_path)
    if top_level == "absent":
        for field in ("verdict", "failure_class", "reason_code"):
            raw.pop(field, None)
    else:
        raw.update(
            {
                "verdict": "passed",
                "failure_class": None,
                "reason_code": None,
            }
        )
    result = _assert_result(hypium_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result


@pytest.mark.parametrize(
    "field",
    [
        "stdout_path",
        "stderr_path",
        "task_log_path",
        "xml_path",
        "dump_layout_path",
        "capture_manifest_path",
    ],
)
@pytest.mark.parametrize("mutation", ["missing", "wrong"])
def test_execution_evidence_paths_match_top_level_and_canonical(
    hypium_adapter: Any,
    tmp_path: Path,
    field: str,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    execution = raw["execution_evidence"]
    if mutation == "missing":
        execution.pop(field)
    else:
        execution[field] = f"stale/{field}.log"
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize(
    "role",
    ["stage_manifest", "build_receipt"],
)
def test_result_requires_both_execution_receipt_artifact_roles(
    hypium_adapter: Any,
    tmp_path: Path,
    role: str,
) -> None:
    raw = _raw_result(tmp_path)
    bindings = raw["execution_evidence"]["artifact_bindings"]
    assert any(item["role"] == role for item in bindings)
    raw["execution_evidence"]["artifact_bindings"] = [
        item for item in bindings if item["role"] != role
    ]
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    ("role", "alternate_path"),
    [
        ("stage_manifest", HAP_MANIFEST_REL),
        ("build_receipt", STAGE_MANIFEST_REL),
    ],
)
def test_execution_receipt_roles_require_canonical_paths(
    hypium_adapter: Any,
    tmp_path: Path,
    role: str,
    alternate_path: str,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    binding = _artifact_binding(raw, role)
    binding["path"] = alternate_path
    binding["sha256"] = _sha256_file(run_root / alternate_path)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "relative_path",
    [
        STAGE_MANIFEST_REL,
        BUILD_RECEIPT_REL,
        HAP_MANIFEST_REL,
        BUILD_MANIFEST_REL,
    ],
)
def test_result_rejects_a_deleted_stage_receipt_or_manifest(
    hypium_adapter: Any,
    tmp_path: Path,
    relative_path: str,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    (run_root / relative_path).unlink()
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


def test_result_requires_all_current_artifact_hashes_and_run_ids(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    baseline = _raw_result(tmp_path / "baseline")
    assert hypium_adapter.normalize_result(baseline)["verdict"] == "passed"
    loopholes: list[str] = []
    for role in (
        "stdout",
        "stderr",
        "task_log",
        "result_xml",
        "stage_manifest",
        "build_receipt",
        "build_manifest",
        "hap_manifest",
        "dump_layout",
        "capture_manifest",
    ):
        for field in ("sha256", "run_id"):
            raw = copy.deepcopy(baseline)
            _artifact_binding(raw, role).pop(field)
            if hypium_adapter.normalize_result(raw)["verdict"] == "passed":
                loopholes.append(f"{role}:missing-{field}")
            raw = copy.deepcopy(baseline)
            _artifact_binding(raw, role)[field] = "0" * 64 if field == "sha256" else "RUN-STALE"
            if hypium_adapter.normalize_result(raw)["verdict"] == "passed":
                loopholes.append(f"{role}:wrong-{field}")
        raw = copy.deepcopy(baseline)
        run_root = Path(raw["execution_context"]["run_root"])
        artifact_path = run_root / _artifact_binding(raw, role)["path"]
        with artifact_path.open("ab") as handle:
            handle.write(b"\nstale\n")
        if hypium_adapter.normalize_result(raw)["verdict"] == "passed":
            loopholes.append(f"{role}:bytes-changed")
    assert loopholes == []


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("started_at", "not-a-time"),
        ("finished_at", "not-a-time"),
        (
            "finished_at",
            "2026-11-24T09:59:59Z",
        ),
        ("environment_fingerprint", "not-a-fingerprint"),
        ("environment_fingerprint", "c" * 63),
    ],
)
def test_result_requires_valid_timestamps_and_environment_fingerprint(
    hypium_adapter: Any,
    tmp_path: Path,
    path: str,
    value: object,
) -> None:
    raw = _raw_result(tmp_path)
    _set_path(raw, path, value)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


def test_result_missing_ui_evidence_or_raw_execution_is_not_run_or_blocked(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    for path in ("ui_evidence", "execution_evidence"):
        raw = _raw_result(tmp_path / path)
        raw.pop(path)
        result = _assert_result(hypium_adapter.normalize_result(raw))
        _assert_not_passed(result)
        assert result["verdict"] in {"blocked", "not_run"}


def test_result_screenshot_console_and_exit_zero_alone_are_not_ui_pass(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    raw["execution_evidence"]["execution_kind"] = "console_only"
    raw.pop("ui_evidence", None)
    raw.pop("xml_path", None)
    raw["exit_code"] = 0
    raw["attachments"] = [
        {
            "role": "screenshot",
            "path": STDOUT_REL,
            "sha256": _sha256_file(
                Path(raw["execution_context"]["run_root"]) / STDOUT_REL
            ),
            "run_id": RUN_ID,
        }
    ]
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "replace-class-filter-with-tc",
        "replace-sn-with-d",
        "missing-sn",
        "missing-rp",
        "whole-suite-only",
        "wrong-sn",
        "wrong-rp",
    ],
)
def test_result_rejects_noncanonical_xdevice_argv(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    argv = raw["argv"]
    if mutation == "replace-class-filter-with-tc":
        start = argv.index("-ta")
        argv[start : start + 2] = ["-tc", CASE_NODE]
    elif mutation == "replace-sn-with-d":
        argv[argv.index("-sn")] = "-d"
    elif mutation == "missing-sn":
        start = argv.index("-sn")
        del argv[start : start + 2]
    elif mutation == "missing-rp":
        start = argv.index("-rp")
        del argv[start : start + 2]
    elif mutation == "whole-suite-only":
        raw["argv"] = [
            "python",
            "-m",
            "xdevice",
            "run",
            "acts",
            "-l",
            "ActsUiTest",
        ]
    elif mutation == "wrong-sn":
        argv[argv.index("-sn") + 1] = "WRONG-DEVICE-SN"
    else:
        argv[argv.index("-rp") + 1] = "RUN-OTHER"
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("xml_path", f"reports/result/{MODULE_NAME}.xml"),
        ("xml_path", f"reports/RUN-OTHER/result/{MODULE_NAME}.xml"),
        ("report_root", "reports"),
        ("cwd", "."),
        ("execution_evidence.report_root", "reports"),
        ("execution_evidence.cwd", "."),
        ("execution_evidence.result_backend.kind", "xdevice_junit"),
        (
            "execution_evidence.result_backend.report_path",
            f"reports/result/{MODULE_NAME}.xml",
        ),
        (
            "execution_context.case.test_data.approved_inputs.run.result_backend.kind",
            "xdevice_junit",
        ),
    ],
)
def test_result_requires_exact_run_root_report_and_backend_binding(
    hypium_adapter: Any,
    tmp_path: Path,
    path: str,
    value: object,
) -> None:
    raw = _raw_result(tmp_path)
    _set_path(raw, path, value)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "capability-not-ready",
        "capability-identity",
        "capability-conflicting",
        "capability-missing",
        "duplicate-capability",
        "sample-hash",
        "sample-deleted",
        "driver-hash",
        "driver-deleted",
        "route-file-mapping",
        "probe-file-mapping",
    ],
)
def test_result_revalidates_current_plan_capability_sample_driver_and_files(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    capability = context["capability"]
    repository = context["repository"]
    if mutation == "capability-not-ready":
        capability["support_status"] = "not_ready"
    elif mutation == "capability-identity":
        capability["adapter_version"] = "9.9"
    elif mutation == "capability-conflicting":
        capability["conflicting"] = ["stale producer evidence"]
    elif mutation == "capability-missing":
        capability["missing"] = ["stale producer evidence"]
    elif mutation == "duplicate-capability":
        repository["capabilities"].append(copy.deepcopy(capability))
    elif mutation == "sample-hash":
        _record_by_path(capability, SOURCE_REL)["sha256"] = "0" * 64
    elif mutation == "sample-deleted":
        (_context_repository_root(context) / SOURCE_REL).unlink()
    elif mutation == "driver-hash":
        _record_by_path(capability, XDEVICE_DRIVER_REL)["sha256"] = "0" * 64
    elif mutation == "driver-deleted":
        (_context_repository_root(context) / XDEVICE_DRIVER_REL).unlink()
    elif mutation == "route-file-mapping":
        route_path = Path(context["route_decision_path"])
        changed = copy.deepcopy(context["route_decision"])
        changed["generated_at"] = "2026-11-24T00:00:02Z"
        _json(route_path, changed)
        new_hash = _sha256_file(route_path)
        raw["source_bindings"]["route"] = {
            "expected": new_hash,
            "observed": new_hash,
        }
    else:
        probe_path = Path(context["probe_path"])
        changed_probe = copy.deepcopy(context["repository"])
        changed_probe["generated_at"] = "2026-11-24T00:00:02Z"
        _json(probe_path, changed_probe)
        new_probe_hash = _sha256_file(probe_path)
        context["route_decision"]["source_probe_sha256"] = new_probe_hash
        _json(Path(context["route_decision_path"]), context["route_decision"])
        new_route_hash = _sha256_file(Path(context["route_decision_path"]))
        raw["source_bindings"]["probe"] = {
            "expected": new_probe_hash,
            "observed": new_probe_hash,
        }
        raw["source_bindings"]["route"] = {
            "expected": new_route_hash,
            "observed": new_route_hash,
        }
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "declared-file-hash",
        "declared-file-missing",
        "marker-only-copy",
        "local-git-directory",
    ],
)
def test_result_requires_content_bound_reference_provenance_without_git(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    root = _context_repository_root(raw["execution_context"])
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    if mutation == "declared-file-hash":
        provenance["files"][SOURCE_REL] = "0" * 64
        _json(provenance_path, provenance)
    elif mutation == "declared-file-missing":
        (root / "test/xts/acts/testfwk/uitest/entry/src/"
         "ohosTest/ets/test/List.test.ets").unlink()
    elif mutation == "marker-only-copy":
        for name in root.iterdir():
            if name.name == "reference-provenance.json":
                continue
            if name.is_dir():
                shutil.rmtree(name)
            else:
                name.unlink()
    else:
        (root / ".git").mkdir()
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "mutation",
    ["changed", "missing", "parent-path", "absolute-path"],
)
def test_result_rejects_changed_or_uncontained_supporting_evidence(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    root = _context_repository_root(raw["execution_context"])
    evidence_root = root.parent / "reference-evidence"
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    supporting = evidence_root / "ActsBootstrapTest.xml"
    if mutation == "changed":
        with supporting.open("ab") as handle:
            handle.write(b"\nchanged\n")
    elif mutation == "missing":
        supporting.unlink()
    else:
        outside = root.parent / "outside-evidence.xml"
        outside.write_bytes(supporting.read_bytes())
        key = (
            "../outside-evidence.xml"
            if mutation == "parent-path"
            else str(outside.resolve())
        )
        provenance["supporting_evidence"] = {
            key: _sha256_file(outside),
        }
        _json(provenance_path, provenance)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize("mutation", ["build-hap-hash", "build-hap-name", "build-hap-path"])
def test_result_binds_run_haps_to_the_post_build_manifest(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    manifest_path = run_root / BUILD_MANIFEST_REL
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if mutation == "build-hap-hash":
        manifest["hap_artifacts"][0]["sha256"] = "0" * 64
    elif mutation == "build-hap-name":
        manifest["hap_artifacts"][0]["name"] = "Other.hap"
    else:
        manifest["hap_artifacts"][0]["path"] = "../outside.hap"
    _json(manifest_path, manifest)
    manifest_hash = _sha256_file(manifest_path)
    approved = context["case"]["test_data"]["approved_inputs"]
    approved["build"]["manifest_sha256"] = manifest_hash
    raw["execution_evidence"]["build_manifest_sha256"] = manifest_hash
    _artifact_binding(raw, "build_manifest")["sha256"] = manifest_hash
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("source_root", "/forged/source/root"),
        ("staged_source_root", "../source-root"),
        ("build_cwd", "../outside"),
        ("run_id", "RUN-OTHER"),
        ("build_target", "OtherTarget"),
    ],
)
def test_result_binds_build_manifest_source_and_run_provenance(
    hypium_adapter: Any,
    tmp_path: Path,
    field: str,
    value: str,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    manifest_path = run_root / BUILD_MANIFEST_REL
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[field] = value
    _json(manifest_path, manifest)
    manifest_hash = _sha256_file(manifest_path)
    approved = context["case"]["test_data"]["approved_inputs"]
    approved["build"]["manifest_sha256"] = manifest_hash
    raw["execution_evidence"]["build_manifest_sha256"] = manifest_hash
    _artifact_binding(raw, "build_manifest")["sha256"] = manifest_hash
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "stage-manifest-file-count",
        "approved-output-root",
        "receipt-output-root",
        "build-manifest-output-root",
        "hap-parent",
    ],
)
def test_result_opens_and_binds_stage_receipt_and_hap_output_root(
    hypium_adapter: Any,
    tmp_path: Path,
    mutation: str,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    approved = context["case"]["test_data"]["approved_inputs"]
    alternate_root = run_root / "alternate-output"
    alternate_root.mkdir(parents=True, exist_ok=True)
    if mutation == "stage-manifest-file-count":
        path = run_root / STAGE_MANIFEST_REL
        value = json.loads(path.read_text(encoding="utf-8"))
        value["file_count"] = int(value.get("file_count", 0)) + 1
        _json(path, value)
    elif mutation == "approved-output-root":
        approved["build"]["output_root"] = str(alternate_root.resolve())
        approved["run"]["output_root"] = str(alternate_root.resolve())
    elif mutation == "receipt-output-root":
        path = run_root / BUILD_RECEIPT_REL
        value = json.loads(path.read_text(encoding="utf-8"))
        value["output_root"] = str(alternate_root.resolve())
        _json(path, value)
    elif mutation == "build-manifest-output-root":
        path = run_root / BUILD_MANIFEST_REL
        value = json.loads(path.read_text(encoding="utf-8"))
        value["output_root"] = str(alternate_root.resolve())
        _json(path, value)
    else:
        hap_records = copy.deepcopy(
            raw["execution_evidence"]["hap_artifacts"]
        )
        for record in hap_records:
            source_path = (run_root / record["path"]).resolve(strict=True)
            alternate_path = alternate_root / source_path.name
            _write(alternate_path, source_path.read_bytes())
            record["path"] = alternate_path.relative_to(run_root).as_posix()
            record["sha256"] = _sha256_file(alternate_path)
            record["size_bytes"] = alternate_path.stat().st_size
        raw["execution_evidence"]["hap_artifacts"] = copy.deepcopy(
            hap_records
        )
        approved["build"]["hap_artifacts"] = copy.deepcopy(hap_records)
        approved["run"]["hap_artifacts"] = copy.deepcopy(hap_records)
        hap_manifest_path = run_root / HAP_MANIFEST_REL
        hap_manifest = json.loads(
            hap_manifest_path.read_text(encoding="utf-8")
        )
        hap_manifest["hap_artifacts"] = copy.deepcopy(hap_records)
        _json(hap_manifest_path, hap_manifest)
        build_manifest_path = run_root / BUILD_MANIFEST_REL
        build_manifest = json.loads(
            build_manifest_path.read_text(encoding="utf-8")
        )
        build_manifest["hap_artifacts"] = copy.deepcopy(hap_records)
        _json(build_manifest_path, build_manifest)
    _resynchronize_build_artifact_hashes(raw)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


def test_result_rejects_current_run_haps_that_differ_from_build_manifest(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    alternate_root = run_root / "alternate-hap-set"
    alternate_records: list[dict[str, Any]] = []
    for name in HAP_NAMES:
        path = _write(
            alternate_root / name,
            f"alternate-build:{name}\n".encode("utf-8"),
        )
        alternate_records.append(
            {
                "name": name,
                "path": path.relative_to(run_root).as_posix(),
                "sha256": _sha256_file(path),
                "size_bytes": path.stat().st_size,
                "run_id": RUN_ID,
            }
        )
    raw["execution_evidence"]["hap_artifacts"] = copy.deepcopy(
        alternate_records
    )
    approved = context["case"]["test_data"]["approved_inputs"]
    approved["run"]["hap_artifacts"] = copy.deepcopy(alternate_records)
    hap_manifest_path = run_root / HAP_MANIFEST_REL
    hap_manifest = json.loads(
        hap_manifest_path.read_text(encoding="utf-8")
    )
    hap_manifest["hap_artifacts"] = copy.deepcopy(alternate_records)
    _json(hap_manifest_path, hap_manifest)
    hap_manifest_hash = _sha256_file(hap_manifest_path)
    approved["run"]["hap_manifest_sha256"] = hap_manifest_hash
    raw["execution_evidence"]["hap_manifest_sha256"] = hap_manifest_hash
    _artifact_binding(raw, "hap_manifest")["sha256"] = hap_manifest_hash
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


def test_result_backend_must_match_the_approved_xdevice_result_xml(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    raw["execution_evidence"]["result_backend"] = {
        "kind": "xdevice_junit",
        "report_root": REPORT_ROOT_REL,
        "report_path": REPORT_REL,
        "available": True,
    }
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


def test_result_rejects_a_same_output_root_final_hap_symlink(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    record = raw["execution_evidence"]["hap_artifacts"][0]
    hap_path = run_root / record["path"]
    alias = hap_path.with_name("ActsUiTest.copy.hap")
    shutil.copy2(hap_path, alias)
    hap_path.unlink()
    hap_path.symlink_to(alias)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_result_rejects_linked_hap_path_components(
    hypium_adapter: Any,
    tmp_path: Path,
    kind: str,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    record = raw["execution_evidence"]["hap_artifacts"][0]
    hap_path = run_root / record["path"]
    output_root = hap_path.parent
    link = output_root / f"linked-{kind}"
    _directory_link(link, output_root, kind=kind)
    records = copy.deepcopy(
        raw["execution_evidence"]["hap_artifacts"]
    )
    records[0]["path"] = (
        link / hap_path.name
    ).relative_to(run_root).as_posix()
    raw = _bind_hap_records(raw, records)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


def test_result_rejects_name_and_path_role_swaps(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    records = copy.deepcopy(
        raw["execution_evidence"]["hap_artifacts"]
    )
    first = run_root / records[0]["path"]
    second = run_root / records[1]["path"]
    first_bytes = first.read_bytes()
    second.write_bytes(first_bytes)
    records[0]["sha256"] = _sha256_file(first)
    records[0]["size_bytes"] = first.stat().st_size
    records[1]["sha256"] = _sha256_file(second)
    records[1]["size_bytes"] = second.stat().st_size
    raw = _bind_hap_records(raw, records)
    swapped = copy.deepcopy(records)
    swapped[0]["name"], swapped[1]["name"] = (
        swapped[1]["name"],
        swapped[0]["name"],
    )
    raw = _bind_hap_records(raw, swapped)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


def test_result_rejects_a_renamed_hap_copy(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    records = copy.deepcopy(
        raw["execution_evidence"]["hap_artifacts"]
    )
    original = run_root / records[0]["path"]
    renamed = original.with_name("ActsUiTest.renamed.hap")
    shutil.copy2(original, renamed)
    records[0]["path"] = renamed.relative_to(run_root).as_posix()
    records[0]["sha256"] = _sha256_file(renamed)
    records[0]["size_bytes"] = renamed.stat().st_size
    raw = _bind_hap_records(raw, records)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


def test_result_rejects_an_absolute_hap_path_inside_the_output_root(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _raw_result(tmp_path)
    run_root = Path(raw["execution_context"]["run_root"])
    records = copy.deepcopy(
        raw["execution_evidence"]["hap_artifacts"]
    )
    records[0]["path"] = str((run_root / records[0]["path"]).resolve())
    raw = _bind_hap_records(raw, records)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_not_passed(result)


def test_adapter_link_guard_rejects_windows_reparse_without_path_is_junction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert os.name == "nt"
    link = tmp_path / "adapter-junction"
    target = tmp_path / "adapter-junction-target"
    _directory_link(link, target, kind="junction")
    attributes = os.lstat(link).st_file_attributes
    assert attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert not link.is_symlink()
    monkeypatch.delattr(Path, "is_junction", raising=False)

    module = importlib.import_module(ADAPTER_MODULE)
    assert module._path_is_link_like(link) is True


def test_adapter_link_guard_fails_closed_when_lstat_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert os.name == "nt"
    link = tmp_path / "adapter-lstat-junction"
    target = tmp_path / "adapter-lstat-target"
    _directory_link(link, target, kind="junction")
    expected = os.path.normcase(os.fspath(link))
    real_lstat = os.lstat

    def failing_lstat(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        *args: Any,
        **kwargs: Any,
    ) -> os.stat_result:
        if os.path.normcase(os.fspath(path)) == expected:
            raise OSError("controlled lstat failure")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.delattr(Path, "is_junction", raising=False)
    monkeypatch.setattr(os, "lstat", failing_lstat)
    module = importlib.import_module(ADAPTER_MODULE)
    assert module._path_is_link_like(link) is True


@pytest.mark.parametrize("kind", ["parent", "absolute", "symlink"])
def test_result_hap_paths_cannot_escape_the_run_root(
    hypium_adapter: Any,
    tmp_path: Path,
    kind: str,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    outside = _write(tmp_path / "outside" / "ActsUiTest.hap", b"outside-hap")
    if kind == "parent":
        path = "../outside/ActsUiTest.hap"
    elif kind == "absolute":
        path = str(outside.resolve())
    else:
        link = run_root / "linked-haps"
        link.symlink_to(outside.parent, target_is_directory=True)
        path = "linked-haps/ActsUiTest.hap"
    approved = context["case"]["test_data"]["approved_inputs"]
    for records in (
        raw["execution_evidence"]["hap_artifacts"],
        approved["run"]["hap_artifacts"],
        approved["build"]["hap_artifacts"],
    ):
        records[0]["path"] = path
        records[0]["sha256"] = _sha256_file(outside)
    hap_manifest_path = run_root / HAP_MANIFEST_REL
    hap_manifest = json.loads(
        hap_manifest_path.read_text(encoding="utf-8")
    )
    hap_manifest["hap_artifacts"] = copy.deepcopy(
        approved["run"]["hap_artifacts"]
    )
    _json(hap_manifest_path, hap_manifest)
    hap_manifest_hash = _sha256_file(hap_manifest_path)
    approved["run"]["hap_manifest_sha256"] = hap_manifest_hash
    raw["execution_evidence"]["hap_manifest_sha256"] = hap_manifest_hash
    _artifact_binding(raw, "hap_manifest")["sha256"] = hap_manifest_hash
    build_manifest_path = run_root / BUILD_MANIFEST_REL
    build_manifest = json.loads(
        build_manifest_path.read_text(encoding="utf-8")
    )
    build_manifest["hap_artifacts"] = copy.deepcopy(
        approved["build"]["hap_artifacts"]
    )
    build_manifest["hap_manifest_sha256"] = hap_manifest_hash
    _json(build_manifest_path, build_manifest)
    build_manifest_hash = _sha256_file(build_manifest_path)
    approved["build"]["manifest_sha256"] = build_manifest_hash
    raw["execution_evidence"]["build_manifest_sha256"] = build_manifest_hash
    _artifact_binding(raw, "build_manifest")["sha256"] = build_manifest_hash
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize(
    ("role", "kind"),
    [
        ("result_xml", "parent"),
        ("result_xml", "absolute"),
        ("result_xml", "symlink"),
        ("dump_layout", "parent"),
        ("dump_layout", "absolute"),
        ("dump_layout", "symlink"),
    ],
)
def test_result_xml_and_dump_paths_cannot_escape_the_run_root(
    hypium_adapter: Any,
    tmp_path: Path,
    role: str,
    kind: str,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]
    run_root = Path(context["run_root"])
    if role == "result_xml":
        outside = _write(tmp_path / "outside" / "result.xml", _xdevice_xml())
        if kind == "parent":
            path = "../outside/result.xml"
        elif kind == "absolute":
            path = str(outside.resolve())
        else:
            link = run_root / "linked-result"
            link.symlink_to(outside.parent, target_is_directory=True)
            path = "linked-result/result.xml"
        raw["xml_path"] = path
        raw["execution_evidence"]["xml_path"] = path
        raw["execution_evidence"]["result_backend"]["report_path"] = path
        _artifact_binding(raw, role).update(
            {
                "path": path,
                "sha256": _sha256_file(outside),
            }
        )
        raw["evidence_paths"].append(path)
    else:
        payload = _dump_layout_payload()
        outside = _json(tmp_path / "outside" / "dump.json", payload)
        if kind == "parent":
            path = "../outside/dump.json"
        elif kind == "absolute":
            path = str(outside.resolve())
        else:
            link = run_root / "linked-dump"
            link.symlink_to(outside.parent, target_is_directory=True)
            path = "linked-dump/dump.json"
        raw["dump_layout_path"] = path
        raw["execution_evidence"]["dump_layout_path"] = path
        raw["ui_evidence"]["dump_layout_path"] = path
        capture_path = run_root / CAPTURE_MANIFEST_REL
        capture = json.loads(capture_path.read_text(encoding="utf-8"))
        capture["raw_path"] = path
        capture["raw_sha256"] = _sha256_file(outside)
        _json(capture_path, capture)
        _artifact_binding(raw, role).update(
            {
                "path": path,
                "sha256": _sha256_file(outside),
            }
        )
        _artifact_binding(raw, "capture_manifest")["sha256"] = _sha256_file(
            capture_path
        )
        next(
            item
            for item in raw["attachments"]
            if item["role"] == "dump_layout"
        ).update(
            {
                "path": path,
                "sha256": _sha256_file(outside),
            }
        )
        raw["evidence_paths"].append(path)
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


@pytest.mark.parametrize("attempt", [0, 101, False, True, "2"])
def test_result_attempt_must_be_an_integer_in_one_through_one_hundred(
    hypium_adapter: Any,
    tmp_path: Path,
    attempt: object,
) -> None:
    raw = _raw_result(tmp_path)
    raw["attempt"] = attempt
    _assert_not_passed(
        _assert_result(hypium_adapter.normalize_result(raw))
    )


def test_result_accepts_real_git_available_current_stable_head(
    hypium_adapter: Any,
    tmp_path: Path,
) -> None:
    raw = _bind_real_git_identity(_raw_result(tmp_path))
    repository = raw["execution_context"]["repository"]
    assert repository["git_available"] is True
    assert repository["git_stable"] is True
    assert repository["git_head"] == raw["source_revision"]
    result = _assert_result(hypium_adapter.normalize_result(raw))
    assert result["verdict"] == "passed", result


def test_required_verification_document_uses_the_approved_path() -> None:
    if not VERIFICATION_DOC.is_file():
        pytest.fail(
            "required C13 verification document is missing: "
            f"{VERIFICATION_DOC.relative_to(ROOT).as_posix()}",
            pytrace=False,
        )
    text = VERIFICATION_DOC.read_text(encoding="utf-8")
    for token in (
        "exact-byte",
        "SHA-256",
        "NOT_RUN",
        "CR-V3-1",
        "CR-V3-2",
        "CR-V3-3",
        "CR-V3-4",
        "IM-V3-1",
        "IM-V3-2",
        "MI-V3-1",
    ):
        assert token in text, token


def test_third_review_test_plan_maps_every_v3_finding() -> None:
    if not THIRD_REVIEW_TEST_DOC.is_file():
        pytest.fail(
            f"third-review test plan is missing: {THIRD_REVIEW_TEST_DOC}",
            pytrace=False,
        )
    test_plan = THIRD_REVIEW_TEST_DOC.read_text(encoding="utf-8")
    for finding in THIRD_REVIEW_FINDINGS:
        assert finding in test_plan, finding
    for token in ("RED", "JUnit", "SHA-256", "NOT_RUN"):
        assert token in test_plan, token


DEEPLY_NESTED_JSON_MARKER = "__C13_DEEPLY_NESTED_JSON_MARKER__"
DEEPLY_NESTED_JSON_DEPTH = 50000


def _deeply_nested_json_array(depth: int = DEEPLY_NESTED_JSON_DEPTH) -> str:
    return "[" * depth + "0" + "]" * depth


def _deeply_nested_json_text(value: Any) -> str:
    content = json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )
    marker_literal = json.dumps(DEEPLY_NESTED_JSON_MARKER)
    assert content.count(marker_literal) == 1
    return content.replace(marker_literal, _deeply_nested_json_array())


def _write_deeply_nested_json_mapping(
    path: Path,
    value: Mapping[str, Any],
    key: str,
) -> Path:
    payload = copy.deepcopy(dict(value))
    payload[key] = DEEPLY_NESTED_JSON_MARKER
    return _write(path, _deeply_nested_json_text(payload) + "\n")


def _guard_recursion_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int, list[int]]:
    before = sys.getrecursionlimit()
    attempted_limits: list[int] = []

    def forbid_global_change(limit: int) -> None:
        attempted_limits.append(limit)
        raise AssertionError(
            "C13 deeply nested JSON must not change the global recursion limit"
        )

    monkeypatch.setattr(sys, "setrecursionlimit", forbid_global_change)
    return before, attempted_limits


def _assert_recursion_limit_unchanged(
    before: int,
    attempted_limits: list[int],
) -> None:
    assert attempted_limits == []
    assert sys.getrecursionlimit() == before


def _normalize_deep_json_without_recursion_change(
    hypium_adapter: Any,
    raw: Mapping[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    before, attempted_limits = _guard_recursion_limit(monkeypatch)
    result = _normalize_without_exception(hypium_adapter, raw)
    _assert_recursion_limit_unchanged(before, attempted_limits)
    return result


@pytest.mark.parametrize(
    ("source", "expected_reason"),
    [
        ("probe", "hypium_plan_context_stale"),
        ("route", "hypium_plan_context_stale"),
        ("devices", "hypium_xdevice_result_devices_invalid"),
        ("dump-layout", "hypium_dump_layout_malformed"),
    ],
)
def test_result_rejects_deeply_nested_json_without_global_limit_change(
    hypium_adapter: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    expected_reason: str,
) -> None:
    raw = _raw_result(tmp_path)
    context = raw["execution_context"]

    if source == "probe":
        probe_path = Path(context["probe_path"])
        _write_deeply_nested_json_mapping(
            probe_path,
            context["repository"],
            "_c13_deeply_nested_json",
        )
        context["route_decision"]["source_probe_sha256"] = _sha256_file(
            probe_path
        )
        _json(
            Path(context["route_decision_path"]),
            context["route_decision"],
        )
    elif source == "route":
        _write_deeply_nested_json_mapping(
            Path(context["route_decision_path"]),
            context["route_decision"],
            "_c13_deeply_nested_json",
        )
    elif source == "devices":
        devices = [
            {
                "sn": DEVICE_SN,
                "model": "controlled",
                "platform": "OpenHarmony",
                "_c13_deeply_nested_json": DEEPLY_NESTED_JSON_MARKER,
            }
        ]
        _replace_result_xml(
            raw,
            _xdevice_xml(devices=_deeply_nested_json_text(devices)),
        )
    else:
        run_root = Path(context["run_root"])
        dump_path = run_root / DUMP_LAYOUT_REL
        payload = json.loads(dump_path.read_text(encoding="utf-8"))
        _write_deeply_nested_json_mapping(
            dump_path,
            payload,
            "_c13_deeply_nested_json",
        )
        dump_hash = _sha256_file(dump_path)
        _artifact_binding(raw, "dump_layout")["sha256"] = dump_hash
        next(
            item
            for item in raw["attachments"]
            if item["role"] == "dump_layout"
        )["sha256"] = dump_hash
        capture_path = run_root / CAPTURE_MANIFEST_REL
        capture = json.loads(capture_path.read_text(encoding="utf-8"))
        capture["raw_sha256"] = dump_hash
        _json(capture_path, capture)
        capture_hash = _sha256_file(capture_path)
        _artifact_binding(raw, "capture_manifest")["sha256"] = capture_hash
        next(
            item
            for item in raw["attachments"]
            if item["role"] == "capture_manifest"
        )["sha256"] = capture_hash

    result = _normalize_deep_json_without_recursion_change(
        hypium_adapter,
        raw,
        monkeypatch,
    )
    _assert_not_passed(result)
    assert result["reason_code"] == expected_reason, result


def test_json_file_mapping_rejects_deeply_nested_json_without_global_limit_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module(ADAPTER_MODULE)
    path = _write_deeply_nested_json_mapping(
        tmp_path / "deep-manifest.json",
        {"manifest_kind": "c13_test"},
        "_c13_deeply_nested_json",
    )
    before, attempted_limits = _guard_recursion_limit(monkeypatch)

    value = module._json_file_mapping(path)

    _assert_recursion_limit_unchanged(before, attempted_limits)
    assert value is None


TENTH_REVIEW_COORDINATE_JSON_DEPTH = 991


def _tenth_review_json_loadable_deep_coordinate() -> object:
    text = (
        "[" * TENTH_REVIEW_COORDINATE_JSON_DEPTH
        + "0"
        + "]" * TENTH_REVIEW_COORDINATE_JSON_DEPTH
    )
    outcome: dict[str, object] = {}

    def decode() -> None:
        try:
            outcome["value"] = json.loads(text)
        except BaseException as exc:
            outcome["error"] = exc

    # pytest's own stack consumes part of the decoder's recursion budget.
    decoder = threading.Thread(target=decode)
    decoder.start()
    decoder.join()
    error = outcome.get("error")
    if isinstance(error, BaseException):
        raise error
    assert "value" in outcome
    return outcome["value"]


@pytest.mark.parametrize(
    ("coordinate", "invalid_prefix"),
    [
        ("case_id", "INVALID_CASE_"),
        ("contract_id", "INVALID_CONTRACT_"),
        ("vector_id", "INVALID_VECTOR_"),
    ],
)
def test_tenth_review_normalize_rejects_json_loadable_deep_coordinate(
    hypium_adapter: Any,
    monkeypatch: pytest.MonkeyPatch,
    coordinate: str,
    invalid_prefix: str,
) -> None:
    raw = {
        "case_id": CASE_ID,
        "contract_id": CONTRACT_ID,
        "vector_id": VECTOR_ID,
        "side": "single",
        "level": "L0",
        "attempt": 1,
    }
    raw[coordinate] = _tenth_review_json_loadable_deep_coordinate()

    result = _normalize_deep_json_without_recursion_change(
        hypium_adapter,
        raw,
        monkeypatch,
    )

    _assert_not_passed(result)
    assert result["reason_code"] == "hypium_result_coordinates_malformed"
    assert result[coordinate].startswith(invalid_prefix)
    assert len(result[coordinate]) == len(invalid_prefix) + 16


def test_tenth_review_ordinary_invalid_coordinates_keep_existing_identifiers(
    hypium_adapter: Any,
) -> None:
    raw = {
        "case_id": ["ordinary-invalid-case"],
        "contract_id": {"bad": True},
        "vector_id": 12345,
        "side": "single",
        "level": "L0",
        "attempt": 1,
    }

    result = _assert_result(hypium_adapter.normalize_result(raw))

    assert result["verdict"] == "blocked"
    assert result["reason_code"] == "hypium_result_coordinates_malformed"
    assert result["case_id"] == "INVALID_CASE_f1e2dcb417517388"
    assert result["contract_id"] == "INVALID_CONTRACT_ee268a71b05de985"
    assert result["vector_id"] == "INVALID_VECTOR_5994471abb01112a"


ELEVENTH_REVIEW_OVERSIZED_INTEGER = 10**5000
ELEVENTH_REVIEW_LONG_PATH_STATUS_COMMAND = (
    "git -c core.longpaths=true status --short --branch"
)


@pytest.mark.parametrize(
    ("coordinate", "invalid_prefix"),
    [
        ("case_id", "INVALID_CASE_"),
        ("contract_id", "INVALID_CONTRACT_"),
        ("vector_id", "INVALID_VECTOR_"),
    ],
)
def test_eleventh_review_normalize_rejects_oversized_integer_coordinate(
    hypium_adapter: Any,
    coordinate: str,
    invalid_prefix: str,
) -> None:
    raw = {
        "case_id": CASE_ID,
        "contract_id": CONTRACT_ID,
        "vector_id": VECTOR_ID,
        "side": "single",
        "level": "L0",
        "attempt": 1,
    }
    raw[coordinate] = ELEVENTH_REVIEW_OVERSIZED_INTEGER

    result = _normalize_without_exception(hypium_adapter, raw)

    assert result["verdict"] == "blocked", result
    assert result["failure_class"] is None, result
    assert result["reason_code"] == "hypium_result_coordinates_malformed"
    assert result[coordinate].startswith(invalid_prefix), result
    assert re.fullmatch(
        re.escape(invalid_prefix) + r"[0-9a-f]{16}",
        result[coordinate],
    ), result


def test_eleventh_review_ordinary_small_integer_identifier_is_unchanged(
    hypium_adapter: Any,
) -> None:
    raw = {
        "case_id": CASE_ID,
        "contract_id": CONTRACT_ID,
        "vector_id": 12345,
        "side": "single",
        "level": "L0",
        "attempt": 1,
    }

    result = _normalize_without_exception(hypium_adapter, raw)

    assert result["verdict"] == "blocked", result
    assert result["reason_code"] == "hypium_result_coordinates_malformed"
    assert result["case_id"] == CASE_ID
    assert result["contract_id"] == CONTRACT_ID
    assert result["vector_id"] == "INVALID_VECTOR_5994471abb01112a"


@pytest.mark.parametrize(
    ("field", "forged_value"),
    [
        ("source_root", "/forged/openharmony"),
        ("source_host", "192.0.2.44"),
    ],
)
def test_eleventh_review_adapter_rejects_forged_reference_origin(
    hypium_adapter: Any,
    tmp_path: Path,
    field: str,
    forged_value: str,
) -> None:
    raw = _raw_result(tmp_path)
    root = _context_repository_root(raw["execution_context"])
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance[field] = forged_value
    _json(provenance_path, provenance)

    result = _normalize_without_exception(hypium_adapter, raw)

    _assert_not_passed(result)
    assert (
        result["reason_code"]
        == "hypium_unknown_reference_identity_conflict"
    ), result


def test_eleventh_review_verification_records_long_path_status_command() -> None:
    assert VERIFICATION_DOC.is_file(), VERIFICATION_DOC
    text = VERIFICATION_DOC.read_text(encoding="utf-8")
    normalized = " ".join(text.split())

    assert ELEVENTH_REVIEW_LONG_PATH_STATUS_COMMAND in normalized
    assert "not a repository or system configuration change" in (
        normalized.casefold()
    )
    assert "empty change output" in normalized.casefold()
    assert "263-character" in normalized
    assert "git config core.longpaths" not in normalized.casefold()
    assert "git config --global core.longpaths" not in normalized.casefold()
    assert "git config --system core.longpaths" not in normalized.casefold()
