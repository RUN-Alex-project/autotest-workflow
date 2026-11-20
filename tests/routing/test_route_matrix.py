from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import pytest

from tests.routing.conftest import (
    MATRIX_CASES,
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


def _single_route_setup(
    row: Mapping[str, Any],
    tmp_path: Path,
    contract_helpers: Any,
    *,
    support_status: str,
) -> tuple[Path, Path, str]:
    case = routing_case(
        str(row["case_id"]),
        routing=dict(row["routing"]),
        title=str(row["title"]),
    )
    design = create_design_bundle(
        tmp_path / "design" / str(row["id"]),
        case,
        contract_helpers,
    )
    repository = tmp_path / "synthetic-repository"
    repository.mkdir(parents=True, exist_ok=True)
    adapters = [str(item) for item in row["adapters"]]
    capabilities = [
        capability(
            adapter_id,
            support_status=support_status,
            missing=(
                ["execution_entry"]
                if support_status == "skeleton"
                else ["evidence_limit"]
                if support_status == "unknown"
                else []
            ),
            execution_entry=support_status == "ready",
        )
        for adapter_id in adapters
    ]
    probe = probe_document(
        design,
        repository=repository,
        capabilities=capabilities,
    )
    probe_path = write_probe(
        tmp_path / "probe" / f"{row['id']}.json",
        probe,
        contract_helpers,
    )
    return design.design_path, probe_path, str(row["case_id"])


def _assert_route_fields(
    route: Mapping[str, Any],
    expected: Mapping[str, Any],
) -> None:
    assert route["support_status"] == "ready"
    for field in (
        "test_surface",
        "execution_target",
        "runtime",
        "framework",
        "runner",
        "dependency_mode",
    ):
        if field not in expected:
            continue
        value = expected[field]
        if isinstance(value, list):
            assert route[field] in value
        else:
            assert route[field] == value
    for field in ("framework", "runner", "dependency_mode"):
        if field + "_in" in expected:
            assert route[field] in expected[field + "_in"]
    if "runner_contains" in expected:
        assert str(expected["runner_contains"]) in str(route["runner"])
    assert route["framework"] not in {None, "", "unknown"}
    assert route["runner"] not in {None, "", "unknown"}


@pytest.mark.parametrize(
    "row",
    MATRIX_CASES,
    ids=[str(item["id"]) for item in MATRIX_CASES],
)
def test_ready_route_matrix_selects_the_declared_framework(
    row: dict[str, Any],
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design_path, probe_path, case_id = _single_route_setup(
        row,
        tmp_path,
        contract_helpers,
        support_status="ready",
    )
    output = tmp_path / "routes.json"
    result, payload = run_route_cli(
        run_cli,
        design=design_path,
        probe=probe_path,
        output=output,
    )
    assert_cli_success(result, contract_helpers)
    assert payload is not None
    contract_helpers.get_schema_repository().validate(
        "route-decision-1.0.schema.json",
        payload,
    )
    route_result = route_case_result(payload, case_id)
    expected = row["expected"]
    assert route_result["decision"] == expected["decision"]
    assert route_result["adapter_id"] == expected["adapter_id"]
    assert route_result["route_kind"] == expected["route_kind"]
    assert route_result["routes_by_side"] is None
    assert route_result["comparison"] is None
    assert route_result["route"] is not None
    _assert_route_fields(route_result["route"], expected)
    if expected["adapter_id"] == "node_js":
        assert route_result["adapter_id"] != "js_binding_host"
    if expected["adapter_id"] == "js_binding_host":
        assert route_result["route"]["execution_target"] == "host"
        assert route_result["route"]["dependency_mode"] == "fake"
    if expected["adapter_id"] == "jsunit_lite":
        assert route_result["route"]["execution_target"] == "device"
        assert "xDevice" in route_result["route"]["runner"]
    if expected["adapter_id"] == "cpptestlite":
        assert route_result["route"]["runtime"] == "openharmony_small"
        assert route_result["route"]["framework"] == "CppTestLite"
    if expected["adapter_id"] == "arkts":
        assert route_result["route"]["runtime"] == "openharmony_standard"
    assert route_result["evidence_refs"]
    assert route_result["reason_codes"]
    assert payload["summary"] == {
        "total": 1,
        "routed": 1,
        "capability_gap": 0,
        "blocked": 0,
    }


@pytest.mark.parametrize(
    "row",
    MATRIX_CASES,
    ids=[f"{item['id']}-missing-runner" for item in MATRIX_CASES],
)
def test_each_matrix_route_with_missing_runner_is_an_explicit_capability_gap(
    row: dict[str, Any],
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design_path, probe_path, case_id = _single_route_setup(
        row,
        tmp_path,
        contract_helpers,
        support_status="skeleton",
    )
    output = tmp_path / "gap-route.json"
    result, payload = run_route_cli(
        run_cli,
        design=design_path,
        probe=probe_path,
        output=output,
    )
    assert_cli_success(result, contract_helpers)
    assert payload is not None
    route_result = route_case_result(payload, case_id)
    assert route_result["decision"] == "capability_gap"
    assert route_result["support_status"] == "skeleton"
    assert route_result["route"] is None
    assert route_result["routes_by_side"] is None
    assert route_result["comparison"] is None
    assert route_result["required_inputs"]
    assert route_result["reason_codes"]
    assert payload["summary"]["capability_gap"] == 1
    assert payload["summary"]["routed"] == 0
    assert payload["summary"]["blocked"] == 0


@pytest.mark.parametrize(
    "row",
    MATRIX_CASES,
    ids=[f"{item['id']}-unknown" for item in MATRIX_CASES],
)
def test_each_matrix_route_with_unknown_evidence_is_blocked(
    row: dict[str, Any],
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design_path, probe_path, case_id = _single_route_setup(
        row,
        tmp_path,
        contract_helpers,
        support_status="unknown",
    )
    output = tmp_path / "unknown-route.json"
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
    route_result = route_case_result(payload, case_id)
    assert route_result["decision"] == "blocked"
    assert route_result["support_status"] == "unknown"
    assert route_result["route"] is None
    assert route_result["required_inputs"]
    assert payload["summary"]["blocked"] == 1
    assert payload["summary"]["routed"] == 0
    assert payload["summary"]["capability_gap"] == 0
