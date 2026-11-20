from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Mapping

import pytest

from tests.routing.conftest import (
    assert_cli_success,
    capability,
    create_design_bundle,
    probe_document,
    route_case_result,
    routing_case,
    run_route_cli,
    write_probe,
)


pytestmark = pytest.mark.routing


def _dual_route_inputs(
    tmp_path: Path,
    contract_helpers: Any,
    *,
    native_status: str = "ready",
) -> tuple[Path, Path]:
    case = routing_case(
        "TC-ROUTE-DUAL",
        routing={
            "test_surface": "cross_contract",
            "execution_target": "device",
            "runtime": "generic",
            "framework_hint": "cross_contract",
        },
        title="JS and Native shared contract vectors",
        test_data={
            "contract_id": "CTR-ROUTE",
            "vector_id": "VEC-ROUTE",
        },
    )
    design = create_design_bundle(
        tmp_path / "dual-design",
        case,
        contract_helpers,
    )
    repository = tmp_path / "dual-repository"
    repository.mkdir(parents=True, exist_ok=True)
    native_capability = capability(
        "gtest",
        support_status=native_status,
        missing=(
            ["execution_entry"]
            if native_status == "skeleton"
            else ["evidence_limit"]
            if native_status == "unknown"
            else []
        ),
        execution_entry=native_status == "ready",
    )
    probe = probe_document(
        design,
        repository=repository,
        capabilities=[
            capability("js_binding_host", support_status="ready"),
            native_capability,
        ],
    )
    probe_path = write_probe(
        tmp_path / "dual-probe.json",
        probe,
        contract_helpers,
    )
    return design.design_path, probe_path


def test_dual_route_keeps_js_and_native_side_metadata_paired(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design_path, probe_path = _dual_route_inputs(
        tmp_path,
        contract_helpers,
    )
    output = tmp_path / "dual-route.json"
    result, payload = run_route_cli(
        run_cli,
        design=design_path,
        probe=probe_path,
        output=output,
    )
    assert_cli_success(result, contract_helpers)
    assert payload is not None
    route_result = route_case_result(payload, "TC-ROUTE-DUAL")
    assert route_result["decision"] == "routed"
    assert route_result["adapter_id"] == "cross_contract"
    assert route_result["route_kind"] == "dual"
    assert route_result["route"] is None
    sides = route_result["routes_by_side"]
    assert set(sides) == {"js", "native"}
    assert sides["js"]["side"] == "js"
    assert sides["js"]["adapter_id"] == "js_binding_host"
    assert sides["js"]["test_surface"] == "js_api"
    assert sides["js"]["execution_target"] == "host"
    assert sides["js"]["dependency_mode"] == "fake"
    assert sides["js"]["support_status"] == "ready"
    assert sides["native"]["side"] == "native"
    assert sides["native"]["adapter_id"] == "gtest"
    assert sides["native"]["test_surface"] == "native_api"
    assert sides["native"]["execution_target"] == "host"
    assert sides["native"]["dependency_mode"] in {"gmock", "fake", "wrap"}
    assert sides["native"]["support_status"] == "ready"
    comparison = route_result["comparison"]
    assert comparison["mode"] == "shared_contract_vector"


def test_dual_route_with_skeleton_side_is_capability_gap(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design_path, probe_path = _dual_route_inputs(
        tmp_path,
        contract_helpers,
        native_status="skeleton",
    )
    output = tmp_path / "dual-skeleton-route.json"
    result, payload = run_route_cli(
        run_cli,
        design=design_path,
        probe=probe_path,
        output=output,
    )
    assert_cli_success(result, contract_helpers)
    assert payload is not None
    route_result = route_case_result(payload, "TC-ROUTE-DUAL")
    assert route_result["decision"] == "capability_gap"
    assert route_result["support_status"] == "skeleton"
    assert route_result["route_kind"] is None
    assert route_result["routes_by_side"] is None
    assert route_result["comparison"] is None
    assert route_result["required_inputs"]


def test_dual_route_with_unknown_side_is_blocked(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design_path, probe_path = _dual_route_inputs(
        tmp_path,
        contract_helpers,
        native_status="unknown",
    )
    output = tmp_path / "dual-unknown-route.json"
    result, payload = run_route_cli(
        run_cli,
        design=design_path,
        probe=probe_path,
        output=output,
    )
    contract_helpers.assert_cli_error(
        result,
        4,
        "capability_gap",
    )
    assert payload is not None
    route_result = route_case_result(payload, "TC-ROUTE-DUAL")
    assert route_result["decision"] == "blocked"
    assert route_result["support_status"] == "unknown"
    assert route_result["route_kind"] is None
    assert route_result["routes_by_side"] is None
    assert route_result["required_inputs"]


def _not_run_report(contract_helpers: Any) -> dict[str, Any]:
    report = copy.deepcopy(
        contract_helpers.load_yaml(
            Path(__file__).resolve().parents[1]
            / "fixtures"
            / "contracts"
            / "valid-verification-report.yaml"
        )
    )
    passed = copy.deepcopy(report["results"][0])
    not_run = copy.deepcopy(report["results"][5])
    for result, side, result_id, verdict in (
        (passed, "js", "VR-000000000000000000000101", "passed"),
        (not_run, "native", "VR-000000000000000000000102", "not_run"),
    ):
        result.update(
            {
                "result_id": result_id,
                "case_id": "TC-ROUTE-DUAL",
                "contract_id": "CTR-ROUTE",
                "vector_id": "VEC-ROUTE",
                "side": side,
                "verdict": verdict,
            }
        )
    report["results"] = [passed, not_run]
    report["comparisons"] = [
        {
            "comparison_id": "CMP-TC-ROUTE-DUAL-CTR-ROUTE-VEC-ROUTE",
            "case_id": "TC-ROUTE-DUAL",
            "contract_id": "CTR-ROUTE",
            "vector_id": "VEC-ROUTE",
            "result_ids_by_side": {
                "js": passed["result_id"],
                "native": not_run["result_id"],
            },
            "verdict": "not_run",
            "compared_fields": [],
            "reason_code": "native_not_run",
        }
    ]
    report["summary"] = {
        "total": 2,
        "passed": 1,
        "product_failed": 0,
        "test_failed": 0,
        "infrastructure_failed": 0,
        "blocked": 0,
        "not_run": 1,
        "highest_verified_level": "L1",
    }
    return report


def test_dual_comparison_with_one_not_run_side_is_not_run(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    report_path = tmp_path / "not-run-report.yaml"
    contract_helpers.write_yaml(
        report_path,
        _not_run_report(contract_helpers),
    )
    result = run_cli(
        "validate_handoff.py",
        [
            "--kind",
            "verification",
            "--input",
            report_path,
        ],
    )
    assert_cli_success(result, contract_helpers)


def test_dual_comparison_cannot_infer_passed_from_one_side(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    report = _not_run_report(contract_helpers)
    report["comparisons"][0]["verdict"] = "passed"
    report_path = tmp_path / "one-side-passed-report.yaml"
    contract_helpers.write_yaml(report_path, report)
    result = run_cli(
        "validate_handoff.py",
        [
            "--kind",
            "verification",
            "--input",
            report_path,
        ],
    )
    contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(
        result.require_json(),
        "comparison",
        any_of=["not_run", "native"],
    )
