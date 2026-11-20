from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.routing.conftest import (
    ADAPTER_REGISTRY_VERSION,
    RepositoryStates,
    assert_cli_success,
    capability_from_probe,
    create_design_bundle,
    git_text,
    route_case_result,
    routing_case,
    run_probe_cli,
    run_route_cli,
)


pytestmark = pytest.mark.routing


PRODUCTION_COMPONENTS = (
    "scripts/probe_repository.py",
    "scripts/route_cases.py",
    "autotest_workflow/probe/repository.py",
    "autotest_workflow/probe/evidence.py",
    "autotest_workflow/routing/engine.py",
    "autotest_workflow/routing/rules.py",
    "autotest_workflow/adapters/base.py",
    "autotest_workflow/adapters/registry.py",
    "autotest_workflow/adapters/pytest_adapter.py",
    "autotest_workflow/adapters/gtest_adapter.py",
    "autotest_workflow/adapters/node_js_adapter.py",
    "autotest_workflow/adapters/js_binding_host_adapter.py",
    "autotest_workflow/adapters/jsunit_lite_adapter.py",
    "autotest_workflow/adapters/cpptestlite_adapter.py",
    "autotest_workflow/adapters/arkts_adapter.py",
    "autotest_workflow/adapters/cross_contract_adapter.py",
)


def test_task_5_production_probe_and_routing_components_are_present(
    project_root: Path,
) -> None:
    missing = [
        relative
        for relative in PRODUCTION_COMPONENTS
        if not (project_root / relative).is_file()
    ]
    assert not missing, (
        "RED: Task 6 production probe/route components are missing: "
        f"{missing}"
    )


