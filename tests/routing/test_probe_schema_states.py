from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Mapping

import pytest


pytestmark = pytest.mark.routing


SCHEMA_NAME = "repository-probe-1.0.schema.json"
PROBE_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "contracts"
    / "valid-probe.yaml"
)


def _probe(contract_helpers: Any) -> dict[str, Any]:
    return copy.deepcopy(contract_helpers.load_yaml(PROBE_FIXTURE))


def _error_locations(errors: list[Any]) -> list[tuple[str, str, str]]:
    return [
        (
            "/" + "/".join(str(part) for part in error.absolute_path),
            str(error.validator),
            str(error.message),
        )
        for error in errors
    ]


def _mentions_field(records: list[tuple[str, str, str]], field: str) -> bool:
    return any(
        location.rstrip("/").endswith(f"/{field}")
        or field in message
        or field in validator
        for location, validator, message in records
    )


def test_complete_ready_capability_remains_schema_valid(
    contract_helpers: Any,
) -> None:
    probe = _probe(contract_helpers)
    capability = probe["capabilities"][0]
    assert capability["support_status"] == "ready"
    assert capability["implementation_evidence"]
    assert capability["golden_samples"]
    assert capability["execution_entries"]

    errors = contract_helpers.get_schema_repository().errors(
        SCHEMA_NAME,
        probe,
    )
    assert errors == [], _error_locations(errors)


@pytest.mark.parametrize(
    ("support_status", "gap_field"),
    [
        pytest.param("skeleton", "missing", id="skeleton-missing"),
        pytest.param("skeleton", "conflicting", id="skeleton-conflicting"),
        pytest.param("unsupported", "missing", id="unsupported-missing"),
        pytest.param(
            "unsupported",
            "conflicting",
            id="unsupported-conflicting",
        ),
        pytest.param("unknown", "missing", id="unknown-missing"),
        pytest.param("unknown", "conflicting", id="unknown-conflicting"),
    ],
)
def test_non_ready_states_allow_empty_core_evidence_with_an_explicit_gap(
    support_status: str,
    gap_field: str,
    contract_helpers: Any,
) -> None:
    probe = _probe(contract_helpers)
    capability = probe["capabilities"][0]
    capability["support_status"] = support_status
    capability["implementation_evidence"] = []
    capability["golden_samples"] = []
    capability["execution_entries"] = []
    capability["missing"] = []
    capability["conflicting"] = []
    capability[gap_field] = [
        f"Static {support_status} evidence records a {gap_field} reason"
    ]

    errors = contract_helpers.get_schema_repository().errors(
        SCHEMA_NAME,
        probe,
    )
    assert errors == [], (
        f"{support_status} with empty core evidence and a {gap_field} reason "
        f"must be valid: {_error_locations(errors)}"
    )


@pytest.mark.parametrize(
    "support_status",
    [
        pytest.param("skeleton", id="skeleton"),
        pytest.param("unsupported", id="unsupported"),
        pytest.param("unknown", id="unknown"),
    ],
)
def test_non_ready_states_require_a_capability_gap_reason_when_core_evidence_is_empty(
    support_status: str,
    contract_helpers: Any,
) -> None:
    probe = _probe(contract_helpers)
    capability = probe["capabilities"][0]
    capability["support_status"] = support_status
    capability["implementation_evidence"] = []
    capability["golden_samples"] = []
    capability["execution_entries"] = []
    capability["missing"] = []
    capability["conflicting"] = []
    probe["errors"] = []

    errors = contract_helpers.get_schema_repository().errors(
        SCHEMA_NAME,
        probe,
    )
    records = _error_locations(errors)
    assert errors, (
        f"{support_status} with no core evidence and no missing/conflicting/"
        "error reason must be rejected"
    )
    assert _mentions_field(records, "missing"), records


def test_global_errors_do_not_replace_a_capability_gap_reason(
    contract_helpers: Any,
) -> None:
    probe = _probe(contract_helpers)
    capability = probe["capabilities"][0]
    capability["support_status"] = "unknown"
    capability["implementation_evidence"] = []
    capability["golden_samples"] = []
    capability["execution_entries"] = []
    capability["missing"] = []
    capability["conflicting"] = []
    probe["errors"] = [
        {
            "kind": "error",
            "message": "A global collection error exists",
        }
    ]

    errors = contract_helpers.get_schema_repository().errors(
        SCHEMA_NAME,
        probe,
    )
    records = _error_locations(errors)
    assert errors, (
        "a global error must not explain an otherwise empty capability gap"
    )
    assert any(
        "/capabilities/0" in location
        for location, _validator, _message in records
    ), records


def test_invalid_support_status_keeps_empty_evidence_paths_visible(
    contract_helpers: Any,
) -> None:
    probe = _probe(contract_helpers)
    capability = probe["capabilities"][0]
    capability["support_status"] = "made_up_status"
    capability["implementation_evidence"] = []
    capability["execution_entries"] = []

    errors = contract_helpers.get_schema_repository().errors(
        SCHEMA_NAME,
        probe,
    )
    locations = {
        location for location, _validator, _message in _error_locations(errors)
    }
    assert {
        "/capabilities/0/support_status",
        "/capabilities/0/implementation_evidence",
        "/capabilities/0/execution_entries",
    } <= locations, _error_locations(errors)


@pytest.mark.parametrize(
    "field",
    [
        pytest.param("implementation_evidence", id="implementation"),
        pytest.param("golden_samples", id="golden-samples"),
        pytest.param("execution_entries", id="execution"),
    ],
)
def test_ready_rejects_each_empty_core_evidence_class(
    field: str,
    contract_helpers: Any,
) -> None:
    probe = _probe(contract_helpers)
    capability = probe["capabilities"][0]
    assert capability["support_status"] == "ready"
    capability[field] = []

    errors = contract_helpers.get_schema_repository().errors(
        SCHEMA_NAME,
        probe,
    )
    records = _error_locations(errors)
    assert errors, f"ready accepted empty {field}"
    assert _mentions_field(records, field), records
