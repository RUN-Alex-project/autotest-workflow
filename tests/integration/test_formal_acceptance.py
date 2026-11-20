from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.integration.formal_gate_bundle import (
    EXCLUSION_REVIEW_ID,
    MATRIX_RUN_PATH,
    RELEASE_RUN_PATH,
    RUN_ID,
    SE_REVIEW_ID,
    TEST_REVIEW_ID,
    FormalGateBundle,
    load_yaml,
    sha256_file,
)


pytestmark = pytest.mark.integration


def _record_stage(
    run_cli: Any,
    bundle: FormalGateBundle,
    run_path: Path,
    event_path: Path,
    output_path: Path,
) -> Any:
    return run_cli(
        "autotest_workflow.py",
        [
            "record-stage",
            "--run",
            str(run_path),
            "--event",
            str(event_path),
            "--output",
            str(output_path),
        ],
        cwd=bundle.workspace,
    )


def _assert_blocked_gate(
    contract_helpers: Any,
    result: Any,
    output_path: Path,
) -> dict[str, Any]:
    payload = contract_helpers.assert_cli_error(
        result,
        3,
        "input_blocker",
    )
    assert output_path.is_file()
    run = load_yaml(output_path)
    gate = run["summary"]["eligibility_gate"]
    assert gate["acceptance_eligible"] is False
    assert gate["release_gate_eligible"] is False
    assert run["summary"]["acceptance_eligible"] is False
    assert run["summary"]["release_gate_eligible"] is False
    return payload


def _replace_automated_evidence(
    matrix: dict[str, Any],
    *,
    case_id: str,
    evidence_id: str,
) -> None:
    scope = next(
        item for item in matrix["case_scopes"] if item["case_id"] == case_id
    )
    scope["evidence_ids"] = [evidence_id]
    for item in matrix["items"]:
        if case_id not in item["test_case_ids"]:
            continue
        evidence_ids: list[str] = []
        for current_case in item["test_case_ids"]:
            current_scope = next(
                candidate
                for candidate in matrix["case_scopes"]
                if candidate["case_id"] == current_case
            )
            evidence_ids.extend(current_scope["evidence_ids"])
        item["evidence_ids"] = list(dict.fromkeys(evidence_ids))
        return
    raise AssertionError(f"automated item does not cover {case_id}")


@pytest.mark.parametrize(
    ("kind", "path_attribute"),
    (
        ("workflow", "run_path"),
        ("design", "design_path"),
        ("verification", "verification_path"),
    ),
)
def test_formal_gate_positive_documents_satisfy_production_schema(
    run_cli: Any,
    formal_gate_bundle: FormalGateBundle,
    kind: str,
    path_attribute: str,
) -> None:
    bundle = formal_gate_bundle
    input_path = getattr(bundle, path_attribute)

    result = run_cli(
        "validate_handoff.py",
        ["--kind", kind, "--input", str(input_path)],
        cwd=bundle.workspace,
    )
    payload = result.require_json()

    assert result.returncode == 0
    assert payload["status"] == "ok"
    assert payload["errors"] == []


def test_pre_record_event_declares_archives_without_materializing_sources(
    formal_gate_bundle: FormalGateBundle,
    tmp_path: Path,
) -> None:
    bundle = formal_gate_bundle
    event = load_yaml(bundle.build_acceptance_event("pre-record-event.yaml"))
    projection_root = tmp_path / "archive-projection"

    for artifact in event["artifacts"]:
        source_path = artifact.get("source_path")
        run_path = bundle.run_root / artifact["path"]
        if source_path is None:
            assert run_path.is_file()
            assert artifact["sha256"] == sha256_file(run_path)
            continue

        source_file = bundle.workspace / source_path
        assert source_file.is_file()
        assert artifact["source_sha256"] == sha256_file(source_file)
        assert not run_path.exists()

        projected = projection_root / artifact["path"]
        projected.parent.mkdir(parents=True, exist_ok=True)
        projected.write_bytes(source_file.read_bytes())
        assert artifact["sha256"] == sha256_file(projected)
        assert artifact["sha256"] == artifact["source_sha256"]


