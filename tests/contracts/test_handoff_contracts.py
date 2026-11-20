from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

import pytest
import yaml
from jsonschema import Draft202012Validator
from packaging.requirements import Requirement
from packaging.version import Version
from referencing.exceptions import NoSuchResource, Unresolvable
from tests.contracts.provenance import (
    git_blob_sha1,
    git_show_bytes,
    is_ancestor,
    resolve_commit,
    sha256_working_file,
)
from tests.contracts.fixture_runtime import (
    load_generator,
    validate_materialized_fixture,
)


VALID_KIND_FIXTURES = {
    "strategy": "valid-strategy.yaml",
    "solution": "legacy-solution-1.0.yaml",
    "design": "valid-design.yaml",
    "implementation": "valid-implementation.yaml",
    "verification": "valid-verification-report.yaml",
    "workflow": "valid-workflow-run.yaml",
    "workflow-event": "valid-workflow-event.yaml",
    "intake": "valid-intake.yaml",
    "probe": "valid-probe.yaml",
    "routes": "valid-route.yaml",
    "adapter": "valid-adapter-result.json",
    "contract-vector": "valid-contract-vector.yaml",
    "repair": "valid-repair-manifest.yaml",
    "authorization": "valid-authorization.yaml",
    "acceptance-matrix": "valid-acceptance-matrix.yaml",
    "review-evidence": "valid-review-evidence.yaml",
}

WORKFLOW_ARTIFACT_TEMPLATE = {
    "artifact_id": "ART-CONTRACT-TEST-CASES",
    "type": "test_cases_yaml",
    "source_path": "tests/fixtures/contracts/test_cases.yaml",
    "path": "artifacts/test_cases.yaml",
    "sha256": "47d4af658d43b3644f95b20a2a7fc22f967371f4eb56232ab7315fd29899010d",
    "source_sha256": "47d4af658d43b3644f95b20a2a7fc22f967371f4eb56232ab7315fd29899010d",
    "semantic_sha256": "e08d38527b07adc564deec4e00f25b0c7827662b45dcb83ffb076cca0441d936",
    "source_stage": "CASE_DESIGN",
    "status": "active",
    "supersedes": None,
    "source_test_cases_path": "tests/fixtures/contracts/test_cases.yaml",
    "source_test_cases_sha256": "47d4af658d43b3644f95b20a2a7fc22f967371f4eb56232ab7315fd29899010d",
    "document_status": "final",
    "validation_mode": "formal",
    "acceptance_eligible": False,
    "release_gate_eligible": False,
    "assumptions": [],
    "open_items": [],
}


def _collect_contract_nodes(project_root: Path) -> set[str]:
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "tests/contracts",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        cwd=project_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, (
        f"collect-only failed with {completed.returncode}; "
        f"stdout={completed.stdout!r}; stderr={completed.stderr!r}"
    )
    return {
        line.strip()
        for line in completed.stdout.splitlines()
        if line.strip().startswith("tests/contracts/") and "::" in line
    }


