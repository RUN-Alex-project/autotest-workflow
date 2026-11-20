"""Typed adapter boundary from detailed design section 8.3.

This module intentionally defines contracts only. Concrete adapters remain
owned by their implementation phases and must not be represented by empty
objects here.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, TypedDict, TypeAlias


JsonObject: TypeAlias = Mapping[str, Any]


class AdapterMatch(TypedDict):
    schema_version: str
    adapter_id: str
    matched: bool
    confidence: float
    reason_codes: list[str]
    evidence_refs: list[str]
    required_probe_sections: list[str]


class CapabilityEvidenceRef(TypedDict, total=False):
    evidence_id: str
    relative_path: str | None
    sha256: str


class AdapterCapability(TypedDict, total=False):
    adapter_id: str
    adapter_version: str
    support_status: str
    implementation_evidence: list[Any]
    golden_samples: list[Any]
    execution_entries: list[Any]
    runtime_evidence: list[Any]
    device_evidence: list[Any]
    missing: list[str]
    conflicting: list[str]
    evidence_refs: list[CapabilityEvidenceRef]


class RequiredInput(TypedDict):
    code: str
    field: str
    message: str
    blocking: bool


class ImplementationRules(TypedDict):
    schema_version: str
    adapter_id: str
    target_roots: list[str]
    allowed_extensions: list[str]
    template_ids: list[str]
    fixture_ids: list[str]
    config_files: list[str]
    required_capabilities: list[str]
    golden_sample_patterns: list[str]
    forbidden_actions: list[str]
    max_files_per_case: int


class VerificationStep(TypedDict):
    step_id: str
    level: str
    argv: list[str]
    cwd: str
    timeout_seconds: int
    preconditions: list[str]
    artifacts: list[str]
    env: dict[str, str]
    on_missing: str


class AdapterCommand(TypedDict, total=False):
    argv: list[str]
    cwd: str
    timeout_seconds: int


class AdapterResultRequired(TypedDict):
    """Required fields from adapter-result-1.0.schema.json."""

    schema_version: str
    result_id: str
    case_id: str
    contract_id: str
    vector_id: str
    side: str
    level: str
    attempt: int
    verdict: str
    failure_class: str | None
    reason_code: str | None
    command: AdapterCommand
    exit_code: int | None
    started_at: str | None
    finished_at: str | None
    evidence_paths: list[str]
    source_revision: str
    environment_fingerprint: str
    expected: str
    observed: str


class AdapterResult(AdapterResultRequired, total=False):
    """Schema fields plus design-level adapter result metadata."""

    adapter_id: str
    route_kind: str
    cwd: str
    stdout_path: str | None
    stderr_path: str | None
    xml_path: str | None
    attachments: list[Any]
    device_id_masked: str | None
    retry_count: int
    evidence_refs: list[str]


class Adapter(Protocol):
    """Stateless object contract for one registered adapter."""

    def match(
        self,
        case: JsonObject,
        repository: JsonObject,
    ) -> AdapterMatch:
        ...

    def probe(self, repository: JsonObject) -> AdapterCapability:
        ...

    def required_inputs(self, case: JsonObject) -> list[RequiredInput]:
        ...

    def implementation_rules(self) -> ImplementationRules:
        ...

    def verification_plan(self, case: JsonObject) -> list[VerificationStep]:
        ...

    def normalize_result(self, raw: JsonObject) -> AdapterResult:
        ...


AdapterProtocol = Adapter


__all__ = [
    "Adapter",
    "AdapterCapability",
    "AdapterCommand",
    "AdapterMatch",
    "AdapterProtocol",
    "AdapterResult",
    "AdapterResultRequired",
    "CapabilityEvidenceRef",
    "ImplementationRules",
    "JsonObject",
    "RequiredInput",
    "VerificationStep",
]