def test_formal_acceptance_positive_chain_closes_all_three_modes(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    before = sha256_file(bundle.run_path)
    output = bundle.run_root / "accepted-run.yaml"
    event = bundle.build_acceptance_event()

    result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        event,
        output,
    )
    payload = contract_helpers.assert_cli_json(result)
    assert result.returncode == 0
    assert payload["status"] == "ok"
    assert sha256_file(bundle.run_path) == before

    run = load_yaml(output)
    gate = run["summary"]["eligibility_gate"]
    assert gate["acceptance_eligible"] is True
    assert gate["release_gate_eligible"] is False
    assert run["summary"]["acceptance_eligible"] is True
    assert run["summary"]["release_gate_eligible"] is False
    assert gate["test_review_id"] == TEST_REVIEW_ID
    assert gate["se_review_id"] == SE_REVIEW_ID
    assert gate["acceptance_blocking_reasons"] == []

    matrix_source = bundle.matrix_source_path
    matrix_run = bundle.run_root / MATRIX_RUN_PATH
    assert matrix_run.is_file()
    assert gate["acceptance_matrix_source_path"] == (
        f"docs/testing/acceptance-matrix-{RUN_ID}.json"
    )
    assert gate["acceptance_matrix_run_path"] == MATRIX_RUN_PATH
    assert gate["acceptance_matrix_source_sha256"] == sha256_file(matrix_source)
    assert gate["acceptance_matrix_run_sha256"] == sha256_file(matrix_run)
    assert sha256_file(matrix_source) == sha256_file(matrix_run)

    manual_artifacts = [
        artifact
        for artifact in run["artifacts"]
        if artifact["type"] == "manual_acceptance_evidence"
    ]
    assert len(manual_artifacts) == 1
    manual = manual_artifacts[0]
    assert manual["status"] == "active"
    assert manual["path"] == "evidence/manual/TC-MANUAL-003.json"
    assert manual["sha256"] == sha256_file(bundle.manual_evidence_path)

    modes = {
        scope["case_id"]: scope["acceptance_mode"]
        for scope in bundle.read_matrix()["case_scopes"]
    }
    assert modes == {
        "TC-AUTO-PASS-001": "automated",
        "TC-AUTO-NOT-RUN-002": "automated",
        "TC-MANUAL-003": "manual",
        "TC-EXCLUDED-004": "accepted_exclusion",
    }


def test_automated_not_run_evidence_blocks_acceptance(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    matrix = bundle.read_matrix()
    _replace_automated_evidence(
        matrix,
        case_id="TC-AUTO-NOT-RUN-002",
        evidence_id="VR-AUTO-NOT-RUN-002",
    )
    bundle.write_matrix(matrix)
    event = bundle.build_acceptance_event("not-run-event.yaml")
    output = bundle.run_root / "not-run-output.yaml"

    result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        event,
        output,
    )
    payload = _assert_blocked_gate(contract_helpers, result, output)
    contract_helpers.assert_error_mentions(
        payload,
        "TC-AUTO-NOT-RUN-002",
        any_of=("not_run", "not passed", "未执行"),
    )


def test_manual_actual_hash_mismatch_blocks_acceptance(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    matrix = bundle.read_matrix()
    declared = "0" * 64
    matrix["manual_acceptance_items"][0]["sha256"] = declared
    bundle.write_matrix(matrix)
    event = bundle.build_acceptance_event("manual-hash-event.yaml")
    output = bundle.run_root / "manual-hash-output.yaml"

    result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        event,
        output,
    )
    payload = _assert_blocked_gate(contract_helpers, result, output)
    actual = sha256_file(bundle.manual_evidence_path)
    contract_helpers.assert_error_mentions(
        payload,
        "TC-MANUAL-003",
        declared,
        actual,
    )


