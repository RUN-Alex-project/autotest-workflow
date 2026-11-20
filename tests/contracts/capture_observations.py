from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import yaml

from tests.contracts.fixture_runtime import (
    calculate_mutated_fixture_sha256,
    mutation_has_placeholders,
)
from tests.contracts.provenance import resolve_commit


CAPTURE_SCHEMA_VERSION = "2.0"
CAPTURE_MANIFEST_VERSION = "1.0"
SELECTION = "tests/contracts"
GROUPS = {"COMMON", "SCHEMA", "VALIDATE", "NORMALIZE", "DRAFT"}
CAPTURE_EXECUTABLE = ".venv/Scripts/python.exe"
OUTPUT_HASH_MODE = "sha256-canonical-pytest-output-1.0"
JUNIT_TOKEN = "<capture_junit.xml>"
PYTEST_COMMAND = [
    CAPTURE_EXECUTABLE,
    "-B",
    "-m",
    "pytest",
    SELECTION,
    "-q",
    "-p",
    "no:cacheprovider",
    "--tb=no",
    f"--junitxml={JUNIT_TOKEN}",
]
CAPTURE_MANIFEST_FIELDS = (
    "schema_version",
    "selection",
    "pytest_command",
    "capture_base_commit",
    "head_at_capture",
    "captured_at",
    "pytest_returncode",
    "pytest_stdout_sha256",
    "pytest_stderr_sha256",
    "pytest_stdout_hash_mode",
    "pytest_stderr_hash_mode",
    "pytest_classification",
    "observations_sha256",
    "mutations_sha256",
    "collect_inventory_sha256",
)
CAPTURE_COMPARE_FIELDS = tuple(
    field
    for field in CAPTURE_MANIFEST_FIELDS
    if field not in {"capture_base_commit", "head_at_capture"}
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")


def _git_head(project_root: Path) -> str:
    return _git_rev_parse(project_root, "HEAD")


def _git_rev_parse(project_root: Path, revision: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", revision],
        cwd=project_root,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()


def _git_commit_time(project_root: Path, revision: str) -> datetime:
    result = subprocess.run(
        ["git", "show", "-s", "--format=%cI", revision],
        cwd=project_root,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"cannot read commit time for {revision}: {result.stderr}"
        )
    return datetime.fromisoformat(result.stdout.strip())


def _capture_manifest_from_metadata(
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    missing = [
        field for field in CAPTURE_MANIFEST_FIELDS if field not in metadata
    ]
    if missing:
        raise AssertionError(
            f"capture metadata lacks manifest fields: {missing!r}"
        )
    return {
        field: metadata[field]
        for field in CAPTURE_MANIFEST_FIELDS
    }


def _manifest_hash(manifest: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def seal_capture_metadata(
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    sealed = dict(metadata)
    manifest = _capture_manifest_from_metadata(sealed)
    sealed["capture_manifest_version"] = CAPTURE_MANIFEST_VERSION
    sealed["capture_manifest"] = manifest
    sealed["capture_fingerprint_sha256"] = _manifest_hash(manifest)
    return sealed


def capture_fingerprint(metadata: Mapping[str, Any]) -> str:
    manifest = metadata.get("capture_manifest")
    if not isinstance(manifest, Mapping):
        raise AssertionError("capture manifest is missing")
    if set(manifest) != set(CAPTURE_MANIFEST_FIELDS):
        raise AssertionError("capture manifest fields are invalid")
    expected_manifest = _capture_manifest_from_metadata(metadata)
    if dict(manifest) != expected_manifest:
        raise AssertionError(
            "capture manifest fingerprint input differs from "
            "top-level capture metadata"
        )
    return _manifest_hash(manifest)


def validate_capture_head(
    project_root: Path,
    captured_head: str,
    current_head: str,
) -> None:
    parent_head = _git_rev_parse(project_root, f"{current_head}^")
    resolved_head = _git_rev_parse(project_root, f"{captured_head}^{{commit}}")
    if resolved_head != captured_head or captured_head not in {
        current_head,
        parent_head,
    }:
        raise AssertionError(
            "capture head must equal current HEAD or HEAD~1: "
            f"{captured_head} (resolved {resolved_head}) "
            f"not in {current_head, parent_head}"
        )


def validate_captured_at(
    project_root: Path,
    captured_at: str,
    source_revision: str,
    head_at_capture: str,
    *,
    now: datetime | None = None,
) -> None:
    observed = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    if observed.tzinfo is None:
        raise AssertionError("captured_at must include a timezone")
    minimum = max(
        _git_commit_time(project_root, source_revision),
        _git_commit_time(project_root, head_at_capture),
    )
    if observed < minimum:
        raise AssertionError(
            "captured_at is earlier than source revision commit time: "
            f"{observed.isoformat()} < {minimum.isoformat()}"
        )
    current_time = now or datetime.now(timezone.utc)
    if observed > current_time:
        raise AssertionError(
            f"captured_at is in the future: {observed.isoformat()}"
        )


def _canonical_pytest_output(data: bytes) -> bytes:
    text = data.decode("utf-8", errors="strict")
    text = re.sub(
        r"(?m)^-? ?generated xml file: .*?\.xml -",
        "- generated xml file: <capture_junit.xml> -",
        text,
    )
    text = re.sub(
        r"\bin \d+(?:\.\d+)?s(?: \([^)]+\))?",
        "in <duration>",
        text,
    )
    return text.encode("utf-8")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _observation_sort_key(record: Mapping[str, Any]) -> tuple[Any, ...]:
    call_index = record.get("call_index")
    if not isinstance(call_index, int):
        call_index = 999_999
    return (
        str(record.get("test_node", "")),
        call_index,
        str(record.get("purpose", "")),
        json.dumps(record, ensure_ascii=False, sort_keys=True),
    )


def _normalized_observations(path: Path) -> bytes:
    records = sorted(_read_jsonl(path), key=_observation_sort_key)
    return "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        for record in records
    ).encode("utf-8")


def _normalize_mutations(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for record in _read_jsonl(path):
        mutation = record.get("mutation")
        if not isinstance(mutation, dict):
            continue
        key = (record["binding_id"], record["source"])
        unique[key] = record
    return [unique[key] for key in sorted(unique)]


def _merge_declared_mutations(
    records: list[dict[str, Any]],
    fixture_dir: Path,
    project_root: Path,
) -> list[dict[str, Any]]:
    manifest = json.loads(
        (fixture_dir / "fixture-generator-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    by_key = {
        (record["binding_id"], record["source"]): dict(record)
        for record in records
    }
    for binding_id, rules in manifest["binding_fixtures"].items():
        for rule in rules:
            declared = rule.get("mutation")
            if not isinstance(declared, dict):
                continue
            declared_operations = declared.get("operations")
            if not isinstance(declared_operations, list) or not declared_operations:
                continue
            source = rule["source"]
            key = (binding_id, source)
            existing = by_key.get(key, {})
            existing_mutation = existing.get("mutation", {})
            captured_operations = existing_mutation.get("operations", [])
            declared_paths = {
                operation.get("path") for operation in declared_operations
            }
            operations = [
                *declared_operations,
                *[
                    operation
                    for operation in captured_operations
                    if operation.get("path") not in declared_paths
                ],
            ]
            template = existing.get("template") or rule.get("template")
            path = existing.get("path") or rule.get("path")
            if not isinstance(template, str) or not isinstance(path, str):
                raise AssertionError(
                    f"declared mutation lacks template/path: {binding_id}: {source}"
                )
            policy = (
                "resolved_at_runtime"
                if mutation_has_placeholders(declared_operations)
                or mutation_has_placeholders(captured_operations)
                else "fixed"
            )
            final_sha256 = calculate_mutated_fixture_sha256(
                fixture_dir / template,
                {
                    "function": declared["function"],
                    "operations": operations,
                },
                target=fixture_dir / f".capture-hash{Path(path).suffix}",
                fixture_dir=fixture_dir,
                project_root=project_root,
            )
            by_key[key] = {
                "binding_id": binding_id,
                "source": source,
                "path": path,
                "template": template,
                "mutation": {
                    "function": declared["function"],
                    "operations": operations,
                    "final_sha256": final_sha256,
                    "final_sha256_policy": policy,
                },
            }
    return [by_key[key] for key in sorted(by_key)]


def _expected_observation_kinds(
    project_root: Path,
    fixture_dir: Path,
) -> dict[str, str]:
    cases = yaml.safe_load(
        (project_root / "docs/testing/interface-test-cases.yaml").read_text(
            encoding="utf-8"
        )
    )
    selected = {
        case["id"]: case
        for case in cases
        if case["id"].split("-")[1] in GROUPS
    }
    evidence = json.loads(
        (fixture_dir / "execution-evidence-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    variants = {
        item["contract_case_id"]: item
        for item in evidence["variant_evidence"]
    }
    expected: dict[str, str] = {}
    for parent in evidence["case_evidence"]:
        case_id = parent["contract_case_id"]
        case = selected[case_id]
        interface_kind = case["interface_kind"]
        observation_kind = (
            "public_cli"
            if interface_kind in {"public_cli", "public_cli_matrix"}
            else "test_node"
        )
        if parent["evidence_mode"] == "variants":
            if parent["direct_evidence_node"] is not None:
                raise AssertionError(
                    f"variant evidence parent has a direct node: {case_id}"
                )
            if set(parent["variant_ids"]) != set(case.get("variant_ids") or []):
                raise AssertionError(
                    f"variant evidence set differs from source: {case_id}"
                )
            for variant_id in parent["variant_ids"]:
                node = variants[variant_id]["evidence_node"]
                if node in expected:
                    raise AssertionError(
                        f"duplicate evidence node in manifest: {node}"
                    )
                expected[node] = observation_kind
        else:
            node = parent["direct_evidence_node"]
            if not isinstance(node, str) or node in expected:
                raise AssertionError(
                    f"invalid direct evidence node: {case_id}: {node!r}"
                )
            expected[node] = observation_kind

    inventory = set(
        json.loads(
            (fixture_dir / "collect-inventory.json").read_text(
                encoding="utf-8"
            )
        )
    )
    unknown = set(expected) - inventory
    if unknown:
        raise AssertionError(
            f"counted evidence nodes are not collected: {sorted(unknown)!r}"
        )
    return expected


def validate_observation_completeness(
    project_root: Path,
    fixture_dir: Path,
    observations: bytes,
) -> dict[str, int]:
    expected = _expected_observation_kinds(project_root, fixture_dir)
    records: list[dict[str, Any]] = []
    for line in observations.decode("utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    by_node: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        node = record.get("test_node")
        if not isinstance(node, str) or not node:
            raise AssertionError(f"observation lacks test_node: {record!r}")
        by_node.setdefault(node, []).append(record)
    if set(by_node) != set(expected):
        missing = sorted(set(expected) - set(by_node))
        extra = sorted(set(by_node) - set(expected))
        raise AssertionError(
            f"observation node set mismatch: missing={missing!r}; "
            f"extra={extra!r}"
        )

    public_nodes = 0
    test_nodes = 0
    for node, expected_kind in expected.items():
        node_records = by_node[node]
        primary = [
            record
            for record in node_records
            if record.get("purpose") == "primary"
        ]
        if len(primary) != 1:
            raise AssertionError(
                f"expected exactly one primary observation for {node}: "
                f"{primary!r}"
            )
        record = primary[0]
        if record.get("call_index") != 0:
            raise AssertionError(
                f"primary observation must use call_index 0: {node}"
            )
        if expected_kind == "public_cli":
            public_nodes += 1
            argv = record.get("argv")
            if record.get("observation_kind") != "public_cli":
                raise AssertionError(
                    f"public source is not backed by a CLI observation: {node}"
                )
            if (
                not isinstance(argv, list)
                or len(argv) < 2
                or argv[0] != "python"
                or not str(argv[1]).startswith("scripts/")
            ):
                raise AssertionError(
                    f"public observation argv is incomplete: {node}: {argv!r}"
                )
        else:
            test_nodes += 1
            if record.get("observation_kind") != "test_node":
                raise AssertionError(
                    f"internal/static source is not backed by a test-node "
                    f"observation: {node}"
                )
            if record.get("argv") != []:
                raise AssertionError(
                    f"test-node observation must not claim public argv: {node}"
                )
        for secondary in node_records:
            if secondary is record:
                continue
            if (
                secondary.get("purpose") != "observation"
                or secondary.get("observation_kind") != "public_cli"
            ):
                raise AssertionError(
                    f"invalid secondary observation for {node}: {secondary!r}"
                )
    return {
        "expected_nodes": len(expected),
        "public_nodes": public_nodes,
        "test_nodes": test_nodes,
        "records": len(records),
    }


def _junit_node_id(testcase: ET.Element) -> str:
    file_name = testcase.get("file")
    if not file_name:
        classname = testcase.get("classname", "")
        file_name = classname.replace(".", "/") + ".py"
    name = testcase.get("name")
    if not name:
        raise AssertionError("JUnit testcase lacks a name")
    return f"{file_name}::{name}"


def _classify_failure_text(text: str) -> str:
    if "RED: production CLI is missing:" in text:
        return "production_cli_missing"
    if "RED: production schema directory is missing:" in text:
        return "production_schema_missing"
    if re.search(
        r"\bModuleNotFoundError:\s*No module named "
        r"'autotest_workflow(?:\.[A-Za-z_][A-Za-z0-9_]*)*'",
        text,
    ):
        return "production_module_missing"
    return "unclassified"


def classify_pytest_junit(
    junit_path: Path,
    fixture_dir: Path,
    *,
    expected_test_count: int | None = None,
) -> dict[str, Any]:
    if not junit_path.is_file():
        raise AssertionError(f"pytest JUnit output is missing: {junit_path}")
    root = ET.parse(junit_path).getroot()
    testcases = list(root.iter("testcase"))
    suites = list(root.iter("testsuite")) or [root]
    reported_tests = sum(
        int(suite.get("tests", "0"))
        for suite in suites
    )
    if expected_test_count is not None and len(testcases) != expected_test_count:
        raise AssertionError(
            f"pytest JUnit test count mismatch: "
            f"{len(testcases)} != {expected_test_count}"
        )
    if reported_tests != len(testcases):
        raise AssertionError(
            f"pytest JUnit summary count mismatch: "
            f"{reported_tests} != {len(testcases)}"
        )

    passed_nodes: set[str] = set()
    failed_nodes: set[str] = set()
    error_nodes: set[str] = set()
    skipped_nodes: set[str] = set()
    categories = {
        "production_cli_missing": 0,
        "production_schema_missing": 0,
        "production_module_missing": 0,
        "unclassified": 0,
    }
    unclassified: list[str] = []
    for testcase in testcases:
        node = _junit_node_id(testcase)
        failures = list(testcase.findall("failure"))
        errors = list(testcase.findall("error"))
        skipped = list(testcase.findall("skipped"))
        if skipped:
            skipped_nodes.add(node)
            continue
        if errors:
            error_nodes.add(node)
            categories["unclassified"] += 1
            unclassified.append(node)
            continue
        if not failures:
            passed_nodes.add(node)
            continue
        failed_nodes.add(node)
        text = "\n".join(
            "\n".join(
                part
                for part in (
                    failure.get("message", ""),
                    failure.text or "",
                )
                if part
            )
            for failure in failures
        )
        category = _classify_failure_text(text)
        categories[category] += 1
        if category == "unclassified":
            unclassified.append(node)
    if unclassified:
        raise AssertionError(
            "unclassified pytest failure(s) are not allowed: "
            f"{unclassified!r}"
        )
    evidence = json.loads(
        (fixture_dir / "execution-evidence-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    required_auxiliary = {
        item["evidence_node"]
        for item in evidence["auxiliary"]
        if item.get("required", True)
        and "test_internal_" not in item["evidence_node"]
    }
    missing_auxiliary = required_auxiliary - passed_nodes
    if missing_auxiliary:
        raise AssertionError(
            "required auxiliary pytest tests did not pass: "
            f"{sorted(missing_auxiliary)!r}"
        )
    status = (
        "green"
        if not failed_nodes and not error_nodes and not skipped_nodes
        else "expected_red"
    )
    return {
        "status": status,
        "tests": len(testcases),
        "passed": len(passed_nodes),
        "failed": len(failed_nodes),
        "errors": len(error_nodes),
        "skipped": len(skipped_nodes),
        "production_cli_missing": categories["production_cli_missing"],
        "production_schema_missing": categories[
            "production_schema_missing"
        ],
        "production_module_missing": categories[
            "production_module_missing"
        ],
        "unclassified_failures": categories["unclassified"],
        "required_auxiliary_passed": len(
            required_auxiliary & passed_nodes
        ),
    }


def validate_pytest_classification(
    returncode: int,
    classification: Mapping[str, Any],
) -> None:
    status = classification.get("status")
    if returncode == 0:
        if (
            status != "green"
            or classification.get("failed") != 0
            or classification.get("errors") != 0
            or classification.get("skipped") != 0
        ):
            raise AssertionError(
                "pytest return code 0 is not an all-green run"
            )
        return
    if returncode != 1:
        raise AssertionError(
            f"unsupported pytest return code: {returncode}"
        )
    allowed_failures = sum(
        classification.get(field, 0)
        for field in (
            "production_cli_missing",
            "production_schema_missing",
            "production_module_missing",
        )
    )
    if (
        status != "expected_red"
        or classification.get("unclassified_failures", 0) != 0
        or allowed_failures < 1
        or allowed_failures != classification.get("failed")
        or classification.get("errors") != 0
        or classification.get("skipped") != 0
    ):
        raise AssertionError(
            "pytest return code 1 is not entirely expected "
            f"missing-production RED: {dict(classification)!r}"
        )


def _copy_fixture_inputs(fixture_dir: Path, destination: Path) -> None:
    shutil.copytree(fixture_dir, destination)


def _write_capture_inputs(
    destination: Path,
    captured: Mapping[str, Any],
) -> None:
    (destination / "execution-observations.jsonl").write_bytes(
        captured["observations"]
    )
    (destination / "fixture-mutations.json").write_bytes(
        captured["mutations"]
    )
    (destination / "capture-metadata.json").write_bytes(
        _json_bytes(captured["metadata"])
    )


def candidate_registry(
    project_root: Path,
    fixture_dir: Path,
    captured: Mapping[str, Any],
    *,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="contract-registry-") as raw:
        temporary_fixture = Path(raw) / "contracts"
        _copy_fixture_inputs(fixture_dir, temporary_fixture)
        effective = {
            "observations": captured["observations"],
            "mutations": captured["mutations"],
            "metadata": dict(metadata or captured["metadata"]),
        }
        _write_capture_inputs(temporary_fixture, effective)
        from tests.contracts.registry_generator import generate_registry

        return generate_registry(project_root, temporary_fixture)


def _capture_impl(
    project_root: Path,
    fixture_dir: Path,
    *,
    captured_at_override: str | None = None,
) -> dict[str, Any]:
    expected_executable = (project_root / CAPTURE_EXECUTABLE).resolve()
    if Path(sys.executable).resolve() != expected_executable:
        raise RuntimeError(
            f"capture must run with {expected_executable}, got {sys.executable}"
        )
    head = _git_head(project_root)
    with tempfile.TemporaryDirectory(prefix="contract-capture-") as raw:
        temp_root = Path(raw)
        raw_observations = temp_root / "observations.jsonl"
        raw_mutations = temp_root / "mutations.jsonl"
        junit_path = temp_root / "pytest-junit.xml"
        stdout_path = temp_root / "pytest.stdout.log"
        stderr_path = temp_root / "pytest.stderr.log"
        env = os.environ.copy()
        env.update(
            {
                "CONTRACT_BINDING_OBSERVATIONS": str(raw_observations),
                "CONTRACT_FIXTURE_MUTATIONS": str(raw_mutations),
                "CONTRACT_CAPTURE_ACTIVE": "1",
                "CONTRACT_CAPTURE_IN_PROGRESS": "1",
            }
        )
        pytest_argv = [
            value.replace(JUNIT_TOKEN, str(junit_path))
            for value in PYTEST_COMMAND
        ]
        completed = subprocess.run(
            [sys.executable, *pytest_argv[1:]],
            cwd=project_root,
            env=env,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        stdout_path.write_bytes(completed.stdout)
        stderr_path.write_bytes(completed.stderr)
        inventory = json.loads(
            (fixture_dir / "collect-inventory.json").read_text(
                encoding="utf-8"
            )
        )
        classification = classify_pytest_junit(
            junit_path,
            fixture_dir,
            expected_test_count=len(inventory),
        )
        validate_pytest_classification(
            completed.returncode,
            classification,
        )
        if not raw_observations.is_file():
            raise RuntimeError("capture produced no observations")
        observations = _normalized_observations(raw_observations)
        validate_observation_completeness(
            project_root,
            fixture_dir,
            observations,
        )
        mutations = _normalize_mutations(raw_mutations)
        mutations = _merge_declared_mutations(
            mutations,
            fixture_dir,
            project_root,
        )
        mutations_path = temp_root / "fixture-mutations.json"
        mutations_path.write_bytes(_json_bytes(mutations))
        canonical_stdout = _canonical_pytest_output(completed.stdout)
        canonical_stderr = _canonical_pytest_output(completed.stderr)
        captured_at = (
            captured_at_override
            or datetime.now(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
        metadata = {
            "schema_version": CAPTURE_SCHEMA_VERSION,
            "selection": SELECTION,
            "pytest_command": PYTEST_COMMAND,
            "capture_base_commit": head,
            "head_at_capture": head,
            "captured_at": captured_at,
            "pytest_returncode": completed.returncode,
            "pytest_stdout_sha256": hashlib.sha256(
                canonical_stdout
            ).hexdigest(),
            "pytest_stderr_sha256": hashlib.sha256(
                canonical_stderr
            ).hexdigest(),
            "pytest_stdout_hash_mode": OUTPUT_HASH_MODE,
            "pytest_stderr_hash_mode": OUTPUT_HASH_MODE,
            "pytest_stdout_raw_sha256": hashlib.sha256(
                completed.stdout
            ).hexdigest(),
            "pytest_stderr_raw_sha256": hashlib.sha256(
                completed.stderr
            ).hexdigest(),
            "pytest_classification": classification,
            "observations_sha256": hashlib.sha256(observations).hexdigest(),
            "mutations_sha256": _sha256(mutations_path),
            "collect_inventory_sha256": _sha256(
                fixture_dir / "collect-inventory.json"
            ),
        }
        source_revision = json.loads(
            (
                fixture_dir / "execution-evidence-manifest.json"
            ).read_text(encoding="utf-8")
        )["provenance"]["source_snapshot_commit"]
        if captured_at_override is None:
            resolved_source_revision = resolve_commit(
                project_root,
                fixture_dir,
                source_revision,
                "source_snapshot_commit",
                current_head=head,
            )
            validate_captured_at(
                project_root,
                captured_at,
                resolved_source_revision,
                head,
            )
        metadata = seal_capture_metadata(metadata)
        return {
            "observations": observations,
            "mutations": mutations_path.read_bytes(),
            "pytest_stdout": completed.stdout,
            "pytest_stderr": completed.stderr,
            "metadata": metadata,
        }


_CAPTURE_IN_PROGRESS: set[Path] = set()


def capture(
    project_root: Path,
    fixture_dir: Path,
    *,
    captured_at_override: str | None = None,
) -> dict[str, Any]:
    key = project_root.resolve()
    if capture_is_active() or key in _CAPTURE_IN_PROGRESS:
        raise RuntimeError("recursive contract capture is not allowed")
    _CAPTURE_IN_PROGRESS.add(key)
    try:
        return _capture_impl(
            project_root,
            fixture_dir,
            captured_at_override=captured_at_override,
        )
    finally:
        _CAPTURE_IN_PROGRESS.discard(key)


def _is_ancestor(
    project_root: Path,
    ancestor: str,
    descendant: str,
) -> bool:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=project_root,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return result.returncode == 0


def validate_capture_metadata(
    project_root: Path,
    fixture_dir: Path,
    committed: Mapping[str, Any],
    current: Mapping[str, Any],
    *,
    current_head: str | None = None,
    now: datetime | None = None,
) -> None:
    if committed.get("capture_manifest_version") != CAPTURE_MANIFEST_VERSION:
        raise AssertionError("committed capture manifest version is invalid")
    if current.get("capture_manifest_version") != CAPTURE_MANIFEST_VERSION:
        raise AssertionError("current capture manifest version is invalid")
    for label, metadata in (
        ("committed", committed),
        ("current", current),
    ):
        fingerprint = capture_fingerprint(metadata)
        if metadata.get("capture_fingerprint_sha256") != fingerprint:
            raise AssertionError(
                f"{label} capture manifest fingerprint is invalid"
            )

    observed_head = current_head or _git_head(project_root)
    captured_head = committed.get("head_at_capture")
    current_captured_head = current.get("head_at_capture")
    if not isinstance(captured_head, str):
        raise AssertionError("committed head_at_capture is missing")
    if not isinstance(current_captured_head, str):
        raise AssertionError("current head_at_capture is missing")
    validate_capture_head(project_root, captured_head, observed_head)
    validate_capture_head(project_root, current_captured_head, observed_head)

    committed_base = committed.get("capture_base_commit")
    current_base = current.get("capture_base_commit")
    for label, base in (
        ("committed", committed_base),
        ("current", current_base),
    ):
        if not isinstance(base, str):
            raise AssertionError(f"{label} capture base is missing")
        resolved_base = _git_rev_parse(project_root, f"{base}^{{commit}}")
        if resolved_base != base:
            raise AssertionError(f"{label} capture base is not a full commit ID")
        if not _is_ancestor(project_root, resolved_base, observed_head):
            raise AssertionError(
                f"{label} capture base is not an ancestor of HEAD"
            )

    for field in CAPTURE_COMPARE_FIELDS:
        if committed.get(field) != current.get(field):
            raise AssertionError(
                f"capture metadata differs at {field}"
            )

    evidence = json.loads(
        (fixture_dir / "execution-evidence-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    source_revision = evidence["provenance"]["source_snapshot_commit"]
    resolved_source_revision = resolve_commit(
        project_root,
        fixture_dir,
        source_revision,
        "source_snapshot_commit",
        current_head=observed_head,
    )
    resolved_captured_head = captured_head
    if not _is_ancestor(
        project_root,
        resolved_source_revision,
        resolved_captured_head,
    ):
        raise AssertionError(
            "capture source revision is not an ancestor of head_at_capture"
        )
    validate_captured_at(
        project_root,
        committed["captured_at"],
        resolved_source_revision,
        resolved_captured_head,
        now=now,
    )
    validate_pytest_classification(
        committed["pytest_returncode"],
        committed["pytest_classification"],
    )


def check_capture(
    project_root: Path,
    fixture_dir: Path,
    captured: Mapping[str, Any],
) -> None:
    committed_metadata = json.loads(
        (fixture_dir / "capture-metadata.json").read_text(encoding="utf-8")
    )
    validate_capture_metadata(
        project_root,
        fixture_dir,
        committed_metadata,
        captured["metadata"],
    )
    if captured["observations"] != (
        fixture_dir / "execution-observations.jsonl"
    ).read_bytes():
        raise SystemExit("captured observations differ from committed input")
    if captured["mutations"] != (
        fixture_dir / "fixture-mutations.json"
    ).read_bytes():
        committed_mutations = json.loads(
            (fixture_dir / "fixture-mutations.json").read_text(encoding="utf-8")
        )
        replayed_mutations = json.loads(
            captured["mutations"].decode("utf-8")
        )
        committed_by_key = {
            (record["binding_id"], record["source"]): record
            for record in committed_mutations
        }
        replayed_by_key = {
            (record["binding_id"], record["source"]): record
            for record in replayed_mutations
        }
        missing = sorted(set(replayed_by_key) - set(committed_by_key))
        extra = sorted(set(committed_by_key) - set(replayed_by_key))
        changed = [
            key
            for key in sorted(set(committed_by_key) & set(replayed_by_key))
            if committed_by_key[key] != replayed_by_key[key]
        ]
        raise SystemExit(
            "captured fixture mutations differ from committed input: "
            f"missing={missing!r}; extra={extra!r}; changed={changed!r}; "
            f"first_committed={committed_by_key[changed[0]]!r}; "
            f"first_replayed={replayed_by_key[changed[0]]!r}"
            if changed
            else "captured fixture mutations differ from committed input: "
            f"missing={missing!r}; extra={extra!r}; changed=[]"
        )
    generated = candidate_registry(
        project_root,
        fixture_dir,
        captured,
        metadata=committed_metadata,
    )
    committed_registry = json.loads(
        (fixture_dir / "contract-case-registry.json").read_text(
            encoding="utf-8"
        )
    )
    if generated != committed_registry:
        raise SystemExit("capture does not reproduce the committed registry")


def write_capture(
    fixture_dir: Path,
    captured: Mapping[str, Any],
    registry: Mapping[str, Any],
) -> None:
    (fixture_dir / "execution-observations.jsonl").write_bytes(
        captured["observations"]
    )
    (fixture_dir / "fixture-mutations.json").write_bytes(
        captured["mutations"]
    )
    (fixture_dir / "capture-metadata.json").write_bytes(
        _json_bytes(captured["metadata"])
    )
    (fixture_dir / "contract-case-registry.json").write_bytes(
        _json_bytes(registry)
    )


_ENSURED_CAPTURE_HEADS: set[tuple[Path, str]] = set()


def capture_is_active() -> bool:
    return (
        os.environ.get("CONTRACT_CAPTURE_ACTIVE") == "1"
        or os.environ.get("CONTRACT_CAPTURE_IN_PROGRESS") == "1"
        or bool(
            os.environ.get("CONTRACT_BINDING_OBSERVATIONS")
            and os.environ.get("CONTRACT_FIXTURE_MUTATIONS")
        )
    )


def _worktree_has_changes(project_root: Path) -> bool:
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=normal"],
        cwd=project_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if status.returncode != 0:
        raise AssertionError(
            f"cannot inspect capture worktree state: "
            f"{status.stderr.decode(errors='replace')}"
        )
    return bool(status.stdout.strip())


def _capture_artifacts_are_current(
    project_root: Path,
    fixture_dir: Path,
    current_head: str,
) -> bool:
    try:
        metadata = json.loads(
            (fixture_dir / "capture-metadata.json").read_text(encoding="utf-8")
        )
        validate_capture_metadata(
            project_root,
            fixture_dir,
            metadata,
            metadata,
            current_head=current_head,
        )
        from tests.contracts.registry_generator import generate_registry

        committed = json.loads(
            (fixture_dir / "contract-case-registry.json").read_text(
                encoding="utf-8"
            )
        )
        return committed == generate_registry(project_root, fixture_dir)
    except (AssertionError, FileNotFoundError, json.JSONDecodeError, KeyError):
        return False


def ensure_current_capture(
    project_root: Path,
    fixture_dir: Path,
) -> None:
    if capture_is_active():
        return
    resolved_root = project_root.resolve()
    if resolved_root in _CAPTURE_IN_PROGRESS:
        return
    key = (resolved_root, _git_head(project_root))
    if key in _ENSURED_CAPTURE_HEADS:
        return
    if not _worktree_has_changes(project_root) and _capture_artifacts_are_current(
        project_root,
        fixture_dir,
        key[1],
    ):
        _ENSURED_CAPTURE_HEADS.add(key)
        return
    captured = capture(project_root, fixture_dir)
    registry = candidate_registry(project_root, fixture_dir, captured)
    write_capture(fixture_dir, captured, registry)
    _ENSURED_CAPTURE_HEADS.add(key)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
    )
    parser.add_argument(
        "--fixture-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "fixtures" / "contracts",
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    project_root = args.project_root.resolve()
    fixture_dir = args.fixture_dir.resolve()
    if args.check:
        ensure_current_capture(project_root, fixture_dir)
        committed_metadata = json.loads(
            (fixture_dir / "capture-metadata.json").read_text(
                encoding="utf-8"
            )
        )
        captured = capture(
            project_root,
            fixture_dir,
            captured_at_override=committed_metadata["captured_at"],
        )
        check_capture(project_root, fixture_dir, captured)
        return 0
    captured = capture(project_root, fixture_dir)
    registry = candidate_registry(project_root, fixture_dir, captured)
    write_capture(fixture_dir, captured, registry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
