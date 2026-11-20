from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import unicodedata
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import pytest
import yaml


VALIDATE = "validate_handoff.py"
NORMALIZE = "normalize_solution.py"


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: bytes
    stderr: bytes


@pytest.fixture
def production_root(request: pytest.FixtureRequest, project_root: Path) -> Path:
    configured = request.config.getoption("--production-root")
    return Path(configured).resolve() if configured else project_root


def _run_process(
    production_root: Path,
    script: str,
    args: Sequence[object],
    *,
    cwd: Path,
    bootstrap: bool = False,
) -> ProcessResult:
    script_path = production_root / "scripts" / script
    if not script_path.is_file():
        return ProcessResult(
            1,
            b"",
            f"RED: production CLI is missing: {script_path}".encode(),
        )
    env = os.environ.copy()
    if bootstrap:
        env.pop("PYTHONPATH", None)
    else:
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = (
            str(production_root)
            if not existing
            else str(production_root) + os.pathsep + existing
        )
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-B", str(script_path), *(str(arg) for arg in args)],
        cwd=cwd,
        env=env,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return ProcessResult(completed.returncode, completed.stdout, completed.stderr)


def _run_python(
    production_root: Path,
    source: str,
    *,
    cwd: Path,
) -> ProcessResult:
    if not (production_root / "autotest_workflow" / "__init__.py").is_file():
        return ProcessResult(
            1,
            b"",
            b"ModuleNotFoundError: No module named 'autotest_workflow'",
        )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(production_root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-B", "-c", source],
        cwd=cwd,
        env=env,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return ProcessResult(completed.returncode, completed.stdout, completed.stderr)


def _load(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _write(path: Path, document: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".json":
        path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    else:
        path.write_text(
            yaml.safe_dump(
                dict(document),
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding="utf-8",
            newline="\n",
        )
    return path


def _validate(
    production_root: Path,
    kind: str,
    source: Path,
    *,
    cwd: Path,
    run: Path | None = None,
    allow_draft: bool = False,
) -> ProcessResult:
    return _run_process(
        production_root,
        VALIDATE,
        [
            "--kind",
            kind,
            "--input",
            source,
            *(["--run", run] if run else []),
            *(["--allow-draft"] if allow_draft else []),
        ],
        cwd=cwd,
    )


def _normalize(
    production_root: Path,
    source: Path,
    output: Path,
    *,
    cwd: Path,
    allow_draft: bool = False,
) -> ProcessResult:
    return _run_process(
        production_root,
        NORMALIZE,
        [
            "--input",
            source,
            "--output",
            output,
            *(["--allow-draft"] if allow_draft else []),
        ],
        cwd=cwd,
    )


def _assert_outcomes(
    cases: Sequence[tuple[str, ProcessResult, int, str | None, str | None]],
) -> None:
    mismatches: list[str] = []
    for label, result, expected_code, error_type, needle in cases:
        try:
            payload = json.loads(result.stdout)
        except (json.JSONDecodeError, UnicodeDecodeError):
            payload = None
        if result.returncode != expected_code or payload is None:
            mismatches.append(
                f"{label}: expected exit {expected_code}, "
                f"got {result.returncode}; stdout={result.stdout!r}; "
                f"stderr={result.stderr!r}"
            )
            continue
        if expected_code == 0:
            if payload.get("status") != "ok":
                mismatches.append(f"{label}: expected ok, got {payload!r}")
            continue
        errors = payload.get("errors")
        if error_type is not None and (
            not isinstance(errors, list)
            or {item.get("type") for item in errors} != {error_type}
        ):
            mismatches.append(f"{label}: expected {error_type}, got {payload!r}")
        if needle is not None and needle not in json.dumps(payload, sort_keys=True):
            mismatches.append(f"{label}: missing {needle!r} in {payload!r}")
    assert not mismatches, "\n".join(mismatches)


def _case(
    label: str,
    result: ProcessResult,
    code: int,
    error_type: str | None = None,
    needle: str | None = None,
) -> tuple[str, ProcessResult, int, str | None, str | None]:
    return label, result, code, error_type, needle


def _review_bundle(
    fixture_dir: Path,
    root: Path,
) -> tuple[Path, Path, Path, dict[str, Any], dict[str, Any], dict[str, Any]]:
    run = _load(fixture_dir / "valid-workflow-run.yaml")
    first = _load(fixture_dir / "valid-review-evidence.yaml")
    second = _load(fixture_dir / "valid-review-evidence-second.yaml")
    acceptance = (fixture_dir / "valid-acceptance-matrix.json").read_bytes()
    artifact = next(
        item
        for item in run["artifacts"]
        if item["artifact_id"] == "ART-ACCEPTANCE-MATRIX"
    )
    source_path = root / artifact["source_path"]
    active_path = root / artifact["path"]
    source_path.parent.mkdir(parents=True, exist_ok=True)
    active_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_bytes(acceptance)
    active_path.write_bytes(acceptance)
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    active_hash = hashlib.sha256(active_path.read_bytes()).hexdigest()
    artifact["source_sha256"] = source_hash
    artifact["sha256"] = active_hash
    for review in (first, second):
        review["reviewed_artifacts"][0]["sha256"] = active_hash
    run_path = _write(root / "workflow-run.yaml", run)
    first_path = _write(
        root / "docs" / "reviews" / f"se-review-evidence-{first['review_id']}.json",
        first,
    )
    second_path = _write(
        root / "docs" / "reviews" / f"se-review-evidence-{second['review_id']}.json",
        second,
    )
    return run_path, first_path, second_path, run, first, second


def test_c01_public_scripts_bootstrap_without_pythonpath(
    production_root: Path,
    tmp_path: Path,
) -> None:
    outside = tmp_path / "outside-repository"
    outside.mkdir()
    for script in (VALIDATE, NORMALIZE):
        result = _run_process(
            production_root,
            script,
            ["--help"],
            cwd=outside,
            bootstrap=True,
        )
        assert result.returncode == 0, (
            f"{script}: exit {result.returncode}; "
            f"stderr={result.stderr.decode(errors='replace')}"
        )
        assert b"usage:" in result.stdout, (
            f"{script}: {result.stdout.decode(errors='replace')}"
        )
        assert result.stderr == b"", f"{script}: {result.stderr!r}"


def test_c02_workflow_event_and_gate_evidence_are_closed(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    base = _load(fixture_dir / "valid-workflow-event.yaml")
    mutations: list[tuple[str, Callable[[dict[str, Any]], None], int, str, str]] = [
        (
            "empty artifact",
            lambda doc: doc.update(artifacts=[{}]),
            2,
            "contract_error",
            "artifacts",
        ),
        (
            "artifact escape",
            lambda doc: doc.update(artifacts=[{"path": "../escape.yaml", "sha256": "0" * 64}]),
            5,
            "security_violation",
            "escape.yaml",
        ),
        (
            "open review object",
            lambda doc: doc.update(review={"anything": True}),
            2,
            "contract_error",
            "review",
        ),
        (
            "ordinary event self grants eligibility",
            lambda doc: doc.update(
                eligibility_request={
                    "acceptance_eligible": True,
                    "release_gate_eligible": False,
                }
            ),
            3,
            "input_blocker",
            "acceptance_eligible",
        ),
        (
            "ready_for_review to completed transition",
            lambda doc: doc["transition"].update(
                {"from": "ready_for_review", "to": "completed"}
            ),
            3,
            "input_blocker",
            "transition",
        ),
        (
            "unregistered artifact_recorded event type",
            lambda doc: doc.update(event_type="artifact_recorded"),
            2,
            "contract_error",
            "event_type",
        ),
        (
            "unregistered review_recorded event type",
            lambda doc: doc.update(event_type="review_recorded"),
            2,
            "contract_error",
            "event_type",
        ),
    ]
    cases = [
        _case(
            "valid stage transition",
            _validate(
                production_root,
                "workflow-event",
                _write(tmp_path / "valid-event.yaml", base),
                cwd=tmp_path,
            ),
            0,
        )
    ]
    for index, (label, mutate, code, error_type, needle) in enumerate(mutations):
        document = deepcopy(base)
        mutate(document)
        source = _write(tmp_path / f"event-{index}.yaml", document)
        cases.append(
            _case(
                label,
                _validate(production_root, "workflow-event", source, cwd=tmp_path),
                code,
                error_type,
                needle,
            )
        )
    for event_type, evidence, needle in (
        ("release_gate", None, "gate_evidence"),
        ("acceptance_gate", {"x": 1}, "gate_evidence"),
    ):
        document = deepcopy(base)
        document.update(
            stage="DELIVERY",
            event_type=event_type,
            gate_evidence=evidence,
            transition={
                "from": "in_progress",
                "to": "approved",
                "actor": "SE",
                "message": "gate decision",
                "input_hashes": [],
            },
        )
        source = _write(tmp_path / f"{event_type}.yaml", document)
        cases.append(
            _case(
                event_type,
                _validate(production_root, "workflow-event", source, cwd=tmp_path),
                2,
                "contract_error",
                needle,
            )
        )
    document = deepcopy(base)
    document.update(
        stage="TEST_REVIEW",
        event_type="acceptance_gate",
        gate_evidence={
            "acceptance_matrix_artifact_id": "ART-ACCEPTANCE-MATRIX",
            "verification_report_artifact_id": "ART-VERIFICATION-REPORT",
            "test_review_id": "TEST-REVIEW-001",
            "se_review_evidence_artifact_id": "ART-SE-REVIEW-EVIDENCE",
            "open_blockers": ["BLOCK-1"],
        },
        transition={
            "from": "ready_for_review",
            "to": "approved",
            "actor": "SE",
            "message": "acceptance gate evaluation",
            "input_hashes": [],
        },
        eligibility_request={
            "acceptance_eligible": True,
            "release_gate_eligible": False,
        },
    )
    cases.append(
        _case(
            "complete gate evidence with open blocker",
            _validate(
                production_root,
                "workflow-event",
                _write(tmp_path / "open-blocker-gate.yaml", document),
                cwd=tmp_path,
            ),
            3,
            "input_blocker",
            "open_blockers",
        )
    )
    _assert_outcomes(cases)


def test_c03_acceptance_matrix_requires_complete_evidence(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    base = _load(fixture_dir / "valid-acceptance-matrix.json")
    run_path = _write(
        tmp_path / "workflow-run.yaml",
        _load(fixture_dir / "valid-workflow-run.yaml"),
    )
    mutations: list[tuple[str, Callable[[dict[str, Any]], None], str]] = [
        (
            "empty acceptance domain",
            lambda doc: doc.update(
                case_scopes=[],
                items=[],
                manual_acceptance_items=[],
                uncovered_acceptance_items=[],
                open_blockers=[],
            ),
            "case_scopes",
        ),
        (
            "duplicate case scope",
            lambda doc: doc["case_scopes"].__setitem__(1, deepcopy(doc["case_scopes"][0])),
            "case_id",
        ),
        (
            "manual mode for automatable case",
            lambda doc: doc["case_scopes"][0].update(acceptance_mode="manual"),
            "acceptance_mode",
        ),
        (
            "wrong design hash",
            lambda doc: doc.update(source_design_sha256="0" * 64),
            "source_design_sha256",
        ),
        (
            "wrong test source hash",
            lambda doc: doc.update(source_test_cases_sha256="0" * 64),
            "source_test_cases_sha256",
        ),
        (
            "unknown requirement",
            lambda doc: doc["case_scopes"][0].update(requirement_refs=["SR-UNKNOWN"]),
            "requirement",
        ),
        (
            "unknown evidence",
            lambda doc: doc["case_scopes"][0].update(evidence_ids=["VR-UNKNOWN"]),
            "evidence",
        ),
        (
            "manual evidence missing",
            lambda doc: doc.update(
                manual_acceptance_items=[{
                    "case_id": "TC-CONTRACT-001",
                    "evidence_ids": [],
                }]
            ),
            "evidence",
        ),
        (
            "uncovered without exclusion review",
            lambda doc: doc.update(
                uncovered_acceptance_items=[{"case_id": "TC-CONTRACT-001"}],
                open_blockers=[],
            ),
            "exclusion",
        ),
    ]
    cases = []
    for index, (label, mutate, needle) in enumerate(mutations):
        document = deepcopy(base)
        mutate(document)
        source = _write(tmp_path / f"acceptance-{index}.json", document)
        cases.append(
            _case(
                label,
                _validate(
                    production_root,
                    "acceptance-matrix",
                    source,
                    cwd=tmp_path,
                ),
                3,
                "input_blocker",
                needle,
            )
        )
    _assert_outcomes(cases)


def test_c04_review_evidence_requires_run_and_adjacent_chain(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    root = tmp_path / "review-run"
    run_path, first_path, second_path, run, first, second = _review_bundle(
        fixture_dir,
        root,
    )
    outside = tmp_path / "outside-cwd"
    outside.mkdir()
    isolated_review = _write(outside / "isolated-review.json", first)
    cases = [
        _case(
            "missing run context",
            _validate(
                production_root,
                "review-evidence",
                isolated_review,
                cwd=outside,
            ),
            3,
            "input_blocker",
            "run",
        ),
        _case(
            "explicit run is cwd independent",
            _validate(
                production_root,
                "review-evidence",
                first_path,
                cwd=outside,
            ),
            0,
        ),
        _case(
            "valid previous chain",
            _validate(
                production_root,
                "review-evidence",
                second_path,
                cwd=root,
            ),
            0,
        ),
    ]
    for label, review_id, mutate, needle in (
        ("unknown run", "unknown-run", lambda doc: doc.update(run_id="RUN-UNKNOWN"), "run_id"),
        (
            "unknown revision",
            "unknown-revision",
            lambda doc: doc.update(source_revision="deadbeef"),
            "source_revision",
        ),
        (
            "approved with blockers",
            "approved-blockers",
            lambda doc: doc.update(decision="approved", open_blockers=["BLOCK-1"]),
            "open_blockers",
        ),
    ):
        document = deepcopy(first)
        mutate(document)
        source = _write(root / "docs" / "reviews" / f"{review_id}.json", document)
        cases.append(
            _case(
                label,
                _validate(
                    production_root,
                    "review-evidence",
                    source,
                    cwd=root,
                ),
                3,
                "input_blocker",
                needle,
            )
        )
    third = deepcopy(second)
    third["review_id"] = "SE-REVIEW-CONTRACT-003"
    third["previous_review_id"] = first["review_id"]
    third_path = _write(
        root / "docs" / "reviews" / f"se-review-evidence-{third['review_id']}.json",
        third,
    )
    cases.append(
        _case(
            "non adjacent previous chain",
            _validate(
                production_root,
                "review-evidence",
                third_path,
                cwd=root,
            ),
            3,
            "input_blocker",
            "previous_review_id",
        )
    )
    null_root = tmp_path / "review-null-run"
    _, _, second_with_null_path, _, _, second_with_null = _review_bundle(
        fixture_dir,
        null_root,
    )
    second_with_null["previous_review_id"] = None
    _write(second_with_null_path, second_with_null)
    cases.append(
        _case(
            "non-first review with null previous",
            _validate(
                production_root,
                "review-evidence",
                second_with_null_path,
                cwd=null_root,
            ),
            3,
            "input_blocker",
            "previous_review_id",
        )
    )
    _assert_outcomes(cases)


def _design_bundle(fixture_dir: Path, root: Path) -> tuple[Path, Path, dict[str, Any]]:
    root.mkdir(parents=True, exist_ok=True)
    design = _load(fixture_dir / "valid-design.yaml")
    source = root / "test_cases.yaml"
    source.write_bytes((fixture_dir / "test_cases.yaml").read_bytes())
    design_path = _write(root / "design.yaml", design)
    return design_path, source, design


def _refresh_design_artifact(design: dict[str, Any], source: Path) -> None:
    normalized = source.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    source_hash = hashlib.sha256(normalized).hexdigest()
    semantic_hash = hashlib.sha256(
        json.dumps(
            _load(source),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    design["artifacts"][0].update(
        sha256=source_hash,
        source_test_cases_sha256=source_hash,
        source_test_cases_semantic_sha256=semantic_hash,
    )


def test_i01_context_invariants_and_nested_draft_are_enforced(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    cases = []
    for label, status, mode, allow_draft in (
        ("final with draft mode", "final", "draft", False),
        ("draft with formal mode", "draft", "formal", True),
    ):
        root = tmp_path / label.replace(" ", "-")
        design_path, _, design = _design_bundle(fixture_dir, root)
        design["document_status"] = status
        design["validation_mode"] = mode
        if status == "draft":
            design["acceptance_eligible"] = False
            design["release_gate_eligible"] = False
        _write(design_path, design)
        cases.append(
            _case(
                label,
                _validate(
                    production_root,
                    "design",
                    design_path,
                    cwd=root,
                    allow_draft=allow_draft,
                ),
                3,
                "input_blocker",
                "validation_mode",
            )
        )
    repair_root = tmp_path / "nested-draft-repair"
    repair = _load(fixture_dir / "valid-repair-manifest.yaml")
    repair_path = _write(repair_root / "repair.yaml", repair)
    draft_run = _load(fixture_dir / "valid-workflow-run.yaml")
    draft_run.update(
        document_status="draft",
        validation_mode="draft",
        acceptance_eligible=False,
        release_gate_eligible=False,
    )
    draft_run["summary"].update(
        validation_mode="draft",
        acceptance_eligible=False,
        release_gate_eligible=False,
    )
    draft_run_path = _write(repair_root / "workflow-run.yaml", draft_run)
    cases.append(
        _case(
            "nested draft repair without allow-draft",
            _validate(
                production_root,
                "repair",
                repair_path,
                cwd=repair_root,
                run=draft_run_path,
            ),
            3,
            "input_blocker",
            "document_status",
        )
    )
    _assert_outcomes(cases)


def test_i02_only_approved_workflow_transitions_are_allowed(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    base = _load(fixture_dir / "valid-workflow-run.yaml")
    cases = []
    for label, from_status, to_status, expected_code, error_type in (
        ("in_progress to completed", "in_progress", "completed", 3, "input_blocker"),
        ("approved to failed", "approved", "failed", 3, "input_blocker"),
        ("completed to pending invalidation", "completed", "pending", 0, None),
    ):
        document = deepcopy(base)
        stage = document["stages"][0]
        stage["history"] = [{
            "at": "2026-11-18T00:01:00Z",
            "actor": "TEST-AGENT",
            "from": from_status,
            "to": to_status,
            "input_hash": "c" * 64,
            "output_hash": None,
            "message": "invalidation: source changed" if to_status == "pending" else label,
        }]
        stage["status"] = to_status
        if to_status == "pending":
            document["summary"]["stage_counts"].update(pending=12, in_progress=0)
        source = _write(tmp_path / f"transition-{from_status}-{to_status}.yaml", document)
        cases.append(
            _case(
                label,
                _validate(production_root, "workflow", source, cwd=tmp_path),
                expected_code,
                error_type,
                "transition" if expected_code else None,
            )
        )

    def transition(
        at: str,
        from_status: str,
        to_status: str,
    ) -> dict[str, Any]:
        return {
            "at": at,
            "actor": "TEST-AGENT",
            "from": from_status,
            "to": to_status,
            "input_hash": "c" * 64,
            "output_hash": "d" * 64,
            "message": f"{from_status} to {to_status}",
        }

    for label, history, needle in (
        (
            "two legal single steps but non adjacent",
            [
                transition("2026-11-18T00:01:00Z", "pending", "in_progress"),
                transition(
                    "2026-11-18T00:02:00Z",
                    "ready_for_review",
                    "approved",
                ),
            ],
            "history",
        ),
        (
            "history tail disagrees with stage status",
            [
                transition("2026-11-18T00:01:00Z", "pending", "in_progress"),
                transition(
                    "2026-11-18T00:02:00Z",
                    "in_progress",
                    "ready_for_review",
                ),
            ],
            "status",
        ),
    ):
        document = deepcopy(base)
        stage = document["stages"][0]
        stage["history"] = history
        stage["status"] = "approved"
        document["summary"]["stage_counts"].update(
            pending=11,
            in_progress=0,
            approved=1,
        )
        source = _write(
            tmp_path / f"transition-{label.replace(' ', '-')}.yaml",
            document,
        )
        cases.append(
            _case(
                label,
                _validate(production_root, "workflow", source, cwd=tmp_path),
                3,
                "input_blocker",
                needle,
            )
        )
    _assert_outcomes(cases)


def test_i03_explicit_routing_fields_win_without_false_conflicts(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    source_document = _load(fixture_dir / "legacy-solution-1.0.yaml")
    explicit = {
        "test_surface": "cli",
        "execution_target": "device",
        "runtime": "embedded_linux",
        "runner": "real-runner",
        "support_status": "ready",
        "resolution_source": "declared",
        "requires_probe": False,
    }
    for candidate in source_document["solution_interface"]["case_candidates"]:
        candidate["routing"] = {
            **explicit,
            "framework_hint": candidate["automation_route"],
        }
    source = _write(tmp_path / "explicit-routing.yaml", source_document)
    output = tmp_path / "explicit-routing-output.yaml"
    result = _normalize(production_root, source, output, cwd=tmp_path)
    _assert_outcomes([_case("explicit routing", result, 0)])
    normalized = _load(output)["solution_interface"]
    for candidate in normalized["case_candidates"]:
        for field, expected in explicit.items():
            assert candidate["routing"][field] == expected, (candidate["id"], field)

    unsupported = _load(fixture_dir / "legacy-solution-1.0.yaml")
    for candidate in unsupported["solution_interface"]["case_candidates"]:
        candidate["automation_route"] = "unsupported"
        candidate["routing"] = {**explicit, "framework_hint": None}
    unsupported_source = _write(tmp_path / "unsupported-null.yaml", unsupported)
    unsupported_output = tmp_path / "unsupported-null-output.yaml"
    unsupported_result = _normalize(
        production_root,
        unsupported_source,
        unsupported_output,
        cwd=tmp_path,
    )
    _assert_outcomes([_case("unsupported null hint", unsupported_result, 0)])
    normalized_unsupported = _load(unsupported_output)["solution_interface"]
    assert normalized_unsupported.get("conflicts") == []
    for candidate in normalized_unsupported["case_candidates"]:
        assert candidate["routing"]["framework_hint"] is None


def test_i04_invalid_legacy_solution_cannot_be_upgraded(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    document = _load(fixture_dir / "legacy-solution-1.0.yaml")
    for candidate in document["solution_interface"]["case_candidates"]:
        candidate.pop("automation_route")
    source = _write(tmp_path / "invalid-legacy.yaml", document)
    output = tmp_path / "invalid-legacy-output.yaml"
    result = _normalize(production_root, source, output, cwd=tmp_path)
    _assert_outcomes([
        _case("missing automation_route", result, 2, "contract_error", "automation_route")
    ])
    assert not output.exists()


def test_i05_design_traceability_and_blockers_are_closed(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    mutations: list[tuple[str, Callable[[dict[str, Any]], None], str, bool]] = [
        (
            "empty requirement id",
            lambda doc: doc["test_cases"][0].update(requirement_ids=[""]),
            "requirement_ids",
            True,
        ),
        (
            "duplicate requirement id",
            lambda doc: doc["test_cases"][0].update(
                requirement_ids=["SR-CONTRACT-001", "SR-CONTRACT-001"]
            ),
            "requirement_ids",
            True,
        ),
        (
            "blocked without blocker",
            lambda doc: doc["test_cases"][0].update(
                automation_status="blocked",
                automation_blockers=[],
            ),
            "automation_blockers",
            True,
        ),
        (
            "manual without blocker",
            lambda doc: doc["test_cases"][0].update(
                automation_status="manual",
                automation_blockers=[],
            ),
            "automation_blockers",
            True,
        ),
        (
            "traceability set mismatch",
            lambda doc: doc["requirement_traceability"].pop(),
            "requirement",
            False,
        ),
        (
            "coverage unknown case",
            lambda doc: doc["coverage_matrix"][0].update(case_ids=["TC-UNKNOWN"]),
            "TC-UNKNOWN",
            False,
        ),
        (
            "case set mismatch",
            lambda doc: doc["test_cases"].pop(),
            "case",
            True,
        ),
    ]
    cases = []
    for label, mutate, needle, sync_source in mutations:
        root = tmp_path / label.replace(" ", "-")
        design_path, source_path, design = _design_bundle(fixture_dir, root)
        mutate(design)
        if sync_source:
            source_document = _load(source_path)
            mutate(source_document)
            _write(source_path, source_document)
            _refresh_design_artifact(design, source_path)
        _write(design_path, design)
        cases.append(
            _case(
                label,
                _validate(production_root, "design", design_path, cwd=root),
                3,
                "input_blocker",
                needle,
            )
        )
    _assert_outcomes(cases)


def _semantic_value(value: Any, field: str | None = None) -> Any:
    if isinstance(value, str):
        return unicodedata.normalize(
            "NFC",
            value.replace("\r\n", "\n").replace("\r", "\n"),
        ).rstrip()
    if isinstance(value, list):
        items = [_semantic_value(item) for item in value]
        if field in {"requirement_ids", "dimensions"}:
            return sorted(items, key=lambda item: str(item).casefold())
        return items
    if isinstance(value, dict):
        return {
            key: _semantic_value(child, key)
            for key, child in value.items()
            if child is not None
        }
    return value


def _semantic_hash(document: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            _semantic_value(document),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def test_i06_semantic_snapshot_and_artifact_provenance_are_exact(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    positive_mutations: list[
        tuple[str, Callable[[dict[str, Any], dict[str, Any]], None], bool]
    ] = [
        (
            "set ordering",
            lambda design, source: (
                design["test_cases"][0].update(dimensions=["normal", "state"]),
                source["test_cases"][0].update(dimensions=["state", "normal"]),
            ),
            False,
        ),
        (
            "unicode and trailing whitespace",
            lambda design, source: (
                design["test_cases"][0]["test_data"].update(fixture_role="pilot-\u00e9"),
                source["test_cases"][0]["test_data"].update(fixture_role="pilot-e\u0301   "),
            ),
            False,
        ),
        (
            "null missing equivalence",
            lambda design, source: source["test_cases"][0].pop(
                "traceability_exclusion_reason"
            ),
            False,
        ),
        (
            "crlf source",
            lambda design, source: None,
            True,
        ),
    ]
    positive_cases = []
    for label, mutate, crlf in positive_mutations:
        root = tmp_path / label.replace(" ", "-")
        design_path, source_path, design = _design_bundle(fixture_dir, root)
        source_document = _load(source_path)
        mutate(design, source_document)
        _write(source_path, source_document)
        if crlf:
            source_path.write_bytes(source_path.read_bytes().replace(b"\n", b"\r\n"))
        _refresh_design_artifact(design, source_path)
        design["artifacts"][0]["source_test_cases_semantic_sha256"] = (
            _semantic_hash(source_document)
        )
        _write(design_path, design)
        positive_cases.append(
            _case(
                label,
                _validate(production_root, "design", design_path, cwd=root),
                0,
            )
        )
    negative_cases = []
    for label, code, error_type, mutate_source, mutate_design, needle in (
        (
            "source schema missing",
            2,
            "contract_error",
            lambda source: source.pop("schema_version"),
            lambda design: None,
            "schema_version",
        ),
        (
            "source context mismatch",
            3,
            "input_blocker",
            lambda source: source.update(validation_mode="draft"),
            lambda design: None,
            "validation_mode",
        ),
        (
            "semantic hash mismatch",
            2,
            "contract_error",
            lambda source: None,
            lambda design: design["artifacts"][0].update(
                source_test_cases_semantic_sha256="0" * 64
            ),
            "semantic",
        ),
        (
            "artifact hash mismatch",
            2,
            "contract_error",
            lambda source: None,
            lambda design: design["artifacts"][0].update(sha256="0" * 64),
            "sha256",
        ),
        (
            "artifact context mismatch",
            3,
            "input_blocker",
            lambda source: None,
            lambda design: design["artifacts"][0].update(document_status="draft"),
            "document_status",
        ),
    ):
        root = tmp_path / label.replace(" ", "-")
        design_path, source_path, design = _design_bundle(fixture_dir, root)
        source_document = _load(source_path)
        mutate_source(source_document)
        mutate_design(design)
        _write(source_path, source_document)
        if "hash mismatch" not in label:
            _refresh_design_artifact(design, source_path)
        else:
            source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
            design["artifacts"][0]["source_test_cases_sha256"] = source_hash
        _write(design_path, design)
        negative_cases.append(
            _case(
                label,
                _validate(production_root, "design", design_path, cwd=root),
                code,
                error_type,
                needle,
            )
        )
    _assert_outcomes([*positive_cases, *negative_cases])


def test_i07_implementation_references_are_closed(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    base = _load(fixture_dir / "valid-implementation.yaml")
    mutations = [
        ("unknown case", lambda doc: doc["cases"][0].update(case_id="TC-UNKNOWN"), "case_id"),
        ("empty results", lambda doc: doc["cases"][0].update(verification_results=[]), "verification_results"),
        (
            "wrong route hash",
            lambda doc: doc["cases"][0]["route"].update(source_decision_sha256="0" * 64),
            "source_decision_sha256",
        ),
        (
            "unknown result reference",
            lambda doc: doc["cases"][0].update(verification_results=["VR-UNKNOWN"]),
            "verification_results",
        ),
    ]
    cases = []
    for index, (label, mutate, needle) in enumerate(mutations):
        document = deepcopy(base)
        mutate(document)
        source = _write(tmp_path / f"implementation-{index}.yaml", document)
        cases.append(
            _case(
                label,
                _validate(production_root, "implementation", source, cwd=tmp_path),
                3,
                "input_blocker",
                needle,
            )
        )
    _assert_outcomes(cases)


def test_i08_repair_requires_run_error_retry_and_evidence_closure(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    base = _load(fixture_dir / "valid-repair-manifest.yaml")
    error_id = base["repairs"][0]["error_id"]
    run = _load(fixture_dir / "valid-workflow-run.yaml")
    run["errors"] = [{
        "error_id": error_id,
        "disposition": "open",
        "retry_count": 0,
        "max_retries": 2,
    }]
    run_path = _write(tmp_path / "workflow-run.yaml", run)
    mutations = [
        ("unknown error", lambda doc: doc["repairs"][0].update(error_id="ERR-UNKNOWN"), "error_id"),
        ("retry ceiling", lambda doc: doc["repairs"][0].update(max_retries=999), "max_retries"),
        ("retry out of range", lambda doc: doc["repairs"][0].update(retry_count=3), "retry_count"),
        (
            "resolved evidence escapes run",
            lambda doc: doc["repairs"][0].update(
                resolved=True,
                evidence_path="../outside.json",
                resolved_at="2026-11-18T01:00:00Z",
            ),
            "evidence_path",
        ),
        (
            "duplicate active binding",
            lambda doc: doc["repairs"].append(deepcopy(doc["repairs"][0])),
            "error_id",
        ),
    ]
    cases = []
    for index, (label, mutate, needle) in enumerate(mutations):
        document = deepcopy(base)
        mutate(document)
        source = _write(tmp_path / f"repair-{index}.yaml", document)
        cases.append(
            _case(
                label,
                _validate(
                    production_root,
                    "repair",
                    source,
                    cwd=tmp_path,
                    run=run_path,
                ),
                3,
                "input_blocker",
                needle,
            )
        )
    resolved_run = deepcopy(run)
    resolved_run["errors"][0]["disposition"] = "resolved"
    resolved_run_path = _write(tmp_path / "resolved-run.yaml", resolved_run)
    cases.append(
        _case(
            "already resolved run error",
            _validate(
                production_root,
                "repair",
                _write(tmp_path / "resolved-repair.yaml", base),
                cwd=tmp_path,
                run=resolved_run_path,
            ),
            3,
            "input_blocker",
            "resolved",
        )
    )
    _assert_outcomes(cases)


def test_i09_workflow_artifact_paths_cannot_escape(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    base = _load(fixture_dir / "valid-workflow-run.yaml")
    outside = tmp_path / "outside.yaml"
    outside.write_text("sentinel: true\n", encoding="utf-8")
    cases = []
    for label, artifact_path in (
        ("dotdot escape", "../outside.yaml"),
        ("absolute escape", str(outside.resolve())),
    ):
        document = deepcopy(base)
        document["artifacts"][0]["path"] = artifact_path
        source = _write(tmp_path / f"artifact-{label.replace(' ', '-')}.yaml", document)
        cases.append(
            _case(
                label,
                _validate(production_root, "workflow", source, cwd=tmp_path),
                5,
                "security_violation",
                "path",
            )
        )
    link_root = tmp_path / "symlink-run"
    link_root.mkdir()
    (link_root / "evidence").mkdir()
    (link_root / "evidence" / "escape").symlink_to(outside, target_is_directory=False)
    document = deepcopy(base)
    document["artifacts"][0]["path"] = "evidence/escape"
    source = _write(link_root / "workflow-run.yaml", document)
    cases.append(
        _case(
            "symlink escape",
            _validate(production_root, "workflow", source, cwd=link_root),
            5,
            "security_violation",
            "escape",
        )
    )
    _assert_outcomes(cases)


def test_i10_placeholder_schemas_and_approved_ranges_are_enforced(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    cases = []

    def add_document(
        label: str,
        kind: str,
        base_name: str,
        mutate: Callable[[dict[str, Any]], None],
        code: int = 2,
        needle: str | None = None,
    ) -> None:
        document = _load(fixture_dir / base_name)
        mutate(document)
        source = _write(tmp_path / f"{label.replace(' ', '-')}.yaml", document)
        cases.append(
            _case(
                label,
                _validate(production_root, kind, source, cwd=tmp_path),
                code,
                "contract_error" if code == 2 else None,
                needle,
            )
        )

    for label, mutate, needle in (
        ("strategy empty scope", lambda doc: doc["strategy_interface"].update(scope={}), "scope"),
        ("strategy empty target", lambda doc: doc["strategy_interface"].update(quality_targets=[{}]), "quality_targets"),
        ("strategy empty candidate", lambda doc: doc["strategy_interface"].update(framework_candidates=[{}]), "framework_candidates"),
        ("strategy empty gate", lambda doc: doc["strategy_interface"].update(quality_gates=[{}]), "quality_gates"),
    ):
        add_document(label, "strategy", "valid-strategy.yaml", mutate, needle=needle)
    for label, mutate, needle in (
        ("intake empty project", lambda doc: doc.update(project={}), "project"),
        ("intake empty requirement", lambda doc: doc.update(requirement_inputs=[{}]), "requirement_inputs"),
    ):
        add_document(label, "intake", "valid-intake.yaml", mutate, needle=needle)
    for label, mutate, needle in (
        ("verification open comparison", lambda doc: doc.update(comparisons=[{}]), "comparisons"),
        ("verification open summary", lambda doc: doc.update(summary={}), "summary"),
        ("verification attempt high", lambda doc: doc["results"][0].update(attempt=101), "attempt"),
        ("verification attempt zero", lambda doc: doc["results"][0].update(attempt=0), "attempt"),
    ):
        add_document(label, "verification", "valid-verification-report.yaml", mutate, needle=needle)
    add_document(
        "contract vector open side result",
        "contract-vector",
        "valid-contract-vector.yaml",
        lambda doc: doc["side_results"].update(js={}),
        needle="js",
    )
    add_document(
        "acceptance open manual item",
        "acceptance-matrix",
        "valid-acceptance-matrix.json",
        lambda doc: doc.update(manual_acceptance_items=[{}]),
        needle="manual_acceptance_items",
    )
    add_document(
        "acceptance open uncovered item",
        "acceptance-matrix",
        "valid-acceptance-matrix.json",
        lambda doc: doc.update(uncovered_acceptance_items=[{}]),
        needle="uncovered_acceptance_items",
    )
    add_document(
        "adapter attempt high",
        "adapter",
        "valid-adapter-result.json",
        lambda doc: doc.update(attempt=101),
        needle="attempt",
    )
    add_document(
        "adapter attempt zero",
        "adapter",
        "valid-adapter-result.json",
        lambda doc: doc.update(attempt=0),
        needle="attempt",
    )
    for kind, base_name, field in (
        ("verification", "valid-verification-report.yaml", "results"),
        ("adapter", "valid-adapter-result.json", None),
    ):
        add_document(
            f"{kind} single side is legal",
            kind,
            base_name,
            lambda doc, field=field: (
                doc[field][0].update(side="single")
                if field
                else doc.update(side="single")
            ),
            code=0,
        )
    add_document(
        "quarantined artifact is legal",
        "workflow",
        "valid-workflow-run.yaml",
        lambda doc: doc["artifacts"][0].update(status="quarantined"),
        code=0,
    )
    _assert_outcomes(cases)


def test_m01_authorization_and_artifact_ids_are_not_redacted(
    production_root: Path,
    tmp_path: Path,
) -> None:
    source = (
        "import json; "
        "from autotest_workflow.security.redaction import redact_data; "
        "print(json.dumps(redact_data({"
        "'authorization_id':'AUTH-001',"
        "'authorization_ref':'AUTH-REF-001',"
        "'release_authorization_artifact_id':'ART-1',"
        "'api_key':'secret-value'})))"
    )
    result = _run_python(production_root, source, cwd=tmp_path)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    payload = json.loads(result.stdout)
    assert payload == {
        "authorization_id": "AUTH-001",
        "authorization_ref": "AUTH-REF-001",
        "release_authorization_artifact_id": "ART-1",
        "api_key": "<redacted>",
    }


def test_m02_mixed_yaml_keys_return_stable_contract_error(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    document = _load(fixture_dir / "legacy-solution-1.0.yaml")
    document["solution_interface"]["x_extension"] = {"a": 1, 1: "other"}
    source = _write(tmp_path / "mixed-keys.yaml", document)
    result = _normalize(
        production_root,
        source,
        tmp_path / "mixed-keys-output.yaml",
        cwd=tmp_path,
    )
    _assert_outcomes([
        _case("mixed YAML keys", result, 2, "contract_error", "key")
    ])


def test_m03_internal_diagnostics_and_solution_case_count_are_usable(
    production_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    source = fixture_dir / "legacy-solution-1.0.yaml"
    validated = _validate(production_root, "solution", source, cwd=tmp_path)
    _assert_outcomes([_case("solution case count", validated, 0)])
    details = json.loads(validated.stdout)["details"]

    diagnostic_source = (
        "from autotest_workflow.cli.common import run_main; "
        "code=run_main(command='probe.py',argv=[],"
        "parse=lambda argv: None,"
        "action=lambda options, started: (_ for _ in ()).throw("
        "ValueError('driver failed'))); "
        "raise SystemExit(code)"
    )
    diagnostic = _run_python(production_root, diagnostic_source, cwd=tmp_path)
    evidence = diagnostic.stdout + diagnostic.stderr
    mismatches = []
    if diagnostic.returncode != 1:
        mismatches.append(f"unexpected diagnostic exit: {diagnostic.returncode}")
    if b"ValueError" not in evidence or b"driver failed" not in evidence:
        mismatches.append(f"internal diagnostic is not readable: {evidence!r}")
    if details["case_count"] != 2:
        mismatches.append(f"case_candidates count is {details['case_count']} != 2")
    assert not mismatches, "\n".join(mismatches)