def test_manual_reviewer_must_be_registered_on_the_same_run(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    matrix = bundle.read_matrix()
    matrix["manual_acceptance_items"][0]["reviewer"] = "UNREGISTERED-REVIEWER"
    bundle.write_matrix(matrix)
    event = bundle.build_acceptance_event("manual-reviewer-event.yaml")
    output = bundle.run_root / "manual-reviewer-output.yaml"

    result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        event,
        output,
    )
    payload = _assert_blocked_gate(contract_helpers, result, output)
    contract_helpers.assert_error_mentions(
        payload,
        "TC-MANUAL-003",
        "UNREGISTERED-REVIEWER",
    )


def test_exclusion_changes_requested_blocks_acceptance(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    review = bundle.read_review("exclusion")
    review["decision"] = "changes_requested"
    bundle.write_review("exclusion", review)
    event = bundle.build_acceptance_event("exclusion-denied-event.yaml")
    output = bundle.run_root / "exclusion-denied-output.yaml"

    result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        event,
        output,
    )
    payload = _assert_blocked_gate(contract_helpers, result, output)
    contract_helpers.assert_error_mentions(
        payload,
        "TC-EXCLUDED-004",
        EXCLUSION_REVIEW_ID,
        any_of=("changes_requested", "not approved", "未批准"),
    )


def test_se_review_changes_requested_blocks_acceptance(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    review = bundle.read_review("se")
    review["decision"] = "changes_requested"
    bundle.write_review("se", review)
    event = bundle.build_acceptance_event("se-changes-requested-event.yaml")
    output = bundle.run_root / "se-changes-requested-output.yaml"

    result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        event,
        output,
    )
    payload = _assert_blocked_gate(contract_helpers, result, output)
    contract_helpers.assert_error_mentions(
        payload,
        SE_REVIEW_ID,
        any_of=("changes_requested", "not approved", "未批准"),
    )


