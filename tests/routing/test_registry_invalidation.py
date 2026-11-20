from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tests.routing.conftest import (
    RepositoryStates,
    assert_cli_success,
    capability,
    create_design_bundle,
    probe_document,
    route_case_result,
    routing_case,
    run_probe_cli,
    run_route_cli,
    write_probe,
)


pytestmark = pytest.mark.routing


def _pytest_case(case_id: str = "TC-EVIDENCE-PYTEST") -> dict[str, Any]:
    return routing_case(
        case_id,
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )


def _ready_probe(
    tmp_path: Path,
    contract_helpers: Any,
    *,
    case_id: str = "TC-EVIDENCE-PYTEST",
) -> tuple[Any, Path]:
    design = create_design_bundle(
        tmp_path / "design",
        _pytest_case(case_id),
        contract_helpers,
    )
    repository = tmp_path / "synthetic-repository"
    repository.mkdir(parents=True, exist_ok=True)
    probe = probe_document(
        design,
        repository=repository,
        capabilities=[capability("pytest", support_status="ready")],
    )
    probe_path = write_probe(
        tmp_path / "probe.json",
        probe,
        contract_helpers,
    )
    return design, probe_path


@pytest.mark.parametrize(
    ("field", "stale_value", "message"),
    [
        pytest.param(
            "adapter_registry_version",
            "0.9",
            "adapter_registry_version",
            id="TEST-ROUTE-026",
        ),
        pytest.param(
            "adapter_version",
            "1.1",
            "adapter",
            id="TEST-ROUTE-027",
        ),
        pytest.param(
            "source_design_sha256",
            "0" * 64,
            "source_design_sha256",
            id="TEST-ROUTE-028",
        ),
        pytest.param(
            "source_test_cases_sha256",
            "0" * 64,
            "source_test_cases_sha256",
            id="TEST-ROUTE-029",
        ),
    ],
)
def test_stale_probe_source_or_registry_metadata_is_rejected(
    field: str,
    stale_value: str,
    message: str,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design, probe_path = _ready_probe(
        tmp_path,
        contract_helpers,
    )
    document = copy.deepcopy(contract_helpers.load_yaml(probe_path))
    if field == "adapter_version":
        document["adapter_versions"][0]["adapter_version"] = stale_value
    else:
        document[field] = stale_value
    stale_probe = write_probe(
        tmp_path / "stale-probe.json",
        document,
        contract_helpers,
    )
    output = tmp_path / "stale-route.json"
    result, route = run_route_cli(
        run_cli,
        design=design.design_path,
        probe=stale_probe,
        output=output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(payload, message)
    assert route is None
    assert not output.exists()


@pytest.mark.parametrize(
    "null_field",
    [
        pytest.param(
            "source_design_path",
            id="TEST-ROUTE-030-design-path-null",
        ),
        pytest.param(
            "source_design_sha256",
            id="TEST-ROUTE-030-design-hash-null",
        ),
        pytest.param(
            "source_test_cases_path",
            id="TEST-ROUTE-030-test-path-null",
        ),
        pytest.param(
            "source_test_cases_sha256",
            id="TEST-ROUTE-030-test-hash-null",
        ),
    ],
)
def test_null_probe_source_metadata_is_never_a_wildcard(
    null_field: str,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design, probe_path = _ready_probe(
        tmp_path,
        contract_helpers,
    )
    document = copy.deepcopy(contract_helpers.load_yaml(probe_path))
    document[null_field] = None
    stale_probe = write_probe(
        tmp_path / "null-source-probe.json",
        document,
        contract_helpers,
    )
    output = tmp_path / "null-source-route.json"
    result, route = run_route_cli(
        run_cli,
        design=design.design_path,
        probe=stale_probe,
        output=output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(payload, null_field)
    assert route is None
    assert not output.exists()


def test_route_output_hashes_are_locked_to_the_actual_inputs(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design, probe_path = _ready_probe(
        tmp_path,
        contract_helpers,
    )
    output = tmp_path / "hashed-route.json"
    result, route = run_route_cli(
        run_cli,
        design=design.design_path,
        probe=probe_path,
        output=output,
    )
    assert_cli_success(result, contract_helpers)
    assert route is not None
    assert route["source_design_sha256"] == contract_helpers.sha256_file(
        design.design_path
    )
    assert route["source_test_cases_sha256"] == contract_helpers.sha256_file(
        design.source_path
    )
    assert route["source_probe_sha256"] == contract_helpers.sha256_file(
        probe_path
    )
    assert route["adapter_registry_version"] == "1.0"


def test_changed_probe_evidence_cannot_reuse_prior_ready_decision(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design, probe_path = _ready_probe(
        tmp_path,
        contract_helpers,
    )
    first_output = tmp_path / "first-route.json"
    first_result, first_route = run_route_cli(
        run_cli,
        design=design.design_path,
        probe=probe_path,
        output=first_output,
    )
    assert_cli_success(first_result, contract_helpers)
    assert first_route is not None
    assert route_case_result(
        first_route,
        "TC-EVIDENCE-PYTEST",
    )["decision"] == "routed"

    document = copy.deepcopy(contract_helpers.load_yaml(probe_path))
    document["capabilities"][0].update(
        {
            "support_status": "skeleton",
            "execution_entries": [],
            "missing": ["execution_entry"],
        }
    )
    changed_probe = write_probe(
        tmp_path / "changed-probe.json",
        document,
        contract_helpers,
    )
    second_output = tmp_path / "second-route.json"
    second_result, second_route = run_route_cli(
        run_cli,
        design=design.design_path,
        probe=changed_probe,
        output=second_output,
    )
    assert_cli_success(second_result, contract_helpers)
    assert second_route is not None
    changed_case = route_case_result(
        second_route,
        "TC-EVIDENCE-PYTEST",
    )
    assert changed_case["decision"] == "capability_gap"
    assert changed_case["support_status"] == "skeleton"
    assert second_route["source_probe_sha256"] != first_route[
        "source_probe_sha256"
    ]


def test_golden_sample_change_invalidates_an_old_ready_probe(
    repository_states: RepositoryStates,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = repository_states.ready
    design = create_design_bundle(
        tmp_path / "sample-change-design",
        _pytest_case("TC-EVIDENCE-SAMPLE"),
        contract_helpers,
    )
    probe_path = tmp_path / "sample-change-probe.json"
    probe_result, probe = run_probe_cli(
        run_cli,
        repository=repository,
        output=probe_path,
        design=design.design_path,
        adapters=["pytest"],
    )
    assert_cli_success(probe_result, contract_helpers)
    assert probe is not None

    ready_output = tmp_path / "sample-change-ready-route.json"
    ready_result, ready_route = run_route_cli(
        run_cli,
        design=design.design_path,
        probe=probe_path,
        output=ready_output,
    )
    assert_cli_success(ready_result, contract_helpers)
    assert ready_route is not None
    assert route_case_result(
        ready_route,
        "TC-EVIDENCE-SAMPLE",
    )["decision"] == "routed"

    golden_sample = repository / "tests" / "test_sample_feature.py"
    golden_sample.write_text(
        golden_sample.read_text(encoding="utf-8")
        + "\n# Golden sample changed after probe\n",
        encoding="utf-8",
        newline="\n",
    )
    stale_output = tmp_path / "sample-change-stale-route.json"
    stale_result, stale_route = run_route_cli(
        run_cli,
        design=design.design_path,
        probe=probe_path,
        output=stale_output,
    )
    payload = contract_helpers.assert_cli_error(
        stale_result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(
        payload,
        any_of=["golden", "sample", "evidence", "status_digest"],
    )
    assert stale_route is None
    assert not stale_output.exists()
