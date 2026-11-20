from __future__ import annotations

import copy
import hashlib
import importlib
import inspect
import json
import os
import re
import subprocess
from dataclasses import dataclass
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
from autotest_workflow.contracts.loader import load_document
from autotest_workflow.contracts.validation import get_schema_repository
from autotest_workflow.routing.rules import (
    ADAPTER_RULES_BY_ID,
    confidence_for,
)


pytestmark = pytest.mark.integration


ROOT = Path(__file__).resolve().parents[2]
PILOT_ROOT = ROOT / "docs" / "testing" / "pilots" / "h264-baseline"
DESIGN_PATH = PILOT_ROOT / "design_interface.yaml"
TEST_CASES_PATH = PILOT_ROOT / "test_cases.yaml"
ROUTE_PATH = PILOT_ROOT / "route_decision.json"
PROBE_PATH = (
    ROOT
    / ".hi-super-dev"
    / "sdd"
    / "evidence"
    / "2026-11-20"
    / "c07"
    / "pilot-final"
    / "real-pytest-probe.json"
)
ADAPTER_PATH = (
    ROOT / "autotest_workflow" / "adapters" / "pytest_adapter.py"
)
ADAPTER_MODULE = "autotest_workflow.adapters.pytest_adapter"
REVIEW_FIX_ROOT = (
    ROOT
    / ".hi-super-dev"
    / "sdd"
    / "evidence"
    / "2026-11-20"
    / "c09"
    / "review-fix"
)
PLAN_RUN_ROOT = REVIEW_FIX_ROOT / "plan-run-root"

CASE_ID = "TC_GUI_043"
UNIQUE_NODE = (
    "cases_pytest/test_h264_decode.py::"
    "TestH264DecodeSample1::test_01_baseline_decode_ok"
)
TARGET_COMMIT = "39d3555490698cf3c43e8dc67d54e31743d6036a"
EXPECTED_HASHES = {
    "design": "55f17ab3af902cf64e7eab9867f85ee33239040c961f53d04d3c6e8312736dc1",
    "test_cases": "59fbbb2869e0824757875a16870269aaf8e28b764529160492ddf028be00ca78",
    "probe": "b08c14cd1c5572847c5aec6c75665f5af47e8c68491cc75ef410965d576048d8",
    "route": "a277e15ff142334944a0ac332da66d01825c3f48decb42be5475a088a885ccb1",
}
EXPECTED_FIXTURES = {
    "serial_command",
    "serial_read_until",
    "nfs_mount",
    "clean_buffer",
    "h264_config",
}
RAW_RUN_ID = "RUN-C09-TC-GUI-043"
RAW_STARTED_AT = "2026-11-20T10:00:00Z"
RAW_FINISHED_AT = "2026-11-20T10:00:10Z"
RAW_ENVIRONMENT_FINGERPRINT = "f" * 64
RAW_CONTRACT_ID = "CTR-C09-H264"
RAW_VECTOR_ID = "VEC-GUI-043-BASELINE"
RAW_BUILD_ID = "BUILD-CV610-C09-REVIEW"
RAW_SAMPLE_BINARY = "sample_tinyh264_dec"
RAW_DEVICE_ID_MASKED = "CV610-****-0043"
SOURCE_BINDING_KEYS = {
    "source_design_sha256",
    "source_test_cases_sha256",
    "source_probe_sha256",
    "source_route_sha256",
}
REQUIRED_INPUT_CODES = {
    "approved_python_environment",
    "pytest_runner_environment",
    "target_dependency_serial",
    "target_dependency_fw_pytest",
    "target_dependency_base_utils",
    "approved_serial_config",
    "run_output_root",
    "fixture_node_provenance",
    "l3_build_evidence",
    "l3_sample_binary_hash",
    "l3_input_bitstream_hash",
    "l3_device_serial_nfs_authorization",
    "l3_teardown_evidence",
}


@dataclass(frozen=True)
class RealInputs:
    design: dict[str, Any]
    test_cases: dict[str, Any]
    probe: dict[str, Any]
    route: dict[str, Any]
    current_repository_head: str
    current_repository_status_digest: str

    @property
    def case(self) -> dict[str, Any]:
        return copy.deepcopy(self.design["test_cases"][0])

    @property
    def route_case(self) -> dict[str, Any]:
        return copy.deepcopy(self.route["cases"][0])

    @property
    def capability(self) -> dict[str, Any]:
        matches = [
            item
            for item in self.probe["capabilities"]
            if item.get("adapter_id") == "pytest"
        ]
        assert len(matches) == 1, matches
        return copy.deepcopy(matches[0])

    @property
    def repository_root(self) -> Path:
        return Path(self.probe["repository"]["resolved_path"])


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _normalized_sha256_file(path: Path) -> str:
    text = path.read_bytes().decode("utf-8-sig", errors="strict")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return _sha256_bytes(normalized.encode("utf-8"))


def _git_head(repository: Path) -> str:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repository,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr.decode(
        "utf-8",
        errors="replace",
    )
    return completed.stdout.decode("ascii").strip()


def _load_pytest_adapter_class() -> type[Any]:
    if not ADAPTER_PATH.is_file():
        pytest.fail(
            "production-missing: "
            "autotest_workflow/adapters/pytest_adapter.py does not exist",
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
    adapter_class = getattr(module, "PytestAdapter", None)
    if adapter_class is None:
        pytest.fail(
            "production-missing: PytestAdapter is not exported",
            pytrace=False,
        )
    return adapter_class


@pytest.fixture(scope="session")
def real_inputs() -> RealInputs:
    probe = json.loads(PROBE_PATH.read_text(encoding="utf-8"))
    current_head = _git_head(Path(probe["repository"]["resolved_path"]))
    assert current_head == TARGET_COMMIT
    return RealInputs(
        design=load_document(DESIGN_PATH),
        test_cases=load_document(TEST_CASES_PATH),
        probe=probe,
        route=json.loads(ROUTE_PATH.read_text(encoding="utf-8")),
        current_repository_head=current_head,
        current_repository_status_digest=_status_digest(
            Path(probe["repository"]["resolved_path"])
        ),
    )


@pytest.fixture(scope="session", autouse=True)
def prepare_plan_run_root() -> Path:
    PLAN_RUN_ROOT.mkdir(parents=True, exist_ok=True)
    return PLAN_RUN_ROOT


@pytest.fixture
def pytest_adapter() -> Any:
    return _load_pytest_adapter_class()()


def _execution_context(
    inputs: RealInputs,
    *,
    run_root: Path | None = None,
    route_decision: Mapping[str, Any] | None = None,
    route_decision_path: Path | None = None,
    probe_path: Path | None = None,
    repository: Mapping[str, Any] | None = None,
    capability: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    decision = copy.deepcopy(
        dict(route_decision) if route_decision is not None else inputs.route
    )
    route_case = copy.deepcopy(decision["cases"][0])
    selected_repository = copy.deepcopy(
        dict(repository) if repository is not None else inputs.probe
    )
    selected_capability = copy.deepcopy(
        dict(capability)
        if capability is not None
        else _probe_capability(selected_repository)
    )
    return {
        "case": inputs.case,
        "route_kind": route_case["route_kind"],
        "route": route_case["route"],
        "routes_by_side": route_case["routes_by_side"],
        "comparison": route_case["comparison"],
        "route_decision": decision,
        "route_decision_path": str(route_decision_path or ROUTE_PATH),
        "probe_path": str(probe_path or PROBE_PATH),
        "current_repository_head": inputs.current_repository_head,
        "current_repository_status_digest": (
            inputs.current_repository_status_digest
        ),
        "run_root": str(run_root or PLAN_RUN_ROOT),
        "capability": selected_capability,
        "repository": selected_repository,
    }


def _semantic_text(value: object) -> str:
    rendered = json.dumps(value, ensure_ascii=True, sort_keys=True)
    rendered = rendered.casefold()
    return re.sub(r"[^a-z0-9]+", " ", rendered)


def _has_any(value: object, tokens: Sequence[str]) -> bool:
    text = _semantic_text(value)
    return any(
        re.search(
            rf"(?<![a-z0-9])"
            rf"{re.escape(re.sub(r"[^a-z0-9]+", " ", token.casefold()).strip())}"
            rf"(?![a-z0-9])",
            text,
        )
        for token in tokens
    )


def _contains_subsequence(values: Sequence[str], expected: Sequence[str]) -> bool:
    if not expected:
        return True
    position = 0
    for value in values:
        if value == expected[position]:
            position += 1
            if position == len(expected):
                return True
    return False


def _required_keys(typed_dict: type[Any]) -> set[str]:
    return set(typed_dict.__required_keys__)


def _assert_string_list(value: object) -> None:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)


def _assert_verification_step(step: object) -> dict[str, Any]:
    assert isinstance(step, dict), step
    assert _required_keys(VerificationStep) <= set(step), step
    assert isinstance(step["step_id"], str) and step["step_id"]
    assert step["level"] in {"L0", "L1", "L2", "L3"}
    _assert_string_list(step["argv"])
    assert all("\n" not in item and "\r" not in item for item in step["argv"])
    assert isinstance(step["cwd"], str)
    assert isinstance(step["timeout_seconds"], int)
    assert 1 <= step["timeout_seconds"] <= 300
    _assert_string_list(step["preconditions"])
    _assert_string_list(step["artifacts"])
    assert isinstance(step["env"], dict)
    assert all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in step["env"].items()
    )
    assert isinstance(step["on_missing"], str) and step["on_missing"]
    return step


def _step_for_level(plan: Sequence[Mapping[str, Any]], level: str) -> dict[str, Any]:
    matches = [dict(step) for step in plan if step.get("level") == level]
    assert len(matches) == 1, plan
    return matches[0]


def _assert_adapter_result_schema(result: object) -> dict[str, Any]:
    assert isinstance(result, dict), result
    errors = get_schema_repository().errors(
        "adapter-result-1.0.schema.json",
        result,
    )
    assert errors == [], [
        (
            "/" + "/".join(str(part) for part in error.absolute_path),
            str(error.validator),
            str(error.message),
        )
        for error in errors
    ]
    assert _required_keys(AdapterResultRequired) <= set(result), result
    return result


def _assert_not_passed(
    result: Mapping[str, Any],
    *,
    reason_tokens: Sequence[str] = (),
) -> None:
    assert result["verdict"] != "passed", result
    if reason_tokens:
        reasons = [
            str(result.get("reason_code") or ""),
            str(result.get("observed") or ""),
            str(result.get("failure_class") or ""),
        ]
        assert _has_any(reasons, reason_tokens), result


