from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest


def _payload(path: Path, helpers: Any) -> dict[str, Any]:
    document = helpers.load_yaml(path)
    helpers.get_schema_repository().validate(
        "solution-interface-1.1.schema.json",
        document,
    )
    payload = document["solution_interface"]
    assert isinstance(payload, dict)
    return payload


def _business_semantics(payload: dict[str, Any]) -> dict[str, Any]:
    normalized = deepcopy(payload)
    normalized.pop("normalization_metadata", None)
    return normalized


def test_normalize_001_final_legacy_solution_to_1_1(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = fixture_dir / "legacy-solution-1.0.yaml"
    output = tmp_path / "solution-1.1.yaml"
    source_hash = contract_helpers.sha256_file(source)

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    envelope = contract_helpers.assert_cli_json(result)
    assert envelope["status"] == "ok"
    payload = _payload(output, contract_helpers)
    assert payload["schema_version"] == "1.1"
    assert payload["document_status"] == "final"
    assert payload["validation_mode"] == "formal"
    assert payload["acceptance_eligible"] is False
    assert payload["release_gate_eligible"] is False
    assert envelope["details"]["source_schema_version"] == "1.0"
    assert envelope["details"]["target_schema_version"] == "1.1"
    assert contract_helpers.sha256_file(source) == source_hash


def test_normalize_002_1_1_business_semantics_round_trip(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = fixture_dir / "valid-solution-1.1.yaml"
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    envelope = contract_helpers.assert_cli_json(result)
    source_payload = _payload(source, contract_helpers)
    output_payload = _payload(output, contract_helpers)
    assert envelope["details"]["source_schema_version"] == "1.1"
    assert envelope["details"]["target_schema_version"] == "1.1"
    assert contract_helpers.semantic_sha256(_business_semantics(source_payload)) == (
        contract_helpers.semantic_sha256(_business_semantics(output_payload))
    )


def test_normalize_003_unknown_fields_are_preserved(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = fixture_dir / "legacy-solution-1.0.yaml"
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    payload = _payload(output, contract_helpers)
    assert payload["x_project_extension"] == {"keep": [1, 2, 3]}
    assert payload["framework_routes"][0]["legacy_route_marker"] == "preserve-route"
    assert payload["case_candidates"][0]["legacy_case_ref"] == "legacy/case-001"
    envelope = contract_helpers.assert_cli_json(result)
    assert envelope["details"]["preserved_unknown_field_count"] == 3


def test_normalize_004_legacy_pytest_route_maps_to_scenario_hint(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = fixture_dir / "legacy-solution-1.0.yaml"
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    route = _payload(output, contract_helpers)["framework_routes"][0]
    assert route["route"] == "pytest"
    assert route["test_surface"] == "scenario"
    assert route["framework"] == "pytest"
    assert route["support_status"] == "unknown"
    assert route["resolution_source"] == "legacy_mapping"
    assert route["requires_probe"] is True


def test_normalize_005_legacy_gtest_route_maps_to_native_api_hint(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = fixture_dir / "legacy-solution-1.0.yaml"
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    route = _payload(output, contract_helpers)["framework_routes"][1]
    assert route["test_surface"] == "native_api"
    assert route["framework"] == "gtest"
    assert route["execution_target"] == "unknown"
    assert route["runtime"] == "unknown"
    assert route["support_status"] == "unknown"
    assert route["requires_probe"] is True


def test_normalize_006_legacy_unsupported_route_remains_probeable(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    def mutate(document: dict[str, Any]) -> None:
        document["solution_interface"]["framework_routes"] = [
            {
                "condition": "An older analysis found no runner",
                "route": "unsupported",
                "reason": "This is a historical hint, not a permanent prohibition",
            }
        ]

    source = contract_helpers.mutated_yaml(
        fixture_dir / "legacy-solution-1.0.yaml",
        tmp_path / "legacy-unsupported.yaml",
        mutate,
    )
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    route = _payload(output, contract_helpers)["framework_routes"][0]
    assert route["test_surface"] == "unknown"
    assert route["framework"] is None
    assert route["support_status"] == "unknown"
    assert route["requires_probe"] is True


def test_normalize_007_case_automation_route_becomes_framework_hint(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = fixture_dir / "legacy-solution-1.0.yaml"
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    candidates = _payload(output, contract_helpers)["case_candidates"]
    assert [candidate["automation_route"] for candidate in candidates] == ["pytest", "gtest"]
    assert [candidate["routing"]["framework_hint"] for candidate in candidates] == [
        "pytest",
        "gtest",
    ]
    for candidate in candidates:
        assert candidate["target_object"]
        assert candidate["actions"]
        assert candidate["success_criteria"]


def test_normalize_008_existing_routing_wins_over_automation_route(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    def mutate(document: dict[str, Any]) -> None:
        candidate = document["solution_interface"]["case_candidates"][0]
        candidate["routing"] = {
            "test_surface": "native_api",
            "execution_target": "host",
            "runtime": "embedded_linux",
            "framework_hint": "gtest",
            "support_status": "unknown",
            "resolution_source": "declared",
        }

    source = contract_helpers.mutated_yaml(
        fixture_dir / "legacy-solution-1.0.yaml",
        tmp_path / "existing-routing.yaml",
        mutate,
    )
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    candidate = _payload(output, contract_helpers)["case_candidates"][0]
    assert candidate["automation_route"] == "pytest"
    assert candidate["routing"]["framework_hint"] == "gtest"
    assert candidate["routing"]["resolution_source"] == "declared"


def test_normalize_009_route_conflict_is_structured_and_preserved(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    def mutate(document: dict[str, Any]) -> None:
        candidate = document["solution_interface"]["case_candidates"][0]
        candidate["routing"] = {
            "test_surface": "native_api",
            "execution_target": "host",
            "runtime": "embedded_linux",
            "framework_hint": "gtest",
            "support_status": "unknown",
            "resolution_source": "declared",
        }

    source = contract_helpers.mutated_yaml(
        fixture_dir / "legacy-solution-1.0.yaml",
        tmp_path / "routing-conflict.yaml",
        mutate,
    )
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    payload = _payload(output, contract_helpers)
    candidate = payload["case_candidates"][0]
    assert candidate["automation_route"] == "pytest"
    assert candidate["routing"]["framework_hint"] == "gtest"
    assert payload["conflicts"]
    envelope = contract_helpers.assert_cli_json(result)
    assert envelope["details"]["conflict_count"] == 1


def test_normalize_010_second_normalization_is_semantically_stable(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    first = tmp_path / "first.yaml"
    second = tmp_path / "second.yaml"
    first_result = run_cli(
        "normalize_solution.py",
        ["--input", str(fixture_dir / "valid-solution-1.1.yaml"), "--output", str(first)],
    )
    assert first_result.returncode == 0

    second_result = run_cli(
        "normalize_solution.py",
        ["--input", str(first), "--output", str(second)],
    )

    assert second_result.returncode == 0
    assert contract_helpers.semantic_sha256(_business_semantics(_payload(first, contract_helpers))) == (
        contract_helpers.semantic_sha256(_business_semantics(_payload(second, contract_helpers)))
    )


@pytest.mark.parametrize(
    ("variant", "mutate"),
    [
        pytest.param(
            "missing-source-strategy-schema",
            lambda document: document["solution_interface"].pop("source_strategy_schema"),
            id="TEST-NORMALIZE-011-V01",
        ),
        pytest.param(
            "solution-2.0",
            lambda document: document["solution_interface"].update({"schema_version": "2.0"}),
            id="TEST-NORMALIZE-011-V02",
        ),
    ],
)
def test_normalize_011_missing_trace_or_unsupported_major_fails_as_contract_error(
    variant: str,
    mutate: Any,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = contract_helpers.mutated_yaml(
        fixture_dir / "legacy-solution-1.0.yaml",
        tmp_path / f"{variant}.yaml",
        mutate,
    )
    output = tmp_path / f"{variant}-output.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    contract_helpers.assert_cli_error(result, 2, "contract_error")
    assert not output.exists()


def test_normalize_012_input_and_output_same_path_is_rejected_before_write(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = tmp_path / "legacy.yaml"
    source.write_bytes((fixture_dir / "legacy-solution-1.0.yaml").read_bytes())
    before = contract_helpers.sha256_file(source)

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(source)],
    )

    contract_helpers.assert_cli_error(result, 2, "contract_error")
    assert contract_helpers.sha256_file(source) == before
    assert not list(tmp_path.glob("*.tmp"))


def test_normalize_013_missing_candidate_business_fields_are_not_synthesized(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    def mutate(document: dict[str, Any]) -> None:
        candidate = document["solution_interface"]["case_candidates"][0]
        for field in ("target_object", "actions", "success_criteria", "test_data"):
            candidate.pop(field, None)

    source = contract_helpers.mutated_yaml(
        fixture_dir / "legacy-solution-1.0.yaml",
        tmp_path / "candidate-missing-semantics.yaml",
        mutate,
    )
    output = tmp_path / "solution.yaml"

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    candidate = _payload(output, contract_helpers)["case_candidates"][0]
    for field in ("target_object", "actions", "success_criteria", "test_data"):
        assert field not in candidate


def test_normalize_014_report_records_hashes_counts_and_conflicts(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    def mutate(document: dict[str, Any]) -> None:
        candidate = document["solution_interface"]["case_candidates"][0]
        candidate["routing"] = {
            "test_surface": "native_api",
            "execution_target": "host",
            "runtime": "embedded_linux",
            "framework_hint": "gtest",
            "support_status": "unknown",
            "resolution_source": "declared",
        }
        document["solution_interface"]["x_report_extension"] = {"keep": True}

    source = contract_helpers.mutated_yaml(
        fixture_dir / "legacy-solution-1.0.yaml",
        tmp_path / "rich-normalization.yaml",
        mutate,
    )
    output = tmp_path / "solution.yaml"
    report = tmp_path / "normalization-report.json"

    result = run_cli(
        "normalize_solution.py",
        [
            "--input",
            str(source),
            "--output",
            str(output),
            "--report",
            str(report),
        ],
    )

    assert result.returncode == 0
    payload = contract_helpers.assert_cli_json(result)
    report_data = json.loads(report.read_text(encoding="utf-8"))
    contract_helpers.get_schema_repository().validate(
        "cli-result-1.0.schema.json",
        report_data,
    )
    details = payload["details"]
    for field in (
        "input_sha256",
        "output_sha256",
        "normalized_framework_route_count",
        "normalized_case_routing_count",
        "preserved_unknown_field_count",
        "conflict_count",
    ):
        assert field in details
        assert field in report_data["details"]
    assert details["input_sha256"] == contract_helpers.sha256_file(source)
    assert details["output_sha256"] == contract_helpers.sha256_file(output)
    assert details["conflict_count"] == 1
    contract_helpers.get_schema_repository().validate(
        "solution-interface-1.1.schema.json",
        contract_helpers.load_yaml(output),
    )
    assert "password" not in report.read_text(encoding="utf-8").lower()
    assert "token" not in report.read_text(encoding="utf-8").lower()


@pytest.mark.parametrize(
    ("case_id", "conflict"),
    [
        pytest.param("TEST-NORMALIZE-015-V01", False, id="TEST-NORMALIZE-015-V01"),
        pytest.param("TEST-NORMALIZE-015-V02", True, id="TEST-NORMALIZE-015-V02"),
    ],
)
def test_normalize_015_success_and_conflict_paths_do_not_rewrite_input(
    case_id: str,
    conflict: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = fixture_dir / "legacy-solution-1.0.yaml"
    if conflict:
        source = contract_helpers.mutated_yaml(
            source,
            tmp_path / f"{case_id}.yaml",
            lambda document: document["solution_interface"]["case_candidates"][0].update(
                {
                    "routing": {
                        "test_surface": "native_api",
                        "execution_target": "host",
                        "runtime": "embedded_linux",
                        "framework_hint": "gtest",
                        "support_status": "unknown",
                        "resolution_source": "declared",
                    }
                }
            ),
        )
    output = tmp_path / f"{case_id}-output.yaml"
    before = contract_helpers.sha256_file(source)
    result = run_cli(
        "normalize_solution.py",
        ["--input", str(source), "--output", str(output)],
    )
    assert result.returncode == 0
    contract_helpers.get_schema_repository().validate(
        "solution-interface-1.1.schema.json",
        contract_helpers.load_yaml(output),
    )
    assert contract_helpers.sha256_file(source) == before