def test_source_hash_mismatch_is_a_contract_error(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    event = bundle.build_acceptance_event(
        "source-hash-event.yaml",
        source_hash_override="f" * 64,
    )
    output = bundle.run_root / "source-hash-output.yaml"

    result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        event,
        output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    assert not output.exists()
    assert not (bundle.run_root / MATRIX_RUN_PATH).exists()
    contract_helpers.assert_error_mentions(
        payload,
        any_of=("sha256", "hash", "哈希"),
    )


def test_stale_run_copy_hash_is_a_contract_error(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    event = bundle.build_acceptance_event("run-hash-event.yaml")
    stale_path = bundle.run_root / MATRIX_RUN_PATH
    stale_path.parent.mkdir(parents=True, exist_ok=True)
    stale_bytes = b'{"stale":"synthetic-run-copy"}\n'
    stale_path.write_bytes(stale_bytes)
    output = bundle.run_root / "run-hash-output.yaml"

    result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        event,
        output,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    assert not output.exists()
    assert stale_path.read_bytes() == stale_bytes
    contract_helpers.assert_error_mentions(
        payload,
        any_of=("sha256", "hash", "哈希"),
    )


def test_release_gate_without_independent_authorization_keeps_release_false(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    accepted = bundle.run_root / "accepted-before-missing-release.yaml"
    acceptance_event = bundle.build_acceptance_event(
        "acceptance-before-missing-release.yaml"
    )
    acceptance_result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        acceptance_event,
        accepted,
    )
    contract_helpers.assert_cli_json(acceptance_result)
    assert acceptance_result.returncode == 0

    delivery_started = bundle.run_root / "delivery-started-missing-release.yaml"
    delivery_event = bundle.build_delivery_start_event(
        "delivery-start-missing-release.yaml"
    )
    delivery_result = _record_stage(
        run_cli,
        bundle,
        accepted,
        delivery_event,
        delivery_started,
    )
    contract_helpers.assert_cli_json(delivery_result)
    assert delivery_result.returncode == 0
    before_release = load_yaml(delivery_started)
    assert before_release["summary"]["acceptance_eligible"] is True
    assert before_release["summary"]["release_gate_eligible"] is False

    release_event = bundle.build_release_event(
        include_authorization=False,
        filename="release-without-authorization.yaml",
    )
    release_output = bundle.run_root / "release-without-authorization-output.yaml"
    release_result = _record_stage(
        run_cli,
        bundle,
        delivery_started,
        release_event,
        release_output,
    )
    payload = contract_helpers.assert_cli_error(
        release_result,
        3,
        "input_blocker",
    )
    assert release_output.is_file()
    released = load_yaml(release_output)
    gate = released["summary"]["eligibility_gate"]
    assert gate["acceptance_eligible"] is True
    assert gate["release_gate_eligible"] is False
    assert gate["release_authorization_artifact_id"] is None
    contract_helpers.assert_error_mentions(
        payload,
        any_of=("release_authorization", "authorization", "授权"),
    )


def test_release_gate_requires_and_accepts_independent_authorization(
    run_cli: Any,
    contract_helpers: Any,
    formal_gate_bundle: FormalGateBundle,
) -> None:
    bundle = formal_gate_bundle
    accepted = bundle.run_root / "accepted-before-release.yaml"
    acceptance_event = bundle.build_acceptance_event(
        "acceptance-before-release.yaml"
    )
    acceptance_result = _record_stage(
        run_cli,
        bundle,
        bundle.run_path,
        acceptance_event,
        accepted,
    )
    contract_helpers.assert_cli_json(acceptance_result)
    assert acceptance_result.returncode == 0

    delivery_started = bundle.run_root / "delivery-started.yaml"
    delivery_event = bundle.build_delivery_start_event()
    delivery_result = _record_stage(
        run_cli,
        bundle,
        accepted,
        delivery_event,
        delivery_started,
    )
    contract_helpers.assert_cli_json(delivery_result)
    assert delivery_result.returncode == 0

    release_event = bundle.build_release_event(
        include_authorization=True,
        filename="release-with-authorization.yaml",
    )
    release_output = bundle.run_root / "released-run.yaml"
    release_result = _record_stage(
        run_cli,
        bundle,
        delivery_started,
        release_event,
        release_output,
    )
    payload = contract_helpers.assert_cli_json(release_result)
    assert release_result.returncode == 0
    assert payload["status"] == "ok"

    released = load_yaml(release_output)
    gate = released["summary"]["eligibility_gate"]
    assert gate["acceptance_eligible"] is True
    assert gate["release_gate_eligible"] is True
    assert released["summary"]["acceptance_eligible"] is True
    assert released["summary"]["release_gate_eligible"] is True
    assert gate["release_authorization_artifact_id"] == (
        "ART-RELEASE-AUTHORIZATION"
    )
    assert gate["release_authorization_run_path"] == RELEASE_RUN_PATH
    assert gate["release_approver"] == "SE-FORMAL-GATE-RELEASER"
    assert gate["release_blocking_reasons"] == []

    authorization = bundle.run_root / RELEASE_RUN_PATH
    assert authorization.is_file()
    assert gate["release_authorization_source_sha256"] == sha256_file(
        bundle.release_authorization_source_path
    )
    assert gate["release_authorization_run_sha256"] == sha256_file(authorization)
    assert sha256_file(bundle.release_authorization_source_path) == sha256_file(
        authorization
    )
    auth_artifacts = [
        artifact
        for artifact in released["artifacts"]
        if artifact["artifact_id"] == "ART-RELEASE-AUTHORIZATION"
    ]
    assert len(auth_artifacts) == 1
    assert auth_artifacts[0]["status"] == "active"
