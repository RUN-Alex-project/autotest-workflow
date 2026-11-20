from __future__ import annotations

import copy
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pytest
import yaml


pytestmark = pytest.mark.integration

RUN_ID = "RUN-20261119T031500Z-resume-integration-7a1b2c3d"
ERROR_ID = "ERR-REPOSITORY_PROBE-global-7a1b2c3d"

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


@dataclass(frozen=True)
class ResumeFixture:
    workspace: Path
    run_root: Path
    run_path: Path
    source_paths: Mapping[str, Path]
    artifact_paths: Mapping[str, Path]


def _copy_file(source: Path, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return destination


def _artifact(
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
    source_test_cases_sha256: str,
    source_test_cases_semantic_sha256: str,
    document_status: str = "final",
    validation_mode: str = "formal",
) -> dict[str, Any]:
    return {
        "artifact_id": artifact_id,
        "type": artifact_type,
        "source_path": source_path,
        "source_sha256": source_sha256,
        "path": path,
        "sha256": sha256,
        "semantic_sha256": semantic_sha256,
        "source_stage": source_stage,
        "status": "active",
        "supersedes": None,
        "source_test_cases_path": source_test_cases_path,
        "source_test_cases_sha256": source_test_cases_sha256,
        "source_test_cases_semantic_sha256": (
            source_test_cases_semantic_sha256
        ),
        "document_status": document_status,
        "validation_mode": validation_mode,
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "assumptions": [],
        "open_items": [],
    }


def _transition(
    sequence: int,
    *,
    source: str,
    target: str,
    input_hash: str,
    output_hash: str | None,
    message: str,
) -> dict[str, Any]:
    return {
        "at": f"2026-11-19T03:{sequence:02d}:00Z",
        "actor": "TEST-AGENT-INTEGRATION",
        "from": source,
        "to": target,
        "input_hash": input_hash,
        "output_hash": output_hash,
        "message": message,
    }


def _completed_stage(
    name: str,
    sequence: int,
    input_hashes: Sequence[str],
    output_hashes: Sequence[str],
) -> dict[str, Any]:
    input_hash = input_hashes[0]
    output_hash = output_hashes[0]
    return {
        "name": name,
        "status": "completed",
        "attempt": 1,
        "actor": "TEST-AGENT-INTEGRATION",
        "started_at": f"2026-11-19T03:{sequence:02d}:00Z",
        "finished_at": f"2026-11-19T03:{sequence:02d}:00Z",
        "input_hashes": list(input_hashes),
        "output_hashes": list(output_hashes),
        "message": f"{name} completed",
        "history": [
            _transition(
                sequence,
                source="pending",
                target="in_progress",
                input_hash=input_hash,
                output_hash=None,
                message=f"Start {name}",
            ),
            _transition(
                sequence,
                source="in_progress",
                target="ready_for_review",
                input_hash=input_hash,
                output_hash=output_hash,
                message=f"Submit {name}",
            ),
            _transition(
                sequence,
                source="ready_for_review",
                target="approved",
                input_hash=input_hash,
                output_hash=output_hash,
                message=f"Approve {name}",
            ),
            _transition(
                sequence,
                source="approved",
                target="completed",
                input_hash=input_hash,
                output_hash=output_hash,
                message=f"Complete {name}",
            ),
        ],
    }


def _pending_stage(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "status": "pending",
        "attempt": 0,
        "actor": None,
        "started_at": None,
        "finished_at": None,
        "input_hashes": [],
        "output_hashes": [],
        "message": None,
        "history": [],
    }


def _failed_stage(
    name: str,
    sequence: int,
    input_hash: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "status": "failed",
        "attempt": 1,
        "actor": "TEST-AGENT-INTEGRATION",
        "started_at": f"2026-11-19T03:{sequence:02d}:00Z",
        "finished_at": f"2026-11-19T03:{sequence:02d}:00Z",
        "input_hashes": [input_hash],
        "output_hashes": [],
        "message": "Repository probe lost read access",
        "history": [
            _transition(
                sequence,
                source="pending",
                target="in_progress",
                input_hash=input_hash,
                output_hash=None,
                message=f"Start {name}",
            ),
            _transition(
                sequence,
                source="in_progress",
                target="failed",
                input_hash=input_hash,
                output_hash=None,
                message="Repository probe infrastructure failure",
            ),
        ],
    }


def _stage_counts(stages: Sequence[Mapping[str, Any]]) -> dict[str, int]:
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


def _refresh_summary(run: dict[str, Any]) -> None:
    stages = run["stages"]
    counts = _stage_counts(stages)
    run["summary"]["stage_counts"] = counts
    run["summary"]["validation_mode"] = run["validation_mode"]
    run["summary"]["acceptance_eligible"] = False
    run["summary"]["release_gate_eligible"] = False

    failed = [stage for stage in stages if stage["status"] == "failed"]
    active = [
        stage
        for stage in stages
        if stage["status"] in {"in_progress", "ready_for_review"}
    ]
    blocked = [stage for stage in stages if stage["status"] == "blocked"]
    incomplete = [
        stage
        for stage in stages
        if stage["status"] not in {"completed", "skipped"}
    ]

    if failed:
        run["status"] = "failed"
        run["summary"]["current_stage"] = failed[0]["name"]
    elif active:
        run["status"] = "in_progress"
        run["summary"]["current_stage"] = active[0]["name"]
    elif blocked:
        run["status"] = "blocked"
        run["summary"]["current_stage"] = blocked[0]["name"]
    elif incomplete:
        run["status"] = "in_progress"
        run["summary"]["current_stage"] = incomplete[0]["name"]
    else:
        run["status"] = "completed"
        run["summary"]["current_stage"] = None
    run["summary"]["resume_from"] = None


def _make_resume_fixture(
    *,
    tmp_path: Path,
    project_root: Path,
    contract_helpers: Any,
    complete_through: str = "CASE_DESIGN",
) -> ResumeFixture:
    workspace = tmp_path / "resume workspace"
    source_root = workspace / "sources"
    source_root.mkdir(parents=True)
    run_root = workspace / "runs" / RUN_ID
    artifact_root = run_root / "artifacts"
    artifact_root.mkdir(parents=True)

    fixture_root = project_root / "tests" / "fixtures" / "contracts"
    source_specs = {
        "intake": "valid-intake.yaml",
        "strategy": "valid-strategy.yaml",
        "solution": "valid-solution-1.1.yaml",
        "test_cases": "test_cases.yaml",
        "design": "valid-design.yaml",
    }
    source_paths = {
        name: _copy_file(fixture_root / filename, source_root / filename)
        for name, filename in source_specs.items()
    }

    source_documents = {
        name: contract_helpers.load_yaml(path)
        for name, path in source_paths.items()
    }
    source_hashes = {
        name: contract_helpers.sha256_file(path)
        for name, path in source_paths.items()
    }
    source_semantic_hashes = {
        name: contract_helpers.semantic_sha256(document)
        for name, document in source_documents.items()
    }

    artifact_specs = {
        "strategy": (
            "ART-STRATEGY-INTERFACE",
            "strategy_interface",
            "STRATEGY",
            "strategy_interface.yaml",
        ),
        "solution": (
            "ART-SOLUTION-INTERFACE",
            "solution_interface",
            "SOLUTION",
            "solution_interface.yaml",
        ),
        "test_cases": (
            "ART-TEST-CASES",
            "test_cases_yaml",
            "CASE_DESIGN",
            "test_cases.yaml",
        ),
        "design": (
            "ART-DESIGN-INTERFACE",
            "design_interface",
            "CASE_DESIGN",
            "design_interface.yaml",
        ),
    }
    artifact_paths: dict[str, Path] = {}
    artifacts: list[dict[str, Any]] = []
    for name, (artifact_id, artifact_type, source_stage, filename) in (
        artifact_specs.items()
    ):
        artifact_path = _copy_file(
            source_paths[name],
            artifact_root / filename,
        )
        artifact_paths[name] = artifact_path
        artifacts.append(
            _artifact(
                artifact_id=artifact_id,
                artifact_type=artifact_type,
                source_path=source_paths[name]
                .relative_to(workspace)
                .as_posix(),
                source_sha256=source_hashes[name],
                source_stage=source_stage,
                path=artifact_path.relative_to(run_root).as_posix(),
                sha256=source_hashes[name],
                semantic_sha256=source_semantic_hashes[name],
                source_test_cases_path=source_paths["test_cases"]
                .relative_to(workspace)
                .as_posix(),
                source_test_cases_sha256=source_hashes["test_cases"],
                source_test_cases_semantic_sha256=source_semantic_hashes[
                    "test_cases"
                ],
            )
        )

    run = copy.deepcopy(
        contract_helpers.load_yaml(
            fixture_root / "valid-workflow-run.yaml"
        )
    )
    run["run_id"] = RUN_ID
    run["project"]["name"] = "resume-integration"
    run["project"]["selected_repository"] = None
    run["source_control"]["revision"] = "0" * 40
    run["source_control"]["captured_at"] = "2026-11-19T03:00:00Z"
    run["source_control"]["dirty"] = False
    run["created_at"] = "2026-11-19T03:00:00Z"
    run["updated_at"] = "2026-11-19T03:20:00Z"
    run["assumptions"] = ["The repository is a copied integration workspace"]
    run["open_items"] = []
    run["source_files"] = [
        {
            "source_id": f"SRC-{name.upper().replace('_', '-')}",
            "path": path.relative_to(workspace).as_posix(),
            "file_sha256": source_hashes[name],
            "read_status": "readable",
            "captured_at": "2026-11-19T03:00:00Z",
        }
        for name, path in source_paths.items()
    ]
    run["artifacts"] = artifacts
    run["reviews"] = []
    if STAGE_NAMES.index(complete_through) >= STAGE_NAMES.index(
        "DESIGN_REVIEW"
    ):
        run["reviews"] = [
            {
                "review_id": f"REVIEW-DESIGN-{RUN_ID}",
                "stage": "DESIGN_REVIEW",
                "reviewer": "SE",
                "status": "approved",
                "design_sha256": source_hashes["design"],
                "source_test_cases_sha256": source_hashes["test_cases"],
                "findings": [],
                "conditions": [],
                "evidence": [],
                "reviewed_at": "2026-11-19T03:07:00Z",
                "scope": "formal",
                "open_blockers": [],
            }
        ]
    run["errors"] = []
    run["open_items"] = []

    complete_index = STAGE_NAMES.index(complete_through)
    previous_hash = source_hashes["intake"]
    stages: list[dict[str, Any]] = []
    for index, name in enumerate(STAGE_NAMES):
        if index > complete_index:
            stages.append(_pending_stage(name))
            continue

        if name == "INTAKE":
            outputs = [source_hashes["intake"]]
        elif name == "STRATEGY":
            outputs = [source_hashes["strategy"]]
        elif name == "SOLUTION":
            outputs = [source_hashes["solution"]]
        elif name == "CASE_DESIGN":
            outputs = [
                source_hashes["test_cases"],
                source_hashes["design"],
            ]
        elif name == "DESIGN_REVIEW":
            outputs = [source_hashes["design"]]
        else:
            outputs = [previous_hash]
        stages.append(
            _completed_stage(
                name,
                index + 1,
                [previous_hash],
                outputs,
            )
        )
        previous_hash = outputs[-1]

    run["stages"] = stages
    _refresh_summary(run)
    run_path = contract_helpers.write_yaml(run_root / "run.yaml", run)
    return ResumeFixture(
        workspace=workspace,
        run_root=run_root,
        run_path=run_path,
        source_paths=source_paths,
        artifact_paths=artifact_paths,
    )


def _make_failed_fixture(
    *,
    tmp_path: Path,
    project_root: Path,
    contract_helpers: Any,
) -> ResumeFixture:
    fixture = _make_resume_fixture(
        tmp_path=tmp_path,
        project_root=project_root,
        contract_helpers=contract_helpers,
        complete_through="DESIGN_REVIEW",
    )
    run = contract_helpers.load_yaml(fixture.run_path)
    probe_index = STAGE_NAMES.index("REPOSITORY_PROBE")
    design_hash = contract_helpers.sha256_file(
        fixture.source_paths["design"]
    )
    run["stages"][probe_index] = _failed_stage(
        "REPOSITORY_PROBE",
        probe_index + 1,
        design_hash,
    )
    run["errors"] = [
        {
            "error_id": ERROR_ID,
            "type": "execution_failure",
            "stage": "REPOSITORY_PROBE",
            "case_id": None,
            "message": "Repository probe lost read access",
            "evidence": ["synthetic integration fixture"],
            "required_action": "Restore repository read access and retry",
            "retryable": True,
            "owner": "infrastructure",
            "disposition": "open",
        }
    ]
    run["updated_at"] = "2026-11-19T03:20:30Z"
    _refresh_summary(run)
    contract_helpers.write_yaml(fixture.run_path, run)
    return fixture


def _mark_draft(
    run: dict[str, Any],
    *,
    assumptions: Sequence[str],
    open_items: Sequence[str],
) -> None:
    run["document_status"] = "draft"
    run["validation_mode"] = "draft"
    run["acceptance_eligible"] = False
    run["release_gate_eligible"] = False
    run["assumptions"] = list(assumptions)
    run["open_items"] = list(open_items)
    run["summary"]["validation_mode"] = "draft"
    run["summary"]["acceptance_eligible"] = False
    run["summary"]["release_gate_eligible"] = False
    for artifact in run["artifacts"]:
        artifact["document_status"] = "draft"
        artifact["validation_mode"] = "draft"
        artifact["acceptance_eligible"] = False
        artifact["release_gate_eligible"] = False
        artifact["assumptions"] = list(assumptions)
        artifact["open_items"] = list(open_items)


def _nested_values(value: Any, key: str) -> list[Any]:
    found: list[Any] = []
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, Mapping):
            if key in current:
                found.append(current[key])
            stack.extend(reversed(list(current.values())))
        elif isinstance(current, list):
            stack.extend(reversed(current))
    return found


