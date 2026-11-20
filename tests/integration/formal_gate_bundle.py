from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

import yaml


RUN_ID = "RUN-20261119T000000Z-formal-gate-7f3c9a21"
SE_AGENT_ID = "SE-FORMAL-GATE-01"
TEST_AGENT_ID = "TEST-FORMAL-GATE-01"
MANUAL_REVIEWER_ID = "MANUAL-FORMAL-GATE-01"
TEST_REVIEW_ID = f"REVIEW-TEST-{RUN_ID}"
EXCLUSION_REVIEW_ID = "SE-REVIEW-FORMAL-GATE-EXCLUSION-001"
SE_REVIEW_ID = "SE-REVIEW-FORMAL-GATE-TEST-001"
RELEASE_APPROVER = "SE-FORMAL-GATE-RELEASER"

MATRIX_RUN_PATH = "evidence/acceptance-matrix.json"
MANUAL_RUN_PATH = "evidence/manual/TC-MANUAL-003.json"
EXCLUSION_REVIEW_RUN_PATH = f"evidence/reviews/{EXCLUSION_REVIEW_ID}.json"
SE_REVIEW_RUN_PATH = f"evidence/reviews/{SE_REVIEW_ID}.json"
MATRIX_SOURCE_PATH = f"docs/testing/acceptance-matrix-{RUN_ID}.json"
EXCLUSION_REVIEW_SOURCE_PATH = (
    f"docs/reviews/se-review-evidence-{EXCLUSION_REVIEW_ID}.json"
)
SE_REVIEW_SOURCE_PATH = (
    f"docs/reviews/se-review-evidence-{SE_REVIEW_ID}.json"
)
RELEASE_SOURCE_PATH = f"docs/reviews/release-authorization-{RUN_ID}.json"
RELEASE_RUN_PATH = "evidence/reviews/release-authorization.json"

STAGE_NAMES = (
    "INTAKE",
    "STRATEGY",
    "SOLUTION",
    "CASE_DESIGN",
    "DESIGN_REVIEW",
    "REPOSITORY_PROBE",
    "ROUTE_REVIEW",
    "IMPLEMENTATION",
    "IMPLEMENTATION_REVIEW",
    "VERIFICATION",
    "TEST_REVIEW",
    "DELIVERY",
)


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_bytes(value: Any) -> bytes:
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")


def _write_json(path: Path, value: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(value))
    return path