STATE_CASES = (
    pytest.param(
        "ready",
        "ready",
        "pytest",
        {
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
        "ready",
        id="TEST-PROBE-001-ready",
    ),
    pytest.param(
        "skeleton",
        "skeleton",
        "uitest",
        {
            "test_surface": "ui",
            "execution_target": "device",
            "runtime": "embedded_linux",
            "framework_hint": "uitest",
        },
        "skeleton",
        id="TEST-PROBE-001-skeleton",
    ),
    pytest.param(
        "unsupported",
        "unsupported",
        "arkts",
        {
            "test_surface": "js_api",
            "execution_target": "device",
            "runtime": "openharmony_standard",
            "framework_hint": "arkts",
        },
        "unsupported",
        id="TEST-PROBE-001-unsupported",
    ),
    pytest.param(
        "unknown",
        "unknown",
        "pytest",
        {
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
        "unknown",
        id="TEST-PROBE-001-unknown",
    ),
)


def _state_design(
    repository_states: RepositoryStates,
    state_name: str,
    adapter_id: str,
    routing: dict[str, Any],
    tmp_path: Path,
    contract_helpers: Any,
):
    repository = getattr(repository_states, state_name)
    case = routing_case(
        f"TC-PROBE-{state_name.upper()}",
        routing=routing,
        title=f"Repository probe state {state_name}",
    )
    design = create_design_bundle(
        tmp_path / "design" / state_name,
        case,
        contract_helpers,
    )
    return repository, adapter_id, design


@pytest.mark.parametrize(
    ("state_name", "repository_attr", "adapter_id", "routing", "expected_status"),
    STATE_CASES,
)
def test_repository_probe_distinguishes_all_four_support_states(
    state_name: str,
    repository_attr: str,
    adapter_id: str,
    routing: dict[str, Any],
    expected_status: str,
    repository_states: RepositoryStates,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    assert repository_attr == state_name
    repository, adapter_id, design = _state_design(
        repository_states,
        state_name,
        adapter_id,
        routing,
        tmp_path,
        contract_helpers,
    )
    before = contract_helpers.tree_hashes(repository)
    output = tmp_path / f"probe-{state_name}.json"
    max_files = 1 if state_name == "unknown" else None

    result, probe = run_probe_cli(
        run_cli,
        repository=repository,
        output=output,
        design=design.design_path,
        adapters=[adapter_id],
        max_files=max_files,
    )
    assert_cli_success(result, contract_helpers)
    assert probe is not None
    contract_helpers.get_schema_repository().validate(
        "repository-probe-1.0.schema.json",
        probe,
    )
    capability = capability_from_probe(probe, adapter_id)
    assert capability["support_status"] == expected_status
    assert (
        capability["implementation_evidence"]
        or capability["golden_samples"]
        or capability["execution_entries"]
        or capability["missing"]
        or capability["conflicting"]
        or probe["errors"]
    )
    if expected_status == "ready":
        assert capability["implementation_evidence"]
        assert 1 <= len(capability["golden_samples"]) <= 2
        assert capability["execution_entries"]
        assert capability["missing"] == []
    elif expected_status in {"skeleton", "unknown"}:
        assert capability["missing"] or capability["conflicting"]
    assert probe["evidence"] or probe["errors"]
    assert contract_helpers.tree_hashes(repository) == before


@pytest.mark.parametrize(
    ("state_name", "repository_attr", "adapter_id", "routing", "expected_status"),
    STATE_CASES,
)
def test_route_maps_probe_states_to_routed_gap_or_blocked(
    state_name: str,
    repository_attr: str,
    adapter_id: str,
    routing: dict[str, Any],
    expected_status: str,
    repository_states: RepositoryStates,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    assert repository_attr == state_name
    repository, adapter_id, design = _state_design(
        repository_states,
        state_name,
        adapter_id,
        routing,
        tmp_path,
        contract_helpers,
    )
    probe_path = tmp_path / f"state-{state_name}-probe.json"
    probe_result, probe = run_probe_cli(
        run_cli,
        repository=repository,
        output=probe_path,
        design=design.design_path,
        adapters=[adapter_id],
        max_files=1 if state_name == "unknown" else None,
    )
    assert_cli_success(probe_result, contract_helpers)
    assert probe is not None

    route_path = tmp_path / f"state-{state_name}-route.json"
    route_result, route = run_route_cli(
        run_cli,
        design=design.design_path,
        probe=probe_path,
        output=route_path,
    )
    expected_exit = 4 if expected_status == "unknown" else 0
    if expected_exit == 4:
        contract_helpers.assert_cli_error(
            route_result,
            4,
            "capability_gap",
        )
    else:
        assert_cli_success(route_result, contract_helpers)
    assert route is not None
    case_result = route_case_result(route, "TC-PROBE-" + state_name.upper())
    if expected_status == "ready":
        assert case_result["decision"] == "routed"
        assert case_result["support_status"] == "ready"
        assert case_result["route"] is not None
    elif expected_status == "unknown":
        assert case_result["decision"] == "blocked"
        assert case_result["support_status"] == "unknown"
        assert case_result["route"] is None
        assert case_result["required_inputs"]
    else:
        assert case_result["decision"] == "capability_gap"
        assert case_result["support_status"] == expected_status
        assert case_result["route"] is None
        if expected_status == "skeleton":
            assert case_result["required_inputs"]
        else:
            assert "explicit_unsupported" in case_result["reason_codes"]


def test_probe_git_metadata_matches_read_only_git_commands(
    repository_states: RepositoryStates,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    case = routing_case(
        "TC-PROBE-GIT-METADATA",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    design = create_design_bundle(
        tmp_path / "git-metadata-design",
        case,
        contract_helpers,
    )
    repository = repository_states.ready
    output = tmp_path / "git-metadata-probe.json"
    result, probe = run_probe_cli(
        run_cli,
        repository=repository,
        output=output,
        design=design.design_path,
        adapters=["pytest"],
    )
    assert_cli_success(result, contract_helpers)
    assert probe is not None
    metadata = probe["repository"]
    assert metadata["git_head"] == git_text(repository, "rev-parse", "HEAD")
    assert metadata["branch"] == git_text(
        repository,
        "branch",
        "--show-current",
    )
    assert metadata["dirty"] is False
    assert git_text(repository, "status", "--porcelain=v1") == ""
    assert len(metadata["status_digest"]) == 64
    int(metadata["status_digest"], 16)


def test_dirty_noncritical_file_does_not_downgrade_ready_capability(
    repository_states: RepositoryStates,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = repository_states.ready
    notes = repository / "notes" / "local.txt"
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("non-critical local note\n", encoding="utf-8")
    case = routing_case(
        "TC-PROBE-DIRTY",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    design = create_design_bundle(
        tmp_path / "dirty-design",
        case,
        contract_helpers,
    )
    output = tmp_path / "dirty-probe.json"
    result, probe = run_probe_cli(
        run_cli,
        repository=repository,
        output=output,
        design=design.design_path,
        adapters=["pytest"],
    )
    assert_cli_success(result, contract_helpers)
    assert probe is not None
    assert probe["repository"]["dirty"] is True
    assert probe["repository"]["status_digest"]
    assert capability_from_probe(probe, "pytest")["support_status"] == "ready"


def test_unsupported_requires_a_declaration_and_skeleton_is_not_unsupported(
    repository_states: RepositoryStates,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    unsupported_case = routing_case(
        "TC-PROBE-UNSUPPORTED-DECLARATION",
        routing={
            "test_surface": "js_api",
            "execution_target": "device",
            "runtime": "openharmony_standard",
            "framework_hint": "arkts",
        },
    )
    unsupported_design = create_design_bundle(
        tmp_path / "unsupported-design",
        unsupported_case,
        contract_helpers,
    )
    unsupported_output = tmp_path / "unsupported-probe.json"
    result, probe = run_probe_cli(
        run_cli,
        repository=repository_states.unsupported,
        output=unsupported_output,
        design=unsupported_design.design_path,
        adapters=["arkts"],
    )
    assert_cli_success(result, contract_helpers)
    assert probe is not None
    capability = capability_from_probe(probe, "arkts")
    assert capability["support_status"] == "unsupported"
    assert any(
        item.get("relative_path") == "README.md"
        for item in probe["evidence"]
    )

    skeleton_case = routing_case(
        "TC-PROBE-SKELETON-NOT-UNSUPPORTED",
        routing={
            "test_surface": "ui",
            "execution_target": "device",
            "runtime": "embedded_linux",
            "framework_hint": "uitest",
        },
    )
    skeleton_design = create_design_bundle(
        tmp_path / "skeleton-design",
        skeleton_case,
        contract_helpers,
    )
    skeleton_output = tmp_path / "skeleton-probe.json"
    result, probe = run_probe_cli(
        run_cli,
        repository=repository_states.skeleton,
        output=skeleton_output,
        design=skeleton_design.design_path,
        adapters=["uitest"],
    )
    assert_cli_success(result, contract_helpers)
    assert probe is not None
    skeleton = capability_from_probe(probe, "uitest")
    assert skeleton["support_status"] == "skeleton"
    assert skeleton["support_status"] != "unsupported"


def test_probe_records_registry_and_source_hashes(
    repository_states: RepositoryStates,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    case = routing_case(
        "TC-PROBE-SOURCE-METADATA",
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
    )
    design = create_design_bundle(
        tmp_path / "source-metadata-design",
        case,
        contract_helpers,
    )
    output = tmp_path / "source-metadata-probe.json"
    result, probe = run_probe_cli(
        run_cli,
        repository=repository_states.ready,
        output=output,
        design=design.design_path,
        adapters=["pytest"],
    )
    assert_cli_success(result, contract_helpers)
    assert probe is not None
    assert probe["adapter_registry_version"] == ADAPTER_REGISTRY_VERSION
    assert probe["adapter_versions"] == [
        {"adapter_id": "pytest", "adapter_version": "1.0"}
    ]
    assert probe["source_design_sha256"] == contract_helpers.sha256_file(
        design.design_path
    )
    assert probe["source_test_cases_sha256"] == contract_helpers.sha256_file(
        design.source_path
    )


def test_probe_failure_does_not_emit_an_empty_success_record(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    missing_repository = tmp_path / "missing-repository"
    output = tmp_path / "missing-probe.json"
    result, probe = run_probe_cli(
        run_cli,
        repository=missing_repository,
        output=output,
    )
    contract_helpers.assert_cli_error(
        result,
        4,
        "capability_gap",
    )
    assert probe is None
    assert not output.exists()