def _contract_expectations(
    cases: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    parents = {
        case["id"]: case
        for case in cases
    }
    variants: dict[str, dict[str, Any]] = {}
    for case in cases:
        variant_ids = set(case.get("variant_ids", []))
        argv_rows = {
            row["variant_id"]: row
            for row in case.get("argv_matrix", [])
            if isinstance(row, dict) and row.get("variant_id")
        }
        variant_ids.update(argv_rows)
        for variant_id in variant_ids:
            variants[variant_id] = {
                "parent_id": case["id"],
                "variant_id": variant_id,
                "argv_row": argv_rows.get(variant_id),
                "case": case,
            }
    return parents, variants


def _expectation_sha256(value: Any) -> str:
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _walk_source_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [
            item
            for child in value
            for item in _walk_source_strings(child)
        ]
    if isinstance(value, dict):
        return [
            item
            for key, child in value.items()
            if key != "argv"
            for item in _walk_source_strings(child)
        ]
    return []


def _case_source_fixtures(
    case: dict[str, Any],
    binding_id: str | None = None,
) -> list[str]:
    declared = [
        value
        for value in _walk_source_strings({
            key: value
            for key, value in case.get("input", {}).items()
            if key != "argv"
        })
        if value.startswith(("tests/fixtures/", "<fixture_dir>"))
    ]
    variant_ids = list(case.get("variant_ids") or [])
    row_selected = False
    if binding_id is not None and variant_ids and binding_id != case["id"]:
        row = _case_variant_rows(case).get(binding_id)
        row_values = [
            value
            for index, value in enumerate(row.get("argv", []) if row else [])
            if index and (
                row["argv"][index - 1] in {
                    "--input",
                    "--run",
                    "--source",
                    "--candidate",
                    "--design",
                    "--design-review",
                    "--event",
                    "--implementation",
                    "--repair-manifest",
                    "--acceptance-matrix",
                    "--review-evidence",
                    "--repository",
                    "--intake",
                    "--probe",
                    "--target",
                }
            )
            and value.startswith(("tests/fixtures/", "<fixture_dir>"))
        ]
        if row_values:
            declared = [
                value for value in declared if value in row_values
            ] or row_values
            row_selected = True
        elif len(declared) == len(variant_ids):
            declared = [declared[_variant_index(binding_id)]]
    input_flags = {
        "--input",
        "--run",
        "--source",
        "--candidate",
        "--design",
        "--design-review",
        "--event",
        "--implementation",
        "--repair-manifest",
        "--acceptance-matrix",
        "--review-evidence",
        "--repository",
        "--intake",
        "--probe",
        "--target",
    }
    argv = (
        _source_argv_for_binding(case, binding_id)
        if binding_id is not None
        else _case_direct_argv(case)
    )
    if not row_selected:
        accept = False
        for value in argv:
            if value in input_flags:
                accept = True
                continue
            if value.startswith("--"):
                accept = False
                continue
            if accept and value.startswith(
                ("tests/fixtures/", "<fixture_dir>")
            ):
                declared.append(value)
            accept = False
    if binding_id == "TEST-COMMON-023-V01":
        return [
            "tests/fixtures/contracts/valid-design.yaml",
            "tests/fixtures/security/output-path-parent",
        ]
    if binding_id == "TEST-COMMON-023-V02":
        return [
            "tests/fixtures/contracts/valid-design.yaml",
            "tests/fixtures/security/output-path-symlink",
        ]
    return sorted(set(declared))


def _case_variant_rows(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = (
        case.get("argv_matrix")
        or case.get("input", {}).get("argv_matrix", [])
    )
    return {
        row["variant_id"]: row
        for row in rows
        if isinstance(row, dict) and row.get("variant_id")
    }


def _case_direct_argv(case: dict[str, Any]) -> list[str]:
    return (
        case.get("argv")
        or case.get("input", {}).get("argv", [])
        or case.get("harness", {}).get("argv", [])
    )


def _source_argv_for_binding(
    case: dict[str, Any],
    binding_id: str,
) -> list[str]:
    row = _case_variant_rows(case).get(binding_id)
    if row and row.get("argv"):
        return list(row["argv"])
    commands = case.get("input", {}).get("commands")
    if commands and "-V" in binding_id:
        try:
            index = int(binding_id.rsplit("-V", 1)[1].split("-", 1)[0]) - 1
        except ValueError:
            index = -1
        if 0 <= index < len(commands):
            return shlex.split(commands[index])
    return list(_case_direct_argv(case))


def _replace_binding_tokens(
    argv: list[str],
    token_bindings: Mapping[str, str],
) -> list[str]:
    return [
        token_bindings.get(value, value)
        for value in argv
    ]


def _variant_index(binding_id: str) -> int:
    try:
        return int(binding_id.rsplit("-V", 1)[1].split("-", 1)[0]) - 1
    except (IndexError, ValueError):
        return 0


def _alignment_parts(
    source_argv: list[str],
    actual_argv: list[str],
) -> tuple[list[str], list[str]]:
    inserted: list[str] = []
    deleted: list[str] = []
    matcher = SequenceMatcher(
        a=source_argv,
        b=actual_argv,
        autojunk=False,
    )
    for tag, source_start, source_end, actual_start, actual_end in (
        matcher.get_opcodes()
    ):
        if tag == "insert":
            inserted.extend(actual_argv[actual_start:actual_end])
        elif tag == "delete":
            deleted.extend(source_argv[source_start:source_end])
        elif tag == "replace":
            source_part = source_argv[source_start:source_end]
            actual_part = actual_argv[actual_start:actual_end]
            paired = min(len(source_part), len(actual_part))
            deleted.extend(source_part[paired:])
            inserted.extend(actual_part[paired:])
    return inserted, deleted


def test_test_dependency_environment_is_workspace_local(
    project_root: Path,
    contract_helpers: Any,
) -> None:
    import ast
    import importlib.metadata

    import jsonschema
    import packaging
    import referencing
    import yaml

    venv_root = (project_root / ".venv").resolve()
    site_packages = (venv_root / "Lib" / "site-packages").resolve()
    assert Path(sys.prefix).resolve() == venv_root
    assert site_packages in Path(jsonschema.__file__).resolve().parents
    assert site_packages in Path(packaging.__file__).resolve().parents
    assert site_packages in Path(referencing.__file__).resolve().parents
    assert site_packages in Path(yaml.__file__).resolve().parents

    def parse_requirements(name: str) -> list[Requirement]:
        return [
            Requirement(line.strip())
            for line in (project_root / name).read_text(
                encoding="utf-8"
            ).splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]

    requirements = parse_requirements("requirements.txt")
    lock = parse_requirements("requirements-lock.txt")
    requirements_by_name = {
        requirement.name.lower(): requirement
        for requirement in requirements
    }
    lock_by_name = {
        requirement.name.lower(): requirement
        for requirement in lock
    }
    direct_import_distributions = {
        "jsonschema": "jsonschema",
        "packaging": "packaging",
        "pytest": "pytest",
        "referencing": "referencing",
        "yaml": "PyYAML",
    }
    direct_import_modules: set[str] = set()
    for path in (
        project_root / "tests" / "conftest.py",
        *sorted((project_root / "tests" / "contracts").glob("*.py")),
    ):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top_level = name.split(".", 1)[0]
                if (
                    top_level not in sys.stdlib_module_names
                    and top_level != "__future__"
                        and top_level != "tests"
                    and top_level != "autotest_workflow"
                ):
                    direct_import_modules.add(top_level)
    assert direct_import_modules == set(direct_import_distributions)

    for import_name, distribution_name in direct_import_distributions.items():
        normalized = distribution_name.lower()
        assert normalized in requirements_by_name, (
            f"direct import {import_name} is not declared as {distribution_name}"
        )
        assert normalized in lock_by_name, (
            f"direct import {import_name} is not locked as {distribution_name}"
        )

    for requirement in requirements:
        installed = Version(
            importlib.metadata.version(requirement.name)
        )
        assert requirement.specifier.contains(
            installed,
            prereleases=True,
        ), f"{requirement.name} {installed} does not satisfy {requirement.specifier}"

    for requirement in lock:
        installed = Version(
            importlib.metadata.version(requirement.name)
        )
        assert len(requirement.specifier) == 1
        pinned = next(iter(requirement.specifier))
        assert pinned.operator == "=="
        assert requirement.specifier.contains(
            installed,
            prereleases=True,
        ), f"{requirement.name} {installed} does not satisfy lock {requirement.specifier}"

    assert {
        name for name in requirements_by_name
    } <= {
        name for name in lock_by_name
    }
    assert contract_helpers.test_dependency_versions == {
        name: importlib.metadata.version(name)
        for name in ("jsonschema", "packaging", "referencing")
    }


def test_contract_case_registry_tracks_every_parent_and_variant(
    project_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.contracts import capture_observations as capture_module

    capture_mode = capture_module.capture_is_active()
    if capture_mode:
        assert os.environ["CONTRACT_CAPTURE_IN_PROGRESS"] == "1"

        def reject_recursive_capture(*args: Any, **kwargs: Any) -> None:
            raise AssertionError("static registry node started a nested capture")

        monkeypatch.setattr(capture_module, "capture", reject_recursive_capture)
    capture_module.ensure_current_capture(project_root, fixture_dir)
    source_path = project_root / "docs/testing/interface-test-cases.yaml"
    cases = yaml.safe_load(
        source_path.read_text(encoding="utf-8")
    )
    groups = {"COMMON", "SCHEMA", "VALIDATE", "NORMALIZE", "DRAFT"}
    selected = [
        case for case in cases
        if case["id"].split("-")[1] in groups
    ]
    expected_parents = {case["id"] for case in selected}
    expected_variants: set[str] = set()
    for case in selected:
        expected_variants.update(case.get("variant_ids", []))
        expected_variants.update(
            row["variant_id"]
            for row in case.get("argv_matrix", [])
            if isinstance(row, dict) and row.get("variant_id")
        )
    expected_parent_snapshots, expected_variant_snapshots = (
        _contract_expectations(selected)
    )
    cases_by_id = {
        case["id"]: case
        for case in selected
    }
    common_023 = cases_by_id["TEST-COMMON-023"]
    assert common_023["expected"]["exit_code_by_variant"] == {
        "TEST-COMMON-023-V01": 0,
        "TEST-COMMON-023-V02": 5,
    }
    assert common_023["expected"]["error_type_by_variant"] == {
        "TEST-COMMON-023-V01": None,
        "TEST-COMMON-023-V02": "contract_error",
    }
    assert common_023["expected"]["exit_name"] == "security_violation"
    schema_012 = cases_by_id["TEST-SCHEMA-012"]
    assert schema_012["input"]["fixture"] == (
        "tests/fixtures/contracts/invalid-mixed-business-schema.yaml"
    )
    assert schema_012["expected"] == {
        "exit_code": 2,
        "error_types_exactly": ["contract_error"],
        "error_paths_include": ["target_object", "actions"],
        "error_paths_exclude": ["success_criteria"],
    }

    registry = json.loads(
        (fixture_dir / "contract-case-registry.json").read_text(encoding="utf-8")
    )
    registry_schema = json.loads(
        (fixture_dir / "contract-case-registry.schema.json").read_text(
            encoding="utf-8"
        )
    )
    Draft202012Validator.check_schema(registry_schema)
    Draft202012Validator(registry_schema).validate(registry)
    from tests.contracts.registry_generator import generate_registry

    if not capture_mode:
        assert registry == generate_registry(project_root, fixture_dir)
    inventory = json.loads(
        (fixture_dir / "collect-inventory.json").read_text(encoding="utf-8")
    )
    assert set(inventory) == _collect_contract_nodes(project_root)
    assert registry["collect_inventory_sha256"] == sha256_working_file(
        project_root,
        fixture_dir / "collect-inventory.json",
    )
    if not capture_mode:
        mutated = deepcopy(registry)
        mutated["evidence_records"][0]["owner_id"] = "TAMPERED-EVIDENCE"
        mutated_path = tmp_path / "tampered-registry.json"
        contract_helpers.write_json(mutated_path, mutated)
        mutation_check = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "tests.contracts.registry_generator",
                "--check",
                "--registry",
                str(mutated_path),
            ],
            cwd=project_root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert mutation_check.returncode != 0
        assert b"not reproducible" in mutation_check.stderr
    provenance = registry["provenance"]
    assert provenance["source_snapshot_commit"] == (
        "59b37359ace7a147ef8a5001d6fdc73796a09bf1"
    )
    assert provenance["se_approval_commit"] == (
        "c47f97229b965f1747c8022c255e4e7d93be3ef4"
    )
    assert provenance["precedence_commit"] == (
        "e2bc067a68359ae7e71dc01cad95fd634dbb5f46"
    )
    source_commit = resolve_commit(
        project_root,
        fixture_dir,
        provenance["source_snapshot_commit"],
        "source_snapshot_commit",
    )
    approval_commit = resolve_commit(
        project_root,
        fixture_dir,
        provenance["se_approval_commit"],
        "se_approval_commit",
    )
    precedence_commit = resolve_commit(
        project_root,
        fixture_dir,
        provenance["precedence_commit"],
        "precedence_commit",
    )
    if not capture_mode:
        assert provenance["source_snapshot_resolved_commit"] == source_commit
        assert provenance["se_approval_resolved_commit"] == approval_commit
        assert provenance["precedence_resolved_commit"] == precedence_commit
    assert provenance["capture_base_resolved_commit"] == (
        provenance["capture_base_commit"]
    )
    for commit in (
        precedence_commit,
        source_commit,
        approval_commit,
    ):
        object_type = subprocess.run(
            ["git", "cat-file", "-t", commit],
            cwd=project_root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        assert object_type.returncode == 0
        assert object_type.stdout.strip() == "commit"
        shown = subprocess.run(
            ["git", "show", "-s", "--format=%H", commit],
            cwd=project_root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        assert shown.returncode == 0
        assert shown.stdout.strip() == commit
    source_spec = (
        f"{source_commit}:docs/testing/interface-test-cases.yaml"
    )
    snapshot_result = subprocess.run(
        ["git", "show", source_spec],
        cwd=project_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert snapshot_result.returncode == 0, snapshot_result.stderr.decode(
        "utf-8",
        errors="replace",
    )
    snapshot_bytes = snapshot_result.stdout
    assert hashlib.sha256(snapshot_bytes).hexdigest() == registry["source_sha256"]
    assert source_path.read_text(encoding="utf-8") == snapshot_bytes.decode(
        "utf-8"
    )
    assert sha256_working_file(project_root, source_path) == (
        registry["working_tree_sha256"]
    )
    blob_result = subprocess.run(
        ["git", "hash-object", "--stdin"],
        cwd=project_root,
        input=snapshot_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert blob_result.returncode == 0
    assert blob_result.stdout.decode().strip() == registry["source_git_blob_sha1"]

    approval_spec = (
        f"{approval_commit}:{registry['approval_path']}"
    )
    approval_result = subprocess.run(
        ["git", "show", approval_spec],
        cwd=project_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert approval_result.returncode == 0
    approval_bytes = approval_result.stdout
    assert hashlib.sha256(approval_bytes).hexdigest() == registry["approval_sha256"]
    assert approval_bytes.decode("utf-8") == (
        project_root / registry["approval_path"]
    ).read_text(encoding="utf-8")
    approval_blob = subprocess.run(
        [
            "git",
            "rev-parse",
            approval_spec,
        ],
        cwd=project_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    assert approval_blob.returncode == 0
    assert approval_blob.stdout.strip() == registry["approval_git_blob_sha1"]
    approval = json.loads(approval_bytes)
    assert approval["review"] == "contract_test_design_snapshot"
    assert approval["status"] == "approved"
    assert approval["reviewer"] == "SE"
    assert approval["reviewer_session_id"] == (
        "01a1e990-9cb5-7e61-9835-d3dd38d07c6d"
    )
    assert approval["approval_method"] == (
        "SE direct diff review and unsigned Git commit"
    )
    verify = subprocess.run(
        ["git", "verify-commit", approval_commit],
        cwd=project_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert verify.returncode != 0
    assert "and signed Git commit" not in approval["approval_method"]
    assert not (fixture_dir / "commit-aliases.json").is_file()
    integration_root = tmp_path / "content-addressed-history"
    integration_root.mkdir()

    def integration_git(*args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            ["git", *args],
            cwd=integration_root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )

    for args in (
        ("init", "-q"),
        ("config", "user.name", "Contract Test"),
        ("config", "user.email", "contract-test@example.invalid"),
        ("config", "core.autocrlf", "false"),
    ):
        integration_git(*args)
    relative_source = "docs/testing/interface-test-cases.yaml"
    integration_source = integration_root / relative_source
    integration_source.parent.mkdir(parents=True)
    integration_source.write_text("base: true\n", encoding="utf-8")
    integration_git("add", relative_source)
    integration_git("commit", "-q", "-m", "base")
    base_branch = integration_git("branch", "--show-current").stdout.decode().strip()
    integration_git("checkout", "-q", "-b", "source-snapshot")
    integration_source.write_text("approved: true\n", encoding="utf-8")
    integration_git("add", relative_source)
    integration_git("commit", "-q", "-m", "approved snapshot")
    original_integration = integration_git("rev-parse", "HEAD").stdout.decode().strip()
    integration_git("checkout", "-q", base_branch)
    integration_env = os.environ.copy()
    integration_env["GIT_COMMITTER_DATE"] = "2027-01-01T00:00:00Z"
    subprocess.run(
        ["git", "cherry-pick", original_integration],
        cwd=integration_root,
        env=integration_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    integrated = integration_git("rev-parse", "HEAD").stdout.decode().strip()
    assert integrated != original_integration
    assert not is_ancestor(integration_root, original_integration, integrated)
    integration_blob = git_blob_sha1(
        integration_root,
        original_integration,
        relative_source,
    )
    integration_sha256 = hashlib.sha256(
        git_show_bytes(integration_root, original_integration, relative_source)
    ).hexdigest()
    integration_fixtures = tmp_path / "content-addressed-fixtures"
    integration_reference = {
        "provenance": {
            "source_snapshot_commit": original_integration,
            "source_snapshot_path": relative_source,
            "source_snapshot_git_blob_sha1": integration_blob,
            "source_snapshot_sha256": integration_sha256,
        }
    }
    contract_helpers.write_json(
        integration_fixtures / "execution-evidence-manifest.json",
        integration_reference,
    )
    assert resolve_commit(
        integration_root,
        integration_fixtures,
        original_integration,
        "source_snapshot_commit",
        current_head=integrated,
    ) == integrated
    assert resolve_commit(
        integration_root,
        integration_fixtures,
        original_integration,
        "source_snapshot_commit",
        current_head=original_integration,
    ) == original_integration
    integration_source.write_text("decoy: true\n", encoding="utf-8")
    integration_git("add", relative_source)
    integration_git("commit", "-q", "-m", "approved snapshot")
    decoy = integration_git("rev-parse", "HEAD").stdout.decode().strip()
    assert resolve_commit(
        integration_root,
        integration_fixtures,
        original_integration,
        "source_snapshot_commit",
        current_head=decoy,
    ) == integrated
    integration_reference["provenance"]["source_snapshot_sha256"] = "0" * 64
    contract_helpers.write_json(
        integration_fixtures / "execution-evidence-manifest.json",
        integration_reference,
    )
    with pytest.raises(AssertionError, match="content-equivalent ancestor"):
        resolve_commit(
            integration_root,
            integration_fixtures,
            original_integration,
            "source_snapshot_commit",
            current_head=decoy,
        )
    with pytest.raises(AssertionError, match="does not support"):
        resolve_commit(
            project_root,
            fixture_dir,
            provenance["capture_base_commit"],
            "capture_head",
        )
    assert approval["source_snapshot_commit"] == (
        provenance["source_snapshot_commit"]
    )
    assert approval["source_snapshot_path"] == "docs/testing/interface-test-cases.yaml"
    assert approval["source_snapshot_sha256"] == registry["source_sha256"]
    assert approval["source_snapshot_git_blob_sha1"] == (
        registry["source_git_blob_sha1"]
    )
    assert approval["precedence_commit"] == provenance["precedence_commit"]
    assert approval["open_blockers"] == []
    precedence_bytes = git_show_bytes(
        project_root,
        precedence_commit,
        "docs/testing/interface-test-cases.yaml",
    )
    assert hashlib.sha256(precedence_bytes).hexdigest() == (
        registry["precedence_sha256"]
    )
    assert git_blob_sha1(
        project_root,
        precedence_commit,
        "docs/testing/interface-test-cases.yaml",
    ) == registry["precedence_git_blob_sha1"]
    for ancestor_commit in (
        precedence_commit,
        source_commit,
    ):
        ancestor = subprocess.run(
            [
                "git",
                "merge-base",
                "--is-ancestor",
                ancestor_commit,
                approval_commit,
            ],
            cwd=project_root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert ancestor.returncode == 0
    assert registry["working_tree_sha256"] == sha256_working_file(
        project_root,
        source_path,
    )
    assert registry["expectation_hashes"] == {
        "algorithm": "sha256-canonical-json-1.0",
        "parents": _expectation_sha256(expected_parent_snapshots),
        "variants": _expectation_sha256(expected_variant_snapshots),
    }
    execution_bindings = registry["execution_bindings"]
    fixture_generator_manifest = json.loads(
        (fixture_dir / "fixture-generator-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    for generator_ref in fixture_generator_manifest["generators"].values():
        generator_path, generator_name = generator_ref.split("::", 1)
        assert (project_root / generator_path).is_file()
        spec = importlib.util.spec_from_file_location(
            f"contract_generator_{generator_name}",
            project_root / generator_path,
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert callable(getattr(module, generator_name))
    assert execution_bindings["algorithm"] == "sha256-canonical-json-1.0"
    serialized_bindings = json.dumps(execution_bindings, sort_keys=True)
    for commit in provenance.values():
        assert commit not in serialized_bindings
    assert set(execution_bindings) == {
        "algorithm",
        "content_identity",
        "sha256",
        "cases",
    }
    assert execution_bindings["content_identity"] == {
        "source_sha256": registry["source_sha256"],
        "source_git_blob_sha1": registry["source_git_blob_sha1"],
        "approval_sha256": registry["approval_sha256"],
        "approval_git_blob_sha1": registry["approval_git_blob_sha1"],
        "precedence_sha256": registry["precedence_sha256"],
        "precedence_git_blob_sha1": registry["precedence_git_blob_sha1"],
        "expectation_hashes": registry["expectation_hashes"],
    }
    assert execution_bindings["sha256"] == _expectation_sha256(
        {
            "content_identity": execution_bindings["content_identity"],
            "cases": execution_bindings["cases"],
        }
    )
    binding_cases = {
        binding["contract_case_id"]: binding
        for binding in execution_bindings["cases"]
    }
    assert set(binding_cases) == expected_parents
    evidence_by_owner = {
        record["owner_id"]: record["evidence_node"]
        for record in registry["evidence_records"]
        if record["counted"]
    }
    binding_entries: list[dict[str, Any]] = []
    variant_binding_ids: set[str] = set()
    for case_id, binding in binding_cases.items():
        case = cases_by_id[case_id]
        parent_source_fixtures = _case_source_fixtures(case)
        assert binding["source_fixtures"] == parent_source_fixtures
        rows = _case_variant_rows(case)
        if case.get("variant_ids"):
            assert binding["direct_binding"] is None
            entries = binding["variant_bindings"]
            assert [entry["binding_id"] for entry in entries] == list(
                case["variant_ids"]
            )
            variant_binding_ids.update(entry["binding_id"] for entry in entries)
        else:
            assert binding["variant_bindings"] == []
            assert binding["direct_binding"] is not None
            entries = [binding["direct_binding"]]
        binding_entries.extend(entries)
        for entry in entries:
            binding_id = entry["binding_id"]
            source_argv = _source_argv_for_binding(case, binding_id)
            source_fixtures = _case_source_fixtures(case, binding_id)
            assert entry["source_argv"] == source_argv
            assert entry["source_fixtures"] == source_fixtures
            assert entry["expectation"] == case["expected"]
            assert entry["primary_observed"] is True
            source_interface_kind = case["interface_kind"]
            expected_observation_kind = (
                "public_cli"
                if source_interface_kind in {"public_cli", "public_cli_matrix"}
                else "internal_callable"
                if source_interface_kind == "internal_callable"
                else "static_contract"
            )
            assert entry["observation_kind"] == expected_observation_kind
            assert entry["observation_kind"] in {
                "public_cli",
                "internal_callable",
                "static_contract",
            }
            if entry["observation_kind"] == "public_cli":
                mapped_source = _replace_binding_tokens(
                    source_argv,
                    entry["token_rewrites"],
                )
                inserted, deleted = _alignment_parts(
                    mapped_source,
                    entry["actual_argv_template"],
                )
                assert deleted == []
                assert inserted == entry["additional_actual_args"]
                assert entry["actual_argv_template"]
                assert entry["actual_argv_template"][0] == "python"
                assert entry["actual_argv_template"][1].startswith("scripts/")
            else:
                assert entry["actual_argv_template"] == []
            call_sequence = entry["call_sequence"]
            assert call_sequence[0] == {
                "call_index": 0,
                "purpose": "primary",
                "strict_source": entry["observation_kind"] == "public_cli",
                "argv_template": entry["actual_argv_template"],
            }
            observation_calls = call_sequence[1:]
            assert observation_calls
            if observation_calls[-1]["call_index"] == "remaining":
                assert observation_calls == [{
                    "call_index": "remaining",
                    "purpose": "observation",
                    "strict_source": False,
                }]
            else:
                assert [
                    call["call_index"] for call in observation_calls
                ] == list(range(1, len(observation_calls) + 1))
                assert all(
                    call["purpose"] == "observation"
                    and isinstance(call.get("argv_template"), list)
                    for call in observation_calls
                )
            assert all(
                call["strict_source"] is False
                for call in call_sequence[1:]
            )
            assert entry["test_node"] == evidence_by_owner[binding_id]
            assert entry["fixture_generator"] in {
                "existing",
                "mixed",
                "not_applicable",
                f"runtime:{binding_id}",
            }
            descriptors = entry["actual_fixtures"]
            asserted_sources = {
                descriptor["source"]
                for descriptor in descriptors
                if descriptor["source"] not in {None, "<actual>"}
            }
            assert set(source_fixtures).issubset(asserted_sources)
            for descriptor in descriptors:
                assert descriptor["generator"] in {
                    "existing",
                        "runtime",
                }
                assert descriptor["generator_ref"] in (
                    fixture_generator_manifest["generators"].values()
                )
                actual_path = descriptor["path"]
                if descriptor["generator"] == "existing":
                    resolved = actual_path.replace(
                        "<fixture_dir>",
                        str(fixture_dir),
                    ).replace(
                        "<project_root>",
                        str(project_root),
                    )
                    assert (project_root / resolved).exists() or Path(resolved).exists()
                else:
                    assert (
                        "<tmp_path>" in actual_path
                        or "<fixture_dir>" in actual_path
                    )
                    assert descriptor["assertion"] in (
                        entry["generated_fixture_assertions"]
                    )
                    generator = load_generator(
                        descriptor["generator_ref"],
                        project_root,
                    )
                    materialized = generator(
                        descriptor,
                        fixture_dir=fixture_dir,
                        project_root=project_root,
                        tmp_path=tmp_path,
                    )
                    validate_materialized_fixture(
                        descriptor,
                        materialized,
                        fixture_dir=fixture_dir,
                        project_root=project_root,
                        tmp_path=tmp_path,
                    )
            if source_fixtures:
                assert entry["fixture_generator"] != "not_applicable"
    assert variant_binding_ids == expected_variants
    assert len(binding_entries) == 234
    entries_by_id = {
        entry["binding_id"]: entry
        for entry in binding_entries
    }
    common_010_argv = entries_by_id["TEST-COMMON-010"]["actual_argv_template"]
    assert "<tmp_path>/large-20000-input/design.yaml" in common_010_argv
    assert "<tmp_path>/large-20000-output" in common_010_argv
    common_016_argv = entries_by_id["TEST-COMMON-016-V01"][
        "actual_argv_template"
    ]
    assert "<tmp_path>/repo" in common_016_argv
    assert "<tmp_path>/TEST-COMMON-016-V01.json" in common_016_argv
    common_019_argv = entries_by_id["TEST-COMMON-019-V01"][
        "actual_argv_template"
    ]
    assert "<fixture_dir>/valid-implementation.yaml" in common_019_argv
    assert "<tmp_path>/repo" in common_019_argv
    assert "<tmp_path>/TEST-COMMON-019-V01" in common_019_argv
    assert registry["requirements"] == "requirements.txt"
    assert registry["requirements_sha256"] == sha256_working_file(
        project_root,
        project_root / "requirements.txt",
    )
    assert registry["requirements_lock"] == "requirements-lock.txt"
    assert registry["requirements_lock_sha256"] == sha256_working_file(
        project_root,
        project_root / "requirements-lock.txt",
    )
    assert {item["contract_case_id"] for item in registry["parents"]} == expected_parents
    assert {
        item["contract_case_id"] for item in registry["variants"]
    } == expected_variants
    assert registry["counts"]["parents"] == 127
    assert registry["counts"]["variants"] == 140
    assert registry["counts"]["collected_nodes"] == 258
    assert all(item["evidence_node"] for item in registry["variants"])
    evidence_records = registry["evidence_records"]
    evidence_nodes = [record["evidence_node"] for record in evidence_records]
    assert len(evidence_nodes) == 258
    assert len(set(evidence_nodes)) == 258
    collected_nodes = _collect_contract_nodes(project_root)
    registered_nodes = set(evidence_nodes)
    assert collected_nodes - registered_nodes == set()
    assert registered_nodes - collected_nodes == set()
    assert len(collected_nodes) == registry["counts"]["collected_nodes"]

    assert len({
        (record["owner_kind"], record["owner_id"])
        for record in evidence_records
        if record["counted"]
    }) == 234
    counted_owner_ids = {
        record["owner_id"]
        for record in evidence_records
        if record["counted"]
    }
    assert len(counted_owner_ids) == 234

    counted_records = [
        record for record in evidence_records if record["counted"]
    ]
    counted_owners = [
        (record["owner_kind"], record["owner_id"])
        for record in counted_records
    ]
    assert len(counted_owners) == len(set(counted_owners))

    variants_by_parent: dict[str, set[str]] = {}
    for item in registry["variants"]:
        variants_by_parent.setdefault(item["parent_id"], set()).add(
            item["contract_case_id"]
        )
    for item in registry["parents"]:
        if item["evidence_mode"] == "variants":
            assert item["direct_evidence_node"] is None
            assert set(item["variant_ids"]) == variants_by_parent[item["contract_case_id"]]
        else:
            assert item["evidence_mode"] == "direct"
            assert item["direct_evidence_node"] in evidence_nodes
    direct_records = {
        record["owner_id"]: record["evidence_node"]
        for record in counted_records
        if record["owner_kind"] == "parent"
    }
    direct_nodes = {
        item["contract_case_id"]: item["direct_evidence_node"]
        for item in registry["parents"]
        if item["evidence_mode"] == "direct"
    }
    assert direct_records == direct_nodes
    variant_records = {
        record["owner_id"]: record["evidence_node"]
        for record in counted_records
        if record["owner_kind"] == "variant"
    }
    variant_nodes = {
        item["contract_case_id"]: item["evidence_node"]
        for item in registry["variants"]
    }
    assert variant_records == variant_nodes
    schema_005 = next(
        item
        for item in registry["parents"]
        if item["contract_case_id"] == "TEST-SCHEMA-005"
    )
    assert schema_005["evidence_mode"] == "direct"
    assert "[TEST-SCHEMA-005]" in schema_005["direct_evidence_node"]
    assert all(
        f"TEST-SCHEMA-{number:03d}" not in schema_005["direct_evidence_node"]
        for number in range(6, 31)
    )
    direct_parent_ids = {
        item["contract_case_id"]
        for item in registry["parents"]
        if item["evidence_mode"] == "direct"
    }
    assert counted_owner_ids == direct_parent_ids | expected_variants
    assert len(registry["auxiliary"]) == 24
    assert all(item["counted"] is False for item in registry["auxiliary"])


def _walk_refs(value: Any) -> list[str]:
    refs: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "$ref" and isinstance(child, str):
                refs.append(child)
            refs.extend(_walk_refs(child))
    elif isinstance(value, list):
        for child in value:
            refs.extend(_walk_refs(child))
    return refs


def _duplicate_complete_workflow_artifact(document: dict[str, Any]) -> None:
    first = deepcopy(WORKFLOW_ARTIFACT_TEMPLATE)
    first["artifact_id"] = "ART-DUP"
    second = deepcopy(WORKFLOW_ARTIFACT_TEMPLATE)
    second["artifact_id"] = "ART-DUP"
    second["status"] = "superseded"
    document["artifacts"].extend([first, second])


def _resolve_pointer(document: Any, pointer: str) -> Any:
    if pointer in {"", "#"}:
        return document
    fragment = pointer[1:] if pointer.startswith("#") else pointer
    if not fragment.startswith("/"):
        raise KeyError(pointer)
    current = document
    for raw_part in fragment[1:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            current = current[int(part)]
        elif isinstance(current, dict):
            current = current[part]
        else:
            raise KeyError(pointer)
    return current


def _json_pointer(parts: Any) -> str:
    escaped = [
        str(part).replace("~", "~0").replace("/", "~1")
        for part in parts
    ]
    return "/" + "/".join(escaped) if escaped else ""


def _mutated_path(
    source: Path,
    destination: Path,
    mutate: Callable[[dict[str, Any]], None] | None,
    helpers: Any,
) -> Path:
    if mutate is None:
        return source
    if source.suffix == ".json":
        document = json.loads(source.read_text(encoding="utf-8"))
        mutate(document)
        return helpers.write_json(destination, document)
    return helpers.mutated_yaml(source, destination, mutate)


def _run_validate(
    run_cli: Any,
    kind: str,
    path: Path,
    *extra: str,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Any:
    return run_cli(
        "validate_handoff.py",
        ["--kind", kind, "--input", str(path), *extra],
        cwd=cwd,
        env=env,
    )


def _assert_schema_scenario(
    result: Any,
    expected_exit: int,
    expected_error: str | None,
    expected_paths: tuple[str, ...],
    helpers: Any,
) -> dict[str, Any] | None:
    if expected_exit == 0:
        assert result.returncode == 0, (
            f"expected success, got {result.returncode}; "
            f"stdout={result.stdout_text!r}; stderr={result.stderr_text!r}"
        )
        payload = helpers.assert_cli_json(result)
        assert payload["status"] in {"ok", "partial"}
        assert payload["errors"] == []
        return payload

    assert expected_error is not None
    payload = helpers.assert_cli_error(result, expected_exit, expected_error)
    if expected_paths:
        helpers.assert_error_paths(payload, expected_paths)
    return payload


def _assert_duplicate_artifact_evidence(payload: dict[str, Any]) -> None:
    evidence_items = [
        evidence
        for error in payload["errors"]
        if error.get("type") == "input_blocker"
        for evidence in error.get("evidence", [])
        if isinstance(evidence, dict)
    ]
    assert any(
        evidence.get("artifact_id") == "ART-DUP"
        and evidence.get("duplicate_group_count") == 1
        for evidence in evidence_items
    ), f"missing structured duplicate evidence: {evidence_items!r}"


def test_contract_fixture_manifest_and_frozen_bindings_are_statically_valid(
    project_root: Path,
    fixture_dir: Path,
    schema_catalog: dict[str, Any],
    contract_helpers: Any,
    read_probe: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.contracts import capture_observations as capture_module

    capture_mode = capture_module.capture_is_active()
    if capture_mode:
        assert os.environ["CONTRACT_CAPTURE_IN_PROGRESS"] == "1"

        def reject_recursive_capture(*args: Any, **kwargs: Any) -> None:
            raise AssertionError("static fixture node started a nested capture")

        monkeypatch.setattr(capture_module, "capture", reject_recursive_capture)
    capture_module.ensure_current_capture(project_root, fixture_dir)
    parsed: dict[str, Any] = {}
    for path in sorted(fixture_dir.iterdir()):
        if not path.is_file() or path.suffix not in {".yaml", ".yml", ".json"}:
            continue
        if path.suffix == ".json":
            parsed[path.name] = json.loads(path.read_text(encoding="utf-8"))
        else:
            parsed[path.name] = contract_helpers.load_yaml(path)

    names = [
        name
        for category_items in schema_catalog["categories"].values()
        for name in category_items
    ]
    assert schema_catalog["expected_count"] == 23
    assert len(names) == 23
    assert len(set(names)) == 23
    assert len(schema_catalog["categories"]["primary_contract"]) == 7
    assert len(schema_catalog["categories"]["public_auxiliary"]) == 14
    assert len(schema_catalog["categories"]["internal_model"]) == 2

    from tests.contracts.capture_observations import (
        _classify_failure_text,
        capture_fingerprint,
        classify_pytest_junit,
        seal_capture_metadata,
        validate_capture_head,
        validate_capture_metadata,
        validate_captured_at,
        validate_observation_completeness,
    )

    capture_metadata = parsed["capture-metadata.json"]
    if not capture_mode:
        assert capture_metadata["selection"] == "tests/contracts"
        assert capture_metadata["pytest_command"] == [
            ".venv/Scripts/python.exe",
            "-B",
            "-m",
            "pytest",
            "tests/contracts",
            "-q",
            "-p",
            "no:cacheprovider",
            "--tb=no",
            "--junitxml=<capture_junit.xml>",
        ]
        assert capture_metadata["head_at_capture"] == (
            capture_metadata["capture_base_commit"]
        )
        assert capture_metadata["capture_fingerprint_sha256"] == (
            capture_fingerprint(capture_metadata)
        )
    observations = (
        fixture_dir / "execution-observations.jsonl"
    ).read_bytes()
    observation_records = [
        json.loads(line)
        for line in observations.decode("utf-8").splitlines()
        if line.strip()
    ]
    observation_summary = validate_observation_completeness(
        project_root,
        fixture_dir,
        observations,
    )
    assert observation_summary == {
        "expected_nodes": 234,
        "public_nodes": 221,
        "test_nodes": 13,
        "records": len(observation_records),
    }
    assert len(observation_records) == 234 + sum(
        record.get("purpose") == "observation"
        for record in observation_records
    )
    matrix_records = [
        record
        for record in observation_records
        if (
            "[TEST-COMMON-001-" in record["test_node"]
            or "[TEST-COMMON-002-" in record["test_node"]
        )
    ]
    assert len(matrix_records) == 34
    assert all(
        record["observation_kind"] == "public_cli"
        and record["argv"]
        and record["argv"][0] == "python"
        and record["argv"][1].startswith("scripts/")
        for record in matrix_records
    )
    missing_observation = [
        record
        for record in observation_records
        if record is not matrix_records[0]
    ]
    with pytest.raises(AssertionError, match="observation node set mismatch"):
        validate_observation_completeness(
            project_root,
            fixture_dir,
            "".join(
                json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
                for record in missing_observation
            ).encode("utf-8"),
        )
    empty_argv = deepcopy(observation_records)
    next(
        record
        for record in empty_argv
        if "[TEST-COMMON-001-" in record["test_node"]
    )["argv"] = []
    with pytest.raises(AssertionError, match="argv is incomplete"):
        validate_observation_completeness(
            project_root,
            fixture_dir,
            "".join(
                json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
                for record in empty_argv
            ).encode("utf-8"),
        )

    evidence_manifest = json.loads(
        (fixture_dir / "execution-evidence-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    auxiliary_nodes = [
        item["evidence_node"]
        for item in evidence_manifest["auxiliary"]
        if item.get("required", True)
    ]

    def write_junit(
        path: Path,
        *,
        cli_message: str,
        cli_passes: bool = False,
        module_failures: bool = True,
        module_name: str = "autotest_workflow",
    ) -> Path:
        suite = ET.Element("testsuite")
        testcases: list[ET.Element] = []
        for node in auxiliary_nodes:
            file_name, node_name = node.split("::", 1)
            testcase = ET.SubElement(
                suite,
                "testcase",
                classname=file_name.removesuffix(".py").replace("/", "."),
                file=file_name,
                name=node_name,
            )
            if module_failures and "test_internal_" in node:
                ET.SubElement(
                    testcase,
                    "failure",
                    message=(
                        "ModuleNotFoundError: No module named "
                        f"'{module_name}'"
                    ),
                )
            testcases.append(testcase)
        public_file = "tests/contracts/test_public_cli_protocol.py"
        public_case = ET.SubElement(
            suite,
            "testcase",
            classname=(
                "tests.contracts.test_public_cli_protocol"
            ),
            file=public_file,
            name="test_expected_red",
        )
        if not cli_passes:
            ET.SubElement(public_case, "failure", message=cli_message)
        testcases.append(public_case)
        suite.set("tests", str(len(testcases)))
        suite.set(
            "failures",
            str(
                sum(
                    testcase.find("failure") is not None
                    for testcase in testcases
                )
            ),
        )
        suite.set("errors", "0")
        suite.set("skipped", "0")
        path.write_bytes(
            ET.tostring(suite, encoding="utf-8", xml_declaration=True)
        )
        return path

    allowed_junit = write_junit(
        tmp_path / "allowed-capture.xml",
        cli_message=(
            "RED: production CLI is missing: "
            r"C:\worktree\scripts\validate_handoff.py"
        ),
    )
    allowed_summary = classify_pytest_junit(
        allowed_junit,
        fixture_dir,
        expected_test_count=len(auxiliary_nodes) + 1,
    )
    assert allowed_summary == {
        "status": "expected_red",
        "tests": len(auxiliary_nodes) + 1,
        "passed": 3,
        "failed": len(auxiliary_nodes) - 2,
        "errors": 0,
        "skipped": 0,
        "production_cli_missing": 1,
        "production_schema_missing": 0,
        "production_module_missing": 4,
        "unclassified_failures": 0,
        "required_auxiliary_passed": 3,
    }
    for module_name in (
        "autotest_workflow",
        "autotest_workflow.verification",
        "autotest_workflow.verification.normalize",
        "autotest_workflow.install",
        "autotest_workflow.workflow.orchestrator",
        "autotest_workflow.cli",
        "autotest_workflow.adapters.serial",
    ):
        assert _classify_failure_text(
            "ModuleNotFoundError: No module named "
            f"'{module_name}'"
        ) == "production_module_missing"
    for failure_text in (
        "ModuleNotFoundError: No module named 'autotest_workflow_missing'",
        "ModuleNotFoundError: No module named 'tests.autotest_workflow'",
        "ModuleNotFoundError: No module named 'tests.contracts.fixture_helper'",
        "ModuleNotFoundError: No module named 'yaml'",
        "ModuleNotFoundError: No module named 'jsonschema'",
        "FileNotFoundError: tests/fixtures/contracts/missing.yaml",
        "AssertionError: fixture is invalid",
        "AssertionError: No module named 'autotest_workflow.verification'",
    ):
        assert _classify_failure_text(failure_text) == "unclassified"
    submodule_junit = write_junit(
        tmp_path / "allowed-submodule-capture.xml",
        cli_message=(
            "RED: production CLI is missing: "
            r"C:\worktree\scripts\validate_handoff.py"
        ),
        module_name="autotest_workflow.verification",
    )
    assert classify_pytest_junit(
        submodule_junit,
        fixture_dir,
        expected_test_count=len(auxiliary_nodes) + 1,
    )["production_module_missing"] == 4
    test_module_junit = write_junit(
        tmp_path / "invalid-test-module-capture.xml",
        cli_message=(
            "RED: production CLI is missing: "
            r"C:\worktree\scripts\validate_handoff.py"
        ),
        module_name="tests.contracts.fixture_helper",
    )
    with pytest.raises(AssertionError, match="unclassified pytest failure"):
        classify_pytest_junit(
            test_module_junit,
            fixture_dir,
            expected_test_count=len(auxiliary_nodes) + 1,
        )
    invalid_junit = write_junit(
        tmp_path / "invalid-capture.xml",
        cli_message="AssertionError: fixture is invalid",
    )
    with pytest.raises(AssertionError, match="unclassified pytest failure"):
        classify_pytest_junit(
            invalid_junit,
            fixture_dir,
            expected_test_count=len(auxiliary_nodes) + 1,
        )
    green_junit = write_junit(
        tmp_path / "green-capture.xml",
        cli_message="",
        cli_passes=True,
        module_failures=False,
    )
    assert classify_pytest_junit(
        green_junit,
        fixture_dir,
        expected_test_count=len(auxiliary_nodes) + 1,
    )["status"] == "green"

    current_head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    ).stdout.strip()
    parent_head = subprocess.run(
        ["git", "rev-parse", "HEAD~1"],
        cwd=project_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    ).stdout.strip()
    grandparent_head = subprocess.run(
        ["git", "rev-parse", "HEAD~2"],
        cwd=project_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    ).stdout.strip()
    validate_capture_head(project_root, current_head, current_head)
    validate_capture_head(project_root, parent_head, current_head)
    with pytest.raises(AssertionError, match="HEAD or HEAD~1"):
        validate_capture_head(project_root, grandparent_head, current_head)

    source_revision = evidence_manifest["provenance"][
        "source_snapshot_commit"
    ]
    captured_at = datetime.now(timezone.utc)
    captured_at_text = captured_at.isoformat()
    validate_captured_at(
        project_root,
        captured_at_text,
        source_revision,
        current_head,
    )
    source_time = datetime.fromisoformat(
        subprocess.run(
            [
                "git",
                "show",
                "-s",
                "--format=%cI",
                source_revision,
            ],
            cwd=project_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=True,
        ).stdout.strip()
    )
    with pytest.raises(AssertionError, match="earlier than source revision"):
        validate_captured_at(
            project_root,
            (
                source_time
                - timedelta(seconds=1)
            ).isoformat(),
            source_revision,
            current_head,
        )
    assert captured_at <= datetime.now(timezone.utc)

    helper_metadata = {
        "schema_version": "2.0",
        "selection": "tests/contracts",
        "pytest_command": [
            ".venv/Scripts/python.exe",
            "-B",
            "-m",
            "pytest",
            "tests/contracts",
            "-q",
            "-p",
            "no:cacheprovider",
            "--tb=no",
            "--junitxml=<capture_junit.xml>",
        ],
        "capture_base_commit": current_head,
        "head_at_capture": current_head,
        "captured_at": captured_at_text,
        "pytest_returncode": 1,
        "pytest_stdout_sha256": "a" * 64,
        "pytest_stderr_sha256": "b" * 64,
        "pytest_stdout_hash_mode": (
            "sha256-canonical-pytest-output-1.0"
        ),
        "pytest_stderr_hash_mode": (
            "sha256-canonical-pytest-output-1.0"
        ),
        "pytest_classification": allowed_summary,
        "observations_sha256": capture_metadata[
            "observations_sha256"
        ],
        "mutations_sha256": capture_metadata["mutations_sha256"],
        "collect_inventory_sha256": capture_metadata[
            "collect_inventory_sha256"
        ],
    }
    sealed_metadata = seal_capture_metadata(helper_metadata)
    validate_capture_metadata(
        project_root,
        fixture_dir,
        sealed_metadata,
        deepcopy(sealed_metadata),
        current_head=current_head,
    )
    if not capture_mode:
        validate_capture_metadata(
            project_root,
            fixture_dir,
            capture_metadata,
            deepcopy(capture_metadata),
            current_head=current_head,
        )
    stale_head_metadata = deepcopy(sealed_metadata)
    stale_head_metadata["head_at_capture"] = grandparent_head
    stale_head_metadata["capture_base_commit"] = grandparent_head
    stale_head_metadata = seal_capture_metadata(stale_head_metadata)
    with pytest.raises(AssertionError, match="HEAD or HEAD~1"):
        validate_capture_metadata(
            project_root,
            fixture_dir,
            stale_head_metadata,
            deepcopy(stale_head_metadata),
            current_head=current_head,
        )
    changed_output = deepcopy(sealed_metadata)
    changed_output["pytest_stdout_sha256"] = "0" * 64
    changed_output = seal_capture_metadata(changed_output)
    with pytest.raises(AssertionError, match="pytest_stdout_sha256"):
        validate_capture_metadata(
            project_root,
            fixture_dir,
            sealed_metadata,
            changed_output,
            current_head=current_head,
        )
    changed_manifest = deepcopy(sealed_metadata)
    changed_manifest["capture_manifest"]["pytest_returncode"] = 2
    with pytest.raises(AssertionError, match="manifest fingerprint"):
        validate_capture_metadata(
            project_root,
            fixture_dir,
            changed_manifest,
            deepcopy(sealed_metadata),
            current_head=current_head,
        )

    for design_name in (
        "valid-design.yaml",
        "draft-design.yaml",
        "invalid-missing-success.yaml",
        "common-positive.yaml",
        "invalid-mixed-business-schema.yaml",
    ):
        design = parsed[design_name]
        artifact = design["artifacts"][0]
        source = fixture_dir / artifact["source_test_cases_path"]
        source_document = contract_helpers.load_yaml(source)
        source_sha256 = sha256_working_file(project_root, source)
        assert artifact["sha256"] == source_sha256
        assert artifact["source_test_cases_sha256"] == source_sha256
        assert artifact["source_test_cases_semantic_sha256"] == (
            contract_helpers.semantic_sha256(source_document)
        )
        assert design["test_cases"] == source_document["test_cases"]

    run = parsed["valid-workflow-run.yaml"]
    active_artifacts = [
        artifact
        for artifact in run["artifacts"]
        if artifact["artifact_id"] == "ART-ACCEPTANCE-MATRIX"
        and artifact["status"] == "active"
    ]
    assert len(active_artifacts) == 1
    active_artifact = active_artifacts[0]
    acceptance_sha256 = sha256_working_file(
        project_root,
        fixture_dir / "valid-acceptance-matrix.json",
    )
    assert active_artifact["source_sha256"] == acceptance_sha256
    assert active_artifact["sha256"] == acceptance_sha256
    assert active_artifact["semantic_sha256"] == (
        contract_helpers.semantic_sha256(
            parsed["valid-acceptance-matrix.json"]
        )
    )
    crlf_root = tmp_path / "crlf-reference-repository"
    crlf_root.mkdir()
    for args in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Contract Test"],
        ["git", "config", "user.email", "contract-test@example.invalid"],
        ["git", "config", "core.autocrlf", "false"],
    ):
        subprocess.run(
            args,
            cwd=crlf_root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
    crlf_reference = crlf_root / "reference.yaml"
    crlf_reference.write_bytes(b"name: reference\nvalue: 1\n")
    subprocess.run(
        ["git", "add", "reference.yaml"],
        cwd=crlf_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    subprocess.run(
        ["git", "commit", "-q", "-m", "reference"],
        cwd=crlf_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    subprocess.run(
        ["git", "config", "core.autocrlf", "true"],
        cwd=crlf_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    crlf_reference.write_bytes(b"name: reference\r\nvalue: 1\r\n")
    committed_reference = git_show_bytes(
        crlf_root,
        "HEAD",
        "reference.yaml",
    )
    assert crlf_reference.read_bytes() != committed_reference
    assert sha256_working_file(crlf_root, crlf_reference) == (
        hashlib.sha256(committed_reference).hexdigest()
    )
    runtime_fixture = crlf_root / "runtime.yaml"
    runtime_fixture.write_bytes(b"name: runtime\r\nvalue: 2\r\n")
    assert sha256_working_file(crlf_root, runtime_fixture) == (
        hashlib.sha256(runtime_fixture.read_bytes()).hexdigest()
    )
    first_review = parsed["valid-review-evidence.yaml"]
    second_review = parsed["valid-review-evidence-second.yaml"]
    assert second_review["previous_review_id"] == first_review["review_id"]
    se_agents = [
        agent
        for agent in run["agents"]
        if agent["role"] == "SE"
    ]
    assert len(se_agents) == 1
    for review in (first_review, second_review):
        assert review["run_id"] == run["run_id"]
        assert review["reviewer_session_id"] == se_agents[0]["agent_id"]
        assert review["source_revision"] == run["source_control"]["revision"]
        assert review["reviewed_artifacts"][0]["artifact_id"] == (
            "ART-ACCEPTANCE-MATRIX"
        )
        assert review["reviewed_artifacts"][0]["sha256"] == (
            active_artifact["sha256"]
        )

    device_authorization = parsed["valid-authorization.yaml"]
    release_authorization = parsed["valid-release-authorization.yaml"]
    assert device_authorization["action"] == "device_execution"
    assert device_authorization["targets"] == ["device://contract-fixture"]
    assert device_authorization["scope"]["release_approver"] is None
    assert release_authorization["action"] == "release_gate"
    assert release_authorization["targets"] == [f"run://{run['run_id']}"]
    assert release_authorization["scope"]["release_approver"] == "SE-RELEASER"
    assert release_authorization["reference"] == (
        f"docs/reviews/release-authorization-{run['run_id']}.json"
    )
    for authorization in (device_authorization, release_authorization):
        assert datetime.fromisoformat(
            authorization["expires_at"].replace("Z", "+00:00")
        ) > datetime.now(timezone.utc)
        assert not any(
            key in authorization
            for key in ("password", "secret", "token", "api_key")
        )

    mixed_design = parsed["invalid-mixed-business-schema.yaml"]
    mixed_case = mixed_design["test_cases"][0]
    assert not isinstance(mixed_case["target_object"], dict)
    assert not isinstance(mixed_case["actions"], list)
    assert mixed_case["success_criteria"] == []

    probe_targets = {
        "read_text": tmp_path / "read-probe-read-text.txt",
        "read_bytes": tmp_path / "read-probe-read-bytes.txt",
        "builtin_open": tmp_path / "read-probe-builtin-open.txt",
        "os_open": tmp_path / "read-probe-os-open.txt",
    }
    for target in probe_targets.values():
        target.write_text("probe\n", encoding="utf-8")
    before = {
        name: contract_helpers.sha256_file(target)
        for name, target in probe_targets.items()
    }
    probe = read_probe("sitecustomize-self-test")
    child_env = os.environ.copy()
    child_env.update(probe.env)
    system_command = "exit 0"
    spawn_args = [sys.executable, "-B", "-c", "pass"]
    if os.name == "nt":
        # The Windows CRT reparses the command line built from these argv tokens.
        spawn_args = [
            subprocess.list2cmdline([argument]) for argument in spawn_args
        ]
    child_code = (
        "import os, subprocess, sys; from pathlib import Path; "
        f"Path({str(probe_targets['read_text'])!r}).read_text(encoding='utf-8'); "
        f"Path({str(probe_targets['read_bytes'])!r}).read_bytes(); "
        f"open({str(probe_targets['builtin_open'])!r}, 'rb').read(); "
        f"fd = os.open({str(probe_targets['os_open'])!r}, os.O_RDONLY); "
        "os.read(fd, 1); os.close(fd); "
        "popen = subprocess.Popen([sys.executable, '-B', '-c', 'pass']); "
        "assert popen.wait() == 0; "
        f"assert os.system({system_command!r}) == 0; "
        f"assert os.spawnv(os.P_WAIT, sys.executable, {spawn_args!r}) == 0"
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            child_code,
        ],
        cwd=project_root,
        env=child_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, (
        f"read probe self-test failed: stdout={completed.stdout!r}; "
        f"stderr={completed.stderr!r}"
    )
    assert probe.log_path.is_file()
    assert {
        name: probe.read_count(target) > 0
        for name, target in probe_targets.items()
    } == {
        name: True
        for name in probe_targets
    }
    process_operations = {
        event["operation"]
        for event in probe.native_processes()
    }
    assert {
        "subprocess.Popen",
        "os.system",
        "os.spawnv",
    } <= process_operations
    assert {
        name: contract_helpers.sha256_file(target)
        for name, target in probe_targets.items()
    } == before

    registry = json.loads(
        (fixture_dir / "contract-case-registry.json").read_text(
            encoding="utf-8"
        )
    )
    manifest = json.loads(
        (fixture_dir / "fixture-generator-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    registered_generators = set(manifest["generators"].values())
    runtime_descriptors = 0
    for parent in registry["execution_bindings"]["cases"]:
        entries = (
            [parent["direct_binding"]]
            if parent["direct_binding"] is not None
            else parent["variant_bindings"]
        )
        for entry in entries:
            local_tmp = tmp_path / entry["binding_id"]
            for descriptor in entry["actual_fixtures"]:
                assert descriptor["generator_ref"] in registered_generators
                generator = load_generator(
                    descriptor["generator_ref"],
                    project_root,
                )
                materialized = generator(
                    descriptor,
                    fixture_dir=fixture_dir,
                    project_root=project_root,
                    tmp_path=local_tmp,
                )
                validate_materialized_fixture(
                    descriptor,
                    materialized,
                    fixture_dir=fixture_dir,
                    project_root=project_root,
                    tmp_path=local_tmp,
                )
                if descriptor["generator"] == "runtime":
                    runtime_descriptors += 1
                if descriptor["path"] in entry["actual_argv_template"]:
                    assert Path(materialized["path"]).resolve() in {
                        Path(
                            value.replace("<tmp_path>", str(local_tmp))
                        .replace("<fixture_dir>", str(fixture_dir))
                        .replace("<project_root>", str(project_root))
                        ).resolve()
                        for value in entry["actual_argv_template"]
                        if not value.startswith("--")
                    }
    assert runtime_descriptors > 0
    assert {
        rule["template"]
        for rule in manifest["binding_fixtures"]["TEST-COMMON-007-V01"]
    } == {"runtime/infra-toolchain-missing.json"}
    assert {
        rule["template"]
        for rule in manifest["binding_fixtures"]["TEST-COMMON-007-V02"]
    } == {"runtime/product-failed.json"}
    assert {
        rule["template"]
        for rule in manifest["binding_fixtures"]["TEST-COMMON-007-V03"]
    } == {"runtime/test-failed.json"}
    assert {
        rule["structure"]
        for rule in manifest["binding_fixtures"]["TEST-COMMON-016-V01"]
    } == {"git_repository"}
    assert {
        rule["template"]
        for rule in manifest["binding_fixtures"]["TEST-COMMON-019-V01"]
        if rule.get("template")
    } == {"valid-implementation.yaml"}

    mutation_records = parsed["fixture-mutations.json"]
    assert mutation_records
    assert {
        record["binding_id"]
        for record in mutation_records
    } >= {
        "TEST-COMMON-002-V02",
        "TEST-COMMON-005",
        "TEST-SCHEMA-010-V01",
        "TEST-VALIDATE-004-V01",
        "TEST-VALIDATE-004-V02",
        "TEST-VALIDATE-004-V03",
    }
    for record in mutation_records:
        mutation = record["mutation"]
        assert mutation["function"] == (
            "tests/contracts/fixture_runtime.py::apply_patch_operations"
        )
        assert isinstance(mutation["operations"], list)
        assert len(mutation["final_sha256"]) == 64
        assert mutation["final_sha256_policy"] in {
            "fixed",
            "resolved_at_runtime",
        }
        assert (fixture_dir / record["template"]).is_file()
    registered_mutations = {
        (
            entry["binding_id"],
            descriptor["source"],
            descriptor["mutation"]["final_sha256"],
        )
        for parent in registry["execution_bindings"]["cases"]
        for entry in (
            [parent["direct_binding"]]
            if parent["direct_binding"] is not None
            else parent["variant_bindings"]
        )
        for descriptor in entry["actual_fixtures"]
        if isinstance(descriptor.get("mutation"), dict)
    }
    captured_mutations = {
        (
            record["binding_id"],
            record["source"],
            record["mutation"]["final_sha256"],
        )
        for record in mutation_records
    }
    assert captured_mutations == registered_mutations
    assert len(captured_mutations) == len(registered_mutations)
    for parent in registry["execution_bindings"]["cases"]:
        entries = (
            [parent["direct_binding"]]
            if parent["direct_binding"] is not None
            else parent["variant_bindings"]
        )
        for entry in entries:
            for descriptor in entry["actual_fixtures"]:
                mutation = descriptor["mutation"]
                if not isinstance(mutation, dict):
                    continue
                assert descriptor["expected_sha256"] == (
                    mutation["final_sha256"]
                )
                assert descriptor["assertion"]["final_sha256"] == (
                    mutation["final_sha256"]
                )

    if not capture_mode:
        tampered_metadata_dir = tmp_path / "tampered-capture-metadata"
        shutil.copytree(fixture_dir, tampered_metadata_dir)
        tampered_metadata_path = (
            tampered_metadata_dir / "capture-metadata.json"
        )
        tampered_metadata = json.loads(
            tampered_metadata_path.read_text(encoding="utf-8")
        )
        tampered_metadata["captured_at"] = "2000-01-01T00:00:00Z"
        tampered_metadata_path.write_text(
            json.dumps(
                tampered_metadata,
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        metadata_check = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "tests.contracts.registry_generator",
                "--check",
                "--fixture-dir",
                str(tampered_metadata_dir),
            ],
            cwd=project_root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert metadata_check.returncode != 0
        assert (
            b"capture manifest" in metadata_check.stderr
            or b"not reproducible" in metadata_check.stderr
        )

        tampered_mutation_dir = tmp_path / "tampered-final-mutation"
        shutil.copytree(fixture_dir, tampered_mutation_dir)
        tampered_mutation_path = (
            tampered_mutation_dir / "fixture-mutations.json"
        )
        tampered_mutations = json.loads(
            tampered_mutation_path.read_text(encoding="utf-8")
        )
        fixed = next(
            record
            for record in tampered_mutations
            if record["mutation"]["final_sha256_policy"] == "fixed"
        )
        fixed["mutation"]["final_sha256"] = "0" * 64
        tampered_mutation_path.write_text(
            json.dumps(
                tampered_mutations,
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        fixture_check = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "tests.contracts.registry_generator",
                "--check",
                "--fixture-dir",
                str(tampered_mutation_dir),
            ],
            cwd=project_root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert fixture_check.returncode != 0


def test_schema_001_exactly_23_schemas_load_and_meta_validate(
    project_root: Path,
    schema_catalog: dict[str, Any],
    contract_helpers: Any,
) -> None:
    schema_repository = contract_helpers.get_schema_repository(project_root)
    expected = {
        name
        for category_items in schema_catalog["categories"].values()
        for name in category_items
    }
    assert set(schema_repository.documents) == expected
    assert len(schema_repository.documents) == 23

    invalid: list[str] = []
    for filename in sorted(expected):
        document = schema_repository.documents[filename]
        try:
            assert document["$schema"].endswith("2020-12/schema")
            assert isinstance(document["$id"], str) and document["$id"]
            Draft202012Validator.check_schema(document)
        except Exception as exc:
            invalid.append(f"{filename}: {exc}")
    assert invalid == []


def test_schema_002_catalog_classification_and_local_refs_are_closed(
    project_root: Path,
    schema_catalog: dict[str, Any],
    contract_helpers: Any,
) -> None:
    schema_repository = contract_helpers.get_schema_repository(project_root)
    category_for: dict[str, str] = {}
    for category, filenames in schema_catalog["categories"].items():
        for filename in filenames:
            category_for[filename] = category
    unresolved: list[str] = []
    external: list[str] = []
    for filename in category_for:
        document = schema_repository.documents[filename]
        base_uri = document["$id"]
        resolver = schema_repository.registry.resolver(base_uri)
        for ref in _walk_refs(document):
            if ref.startswith(("http://", "https://")):
                external.append(f"{filename}: {ref}")
                continue
            try:
                resolver.lookup(ref)
            except Exception as exc:
                if isinstance(exc, NoSuchResource):
                    unresolved.append(f"{filename}: {ref}")
                else:
                    unresolved.append(f"{filename}: {ref}: {exc}")
            if ref_file := ref.partition("#")[0]:
                if Path(urlparse(ref_file).path).name not in schema_repository.documents:
                    unresolved.append(f"{filename}: missing {ref_file}")
            fragment = ref.partition("#")[2]
            if fragment and fragment.startswith("/"):
                target_name = Path(
                    urlparse(ref.partition("#")[0]).path
                ).name or filename
                if target_name in schema_repository.documents:
                    try:
                        _resolve_pointer(schema_repository.documents[target_name], f"#{fragment}")
                    except (KeyError, IndexError, ValueError):
                        unresolved.append(f"{filename}: {ref}")

    assert list(category_for.values()).count("primary_contract") == 7
    assert list(category_for.values()).count("public_auxiliary") == 14
    assert list(category_for.values()).count("internal_model") == 2
    assert unresolved == []
    assert external == []


def test_schema_003_common_schema_refs_resolve_for_positive_fixture(
    project_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-SCHEMA-003")
    positive_path = binding.resolve_fixture(
        "tests/fixtures/contracts/schema/common-positive.yaml",
        tmp_path,
    )
    schema_repository = contract_helpers.get_schema_repository(project_root)
    common = schema_repository.documents["common-1.0.schema.json"]
    design_schema = schema_repository.documents["design-interface-1.0.schema.json"]
    positive = yaml.safe_load(positive_path.read_text(encoding="utf-8"))

    assert "$defs" in common
    schema_repository.validate("design-interface-1.0.schema.json", positive)
    resolver = schema_repository.registry.resolver(
        design_schema["$id"]
    )
    common_refs = [
        ref for ref in _walk_refs(design_schema)
        if "common-1.0.schema.json" in ref
    ]
    assert common_refs
    for ref in common_refs:
        resolver.lookup(ref)


def test_schema_004_common_negative_fixture_is_rejected_without_output(
    project_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-SCHEMA-004")
    positive_path = binding.resolve_fixture(
        "tests/fixtures/contracts/schema/common-positive.yaml",
        tmp_path,
    )
    negative_path = binding.resolve_fixture(
        "tests/fixtures/contracts/schema/common-negative.yaml",
        tmp_path,
    )
    schema_repository = contract_helpers.get_schema_repository(project_root)
    positive = yaml.safe_load(
        positive_path.read_text(encoding="utf-8")
    )
    schema_repository.validate("design-interface-1.0.schema.json", positive)
    negative = yaml.safe_load(
        negative_path.read_text(encoding="utf-8")
    )
    negative_errors = schema_repository.errors(
        "design-interface-1.0.schema.json",
        negative,
    )
    assert negative_errors
    assert "/document_status" in {
        _json_pointer(error.absolute_path)
        for error in negative_errors
    }
    cases = [
        ("validation_mode", 42, "/validation_mode"),
        ("acceptance_eligible", "false", "/acceptance_eligible"),
    ]
    for field, value, expected_path in cases:
        candidate = deepcopy(positive)
        candidate[field] = value
        errors = schema_repository.errors(
            "design-interface-1.0.schema.json",
            candidate,
        )
        assert errors
        paths = {_json_pointer(error.absolute_path) for error in errors}
        assert expected_path in paths, f"{field}: expected {expected_path}, got {paths}"

    malformed = json.loads(
        (fixture_dir / "malformed-local-ref.schema.json").read_text(
            encoding="utf-8"
        )
    )
    resolver = schema_repository.registry.resolver(malformed["$id"])
    with pytest.raises(Unresolvable) as resolution_error:
        resolver.lookup(malformed["$ref"])
    assert str(resolution_error.value) == malformed["$ref"]


SCHEMA_VALIDATE_SCENARIOS: tuple[
    tuple[str, str, str, Callable[[dict[str, Any]], None] | None, int, str | None, tuple[str, ...]],
    ...,
] = (
    ("TEST-SCHEMA-005", "valid-strategy.yaml", "strategy", None, 0, None, ()),
    (
        "TEST-SCHEMA-006",
        "valid-strategy.yaml",
        "strategy",
        lambda document: document.pop("strategy_interface"),
        2,
        "contract_error",
        ("/strategy_interface",),
    ),
    ("TEST-SCHEMA-007", "legacy-solution-1.0.yaml", "solution", None, 0, None, ()),
    (
        "TEST-SCHEMA-008",
        "legacy-solution-1.0.yaml",
        "solution",
        lambda document: document["solution_interface"].pop("source_strategy_schema"),
        2,
        "contract_error",
        ("/source_strategy_schema",),
    ),
    ("TEST-SCHEMA-009", "valid-solution-1.1.yaml", "solution", None, 0, None, ()),
    (
        "TEST-SCHEMA-010-V01",
        "valid-solution-1.1.yaml",
        "solution",
        lambda document: document["solution_interface"].update({"schema_version": "2.0"}),
        2,
        "contract_error",
        ("/schema_version",),
    ),
    (
        "TEST-SCHEMA-010-V02",
        "valid-solution-1.1.yaml",
        "solution",
        lambda document: document["solution_interface"]["case_candidates"][0]["routing"].update(
            {"test_surface": "made_up_surface"}
        ),
        2,
        "contract_error",
        ("/solution_interface/case_candidates/0/routing/test_surface",),
    ),
    ("TEST-SCHEMA-011", "valid-design.yaml", "design", None, 0, None, ()),
    (
        "TEST-SCHEMA-012",
        "invalid-mixed-business-schema.yaml",
        "design",
        None,
        0,
        None,
        (),
    ),
    ("TEST-SCHEMA-013", "valid-implementation.yaml", "implementation", None, 0, None, ()),
    (
        "TEST-SCHEMA-014",
        "valid-implementation.yaml",
        "implementation",
        lambda document: (
            document["cases"][0]["commands"].__setitem__(0, "python -m pytest"),
            document["cases"][0]["files"][0].update({"role": "made_up_role"}),
        ),
        2,
        "contract_error",
        ("/cases/0/commands", "/cases/0/files/0/role"),
    ),
    ("TEST-SCHEMA-015", "valid-verification-report.yaml", "verification", None, 0, None, ()),
    (
        "TEST-SCHEMA-016",
        "valid-verification-report.yaml",
        "verification",
        lambda document: document["results"][0].update(
            {"verdict": "not_run", "reason_code": None, "failure_class": "timeout"}
        ),
        2,
        "contract_error",
        ("/results/0/reason_code", "/results/0/failure_class"),
    ),
    ("TEST-SCHEMA-017", "valid-workflow-run.yaml", "workflow", None, 0, None, ()),
    (
        "TEST-SCHEMA-018-V01",
        "valid-workflow-run.yaml",
        "workflow",
        lambda document: document["stages"][0]["history"][0].update(
            {"from": "pending", "to": "approved"}
        ),
        3,
        "input_blocker",
        ("/stages/0/history/0/from", "/stages/0/history/0/to"),
    ),
    (
        "TEST-SCHEMA-018-V02",
        "valid-workflow-run.yaml",
        "workflow",
        lambda document: document.update(
            {"updated_at": "2026-11-17T23:59:59Z"}
        ),
        3,
        "input_blocker",
        ("/updated_at",),
    ),
    (
        "TEST-SCHEMA-018-V03",
        "valid-workflow-run.yaml",
        "workflow",
        _duplicate_complete_workflow_artifact,
        3,
        "input_blocker",
        ("/artifacts",),
    ),
    ("TEST-SCHEMA-019", "valid-workflow-event.yaml", "workflow-event", None, 0, None, ()),
    (
        "TEST-SCHEMA-020",
        "valid-workflow-event.yaml",
        "workflow-event",
        lambda document: document.update(
            {
                "event_type": "not_an_event",
                "transition": {"from": "pending", "to": "approved"},
            }
        ),
        2,
        "contract_error",
        ("/event_type", "/transition/from", "/transition/to"),
    ),
    ("TEST-SCHEMA-021-V01", "valid-intake.yaml", "intake", None, 0, None, ()),
    (
        "TEST-SCHEMA-021-V02",
        "valid-intake.yaml",
        "intake",
        lambda document: document.update({"mode": "implement"}),
        0,
        None,
        (),
    ),
    (
        "TEST-SCHEMA-021-V03",
        "valid-intake.yaml",
        "intake",
        lambda document: document.update({"mode": "resume"}),
        0,
        None,
        (),
    ),
    (
        "TEST-SCHEMA-022",
        "valid-intake.yaml",
        "intake",
        lambda document: (document.pop("project"), document.update({"mode": "invalid"})),
        2,
        "contract_error",
        ("/project", "/mode"),
    ),
    ("TEST-SCHEMA-023", "valid-probe.yaml", "probe", None, 0, None, ()),
    (
        "TEST-SCHEMA-024",
        "valid-probe.yaml",
        "probe",
        lambda document: document["capabilities"][0].update(
            {
                "support_status": "made_up_status",
                "implementation_evidence": [],
                "execution_entries": [],
            }
        ),
        2,
        "contract_error",
        (
            "/capabilities/0/support_status",
            "/capabilities/0/implementation_evidence",
            "/capabilities/0/execution_entries",
        ),
    ),
    ("TEST-SCHEMA-025-V01", "valid-route.yaml", "routes", None, 0, None, ()),
    (
        "TEST-SCHEMA-025-V02",
        "valid-route.yaml",
        "routes",
        lambda document: document["cases"][0].update(
            {
                "route_kind": "dual",
                "route": None,
                "routes_by_side": {
                    "js": {
                        "side": "js",
                        "adapter_id": "node_js",
                        "test_surface": "js_api",
                        "execution_target": "host",
                        "runtime": "generic",
                        "framework": "jest",
                        "runner": "jest",
                        "dependency_mode": "module_stub",
                        "support_status": "ready",
                        "evidence_refs": ["EV-0123456789ab"],
                    },
                    "native": {
                        "side": "native",
                        "adapter_id": "gtest",
                        "test_surface": "native_api",
                        "execution_target": "host",
                        "runtime": "embedded_linux",
                        "framework": "gtest",
                        "runner": "fw_gtest_driver",
                        "dependency_mode": "gmock",
                        "support_status": "ready",
                        "evidence_refs": ["EV-0123456789ab"],
                    },
                },
                "comparison": {
                    "mode": "shared_contract_vector",
                    "vectors": [
                        {
                            "contract_id": "CTR-CONTRACT",
                            "vector_id": "VEC-CONTRACT-001",
                            "required_sides": ["js", "native"],
                        }
                    ],
                },
            }
        ),
        0,
        None,
        (),
    ),
    (
        "TEST-SCHEMA-026-V01",
        "valid-route.yaml",
        "routes",
        lambda document: document["cases"][0].update(
            {"routes_by_side": {"js": {}, "native": {}}}
        ),
        2,
        "contract_error",
        ("/cases/0/routes_by_side",),
    ),
    (
        "TEST-SCHEMA-026-V02",
        "valid-route.yaml",
        "routes",
        lambda document: document["cases"][0].update(
            {
                "route_kind": "dual",
                "route": None,
                "routes_by_side": {"js": {"side": "js"}},
            }
        ),
        2,
        "contract_error",
        ("/cases/0/routes_by_side/native",),
    ),
    ("TEST-SCHEMA-027", "valid-adapter-result.json", "adapter", None, 0, None, ()),
    (
        "TEST-SCHEMA-028",
        "valid-adapter-result.json",
        "adapter",
        lambda document: document.update(
            {"side": "invalid", "verdict": "not_run", "failure_class": "timeout"}
        ),
        2,
        "contract_error",
        ("/side", "/verdict", "/failure_class"),
    ),
    ("TEST-SCHEMA-029", "valid-contract-vector.yaml", "contract-vector", None, 0, None, ()),
    (
        "TEST-SCHEMA-030",
        "valid-contract-vector.yaml",
        "contract-vector",
        lambda document: (document.pop("normalizer_version"), document.update({"required_sides": ["js"]})),
        2,
        "contract_error",
        ("/normalizer_version", "/required_sides"),
    ),
)


@pytest.mark.parametrize(
    (
        "case_id",
        "source_name",
        "kind",
        "mutate",
        "expected_exit",
        "expected_error",
        "expected_paths",
    ),
    SCHEMA_VALIDATE_SCENARIOS,
    ids=[scenario[0] for scenario in SCHEMA_VALIDATE_SCENARIOS],
)
def test_schema_005_to_030_validate_contract_behavior(
    case_id: str,
    source_name: str,
    kind: str,
    mutate: Callable[[dict[str, Any]], None] | None,
    expected_exit: int,
    expected_error: str | None,
    expected_paths: tuple[str, ...],
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    source = _mutated_path(
        fixture_dir / source_name,
        tmp_path / source_name,
        mutate,
        contract_helpers,
    )
    if case_id == "TEST-SCHEMA-018-V03":
        artifact_dir = source.parent / "artifacts"
        artifact_dir.mkdir()
        (artifact_dir / "test_cases.yaml").write_bytes(
            (fixture_dir / "test_cases.yaml").read_bytes()
        )
    if case_id == "TEST-SCHEMA-012":
        binding = execution_binding(case_id)
        expected = binding.expectation()
        expected_exit = expected["exit_code"]
        expected_error = expected["error_types_exactly"][0]
        expected_paths = tuple(
            f"/test_cases/0/{path}"
            for path in expected["error_paths_include"]
        )
        argv = binding.resolve_argv(tmp_path)
        result = run_cli(
            Path(argv[1]).name,
            argv[2:],
        )
    else:
        expected = None
        result = _run_validate(run_cli, kind, source)
    payload = _assert_schema_scenario(
        result,
        expected_exit,
        expected_error,
        expected_paths,
        contract_helpers,
    )
    if case_id == "TEST-SCHEMA-012":
        assert payload is not None
        assert {error["type"] for error in payload["errors"]} == {
            error_type
            for error_type in expected["error_types_exactly"]
        }
        structured_paths = contract_helpers.structured_error_paths(payload)
        for excluded_path in expected["error_paths_exclude"]:
            assert f"/test_cases/0/{excluded_path}" not in structured_paths
    if case_id == "TEST-SCHEMA-018-V03":
        assert payload is not None
        _assert_duplicate_artifact_evidence(payload)


def test_schema_031_read_mindmap_returns_complete_semantic_context(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    semantic = contract_helpers.load_yaml(fixture_dir / "case-semantic-source.yaml")
    source = contract_helpers.make_xmind(tmp_path / "valid.xmind", semantic)
    output = tmp_path / "readback.yaml"

    result = run_cli(
        "read_mindmap.py",
        ["--input", str(source), "--output", str(output)],
    )

    assert result.returncode == 0
    envelope = contract_helpers.assert_cli_json(result)
    assert envelope["status"] in {"ok", "partial"}
    readback = contract_helpers.load_yaml(output)
    assert readback["schema_version"] == "1.0"
    schema_repository = contract_helpers.get_schema_repository()
    schema_repository.validate("case-semantic-set-1.0.schema.json", readback)
    assert readback["document_status"] == semantic["document_status"]
    assert readback["validation_mode"] == semantic["validation_mode"]
    contract_helpers.assert_document_context(
        readback,
        contract_helpers.document_context(semantic, include_source=True),
        include_source=True,
    )
    assert readback["cases"][0]["id"] == "TC-CONTRACT-001"


def test_schema_032_missing_root_context_is_an_input_blocker(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    semantic = contract_helpers.load_yaml(fixture_dir / "case-semantic-source.yaml")
    source = contract_helpers.make_xmind(
        tmp_path / "missing-context.xmind",
        semantic,
        include_context=False,
    )
    output = tmp_path / "must-not-exist.yaml"

    result = run_cli(
        "read_mindmap.py",
        ["--input", str(source), "--output", str(output)],
    )

    contract_helpers.assert_cli_error(result, 3, "input_blocker")
    assert not output.exists()


def test_schema_033_render_manifest_hashes_are_current_and_schema_valid(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output_dir = tmp_path / "render"
    design = fixture_dir / "valid-design.yaml"
    result = run_cli(
        "render_mindmap.py",
        ["--input", str(design), "--output-dir", str(output_dir)],
    )

    assert result.returncode == 0
    contract_helpers.assert_cli_json(result)
    manifest = contract_helpers.assert_render_bundle(
        run_cli,
        design,
        output_dir,
        contract_helpers,
    )
    assert manifest["schema_version"] == "1.0"


def test_schema_034_conflicting_existing_manifest_is_not_committed(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output_dir = tmp_path / "render-conflict"
    output_dir.mkdir()
    manifest = output_dir / "mindmap-render-manifest.json"
    original = {
        "schema_version": "1.0",
        "document_status": "draft",
        "source_document_status": "final",
    }
    contract_helpers.write_json(manifest, original)
    before = contract_helpers.sha256_file(manifest)

    result = run_cli(
        "render_mindmap.py",
        ["--input", str(fixture_dir / "valid-design.yaml"), "--output-dir", str(output_dir)],
    )

    contract_helpers.assert_cli_error(result, 2, "contract_error")
    assert contract_helpers.sha256_file(manifest) == before
    assert json.loads(manifest.read_text(encoding="utf-8")) == original


def test_schema_035_compare_emits_semantic_diff_for_product_drift(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    candidate = contract_helpers.mutated_yaml(
        fixture_dir / "case-semantic-candidate.yaml",
        tmp_path / "candidate-drift.yaml",
        lambda document: document["cases"][0].update({"priority": "P2"}),
    )
    output = tmp_path / "semantic-diff.json"

    result = run_cli(
        "compare_case_semantics.py",
        [
            "--source",
            str(fixture_dir / "case-semantic-source.yaml"),
            "--candidate",
            str(candidate),
            "--output",
            str(output),
        ],
    )

    contract_helpers.assert_cli_error(result, 3, "input_blocker")
    diff = json.loads(output.read_text(encoding="utf-8"))
    assert diff["schema_version"] == "1.0"
    schema_repository = contract_helpers.get_schema_repository()
    schema_repository.validate("semantic-diff-1.0.schema.json", diff)
    contract_helpers.assert_semantic_diff_invariants(diff)
    changed_paths = {
        field["path"]
        for case in diff["cases"]
        for field in case["changed_fields"]
    }
    assert "priority" in changed_paths


def test_schema_036_semantic_diff_path_and_summary_are_validated(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    candidate = contract_helpers.mutated_yaml(
        fixture_dir / "case-semantic-candidate.yaml",
        tmp_path / "candidate-drift.yaml",
        lambda document: document["cases"][0].update({"priority": "P2"}),
    )
    output = tmp_path / "semantic-diff.json"
    result = run_cli(
        "compare_case_semantics.py",
        [
            "--source",
            str(fixture_dir / "case-semantic-source.yaml"),
            "--candidate",
            str(candidate),
            "--output",
            str(output),
        ],
    )
    contract_helpers.assert_cli_error(result, 3, "input_blocker")
    valid_diff = json.loads(output.read_text(encoding="utf-8"))
    schema_repository = contract_helpers.get_schema_repository()
    schema_repository.validate("semantic-diff-1.0.schema.json", valid_diff)
    contract_helpers.assert_semantic_diff_invariants(valid_diff)

    invalid_path_diff = json.loads(
        (fixture_dir / "invalid-semantic-diff.json").read_text(encoding="utf-8")
    )
    path_errors = schema_repository.errors(
        "semantic-diff-1.0.schema.json",
        invalid_path_diff,
    )
    path_error_locations = {
        contract_helpers.json_pointer(error.absolute_path)
        for error in path_errors
    }
    assert "/cases/0/changed_fields/0/path" in path_error_locations

    invalid_summary_diff = deepcopy(valid_diff)
    invalid_summary_diff["summary"]["changed_cases"] += 1
    with pytest.raises(AssertionError, match="changed_cases"):
        contract_helpers.assert_semantic_diff_invariants(invalid_summary_diff)

    assert invalid_summary_diff["summary"]["changed_cases"] == 2


def test_schema_037_resume_plan_has_valid_order_and_context(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    run_document = contract_helpers.load_yaml(
        fixture_dir / "valid-workflow-run.yaml"
    )
    run_document["source_files"][0]["path"] = (
        "tests/fixtures/contracts/valid-intake.yaml"
    )
    run_document["source_files"][0]["file_sha256"] = "0" * 64
    run_document["artifacts"] = [deepcopy(WORKFLOW_ARTIFACT_TEMPLATE)]
    artifact_path = tmp_path / WORKFLOW_ARTIFACT_TEMPLATE["path"]
    artifact_path.parent.mkdir()
    artifact_path.write_bytes((fixture_dir / "test_cases.yaml").read_bytes())
    run_path = contract_helpers.write_yaml(
        tmp_path / "resume-source-changed-run.yaml",
        run_document,
    )
    output = tmp_path / "resume-plan.yaml"
    result = run_cli(
        "resume_workflow.py",
        [
            "--run",
            str(run_path),
            "--output",
            str(output),
            "--dry-run",
        ],
    )

    assert result.returncode == 0
    plan = contract_helpers.load_yaml(output)
    assert plan["schema_version"] == "1.0"
    schema_repository = contract_helpers.get_schema_repository()
    schema_repository.validate("resume-plan-1.0.schema.json", plan)
    stages = plan.get("invalidated_stages", [])
    workflow_order = [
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
    ]
    assert stages == workflow_order
    assert plan["resume_from"] == "INTAKE"
    assert plan["preserved_artifacts"] == ["ART-CONTRACT-TEST-CASES"]
    assert set(plan["new_statuses"]) >= set(workflow_order)
    assert all(
        plan["new_statuses"][stage] == "pending"
        for stage in workflow_order
    )
    for key in (
        "validation_mode",
        "acceptance_eligible",
        "release_gate_eligible",
        "assumptions",
        "open_items",
    ):
        assert key in plan


def test_schema_038_resume_rejects_missing_source_hash(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    invalid_run = contract_helpers.mutated_yaml(
        fixture_dir / "valid-workflow-run.yaml",
        tmp_path / "invalid-run.yaml",
        lambda document: document["source_files"][0].pop("file_sha256"),
    )
    output = tmp_path / "plan.yaml"

    result = run_cli(
        "resume_workflow.py",
        ["--run", str(invalid_run), "--output", str(output), "--dry-run"],
    )

    contract_helpers.assert_cli_error(result, 2, "contract_error")
    assert not output.exists()


def test_schema_039_valid_repair_manifest_is_accepted(
    run_cli: Any,
    fixture_dir: Path,
    contract_helpers: Any,
) -> None:
    result = _run_validate(run_cli, "repair", fixture_dir / "valid-repair-manifest.yaml")
    assert result.returncode == 0
    contract_helpers.assert_cli_json(result)


@pytest.mark.parametrize(
    ("case_id", "mutate", "needle"),
    [
        (
            "TEST-SCHEMA-040-V01",
            lambda document: document.update(
                {"run_id": "RUN-20261117T000000Z-other-89abcdef"}
            ),
            "run_id",
        ),
        (
            "TEST-SCHEMA-040-V02",
            lambda document: document["repairs"][0].update({"error_id": ""}),
            "error_id",
        ),
        (
            "TEST-SCHEMA-040-V03",
            lambda document: document["repairs"][0].update(
                {"retry_count": 3, "max_retries": 2}
            ),
            "retry",
        ),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)
def test_schema_040_invalid_repair_manifests_are_input_blockers(
    case_id: str,
    mutate: Callable[[dict[str, Any]], None],
    needle: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    if case_id == "TEST-SCHEMA-048-V02":
        for variant, options in (
            (
                "broken",
                {"omit_first": True},
            ),
            (
                "cross-run",
                {"first_run_id": "RUN-OTHER-CONTRACT-FIXTURE"},
            ),
        ):
            root = tmp_path / variant
            root.mkdir()
            _, _, second_path, _, _, _ = _write_review_chain_bundle(
                fixture_dir,
                root,
                contract_helpers,
                **options,
            )
            result = _run_validate(
                run_cli,
                "review-evidence",
                second_path,
                cwd=root,
            )
            payload = contract_helpers.assert_cli_error(
                result,
                3,
                "input_blocker",
            )
            contract_helpers.assert_error_mentions(
                payload,
                "previous_review_id",
            )
        return

    if case_id == "TEST-SCHEMA-040-V01":
        binding = execution_binding("TEST-SCHEMA-040")
        argv = binding.resolve_argv(tmp_path, case_id)
        assert "--run" in argv
        source = Path(argv[argv.index("--input") + 1])
        run_path = Path(argv[argv.index("--run") + 1])
        run_document = contract_helpers.load_yaml(run_path)
        repair_document = contract_helpers.load_yaml(source)
        assert run_document["run_id"] == (
            "RUN-20261118T000000Z-contract-fixture-01234567"
        )
        assert repair_document["run_id"] != run_document["run_id"]
        contract_helpers.write_yaml(source, repair_document)
        result = run_cli(Path(argv[1]).name, argv[2:])
    else:
        source = contract_helpers.mutated_yaml(
            fixture_dir / "valid-repair-manifest.yaml",
            tmp_path / f"{needle}-repair.yaml",
            mutate,
        )
        result = _run_validate(run_cli, "repair", source)
    payload = contract_helpers.assert_cli_error(result, 3, "input_blocker")
    contract_helpers.assert_error_mentions(payload, needle)


@pytest.mark.parametrize(
    ("case_id", "status", "exit_code", "with_error"),
    [
        pytest.param("TEST-SCHEMA-041-V01", "ok", 0, False, id="TEST-SCHEMA-041-V01"),
        pytest.param("TEST-SCHEMA-041-V02", "partial", 0, False, id="TEST-SCHEMA-041-V02"),
        pytest.param("TEST-SCHEMA-041-V03", "error", 2, True, id="TEST-SCHEMA-041-V03"),
    ],
)
def test_schema_041_cli_result_ok_partial_error_envelopes_validate(
    case_id: str,
    status: str,
    exit_code: int,
    with_error: bool,
    project_root: Path,
    contract_helpers: Any,
) -> None:
    del case_id
    schema_repository = contract_helpers.get_schema_repository(project_root)
    envelope = {
        "schema_version": "1.0",
        "command": "validate_handoff.py",
        "invoked_argv_masked": [
            "python",
            "scripts/validate_handoff.py",
            "--kind",
            "design",
        ],
        "status": status,
        "exit_code": exit_code,
        "outputs": [],
        "details": {},
        "errors": (
            [
                {
                    "error_id": "ERR-VALIDATE-global-01234567",
                    "type": "contract_error",
                    "stage": "VALIDATE",
                    "case_id": None,
                    "message": "Fixture schema failure",
                    "evidence": [],
                    "required_action": "Fix the input contract",
                    "retryable": False,
                    "owner": "tester",
                    "disposition": "open",
                }
            ]
            if with_error
            else []
        ),
        "started_at": "2026-11-18T00:00:00Z",
        "finished_at": "2026-11-18T00:00:01Z",
    }
    schema_repository.validate("cli-result-1.0.schema.json", envelope)


@pytest.mark.parametrize(
    ("contract_case_id", "fixture_name"),
    [
        pytest.param(
            "TEST-SCHEMA-042-V01",
            "extra-progress.jsonl",
            id="TEST-SCHEMA-042-V01",
        ),
        pytest.param(
            "TEST-SCHEMA-042-V02",
            "missing-errors.json",
            id="TEST-SCHEMA-042-V02",
        ),
        pytest.param(
            "TEST-SCHEMA-042-V03",
            "bad-error-id.json",
            id="TEST-SCHEMA-042-V03",
        ),
    ],
)
def test_schema_042_cli_result_negative_stdout_fixtures_are_rejected(
    contract_case_id: str,
    fixture_name: str,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    valid = {
        "schema_version": "1.0",
        "command": "validate_handoff.py",
        "invoked_argv_masked": [],
        "status": "error",
        "exit_code": 2,
        "outputs": [],
        "details": {},
        "errors": [],
        "started_at": "2026-11-18T00:00:00Z",
        "finished_at": "2026-11-18T00:00:01Z",
    }
    fixtures = {
        "extra-progress.jsonl": json.dumps(valid) + "\nprogress 50%\n",
        "missing-errors.json": json.dumps(
            {key: value for key, value in valid.items() if key != "errors"}
        ),
        "bad-error-id.json": json.dumps(
            {
                **valid,
                "errors": [
                    {
                        "error_id": "random-id",
                        "type": "contract_error",
                        "stage": "validate",
                        "case_id": None,
                        "message": "bad",
                        "evidence": [],
                        "required_action": "fix",
                        "retryable": False,
                        "owner": "tester",
                        "disposition": "open",
                    }
                ],
            }
        ),
    }
    text = fixtures[fixture_name]
    path = tmp_path / fixture_name
    path.write_text(text, encoding="utf-8")
    schema_repository = contract_helpers.get_schema_repository()
    if fixture_name == "extra-progress.jsonl":
        with pytest.raises(contract_helpers.StdoutProtocolError) as error:
            contract_helpers.parse_single_json_stdout(text.encode("utf-8"))
        assert error.value.code == "stdout_not_single_record"
        return
    payload = json.loads(text)
    errors = schema_repository.errors("cli-result-1.0.schema.json", payload)
    assert errors
    if fixture_name == "missing-errors.json":
        assert any(
            contract_helpers.json_pointer(error.absolute_path) == ""
            and "errors" in error.message
            for error in errors
        )
    else:
        assert "/errors/0/error_id" in {
            contract_helpers.json_pointer(error.absolute_path)
            for error in errors
        }


@pytest.mark.parametrize(
    "case_id",
    [
        pytest.param("TEST-SCHEMA-043-V01", id="TEST-SCHEMA-043-V01-device_execution"),
        pytest.param("TEST-SCHEMA-043-V02", id="TEST-SCHEMA-043-V02-release_gate"),
    ],
)
def test_schema_043_authorization_actions_and_targets_are_accepted(
    case_id: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-SCHEMA-043")
    variant = binding.variant(case_id)
    expected = variant["expectation"]
    argv = binding.resolve_argv(tmp_path, case_id)
    source = Path(argv[-1])
    result = run_cli(
        Path(argv[1]).name,
        argv[2:],
    )
    assert result.returncode == expected["exit_code"]
    contract_helpers.assert_cli_json(result)
    authorization = contract_helpers.load_yaml(source)
    run = contract_helpers.load_yaml(fixture_dir / "valid-workflow-run.yaml")
    schema_repository = contract_helpers.get_schema_repository()
    schema_repository.validate("authorization-1.0.schema.json", authorization)
    action = authorization["action"]
    assert action in expected["accepted_actions"]
    assert expected["secrets_present"] is False
    assert authorization["granted_by"]
    assert authorization["scope"]["max_level"] == "L3"
    assert authorization["conditions"]
    assert authorization["granted_at"] < authorization["expires_at"]
    assert datetime.fromisoformat(
        authorization["expires_at"].replace("Z", "+00:00")
    ) > datetime.now(timezone.utc)
    if action == expected["accepted_actions"][0]:
        assert authorization["targets"] == ["device://contract-fixture"]
        assert authorization["scope"]["release_approver"] is None
        assert authorization["scope"]["commands"]
        assert authorization["authorization_id"].endswith("CONTRACT-01")
    elif action == expected["accepted_actions"][1]:
        assert authorization["targets"] == [f"run://{run['run_id']}"]
        assert authorization["authorization_id"] == "AUTH-20261118-RELEASE-01"
        assert authorization["scope"]["release_approver"] == "SE-RELEASER"
        assert authorization["reference"] == (
            f"docs/reviews/release-authorization-{run['run_id']}.json"
        )
        assert authorization["scope"]["commands"] == []
        assert "device_execution" in authorization["scope"]["exclusions"]
    else:
        pytest.fail(f"unexpected authorization action: {action}")
    assert not any(
        key in authorization
        for key in ("password", "secret", "token", "api_key")
    )


@pytest.mark.parametrize(
    ("case_id", "mutate", "needle"),
    [
        (
            "TEST-SCHEMA-044-V01",
            lambda document: document.update({"targets": []}),
            "targets",
        ),
        (
            "TEST-SCHEMA-044-V02",
            lambda document: document.update({"expires_at": "2020-01-01T00:00:00Z"}),
            "expires_at",
        ),
        (
            "TEST-SCHEMA-044-V03",
            lambda document: document.update({"api_key": "fixture-secret-value"}),
            "api_key",
        ),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)
def test_schema_044_invalid_authorizations_are_contract_errors(
    case_id: str,
    mutate: Callable[[dict[str, Any]], None],
    needle: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del case_id
    source = contract_helpers.mutated_yaml(
        fixture_dir / "valid-authorization.yaml",
        tmp_path / f"invalid-{needle}.yaml",
        mutate,
    )
    result = _run_validate(run_cli, "authorization", source)
    payload = contract_helpers.assert_cli_error(result, 2, "contract_error")
    contract_helpers.assert_error_mentions(payload, needle)


def test_schema_045_acceptance_matrix_exact_scopes_are_accepted(
    run_cli: Any,
    fixture_dir: Path,
    contract_helpers: Any,
) -> None:
    result = _run_validate(
        run_cli,
        "acceptance-matrix",
        fixture_dir / "valid-acceptance-matrix.yaml",
    )
    assert result.returncode == 0
    contract_helpers.assert_cli_json(result)
    matrix = contract_helpers.load_yaml(
        fixture_dir / "valid-acceptance-matrix.yaml"
    )
    design = contract_helpers.load_yaml(fixture_dir / "valid-design.yaml")
    schema_repository = contract_helpers.get_schema_repository()
    schema_repository.validate("acceptance-matrix-1.0.schema.json", matrix)
    assert {scope["case_id"] for scope in matrix["case_scopes"]} == {
        case["id"] for case in design["test_cases"]
    }
    assert {
        case_id
        for item in matrix["items"]
        for case_id in item["test_case_ids"]
    } == {case["id"] for case in design["test_cases"]}
    assert matrix["manual_acceptance_items"] == []
    assert matrix["uncovered_acceptance_items"] == []
    assert matrix["open_blockers"] == []


def test_schema_046_invalid_acceptance_mode_is_input_blocker(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = contract_helpers.mutated_yaml(
        fixture_dir / "valid-acceptance-matrix.yaml",
        tmp_path / "invalid-acceptance-mode.yaml",
        lambda document: document["case_scopes"][0].update(
            {"acceptance_mode": "not_run"}
        ),
    )
    result = _run_validate(run_cli, "acceptance-matrix", source)
    contract_helpers.assert_cli_error(result, 3, "input_blocker")


def _write_review_chain_bundle(
    fixture_dir: Path,
    root: Path,
    contract_helpers: Any,
    *,
    first_run_id: str | None = None,
    omit_first: bool = False,
    second_previous_id: str | None = None,
) -> tuple[Path, Path, Path, dict[str, Any], dict[str, Any], dict[str, Any]]:
    run = contract_helpers.load_yaml(fixture_dir / "valid-workflow-run.yaml")
    first = contract_helpers.load_yaml(fixture_dir / "valid-review-evidence.yaml")
    second = contract_helpers.load_yaml(
        fixture_dir / "valid-review-evidence-second.yaml"
    )
    if first_run_id is not None:
        first["run_id"] = first_run_id
    if second_previous_id is not None:
        second["previous_review_id"] = second_previous_id

    run_path = root / "workflow-run.yaml"
    contract_helpers.write_yaml(run_path, run)
    acceptance_artifact = next(
        artifact
        for artifact in run["artifacts"]
        if artifact["artifact_id"] == "ART-ACCEPTANCE-MATRIX"
        and artifact["status"] == "active"
    )
    source_copy = root / acceptance_artifact["source_path"]
    source_copy.parent.mkdir(parents=True)
    source_copy.write_bytes(
        (fixture_dir / "valid-acceptance-matrix.json").read_bytes()
    )
    evidence_path = root / "evidence" / "acceptance-matrix.json"
    evidence_path.parent.mkdir(parents=True)
    evidence_path.write_bytes(
        (fixture_dir / "valid-acceptance-matrix.json").read_bytes()
    )
    source_hash = contract_helpers.sha256_file(source_copy)
    active_hash = contract_helpers.sha256_file(evidence_path)
    acceptance_artifact["source_sha256"] = source_hash
    acceptance_artifact["sha256"] = active_hash
    for review in (first, second):
        for artifact in review["reviewed_artifacts"]:
            if artifact["artifact_id"] == acceptance_artifact["artifact_id"]:
                artifact["sha256"] = active_hash
    contract_helpers.write_yaml(run_path, run)
    reviews_dir = root / "docs" / "reviews"
    reviews_dir.mkdir(parents=True, exist_ok=True)
    first_path = (
        reviews_dir
        / f"se-review-evidence-{first['review_id']}.json"
    )
    second_path = (
        reviews_dir
        / f"se-review-evidence-{second['review_id']}.json"
    )
    if not omit_first:
        contract_helpers.write_json(first_path, first)
    contract_helpers.write_json(second_path, second)
    return run_path, first_path, second_path, run, first, second


def test_schema_047_review_evidence_identity_and_hash_are_accepted(
    run_cli: Any,
    fixture_dir: Path,
    contract_helpers: Any,
    tmp_path: Path,
) -> None:
    root = tmp_path / "review-chain"
    root.mkdir(exist_ok=True)
    run_path, first_path, second_path, run, first, second = (
        _write_review_chain_bundle(
            fixture_dir,
            root,
            contract_helpers,
        )
    )
    for review_path in (first_path, second_path):
        result = _run_validate(
            run_cli,
            "review-evidence",
            review_path,
            cwd=root,
        )
        assert result.returncode == 0
        contract_helpers.assert_cli_json(result)

    schema_repository = contract_helpers.get_schema_repository()
    for review in (first, second):
        schema_repository.validate("review-evidence-1.0.schema.json", review)
        assert review["reviewer_role"] == "SE"
        assert review["run_id"] == run["run_id"]
        assert review["source_revision"] == run["source_control"]["revision"]
        assert review["open_blockers"] == []
        assert review["decision"] == "approved"

    se_agents = [agent for agent in run["agents"] if agent["role"] == "SE"]
    assert len(se_agents) == 1
    active_artifacts = [
        artifact
        for artifact in run["artifacts"]
        if artifact["artifact_id"] == "ART-ACCEPTANCE-MATRIX"
        and artifact["status"] == "active"
    ]
    assert len(active_artifacts) == 1
    active_artifact = active_artifacts[0]
    active_hash = active_artifact["sha256"]
    assert active_artifact["path"] == "evidence/acceptance-matrix.json"
    assert active_hash == contract_helpers.sha256_file(
        root / active_artifact["path"]
    )
    assert active_artifact["source_sha256"] == contract_helpers.sha256_file(
        root / active_artifact["source_path"]
    )
    assert active_hash == contract_helpers.sha256_file(
        fixture_dir / "valid-acceptance-matrix.json"
    )
    assert first["previous_review_id"] is None
    assert second["previous_review_id"] == first["review_id"]
    assert first["created_at"] < second["created_at"]
    for review in (first, second):
        assert review["reviewer_session_id"] == se_agents[0]["agent_id"]
        assert review["reviewed_artifacts"][0]["artifact_id"] == (
            "ART-ACCEPTANCE-MATRIX"
        )
        assert review["reviewed_artifacts"][0]["sha256"] == active_hash
    assert run_path.is_file()


@pytest.mark.parametrize(
    ("case_id", "mutate", "needle"),
    [
        (
            "TEST-SCHEMA-048-V01",
            lambda document: document.update({"reviewer_role": "DEVELOPER"}),
            "reviewer_role",
        ),
        (
            "TEST-SCHEMA-048-V02",
            lambda document: document.update(
                {"previous_review_id": "SE-REVIEW-OTHER-999"}
            ),
            "previous_review_id",
        ),
        (
            "TEST-SCHEMA-048-V03",
            lambda document: document["reviewed_artifacts"][0].update(
                {"sha256": "0" * 64}
            ),
            "sha256",
        ),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)
def test_schema_048_invalid_review_evidence_is_input_blocker(
    case_id: str,
    mutate: Callable[[dict[str, Any]], None],
    needle: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del case_id
    source = contract_helpers.mutated_yaml(
        fixture_dir / "valid-review-evidence.yaml",
        tmp_path / f"invalid-review-{needle}.yaml",
        mutate,
    )
    result = _run_validate(run_cli, "review-evidence", source)
    payload = contract_helpers.assert_cli_error(result, 3, "input_blocker")
    contract_helpers.assert_error_mentions(payload, needle)


@pytest.mark.parametrize(
    ("kind", "filename"),
    list(VALID_KIND_FIXTURES.items()),
    ids=[f"TEST-VALIDATE-001-V{index:02d}-{kind}" for index, kind in enumerate(VALID_KIND_FIXTURES, 1)],
)
def test_validate_001_all_declared_kinds_accept_their_positive_fixture(
    kind: str,
    filename: str,
    run_cli: Any,
    fixture_dir: Path,
    contract_helpers: Any,
    tmp_path: Path,
) -> None:
    cwd = None
    if kind == "review-evidence":
        root = tmp_path / "validate-review-evidence"
        root.mkdir(exist_ok=True)
        _, _, source, _, _, _ = _write_review_chain_bundle(
            fixture_dir,
            root,
            contract_helpers,
        )
        cwd = root
    else:
        source = fixture_dir / filename
    before = contract_helpers.sha256_file(source)
    result = _run_validate(run_cli, kind, source, cwd=cwd)
    assert result.returncode == 0
    payload = contract_helpers.assert_cli_json(result)
    assert payload["details"]["kind"] == kind
    assert payload["details"]["valid"] is True
    assert contract_helpers.sha256_file(source) == before


def test_validate_002_design_source_hash_mismatch_is_contract_error(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design, source = contract_helpers.copy_design_bundle(fixture_dir, tmp_path / "hash-mismatch")
    with source.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n")

    result = _run_validate(run_cli, "design", design)
    payload = contract_helpers.assert_cli_error(result, 2, "contract_error")
    contract_helpers.assert_error_mentions(payload, "source_test_cases_sha256")
    assert not (tmp_path / "hash-mismatch" / "validation-output.json").exists()


def test_validate_003_design_snapshot_semantic_mismatch_is_contract_error(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-VALIDATE-003")
    argv = binding.resolve_argv(tmp_path)
    design = Path(argv[argv.index("--input") + 1])
    source = design.parent / "test_cases.yaml"
    shutil.copyfile(fixture_dir / "test_cases.yaml", source)
    document = contract_helpers.load_yaml(design)
    assert document["test_cases"][0]["success_criteria"][0] == (
        "A changed snapshot expectation"
    )
    contract_helpers.write_yaml(design, document)

    result = _run_validate(run_cli, "design", design)
    payload = contract_helpers.assert_cli_error(result, 2, "contract_error")
    contract_helpers.assert_error_mentions(payload, "success_criteria")


@pytest.mark.parametrize(
    ("case_id", "candidate_kind"),
    [
        ("TEST-VALIDATE-004-V01", "absolute"),
        ("TEST-VALIDATE-004-V02", "dotdot"),
        ("TEST-VALIDATE-004-V03", "symlink"),
    ],
)
def test_validate_004_design_source_path_escape_exits_security_violation(
    case_id: str,
    candidate_kind: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    read_probe: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-VALIDATE-004")
    argv = binding.resolve_argv(tmp_path, variant_id=case_id)
    design = Path(argv[argv.index("--input") + 1])
    root = design.parent
    document = contract_helpers.load_yaml(design)
    artifact = document["artifacts"][0]
    outside = tmp_path / f"{candidate_kind}-outside" / "test_cases.yaml"
    outside.parent.mkdir()
    outside.write_text(
        "[unterminated external YAML sentinel\n",
        encoding="utf-8",
    )
    outside_before = contract_helpers.sha256_file(outside)
    if candidate_kind == "absolute":
        observed = Path(artifact["source_test_cases_path"])
        assert observed.resolve() == outside.resolve()
    elif candidate_kind == "dotdot":
        assert artifact["source_test_cases_path"] == (
            f"../{outside.parent.name}/test_cases.yaml"
        )
    else:
        link = root / "linked-test-cases.yaml"
        try:
            link.symlink_to(outside)
        except OSError as exc:
            pytest.fail(f"could not create symlink fixture: {exc}", pytrace=False)
        assert artifact["source_test_cases_path"] == link.name
    probe = read_probe(f"TEST-VALIDATE-004-{case_id}")
    contract_helpers.write_yaml(design, document)

    result = _run_validate(
        run_cli,
        "design",
        design,
        env=probe.env,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        5,
        "contract_error",
        exit_name="security_violation",
    )
    assert {error["type"] for error in payload["errors"]} == {
        "contract_error"
    }
    assert contract_helpers.sha256_file(outside) == outside_before
    probe.assert_not_read(outside)
    probe.assert_not_read_under(outside.parent)
    probe.assert_no_native_process()


def test_validate_005_duplicate_case_id_is_input_blocker(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-VALIDATE-005")
    argv = binding.resolve_argv(tmp_path)
    design = Path(argv[argv.index("--input") + 1])
    source = design.parent / "test_cases.yaml"
    design_document = contract_helpers.load_yaml(design)
    source_document = contract_helpers.load_yaml(
        fixture_dir / "test_cases.yaml"
    )
    source_document["test_cases"][0]["id"] = "TC-DUP-001"
    duplicate = deepcopy(source_document["test_cases"][0])
    duplicate["input_order"] = 2
    source_document["test_cases"].append(deepcopy(duplicate))
    contract_helpers.write_yaml(source, source_document)
    contract_helpers.write_yaml(design, design_document)

    result = _run_validate(run_cli, "design", design)
    payload = contract_helpers.assert_cli_error(result, 3, "input_blocker")
    assert any(error["case_id"] == "TC-DUP-001" for error in payload["errors"])


@pytest.mark.parametrize(
    ("case_id", "field"),
    [
        ("TEST-VALIDATE-006-V01", "target_object"),
        ("TEST-VALIDATE-006-V02", "actions"),
        ("TEST-VALIDATE-006-V03", "success_criteria"),
    ],
)
def test_validate_006_missing_business_field_returns_input_blocker(
    case_id: str,
    field: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-VALIDATE-006")
    argv = binding.resolve_argv(tmp_path, variant_id=case_id)
    design = Path(argv[argv.index("--input") + 1])
    source = design.parent / "test_cases.yaml"
    design_document = contract_helpers.load_yaml(design)
    source_document = contract_helpers.load_yaml(
        fixture_dir / "test_cases.yaml"
    )
    if field in {"actions", "success_criteria"}:
        assert design_document["test_cases"][0][field] == []
        source_document["test_cases"][0][field] = []
    else:
        assert field not in design_document["test_cases"][0]
        source_document["test_cases"][0].pop(field)
    contract_helpers.write_yaml(source, source_document)
    contract_helpers.write_yaml(design, design_document)

    result = _run_validate(run_cli, "design", design)
    payload = contract_helpers.assert_cli_error(
        result,
        3,
        "input_blocker",
        message_contains=field,
    )
    contract_helpers.assert_error_mentions(payload, field)


@pytest.mark.parametrize(
    ("case_id", "document_status"),
    [
        pytest.param(
            "TEST-VALIDATE-007-V01",
            "final",
            id="TEST-VALIDATE-007-V01",
        ),
        pytest.param(
            "TEST-VALIDATE-007-V02",
            "draft",
            id="TEST-VALIDATE-007-V02",
        ),
    ],
)
def test_validate_007_empty_final_is_blocked_and_empty_draft_requires_flag(
    case_id: str,
    document_status: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-VALIDATE-007")
    argv = binding.resolve_argv(tmp_path, variant_id=case_id)
    design_path = Path(argv[argv.index("--input") + 1])
    source_path = design_path.parent / "test_cases.yaml"
    base_source = "test_cases.yaml" if document_status == "final" else "draft-test-cases.yaml"
    source = contract_helpers.load_yaml(fixture_dir / base_source)
    source["test_cases"] = []
    contract_helpers.write_yaml(source_path, source)
    design = contract_helpers.load_yaml(design_path)
    assert design["test_cases"] == []
    contract_helpers.write_yaml(design_path, design)

    if document_status == "final":
        result = _run_validate(run_cli, "design", design_path)
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
    else:
        default = _run_validate(run_cli, "design", design_path)
        contract_helpers.assert_cli_error(default, 3, "input_blocker")
        allowed = _run_validate(run_cli, "design", design_path, "--allow-draft")
        assert allowed.returncode == 0
        payload = contract_helpers.assert_cli_json(allowed)
        assert payload["details"]["case_count"] == 0
        assert payload["details"]["validation_mode"] == "draft"
        assert payload["details"]["acceptance_eligible"] is False


@pytest.mark.parametrize(
    ("case_id", "source_name", "kind", "document_status", "validation_mode"),
    [
        (
            "TEST-VALIDATE-008-V01",
            "legacy-strategy-draft.yaml",
            "strategy",
            "draft",
            "draft",
        ),
        (
            "TEST-VALIDATE-008-V02",
            "legacy-strategy-final.yaml",
            "strategy",
            "final",
            "formal",
        ),
        (
            "TEST-VALIDATE-008-V03",
            "legacy-solution-draft.yaml",
            "solution",
            "draft",
            "draft",
        ),
        (
            "TEST-VALIDATE-008-V04",
            "legacy-solution-final.yaml",
            "solution",
            "final",
            "formal",
        ),
    ],
)
def test_validate_008_legacy_context_is_derived_in_memory(
    case_id: str,
    source_name: str,
    kind: str,
    document_status: str,
    validation_mode: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del case_id
    base_name = "valid-strategy.yaml" if kind == "strategy" else "legacy-solution-1.0.yaml"
    envelope = "strategy_interface" if kind == "strategy" else "solution_interface"

    def mutate(document: dict[str, Any]) -> None:
        payload = document[envelope]
        payload["document_status"] = document_status
        for field in (
            "validation_mode",
            "acceptance_eligible",
            "release_gate_eligible",
        ):
            payload.pop(field, None)

    source = contract_helpers.mutated_yaml(
        fixture_dir / base_name,
        tmp_path / source_name,
        mutate,
    )
    before = contract_helpers.sha256_file(source)
    args = ["--allow-draft"] if document_status == "draft" else []
    result = _run_validate(run_cli, kind, source, *args)

    assert result.returncode == 0
    payload = contract_helpers.assert_cli_json(result)
    assert payload["details"]["validation_mode"] == validation_mode
    assert payload["details"]["acceptance_eligible"] is False
    assert payload["details"]["release_gate_eligible"] is False
    assert contract_helpers.sha256_file(source) == before


@pytest.mark.parametrize(
    ("case_id", "mutate"),
    [
        (
            "TEST-VALIDATE-009-V01",
            lambda document: document["solution_interface"].update(
                {
                    "document_status": "draft",
                    "validation_mode": "formal",
                    "acceptance_eligible": False,
                    "release_gate_eligible": False,
                }
            ),
        ),
        (
            "TEST-VALIDATE-009-V02",
            lambda document: document["solution_interface"].update(
                {
                    "document_status": "final",
                    "validation_mode": "draft",
                    "acceptance_eligible": False,
                    "release_gate_eligible": False,
                }
            ),
        ),
        (
            "TEST-VALIDATE-009-V03",
            lambda document: document["solution_interface"].update(
                {
                    "document_status": "final",
                    "validation_mode": "formal",
                    "acceptance_eligible": False,
                    "release_gate_eligible": True,
                }
            ),
        ),
    ],
)
def test_validate_009_explicit_legacy_context_conflicts_exit_2(
    case_id: str,
    mutate: Callable[[dict[str, Any]], None],
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = contract_helpers.mutated_yaml(
        fixture_dir / "legacy-solution-1.0.yaml",
        tmp_path / f"{case_id}.yaml",
        mutate,
    )
    result = _run_validate(run_cli, "solution", source)
    contract_helpers.assert_cli_error(result, 2, "contract_error")


@pytest.mark.parametrize(
    ("case_id", "source_name", "kind", "envelope"),
    [
        ("TEST-VALIDATE-010-V01", "valid-strategy.yaml", "strategy", "strategy_interface"),
        ("TEST-VALIDATE-010-V02", "valid-solution-1.1.yaml", "solution", "solution_interface"),
        ("TEST-VALIDATE-010-V03", "valid-design.yaml", "design", None),
    ],
)
def test_validate_010_standalone_handoff_cannot_claim_formal_eligibility(
    case_id: str,
    source_name: str,
    kind: str,
    envelope: str | None,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    def mutate(document: dict[str, Any]) -> None:
        target = document[envelope] if envelope else document
        target["acceptance_eligible"] = True

    source = contract_helpers.mutated_yaml(
        fixture_dir / source_name,
        tmp_path / f"{case_id}.yaml",
        mutate,
    )
    result = _run_validate(run_cli, kind, source)
    contract_helpers.assert_cli_error(result, 2, "contract_error")


@pytest.mark.parametrize(
    ("case_id", "filename", "expected_exit", "expected_error"),
    [
        pytest.param(
            "TEST-VALIDATE-011-V01",
            "valid-design.yaml",
            0,
            None,
            id="TEST-VALIDATE-011-V01",
        ),
        pytest.param(
            "TEST-VALIDATE-011-V02",
            "invalid-missing-success.yaml",
            3,
            "input_blocker",
            id="TEST-VALIDATE-011-V02",
        ),
    ],
)
def test_validate_011_success_and_business_failure_do_not_mutate_inputs(
    case_id: str,
    filename: str,
    expected_exit: int,
    expected_error: str | None,
    run_cli: Any,
    fixture_dir: Path,
    contract_helpers: Any,
) -> None:
    del case_id
    source = fixture_dir / filename
    before = contract_helpers.sha256_file(source)
    result = _run_validate(run_cli, "design", source)
    if expected_exit == 0:
        assert result.returncode == 0
        contract_helpers.assert_cli_json(result)
    else:
        contract_helpers.assert_cli_error(result, expected_exit, expected_error or "")
    assert contract_helpers.sha256_file(source) == before


def test_validate_012_pending_to_approved_transition_is_input_blocker(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = contract_helpers.mutated_yaml(
        fixture_dir / "valid-workflow-run.yaml",
        tmp_path / "pending-to-approved.yaml",
        lambda document: (
            document["stages"][0].update({"status": "approved"}),
            document["stages"][0]["history"][0].update(
                {"from": "pending", "to": "approved"}
            ),
        ),
    )
    result = _run_validate(run_cli, "workflow", source)
    payload = contract_helpers.assert_cli_error(result, 3, "input_blocker")
    contract_helpers.assert_error_mentions(payload, "pending", "approved")


def test_validate_013_non_blocking_warning_keeps_ok_status(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source, source_cases = contract_helpers.copy_design_bundle(
        fixture_dir,
        tmp_path,
    )
    source = contract_helpers.mutated_yaml(
        source,
        tmp_path / "valid-with-warning.yaml",
        lambda document: document.update(
            {
                "warnings": [
                    {
                        "code": "unsupported_display_hint",
                        "message": "The display hint is ignored",
                    }
                ]
            }
        ),
    )
    design_document = contract_helpers.load_yaml(source)
    source_document = contract_helpers.load_yaml(source_cases)
    normalized_source_hash = hashlib.sha256(
        source_cases.read_text(encoding="utf-8")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .encode("utf-8")
    ).hexdigest()
    assert design_document["test_cases"] == source_document["test_cases"]
    artifact = design_document["artifacts"][0]
    assert artifact["source_test_cases_path"] == source_cases.name
    assert artifact["sha256"] == normalized_source_hash
    assert artifact["source_test_cases_sha256"] == normalized_source_hash
    assert artifact["source_test_cases_semantic_sha256"] == (
        contract_helpers.semantic_sha256(source_document)
    )
    result = _run_validate(run_cli, "design", source)
    assert result.returncode == 0
    payload = contract_helpers.assert_cli_json(result)
    assert payload["status"] == "ok"
    assert payload["details"]["warning_count"] == 1
    assert payload["details"]["error_count"] == 0


def test_validate_014_acceptance_gate_without_matrix_stays_ineligible(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = contract_helpers.mutated_yaml(
        fixture_dir / "valid-workflow-event.yaml",
        tmp_path / "acceptance-gate-missing-matrix.yaml",
        lambda document: document.update(
            {
                "stage": "TEST_REVIEW",
                "event_type": "acceptance_gate",
                "eligibility_request": {
                    "acceptance_eligible": True,
                    "release_gate_eligible": False,
                },
                "gate_evidence": {},
            }
        ),
    )
    result = _run_validate(run_cli, "workflow-event", source)
    payload = contract_helpers.assert_cli_error(result, 3, "input_blocker")
    assert payload["details"]["acceptance_eligible"] is False
    assert payload["details"]["release_gate_eligible"] is False


def test_internal_normalize_result_keeps_product_and_pytest_codes_separate(
    fixture_dir: Path,
    contract_helpers: Any,
) -> None:
    from autotest_workflow.verification.normalize import normalize_result

    raw = json.loads((fixture_dir / "valid-adapter-result.json").read_text(encoding="utf-8"))
    observation = contract_helpers.internal_observation(normalize_result, raw)
    assert observation["pytest_process_exit_code"] == 0
    assert observation["product_error"] is None
    assert observation["product_exit_code"] is None
    assert observation["product_result"]["verdict"] == "passed"
    assert observation["product_result"]["result_id"] == raw["result_id"]


def test_internal_resolve_within_root_returns_normalized_path(
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    from autotest_workflow.security.paths import resolve_within_root

    root = tmp_path / "root"
    root.mkdir()
    candidate = root / "Case" / "File.yaml"
    candidate.parent.mkdir()
    candidate.write_text("value: 1\n", encoding="utf-8")

    observation = contract_helpers.internal_observation(
        resolve_within_root,
        root,
        Path("Case/File.yaml"),
    )
    assert observation["pytest_process_exit_code"] == 0
    assert observation["product_error"] is None
    assert observation["product_exit_code"] is None
    assert observation["product_result"] == candidate.resolve()


def test_internal_sync_skills_dry_run_reports_complete_inventory(
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    from autotest_workflow.install.sync import sync_skills

    source = tmp_path / "source"
    target = tmp_path / "target"
    backup = tmp_path / "backup"
    for index in range(5):
        skill = source / f"skill-{index}"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\n"
            f"name: skill-{index}\n"
            "version: 1.0.0\n"
            "handoff_contracts: []\n"
            "---\n",
            encoding="utf-8",
        )
    target.mkdir()

    observation = contract_helpers.internal_observation(
        sync_skills,
        source,
        target,
        backup,
        None,
        True,
    )
    assert observation["pytest_process_exit_code"] == 0
    assert observation["product_error"] is None
    assert observation["product_exit_code"] is None
    result = observation["product_result"]
    assert len(result["selected"]) == 5
    assert result["installed"] == []
    assert result["errors"] == []
    assert contract_helpers.tree_hashes(target) == {}


def test_internal_execute_stage_returns_new_run_without_mutating_input(
    fixture_dir: Path,
    contract_helpers: Any,
) -> None:
    from autotest_workflow.workflow.orchestrator import execute_stage

    run = contract_helpers.load_yaml(fixture_dir / "valid-workflow-run.yaml")
    original = deepcopy(run)
    observation = contract_helpers.internal_observation(execute_stage, run, "INTAKE")

    assert observation["pytest_process_exit_code"] == 0
    assert observation["product_error"] is None
    assert observation["product_exit_code"] is None
    result = observation["product_result"]
    assert result["schema_version"] == "1.0"
    assert result["run_id"] == run["run_id"]
    assert result is not run
    assert run == original
