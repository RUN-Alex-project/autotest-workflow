from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import pytest

from tests.routing.conftest import (
    ADAPTER_VERSION,
    DesignBundle,
    assert_cli_success,
    capability,
    create_design_bundle,
    create_git_fixture,
    probe_document,
    route_case_result,
    routing_case,
    run_probe_cli,
    write_probe,
)


pytestmark = pytest.mark.routing

DRAFT_DESIGN = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "contracts"
    / "draft-design.yaml"
)

CLEANUP_LOCK_TIMEOUT_SECONDS = 1.0
CLEANUP_LOCK_POLL_SECONDS = 0.01


def _case_design(
    tmp_path: Path,
    contract_helpers: Any,
    case_id: str,
    *,
    routing: Mapping[str, Any],
    automation_status: str = "automatable",
    automation_blockers: Sequence[str] = (),
) -> DesignBundle:
    case = routing_case(
        case_id,
        routing=routing,
        title=f"Route boundary case {case_id}",
        automation_status=automation_status,
        automation_blockers=automation_blockers,
    )
    return create_design_bundle(
        tmp_path / "design" / case_id,
        case,
        contract_helpers,
    )


def _write_route_probe(
    tmp_path: Path,
    contract_helpers: Any,
    design: DesignBundle,
    capabilities: Sequence[Mapping[str, Any]],
    *,
    adapter_versions: Sequence[Mapping[str, str]] | None = None,
    mutate: Callable[[dict[str, Any]], None] | None = None,
) -> Path:
    repository = tmp_path / "repository" / design.design_path.parent.name
    repository.mkdir(parents=True, exist_ok=True)
    probe = probe_document(
        design,
        repository=repository,
        capabilities=capabilities,
        adapter_versions=adapter_versions,
    )
    if mutate is not None:
        mutate(probe)
    return write_probe(
        tmp_path / "probe" / f"{design.design_path.parent.name}.json",
        probe,
        contract_helpers,
    )


def _run_route(
    run_cli: Callable[..., Any],
    design: Path,
    probe: Path,
    output: Path,
    *,
    extra: Sequence[object] = (),
    read_output: bool = True,
) -> tuple[Any, dict[str, Any] | None]:
    result = run_cli(
        "route_cases.py",
        [
            "--design",
            design,
            "--probe",
            probe,
            "--output",
            output,
            *extra,
        ],
        cwd=design.parent,
    )
    route = None
    if read_output and output.is_file():
        route = json.loads(output.read_text(encoding="utf-8"))
        assert isinstance(route, dict)
    return result, route


def _assert_success_route(
    result: Any,
    route: dict[str, Any] | None,
    contract_helpers: Any,
) -> dict[str, Any]:
    assert_cli_success(result, contract_helpers)
    assert route is not None
    contract_helpers.get_schema_repository().validate(
        "route-decision-1.0.schema.json",
        route,
    )
    return route


def _assert_exit4_written_route(
    result: Any,
    route: dict[str, Any] | None,
    contract_helpers: Any,
) -> dict[str, Any]:
    contract_helpers.assert_cli_error(
        result,
        4,
        "capability_gap",
    )
    assert route is not None
    contract_helpers.get_schema_repository().validate(
        "route-decision-1.0.schema.json",
        route,
    )
    assert route["summary"] == {
        "total": 1,
        "routed": 0,
        "capability_gap": 0,
        "blocked": 1,
    }
    return route


def _ready_git_repository(tmp_path: Path) -> Path:
    return create_git_fixture(
        tmp_path / "ready-git-repository",
        files={
            "pytest.ini": "[pytest]\ntestpaths = tests\n",
            "src/feature.py": (
                "def feature(value):\n"
                "    return value\n"
            ),
            "tests/test_sample.py": (
                "from src.feature import feature\n\n"
                "def test_sample():\n"
                "    assert feature(1) == 1\n"
            ),
        },
    )


def _porcelain_digest(repository: Path) -> str:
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
    records = sorted(
        record for record in completed.stdout.split(b"\x00") if record
    )
    return hashlib.sha256(b"\x00".join(records)).hexdigest()