def _write_run_file(path: Path, content: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8", newline="\n")
    else:
        path.write_bytes(content)
    return path


def _actual_source_hashes() -> dict[str, str]:
    hashes = {
        "source_design_sha256": _sha256_file(DESIGN_PATH),
        "source_test_cases_sha256": _normalized_sha256_file(TEST_CASES_PATH),
        "source_probe_sha256": _sha256_file(PROBE_PATH),
        "source_route_sha256": _sha256_file(ROUTE_PATH),
    }
    assert hashes["source_design_sha256"] == EXPECTED_HASHES["design"]
    assert hashes["source_test_cases_sha256"] == EXPECTED_HASHES["test_cases"]
    assert hashes["source_probe_sha256"] == EXPECTED_HASHES["probe"]
    assert hashes["source_route_sha256"] == EXPECTED_HASHES["route"]
    return hashes


def _source_binding(hashes: Mapping[str, str]) -> dict[str, dict[str, str]]:
    return {
        key: {
            "expected": hashes[key],
            "observed": hashes[key],
        }
        for key in sorted(SOURCE_BINDING_KEYS)
    }


def _file_record(path: Path) -> dict[str, str]:
    assert path.is_file(), path
    return {
        "path": str(path),
        "sha256": _sha256_file(path),
    }


def _strict_artifact_records(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "stdout": _file_record(Path(raw["stdout_path"])),
        "stderr": _file_record(Path(raw["stderr_path"])),
        "junit": _file_record(Path(raw["xml_path"])),
    }


def _strict_events(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    attachments = raw.get("attachments")
    serial_paths = [
        Path(item["path"])
        for item in attachments
        if isinstance(item, Mapping)
        and item.get("kind") == "serial_log"
        and isinstance(item.get("path"), str)
        and Path(str(item["path"])).is_file()
    ]
    stdout_path = Path(raw["stdout_path"])
    output = raw["execution_evidence"]["output"]
    output_path = Path(output["path"])
    teardown = raw["execution_evidence"]["teardown"]
    teardown_path = Path(teardown["evidence_path"])
    return [
        {
            "sequence": 1,
            "phase": "setup",
            "status": "succeeded",
            "evidence": [
                _file_record(path)
                for path in serial_paths
            ],
        },
        {
            "sequence": 2,
            "phase": "decode",
            "status": "succeeded",
            "evidence": [
                _file_record(stdout_path),
                _file_record(output_path),
            ],
        },
        {
            "sequence": 3,
            "phase": "teardown",
            "status": "succeeded",
            "evidence": [_file_record(teardown_path)],
        },
    ]


def _write_strict_run_manifest(
    raw: dict[str, Any],
    inputs: RealInputs,
    *,
    manifest_path: Path | None = None,
) -> Path:
    run_root = Path(raw["execution_context"]["run_root"]).resolve()
    target = (manifest_path or (run_root / "run-manifest.json")).resolve()
    execution_evidence = raw["execution_evidence"]
    artifacts = _strict_artifact_records(raw)
    events = _strict_events(raw)
    execution_evidence["artifacts"] = copy.deepcopy(artifacts)
    execution_evidence["events"] = copy.deepcopy(events)
    output = copy.deepcopy(execution_evidence["output"])
    payload = {
        "schema_version": "1.0",
        "run_id": RAW_RUN_ID,
        "case_id": raw["execution_context"]["case"]["id"],
        "argv": copy.deepcopy(raw["argv"]),
        "cwd": raw["cwd"],
        "started_at": raw["started_at"],
        "finished_at": raw["finished_at"],
        "source_revision": raw["source_revision"],
        "environment_fingerprint": raw["environment_fingerprint"],
        "source_bindings": copy.deepcopy(execution_evidence["binding"]),
        "artifacts": artifacts,
        "events": events,
        "output": output,
        "serial_attachments": copy.deepcopy(raw["attachments"]),
    }
    _write_run_file(
        target,
        json.dumps(
            payload,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    execution_evidence["run_manifest"] = _file_record(target)
    evidence_paths = [
        raw["stdout_path"],
        raw["stderr_path"],
        raw["xml_path"],
        output["path"],
        target,
    ]
    for attachment in raw["attachments"]:
        if isinstance(attachment, Mapping) and isinstance(
            attachment.get("path"),
            str,
        ):
            evidence_paths.append(attachment["path"])
    for group_name, path_key in (
        ("build", "evidence_path"),
        ("input", "evidence_path"),
        ("sample", "evidence_path"),
        ("config", "serial_config_path"),
        ("authorization", "evidence_path"),
        ("teardown", "evidence_path"),
    ):
        group = execution_evidence.get(group_name)
        if isinstance(group, Mapping) and isinstance(group.get(path_key), str):
            evidence_paths.append(group[path_key])
    raw["evidence_paths"] = list(dict.fromkeys(str(path) for path in evidence_paths))
    return target


def _refresh_strict_evidence(raw: dict[str, Any], inputs: RealInputs) -> Path:
    execution_evidence = raw["execution_evidence"]
    for attachment in raw.get("attachments", []):
        if not isinstance(attachment, dict):
            continue
        path = attachment.get("path")
        if isinstance(path, str) and Path(path).is_file():
            attachment["sha256"] = _sha256_file(Path(path))
    for group_name, path_key in (
        ("build", "evidence_path"),
        ("input", "evidence_path"),
        ("sample", "evidence_path"),
        ("config", "serial_config_path"),
        ("authorization", "evidence_path"),
        ("teardown", "evidence_path"),
    ):
        group = execution_evidence.get(group_name)
        if not isinstance(group, dict):
            continue
        path = group.get(path_key)
        if isinstance(path, str) and Path(path).is_file():
            group["sha256"] = _sha256_file(Path(path))
    output = execution_evidence["output"]
    output_path = Path(output["path"])
    if output_path.is_file():
        size = output_path.stat().st_size
        digest = _sha256_file(output_path)
        output["size_bytes"] = size
        output["sha256"] = digest
        output["device_size_bytes"] = size
        output["device_sha256"] = digest
    return _write_strict_run_manifest(raw, inputs)


def _raw_result(
    tmp_path: Path,
    inputs: RealInputs,
    *,
    adapter_classification: Mapping[str, Any] | None,
    create_evidence: bool = True,
    exit_code: int | None = 0,
    level: Any = "L3",
    attempt: int = 1,
    contract_id: str = RAW_CONTRACT_ID,
    vector_id: str = RAW_VECTOR_ID,
    side: Any = "single",
    run_root: Path | None = None,
    archive_filename: str = "out_043.yuv",
    device_path: str = "/tmp/out_043.yuv",
) -> dict[str, Any]:
    run_dir = (run_root or (tmp_path / "run")).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    context = _execution_context(inputs, run_root=run_dir)
    controlled_repository = run_dir / "controlled-repository"
    controlled_repository.mkdir(parents=True, exist_ok=True)
    stdout_path = run_dir / "logs" / "pytest.stdout.log"
    stderr_path = run_dir / "logs" / "pytest.stderr.log"
    xml_path = run_dir / "reports" / "TC_GUI_043.junit.xml"
    archive_path = run_dir / "artifacts" / archive_filename
    build_evidence = run_dir / "evidence" / "build.txt"
    input_bitstream = run_dir / "inputs" / inputs.case["test_data"]["input_bitstream"]
    sample_binary = run_dir / "bin" / RAW_SAMPLE_BINARY
    serial_config = run_dir / "config" / "approved-serial-config.yaml"
    teardown_evidence = run_dir / "logs" / "teardown.log"
    serial_attachment = run_dir / "logs" / "serial-setup.log"
    authorization_evidence = run_dir / "evidence" / "l3-authorization.json"
    if create_evidence:
        _write_run_file(
            stdout_path,
            "collected 1 item\n"
            "1 passed\n"
            "SETUP_EXIT:0\n"
            "T043_EXIT:0\n"
            "T043_YUV:OK\n"
            "TEARDOWN_OK\n",
        )
        _write_run_file(stderr_path, b"")
        _write_run_file(
            xml_path,
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<testsuite name="pytest" tests="1" failures="0" errors="0" skipped="0">'
            '<testcase classname="TestH264DecodeSample1" '
            'name="test_01_baseline_decode_ok" />'
            "</testsuite>\n",
        )
        _write_run_file(archive_path, b"CURRENT-RUN-YUV" * 128)
        _write_run_file(build_evidence, RAW_BUILD_ID + "\n")
        _write_run_file(input_bitstream, b"BASELINE-H264-INPUT\n")
        _write_run_file(sample_binary, b"CV610-TINYH264-BINARY\n")
        _write_run_file(
            serial_config,
            "schema_version: '1.0'\n"
            "serial:\n"
            "  baudrate: 115200\n"
            "  approved: true\n",
        )
        _write_run_file(teardown_evidence, "TEARDOWN_OK\n")
        device_observation = (
            "SETUP_EXIT:0\n"
            "T043_EXIT:0\n"
            "T043_YUV:OK\n"
            f"DEVICE_PATH:{device_path}\n"
            f"DEVICE_SIZE:{archive_path.stat().st_size}\n"
            f"DEVICE_SHA256:{_sha256_file(archive_path)}\n"
            "TEARDOWN_OK\n"
        )
        _write_run_file(serial_attachment, device_observation)
        _write_run_file(
            authorization_evidence,
            '{"device": true, "serial": true, "nfs": true}\n',
        )

    source_hashes = _actual_source_hashes()
    output = {
        "kind": "yuv",
        "path": str(archive_path),
        "device_path": device_path,
        "archive_filename": archive_path.name,
        "existed_before": False,
        "exists_after": True,
        "size_bytes": archive_path.stat().st_size if archive_path.is_file() else 0,
        "sha256": _sha256_file(archive_path) if archive_path.is_file() else None,
        "device_size_bytes": archive_path.stat().st_size if archive_path.is_file() else 0,
        "device_sha256": _sha256_file(archive_path) if archive_path.is_file() else None,
        "produced_by_run": True,
        "run_id": RAW_RUN_ID,
        "observed_at": RAW_FINISHED_AT,
    }
    raw = {
        "execution_context": context,
        "contract_id": contract_id,
        "vector_id": vector_id,
        "side": side,
        "level": level,
        "attempt": attempt,
        "argv": [
            "python",
            "-B",
            "-m",
            "pytest",
            UNIQUE_NODE,
            "-m",
            "serial_test",
            "--serial-config",
            "config/approved-serial-config.yaml",
            "-p",
            "no:cacheprovider",
        ],
        "cwd": str(controlled_repository),
        "exit_code": exit_code,
        "started_at": RAW_STARTED_AT,
        "finished_at": RAW_FINISHED_AT,
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
        "xml_path": str(xml_path),
        "evidence_paths": [
            str(stdout_path),
            str(stderr_path),
            str(xml_path),
        ],
        "source_revision": TARGET_COMMIT,
        "environment_fingerprint": RAW_ENVIRONMENT_FINGERPRINT,
        "expected": "TC_GUI_043 produces a non-empty current-run YUV archive",
        "observed": "The L3 run produced and archived out_043.yuv",
        "attachments": [
            {
                "kind": "serial_log",
                "path": str(serial_attachment),
                "sha256": (
                    _sha256_file(serial_attachment)
                    if serial_attachment.is_file()
                    else None
                ),
                "metadata": {"phase": "setup"},
            }
        ],
        "device_id_masked": RAW_DEVICE_ID_MASKED,
        "retry_count": 0,
        "adapter_classification": copy.deepcopy(
            adapter_classification
            or {
                "kind": "not_run",
                "reason_code": "raw_evidence_missing",
            }
        ),
        "execution_evidence": {
            "run_id": RAW_RUN_ID,
            "cleanup": {
                "requested": True,
                "confirmed": True,
            },
            "binding": _source_binding(source_hashes),
            "build": {
                "build_id": RAW_BUILD_ID,
                "evidence_path": str(build_evidence),
                "sha256": (
                    _sha256_file(build_evidence)
                    if build_evidence.is_file()
                    else None
                ),
            },
            "input": {
                "bitstream": inputs.case["test_data"]["input_bitstream"],
                "evidence_path": str(input_bitstream),
                "sha256": (
                    _sha256_file(input_bitstream)
                    if input_bitstream.is_file()
                    else None
                ),
            },
            "sample": {
                "binary": RAW_SAMPLE_BINARY,
                "evidence_path": str(sample_binary),
                "sha256": (
                    _sha256_file(sample_binary)
                    if sample_binary.is_file()
                    else None
                ),
            },
            "config": {
                "serial_config_path": str(serial_config),
                "sha256": (
                    _sha256_file(serial_config)
                    if serial_config.is_file()
                    else None
                ),
            },
            "authorization": {
                "device": True,
                "serial": True,
                "nfs": True,
                "evidence_path": str(authorization_evidence),
                "sha256": (
                    _sha256_file(authorization_evidence)
                    if authorization_evidence.is_file()
                    else None
                ),
            },
            "teardown": {
                "attempted": True,
                "succeeded": True,
                "evidence_path": str(teardown_evidence),
                "sha256": (
                    _sha256_file(teardown_evidence)
                    if teardown_evidence.is_file()
                    else None
                ),
            },
            "output": output,
        },
    }
    if create_evidence:
        _write_strict_run_manifest(raw, inputs)
    else:
        raw["evidence_paths"] = []
    return raw


def _add_yuv_evidence(
    raw: dict[str, Any],
    output_path: Path,
    *,
    existed_before: bool,
    exists_after: bool,
    produced_by_run: bool,
    run_id: str = RAW_RUN_ID,
) -> dict[str, Any]:
    size_bytes = output_path.stat().st_size if output_path.exists() else 0
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not output_path.exists():
        output_path.write_bytes(b"YUV-CONTENT")
        size_bytes = output_path.stat().st_size
    raw["execution_evidence"]["output"] = {
        "kind": "yuv",
        "path": str(output_path),
        "device_path": "/tmp/out_043.yuv",
        "archive_filename": output_path.name,
        "existed_before": existed_before,
        "exists_after": exists_after,
        "size_bytes": size_bytes,
        "sha256": _sha256_file(output_path) if output_path.exists() else None,
        "device_size_bytes": size_bytes,
        "device_sha256": (
            _sha256_file(output_path) if output_path.exists() else None
        ),
        "produced_by_run": produced_by_run,
        "run_id": run_id,
        "observed_at": RAW_FINISHED_AT,
    }
    raw["evidence_paths"].append(str(output_path))
    return raw


def _mutate_case(
    inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    case = inputs.case
    mutation(case)
    return case


def _mutate_probe(
    inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    probe = copy.deepcopy(inputs.probe)
    mutation(probe)
    return probe


def _probe_capability(probe: Mapping[str, Any]) -> dict[str, Any]:
    matches = [
        item
        for item in probe.get("capabilities", [])
        if isinstance(item, Mapping) and item.get("adapter_id") == "pytest"
    ]
    assert len(matches) == 1, matches
    return copy.deepcopy(dict(matches[0]))


def _context_with_probe(
    inputs: RealInputs,
    probe: Mapping[str, Any],
) -> dict[str, Any]:
    return _execution_context(inputs, repository=probe)


def _write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    return _write_run_file(
        path,
        json.dumps(
            payload,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )


def _context_with_route(
    inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    route = copy.deepcopy(inputs.route)
    mutation(route)
    route_path = _write_json(tmp_path / "route_decision.json", route)
    run_root = tmp_path / "run"
    run_root.mkdir(parents=True, exist_ok=True)
    return _execution_context(
        inputs,
        run_root=run_root,
        route_decision=route,
        route_decision_path=route_path,
    )


def _crlf_contract_context(
    inputs: RealInputs,
    tmp_path: Path,
) -> dict[str, Any]:
    bundle = tmp_path / "bundle"
    bundle.mkdir(parents=True, exist_ok=True)
    design_copy = bundle / DESIGN_PATH.name
    design_copy.write_bytes(DESIGN_PATH.read_bytes())
    test_cases_text = TEST_CASES_PATH.read_bytes().decode("utf-8-sig")
    test_cases_copy = bundle / TEST_CASES_PATH.name
    test_cases_copy.write_bytes(
        b"\xef\xbb\xbf"
        + test_cases_text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\r\n")
        .encode("utf-8")
    )
    probe = copy.deepcopy(inputs.probe)
    probe["source_design_path"] = str(design_copy)
    probe["source_test_cases_path"] = str(test_cases_copy)
    probe["source_design_sha256"] = _sha256_file(design_copy)
    probe["source_test_cases_sha256"] = _normalized_sha256_file(test_cases_copy)
    probe_path = _write_json(bundle / "real-pytest-probe.json", probe)
    route = copy.deepcopy(inputs.route)
    route["source_design_sha256"] = probe["source_design_sha256"]
    route["source_test_cases_sha256"] = probe["source_test_cases_sha256"]
    route["source_test_cases_path"] = test_cases_copy.name
    route["source_probe_sha256"] = _sha256_file(probe_path)
    route_path = _write_json(bundle / "route_decision.json", route)
    run_root = tmp_path / "run"
    run_root.mkdir(parents=True, exist_ok=True)
    return _execution_context(
        inputs,
        run_root=run_root,
        route_decision=route,
        route_decision_path=route_path,
        probe_path=probe_path,
        repository=probe,
    )


def _status_digest(repository: Path) -> str:
    completed = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z"],
        cwd=repository,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr.decode(
        "utf-8",
        errors="replace",
    )
    records = sorted(item for item in completed.stdout.split(b"\x00") if item)
    return _sha256_bytes(b"\x00".join(records))


def test_adapter_is_stateless_and_constructs_without_arguments(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    second = _load_pytest_adapter_class()()
    first_match = pytest_adapter.match(real_inputs.case, real_inputs.probe)
    second_match = second.match(real_inputs.case, real_inputs.probe)
    assert first_match == second_match
    assert first_match["matched"] is True


def test_adapter_exposes_exact_six_protocol_methods(pytest_adapter: Any) -> None:
    expected_parameters = {
        "match": ("case", "repository"),
        "probe": ("repository",),
        "required_inputs": ("case",),
        "implementation_rules": (),
        "verification_plan": ("case",),
        "normalize_result": ("raw",),
    }
    for name, expected in expected_parameters.items():
        method = getattr(pytest_adapter, name)
        assert callable(method)
        signature = inspect.signature(method)
        actual = tuple(
            parameter.name
            for parameter in signature.parameters.values()
            if parameter.kind
            in {
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            }
        )
        assert actual == expected, (name, actual, signature)


def test_match_returns_typed_match_and_uses_deterministic_confidence(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.match(real_inputs.case, real_inputs.probe)
    assert isinstance(result, dict)
    assert _required_keys(AdapterMatch) <= set(result)
    assert result["schema_version"] == "1.0"
    assert result["adapter_id"] == "pytest"
    assert result["matched"] is True
    assert result["confidence"] == pytest.approx(
        confidence_for(
            real_inputs.case,
            ADAPTER_RULES_BY_ID["pytest"],
        )
    )
    assert 0.0 <= result["confidence"] <= 1.0
    _assert_string_list(result["reason_codes"])
    _assert_string_list(result["evidence_refs"])
    _assert_string_list(result["required_probe_sections"])


def test_match_does_not_mutate_case_or_repository(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    case = real_inputs.case
    repository = copy.deepcopy(real_inputs.probe)
    case_before = copy.deepcopy(case)
    repository_before = copy.deepcopy(repository)
    pytest_adapter.match(case, repository)
    assert case == case_before
    assert repository == repository_before


def test_probe_returns_pytest_capability_deep_copy(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    source = copy.deepcopy(real_inputs.probe)
    result = pytest_adapter.probe(source)
    capability = _probe_capability(source)
    assert result == capability
    assert result is not capability
    assert result["golden_samples"] is not capability["golden_samples"]
    result["golden_samples"].clear()
    assert capability["golden_samples"]


def test_probe_does_not_mutate_repository_snapshot(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    source = copy.deepcopy(real_inputs.probe)
    before = copy.deepcopy(source)
    pytest_adapter.probe(source)
    assert source == before


def test_required_inputs_returns_typed_input_records(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.required_inputs(real_inputs.case)
    assert isinstance(result, list)
    for item in result:
        assert isinstance(item, dict)
        assert _required_keys(RequiredInput) <= set(item)
        assert isinstance(item["blocking"], bool)


def test_implementation_rules_returns_existing_typed_contract(
    pytest_adapter: Any,
) -> None:
    result = pytest_adapter.implementation_rules()
    assert isinstance(result, dict)
    assert _required_keys(ImplementationRules) <= set(result)
    assert result["schema_version"] == "1.0"
    assert result["adapter_id"] == "pytest"
    for field in (
        "target_roots",
        "allowed_extensions",
        "template_ids",
        "fixture_ids",
        "config_files",
        "required_capabilities",
        "golden_sample_patterns",
        "forbidden_actions",
    ):
        _assert_string_list(result[field])
    assert isinstance(result["max_files_per_case"], int)
    assert 1 <= result["max_files_per_case"] <= 200


def test_verification_plan_returns_typed_steps_for_real_ready_context(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.verification_plan(_execution_context(real_inputs))
    assert isinstance(result, list)
    assert result
    for step in result:
        _assert_verification_step(step)


def test_verification_plan_does_not_mutate_execution_context(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    context = _execution_context(real_inputs)
    before = copy.deepcopy(context)
    pytest_adapter.verification_plan(context)
    assert context == before


def test_normalize_result_returns_schema_valid_result(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "collection_passed"},
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["adapter_id"] == "pytest"
    assert result["case_id"] == CASE_ID
    assert result["side"] == "single"


def test_normalize_result_does_not_mutate_raw(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "collection_passed"},
    )
    before = copy.deepcopy(raw)
    pytest_adapter.normalize_result(raw)
    assert raw == before


def _case_manual(case: dict[str, Any]) -> None:
    case["automation_status"] = "manual"
    case["automation_blockers"] = ["manual-review-required"]


def _case_blocked(case: dict[str, Any]) -> None:
    case["automation_status"] = "blocked"
    case["automation_blockers"] = ["upstream-contract-not-approved"]


def _case_missing_automation(case: dict[str, Any]) -> None:
    case.pop("automation_status", None)


def _case_missing_routing(case: dict[str, Any]) -> None:
    case.pop("routing", None)


def _case_missing_id(case: dict[str, Any]) -> None:
    case.pop("id", None)


def _case_native_surface(case: dict[str, Any]) -> None:
    case["routing"]["test_surface"] = "native_api"
    case["routing"]["framework_hint"] = "pytest"


@pytest.mark.parametrize(
    ("mutation", "reason_tokens"),
    [
        pytest.param(
            _case_manual,
            ("manual", "manual-review-required"),
            id="manual",
        ),
        pytest.param(
            _case_blocked,
            ("blocked", "upstream-contract-not-approved"),
            id="blocked",
        ),
        pytest.param(
            _case_missing_automation,
            ("automation", "missing"),
            id="missing-automation",
        ),
        pytest.param(
            _case_missing_routing,
            ("routing", "missing", "unknown"),
            id="missing-routing",
        ),
        pytest.param(
            _case_missing_id,
            ("case", "id", "missing"),
            id="missing-case-id",
        ),
        pytest.param(
            _case_native_surface,
            ("surface", "native", "unsupported", "mismatch"),
            id="wrong-surface",
        ),
    ],
)
def test_match_rejects_non_entry_cases(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
    reason_tokens: Sequence[str],
) -> None:
    result = pytest_adapter.match(
        _mutate_case(real_inputs, mutation),
        real_inputs.probe,
    )
    assert result["matched"] is False
    assert _has_any(result["reason_codes"], reason_tokens), result


def _remove_pytest_capability(probe: dict[str, Any]) -> None:
    probe["capabilities"] = [
        item
        for item in probe["capabilities"]
        if item.get("adapter_id") != "pytest"
    ]
    probe["adapter_versions"] = [
        item
        for item in probe["adapter_versions"]
        if item.get("adapter_id") != "pytest"
    ]


def _duplicate_pytest_capability(probe: dict[str, Any]) -> None:
    pytest_capability = copy.deepcopy(_probe_capability(probe))
    probe["capabilities"].append(pytest_capability)


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_remove_pytest_capability, id="missing-capability"),
        pytest.param(_duplicate_pytest_capability, id="duplicate-capability"),
    ],
)
def test_match_rejects_missing_or_duplicate_pytest_capability(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    result = pytest_adapter.match(
        real_inputs.case,
        _mutate_probe(real_inputs, mutation),
    )
    assert result["matched"] is False
    assert result["reason_codes"]


def test_required_inputs_preserves_manual_reason(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.required_inputs(
        _mutate_case(real_inputs, _case_manual)
    )
    assert result
    assert any(item["blocking"] for item in result)
    assert _has_any(result, ("manual", "manual-review-required")), result


def test_required_inputs_preserves_blocked_reason(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.required_inputs(
        _mutate_case(real_inputs, _case_blocked)
    )
    assert result
    assert any(item["blocking"] for item in result)
    assert _has_any(
        result,
        ("blocked", "upstream", "upstream-contract-not-approved"),
    ), result


def _case_without_node(case: dict[str, Any]) -> None:
    case["test_data"].pop("node_id", None)


def test_required_inputs_reports_missing_unique_node(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.required_inputs(
        _mutate_case(real_inputs, _case_without_node)
    )
    assert any(item["blocking"] for item in result)
    assert _has_any(result, ("node", "node_id", "case")), result


def _context_manual(context: dict[str, Any]) -> None:
    context["case"]["automation_status"] = "manual"
    context["case"]["automation_blockers"] = ["manual-plan-must-not-exist"]


def _context_blocked(context: dict[str, Any]) -> None:
    context["case"]["automation_status"] = "blocked"
    context["case"]["automation_blockers"] = ["blocked-plan-must-not-exist"]


def _context_dual(context: dict[str, Any]) -> None:
    context["route_kind"] = "dual"


def _context_route_none(context: dict[str, Any]) -> None:
    context["route"] = None


def _context_wrong_route_adapter(context: dict[str, Any]) -> None:
    context["route"]["framework"] = "gtest"
    context["route"]["runner"] = "fw_gtest_driver"


def _context_wrong_capability_adapter(context: dict[str, Any]) -> None:
    context["capability"]["adapter_id"] = "gtest"


def _context_not_ready_route(context: dict[str, Any]) -> None:
    context["route"]["support_status"] = "skeleton"


def _context_not_ready_capability(context: dict[str, Any]) -> None:
    context["capability"]["support_status"] = "unknown"


def _context_no_case(context: dict[str, Any]) -> None:
    context.pop("case", None)


def _context_empty_case(context: dict[str, Any]) -> None:
    context["case"] = {}


def _context_duplicate_case_payload(context: dict[str, Any]) -> None:
    case = copy.deepcopy(context["case"])
    context["case"] = [case, copy.deepcopy(case)]


def _context_no_node(context: dict[str, Any]) -> None:
    context["case"]["test_data"].pop("node_id", None)


def _context_framework_mismatch(context: dict[str, Any]) -> None:
    context["case"]["routing"]["framework_hint"] = "gtest"


def _context_duplicate_capability(context: dict[str, Any]) -> None:
    duplicate = copy.deepcopy(context["capability"])
    context["repository"]["capabilities"].append(duplicate)


def _context_missing_capability(context: dict[str, Any]) -> None:
    context["repository"]["capabilities"] = [
        item
        for item in context["repository"]["capabilities"]
        if item.get("adapter_id") != "pytest"
    ]


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_context_manual, id="manual"),
        pytest.param(_context_blocked, id="blocked"),
        pytest.param(_context_dual, id="dual"),
        pytest.param(_context_route_none, id="route-missing"),
        pytest.param(_context_wrong_route_adapter, id="wrong-route-adapter"),
        pytest.param(
            _context_wrong_capability_adapter,
            id="wrong-capability-adapter",
        ),
        pytest.param(_context_not_ready_route, id="not-ready-route"),
        pytest.param(
            _context_not_ready_capability,
            id="not-ready-capability",
        ),
        pytest.param(_context_no_case, id="missing-case"),
        pytest.param(_context_empty_case, id="empty-case"),
        pytest.param(
            _context_duplicate_case_payload,
            id="duplicate-case-payload",
        ),
        pytest.param(_context_no_node, id="missing-node"),
        pytest.param(
            _context_duplicate_capability,
            id="duplicate-capability",
        ),
        pytest.param(_context_missing_capability, id="missing-capability"),
    ],
)
def test_verification_plan_rejects_invalid_entry_gate_context(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    context = _execution_context(real_inputs)
    mutation(context)
    assert pytest_adapter.verification_plan(context) == []


def test_probe_selects_real_ready_pytest_capability(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    assert result["adapter_id"] == "pytest"
    assert result["adapter_version"] == ADAPTERS_BY_ID["pytest"].adapter_version
    assert result["support_status"] == "ready"
    assert result["implementation_evidence"]
    assert result["golden_samples"]
    assert result["execution_entries"]
    assert result["runtime_evidence"]
    assert result["device_evidence"]
    assert result["missing"] == []
    assert result["conflicting"] == []


def test_probe_uses_complete_repository_probe_document(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    assert {
        "schema_version",
        "adapter_registry_version",
        "adapter_versions",
        "repository",
        "scan",
        "capabilities",
        "evidence",
        "errors",
    } <= set(real_inputs.probe)
    result = pytest_adapter.probe(real_inputs.probe)
    assert result["adapter_id"] == "pytest"


def test_probe_keeps_unique_tc_gui_043_node(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    assert sum(
        item.get("node_id") == UNIQUE_NODE
        for item in result["golden_samples"]
    ) == 1


def test_probe_golden_node_matches_frozen_case(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    node_ids = {
        item.get("node_id") for item in result["golden_samples"]
    }
    assert real_inputs.case["test_data"]["node_id"] in node_ids


def test_probe_fixture_provenance_matches_target_source(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    sample = next(
        item
        for item in result["golden_samples"]
        if item.get("node_id") == UNIQUE_NODE
    )
    assert EXPECTED_FIXTURES <= set(sample["fixture_arguments"])
    assert "aidetect_config" not in sample["fixture_arguments"]


def test_probe_execution_entry_is_static_and_not_claimed_executed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    entry = result["execution_entries"][0]
    assert entry["relative_path"] == "pytest.ini"
    assert entry["framework"] == "pytest"
    assert isinstance(entry["argv"], list)
    assert entry["executed"] is False
    assert entry["runtime_availability"] == "not_verified"


def test_probe_runtime_evidence_does_not_claim_availability(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    assert result["runtime_evidence"]
    assert all(
        item["availability"] == "not_verified"
        for item in result["runtime_evidence"]
    )


@pytest.mark.parametrize(
    "relative_path",
    [
        pytest.param("cases_pytest/test_h264_decode.py", id="test-node"),
        pytest.param("pytest.ini", id="pytest-config"),
        pytest.param("conftest.py", id="conftest"),
        pytest.param("requirements.txt", id="requirements"),
    ],
)
def test_probe_evidence_hashes_match_real_target_files(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    relative_path: str,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    refs = list(result["evidence_refs"])
    refs.extend(result["implementation_evidence"])
    refs.extend(result["golden_samples"])
    refs.extend(result["execution_entries"])
    refs.extend(result["runtime_evidence"])
    refs.extend(result["device_evidence"])
    matches = [
        item
        for item in refs
        if item.get("relative_path") == relative_path and item.get("sha256")
    ]
    assert matches
    assert all(
        item["sha256"]
        == _sha256_file(real_inputs.repository_root / relative_path)
        for item in matches
    )


def test_implementation_rules_use_existing_pytest_assets(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    rules = pytest_adapter.implementation_rules()
    assert "cases_pytest" in rules["target_roots"]
    assert ".py" in rules["allowed_extensions"]
    assert "cases_pytest/test_h264_decode.py" in rules["golden_sample_patterns"]
    assert "pytest.ini" in rules["config_files"]
    assert "serial_test" in rules["template_ids"]


def test_implementation_rules_target_existing_node_file_not_duplicate(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    rules = pytest_adapter.implementation_rules()
    text = _semantic_text(rules)
    assert "cases pytest test h264 decode py" in text
    assert _has_any(rules, ("reuse", "existing", "enhance")), rules
    assert not _has_any(
        rules,
        ("create_second_case", "duplicate_case_id", "new_tc_gui_043"),
    ), rules
    node_ids = [
        node
        for node in [
            UNIQUE_NODE,
            real_inputs.case["test_data"]["node_id"],
        ]
        if node
    ]
    assert node_ids[0] == node_ids[1]


@pytest.mark.parametrize("fixture_id", sorted(EXPECTED_FIXTURES))
def test_implementation_rules_fixture_ids_are_supported_by_probe(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    fixture_id: str,
) -> None:
    rules = pytest_adapter.implementation_rules()
    capability = pytest_adapter.probe(real_inputs.probe)
    sample = next(
        item
        for item in capability["golden_samples"]
        if item.get("node_id") == UNIQUE_NODE
    )
    assert fixture_id in rules["fixture_ids"]
    assert fixture_id in sample["fixture_arguments"]


def test_implementation_rules_do_not_import_unrelated_fixture(
    pytest_adapter: Any,
) -> None:
    rules = pytest_adapter.implementation_rules()
    assert "aidetect_config" not in rules["fixture_ids"]


def test_implementation_rules_config_sources_exist(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    rules = pytest_adapter.implementation_rules()
    assert rules["config_files"]
    for relative_path in rules["config_files"]:
        assert not Path(relative_path).is_absolute(), relative_path
        assert (real_inputs.repository_root / relative_path).is_file(), relative_path


def test_implementation_rules_required_capabilities_are_real_probe_fields(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    rules = pytest_adapter.implementation_rules()
    capability = pytest_adapter.probe(real_inputs.probe)
    assert rules["required_capabilities"]
    assert set(rules["required_capabilities"]) <= set(capability)


def test_implementation_rules_forbid_cross_scope_actions(
    pytest_adapter: Any,
) -> None:
    rules = pytest_adapter.implementation_rules()
    text = _semantic_text(rules["forbidden_actions"])
    assert _has_any(text, ("credential", "secret", "token")), text
    assert _has_any(text, ("unrelated", "unrelated_file", "real_repository")), text
    assert _has_any(text, ("shell", "shell_string", "shell_true")), text
    assert _has_any(
        text,
        ("install", "connect_device", "external_action", "unauthorized"),
    ), text


def test_probe_source_hashes_match_frozen_inputs(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    assert real_inputs.probe["source_design_sha256"] == EXPECTED_HASHES["design"]
    assert (
        real_inputs.probe["source_test_cases_sha256"]
        == EXPECTED_HASHES["test_cases"]
    )
    assert _sha256_file(DESIGN_PATH) == EXPECTED_HASHES["design"]
    assert _sha256_file(TEST_CASES_PATH) == EXPECTED_HASHES["test_cases"]
    assert result["golden_samples"]


def test_probe_repository_revision_matches_design(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.probe(real_inputs.probe)
    assert real_inputs.probe["repository"]["git_head"] == TARGET_COMMIT
    assert real_inputs.design["project"]["repository_revision"] == TARGET_COMMIT
    assert result["adapter_id"] == "pytest"


def test_readonly_calls_do_not_change_real_repository_status(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    before = _status_digest(real_inputs.repository_root)
    pytest_adapter.match(real_inputs.case, real_inputs.probe)
    pytest_adapter.probe(real_inputs.probe)
    pytest_adapter.required_inputs(real_inputs.case)
    pytest_adapter.implementation_rules()
    pytest_adapter.verification_plan(_execution_context(real_inputs))
    after = _status_digest(real_inputs.repository_root)
    assert after == before


def test_rules_require_stale_output_removal(
    pytest_adapter: Any,
) -> None:
    rules = pytest_adapter.implementation_rules()
    text = _semantic_text(rules)
    assert "out 043 yuv" in text
    assert _has_any(rules, ("remove", "delete", "cleanup", "clean")), rules


def test_rules_require_independent_absence_check_before_decode(
    pytest_adapter: Any,
) -> None:
    rules = pytest_adapter.implementation_rules()
    assert _has_any(
        rules,
        (
            "not_exist",
            "does_not_exist",
            "absence",
            "absent",
            "not_exists",
        ),
    ), rules
    assert _has_any(
        rules,
        ("before_decode", "predecode", "precondition", "before_execution"),
    ), rules


def test_rules_require_same_run_output_association(
    pytest_adapter: Any,
) -> None:
    rules = pytest_adapter.implementation_rules()
    assert _has_any(
        rules,
        ("same_run", "current_run", "run_id", "produced_by_run"),
    ), rules


def test_rules_require_nonempty_output_size(
    pytest_adapter: Any,
) -> None:
    rules = pytest_adapter.implementation_rules()
    assert _has_any(
        rules,
        (
            "non_empty",
            "nonempty",
            "size_bytes",
            "size_gt_0",
            "greater_than_zero",
        ),
    ), rules


def test_rules_reject_test_s_as_sufficient(
    pytest_adapter: Any,
) -> None:
    rules = pytest_adapter.implementation_rules()
    text = _semantic_text(rules)
    assert "test s" in text or "test_s" in json.dumps(rules).casefold()
    assert _has_any(
        rules,
        ("alone", "insufficient", "not_sufficient", "forbidden"),
    ), rules


def test_rules_reject_exit_zero_as_sufficient(
    pytest_adapter: Any,
) -> None:
    rules = pytest_adapter.implementation_rules()
    assert _has_any(rules, ("exit_code", "exit 0", "process_exit")), rules
    assert _has_any(
        rules,
        ("alone", "insufficient", "not_sufficient", "cannot_prove"),
    ), rules


def test_plan_preconditions_bind_cleanup_and_same_run_evidence(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    text = _semantic_text(plan)
    assert "out 043 yuv" in text
    assert _has_any(
        plan,
        ("not_exist", "absence", "absent", "cleanup"),
    ), plan
    assert _has_any(
        plan,
        ("same_run", "current_run", "run_id", "produced_by_run"),
    ), plan


def _mutate_design_hash(probe: dict[str, Any]) -> None:
    probe["source_design_sha256"] = "0" * 64


def _mutate_test_cases_hash(probe: dict[str, Any]) -> None:
    probe["source_test_cases_sha256"] = "1" * 64


def _mutate_registry_version(probe: dict[str, Any]) -> None:
    probe["adapter_registry_version"] = "0.9"


def _mutate_adapter_version(probe: dict[str, Any]) -> None:
    next(
        item
        for item in probe["adapter_versions"]
        if item["adapter_id"] == "pytest"
    )["adapter_version"] = "0.9"


def _mutate_capability_version(probe: dict[str, Any]) -> None:
    next(
        item
        for item in probe["capabilities"]
        if item["adapter_id"] == "pytest"
    )["adapter_version"] = "0.9"


def _mutate_repository_revision(probe: dict[str, Any]) -> None:
    probe["repository"]["git_head"] = "0" * 40


def _mutate_sample_hash(probe: dict[str, Any]) -> None:
    capability = next(
        item
        for item in probe["capabilities"]
        if item["adapter_id"] == "pytest"
    )
    next(
        item
        for item in capability["golden_samples"]
        if item["node_id"] == UNIQUE_NODE
    )["sha256"] = "2" * 64


def _mutate_config_hash(probe: dict[str, Any]) -> None:
    capability = next(
        item
        for item in probe["capabilities"]
        if item["adapter_id"] == "pytest"
    )
    next(
        item
        for item in capability["execution_entries"]
        if item["relative_path"] == "pytest.ini"
    )["sha256"] = "3" * 64


def _mutate_selected_node(probe: dict[str, Any]) -> None:
    capability = next(
        item
        for item in probe["capabilities"]
        if item["adapter_id"] == "pytest"
    )
    sample = next(
        item
        for item in capability["golden_samples"]
        if item["node_id"] == UNIQUE_NODE
    )
    sample["node_id"] = (
        "cases_pytest/test_ai_detect.py::"
        "TestAiDetect::test_01_pet_detect"
    )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_mutate_design_hash, id="design-hash"),
        pytest.param(_mutate_test_cases_hash, id="test-cases-hash"),
        pytest.param(_mutate_registry_version, id="registry-version"),
        pytest.param(_mutate_adapter_version, id="adapter-version"),
        pytest.param(_mutate_capability_version, id="capability-version"),
        pytest.param(_mutate_repository_revision, id="target-revision"),
        pytest.param(_mutate_sample_hash, id="sample-hash"),
        pytest.param(_mutate_config_hash, id="config-hash"),
        pytest.param(_mutate_selected_node, id="selected-node"),
    ],
)
def test_verification_plan_rejects_stale_or_changed_inputs(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    probe = _mutate_probe(real_inputs, mutation)
    assert pytest_adapter.verification_plan(
        _context_with_probe(real_inputs, probe)
    ) == []


def test_verification_plan_rejects_case_revision_mismatch(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    context = _execution_context(real_inputs)
    context["case"]["test_data"]["repository_revision"] = "0" * 40
    assert pytest_adapter.verification_plan(context) == []


def test_verification_plan_emits_ordered_levels(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    levels = [step["level"] for step in plan]
    assert {"L0", "L1", "L2", "L3"} <= set(levels)
    assert levels == sorted(levels, key=("L0", "L1", "L2", "L3").index)


def test_verification_plan_step_ids_are_unique_and_timed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    step_ids = [step["step_id"] for step in plan]
    assert len(step_ids) == len(set(step_ids))
    assert all(1 <= step["timeout_seconds"] <= 300 for step in plan)


def test_verification_plan_l1_checks_final_controlled_copy_and_hash(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    step = _step_for_level(plan, "L1")
    text = _semantic_text(step)
    assert "py compile" in text or "compileall" in text
    assert _has_any(step, ("controlled", "copy", "output", "final")), step
    assert _has_any(step, ("sha256", "hash", "digest")), step
    assert step["env"].get("PYTHONDONTWRITEBYTECODE") == "1"


def test_verification_plan_l2_collects_unique_node_once(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    step = _step_for_level(plan, "L2")
    serialized = json.dumps(step["argv"])
    assert serialized.count(UNIQUE_NODE) == 1
    assert _contains_subsequence(step["argv"], ["-B", "-m", "pytest"])
    assert "--collect-only" in step["argv"]


def test_verification_plan_l2_disables_cache_and_writes_run_logs(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    step = _step_for_level(plan, "L2")
    argv = step["argv"]
    assert "-p" in argv
    assert argv[argv.index("-p") + 1] == "no:cacheprovider"
    assert "--log-dir" in argv
    assert _has_any(step["artifacts"], ("log", "report", "junit")), step


def test_verification_plan_l2_sets_required_environment(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    step = _step_for_level(plan, "L2")
    assert step["env"]["PYTHONDONTWRITEBYTECODE"] == "1"
    assert step["env"]["FW_PYTEST_REPORT_DIR"]
    assert "reports" in step["env"]["FW_PYTEST_REPORT_DIR"]
    if "PYTHONPYCACHEPREFIX" in step["env"]:
        assert step["env"]["PYTHONPYCACHEPREFIX"]


def test_verification_plan_l2_artifacts_stay_in_run_output(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    step = _step_for_level(plan, "L2")
    for artifact in step["artifacts"]:
        path = Path(artifact)
        assert not path.is_absolute(), artifact
        assert ".." not in path.parts, artifact
        assert "cases_pytest/test_h264_decode.py" not in artifact


def test_verification_plan_l2_missing_environment_is_blocked(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    step = _step_for_level(plan, "L2")
    assert step["on_missing"] == "blocked"
    text = _semantic_text(step)
    assert _has_any(
        step,
        ("pyserial", "fw_pytest", "base_utils", "approved", "environment"),
    ), text


def test_verification_plan_l3_remains_planned_but_not_executed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    step = _step_for_level(plan, "L3")
    assert step["on_missing"] == "blocked"
    text = _semantic_text(step)
    assert _has_any(step, ("authorization", "authorized")), text
    assert _has_any(step, ("build", "image", "artifact")), text
    assert _has_any(step, ("serial", "device", "nfs", "board")), text


def test_verification_plan_does_not_execute_processes(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_execution(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("verification_plan executed a process")

    monkeypatch.setattr(subprocess, "run", unexpected_execution)
    monkeypatch.setattr(subprocess, "Popen", unexpected_execution)
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    assert plan


def test_verification_plan_uses_argv_arrays_without_shell_payloads(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    for step in plan:
        assert isinstance(step["argv"], list)
        for argument in step["argv"]:
            assert isinstance(argument, str)
            assert not re.search(r"[;&|`]", argument), (step["step_id"], argument)


def test_verification_plan_environment_is_allowlisted(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    allowed = {
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONPYCACHEPREFIX",
        "FW_PYTEST_REPORT_DIR",
        "PYTHONPATH",
        "PYTHONUNBUFFERED",
        "CI",
    }
    plan = pytest_adapter.verification_plan(_execution_context(real_inputs))
    keys = {
        key
        for step in plan
        for key in step["env"]
    }
    assert keys <= allowed, keys - allowed


def test_normalize_missing_raw_evidence_is_not_run(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        create_evidence=False,
    )
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    assert result["verdict"] == "not_run"
    assert result["failure_class"] is None
    assert result["reason_code"]


def test_normalize_missing_dependency_is_infrastructure_toolchain_missing(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "dependency_missing",
            "failure_class": "toolchain_missing",
            "reason_code": "missing_target_dependencies",
        },
        exit_code=4,
    )
    raw["stderr_path"] = str(tmp_path / "run" / "stderr.log")
    Path(raw["stderr_path"]).write_text(
        "ModuleNotFoundError: No module named 'pyserial'\n"
        "ModuleNotFoundError: No module named 'fw_pytest'\n"
        "ModuleNotFoundError: No module named 'base_utils'\n",
        encoding="utf-8",
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "infrastructure_failed"
    assert result["failure_class"] == "toolchain_missing"


def test_normalize_collection_failure_is_test_failed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "collection_failed",
            "failure_class": "fixture_error",
        },
        exit_code=2,
    )
    Path(raw["stderr_path"]).write_text(
        "ERROR collecting cases_pytest/test_h264_decode.py\n",
        encoding="utf-8",
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "test_failed"
    assert result["failure_class"] in {"fixture_error", "test_code_error"}


def test_normalize_assertion_failure_is_test_failed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "test_assertion_failed",
            "failure_class": "assertion_error",
        },
        exit_code=1,
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "test_failed"
    assert result["failure_class"] == "assertion_error"


def test_normalize_product_failure_is_product_failed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "product_assertion_failed",
            "reason_code": "product_behavior_mismatch",
        },
        exit_code=1,
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "product_failed"
    assert result["failure_class"] is None


def test_normalize_timeout_is_infrastructure_timeout(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "timeout",
            "failure_class": "timeout",
            "reason_code": "command_timeout",
        },
        exit_code=124,
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "infrastructure_failed"
    assert result["failure_class"] == "timeout"


def test_normalize_unknown_nonzero_is_not_product_failure(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "unknown",
            "failure_class": "unknown",
        },
        exit_code=1,
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "infrastructure_failed"
    assert result["failure_class"] == "unknown"
    assert result["verdict"] != "product_failed"


def test_normalize_cleanup_failure_is_blocked(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "precondition_failed",
            "reason_code": "stale_output_cleanup_failed",
        },
        exit_code=None,
    )
    raw["execution_evidence"]["cleanup"]["confirmed"] = False
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "blocked"
    assert result["failure_class"] is None
    _assert_not_passed(result, reason_tokens=("cleanup", "stale", "blocked"))


def test_normalize_exit_zero_without_product_evidence_is_not_passed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "process_exit_only"},
        exit_code=0,
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    _assert_not_passed(result, reason_tokens=("evidence", "output", "run"))


def test_normalize_stale_yuv_is_not_passed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    output = tmp_path / "run" / "out_043.yuv"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"OLD-YUV")
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "stale_output",
            "reason_code": "output_not_produced_by_this_run",
        },
        exit_code=0,
    )
    _add_yuv_evidence(
        raw,
        output,
        existed_before=True,
        exists_after=True,
        produced_by_run=False,
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    _assert_not_passed(result, reason_tokens=("stale", "run", "produced"))


def test_normalize_zero_byte_yuv_is_not_passed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    output = tmp_path / "run" / "out_043.yuv"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"")
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "empty_output",
            "failure_class": "test_data_error",
        },
        exit_code=0,
    )
    _add_yuv_evidence(
        raw,
        output,
        existed_before=False,
        exists_after=True,
        produced_by_run=True,
    )
    _refresh_strict_evidence(raw, real_inputs)
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    _assert_not_passed(result, reason_tokens=("empty", "size", "output"))


def test_normalize_same_run_nonempty_yuv_is_passed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        exit_code=0,
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "passed"
    assert result["failure_class"] is None
    assert result["reason_code"] is None


def test_normalize_missing_output_association_is_not_passed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    output = tmp_path / "run" / "out_043.yuv"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"NONEMPTY-BUT-UNBOUND")
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        exit_code=0,
    )
    raw["execution_evidence"]["output"] = {
        "kind": "yuv",
        "path": str(output),
        "existed_before": False,
        "exists_after": True,
        "size_bytes": output.stat().st_size,
        "sha256": _sha256_file(output),
        "produced_by_run": None,
        "run_id": None,
        "observed_at": RAW_FINISHED_AT,
    }
    raw["evidence_paths"].append(str(output))
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    _assert_not_passed(result, reason_tokens=("run", "association", "output"))


@pytest.mark.parametrize(
    ("binding_key", "reason_tokens"),
    [
        pytest.param(
            "source_probe_sha256",
            ("probe", "hash", "stale", "binding"),
            id="probe-hash",
        ),
        pytest.param(
            "source_route_sha256",
            ("route", "hash", "stale", "binding"),
            id="route-hash",
        ),
    ],
)
def test_normalize_stale_binding_hash_is_not_passed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    binding_key: str,
    reason_tokens: Sequence[str],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        exit_code=0,
    )
    expected = (
        EXPECTED_HASHES["probe"]
        if binding_key == "source_probe_sha256"
        else EXPECTED_HASHES["route"]
    )
    raw["execution_evidence"]["binding"] = {
        binding_key: {
            "expected": expected,
            "observed": "9" * 64,
        }
    }
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    _assert_not_passed(result, reason_tokens=reason_tokens)


def test_normalize_evidence_path_missing_overrides_raw_passed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        create_evidence=False,
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["verdict"] == "not_run"
    assert result["reason_code"]


def test_normalize_result_ids_are_unique_by_contract_key(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    results = []
    variants = [
        ("L1", 1, "VEC-A"),
        ("L2", 1, "VEC-A"),
        ("L2", 2, "VEC-A"),
        ("L2", 1, "VEC-B"),
    ]
    for index, (level, attempt, vector_id) in enumerate(variants):
        raw = _raw_result(
            tmp_path / str(index),
            real_inputs,
            adapter_classification={"kind": "collection_passed"},
            level=level,
            attempt=attempt,
            vector_id=vector_id,
        )
        results.append(pytest_adapter.normalize_result(raw))
    for result in results:
        _assert_adapter_result_schema(result)
    result_ids = [result["result_id"] for result in results]
    contract_keys = [
        (
            result["case_id"],
            result["contract_id"],
            result["vector_id"],
            result["side"],
            result["level"],
            result["attempt"],
        )
        for result in results
    ]
    assert len(result_ids) == len(set(result_ids))
    assert len(contract_keys) == len(set(contract_keys))


def test_normalize_result_preserves_run_evidence_and_timestamps(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "collection_passed"},
    )
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    assert result["started_at"] == RAW_STARTED_AT
    assert result["finished_at"] == RAW_FINISHED_AT
    assert result["environment_fingerprint"] == RAW_ENVIRONMENT_FINGERPRINT
    assert result["source_revision"] == TARGET_COMMIT
    assert result["evidence_paths"]
    assert all(isinstance(path, str) for path in result["evidence_paths"])


def test_i01_ready_pytest_without_framework_hint_still_plans(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    context = _execution_context(real_inputs)
    context["case"]["routing"].pop("framework_hint", None)
    plan = pytest_adapter.verification_plan(context)
    assert plan
    assert {step["level"] for step in plan} >= {"L0", "L1", "L2", "L3"}


def test_i01_crlf_test_cases_use_normalized_contract_hash(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    context = _crlf_contract_context(real_inputs, tmp_path)
    assert context["repository"]["source_test_cases_sha256"] == (
        EXPECTED_HASHES["test_cases"]
    )
    plan = pytest_adapter.verification_plan(context)
    assert plan


def test_i01_plan_context_requires_complete_route_probe_and_run_context(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    context = _execution_context(real_inputs)
    assert context["route_decision"]["schema_version"] == "1.0"
    assert Path(context["route_decision_path"]) == ROUTE_PATH
    assert Path(context["probe_path"]) == PROBE_PATH
    assert context["current_repository_head"] == TARGET_COMMIT
    assert Path(context["run_root"]).is_dir()
    assert pytest_adapter.verification_plan(context)


def _evidence_ids_in(value: object) -> set[str]:
    result: set[str] = set()
    if isinstance(value, Mapping):
        evidence_id = value.get("evidence_id")
        if isinstance(evidence_id, str) and evidence_id:
            result.add(evidence_id)
        for child in value.values():
            result.update(_evidence_ids_in(child))
    elif isinstance(value, list):
        for child in value:
            result.update(_evidence_ids_in(child))
    return result


def test_i01_ready_route_decision_matches_probe_hashes_live_head_and_case(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    context = _execution_context(real_inputs)
    route_decision = context["route_decision"]
    route_case = route_decision["cases"][0]
    capability = context["capability"]
    available_evidence = _evidence_ids_in(real_inputs.probe)
    assert route_decision["schema_version"] == "1.0"
    assert route_case["decision"] == "routed"
    assert route_case["adapter_id"] == "pytest"
    assert route_case["case_id"] == context["case"]["id"]
    assert route_case["support_status"] == "ready"
    assert capability["support_status"] == "ready"
    assert set(route_case["evidence_refs"]) <= available_evidence
    assert route_case["route_kind"] == "single"
    assert route_case["routes_by_side"] is None
    assert route_case["comparison"] is None
    assert route_decision["source_probe_sha256"] == _sha256_file(PROBE_PATH)
    assert route_decision["source_design_sha256"] == (
        real_inputs.probe["source_design_sha256"]
    )
    assert route_decision["source_test_cases_sha256"] == (
        real_inputs.probe["source_test_cases_sha256"]
    )
    validation = route_decision["repository_validation"]
    assert validation["mode"] == "live_verified"
    assert validation["git_head"] == context["current_repository_head"]
    assert validation["git_head"] == (
        context["repository"]["repository"]["git_head"]
    )
    assert validation["git_head"] == (
        context["case"]["test_data"]["repository_revision"]
    )
    assert pytest_adapter.verification_plan(context)


@pytest.mark.parametrize(
    "missing_key",
    [
        pytest.param("route_decision", id="route-decision-missing"),
        pytest.param("route_decision_path", id="route-path-missing"),
        pytest.param("probe_path", id="probe-path-missing"),
        pytest.param("current_repository_head", id="current-head-missing"),
        pytest.param("run_root", id="run-root-missing"),
    ],
)
def test_i01_plan_rejects_missing_execution_context_binding(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    missing_key: str,
) -> None:
    context = _execution_context(real_inputs)
    context.pop(missing_key)
    assert pytest_adapter.verification_plan(context) == []


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda route: route["cases"][0].update(
                decision="blocked",
                support_status="unknown",
            ),
            id="decision-blocked",
        ),
        pytest.param(
            lambda route: route["cases"][0].update(adapter_id="gtest"),
            id="wrong-route-adapter",
        ),
        pytest.param(
            lambda route: route["cases"][0].update(case_id="TC_GUI_999"),
            id="case-id-mismatch",
        ),
        pytest.param(
            lambda route: route["cases"][0].update(support_status="skeleton"),
            id="outer-support-not-ready",
        ),
        pytest.param(
            lambda route: route["cases"][0]["evidence_refs"].append(
                "EV-does-not-exist"
            ),
            id="missing-route-evidence",
        ),
        pytest.param(
            lambda route: route["cases"][0].update(
                routes_by_side={"js": {}, "native": {}}
            ),
            id="single-route-has-side-routes",
        ),
        pytest.param(
            lambda route: route["cases"][0].update(
                comparison={"same_behavior": True}
            ),
            id="single-route-has-comparison",
        ),
    ],
)
def test_i01_plan_rejects_incomplete_or_ambiguous_route_decision(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    context = _context_with_route(real_inputs, tmp_path, mutation)
    assert pytest_adapter.verification_plan(context) == []


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda route: route.pop("source_probe_sha256"),
            id="probe-hash-missing",
        ),
        pytest.param(
            lambda route: route.update(source_probe_sha256="0" * 64),
            id="probe-hash-wrong",
        ),
        pytest.param(
            lambda route: route.update(source_design_sha256="1" * 64),
            id="design-hash-disagrees",
        ),
        pytest.param(
            lambda route: route.update(source_test_cases_sha256="2" * 64),
            id="test-cases-hash-disagrees",
        ),
        pytest.param(
            lambda route: route.pop("repository_validation"),
            id="live-validation-missing",
        ),
        pytest.param(
            lambda route: route["repository_validation"].update(
                mode="supplied_snapshot"
            ),
            id="live-validation-mode",
        ),
        pytest.param(
            lambda route: route["repository_validation"].update(
                git_head="0" * 40
            ),
            id="validated-head-mismatch",
        ),
    ],
)
def test_i01_plan_rejects_route_hash_or_live_validation_failure(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    context = _context_with_route(real_inputs, tmp_path, mutation)
    assert pytest_adapter.verification_plan(context) == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("current_repository_head", "0" * 40, id="current-head-stale"),
        pytest.param("current_repository_head", "UNKNOWN", id="current-head-invalid"),
        pytest.param(
            "run_root",
            "__NONEXISTENT_RUN_ROOT__",
            id="run-root-not-directory",
        ),
    ],
)
def test_i01_plan_rejects_stale_head_or_invalid_run_root(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    field: str,
    value: str,
) -> None:
    context = _execution_context(real_inputs)
    context[field] = (
        str(tmp_path / value)
        if field == "run_root"
        else value
    )
    assert pytest_adapter.verification_plan(context) == []


def test_i01_route_file_bytes_must_bind_to_embedded_decision(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    context = _execution_context(real_inputs)
    tampered_route = copy.deepcopy(real_inputs.route)
    tampered_route["cases"][0]["decision"] = "blocked"
    context["route_decision_path"] = str(
        _write_json(tmp_path / "tampered-route.json", tampered_route)
    )
    assert pytest_adapter.verification_plan(context) == []


def test_i01_embedded_route_decision_alone_is_insufficient(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    context = _execution_context(real_inputs)
    context["route_decision"]["cases"][0]["decision"] = "blocked"
    context["route_decision"]["cases"][0]["support_status"] = "unknown"
    assert pytest_adapter.verification_plan(context) == []


def test_i01_probe_file_raw_bytes_must_match_route_source_probe_hash(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    context = _execution_context(real_inputs)
    tampered_probe = tmp_path / "probe-with-extra-newline.json"
    tampered_probe.write_bytes(PROBE_PATH.read_bytes() + b"\n")
    context["probe_path"] = str(tampered_probe)
    assert pytest_adapter.verification_plan(context) == []


def test_i02_real_pilot_declares_all_required_environment_and_l3_inputs(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    records = pytest_adapter.required_inputs(real_inputs.case)
    assert records
    codes = {item["code"] for item in records}
    assert REQUIRED_INPUT_CODES <= codes, sorted(REQUIRED_INPUT_CODES - codes)
    for item in records:
        assert _required_keys(RequiredInput) <= set(item)
        assert isinstance(item["code"], str) and item["code"]
        assert isinstance(item["field"], str) and item["field"].startswith("/")
        assert isinstance(item["message"], str) and item["message"]
        assert item["blocking"] is True
    pairs = [(item["code"], item["field"]) for item in records]
    assert len(pairs) == len(set(pairs))
    assert not any(
        code.startswith(("manual_", "upstream_blocked"))
        for code in codes
    )


def _case_without_test_data_field(field: str) -> Callable[[dict[str, Any]], None]:
    def mutation(case: dict[str, Any]) -> None:
        case["test_data"].pop(field, None)

    return mutation


def _case_without_target_identifier(case: dict[str, Any]) -> None:
    case["target_object"].pop("identifier", None)


def _case_without_required_level(case: dict[str, Any]) -> None:
    case.pop("required_verification_level", None)


@pytest.mark.parametrize(
    ("mutation", "expected_code"),
    [
        pytest.param(
            _case_without_test_data_field("node_id"),
            "fixture_node_provenance",
            id="node-provenance",
        ),
        pytest.param(
            _case_without_test_data_field("input_bitstream"),
            "l3_input_bitstream_hash",
            id="input-bitstream",
        ),
        pytest.param(
            _case_without_test_data_field("default_decode_timeout_seconds"),
            "decode_timeout",
            id="decode-timeout",
        ),
        pytest.param(
            _case_without_test_data_field("default_work_dir"),
            "run_output_root",
            id="run-output-root",
        ),
        pytest.param(
            _case_without_target_identifier,
            "l3_sample_binary_hash",
            id="sample-binary",
        ),
        pytest.param(
            _case_without_required_level,
            "l3_device_serial_nfs_authorization",
            id="l3-authorization",
        ),
    ],
)
def test_i02_missing_case_inputs_produce_specific_typed_records(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
    expected_code: str,
) -> None:
    case = _mutate_case(real_inputs, mutation)
    records = pytest_adapter.required_inputs(case)
    matching = [item for item in records if item["code"] == expected_code]
    assert len(matching) == 1, records
    assert matching[0]["blocking"] is True
    assert matching[0]["field"].startswith("/")
    assert matching[0]["message"]


def test_i02_required_inputs_preserve_manual_and_blocked_separation(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    manual = pytest_adapter.required_inputs(
        _mutate_case(real_inputs, _case_manual)
    )
    blocked = pytest_adapter.required_inputs(
        _mutate_case(real_inputs, _case_blocked)
    )
    assert any(item["code"] == "manual_case" for item in manual)
    assert any(item["code"] == "upstream_blocked" for item in blocked)
    assert not any(item["code"] == "upstream_blocked" for item in manual)
    assert not any(item["code"] == "manual_case" for item in blocked)


def test_m01_successful_pilot_match_has_stable_reason_codes(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    result = pytest_adapter.match(real_inputs.case, real_inputs.probe)
    assert result["matched"] is True
    assert result["reason_codes"]
    assert all(
        isinstance(code, str) and re.fullmatch(r"[a-z0-9_.:-]+", code)
        for code in result["reason_codes"]
    )
    assert "pytest" in result["required_probe_sections"]


def _match_case_other_id(case: dict[str, Any]) -> None:
    case["id"] = "TC_GUI_999"


def _match_case_host_target(case: dict[str, Any]) -> None:
    case["routing"]["execution_target"] = "host"


def _match_case_generic_runtime(case: dict[str, Any]) -> None:
    case["routing"]["runtime"] = "generic"


def _match_case_other_node(case: dict[str, Any]) -> None:
    case["test_data"]["node_id"] = (
        "cases_pytest/test_ai_detect.py::"
        "TestAiDetect::test_01_pet_detect"
    )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_match_case_other_id, id="other-case-id"),
        pytest.param(_match_case_host_target, id="host-target"),
        pytest.param(_match_case_generic_runtime, id="generic-runtime"),
        pytest.param(_match_case_other_node, id="other-node"),
    ],
)
def test_m01_match_rejects_or_marks_non_pilot_pytest_as_unsupported(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    case = _mutate_case(real_inputs, mutation)
    result = pytest_adapter.match(case, real_inputs.probe)
    if result["matched"]:
        assert any(
            "unsupported" in code
            or "not_implemented" in code
            or code == "capability_gap"
            for code in result["reason_codes"]
        ), result
    else:
        assert result["reason_codes"]
        assert all(code for code in result["reason_codes"])


def test_m01_match_does_not_promote_an_unplannable_case(
    pytest_adapter: Any,
    real_inputs: RealInputs,
) -> None:
    case = _mutate_case(real_inputs, _match_case_other_node)
    match = pytest_adapter.match(case, real_inputs.probe)
    context = _execution_context(real_inputs)
    context["case"] = copy.deepcopy(case)
    plan = pytest_adapter.verification_plan(context)
    assert plan == []
    if match["matched"]:
        assert any(
            "unsupported" in code
            or code in {"c09_not_implemented", "capability_gap"}
            for code in match["reason_codes"]
        ), match


def _assert_run_relative_result_path(
    value: object,
    run_root: Path,
) -> None:
    assert isinstance(value, str) and value
    relative = Path(value)
    assert not relative.is_absolute(), value
    assert ".." not in relative.parts, value
    resolved = (run_root / relative).resolve(strict=True)
    assert resolved.is_relative_to(run_root.resolve()), value


def _assert_result_paths_are_run_relative(
    result: Mapping[str, Any],
    run_root: Path,
) -> None:
    assert isinstance(result.get("cwd"), str), result
    assert result["command"]["cwd"] == result["cwd"], result
    _assert_run_relative_result_path(result["cwd"], run_root)
    for key in ("stdout_path", "stderr_path", "xml_path"):
        assert isinstance(result.get(key), str), result
        _assert_run_relative_result_path(result[key], run_root)
    assert result["evidence_paths"]
    for value in result["evidence_paths"]:
        _assert_run_relative_result_path(value, run_root)
    for attachment in result["attachments"]:
        if isinstance(attachment, Mapping) and "path" in attachment:
            _assert_run_relative_result_path(attachment["path"], run_root)


def test_c01_valid_l3_record_passes_with_complete_run_relative_evidence(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    run_root = (tmp_path / "run").resolve()
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        run_root=run_root,
    )
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    assert result["verdict"] == "passed"
    assert result["failure_class"] is None
    assert result["reason_code"] is None
    assert result["source_revision"] == TARGET_COMMIT
    assert result["environment_fingerprint"] == RAW_ENVIRONMENT_FINGERPRINT
    assert result["device_id_masked"] == RAW_DEVICE_ID_MASKED
    assert result["retry_count"] == 0
    _assert_result_paths_are_run_relative(result, run_root)
    manifest_record = raw["execution_evidence"]["run_manifest"]
    manifest_path = Path(manifest_record["path"])
    assert manifest_path.is_relative_to(run_root)
    assert manifest_record["sha256"] == _sha256_file(manifest_path)
    assert manifest_path.relative_to(run_root).as_posix() in result["evidence_paths"]
    artifacts = raw["execution_evidence"]["artifacts"]
    assert len(
        {
            artifacts["stdout"]["path"],
            artifacts["stderr"]["path"],
            artifacts["junit"]["path"],
        }
    ) == 3
    for artifact in artifacts.values():
        assert artifact["sha256"] == _sha256_file(Path(artifact["path"]))
    serial_text = Path(raw["attachments"][0]["path"]).read_text(encoding="utf-8")
    for marker in (
        "SETUP_EXIT:0",
        "T043_EXIT:0",
        "T043_YUV:OK",
        "TEARDOWN_OK",
    ):
        assert marker in serial_text


def _binding_empty(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["binding"] = {}


def _binding_partial(raw: dict[str, Any]) -> None:
    binding = raw["execution_evidence"]["binding"]
    raw["execution_evidence"]["binding"] = {
        "source_design_sha256": binding["source_design_sha256"]
    }


def _binding_missing_key(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["binding"].pop("source_probe_sha256")


def _binding_extra_key(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["binding"]["source_adapter_sha256"] = {
        "expected": "a" * 64,
        "observed": "a" * 64,
    }


def _binding_forged_wrong_hash(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["binding"] = {
        key: {"expected": "a" * 64, "observed": "a" * 64}
        for key in SOURCE_BINDING_KEYS
    }


def _binding_malformed_value(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["binding"]["source_route_sha256"] = {
        "expected": "A" * 64,
        "observed": "A" * 64,
    }


def _binding_non_mapping(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["binding"]["source_test_cases_sha256"] = "actual"


def _binding_unequal(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["binding"]["source_route_sha256"]["observed"] = (
        "9" * 64
    )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda raw: raw["execution_evidence"].pop("binding"),
            id="binding-missing",
        ),
        pytest.param(_binding_empty, id="binding-empty"),
        pytest.param(_binding_partial, id="binding-partial"),
        pytest.param(_binding_missing_key, id="binding-key-missing"),
        pytest.param(_binding_extra_key, id="binding-key-additional"),
        pytest.param(_binding_forged_wrong_hash, id="binding-forged-wrong-hash"),
        pytest.param(_binding_malformed_value, id="binding-malformed-value"),
        pytest.param(_binding_non_mapping, id="binding-value-not-object"),
        pytest.param(_binding_unequal, id="binding-unequal"),
    ],
)
def test_c01_passed_requires_exact_actual_source_binding_matrix(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("binding", "source", "hash", "invalid", "mismatch"),
    )


def test_c01_route_binding_uses_actual_route_file_bytes(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    tampered_route = tmp_path / "route-with-extra-newline.json"
    tampered_route.write_bytes(ROUTE_PATH.read_bytes() + b"\n")
    raw["execution_context"]["route_decision_path"] = str(tampered_route)
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    _assert_not_passed(result, reason_tokens=("route", "binding", "hash"))


def test_c01_probe_binding_uses_actual_probe_file_bytes(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    tampered_probe = tmp_path / "probe-with-extra-newline.json"
    tampered_probe.write_bytes(PROBE_PATH.read_bytes() + b"\n")
    raw["execution_context"]["probe_path"] = str(tampered_probe)
    result = pytest_adapter.normalize_result(raw)
    _assert_adapter_result_schema(result)
    _assert_not_passed(result, reason_tokens=("probe", "binding", "hash"))


def _drop_raw_evidence_field(
    raw: dict[str, Any],
    field: str,
) -> None:
    value = raw.pop(field, None)
    if isinstance(value, str):
        raw["evidence_paths"] = [
            path for path in raw["evidence_paths"] if path != value
        ]


def _drop_stdout_and_stderr(raw: dict[str, Any]) -> None:
    _drop_raw_evidence_field(raw, "stdout_path")
    _drop_raw_evidence_field(raw, "stderr_path")


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_drop_stdout_and_stderr, id="only-junit"),
        pytest.param(
            lambda raw: _drop_raw_evidence_field(raw, "stdout_path"),
            id="stdout-missing",
        ),
        pytest.param(
            lambda raw: _drop_raw_evidence_field(raw, "stderr_path"),
            id="stderr-missing",
        ),
        pytest.param(
            lambda raw: _drop_raw_evidence_field(raw, "xml_path"),
            id="junit-missing",
        ),
    ],
)
def test_c01_passed_requires_stdout_stderr_and_junit(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("evidence", "stdout", "stderr", "junit"))


def _replace_evidence_path(
    raw: dict[str, Any],
    field: str,
    path: Path,
) -> None:
    previous = raw.get(field)
    raw[field] = str(path)
    raw["evidence_paths"] = [
        str(path) if value == previous else value
        for value in raw["evidence_paths"]
    ]
    if str(path) not in raw["evidence_paths"]:
        raw["evidence_paths"].append(str(path))


@pytest.mark.parametrize(
    "field",
    [
        pytest.param("stdout_path", id="stdout"),
        pytest.param("stderr_path", id="stderr"),
        pytest.param("xml_path", id="junit"),
    ],
)
def test_i03_passed_rejects_evidence_file_outside_run_root(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    field: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    outside = _write_run_file(
        tmp_path / "outside" / Path(raw[field]).name,
        "outside-run-evidence\n",
    )
    _replace_evidence_path(raw, field, outside)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("run", "outside", "path", "evidence"))


def _assert_path_resolves_outside(value: Path, run_root: Path) -> None:
    resolved = value.resolve(strict=True)
    assert not resolved.is_relative_to(run_root.resolve())


def _replace_output_file(
    raw: dict[str, Any],
    path: Path,
    *,
    archive_filename: str | None = None,
) -> None:
    previous = raw["execution_evidence"]["output"].get("path")
    raw["evidence_paths"] = [
        str(path) if value == previous else value
        for value in raw["evidence_paths"]
    ]
    if str(path) not in raw["evidence_paths"]:
        raw["evidence_paths"].append(str(path))
    size = path.stat().st_size if path.is_file() else 0
    digest = _sha256_file(path) if path.is_file() else None
    raw["execution_evidence"]["output"].update(
        {
            "path": str(path),
            "archive_filename": archive_filename or path.name,
            "size_bytes": size,
            "sha256": digest,
            "device_size_bytes": size,
            "device_sha256": digest,
        }
    )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda raw: _replace_output_file(
                raw,
                _write_run_file(
                    Path(raw["execution_context"]["run_root"])
                    / "artifacts"
                    / "wrong_name.yuv",
                    b"WRONG-NAME-YUV\n",
                ),
            ),
            id="wrong-archive-filename",
        ),
        pytest.param(
            lambda raw: _replace_output_file(
                raw,
                ADAPTER_PATH,
                archive_filename="out_043.yuv",
            ),
            id="adapter-source-as-yuv",
        ),
        pytest.param(
            lambda raw: _replace_output_file(
                raw,
                _write_run_file(
                    Path(raw["execution_context"]["run_root"])
                    / "artifacts"
                    / "renamed.yuv",
                    b"RENAMED-YUV\n",
                ),
                archive_filename="out_043.yuv",
            ),
            id="filename-claim-conflicts-with-path",
        ),
    ],
)
def test_c01_passed_binds_output_identity_to_declared_archive(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("output", "filename", "yuv", "archive"))


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda raw: raw["execution_evidence"]["output"].update(
                device_path="/tmp/not_out_043.yuv"
            ),
            id="wrong-device-path",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["output"].pop("device_path"),
            id="missing-device-path",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["output"].update(
                archive_filename="not_out_043.yuv"
            ),
            id="wrong-archive-name-evidence",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["output"].pop(
                "archive_filename"
            ),
            id="missing-archive-name-evidence",
        ),
    ],
)
def test_i03_passed_requires_declared_device_and_archive_identity(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("device", "archive", "output", "path"))


@pytest.mark.parametrize(
    "path_kind",
    [
        pytest.param("absolute-outside", id="absolute-outside"),
        pytest.param("dotdot-outside", id="dotdot-outside"),
        pytest.param("symlink-outside", id="symlink-outside"),
    ],
)
def test_i03_passed_rejects_output_path_escaping_run_root(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    path_kind: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    run_root = Path(raw["execution_context"]["run_root"])
    outside = _write_run_file(
        tmp_path / "outside" / "out_043.yuv",
        b"OUTSIDE-RUN-YUV\n",
    )
    if path_kind == "absolute-outside":
        output_path = outside
    elif path_kind == "dotdot-outside":
        output_path = run_root / "artifacts" / ".." / ".." / "outside" / "out_043.yuv"
    else:
        link = run_root / "artifacts" / "escaped-out_043.yuv"
        try:
            os.symlink(outside, link)
        except OSError as exc:
            pytest.skip(f"symbolic links unavailable: {exc}")
        output_path = link
    _assert_path_resolves_outside(output_path, run_root)
    _replace_output_file(raw, output_path)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("run", "outside", "output", "path"))


def _drop_execution_evidence_field(
    field: str,
) -> Callable[[dict[str, Any]], None]:
    def mutation(raw: dict[str, Any]) -> None:
        raw["execution_evidence"].pop(field, None)

    return mutation


def _drop_nested_evidence_field(
    group: str,
    field: str,
) -> Callable[[dict[str, Any]], None]:
    def mutation(raw: dict[str, Any]) -> None:
        raw["execution_evidence"][group].pop(field, None)

    return mutation


def _set_authorization_false(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["authorization"]["nfs"] = False


def _set_teardown_failed(raw: dict[str, Any]) -> None:
    raw["execution_evidence"]["teardown"]["succeeded"] = False


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_drop_execution_evidence_field("build"), id="build-missing"),
        pytest.param(
            _drop_nested_evidence_field("build", "build_id"),
            id="build-id-missing",
        ),
        pytest.param(
            _drop_nested_evidence_field("build", "evidence_path"),
            id="build-evidence-missing",
        ),
        pytest.param(_drop_execution_evidence_field("input"), id="input-missing"),
        pytest.param(
            _drop_nested_evidence_field("input", "sha256"),
            id="input-hash-missing",
        ),
        pytest.param(_drop_execution_evidence_field("sample"), id="sample-missing"),
        pytest.param(
            _drop_nested_evidence_field("sample", "sha256"),
            id="sample-hash-missing",
        ),
        pytest.param(_drop_execution_evidence_field("config"), id="config-missing"),
        pytest.param(
            _drop_nested_evidence_field("config", "sha256"),
            id="config-hash-missing",
        ),
        pytest.param(
            _drop_execution_evidence_field("authorization"),
            id="authorization-missing",
        ),
        pytest.param(
            _set_authorization_false,
            id="nfs-not-authorized",
        ),
        pytest.param(
            _drop_execution_evidence_field("teardown"),
            id="teardown-missing",
        ),
        pytest.param(_set_teardown_failed, id="teardown-failed"),
    ],
)
def test_c01_passed_l3_requires_build_input_sample_config_auth_and_teardown(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        level="L3",
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=(
            "build",
            "input",
            "sample",
            "config",
            "authorization",
            "teardown",
            "l3",
            "missing",
            "invalid",
        ),
    )


@pytest.mark.parametrize(
    "level",
    [
        pytest.param("L0", id="l0"),
        pytest.param("L1", id="l1"),
        pytest.param("L2", id="l2"),
    ],
)
def test_c01_product_pass_below_l3_is_rejected(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    level: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        level=level,
    )
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("level", "l3", "product", "pass"))


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda raw: raw.pop("source_revision"),
            id="revision-missing",
        ),
        pytest.param(
            lambda raw: raw.update(source_revision="UNKNOWN"),
            id="revision-unknown",
        ),
        pytest.param(
            lambda raw: raw.update(source_revision="0" * 40),
            id="revision-stale",
        ),
        pytest.param(
            lambda raw: raw.pop("environment_fingerprint"),
            id="fingerprint-missing",
        ),
        pytest.param(
            lambda raw: raw.update(environment_fingerprint="unknown"),
            id="fingerprint-unknown",
        ),
        pytest.param(
            lambda raw: raw.update(environment_fingerprint=""),
            id="fingerprint-empty",
        ),
    ],
)
def test_c01_passed_requires_known_revision_and_environment_fingerprint(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    if "source_revision" not in raw:
        raw["execution_context"]["repository"]["repository"]["git_head"] = "UNKNOWN"
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("revision", "fingerprint", "unknown", "missing", "stale"),
    )


def _raw_case_id_missing(raw: dict[str, Any]) -> None:
    raw["execution_context"]["case"].pop("id", None)


def _raw_case_id_invalid(raw: dict[str, Any]) -> None:
    raw["execution_context"]["case"]["id"] = "TC GUI 043 invalid"


def _raw_contract_id_missing(raw: dict[str, Any]) -> None:
    raw.pop("contract_id", None)


def _raw_contract_id_invalid(raw: dict[str, Any]) -> None:
    raw["contract_id"] = "bad contract/id"


def _raw_vector_id_missing(raw: dict[str, Any]) -> None:
    raw.pop("vector_id", None)


def _raw_vector_id_invalid(raw: dict[str, Any]) -> None:
    raw["vector_id"] = "bad vector/id"


def _raw_side_invalid(raw: dict[str, Any]) -> None:
    raw["side"] = "both"


def _raw_level_invalid(raw: dict[str, Any]) -> None:
    raw["level"] = "L9"


def _raw_attempt_bool(raw: dict[str, Any]) -> None:
    raw["attempt"] = True


def _raw_attempt_zero(raw: dict[str, Any]) -> None:
    raw["attempt"] = 0


def _raw_attempt_too_high(raw: dict[str, Any]) -> None:
    raw["attempt"] = 101


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_raw_case_id_missing, id="case-id-missing"),
        pytest.param(_raw_case_id_invalid, id="case-id-invalid"),
        pytest.param(_raw_contract_id_missing, id="contract-id-missing"),
        pytest.param(_raw_contract_id_invalid, id="contract-id-invalid"),
        pytest.param(_raw_vector_id_missing, id="vector-id-missing"),
        pytest.param(_raw_vector_id_invalid, id="vector-id-invalid"),
        pytest.param(_raw_side_invalid, id="side-invalid"),
        pytest.param(_raw_level_invalid, id="level-invalid"),
        pytest.param(_raw_attempt_bool, id="attempt-bool"),
        pytest.param(_raw_attempt_zero, id="attempt-zero"),
        pytest.param(_raw_attempt_too_high, id="attempt-too-high"),
    ],
)
def test_i04_invalid_result_coordinates_never_become_passed(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("coordinate", "case", "contract", "vector", "side", "level", "attempt", "invalid", "missing"),
    )


def test_i04_invalid_coordinate_result_ids_are_deterministic_and_non_colliding(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    missing_vector = _raw_result(
        tmp_path / "missing",
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    missing_vector.pop("vector_id")
    invalid_vector = _raw_result(
        tmp_path / "invalid",
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    invalid_vector["vector_id"] = "bad vector/id"
    first = pytest_adapter.normalize_result(missing_vector)
    repeated = pytest_adapter.normalize_result(copy.deepcopy(missing_vector))
    second = pytest_adapter.normalize_result(invalid_vector)
    for result in (first, repeated, second):
        _assert_adapter_result_schema(result)
        assert result["verdict"] != "passed"
        assert result["reason_code"]
    assert first["result_id"] == repeated["result_id"]
    assert first["result_id"] != second["result_id"]


def test_i03_fabricated_secrets_are_redacted_from_all_result_surfaces(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    stdout_secret = "TOP_SECRET_ARG"
    inline_secret = "TOP_SECRET_INLINE"
    bearer_secret = "TOP_SECRET_BEARER"
    password_secret = "TOP_SECRET_PASSWORD"
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw["argv"] = [
        "python",
        "--token",
        stdout_secret,
        f"--authorization=Bearer {bearer_secret}",
        "--password",
        password_secret,
    ]
    raw["expected"] = f"token={inline_secret} is rejected"
    raw["observed"] = f"Authorization: Bearer {bearer_secret}"
    raw["attachments"][0]["metadata"].update(
        {
            "password": password_secret,
            "note": f"Bearer {bearer_secret}",
        }
    )
    _refresh_strict_evidence(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    assert result["verdict"] == "passed"
    serialized = json.dumps(result, ensure_ascii=True)
    for secret in (
        stdout_secret,
        inline_secret,
        bearer_secret,
        password_secret,
    ):
        assert secret not in serialized, result
    assert "<redacted>" in result["expected"]
    assert "<redacted>" in result["observed"]
    assert "<redacted>" in result["command"]["argv"]
    attachment_text = json.dumps(result["attachments"])
    assert "<redacted>" in attachment_text


@pytest.mark.parametrize("retry_count", [0, 1, 2])
def test_m02_valid_attachments_device_and_retry_are_preserved(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    retry_count: int,
) -> None:
    run_root = (tmp_path / "run").resolve()
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        run_root=run_root,
    )
    raw["retry_count"] = retry_count
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    assert result["verdict"] == "passed"
    assert result["retry_count"] == retry_count
    assert result["device_id_masked"] == RAW_DEVICE_ID_MASKED
    assert len(result["attachments"]) == 1
    attachment = result["attachments"][0]
    assert attachment["kind"] == "serial_log"
    assert attachment["metadata"]["phase"] == "setup"
    _assert_run_relative_result_path(attachment["path"], run_root)


@pytest.mark.parametrize(
    "retry_count",
    [
        pytest.param(-1, id="negative"),
        pytest.param(101, id="too-high"),
        pytest.param(True, id="bool"),
        pytest.param("1", id="string"),
    ],
)
def test_m02_invalid_retry_count_fails_explicitly(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    retry_count: Any,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw["retry_count"] = retry_count
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("retry", "invalid", "audit"))


@pytest.mark.parametrize(
    "device_id",
    [
        pytest.param("", id="empty"),
        pytest.param(None, id="null"),
        pytest.param(43, id="wrong-type"),
    ],
)
def test_m02_invalid_masked_device_id_fails_explicitly(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    device_id: Any,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw["device_id_masked"] = device_id
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("device", "masked", "invalid", "audit"))


def _attachment_not_list(raw: dict[str, Any]) -> None:
    raw["attachments"] = "logs/serial.log"


def _attachment_missing_hash(raw: dict[str, Any]) -> None:
    raw["attachments"][0].pop("sha256", None)


def _attachment_wrong_hash(raw: dict[str, Any]) -> None:
    raw["attachments"][0]["sha256"] = "a" * 64


def _attachment_outside_run(raw: dict[str, Any]) -> None:
    run_root = Path(raw["execution_context"]["run_root"])
    outside = _write_run_file(
        run_root.parent / "outside-serial.log",
        "outside attachment\n",
    )
    raw["attachments"][0]["path"] = str(outside)
    raw["attachments"][0]["sha256"] = _sha256_file(outside)


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_attachment_not_list, id="not-list"),
        pytest.param(_attachment_missing_hash, id="hash-missing"),
        pytest.param(_attachment_wrong_hash, id="hash-wrong"),
        pytest.param(_attachment_outside_run, id="outside-run"),
    ],
)
def test_m02_invalid_attachments_fail_instead_of_being_discarded(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(result, reason_tokens=("attachment", "invalid", "run", "hash"))


def _rewrite_manifest(
    raw: dict[str, Any],
    mutation: Callable[[dict[str, Any]], None],
) -> Path:
    record = raw["execution_evidence"]["run_manifest"]
    path = Path(record["path"])
    payload = json.loads(path.read_text(encoding="utf-8"))
    mutation(payload)
    _write_json(path, payload)
    record["sha256"] = _sha256_file(path)
    return path


def _replace_manifest_bytes(raw: dict[str, Any], content: bytes) -> Path:
    record = raw["execution_evidence"]["run_manifest"]
    path = Path(record["path"])
    _write_run_file(path, content)
    record["sha256"] = _sha256_file(path)
    return path


def _replace_output_path(
    raw: dict[str, Any],
    path: Path,
    *,
    archive_filename: str | None = None,
) -> None:
    output = raw["execution_evidence"]["output"]
    output["path"] = str(path)
    output["archive_filename"] = archive_filename or path.name
    output["exists_after"] = path.is_file()
    if path.is_file():
        output["size_bytes"] = path.stat().st_size
        output["sha256"] = _sha256_file(path)
        output["device_size_bytes"] = path.stat().st_size
        output["device_sha256"] = _sha256_file(path)


def _rewrite_serial_observation(
    raw: dict[str, Any],
    *,
    omit_marker: str | None = None,
    device_path: str | None = None,
    device_size: int | None = None,
    device_sha256: str | None = None,
) -> None:
    attachment = next(
        item
        for item in raw["attachments"]
        if item.get("kind") == "serial_log"
    )
    output = raw["execution_evidence"]["output"]
    output_path = Path(output["path"])
    markers = [
        "SETUP_EXIT:0",
        "T043_EXIT:0",
        "T043_YUV:OK",
        "TEARDOWN_OK",
    ]
    lines = [marker for marker in markers if marker != omit_marker]
    lines.extend(
        [
            f"DEVICE_PATH:{device_path or output['device_path']}",
            f"DEVICE_SIZE:{device_size if device_size is not None else output_path.stat().st_size}",
            f"DEVICE_SHA256:{device_sha256 or _sha256_file(output_path)}",
        ]
    )
    _write_run_file(Path(attachment["path"]), "\n".join(lines) + "\n")


def _remove_success_marker(
    raw: dict[str, Any],
    inputs: RealInputs,
    marker: str,
) -> None:
    for field in ("stdout_path", "stderr_path"):
        path = Path(raw[field])
        text = path.read_text(encoding="utf-8")
        _write_run_file(path, text.replace(marker + "\n", ""))
    teardown = raw["execution_evidence"]["teardown"]
    teardown_path = Path(teardown["evidence_path"])
    if marker == "TEARDOWN_OK":
        _write_run_file(teardown_path, "TEARDOWN_ATTEMPTED\n")
    _rewrite_serial_observation(raw, omit_marker=marker)
    _refresh_strict_evidence(raw, inputs)


def _junit_mutation_test(
    raw: dict[str, Any],
    inputs: RealInputs,
    content: str,
) -> None:
    xml_path = Path(raw["xml_path"])
    _write_run_file(xml_path, content)
    _refresh_strict_evidence(raw, inputs)


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda raw: raw["execution_evidence"].pop("run_manifest", None),
            id="missing",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["run_manifest"].pop(
                "sha256",
                None,
            ),
            id="recorded-hash-missing",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["run_manifest"].update(
                sha256="0" * 64
            ),
            id="recorded-hash-wrong",
        ),
        pytest.param(
            lambda raw: _replace_manifest_bytes(raw, b"{not-json\n"),
            id="malformed-json",
        ),
        pytest.param(
            lambda raw: _rewrite_manifest(
                raw,
                lambda manifest: manifest.update(run_id="RUN-OTHER"),
            ),
            id="run-id-mismatch",
        ),
        pytest.param(
            lambda raw: _rewrite_manifest(
                raw,
                lambda manifest: manifest.update(case_id="TC_GUI_999"),
            ),
            id="case-id-mismatch",
        ),
        pytest.param(
            lambda raw: _rewrite_manifest(
                raw,
                lambda manifest: manifest["argv"].append("--forged"),
            ),
            id="argv-mismatch",
        ),
        pytest.param(
            lambda raw: _rewrite_manifest(
                raw,
                lambda manifest: manifest.update(cwd="forged/cwd"),
            ),
            id="cwd-mismatch",
        ),
        pytest.param(
            lambda raw: _rewrite_manifest(
                raw,
                lambda manifest: manifest["output"].update(
                    sha256="0" * 64
                ),
            ),
            id="output-mismatch",
        ),
        pytest.param(
            lambda raw: _rewrite_manifest(
                raw,
                lambda manifest: manifest["events"][1].update(
                    status="failed"
                ),
            ),
            id="decode-event-failed",
        ),
        pytest.param(
            lambda raw: _rewrite_manifest(
                raw,
                lambda manifest: manifest["source_bindings"][
                    "source_design_sha256"
                ].update(observed="0" * 64),
            ),
            id="source-binding-mismatch",
        ),
    ],
)
def test_c01_passed_requires_valid_run_local_manifest_binding(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("manifest", "run", "case", "argv", "cwd", "event", "hash"),
    )


def test_c01_passed_rejects_run_external_manifest(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    outside_manifest = (tmp_path / "outside" / "run-manifest.json").resolve()
    _write_strict_run_manifest(
        raw,
        real_inputs,
        manifest_path=outside_manifest,
    )
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("manifest", "run", "outside", "path"),
    )


@pytest.mark.parametrize(
    "source_path",
    [
        pytest.param(ADAPTER_PATH, id="adapter-source"),
        pytest.param(DESIGN_PATH, id="design-source"),
    ],
)
def test_c01_passed_rejects_known_source_bytes_renamed_as_yuv(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    source_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    run_root = Path(raw["execution_context"]["run_root"])
    forged_output = _write_run_file(
        run_root / "artifacts" / "out_043.yuv",
        source_path.read_bytes(),
    )
    _replace_output_path(raw, forged_output)
    _rewrite_serial_observation(raw)
    _refresh_strict_evidence(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("output", "source", "yuv", "evidence", "manifest", "custody"),
    )


def test_c01_passed_rejects_empty_device_serial_attachments(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw["attachments"] = []
    _refresh_strict_evidence(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("attachment", "serial", "device", "evidence"),
    )


@pytest.mark.parametrize(
    "marker",
    [
        pytest.param("SETUP_EXIT:0", id="setup-success-missing"),
        pytest.param("T043_EXIT:0", id="decode-exit-missing"),
        pytest.param("T043_YUV:OK", id="t043-yuv-ok-missing"),
        pytest.param("TEARDOWN_OK", id="teardown-success-missing"),
    ],
)
def test_c01_passed_requires_design_success_markers_in_serial_and_stdout(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    marker: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    _remove_success_marker(raw, real_inputs, marker)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("setup", "decode", "teardown", "marker", "serial", "yuv"),
    )


def test_c01_passed_rejects_shared_failed_stdout_stderr_junit(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    run_root = Path(raw["execution_context"]["run_root"])
    shared = _write_run_file(
        run_root / "logs" / "shared-failure.log",
        "1 failed, 1 error\n"
        '<testsuite tests="1" failures="1" errors="1">'
        '<testcase classname="TestH264DecodeSample1" '
        'name="test_01_baseline_decode_ok">'
        "<failure>assertion failed</failure>"
        "</testcase></testsuite>\n",
    )
    raw["stdout_path"] = str(shared)
    raw["stderr_path"] = str(shared)
    raw["xml_path"] = str(shared)
    _refresh_strict_evidence(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("evidence", "junit", "failure", "shared", "stdout", "stderr"),
    )


@pytest.mark.parametrize(
    "junit",
    [
        pytest.param(
            '<testsuite tests="1" failures="1" errors="0">'
            '<testcase classname="TestH264DecodeSample1" '
            'name="test_01_baseline_decode_ok" /></testsuite>\n',
            id="failure-count-nonzero",
        ),
        pytest.param(
            '<testsuite tests="1" failures="0" errors="1">'
            '<testcase classname="TestH264DecodeSample1" '
            'name="test_01_baseline_decode_ok" /></testsuite>\n',
            id="error-count-nonzero",
        ),
        pytest.param(
            '<testsuite tests="1" failures="0" errors="0">'
            '</testsuite>\n',
            id="target-testcase-missing",
        ),
        pytest.param(
            '<testsuite tests="2" failures="0" errors="0">'
            '<testcase classname="TestH264DecodeSample1" '
            'name="test_01_baseline_decode_ok" />'
            '<testcase classname="TestH264DecodeSample1" '
            'name="test_02_other" /></testsuite>\n',
            id="testcase-not-unique",
        ),
        pytest.param(
            '<testsuite tests="1" failures="0" errors="0">'
            '<testcase classname="OtherCase" name="other_test" />'
            '</testsuite>\n',
            id="wrong-target-testcase",
        ),
        pytest.param(
            '<testsuite tests="1" failures="0" errors="0">',
            id="malformed-xml",
        ),
        pytest.param(
            '<!DOCTYPE testsuite [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            '<testsuite tests="1" failures="0" errors="0">'
            '<testcase classname="TestH264DecodeSample1" '
            'name="test_01_baseline_decode_ok">&xxe;</testcase>'
            '</testsuite>\n',
            id="external-entity",
        ),
    ],
)
def test_c01_passed_requires_safe_successful_junit(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    junit: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    _junit_mutation_test(raw, real_inputs, junit)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("junit", "xml", "testcase", "failure", "error", "safe"),
    )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda raw: raw["execution_evidence"].pop("artifacts", None),
            id="artifact-hashes-missing",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["artifacts"]["stdout"].pop(
                "sha256",
                None,
            ),
            id="stdout-hash-missing",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["artifacts"]["stderr"].update(
                sha256="0" * 64
            ),
            id="stderr-hash-wrong",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["artifacts"]["junit"].update(
                sha256="0" * 64
            ),
            id="junit-hash-wrong",
        ),
    ],
)
def test_c01_passed_requires_recorded_evidence_hashes(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("artifact", "evidence", "hash", "stdout", "stderr", "junit"),
    )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda raw: raw["execution_evidence"]["output"].update(
                device_size_bytes=(
                    raw["execution_evidence"]["output"]["size_bytes"] + 1
                )
            ),
            id="device-size-mismatch",
        ),
        pytest.param(
            lambda raw: raw["execution_evidence"]["output"].update(
                device_sha256="0" * 64
            ),
            id="device-hash-mismatch",
        ),
        pytest.param(
            lambda raw: _rewrite_serial_observation(
                raw,
                device_sha256="0" * 64,
            ),
            id="serial-device-hash-mismatch",
        ),
        pytest.param(
            lambda raw: _rewrite_serial_observation(
                raw,
                device_size=1,
            ),
            id="serial-device-size-mismatch",
        ),
    ],
)
def test_c01_passed_device_observation_matches_archive(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("device", "serial", "size", "hash", "archive", "output"),
    )


def _forge_default_work_dir(raw: dict[str, Any]) -> None:
    raw["execution_context"]["case"]["test_data"]["default_work_dir"] = "/tmp/forged"
    raw["execution_evidence"]["output"]["device_path"] = "/tmp/forged/out_043.yuv"


def _forge_output_file(raw: dict[str, Any]) -> None:
    forged_name = "forged_043.yuv"
    old_path = Path(raw["execution_evidence"]["output"]["path"])
    forged_path = old_path.with_name(forged_name)
    forged_path.write_bytes(old_path.read_bytes())
    raw["execution_context"]["case"]["test_data"]["output_file"] = forged_name
    raw["execution_evidence"]["output"]["device_path"] = f"/tmp/{forged_name}"
    _replace_output_path(raw, forged_path, archive_filename=forged_name)


def _forge_target_object(raw: dict[str, Any]) -> None:
    forged_sample = "sample_forged_decoder"
    raw["execution_context"]["case"]["target_object"]["identifier"] = forged_sample
    raw["execution_evidence"]["sample"]["binary"] = forged_sample


def _forge_input_bitstream(raw: dict[str, Any]) -> None:
    forged_name = "forged-baseline.h264"
    run_root = Path(raw["execution_context"]["run_root"])
    forged_path = _write_run_file(
        run_root / "inputs" / forged_name,
        b"FORGED-H264-INPUT\n",
    )
    raw["execution_context"]["case"]["test_data"]["input_bitstream"] = forged_name
    raw["execution_evidence"]["input"]["bitstream"] = forged_name
    raw["execution_evidence"]["input"]["evidence_path"] = str(forged_path)


def _forge_node_id(raw: dict[str, Any]) -> None:
    raw["execution_context"]["case"]["test_data"]["node_id"] = (
        "cases_pytest/test_h264_decode.py::"
        "TestH264DecodeSample1::test_02_forged"
    )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_forge_default_work_dir, id="default-work-dir"),
        pytest.param(_forge_output_file, id="output-file"),
        pytest.param(_forge_target_object, id="target-object"),
        pytest.param(_forge_input_bitstream, id="input-bitstream"),
        pytest.param(_forge_node_id, id="node-id"),
    ],
)
def test_c01_passed_context_case_matches_bound_design_case(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    if raw["attachments"]:
        _rewrite_serial_observation(raw)
    _refresh_strict_evidence(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("case", "design", "semantic", "match", "mismatch", "binding"),
    )


def _route_validation_set(
    field: str,
    value: Any,
) -> Callable[[dict[str, Any]], None]:
    def mutation(route: dict[str, Any]) -> None:
        route["repository_validation"][field] = value

    return mutation


def _route_validation_pop(
    field: str,
) -> Callable[[dict[str, Any]], None]:
    def mutation(route: dict[str, Any]) -> None:
        route["repository_validation"].pop(field, None)

    return mutation


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(_route_validation_pop("status_digest"), id="status-missing"),
        pytest.param(
            _route_validation_set("status_digest", "0" * 64),
            id="status-not-probe",
        ),
        pytest.param(
            _route_validation_set("status_digest", "A" * 64),
            id="status-not-lowercase",
        ),
        pytest.param(
            _route_validation_set("branch", "feature"),
            id="branch-mismatch",
        ),
        pytest.param(
            _route_validation_set("checked_file_count", 51),
            id="checked-files-mismatch",
        ),
        pytest.param(
            _route_validation_set("checked_directory_count", 1),
            id="checked-directories-mismatch",
        ),
        pytest.param(
            _route_validation_set("checked_evidence_count", 55),
            id="checked-evidence-mismatch",
        ),
        pytest.param(
            _route_validation_set("directories_considered", 5),
            id="directories-considered-mismatch",
        ),
        pytest.param(
            _route_validation_set("files_considered", 51),
            id="files-considered-mismatch",
        ),
        pytest.param(
            _route_validation_set(
                "scope",
                {
                    "repository_root": True,
                    "git_head": True,
                    "git_status": True,
                    "file_sha256": False,
                    "file_size": True,
                    "directory_metadata": True,
                    "scan_metadata": True,
                },
            ),
            id="scope-mismatch",
        ),
        pytest.param(
            _route_validation_set("claim_level", "L2"),
            id="claim-level-wrong",
        ),
        pytest.param(
            _route_validation_pop("claim_level"),
            id="claim-level-missing",
        ),
        pytest.param(
            _route_validation_set("not_l2_or_l3", False),
            id="not-l2-or-l3-false",
        ),
        pytest.param(
            _route_validation_pop("not_l2_or_l3"),
            id="not-l2-or-l3-missing",
        ),
    ],
)
def test_i01_plan_consumes_route_probe_status_counts_scope_and_claim(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    context = _context_with_route(real_inputs, tmp_path, mutation)
    assert pytest_adapter.verification_plan(context) == []


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda context: context.pop(
                "current_repository_status_digest",
                None,
            ),
            id="current-status-missing",
        ),
        pytest.param(
            lambda context: context.update(
                current_repository_status_digest="0" * 64
            ),
            id="current-status-stale",
        ),
        pytest.param(
            lambda context: context.update(
                current_repository_status_digest="A" * 64
            ),
            id="current-status-malformed",
        ),
    ],
)
def test_i01_plan_requires_current_repository_status_to_match_route_and_probe(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    context = _execution_context(real_inputs)
    mutation(context)
    assert pytest_adapter.verification_plan(context) == []


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda route: route.pop("summary", None),
            id="summary-missing",
        ),
        pytest.param(
            lambda route: route["summary"].update(total=2),
            id="total-wrong",
        ),
        pytest.param(
            lambda route: route["summary"].update(routed=0),
            id="routed-wrong",
        ),
        pytest.param(
            lambda route: route["summary"].update(capability_gap=1),
            id="capability-gap-wrong",
        ),
        pytest.param(
            lambda route: route["summary"].update(blocked=1),
            id="blocked-wrong",
        ),
    ],
)
def test_i01_plan_requires_route_summary_to_match_single_routed_case(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    context = _context_with_route(real_inputs, tmp_path, mutation)
    assert pytest_adapter.verification_plan(context) == []


@pytest.mark.parametrize(
    "cwd_kind",
    [
        pytest.param("outside-existing", id="outside-existing"),
        pytest.param("outside-nonexistent", id="outside-nonexistent"),
        pytest.param("dotdot-inside", id="dotdot-inside"),
        pytest.param("inside-nonexistent", id="inside-nonexistent"),
        pytest.param("symlink-outside", id="symlink-outside"),
    ],
)
def test_i03_passed_requires_existing_run_local_cwd(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    cwd_kind: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    run_root = Path(raw["execution_context"]["run_root"])
    if cwd_kind == "outside-existing":
        cwd = tmp_path / "outside-cwd"
        cwd.mkdir()
    elif cwd_kind == "outside-nonexistent":
        cwd = tmp_path / "outside-missing-cwd"
    elif cwd_kind == "dotdot-inside":
        cwd = run_root / "logs" / ".." / "controlled-repository"
    elif cwd_kind == "inside-nonexistent":
        cwd = run_root / "missing-cwd"
    else:
        outside = tmp_path / "symlink-target"
        outside.mkdir()
        cwd = run_root / "symlink-cwd"
        try:
            os.symlink(outside, cwd, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"symbolic links unavailable: {exc}")
    raw["cwd"] = str(cwd)
    _write_strict_run_manifest(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("cwd", "run", "directory", "missing", "outside", "symlink"),
    )


@pytest.mark.parametrize(
    ("field", "value", "secret"),
    [
        pytest.param(
            "started_at",
            "2026-11-20 10:00:00",
            None,
            id="started-without-t",
        ),
        pytest.param(
            "started_at",
            "2026-11-20T10:00:00",
            None,
            id="started-without-timezone",
        ),
        pytest.param(
            "started_at",
            "token=TIMESTAMP_SECRET_321",
            "TIMESTAMP_SECRET_321",
            id="started-secret-text",
        ),
        pytest.param(
            "finished_at",
            "2026-11-20T10:00:00",
            None,
            id="finished-without-timezone",
        ),
        pytest.param(
            "finished_at",
            "not-a-time",
            None,
            id="finished-invalid",
        ),
    ],
)
def test_t01_passed_requires_timezone_aware_rfc3339_timestamps(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    field: str,
    value: str,
    secret: str | None,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw[field] = value
    _write_strict_run_manifest(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("time", "timestamp", "rfc3339", "timezone", "invalid"),
    )
    if secret is not None:
        assert secret not in json.dumps(result, ensure_ascii=True)


def test_t01_passed_rejects_finished_before_started(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw["started_at"] = RAW_FINISHED_AT
    raw["finished_at"] = RAW_STARTED_AT
    _write_strict_run_manifest(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("time", "timestamp", "order", "start", "finish"),
    )


def test_t01_passed_accepts_offset_rfc3339_timestamps(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw["started_at"] = "2026-11-20T18:00:00+08:00"
    raw["finished_at"] = "2026-11-20T18:00:10+08:00"
    _write_strict_run_manifest(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    assert result["verdict"] == "passed"


@pytest.mark.parametrize(
    "fingerprint",
    [
        pytest.param("--------", id="punctuation-only"),
        pytest.param("abc", id="too-short"),
        pytest.param("A" * 64, id="uppercase-sha"),
        pytest.param("g" * 64, id="non-hex"),
        pytest.param("unknown", id="unknown"),
        pytest.param("SHA256:" + "f" * 64, id="prefixed"),
    ],
)
def test_c01_passed_requires_lowercase_sha256_environment_fingerprint(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    fingerprint: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw["environment_fingerprint"] = fingerprint
    _write_strict_run_manifest(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("environment", "fingerprint", "sha256", "lowercase", "invalid"),
    )


def test_i03_uri_userinfo_and_basic_auth_are_redacted_from_success_surfaces(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    postgres_secret = "URI_SECRET_789"
    basic_secret = "BASIC_SECRET_654"
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    raw["expected"] = (
        f"postgresql://user:{postgres_secret}@db.example/app must fail"
    )
    raw["observed"] = (
        f"https://user:{basic_secret}@example.com/path returned 500"
    )
    raw["attachments"][0]["metadata"].update(
        {
            "database": (
                f"mysql://tester:{postgres_secret}@db.example/app"
            ),
            "note": (
                f"Authorization: Basic {basic_secret}"
            ),
        }
    )
    _refresh_strict_evidence(raw, real_inputs)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    serialized = json.dumps(result, ensure_ascii=True)
    assert postgres_secret not in serialized
    assert basic_secret not in serialized
    assert "<redacted>" in serialized


def test_i03_uri_secret_is_redacted_from_failure_reason_and_provenance(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
) -> None:
    reason_secret = "REASON_SECRET_147"
    revision_secret = "REVISION_SECRET_654"
    environment_secret = "ENVIRONMENT_SECRET_852"
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={
            "kind": "dependency_missing",
            "failure_class": "toolchain_missing",
            "reason_code": (
                f"postgresql://user:{reason_secret}@db.example/app"
            ),
        },
        exit_code=4,
    )
    raw["source_revision"] = f"token={revision_secret}"
    raw["environment_fingerprint"] = f"Bearer {environment_secret}"
    raw["expected"] = (
        f"https://user:{reason_secret}@example.com should be unavailable"
    )
    raw["observed"] = f"password={environment_secret}"
    raw["attachments"][0]["metadata"]["uri"] = (
        f"mysql://user:{reason_secret}@db.example/app"
    )
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    serialized = json.dumps(result, ensure_ascii=True)
    for secret in (
        reason_secret,
        revision_secret,
        environment_secret,
    ):
        assert secret not in serialized


@pytest.mark.parametrize("field", ["stdout", "stderr", "junit", "attachment", "evidence"])
def test_i03_secret_like_evidence_filename_is_rejected(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    field: str,
) -> None:
    secret = "TOP_SECRET_SERIAL_456"
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    run_root = Path(raw["execution_context"]["run_root"])
    if field in {"stdout", "stderr", "junit"}:
        old_path = Path(raw[f"{field}_path"] if field != "junit" else raw["xml_path"])
        secret_path = _write_run_file(
            run_root / "logs" / f"token={secret}.log",
            old_path.read_bytes(),
        )
        raw["xml_path" if field == "junit" else f"{field}_path"] = str(secret_path)
        _refresh_strict_evidence(raw, real_inputs)
    elif field == "attachment":
        old_path = Path(raw["attachments"][0]["path"])
        secret_path = _write_run_file(
            run_root / "logs" / f"token={secret}.log",
            old_path.read_bytes(),
        )
        raw["attachments"][0]["path"] = str(secret_path)
        _refresh_strict_evidence(raw, real_inputs)
    else:
        secret_path = _write_run_file(
            run_root / "logs" / f"token={secret}.log",
            "extra evidence\n",
        )
        raw["evidence_paths"].append(str(secret_path))
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("secret", "filename", "evidence", "path", "redacted"),
    )
    assert secret not in json.dumps(result, ensure_ascii=True)


@pytest.mark.parametrize("side", ["js", "native"])
def test_i04_single_route_rejects_js_or_native_side(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    side: str,
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
        side=side,
    )
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("route", "single", "side", "coordinate", "js", "native"),
    )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda raw: raw["execution_context"].pop("route_kind", None),
            id="route-kind-missing",
        ),
        pytest.param(
            lambda raw: raw["execution_context"].update(route_kind="SINGLE"),
            id="route-kind-invalid",
        ),
        pytest.param(
            lambda raw: raw["execution_context"].update(route_kind="dual"),
            id="dual-not-implemented",
        ),
    ],
)
def test_i04_route_kind_missing_invalid_or_dual_never_passes(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    tmp_path: Path,
    mutation: Callable[[dict[str, Any]], None],
) -> None:
    raw = _raw_result(
        tmp_path,
        real_inputs,
        adapter_classification={"kind": "passed"},
    )
    mutation(raw)
    result = _assert_adapter_result_schema(
        pytest_adapter.normalize_result(raw)
    )
    _assert_not_passed(
        result,
        reason_tokens=("route", "kind", "coordinate", "dual", "invalid", "missing"),
    )


@pytest.mark.parametrize(
    "framework_hint",
    [
        pytest.param(None, id="hint-missing"),
        pytest.param("gtest", id="cross-domain-hint"),
    ],
)
def test_m01_selected_pytest_route_is_not_overturned_by_framework_hint(
    pytest_adapter: Any,
    real_inputs: RealInputs,
    framework_hint: str | None,
) -> None:
    case = real_inputs.case
    if framework_hint is None:
        case["routing"].pop("framework_hint", None)
    else:
        case["routing"]["framework_hint"] = framework_hint
    match = pytest_adapter.match(case, real_inputs.probe)
    context = _execution_context(real_inputs)
    context["case"] = copy.deepcopy(case)
    plan = pytest_adapter.verification_plan(context)
    assert match["matched"] is True, match
    assert plan, (match, plan)
    assert {step["level"] for step in plan} >= {"L0", "L1", "L2", "L3"}