def _load_workflow_runs(
    root: Path,
) -> list[tuple[Path, dict[str, Any]]]:
    if not root.exists():
        return []
    runs: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(root.rglob("*.y*ml")):
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, yaml.YAMLError):
            continue
        if not isinstance(document, Mapping):
            continue
        stages = document.get("stages")
        if (
            document.get("schema_version") == "1.0"
            and isinstance(stages, list)
            and len(stages) == len(STAGE_NAMES)
        ):
            runs.append((path, dict(document)))
    return runs


def _stage_names(entries: Iterable[Any]) -> list[str]:
    names: list[str] = []
    for entry in entries:
        if isinstance(entry, Mapping):
            names.append(str(entry["stage"]))
        else:
            names.append(str(entry))
    return names


def _artifact_ids(entries: Iterable[Any]) -> list[str]:
    artifact_ids: list[str] = []
    for entry in entries:
        if isinstance(entry, Mapping):
            value = entry.get("artifact_id") or entry.get("id")
            if value is not None:
                artifact_ids.append(str(value))
        else:
            artifact_ids.append(str(entry))
    return artifact_ids


def _error_ids(entries: Iterable[Any]) -> list[str]:
    error_ids: list[str] = []
    for entry in entries:
        if isinstance(entry, Mapping):
            value = entry.get("error_id") or entry.get("id")
            if value is not None:
                error_ids.append(str(value))
        else:
            error_ids.append(str(entry))
    return error_ids