def _write_yaml(path: Path, value: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = yaml.safe_dump(
        value,
        allow_unicode=True,
        sort_keys=False,
    ).encode("utf-8")
    path.write_bytes(payload)
    return path


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def load_yaml(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _git(workspace: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=workspace,
        shell=False,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout.strip()


def _initialize_revision(workspace: Path) -> str:
    workspace.mkdir(parents=True, exist_ok=True)
    _git(workspace, "init", "-q")
    (workspace / ".formal-gate-fixture").write_text(
        "synthetic formal gate workspace\n",
        encoding="utf-8",
    )
    _git(workspace, "add", ".formal-gate-fixture")
    _git(
        workspace,
        "-c",
        "user.name=Formal Gate Fixture",
        "-c",
        "user.email=formal-gate@example.invalid",
        "commit",
        "-q",
        "-m",
        "synthetic base",
    )
    return _git(workspace, "rev-parse", "HEAD")


def _case(
    case_id: str,
    requirement_id: str,
    automation_status: str,
    required_level: str | None,
    title: str,
    input_order: int,
) -> dict[str, Any]:
    automatable = automation_status == "automatable"
    target_type = "cli" if automation_status == "automatable" else "manual"
    if automatable:
        surface = "cli"
        execution_target = "host"
        runtime = "generic"
        framework = "pytest"
        support_status = "ready"
        automation_blockers: list[str] = []
    elif automation_status == "manual":
        surface = "scenario"
        execution_target = "unknown"
        runtime = "unknown"
        framework = None
        support_status = "unknown"
        automation_blockers = ["human_observation_required"]
    else:
        surface = "unknown"
        execution_target = "unknown"
        runtime = "unknown"
        framework = None
        support_status = "unknown"
        automation_blockers = ["hardware_unavailable"]
    return {
        "id": case_id,
        "requirement_ids": [requirement_id],
        "title": title,
        "module": "formal-gate",
        "layer": "integration",
        "priority": "P0",
        "target_object": {
            "type": target_type,
            "identifier": "autotest_workflow.py record-stage",
        },
        "preconditions": ["The synthetic formal run is ready for gate review"],
        "actions": ["Execute the approved formal gate scenario"],
        "success_criteria": ["The formal gate result matches the approved mode"],
        "test_data": {"fixture_role": "dynamic-integration"},
        "cleanup": [],
        "dimensions": ["normal", "state"],
        "routing": {
            "test_surface": surface,
            "execution_target": execution_target,
            "runtime": runtime,
            "framework_hint": framework,
            "support_status": support_status,
            "resolution_source": "declared",
            "requires_probe": False,
        },
        "automation_status": automation_status,
        "required_verification_level": required_level,
        "automation_blockers": automation_blockers,
        "assumptions": [],
        "traceability_exclusion_reason": None,
        "input_order": input_order,
    }


def _design_cases() -> list[dict[str, Any]]:
    return [
        _case(
            "TC-AUTO-PASS-001",
            "SR-AUTO-PASS",
            "automatable",
            "L2",
            "Automated case has a current passed L2 result",
            0,
        ),
        _case(
            "TC-AUTO-NOT-RUN-002",
            "SR-AUTO-NOT-RUN",
            "automatable",
            "L2",
            "Automated not_run evidence cannot satisfy acceptance",
            1,
        ),
        _case(
            "TC-MANUAL-003",
            "SR-MANUAL",
            "manual",
            "L0",
            "Manual acceptance uses reviewed run-relative evidence",
            2,
        ),
        _case(
            "TC-EXCLUDED-004",
            "SR-EXCLUDED",
            "blocked",
            "L0",
            "Blocked case is closed only by SE approved exclusion",
            3,
        ),
    ]


def _test_cases_artifact(
    *,
    path: str,
    sha256: str,
    semantic_sha256: str,
) -> dict[str, Any]:
    return {
        "artifact_id": "ART-FORMAL-GATE-TEST-CASES",
        "type": "test_cases_yaml",
        "path": path,
        "sha256": sha256,
        "source_test_cases_path": path,
        "source_test_cases_sha256": sha256,
        "source_test_cases_semantic_sha256": semantic_sha256,
        "document_status": "final",
        "validation_mode": "formal",
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "assumptions": [],
        "open_items": [],
    }


def _design_document(
    cases: Sequence[Mapping[str, Any]],
    test_cases_artifact: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "document_status": "final",
        "validation_mode": "formal",
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "source_strategy_schema": "1.1",
        "source_solution_schema": "1.1",
        "project": {
            "name": "formal-gate-fixture",
            "type": "embedded",
            "repository": None,
            "requirement_baseline": "integration-baseline-1",
        },
        "requirement_traceability": [
            {
                "requirement_id": case["requirement_ids"][0],
                "module": "formal-gate",
                "layer": "integration",
                "case_ids": [case["id"]],
            }
            for case in cases
        ],
        "coverage_matrix": [
            {
                "module": "formal-gate",
                "layer": "integration",
                "target_object": "autotest_workflow.py record-stage",
                "dimensions": ["normal", "state"],
                "case_ids": [case["id"] for case in cases],
                "exclusion_reason": None,
            }
        ],
        "test_cases": cases,
        "artifacts": [dict(test_cases_artifact)],
        "assumptions": [],
        "conflicts": [],
        "open_items": [],
    }


def _test_cases_document(
    cases: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "document_status": "final",
        "validation_mode": "formal",
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "test_cases": list(cases),
        "assumptions": [],
        "open_items": [],
    }


def _verification_result(
    result_id: str,
    case_id: str,
    verdict: str,
    revision: str,
    *,
    attempt: int = 1,
) -> dict[str, Any]:
    passed = verdict == "passed"
    return {
        "result_id": result_id,
        "case_id": case_id,
        "contract_id": "CTR-FORMAL-GATE",
        "vector_id": f"VEC-{case_id}",
        "side": "native",
        "level": "L2",
        "attempt": attempt,
        "verdict": verdict,
        "failure_class": None,
        "reason_code": None if passed else "execution_not_requested",
        "command": {
            "argv": [
                "python",
                "-m",
                "pytest",
                "tests/integration/test_formal_acceptance.py",
                "-q",
            ],
            "cwd": ".",
            "timeout_seconds": 300,
        },
        "exit_code": 0 if passed else None,
        "started_at": "2026-11-19T00:20:00Z" if passed else None,
        "finished_at": "2026-11-19T00:20:01Z" if passed else None,
        "evidence_paths": (
            [f"evidence/results/{result_id}.json"] if passed else []
        ),
        "source_revision": revision,
        "environment_fingerprint": "synthetic-windows-python",
        "expected": "The synthetic verification follows its selected verdict",
        "observed": (
            "The command passed"
            if passed
            else "Execution was not requested"
        ),
    }


def _verification_report(
    revision: str,
    implementation_sha256: str,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "document_status": "final",
        "validation_mode": "formal",
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "report_id": "VERIFY-FORMAL-GATE-001",
        "source_implementation_sha256": implementation_sha256,
        "results": [
            _verification_result(
                "VR-AUTO-PASS-001",
                "TC-AUTO-PASS-001",
                "passed",
                revision,
            ),
            _verification_result(
                "VR-AUTO-PASS-002",
                "TC-AUTO-NOT-RUN-002",
                "passed",
                revision,
            ),
            _verification_result(
                "VR-AUTO-NOT-RUN-002",
                "TC-AUTO-NOT-RUN-002",
                "not_run",
                revision,
                attempt=2,
            ),
        ],
        "comparisons": [],
        "summary": {
            "total": 3,
            "passed": 2,
            "product_failed": 0,
            "test_failed": 0,
            "infrastructure_failed": 0,
            "blocked": 0,
            "not_run": 1,
            "highest_verified_level": "L2",
        },
        "assumptions": [],
        "open_items": [],
    }


def _manual_evidence() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "evidence_id": "MEV-MANUAL-003",
        "case_id": "TC-MANUAL-003",
        "status": "passed",
        "reviewer": MANUAL_REVIEWER_ID,
        "reviewed_at": "2026-11-19T00:22:00Z",
        "preconditions_observed": [
            "The registered manual reviewer received the synthetic fixture"
        ],
        "actions_observed": [
            "The reviewer inspected the documented interaction"
        ],
        "actual_result": "The observed interaction matched the success criteria",
        "evidence": ["manual-observation-log-001"],
    }


def _acceptance_matrix(
    design_sha256: str,
    test_cases_sha256: str,
    manual_sha256: str,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "artifact_id": "ART-ACCEPTANCE-MATRIX",
        "run_id": RUN_ID,
        "project": {
            "name": "formal-gate-fixture",
            "requirement_baseline": "integration-baseline-1",
        },
        "source_design_sha256": design_sha256,
        "source_test_cases_sha256": test_cases_sha256,
        "case_scopes": [
            {
                "case_id": "TC-AUTO-PASS-001",
                "acceptance_mode": "automated",
                "reason": "design automation_status=automatable",
                "owner": "TEST-AGENT",
                "requirement_refs": ["SR-AUTO-PASS"],
                "evidence_ids": ["VR-AUTO-PASS-001"],
                "exclusion_review_id": None,
            },
            {
                "case_id": "TC-AUTO-NOT-RUN-002",
                "acceptance_mode": "automated",
                "reason": "design automation_status=automatable",
                "owner": "TEST-AGENT",
                "requirement_refs": ["SR-AUTO-NOT-RUN"],
                "evidence_ids": ["VR-AUTO-PASS-002"],
                "exclusion_review_id": None,
            },
            {
                "case_id": "TC-MANUAL-003",
                "acceptance_mode": "manual",
                "reason": "The interaction requires human observation",
                "owner": "TEST-AGENT",
                "requirement_refs": ["SR-MANUAL"],
                "evidence_ids": ["MEV-MANUAL-003"],
                "exclusion_review_id": None,
            },
            {
                "case_id": "TC-EXCLUDED-004",
                "acceptance_mode": "accepted_exclusion",
                "reason": "The required hardware is unavailable for this run",
                "owner": "SE",
                "requirement_refs": ["SR-EXCLUDED"],
                "evidence_ids": [],
                "exclusion_review_id": EXCLUSION_REVIEW_ID,
            },
        ],
        "items": [
            {
                "acceptance_id": "ACC-AUTO-001",
                "requirement_refs": ["SR-AUTO-PASS", "SR-AUTO-NOT-RUN"],
                "test_case_ids": [
                    "TC-AUTO-PASS-001",
                    "TC-AUTO-NOT-RUN-002",
                ],
                "status": "covered",
                "evidence_ids": [
                    "VR-AUTO-PASS-001",
                    "VR-AUTO-PASS-002",
                ],
            }
        ],
        "manual_acceptance_items": [
            {
                "acceptance_id": "MAN-003",
                "evidence_id": "MEV-MANUAL-003",
                "test_case_ids": ["TC-MANUAL-003"],
                "requirement_refs": ["SR-MANUAL"],
                "status": "passed",
                "reviewer": MANUAL_REVIEWER_ID,
                "evidence_path": MANUAL_RUN_PATH,
                "sha256": manual_sha256,
                "reviewed_at": "2026-11-19T00:22:00Z",
            }
        ],
        "uncovered_acceptance_items": [],
        "open_blockers": [],
        "created_at": "2026-11-19T00:23:00Z",
    }


def _review_evidence(
    review_id: str,
    revision: str,
    matrix_sha256: str,
    previous_review_id: str | None,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "artifact_id": (
            "ART-SE-REVIEW-EXCLUSION"
            if review_id == EXCLUSION_REVIEW_ID
            else "ART-SE-REVIEW-EVIDENCE"
        ),
        "review_id": review_id,
        "run_id": RUN_ID,
        "reviewer_role": "SE",
        "reviewer_session_id": SE_AGENT_ID,
        "decision": "approved",
        "source_revision": revision,
        "reviewed_artifacts": [
            {
                "artifact_id": "ART-ACCEPTANCE-MATRIX",
                "sha256": matrix_sha256,
            }
        ],
        "findings": [],
        "open_blockers": [],
        "created_at": "2026-11-19T00:24:00Z",
        "previous_review_id": previous_review_id,
    }


def _event_artifact(
    *,
    artifact_id: str,
    artifact_type: str,
    source_path: str | None,
    source_sha256: str | None,
    path: str,
    sha256: str,
    document: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "artifact_id": artifact_id,
        "type": artifact_type,
        "source_path": source_path,
        "source_sha256": source_sha256,
        "path": path,
        "sha256": sha256,
        "semantic_sha256": canonical_sha256(document),
        "source_test_cases_path": None,
        "source_test_cases_sha256": None,
        "document_status": document.get("document_status", "final"),
        "validation_mode": document.get("validation_mode", "formal"),
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "assumptions": [],
        "open_items": [],
    }


def _stage(
    name: str,
    status: str,
    at: str,
    input_hash: str | None = None,
    output_hash: str | None = None,
) -> dict[str, Any]:
    history: list[dict[str, Any]] = []
    if status != "pending":
        history.append(
            {
                "at": at,
                "actor": TEST_AGENT_ID,
                "from": "pending",
                "to": "in_progress",
                "input_hash": input_hash,
                "output_hash": None,
                "message": f"Start {name}",
            }
        )
    if status == "ready_for_review":
        history.append(
            {
                "at": at,
                "actor": TEST_AGENT_ID,
                "from": "in_progress",
                "to": "ready_for_review",
                "input_hash": input_hash,
                "output_hash": output_hash,
                "message": f"Submit {name}",
            }
        )
    if status == "completed":
        history.extend(
            [
                {
                    "at": at,
                    "actor": TEST_AGENT_ID,
                    "from": "in_progress",
                    "to": "ready_for_review",
                    "input_hash": input_hash,
                    "output_hash": output_hash,
                    "message": f"Finish {name}",
                },
                {
                    "at": at,
                    "actor": SE_AGENT_ID,
                    "from": "ready_for_review",
                    "to": "approved",
                    "input_hash": input_hash,
                    "output_hash": output_hash,
                    "message": f"Approve {name}",
                },
                {
                    "at": at,
                    "actor": TEST_AGENT_ID,
                    "from": "approved",
                    "to": "completed",
                    "input_hash": input_hash,
                    "output_hash": output_hash,
                    "message": f"Complete {name}",
                },
            ]
        )
    return {
        "name": name,
        "status": status,
        "attempt": 0 if status == "pending" else 1,
        "actor": None if status == "pending" else TEST_AGENT_ID,
        "started_at": None if status == "pending" else at,
        "finished_at": None if status == "pending" else at,
        "input_hashes": [] if input_hash is None else [input_hash],
        "output_hashes": [] if output_hash is None else [output_hash],
        "message": (
            None if status == "pending" else f"{name} status={status}"
        ),
        "history": history,
    }


def _timestamps() -> Iterator[str]:
    for minute in range(30):
        yield f"2026-11-19T00:{minute:02d}:00Z"
    raise AssertionError("formal gate fixture exhausted timestamps")


def _stage_counts(stages: list[Mapping[str, Any]]) -> dict[str, int]:
    counts = {
        "pending": 0,
        "in_progress": 0,
        "blocked": 0,
        "ready_for_review": 0,
        "approved": 0,
        "failed": 0,
        "completed": 0,
        "skipped": 0,
    }
    for stage in stages:
        counts[str(stage["status"])] += 1
    return counts


def _gate_skeleton() -> dict[str, Any]:
    return {
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "acceptance_matrix_artifact_id": None,
        "acceptance_matrix_source_path": None,
        "acceptance_matrix_run_path": None,
        "acceptance_matrix_source_sha256": None,
        "acceptance_matrix_run_sha256": None,
        "verification_report_artifact_id": None,
        "verification_report_sha256": None,
        "test_review_id": None,
        "se_review_evidence_artifact_id": None,
        "se_review_evidence_source_path": None,
        "se_review_evidence_run_path": None,
        "se_review_evidence_source_sha256": None,
        "se_review_evidence_run_sha256": None,
        "se_review_id": None,
        "release_authorization_artifact_id": None,
        "release_authorization_source_path": None,
        "release_authorization_run_path": None,
        "release_authorization_source_sha256": None,
        "release_authorization_run_sha256": None,
        "release_approver": None,
        "acceptance_blocking_reasons": ["formal_gate_not_evaluated"],
        "release_blocking_reasons": [
            "acceptance_not_eligible",
            "release_authorization_missing",
        ],
    }


def _active_artifact(
    *,
    artifact_id: str,
    artifact_type: str,
    source_path: str,
    source_sha256: str,
    source_stage: str,
    path: str,
    sha256: str,
    semantic_sha256: str,
    source_test_cases_path: str,
    test_cases_hash: str,
    test_cases_semantic_hash: str,
) -> dict[str, Any]:
    return {
        "artifact_id": artifact_id,
        "type": artifact_type,
        "source_path": source_path,
        "path": path,
        "sha256": sha256,
        "source_sha256": source_sha256,
        "semantic_sha256": semantic_sha256,
        "source_stage": source_stage,
        "status": "active",
        "supersedes": None,
        "source_test_cases_path": source_test_cases_path,
        "source_test_cases_sha256": test_cases_hash,
        "source_test_cases_semantic_sha256": test_cases_semantic_hash,
        "document_status": "final",
        "validation_mode": "formal",
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "assumptions": [],
        "open_items": [],
    }


def _workflow_run(
    *,
    revision: str,
    design: Mapping[str, Any],
    test_cases: Mapping[str, Any],
    verification: Mapping[str, Any],
    hashes: Mapping[str, str],
) -> dict[str, Any]:
    source_root = f"runs/{RUN_ID}"
    test_cases_source_path = f"{source_root}/test_cases.yaml"
    timestamps = _timestamps()
    stages = [
        _stage(
            name,
            "completed",
            next(timestamps),
            hashes["design"],
            hashes["test_cases"],
        )
        for name in STAGE_NAMES[:10]
    ]
    stages.append(
        _stage(
            "TEST_REVIEW",
            "ready_for_review",
            next(timestamps),
            hashes["verification"],
        )
    )
    stages.append(_stage("DELIVERY", "pending", next(timestamps)))
    return {
        "schema_version": "1.0",
        "run_id": RUN_ID,
        "mode": "implement",
        "status": "in_progress",
        "document_status": "final",
        "validation_mode": "formal",
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "project": {
            "name": "formal-gate-fixture",
            "type": "embedded",
            "requirement_baseline": "integration-baseline-1",
            "repository_candidates": [],
            "selected_repository": ".",
        },
        "source_control": {
            "revision": revision,
            "captured_at": "2026-11-19T00:00:00Z",
            "dirty": True,
        },
        "summary": {
            "current_stage": "TEST_REVIEW",
            "resume_from": None,
            "validation_mode": "formal",
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "eligibility_gate": _gate_skeleton(),
            "stage_counts": _stage_counts(stages),
        },
        "source_files": [],
        "stages": stages,
        "reviews": [
            {
                "review_id": f"REVIEW-DESIGN-{RUN_ID}",
                "stage": "DESIGN_REVIEW",
                "reviewer": "SE",
                "status": "approved",
                "design_sha256": hashes["design"],
                "source_test_cases_sha256": hashes["test_cases"],
                "findings": [],
                "conditions": [],
                "evidence": [],
                "reviewed_at": "2026-11-19T00:29:00Z",
                "scope": "formal",
                "open_blockers": [],
            }
        ],
        "agents": [
            {
                "role": "SE",
                "agent_id": SE_AGENT_ID,
                "model_request": "deepseek-test-agent-request",
                "reasoning_effort": "max",
                "task_ref": "production-task-7-formal-gate",
                "write_scope": ["docs/reviews/"],
                "spawned_at": "2026-11-19T00:00:00Z",
            },
            {
                "role": "TEST-AGENT",
                "agent_id": TEST_AGENT_ID,
                "model_request": "deepseek-test-agent-request",
                "reasoning_effort": "max",
                "task_ref": "production-task-7-formal-gate",
                "write_scope": ["tests/integration/"],
                "spawned_at": "2026-11-19T00:00:00Z",
            },
            {
                "role": "MANUAL-REVIEWER",
                "agent_id": MANUAL_REVIEWER_ID,
                "model_request": "human-review",
                "reasoning_effort": None,
                "task_ref": "production-task-7-manual-evidence",
                "write_scope": ["evidence/manual/"],
                "spawned_at": "2026-11-19T00:00:00Z",
            },
        ],
        "artifacts": [
            _active_artifact(
                artifact_id="ART-DESIGN-INTERFACE",
                artifact_type="design_interface",
                source_path=f"{source_root}/design.yaml",
                source_sha256=hashes["design"],
                source_stage="CASE_DESIGN",
                path="design.yaml",
                sha256=hashes["design"],
                semantic_sha256=canonical_sha256(design),
                source_test_cases_path=test_cases_source_path,
                test_cases_hash=hashes["test_cases"],
                test_cases_semantic_hash=hashes["test_cases_semantic"],
            ),
            _active_artifact(
                artifact_id="ART-FORMAL-GATE-TEST-CASES",
                artifact_type="test_cases_yaml",
                source_path=test_cases_source_path,
                source_sha256=hashes["test_cases"],
                source_stage="CASE_DESIGN",
                path="test_cases.yaml",
                sha256=hashes["test_cases"],
                semantic_sha256=canonical_sha256(test_cases),
                source_test_cases_path=test_cases_source_path,
                test_cases_hash=hashes["test_cases"],
                test_cases_semantic_hash=hashes["test_cases_semantic"],
            ),
            _active_artifact(
                artifact_id="ART-VERIFICATION-REPORT",
                artifact_type="verification_report",
                source_path=f"{source_root}/verification-report.json",
                source_sha256=hashes["verification"],
                source_stage="VERIFICATION",
                path="verification-report.json",
                sha256=hashes["verification"],
                semantic_sha256=canonical_sha256(verification),
                source_test_cases_path=test_cases_source_path,
                test_cases_hash=hashes["test_cases"],
                test_cases_semantic_hash=hashes["test_cases_semantic"],
            ),
        ],
        "errors": [],
        "open_items": [],
        "created_at": "2026-11-19T00:00:00Z",
        "updated_at": "2026-11-19T00:29:00Z",
    }


@dataclass
class FormalGateBundle:
    workspace: Path
    run_root: Path
    run_path: Path
    revision: str
    design_path: Path
    test_cases_path: Path
    verification_path: Path
    manual_evidence_path: Path
    matrix_source_path: Path
    exclusion_review_source_path: Path
    se_review_source_path: Path
    release_authorization_source_path: Path
    acceptance_event_path: Path

    def read_matrix(self) -> dict[str, Any]:
        return load_json(self.matrix_source_path)

    def write_matrix(self, matrix: Mapping[str, Any]) -> str:
        _write_json(self.matrix_source_path, matrix)
        matrix_hash = sha256_file(self.matrix_source_path)
        for path in (
            self.exclusion_review_source_path,
            self.se_review_source_path,
        ):
            review = load_json(path)
            review["reviewed_artifacts"][0]["sha256"] = matrix_hash
            _write_json(path, review)
        return matrix_hash

    def read_review(self, kind: str) -> dict[str, Any]:
        return load_json(self._review_source_path(kind))

    def write_review(self, kind: str, review: Mapping[str, Any]) -> str:
        path = self._review_source_path(kind)
        _write_json(path, review)
        return sha256_file(path)

    def _review_source_path(self, kind: str) -> Path:
        if kind == "exclusion":
            return self.exclusion_review_source_path
        if kind == "se":
            return self.se_review_source_path
        raise ValueError(f"unknown review kind: {kind}")

    def build_acceptance_event(
        self,
        filename: str = "acceptance-gate-event.yaml",
        *,
        source_hash_override: str | None = None,
        run_hash_override: str | None = None,
    ) -> Path:
        matrix = load_json(self.matrix_source_path)
        exclusion_review = load_json(self.exclusion_review_source_path)
        se_review = load_json(self.se_review_source_path)
        matrix_hash = sha256_file(self.matrix_source_path)
        exclusion_hash = sha256_file(self.exclusion_review_source_path)
        se_hash = sha256_file(self.se_review_source_path)
        verification_hash = sha256_file(self.verification_path)
        manual_hash = sha256_file(self.manual_evidence_path)
        event = {
            "schema_version": "1.0",
            "event_id": "EVT-FORMAL-GATE-ACCEPTANCE-001",
            "run_id": RUN_ID,
            "stage": "TEST_REVIEW",
            "event_type": "acceptance_gate",
            "document_status": "final",
            "validation_mode": "formal",
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "assumptions": [],
            "open_items": [],
            "transition": {
                "from": "ready_for_review",
                "to": "approved",
                "actor": SE_AGENT_ID,
                "message": "SE approves the synthetic formal acceptance chain",
                "input_hashes": [
                    sha256_file(self.design_path),
                    sha256_file(self.test_cases_path),
                    verification_hash,
                    matrix_hash,
                    se_hash,
                ],
            },
            "artifacts": [
                _event_artifact(
                    artifact_id="ART-ACCEPTANCE-MATRIX",
                    artifact_type="acceptance_matrix",
                    source_path=MATRIX_SOURCE_PATH,
                    source_sha256=matrix_hash,
                    path=MATRIX_RUN_PATH,
                    sha256=matrix_hash,
                    document=matrix,
                ),
                _event_artifact(
                    artifact_id="ART-SE-REVIEW-EXCLUSION",
                    artifact_type="review_evidence",
                    source_path=EXCLUSION_REVIEW_SOURCE_PATH,
                    source_sha256=exclusion_hash,
                    path=EXCLUSION_REVIEW_RUN_PATH,
                    sha256=exclusion_hash,
                    document=exclusion_review,
                ),
                _event_artifact(
                    artifact_id="ART-SE-REVIEW-EVIDENCE",
                    artifact_type="review_evidence",
                    source_path=SE_REVIEW_SOURCE_PATH,
                    source_sha256=se_hash,
                    path=SE_REVIEW_RUN_PATH,
                    sha256=se_hash,
                    document=se_review,
                ),
                _event_artifact(
                    artifact_id="ART-MANUAL-ACCEPTANCE-EVIDENCE",
                    artifact_type="manual_acceptance_evidence",
                    source_path=None,
                    source_sha256=None,
                    path=MANUAL_RUN_PATH,
                    sha256=manual_hash,
                    document=load_json(self.manual_evidence_path),
                ),
            ],
            "review": {
                "review_id": TEST_REVIEW_ID,
                "stage": "TEST_REVIEW",
                "reviewer": "SE",
                "status": "approved",
                "scope": "formal",
                "design_sha256": sha256_file(self.design_path),
                "source_test_cases_sha256": sha256_file(self.test_cases_path),
                "findings": [],
                "conditions": [],
                "evidence": [],
                "reviewed_at": "2026-11-19T00:25:00Z",
                "open_blockers": [],
            },
            "eligibility_request": {
                "acceptance_eligible": True,
                "release_gate_eligible": False,
            },
            "gate_evidence": {
                "acceptance_matrix_artifact_id": "ART-ACCEPTANCE-MATRIX",
                "acceptance_matrix_source_path": MATRIX_SOURCE_PATH,
                "acceptance_matrix_run_path": MATRIX_RUN_PATH,
                "acceptance_matrix_source_sha256": (
                    source_hash_override or matrix_hash
                ),
                "acceptance_matrix_run_sha256": (
                    run_hash_override or matrix_hash
                ),
                "verification_report_path": "verification-report.json",
                "verification_report_sha256": verification_hash,
                "test_review_id": TEST_REVIEW_ID,
                "se_review_evidence_artifact_id": "ART-SE-REVIEW-EVIDENCE",
                "se_review_evidence_source_path": SE_REVIEW_SOURCE_PATH,
                "se_review_evidence_run_path": SE_REVIEW_RUN_PATH,
                "se_review_evidence_source_sha256": se_hash,
                "se_review_evidence_run_sha256": se_hash,
                "se_review_id": SE_REVIEW_ID,
                "release_authorization_artifact_id": None,
                "release_authorization_source_path": None,
                "release_authorization_run_path": None,
                "release_authorization_source_sha256": None,
                "release_authorization_run_sha256": None,
                "release_approver": None,
            },
        }
        path = self.workspace / "events" / filename
        _write_yaml(path, event)
        return path

    def build_delivery_start_event(
        self,
        filename: str = "delivery-start-event.yaml",
    ) -> Path:
        event = {
            "schema_version": "1.0",
            "event_id": "EVT-FORMAL-GATE-DELIVERY-START-001",
            "run_id": RUN_ID,
            "stage": "DELIVERY",
            "event_type": "stage_transition",
            "document_status": "final",
            "validation_mode": "formal",
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "assumptions": [],
            "open_items": [],
            "transition": {
                "from": "pending",
                "to": "in_progress",
                "actor": TEST_AGENT_ID,
                "message": "Prepare delivery for the independent release gate",
                "input_hashes": [],
            },
            "artifacts": [],
            "review": None,
            "eligibility_request": None,
            "gate_evidence": None,
        }
        path = self.workspace / "events" / filename
        _write_yaml(path, event)
        return path

    def write_release_authorization(self) -> tuple[Path, str]:
        authorization = {
            "schema_version": "1.0",
            "authorization_id": "AUTH-FORMAL-GATE-RELEASE-001",
            "action": "release_gate",
            "targets": [f"run://{RUN_ID}"],
            "granted_by": "USER-INTEGRATION-FIXTURE",
            "granted_at": "2026-11-19T00:26:00Z",
            "expires_at": "2099-01-01T00:00:00Z",
            "scope": {
                "max_level": "L2",
                "commands": [],
                "exclusions": [],
                "release_approver": RELEASE_APPROVER,
            },
            "reference": RELEASE_SOURCE_PATH,
            "conditions": ["Only the named workflow run may pass release"],
        }
        path = self.workspace / RELEASE_SOURCE_PATH
        _write_json(path, authorization)
        return path, sha256_file(path)

    def build_release_event(
        self,
        *,
        include_authorization: bool,
        filename: str,
    ) -> Path:
        matrix_hash = sha256_file(self.matrix_source_path)
        se_hash = sha256_file(self.se_review_source_path)
        verification_hash = sha256_file(self.verification_path)
        artifacts: list[dict[str, Any]] = []
        auth_artifact_id: str | None = None
        auth_source_path: str | None = None
        auth_run_path: str | None = None
        auth_source_hash: str | None = None
        auth_run_hash: str | None = None
        if include_authorization:
            auth_path, auth_hash = self.write_release_authorization()
            auth_artifact_id = "ART-RELEASE-AUTHORIZATION"
            auth_source_path = RELEASE_SOURCE_PATH
            auth_run_path = RELEASE_RUN_PATH
            auth_source_hash = auth_hash
            auth_run_hash = auth_hash
            artifacts.append(
                _event_artifact(
                    artifact_id=auth_artifact_id,
                    artifact_type="release_authorization",
                    source_path=auth_source_path,
                    source_sha256=auth_source_hash,
                    path=auth_run_path,
                    sha256=auth_hash,
                    document=load_json(auth_path),
                )
            )
        event = {
            "schema_version": "1.0",
            "event_id": (
                "EVT-FORMAL-GATE-RELEASE-001"
                if include_authorization
                else "EVT-FORMAL-GATE-RELEASE-NO-AUTH-001"
            ),
            "run_id": RUN_ID,
            "stage": "DELIVERY",
            "event_type": "release_gate",
            "document_status": "final",
            "validation_mode": "formal",
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "assumptions": [],
            "open_items": [],
            "transition": {
                "from": "in_progress",
                "to": "ready_for_review",
                "actor": SE_AGENT_ID,
                "message": "Evaluate the independent release authorization",
                "input_hashes": [matrix_hash, verification_hash, se_hash],
            },
            "artifacts": artifacts,
            "review": None,
            "eligibility_request": {
                "acceptance_eligible": True,
                "release_gate_eligible": True,
            },
            "gate_evidence": {
                "acceptance_matrix_artifact_id": "ART-ACCEPTANCE-MATRIX",
                "acceptance_matrix_source_path": MATRIX_SOURCE_PATH,
                "acceptance_matrix_run_path": MATRIX_RUN_PATH,
                "acceptance_matrix_source_sha256": matrix_hash,
                "acceptance_matrix_run_sha256": matrix_hash,
                "verification_report_path": "verification-report.json",
                "verification_report_sha256": verification_hash,
                "test_review_id": TEST_REVIEW_ID,
                "se_review_evidence_artifact_id": "ART-SE-REVIEW-EVIDENCE",
                "se_review_evidence_source_path": SE_REVIEW_SOURCE_PATH,
                "se_review_evidence_run_path": SE_REVIEW_RUN_PATH,
                "se_review_evidence_source_sha256": se_hash,
                "se_review_evidence_run_sha256": se_hash,
                "se_review_id": SE_REVIEW_ID,
                "release_authorization_artifact_id": auth_artifact_id,
                "release_authorization_source_path": auth_source_path,
                "release_authorization_run_path": auth_run_path,
                "release_authorization_source_sha256": auth_source_hash,
                "release_authorization_run_sha256": auth_run_hash,
                "release_approver": RELEASE_APPROVER,
            },
        }
        path = self.workspace / "events" / filename
        _write_yaml(path, event)
        return path


def build_formal_gate_bundle(tmp_path: Path) -> FormalGateBundle:
    workspace = tmp_path / "formal-gate"
    revision = _initialize_revision(workspace)
    run_root = workspace / "runs" / RUN_ID
    run_root.mkdir(parents=True, exist_ok=True)

    cases = _design_cases()
    test_cases = _test_cases_document(cases)
    test_cases_path = _write_yaml(run_root / "test_cases.yaml", test_cases)
    test_cases_hash = sha256_file(test_cases_path)
    test_cases_semantic_hash = canonical_sha256(test_cases)
    design = _design_document(
        cases,
        _test_cases_artifact(
            path="test_cases.yaml",
            sha256=test_cases_hash,
            semantic_sha256=test_cases_semantic_hash,
        ),
    )
    design_path = _write_yaml(run_root / "design.yaml", design)
    verification = _verification_report(
        revision,
        sha256_file(workspace / ".formal-gate-fixture"),
    )
    verification_path = _write_json(
        run_root / "verification-report.json",
        verification,
    )
    manual_evidence = _manual_evidence()
    manual_path = _write_json(run_root / MANUAL_RUN_PATH, manual_evidence)

    hashes = {
        "design": sha256_file(design_path),
        "test_cases": test_cases_hash,
        "test_cases_semantic": test_cases_semantic_hash,
        "verification": sha256_file(verification_path),
    }
    matrix = _acceptance_matrix(
        hashes["design"],
        hashes["test_cases"],
        sha256_file(manual_path),
    )
    matrix_source_path = _write_json(workspace / MATRIX_SOURCE_PATH, matrix)
    matrix_hash = sha256_file(matrix_source_path)
    exclusion_review = _review_evidence(
        EXCLUSION_REVIEW_ID,
        revision,
        matrix_hash,
        None,
    )
    se_review = _review_evidence(
        SE_REVIEW_ID,
        revision,
        matrix_hash,
        EXCLUSION_REVIEW_ID,
    )
    exclusion_path = _write_json(
        workspace / EXCLUSION_REVIEW_SOURCE_PATH,
        exclusion_review,
    )
    se_path = _write_json(workspace / SE_REVIEW_SOURCE_PATH, se_review)

    run = _workflow_run(
        revision=revision,
        design=design,
        test_cases=test_cases,
        verification=verification,
        hashes=hashes,
    )
    run_path = _write_yaml(run_root / "run.yaml", run)
    bundle = FormalGateBundle(
        workspace=workspace,
        run_root=run_root,
        run_path=run_path,
        revision=revision,
        design_path=design_path,
        test_cases_path=test_cases_path,
        verification_path=verification_path,
        manual_evidence_path=manual_path,
        matrix_source_path=matrix_source_path,
        exclusion_review_source_path=exclusion_path,
        se_review_source_path=se_path,
        release_authorization_source_path=workspace / RELEASE_SOURCE_PATH,
        acceptance_event_path=workspace / "events" / "acceptance-gate-event.yaml",
    )
    bundle.build_acceptance_event()
    return bundle
