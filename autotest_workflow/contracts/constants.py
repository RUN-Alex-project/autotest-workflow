"""Stable contract enums and command exit codes."""

from __future__ import annotations

from typing import Final

EXIT_SUCCESS: Final = 0
EXIT_INTERNAL_ERROR: Final = 1
EXIT_CONTRACT_ERROR: Final = 2
EXIT_INPUT_BLOCKER: Final = 3
EXIT_EVIDENCE_INSUFFICIENT: Final = 4
EXIT_SECURITY_VIOLATION: Final = 5
EXIT_EXTERNAL_ACTION_REQUIRED: Final = 6
EXIT_VERIFICATION_NOT_PASSED: Final = 7

EXIT_NAMES: Final = {
    EXIT_SUCCESS: "success",
    EXIT_INTERNAL_ERROR: "internal_error",
    EXIT_CONTRACT_ERROR: "contract_error",
    EXIT_INPUT_BLOCKER: "input_blocker",
    EXIT_EVIDENCE_INSUFFICIENT: "evidence_insufficient",
    EXIT_SECURITY_VIOLATION: "security_violation",
    EXIT_EXTERNAL_ACTION_REQUIRED: "external_action_required",
    EXIT_VERIFICATION_NOT_PASSED: "verification_not_passed",
}

ERROR_TYPES: Final = (
    "input_blocker",
    "contract_error",
    "capability_gap",
    "implementation_error",
    "verification_error",
    "execution_failure",
    "review_rejected",
    "external_action_required",
    "security_violation",
)

CONTEXT_FIELDS: Final = (
    "document_status",
    "validation_mode",
    "acceptance_eligible",
    "release_gate_eligible",
    "assumptions",
    "open_items",
)

KIND_SCHEMAS: Final = {
    "strategy": "strategy-interface-1.1.schema.json",
    "solution": "solution-interface-1.1.schema.json",
    "design": "design-interface-1.0.schema.json",
    "implementation": "implementation-interface-1.0.schema.json",
    "verification": "verification-report-1.0.schema.json",
    "workflow": "workflow-run-1.0.schema.json",
    "workflow-event": "workflow-event-1.0.schema.json",
    "intake": "workflow-intake-1.0.schema.json",
    "probe": "repository-probe-1.0.schema.json",
    "routes": "route-decision-1.0.schema.json",
    "adapter": "adapter-result-1.0.schema.json",
    "contract-vector": "contract-vector-1.0.schema.json",
    "repair": "repair-manifest-1.0.schema.json",
    "authorization": "authorization-1.0.schema.json",
    "acceptance-matrix": "acceptance-matrix-1.0.schema.json",
    "review-evidence": "review-evidence-1.0.schema.json",
}

SCHEMA_KIND_NAMES: Final = {
    "strategy_interface": "strategy",
    "solution_interface": "solution",
    "design_interface": "design",
    "implementation_interface": "implementation",
    "verification_report": "verification",
    "workflow_run": "workflow",
    "workflow_event": "workflow-event",
    "workflow_intake": "intake",
    "repository_probe": "probe",
    "route_decision": "routes",
    "adapter_result": "adapter",
    "contract_vector": "contract-vector",
    "repair_manifest": "repair",
    "authorization": "authorization",
    "acceptance_matrix": "acceptance-matrix",
    "review_evidence": "review-evidence",
}

VALID_TRANSITIONS: Final = {
    "pending": {
        "in_progress",
        "blocked",
        "skipped",
    },
    "in_progress": {
        "ready_for_review",
        "blocked",
        "failed",
        "skipped",
    },
    "ready_for_review": {
        "approved",
        "blocked",
        "failed",
    },
    "blocked": {
        "pending",
        "in_progress",
        "skipped",
        "failed",
    },
    "approved": {
        "completed",
    },
    "failed": {
        "pending",
        "in_progress",
        "blocked",
    },
    "completed": {
        "pending",
    },
    "skipped": {
        "pending",
    },
}

WORKFLOW_STAGES: Final = (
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