def _resume(
    run_cli: Any,
    fixture: ResumeFixture,
    output: Path,
    *extra: str,
) -> Any:
    return run_cli(
        "resume_workflow.py",
        [
            "--run",
            str(fixture.run_path),
            "--output",
            str(output),
            *extra,
        ],
        cwd=fixture.workspace,
    )


def _assert_resume_plan(
    *,
    result: Any,
    output: Path,
    fixture: ResumeFixture,
    contract_helpers: Any,
) -> dict[str, Any]:
    payload = contract_helpers.assert_cli_json(result)
    assert result.returncode == 0
    assert payload["status"] == "ok"
    plan = contract_helpers.load_yaml(output)
    assert plan["schema_version"] == "1.0"
    assert plan["run_id"] == RUN_ID
    assert plan["source_run_sha256"] == contract_helpers.sha256_file(
        fixture.run_path
    )
    assert plan["target_run_sha256"] is None
    assert plan["acceptance_eligible"] is False
    assert plan["release_gate_eligible"] is False
    return plan


def test_design_prestart_and_started_stage_counts_are_distinct(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    intake = project_root / "tests" / "fixtures" / "contracts" / "valid-intake.yaml"
    output_dir = tmp_path / "new run with spaces"
    before = contract_helpers.tree_hashes(output_dir)

    dry_run = run_cli(
        "autotest_workflow.py",
        [
            "design",
            "--intake",
            str(intake),
            "--output-dir",
            str(output_dir),
            "--dry-run",
        ],
        cwd=project_root,
    )
    dry_payload = contract_helpers.assert_cli_json(dry_run)
    assert dry_run.returncode == 0
    assert dry_payload["status"] == "ok"
    counts_values = _nested_values(dry_payload, "stage_counts")
    prestart = next(
        (
            value
            for value in counts_values
            if isinstance(value, Mapping)
            and value.get("pending") == 12
        ),
        None,
    )
    assert prestart is not None
    assert prestart["in_progress"] == 0
    assert contract_helpers.tree_hashes(output_dir) == before
    assert _load_workflow_runs(output_dir) == []

    started = run_cli(
        "autotest_workflow.py",
        [
            "design",
            "--intake",
            str(intake),
            "--output-dir",
            str(output_dir),
        ],
        cwd=project_root,
    )
    started_payload = contract_helpers.assert_cli_json(started)
    assert started.returncode == 0
    assert started_payload["status"] == "ok"

    runs = _load_workflow_runs(output_dir)
    assert len(runs) == 1
    run_path, run = runs[0]
    assert run_path.is_file()
    assert run["status"] == "in_progress"
    assert run["summary"]["current_stage"] == "INTAKE"
    assert run["summary"]["stage_counts"]["pending"] == 11
    assert run["summary"]["stage_counts"]["in_progress"] == 1
    assert len(run["stages"]) == 12
    assert [
        stage["name"] for stage in run["stages"] if stage["status"] == "in_progress"
    ] == ["INTAKE"]


def test_strategy_source_change_invalidates_strategy_and_all_downstream(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    fixture = _make_resume_fixture(
        tmp_path=tmp_path,
        project_root=project_root,
        contract_helpers=contract_helpers,
    )
    strategy = contract_helpers.load_yaml(fixture.source_paths["strategy"])
    strategy["strategy_interface"]["scope"]["in_scope"].append(
        "Strategy source changed after the prior run"
    )
    contract_helpers.write_yaml(fixture.source_paths["strategy"], strategy)
    output = fixture.workspace / "planned resume.yaml"

    result = _resume(run_cli, fixture, output, "--dry-run")
    plan = _assert_resume_plan(
        result=result,
        output=output,
        fixture=fixture,
        contract_helpers=contract_helpers,
    )

    assert plan["resume_from"] == "STRATEGY"
    assert "INTAKE" in plan["reused_stages"]
    invalidated = _stage_names(plan["invalidated_stages"])
    assert invalidated[0] == "STRATEGY"
    affected = set(invalidated) | set(plan["downstream_stages"])
    assert set(STAGE_NAMES[1:]).issubset(affected)
    superseded = _artifact_ids(plan["superseded_artifacts"])
    assert "ART-STRATEGY-INTERFACE" in superseded
    assert "ART-DESIGN-INTERFACE" in superseded


def test_case_action_change_starts_invalidation_at_case_design(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    fixture = _make_resume_fixture(
        tmp_path=tmp_path,
        project_root=project_root,
        contract_helpers=contract_helpers,
    )
    test_cases = contract_helpers.load_yaml(
        fixture.source_paths["test_cases"]
    )
    test_cases["test_cases"][0]["actions"].append(
        "Verify the changed action invalidates case design"
    )
    contract_helpers.write_yaml(
        fixture.source_paths["test_cases"],
        test_cases,
    )
    output = fixture.workspace / "case-design-resume-plan.yaml"

    result = _resume(run_cli, fixture, output, "--dry-run")
    plan = _assert_resume_plan(
        result=result,
        output=output,
        fixture=fixture,
        contract_helpers=contract_helpers,
    )

    assert plan["resume_from"] == "CASE_DESIGN"
    assert plan["reused_stages"] == ["INTAKE", "STRATEGY", "SOLUTION"]
    invalidated = _stage_names(plan["invalidated_stages"])
    assert invalidated[0] == "CASE_DESIGN"
    affected = set(invalidated) | set(plan["downstream_stages"])
    assert set(STAGE_NAMES[3:]).issubset(affected)
    superseded = _artifact_ids(plan["superseded_artifacts"])
    assert "ART-TEST-CASES" in superseded
    assert "ART-DESIGN-INTERFACE" in superseded


def test_resume_writes_new_run_without_mutating_old_evidence(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    fixture = _make_resume_fixture(
        tmp_path=tmp_path,
        project_root=project_root,
        contract_helpers=contract_helpers,
    )
    test_cases = contract_helpers.load_yaml(
        fixture.source_paths["test_cases"]
    )
    test_cases["test_cases"][0]["success_criteria"].append(
        "The resumed case keeps the old evidence for audit"
    )
    contract_helpers.write_yaml(
        fixture.source_paths["test_cases"],
        test_cases,
    )
    old_hashes = contract_helpers.tree_hashes(fixture.run_root)
    old_run_sha256 = contract_helpers.sha256_file(fixture.run_path)
    output = fixture.workspace / "resumed run.yaml"

    result = _resume(run_cli, fixture, output)
    payload = contract_helpers.assert_cli_json(result)
    assert result.returncode == 0
    assert payload["status"] == "ok"
    assert contract_helpers.sha256_file(fixture.run_path) == old_run_sha256
    assert contract_helpers.tree_hashes(fixture.run_root) == old_hashes

    resumed = contract_helpers.load_yaml(output)
    assert resumed["run_id"] == RUN_ID
    assert resumed["stages"][
        STAGE_NAMES.index("CASE_DESIGN")
    ]["status"] == "pending"
    assert resumed["stages"][
        STAGE_NAMES.index("DESIGN_REVIEW")
    ]["status"] == "pending"
    assert resumed["summary"]["acceptance_eligible"] is False
    assert resumed["summary"]["release_gate_eligible"] is False

    superseded = {
        artifact["artifact_id"]: artifact
        for artifact in resumed["artifacts"]
        if artifact["status"] == "superseded"
    }
    assert "ART-TEST-CASES" in superseded
    assert "ART-DESIGN-INTERFACE" in superseded
    for artifact in superseded.values():
        archived_path = fixture.run_root / artifact["path"]
        assert archived_path.is_file()
        assert contract_helpers.sha256_file(archived_path) == artifact["sha256"]


def test_draft_resume_requires_explicit_allow_and_stays_draft(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    fixture = _make_resume_fixture(
        tmp_path=tmp_path,
        project_root=project_root,
        contract_helpers=contract_helpers,
    )
    assumptions = ["OpenHarmony remains a copied draft pilot"]
    open_items = ["SE formal approval is not available in this run"]
    run = contract_helpers.load_yaml(fixture.run_path)
    _mark_draft(
        run,
        assumptions=assumptions,
        open_items=open_items,
    )
    contract_helpers.write_yaml(fixture.run_path, run)
    old_hashes = contract_helpers.tree_hashes(fixture.run_root)

    denied_output = fixture.workspace / "draft-denied-plan.yaml"
    denied = _resume(run_cli, fixture, denied_output, "--dry-run")
    denied_payload = contract_helpers.assert_cli_error(
        denied,
        3,
        "input_blocker",
    )
    contract_helpers.assert_error_mentions(
        denied_payload,
        any_of=("draft", "allow-draft", "草稿"),
    )
    assert not denied_output.exists()
    assert contract_helpers.tree_hashes(fixture.run_root) == old_hashes

    allowed_output = fixture.workspace / "draft-allowed-plan.yaml"
    allowed = _resume(
        run_cli,
        fixture,
        allowed_output,
        "--dry-run",
        "--allow-draft",
    )
    plan = _assert_resume_plan(
        result=allowed,
        output=allowed_output,
        fixture=fixture,
        contract_helpers=contract_helpers,
    )
    assert plan["document_status"] == "draft"
    assert plan["validation_mode"] == "draft"
    assert plan["acceptance_eligible"] is False
    assert plan["release_gate_eligible"] is False
    assert plan["assumptions"] == assumptions
    assert plan["open_items"] == open_items
    assert contract_helpers.tree_hashes(fixture.run_root) == old_hashes


def test_resume_without_repair_manifest_preserves_blocking_error(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    fixture = _make_failed_fixture(
        tmp_path=tmp_path,
        project_root=project_root,
        contract_helpers=contract_helpers,
    )
    output = fixture.workspace / "blocked-resume-plan.yaml"
    old_run_hash = contract_helpers.sha256_file(fixture.run_path)

    result = _resume(run_cli, fixture, output, "--dry-run")
    plan = _assert_resume_plan(
        result=result,
        output=output,
        fixture=fixture,
        contract_helpers=contract_helpers,
    )

    assert ERROR_ID in _error_ids(plan["blocking_errors"])
    if plan["resume_from"] is not None:
        assert plan["resume_from"] == "REPOSITORY_PROBE"
    assert contract_helpers.sha256_file(fixture.run_path) == old_run_hash
    run = contract_helpers.load_yaml(fixture.run_path)
    original = next(
        error for error in run["errors"] if error["error_id"] == ERROR_ID
    )
    assert original["disposition"] == "open"
    assert original["message"] == "Repository probe lost read access"


def test_repair_manifest_retries_failed_stage_and_enforces_retry_limit(
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    fixture = _make_failed_fixture(
        tmp_path=tmp_path,
        project_root=project_root,
        contract_helpers=contract_helpers,
    )
    evidence = fixture.run_root / "evidence" / "repository-access-restored.txt"
    evidence.parent.mkdir(parents=True)
    evidence.write_text(
        "Repository read access restored in the integration fixture.\n",
        encoding="utf-8",
    )
    manifest = {
        "schema_version": "1.0",
        "run_id": RUN_ID,
        "expected_run_sha256": contract_helpers.sha256_file(fixture.run_path),
        "repairs": [
            {
                "repair_id": "REPAIR-REPOSITORY-PROBE-01",
                "stage": "REPOSITORY_PROBE",
                "error_ids": [ERROR_ID],
                "retry_count": 1,
                "max_retries": 2,
                "resolved": True,
                "evidence_paths": [
                    evidence.relative_to(fixture.run_root).as_posix()
                ],
                "required_action": "Repository read access restored",
                "authorization_ref": None,
            }
        ],
        "external_actions": [],
    }
    repair_path = contract_helpers.write_yaml(
        fixture.workspace / "repair manifest.yaml",
        manifest,
    )
    output = fixture.workspace / "repaired run.yaml"

    result = _resume(
        run_cli,
        fixture,
        output,
        "--repair-manifest",
        str(repair_path),
    )
    payload = contract_helpers.assert_cli_json(result)
    assert result.returncode == 0
    assert payload["status"] == "ok"
    repaired = contract_helpers.load_yaml(output)
    repaired_probe = repaired["stages"][
        STAGE_NAMES.index("REPOSITORY_PROBE")
    ]
    assert repaired_probe["status"] in {"pending", "in_progress"}
    assert repaired_probe["attempt"] >= 1
    repaired_error = next(
        error
        for error in repaired["errors"]
        if error["error_id"] == ERROR_ID
    )
    assert repaired_error["message"] == "Repository probe lost read access"
    assert repaired_error["disposition"] == "resolved"
    assert repaired_error.get("resolution")
    assert repaired["summary"]["acceptance_eligible"] is False
    assert repaired["summary"]["release_gate_eligible"] is False

    limited = copy.deepcopy(manifest)
    limited["repairs"][0]["retry_count"] = 2
    limited_path = contract_helpers.write_yaml(
        fixture.workspace / "repair retry limit.yaml",
        limited,
    )
    denied_output = fixture.workspace / "repair retry denied.yaml"
    denied = _resume(
        run_cli,
        fixture,
        denied_output,
        "--repair-manifest",
        str(limited_path),
    )
    denied_payload = contract_helpers.assert_cli_error(
        denied,
        3,
        "input_blocker",
    )
    contract_helpers.assert_error_mentions(
        denied_payload,
        any_of=("retry_count", "retry", "max_retries"),
    )
    assert not denied_output.exists()