def _clear_readonly_and_retry(
    function: Callable[..., Any],
    path: str,
    exc_info: tuple[Any, Any, Any],
) -> None:
    error = exc_info[1]
    if not isinstance(error, PermissionError):
        if error is None:
            raise RuntimeError(f"cleanup failed without an exception: {path}")
        raise error
    os.chmod(path, stat.S_IMODE(os.stat(path).st_mode) | stat.S_IWRITE)
    deadline = time.monotonic() + CLEANUP_LOCK_TIMEOUT_SECONDS
    while True:
        try:
            function(path)
            return
        except PermissionError as retry_error:
            if (
                getattr(retry_error, "winerror", None) != 32
                or time.monotonic() >= deadline
            ):
                raise
            time.sleep(CLEANUP_LOCK_POLL_SECONDS)


def _remove_test_repository(repository: Path, tmp_path: Path) -> None:
    root = repository.resolve(strict=True)
    pytest_tmp_root = tmp_path.resolve(strict=True)
    if (
        root == pytest_tmp_root
        or root.parent != pytest_tmp_root
        or not (root / ".git").is_dir()
    ):
        raise AssertionError(
            f"refusing to remove non-test repository path: {root}"
        )
    shutil.rmtree(root, onerror=_clear_readonly_and_retry)


def test_clear_readonly_retries_transient_win32_sharing_violation(
    tmp_path: Path,
) -> None:
    path = tmp_path / "locked-directory"
    path.mkdir()
    attempts = 0
    initial_error = PermissionError(
        13,
        "The process cannot access the file because it is being used",
        str(path),
    )
    setattr(initial_error, "winerror", 32)

    def remove_locked_path(value: str) -> None:
        nonlocal attempts
        assert value == str(path)
        attempts += 1
        if attempts < 3:
            transient_error = PermissionError(
                13,
                "The process cannot access the file because it is being used",
                value,
            )
            setattr(transient_error, "winerror", 32)
            raise transient_error

    _clear_readonly_and_retry(
        remove_locked_path,
        str(path),
        (PermissionError, initial_error, None),
    )

    assert attempts == 3


def _assert_live_repository_validation(route: Mapping[str, Any]) -> None:
    validation = route.get("repository_validation")
    assert isinstance(validation, dict), route
    mode = str(validation.get("mode", "")).casefold()
    assert mode and mode != "supplied_snapshot", validation
    assert any(
        token in mode
        for token in ("live", "verified", "current", "checked")
    ), validation


