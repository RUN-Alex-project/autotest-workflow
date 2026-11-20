from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import pytest
import yaml


ROUTING_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "routing"
ROUTING_REPOSITORIES = ROUTING_FIXTURES / "repositories"
CONTRACT_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
ADAPTER_REGISTRY_VERSION = "1.0"
ADAPTER_VERSION = "1.0"
FIXED_TIME = "2026-11-18T00:00:00Z"


@dataclass(frozen=True)
class DesignBundle:
    directory: Path
    design_path: Path
    source_path: Path
    design: Mapping[str, Any]
    source: Mapping[str, Any]

    @property
    def case(self) -> dict[str, Any]:
        return copy.deepcopy(self.design["test_cases"][0])


@dataclass(frozen=True)
class RepositoryStates:
    ready: Path
    skeleton: Path
    unsupported: Path
    unknown: Path


def _git(
    repository: Path,
    *args: str,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    merged_env = os.environ.copy()
    if env is not None:
        merged_env.update(env)
    return subprocess.run(
        ["git", *args],
        cwd=repository,
        env=merged_env,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )


def git_text(repository: Path, *args: str) -> str:
    return _git(repository, *args).stdout.decode(
        "utf-8",
        errors="strict",
    ).strip()


def _write_runtime_file(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="\n")


def create_git_fixture(
    destination: Path,
    *,
    seed: Path | None = None,
    files: Mapping[str, str | bytes | None] | None = None,
) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    if seed is not None:
        shutil.copytree(seed, destination, dirs_exist_ok=True)
    for relative, content in (files or {}).items():
        target = destination / relative
        if content is None:
            target.mkdir(parents=True, exist_ok=True)
        else:
            _write_runtime_file(target, content)

    _git(destination, "init", "-q")
    _git(destination, "symbolic-ref", "HEAD", "refs/heads/main")
    _git(destination, "add", "-A")
    commit_env = {
        "GIT_AUTHOR_DATE": FIXED_TIME,
        "GIT_COMMITTER_DATE": FIXED_TIME,
    }
    _git(
        destination,
        "-c",
        "user.name=Routing Fixture",
        "-c",
        "user.email=routing@example.invalid",
        "commit",
        "-q",
        "-m",
        "fixture",
        env=commit_env,
    )
    return destination


@pytest.fixture
def repository_states(tmp_path: Path) -> RepositoryStates:
    root = tmp_path / "repositories"
    ready_files = {
        "conftest.py": (
            "import pytest\n\n"
            "@pytest.fixture\n"
            "def project_fixture():\n"
            "    return {'ready': True}\n"
        ),
        "src/sample_feature.py": (
            "def sample_feature(value):\n"
            "    return value\n"
        ),
        "tests/test_sample_feature.py": (
            "from src.sample_feature import sample_feature\n\n"
            "def test_sample_feature():\n"
            "    assert sample_feature(1) == 1\n"
        ),
    }
    ready = create_git_fixture(
        root / "ready-pytest",
        seed=ROUTING_REPOSITORIES / "ready-pytest",
        files=ready_files,
    )
    skeleton = create_git_fixture(
        root / "skeleton-ui",
        seed=ROUTING_REPOSITORIES / "skeleton-ui",
        files={"ui": None},
    )
    unsupported = create_git_fixture(
        root / "unsupported-arkts",
        seed=ROUTING_REPOSITORIES / "unsupported-arkts",
        files={"arkts": None},
    )
    unknown_files = {
        **ready_files,
        **{
            f"tests/generated/test_case_{index:02d}.py": (
                "def test_generated_case():\n"
                "    assert True\n"
            )
            for index in range(12)
        },
    }
    unknown = create_git_fixture(
        root / "unknown-evidence-limit",
        seed=ROUTING_REPOSITORIES / "ready-pytest",
        files=unknown_files,
    )
    return RepositoryStates(
        ready=ready,
        skeleton=skeleton,
        unsupported=unsupported,
        unknown=unknown,
    )


def routing_case(
    case_id: str,
    *,
    routing: Mapping[str, Any],
    title: str | None = None,
    automation_status: str = "automatable",
    automation_blockers: Sequence[str] = (),
    test_data: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_routing = {
        "test_surface": "unknown",
        "execution_target": "unknown",
        "runtime": "unknown",
        "framework_hint": None,
        **routing,
        "support_status": routing.get("support_status", "ready"),
        "resolution_source": routing.get("resolution_source", "declared"),
    }
    return {
        "id": case_id,
        "requirement_ids": [f"SR-{case_id}"],
        "title": title or f"Routing contract {case_id}",
        "module": "routing",
        "layer": "interface",
        "priority": "P1",
        "target_object": {
            "type": normalized_routing["test_surface"],
            "identifier": "sample_public_entry",
        },
        "preconditions": ["Synthetic repository evidence is available"],
        "actions": ["Invoke the declared public entry"],
        "success_criteria": ["The declared contract succeeds"],
        "test_data": dict(test_data or {"fixture_role": "synthetic-routing"}),
        "cleanup": [],
        "dimensions": ["normal"],
        "routing": normalized_routing,
        "automation_status": automation_status,
        "required_verification_level": "L1",
        "automation_blockers": list(automation_blockers),
        "assumptions": [],
        "traceability_exclusion_reason": None,
        "input_order": 0,
    }


def create_design_bundle(
    destination: Path,
    case: Mapping[str, Any],
    contract_helpers: Any,
) -> DesignBundle:
    destination.mkdir(parents=True, exist_ok=True)
    base_design = copy.deepcopy(
        contract_helpers.load_yaml(CONTRACT_FIXTURES / "valid-design.yaml")
    )
    source = {
        "schema_version": "1.0",
        "document_status": base_design["document_status"],
        "validation_mode": base_design["validation_mode"],
        "acceptance_eligible": base_design["acceptance_eligible"],
        "release_gate_eligible": base_design["release_gate_eligible"],
        "assumptions": base_design["assumptions"],
        "open_items": base_design["open_items"],
        "test_cases": [copy.deepcopy(dict(case))],
    }
    source_path = destination / "test_cases.yaml"
    contract_helpers.write_yaml(source_path, source)

    design = base_design
    case_id = str(case["id"])
    requirement_id = str(case["requirement_ids"][0])
    design["test_cases"] = [copy.deepcopy(dict(case))]
    design["requirement_traceability"] = [
        {
            "requirement_id": requirement_id,
            "module": str(case["module"]),
            "layer": str(case["layer"]),
            "case_ids": [case_id],
        }
    ]
    design["coverage_matrix"] = [
        {
            "module": str(case["module"]),
            "layer": str(case["layer"]),
            "target_object": "sample_public_entry",
            "dimensions": ["normal"],
            "case_ids": [case_id],
            "exclusion_reason": None,
        }
    ]
    source_sha256 = contract_helpers.sha256_file(source_path)
    artifact = design["artifacts"][0]
    artifact.update(
        {
            "path": source_path.name,
            "sha256": source_sha256,
            "source_test_cases_path": source_path.name,
            "source_test_cases_sha256": source_sha256,
            "source_test_cases_semantic_sha256": contract_helpers.semantic_sha256(
                source
            ),
        }
    )
    design_path = destination / "design.yaml"
    contract_helpers.write_yaml(design_path, design)
    return DesignBundle(
        directory=destination,
        design_path=design_path,
        source_path=source_path,
        design=design,
        source=source,
    )


def capability(
    adapter_id: str,
    *,
    support_status: str = "ready",
    missing: Sequence[str] = (),
    execution_entry: bool = True,
) -> dict[str, Any]:
    if support_status == "ready":
        implementation = ["src/sample_feature.py"]
        golden = ["tests/test_sample_feature.py"]
        executions = (
            [
                {
                    "argv": ["python", "-m", "pytest", "-q"],
                    "cwd": ".",
                }
            ]
            if execution_entry
            else []
        )
        runtime = ["python"]
    elif support_status == "skeleton":
        implementation = ["README.md"]
        golden = ["tests/test_sample_feature.py"] if execution_entry is False else []
        executions = []
        runtime = []
    elif support_status == "unsupported":
        implementation = []
        golden = []
        executions = []
        runtime = []
    else:
        implementation = ["README.md"]
        golden = []
        executions = []
        runtime = []
    return {
        "adapter_id": adapter_id,
        "adapter_version": ADAPTER_VERSION,
        "support_status": support_status,
        "implementation_evidence": implementation,
        "golden_samples": golden,
        "execution_entries": executions,
        "runtime_evidence": runtime,
        "device_evidence": [],
        "missing": list(missing),
        "conflicting": [],
    }


def probe_document(
    design: DesignBundle,
    *,
    repository: Path,
    capabilities: Sequence[Mapping[str, Any]],
    adapter_registry_version: str = ADAPTER_REGISTRY_VERSION,
    adapter_versions: Sequence[Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    adapter_ids = [str(item["adapter_id"]) for item in capabilities]
    versions = list(adapter_versions or [])
    if not versions:
        versions = [
            {
                "adapter_id": adapter_id,
                "adapter_version": ADAPTER_VERSION,
            }
            for adapter_id in adapter_ids
        ]
    evidence: list[dict[str, Any]] = []
    for index, adapter_id in enumerate(adapter_ids, start=1):
        evidence_id = f"EV-{index:012x}"
        evidence.append(
            {
                "evidence_id": evidence_id,
                "kind": "config",
                "relative_path": "pytest.ini",
                "sha256": "e" * 64,
                "excerpt_masked": f"[adapter={adapter_id}]",
            }
        )
    return {
        "schema_version": "1.0",
        "adapter_registry_version": adapter_registry_version,
        "adapter_versions": versions,
        "source_design_path": str(design.design_path),
        "source_design_sha256": hashlib.sha256(
            design.design_path.read_bytes()
        ).hexdigest(),
        "source_test_cases_path": str(design.source_path),
        "source_test_cases_sha256": hashlib.sha256(
            design.source_path.read_bytes()
        ).hexdigest(),
        "document_status": "final",
        "validation_mode": "formal",
        "acceptance_eligible": False,
        "release_gate_eligible": False,
        "assumptions": [],
        "open_items": [],
        "repository": {
            "requested_path": str(repository),
            "resolved_path": str(repository),
            "git_head": "0" * 40,
            "branch": "main",
            "dirty": False,
            "status_digest": "d" * 64,
            "remote_masked": None,
        },
        "capabilities": [copy.deepcopy(dict(item)) for item in capabilities],
        "evidence": evidence,
        "errors": [],
        "generated_at": FIXED_TIME,
    }


def write_probe(
    path: Path,
    probe: Mapping[str, Any],
    contract_helpers: Any,
) -> Path:
    return contract_helpers.write_json(path, probe)


def run_probe_cli(
    run_cli: Callable[..., Any],
    *,
    repository: Path,
    output: Path,
    design: Path | None = None,
    adapters: Sequence[str] = (),
    max_files: int | None = None,
    cwd: Path | None = None,
) -> tuple[Any, dict[str, Any] | None]:
    args: list[object] = [
        "--repository",
        repository,
        "--output",
        output,
    ]
    if design is not None:
        args.extend(["--design", design])
    for adapter_id in adapters:
        args.extend(["--adapter", adapter_id])
    if max_files is not None:
        args.extend(["--max-files", max_files])
    result = run_cli("probe_repository.py", args, cwd=cwd or repository.parent)
    return result, read_json_if_present(output)


def run_route_cli(
    run_cli: Callable[..., Any],
    *,
    design: Path,
    probe: Path,
    output: Path,
    cwd: Path | None = None,
) -> tuple[Any, dict[str, Any] | None]:
    result = run_cli(
        "route_cases.py",
        [
            "--design",
            design,
            "--probe",
            probe,
            "--output",
            output,
        ],
        cwd=cwd or design.parent,
    )
    return result, read_json_if_present(output)


def read_json_if_present(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict), f"{path} must contain a JSON object"
    return value


def capability_from_probe(
    probe: Mapping[str, Any],
    adapter_id: str,
) -> dict[str, Any]:
    matches = [
        item
        for item in probe["capabilities"]
        if item.get("adapter_id") == adapter_id
    ]
    assert len(matches) == 1, (
        f"expected one {adapter_id!r} capability, got {matches!r}"
    )
    return matches[0]


def route_case_result(
    route: Mapping[str, Any],
    case_id: str,
) -> dict[str, Any]:
    matches = [
        item for item in route["cases"] if item.get("case_id") == case_id
    ]
    assert len(matches) == 1, (
        f"expected one route result for {case_id!r}, got {matches!r}"
    )
    return matches[0]


def assert_cli_success(result: Any, contract_helpers: Any) -> dict[str, Any]:
    assert result.returncode == 0, (
        f"expected success, got {result.returncode}; "
        f"stdout={result.stdout_text!r}; stderr={result.stderr_text!r}"
    )
    return contract_helpers.assert_cli_json(result)


def matrix_rows() -> list[dict[str, Any]]:
    document = yaml.safe_load(
        (ROUTING_FIXTURES / "route-cases.yaml").read_text(encoding="utf-8")
    )
    rows = document["matrix"]
    assert isinstance(rows, list) and rows
    return rows


MATRIX_CASES = matrix_rows()