@pytest.mark.parametrize(
    ("automation_status", "reason_code"),
    [
        pytest.param("manual", "manual_case", id="manual"),
        pytest.param("blocked", None, id="blocked"),
    ],
)
def test_manual_and_blocked_cases_remain_explicit_gaps_with_reasons(
    automation_status: str,
    reason_code: str | None,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    marker = f"{automation_status.upper()}_REASON_MUST_BE_PRESERVED"
    design = _case_design(
        tmp_path,
        contract_helpers,
        f"TC-ROUTE-{automation_status.upper()}",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
        automation_status=automation_status,
        automation_blockers=[marker],
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [capability("pytest")],
    )
    output = tmp_path / f"{automation_status}-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = _assert_success_route(result, route, contract_helpers)
    case_result = route_case_result(
        payload,
        f"TC-ROUTE-{automation_status.upper()}",
    )
    assert case_result["decision"] == "capability_gap"
    assert case_result["support_status"] == "unsupported"
    assert case_result["route"] is None
    assert case_result["routes_by_side"] is None
    assert case_result["comparison"] is None
    assert case_result["reason_codes"]
    if reason_code is not None:
        assert reason_code in case_result["reason_codes"]
    assert marker in json.dumps(case_result, ensure_ascii=False)
    assert payload["summary"]["capability_gap"] == 1
    assert payload["summary"]["routed"] == 0
    assert payload["summary"]["blocked"] == 0


@pytest.mark.parametrize(
    ("field_name", "empty_value"),
    [
        pytest.param("target_object", {}, id="target-object"),
        pytest.param("actions", [], id="actions"),
        pytest.param("success_criteria", [], id="success-criteria"),
    ],
)
@pytest.mark.parametrize("variant", ["missing", "empty"])
def test_missing_or_empty_required_business_field_is_an_input_blocker(
    field_name: str,
    empty_value: object,
    variant: str,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    case_id = f"TC-ROUTE-INPUT-{field_name.upper()}-{variant.upper()}"
    case = routing_case(
        case_id,
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    if variant == "missing":
        case.pop(field_name)
    else:
        case[field_name] = copy.deepcopy(empty_value)
    design = create_design_bundle(
        tmp_path / "design" / case_id,
        case,
        contract_helpers,
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [capability("pytest")],
    )
    output = tmp_path / f"{variant}-{field_name}-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        3,
        "input_blocker",
    )
    contract_helpers.assert_error_mentions(payload, field_name)
    assert route is None
    assert not output.exists()


def test_schema_type_error_precedes_missing_business_field(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    case = routing_case(
        "TC-ROUTE-SCHEMA-PRIORITY",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    case.pop("actions")
    case["success_criteria"] = "not-a-string-array"
    design = create_design_bundle(
        tmp_path / "design" / "TC-ROUTE-SCHEMA-PRIORITY",
        case,
        contract_helpers,
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [capability("pytest")],
    )
    output = tmp_path / "schema-priority-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(payload, "success_criteria")
    assert route is None
    assert not output.exists()


def test_cross_domain_hint_cannot_promote_ready_adapter_or_escape_surface(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _case_design(
        tmp_path,
        contract_helpers,
        "TC-ROUTE-CROSS-DOMAIN-HINT",
        routing={
            "test_surface": "js_api",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "gtest",
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [
            capability("gtest", support_status="ready"),
            capability(
                "node_js",
                support_status="skeleton",
                missing=["execution_entry"],
                execution_entry=False,
            ),
        ],
    )
    output = tmp_path / "cross-domain-hint-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = _assert_success_route(result, route, contract_helpers)
    case_result = route_case_result(
        payload,
        "TC-ROUTE-CROSS-DOMAIN-HINT",
    )
    assert case_result["decision"] == "capability_gap"
    assert case_result["support_status"] == "skeleton"
    assert case_result["adapter_id"] == "node_js"
    assert case_result["adapter_id"] != "gtest"
    assert case_result["route"] is None
    assert case_result["required_inputs"]


def test_ready_support_status_outranks_framework_hint_in_same_domain(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _case_design(
        tmp_path,
        contract_helpers,
        "TC-ROUTE-SUPPORT-PRIORITY",
        routing={
            "test_surface": "js_api",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "js_binding_host",
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [
            capability(
                "js_binding_host",
                support_status="skeleton",
                missing=["execution_entry"],
                execution_entry=False,
            ),
            capability("node_js", support_status="ready"),
        ],
    )
    output = tmp_path / "support-priority-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = _assert_success_route(result, route, contract_helpers)
    case_result = route_case_result(
        payload,
        "TC-ROUTE-SUPPORT-PRIORITY",
    )
    assert case_result["decision"] == "routed"
    assert case_result["support_status"] == "ready"
    assert case_result["adapter_id"] == "node_js"
    assert case_result["route"]["framework"] != "binding_host"


@pytest.mark.parametrize(
    ("hint", "expected_exit", "expected_decision"),
    [
        pytest.param(None, 4, "blocked", id="near-tie-no-hint"),
        pytest.param(
            "node_js",
            0,
            "routed",
            id="near-tie-unique-node-hint",
        ),
    ],
)
def test_near_tie_needs_one_exact_hint_to_break_ambiguity(
    hint: str | None,
    expected_exit: int,
    expected_decision: str,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    case_id = f"TC-ROUTE-TIE-{str(hint).upper()}"
    design = _case_design(
        tmp_path,
        contract_helpers,
        case_id,
        routing={
            "test_surface": "js_api",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": hint,
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [
            capability("node_js", support_status="ready"),
            capability("js_binding_host", support_status="ready"),
        ],
    )
    output = tmp_path / f"tie-{str(hint).lower()}-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    if expected_exit == 4:
        payload = _assert_exit4_written_route(
            result,
            route,
            contract_helpers,
        )
        case_result = route_case_result(payload, case_id)
        assert case_result["decision"] == expected_decision
        assert case_result["support_status"] == "unknown"
        assert case_result["route"] is None
        assert "ambiguous_route" in case_result["reason_codes"]
        assert case_result["required_inputs"]
    else:
        payload = _assert_success_route(result, route, contract_helpers)
        case_result = route_case_result(payload, case_id)
        assert case_result["decision"] == expected_decision
        assert case_result["adapter_id"] == "node_js"


def test_incomplete_supported_domain_facts_block_instead_of_guessing(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _case_design(
        tmp_path,
        contract_helpers,
        "TC-ROUTE-LOW-CONFIDENCE",
        routing={
            "test_surface": "js_api",
            "execution_target": "host",
            "runtime": "unknown",
            "framework_hint": None,
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [
            capability("node_js", support_status="ready"),
            capability("js_binding_host", support_status="ready"),
        ],
    )
    output = tmp_path / "low-confidence-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = _assert_exit4_written_route(
        result,
        route,
        contract_helpers,
    )
    case_result = route_case_result(payload, "TC-ROUTE-LOW-CONFIDENCE")
    assert case_result["decision"] == "blocked"
    assert case_result["support_status"] == "unknown"
    assert case_result["route"] is None
    assert case_result["required_inputs"]


@pytest.mark.parametrize(
    "field",
    [
        pytest.param("source_design_path", id="design-path"),
        pytest.param("source_test_cases_path", id="test-cases-path"),
    ],
)
def test_probe_source_path_conflict_is_a_contract_error_without_output(
    field: str,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _case_design(
        tmp_path,
        contract_helpers,
        f"TC-ROUTE-SOURCE-{field.upper()}",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [capability("pytest")],
        mutate=lambda value: value.update(
            {field: str(tmp_path / f"foreign-{field}.yaml")}
        ),
    )
    output = tmp_path / f"source-{field}-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(payload, field)
    assert route is None
    assert not output.exists()


def test_duplicate_capability_for_one_adapter_is_rejected_without_output(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _case_design(
        tmp_path,
        contract_helpers,
        "TC-ROUTE-DUPLICATE-CAPABILITY",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [
            capability("pytest", support_status="ready"),
            capability(
                "pytest",
                support_status="skeleton",
                missing=["execution_entry"],
                execution_entry=False,
            ),
        ],
        adapter_versions=[
            {
                "adapter_id": "pytest",
                "adapter_version": ADAPTER_VERSION,
            }
        ],
    )
    output = tmp_path / "duplicate-capability-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(
        payload,
        "pytest",
        any_of=["capabilities", "capability", "duplicate", "adapter"],
    )
    assert route is None
    assert not output.exists()


@pytest.mark.parametrize(
    "versions",
    [
        pytest.param(
            [
                {
                    "adapter_id": "pytest",
                    "adapter_version": ADAPTER_VERSION,
                },
                {
                    "adapter_id": "pytest",
                    "adapter_version": ADAPTER_VERSION,
                },
            ],
            id="duplicate-same-version",
        ),
        pytest.param(
            [
                {
                    "adapter_id": "pytest",
                    "adapter_version": ADAPTER_VERSION,
                },
                {
                    "adapter_id": "pytest",
                    "adapter_version": "0.9",
                },
            ],
            id="duplicate-conflicting-version",
        ),
    ],
)
def test_duplicate_adapter_version_metadata_is_rejected(
    versions: Sequence[Mapping[str, str]],
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _case_design(
        tmp_path,
        contract_helpers,
        "TC-ROUTE-DUPLICATE-VERSION",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [capability("pytest")],
        adapter_versions=versions,
    )
    output = tmp_path / "duplicate-version-route.json"

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(
        payload,
        "pytest",
        any_of=["duplicate", "adapter_versions", "version"],
    )
    assert route is None
    assert not output.exists()


def _draft_probe(
    tmp_path: Path,
    contract_helpers: Any,
) -> Path:
    design = contract_helpers.load_yaml(DRAFT_DESIGN)
    artifact = design["artifacts"][0]
    source_path = DRAFT_DESIGN.parent / artifact["source_test_cases_path"]
    source = contract_helpers.load_yaml(source_path)
    bundle = DesignBundle(
        directory=DRAFT_DESIGN.parent,
        design_path=DRAFT_DESIGN,
        source_path=source_path,
        design=design,
        source=source,
    )
    repository = tmp_path / "draft-repository"
    repository.mkdir()
    probe = probe_document(
        bundle,
        repository=repository,
        capabilities=[capability("pytest", support_status="ready")],
    )
    probe["source_design_path"] = str(DRAFT_DESIGN.resolve())
    probe["source_design_sha256"] = contract_helpers.sha256_file(DRAFT_DESIGN)
    probe["source_test_cases_path"] = artifact["source_test_cases_path"]
    probe["source_test_cases_sha256"] = artifact[
        "source_test_cases_sha256"
    ]
    for field in (
        "document_status",
        "validation_mode",
        "acceptance_eligible",
        "release_gate_eligible",
        "assumptions",
        "open_items",
    ):
        probe[field] = copy.deepcopy(design[field])
    return write_probe(
        tmp_path / "draft-probe.json",
        probe,
        contract_helpers,
    )


def test_draft_route_requires_explicit_allow_and_preserves_context(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    probe = _draft_probe(tmp_path, contract_helpers)
    denied_output = tmp_path / "draft-route-denied.json"
    denied, denied_route = _run_route(
        run_cli,
        DRAFT_DESIGN,
        probe,
        denied_output,
    )
    contract_helpers.assert_cli_error(denied, 3, "input_blocker")
    assert denied_route is None
    assert not denied_output.exists()

    allowed_output = tmp_path / "draft-route-allowed.json"
    allowed, route = _run_route(
        run_cli,
        DRAFT_DESIGN,
        probe,
        allowed_output,
        extra=["--allow-draft"],
    )
    payload = _assert_success_route(allowed, route, contract_helpers)
    design = contract_helpers.load_yaml(DRAFT_DESIGN)
    expected_context = contract_helpers.design_projection_context(design)
    contract_helpers.assert_document_context(
        payload,
        expected_context,
        include_source=True,
    )
    assert payload["source_design_sha256"] == contract_helpers.sha256_file(
        DRAFT_DESIGN
    )
    assert (
        payload["source_test_cases_sha256"]
        == expected_context["source_test_cases_sha256"]
    )
    assert payload["source_probe_sha256"] == contract_helpers.sha256_file(probe)
    assert payload["source_document_status"] == "draft"
    assert payload["validation_mode"] == "draft"
    assert payload["acceptance_eligible"] is False
    assert payload["release_gate_eligible"] is False
    assert route_case_result(payload, "TC-DRAFT-001")["decision"] == "routed"


@pytest.mark.parametrize(
    "target",
    [
        pytest.param("design", id="output-equals-design"),
        pytest.param("probe", id="output-equals-probe"),
    ],
)
def test_route_output_input_conflict_has_no_side_effect(
    target: str,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _case_design(
        tmp_path,
        contract_helpers,
        "TC-ROUTE-OUTPUT-CONFLICT",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [capability("pytest")],
    )
    design_before = hashlib.sha256(
        design.design_path.read_bytes()
    ).hexdigest()
    probe_before = hashlib.sha256(probe.read_bytes()).hexdigest()
    design_tree_before = contract_helpers.tree_hashes(design.directory)
    probe_tree_before = contract_helpers.tree_hashes(probe.parent)
    output = design.design_path if target == "design" else probe

    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
        read_output=False,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(payload, "output")
    assert route is None
    assert hashlib.sha256(design.design_path.read_bytes()).hexdigest() == (
        design_before
    )
    assert hashlib.sha256(probe.read_bytes()).hexdigest() == probe_before
    assert contract_helpers.tree_hashes(design.directory) == design_tree_before
    assert contract_helpers.tree_hashes(probe.parent) == probe_tree_before


def test_dirty_to_dirty_same_status_digest_still_invalidates_changed_file_hash(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = _ready_git_repository(tmp_path)
    case_id = "TC-ROUTE-DIRTY-FILE-HASH"
    design = _case_design(
        tmp_path,
        contract_helpers,
        case_id,
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    golden = repository / "tests" / "test_sample.py"
    first_dirty = golden.read_text(encoding="utf-8") + (
        "\n# First dirty revision before probe\n"
    )
    golden.write_text(first_dirty, encoding="utf-8", newline="\n")
    status_digest_before_probe = _porcelain_digest(repository)

    probe_path = tmp_path / "dirty-file-probe.json"
    probe_result, probe = run_probe_cli(
        run_cli,
        repository=repository,
        output=probe_path,
        design=design.design_path,
        adapters=["pytest"],
    )
    assert_cli_success(probe_result, contract_helpers)
    assert probe is not None
    pytest_capability = next(
        item
        for item in probe["capabilities"]
        if item["adapter_id"] == "pytest"
    )
    assert pytest_capability["support_status"] == "ready"
    assert probe["repository"]["dirty"] is True
    assert (
        probe["repository"]["status_digest"]
        == status_digest_before_probe
    )
    golden_evidence = [
        item
        for item in probe["evidence"]
        if item.get("relative_path") == "tests/test_sample.py"
    ]
    assert len(golden_evidence) == 1, probe["evidence"]
    probed_file_hash = golden_evidence[0]["sha256"]

    second_dirty = golden.read_text(encoding="utf-8") + (
        "# Second dirty revision after probe\n"
    )
    golden.write_text(second_dirty, encoding="utf-8", newline="\n")
    assert _porcelain_digest(repository) == status_digest_before_probe
    assert (
        hashlib.sha256(golden.read_bytes()).hexdigest()
        != probed_file_hash
    )

    output = tmp_path / "dirty-file-route.json"
    result, route = _run_route(
        run_cli,
        design.design_path,
        probe_path,
        output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(
        payload,
        any_of=[
            "tests/test_sample.py",
            "sha256",
            "sha-256",
            "file hash",
            "golden",
            "evidence",
            "changed",
        ],
    )
    assert route is None
    assert not output.exists()


def test_external_synthetic_ready_probe_is_marked_supplied_snapshot(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _case_design(
        tmp_path,
        contract_helpers,
        "TC-ROUTE-SUPPLIED-SNAPSHOT",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    probe = _write_route_probe(
        tmp_path,
        contract_helpers,
        design,
        [capability("pytest", support_status="ready")],
    )
    output = tmp_path / "supplied-snapshot-route.json"
    result, route = _run_route(
        run_cli,
        design.design_path,
        probe,
        output,
    )
    payload = _assert_success_route(result, route, contract_helpers)
    assert payload["repository_validation"]["mode"] == "supplied_snapshot"
    assert route_case_result(
        payload,
        "TC-ROUTE-SUPPLIED-SNAPSHOT",
    )["decision"] == "routed"


def test_live_probe_route_requires_a_live_root_and_marks_live_validation(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = _ready_git_repository(tmp_path)
    case_id = "TC-ROUTE-LIVE-ROOT"
    design = _case_design(
        tmp_path,
        contract_helpers,
        case_id,
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    probe_path = tmp_path / "live-probe.json"
    probe_result, probe = run_probe_cli(
        run_cli,
        repository=repository,
        output=probe_path,
        design=design.design_path,
        adapters=["pytest"],
    )
    assert_cli_success(probe_result, contract_helpers)
    assert probe is not None
    assert probe["repository"]["git_available"] is True

    first_output = tmp_path / "live-root-first-route.json"
    first_result, first_route = _run_route(
        run_cli,
        design.design_path,
        probe_path,
        first_output,
    )
    first_payload = _assert_success_route(
        first_result,
        first_route,
        contract_helpers,
    )
    _assert_live_repository_validation(first_payload)

    root = repository.resolve()
    _remove_test_repository(repository, tmp_path)
    assert not root.exists()

    stale_output = tmp_path / "live-root-stale-route.json"
    stale_result, stale_route = _run_route(
        run_cli,
        design.design_path,
        probe_path,
        stale_output,
    )
    payload = contract_helpers.assert_cli_error(
        stale_result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(
        payload,
        any_of=["repository", "root", "path", "probe", "evidence"],
    )
    assert stale_route is None
    assert not stale_output.exists()
