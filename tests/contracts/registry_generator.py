from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

import yaml

from tests.contracts.capture_observations import (
    capture_is_active,
    capture_fingerprint,
    ensure_current_capture,
    validate_capture_head,
)
from tests.contracts.provenance import (
    git_head,
    git_blob_sha1,
    git_show_bytes,
    is_ancestor,
    resolve_commit,
    sha256_bytes,
    sha256_working_file,
)
from tests.contracts.fixture_runtime import (
    MUTATION_GENERATOR,
    calculate_mutated_fixture_sha256,
    mutation_has_placeholders,
)


GROUPS = {"COMMON", "SCHEMA", "VALIDATE", "NORMALIZE", "DRAFT"}
INPUT_FLAGS = {
    "--input",
    "--run",
    "--run-root",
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
OUTPUT_FLAGS = {"--output", "--output-dir", "--report", "--backup-dir"}


def _hash(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _rows(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    values = (
        case.get("argv_matrix")
        or case.get("input", {}).get("argv_matrix", [])
    )
    return {
        row["variant_id"]: row
        for row in values
        if isinstance(row, dict) and row.get("variant_id")
    }


def _variant_index(binding_id: str) -> int:
    try:
        return int(binding_id.rsplit("-V", 1)[1].split("-", 1)[0]) - 1
    except (IndexError, ValueError):
        return 0


def _source_argv(case: dict[str, Any], binding_id: str) -> list[str]:
    row = _rows(case).get(binding_id)
    if row and row.get("argv"):
        return list(row["argv"])
    commands = case.get("input", {}).get("commands")
    if commands and "-V" in binding_id:
        index = _variant_index(binding_id)
        if 0 <= index < len(commands):
            return shlex.split(commands[index])
    return list(
        case.get("argv")
        or case.get("input", {}).get("argv")
        or case.get("harness", {}).get("argv")
        or []
    )


def _walk(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for child in value for item in _walk(child)]
    if isinstance(value, dict):
        return [
            item
            for key, child in value.items()
            if key not in {"argv"}
            for item in _walk(child)
        ]
    return []


def _is_fixture_value(value: str) -> bool:
    return value.startswith(("tests/fixtures/", "<fixture_dir>"))


def _fixture_values_after_input_flags(
    argv: Iterable[str],
    *,
    include_temporary: bool = False,
) -> list[str]:
    result: list[str] = []
    accept = False
    for value in argv:
        if value in INPUT_FLAGS:
            accept = True
            continue
        if value.startswith("--"):
            accept = False
            continue
        if accept and (
            _is_fixture_value(value)
            or (include_temporary and value.startswith("<tmp_path>"))
        ):
            result.append(value)
        accept = False
    return result


def _actual_fixture_values(argv: Iterable[str]) -> list[str]:
    result: list[str] = []
    accept = False
    for value in argv:
        if value in INPUT_FLAGS or value in OUTPUT_FLAGS:
            accept = True
            continue
        if value.startswith("--"):
            accept = False
            continue
        if accept and value.startswith(
            ("tests/fixtures/", "<fixture_dir>", "<tmp_path>", "<project_root>")
        ):
            result.append(value)
        accept = False
    return result


def _source_fixtures(case: dict[str, Any], binding_id: str) -> list[str]:
    declared = [
        value
        for value in _walk({
            key: value
            for key, value in case.get("input", {}).items()
            if key != "argv"
        })
        if _is_fixture_value(value)
    ]
    variant_ids = list(case.get("variant_ids") or [])
    row_selected = False
    if variant_ids and binding_id != case["id"]:
        row = _rows(case).get(binding_id)
        row_values = _fixture_values_after_input_flags(
            row.get("argv", []) if row else []
        )
        if row_values:
            declared = [
                value
                for value in declared
                if value in row_values
            ] or row_values
            row_selected = True
        elif len(declared) == len(variant_ids):
            declared = [declared[_variant_index(binding_id)]]
    if not row_selected:
        declared.extend(
            _fixture_values_after_input_flags(_source_argv(case, binding_id))
        )
    return sorted(set(declared))


def _actualize(argv: list[str], binding_id: str, project_root: Path) -> list[str]:
    result: list[str] = []
    for value in argv:
        if value in {"<output>", "<out>", "<output-dir>"}:
            result.append(f"<tmp_path>/{value.strip('<>')}")
        elif value == "<design>":
            result.append("<tmp_path>/design.yaml")
        elif value.startswith("tests/fixtures/"):
            if (project_root / value).exists():
                result.append(value)
            elif value.startswith("tests/fixtures/repos/"):
                result.append("<tmp_path>/repository")
            else:
                result.append(
                    f"<tmp_path>/generated/{binding_id}/{Path(value).name}"
                )
        else:
            result.append(value)
    return result


def _alignment(
    source_argv: list[str],
    actual_argv: list[str],
) -> tuple[dict[str, str], list[str], list[str]]:
    token_rewrites: dict[str, str] = {}
    additional: list[str] = []
    deletions: list[str] = []
    matcher = SequenceMatcher(a=source_argv, b=actual_argv, autojunk=False)
    for tag, source_start, source_end, actual_start, actual_end in (
        matcher.get_opcodes()
    ):
        if tag == "equal":
            continue
        if tag == "replace":
            source_part = source_argv[source_start:source_end]
            actual_part = actual_argv[actual_start:actual_end]
            pairs = list(zip(source_part, actual_part))
            for source, actual in pairs:
                token_rewrites[source] = actual
            additional.extend(actual_part[len(pairs):])
            deletions.extend(source_part[len(pairs):])
        elif tag == "insert":
            additional.extend(actual_argv[actual_start:actual_end])
        elif tag == "delete":
            deletions.extend(source_argv[source_start:source_end])
    return token_rewrites, additional, deletions


def _resolve_existing_path(
    value: str,
    *,
    project_root: Path,
    fixture_dir: Path,
) -> Path:
    return Path(
        value.replace("<fixture_dir>", str(fixture_dir))
        .replace("<project_root>", str(project_root))
    )


def _fixture_descriptor(
    source: str,
    path: str,
    manifest: dict[str, Any],
    *,
    binding_id: str,
    project_root: Path,
    fixture_dir: Path,
) -> dict[str, Any]:
    resolved_path = _resolve_existing_path(
        path,
        project_root=project_root,
        fixture_dir=fixture_dir,
    )
    exists = not path.startswith("<tmp_path>") and resolved_path.exists()
    rules = manifest.get("binding_fixtures", {}).get(binding_id, [])
    mutation = None
    matching = [
        rule
        for rule in rules
        if rule.get("source") == source
    ]
    if exists and not path.startswith("<tmp_path>"):
        matching = []
    if matching:
        rule = matching[0]
        if rule.get("path"):
            path = rule["path"]
        generator_name = rule["generator"]
        generator = "existing" if generator_name == "existing" else "runtime"
        kind = rule["kind"]
        template = rule.get("template")
        structure = rule.get("structure")
        count = rule.get("count")
        link_target = rule.get("link_target")
        content_assertions = rule.get("content_assertions", [])
        mutation = rule.get("mutation")
        expected_sha256 = rule.get("expected_sha256")
        dynamic_mutation = (
            isinstance(mutation, dict)
            and mutation_has_placeholders(mutation.get("operations"))
        )
        if (
            generator == "runtime"
            and kind == "file"
            and isinstance(template, str)
            and isinstance(mutation, dict)
        ):
            if mutation.get("function") != MUTATION_GENERATOR:
                raise AssertionError(
                    f"invalid mutation function for {binding_id}: {mutation!r}"
                )
            canonical_sha256 = calculate_mutated_fixture_sha256(
                fixture_dir / template,
                mutation,
                target=fixture_dir / f".mutation-hash-target{Path(path).suffix}",
                project_root=project_root,
            )
            recorded_sha256 = mutation.get("final_sha256")
            if (
                not dynamic_mutation
                and recorded_sha256 != canonical_sha256
            ):
                raise AssertionError(
                    f"mutation final hash mismatch for {binding_id}: "
                    f"{recorded_sha256!r} != {canonical_sha256}"
                )
            mutation = {
                **mutation,
                "final_sha256": canonical_sha256,
                "final_sha256_policy": (
                    "resolved_at_runtime" if dynamic_mutation else "fixed"
                ),
            }
            expected_sha256 = canonical_sha256
        if (
            generator == "runtime"
            and kind == "file"
            and expected_sha256 is None
            and isinstance(template, str)
            and mutation is None
            and (fixture_dir / template).is_file()
        ):
            template_path = fixture_dir / template
            if not fixture_dir.resolve().is_relative_to(project_root.resolve()):
                tracked_template = (
                    project_root
                    / "tests"
                    / "fixtures"
                    / "contracts"
                    / template
                )
                if tracked_template.is_file():
                    template_path = tracked_template
            expected_sha256 = sha256_working_file(
                project_root,
                template_path,
            )
    elif exists:
        generator = "existing"
        generator_name = "existing"
        kind = "directory" if resolved_path.is_dir() else "file"
        template = None
        structure = None
        count = None
        link_target = None
        content_assertions = []
        expected_sha256 = None
    else:
        raise AssertionError(
            f"runtime fixture lacks explicit binding rule: "
            f"{binding_id}: {source} -> {path}"
        )
    descriptor = {
        "source": source,
        "path": path,
        "generator": generator,
        "generator_ref": manifest["generators"][generator_name],
        "kind": kind,
        "template": template,
        "structure": structure,
        "count": count,
        "expected_sha256": expected_sha256,
        "link_target": link_target,
        "content_assertions": content_assertions,
        "mutation": mutation,
        "assertion": (
            None
            if generator == "existing"
            else {
                "kind": "path_exists",
                "timing": "before_cli",
                "path": path,
                "content_checks": len(content_assertions),
                "final_sha256": expected_sha256,
            }
        ),
    }
    return descriptor


def _apply_special(
    binding_id: str,
    actual_argv: list[str],
    source_fixtures: list[str],
    descriptors: list[dict[str, Any]],
    manifest: dict[str, Any],
    *,
    project_root: Path,
    fixture_dir: Path,
) -> tuple[list[str], list[dict[str, Any]]]:
    common = manifest.get("common_023_paths", {}).get(binding_id)
    if common:
        actual_argv = list(actual_argv)
        output_index = actual_argv.index("--output-dir") + 1
        actual_argv[output_index] = common["output_dir"]
        source_fixtures = [
            "tests/fixtures/contracts/valid-design.yaml",
            (
                "tests/fixtures/security/output-path-parent"
                if "output_parent" in common
                else "tests/fixtures/security/output-path-symlink"
            ),
        ]
        descriptors = [
            _fixture_descriptor(
                "tests/fixtures/contracts/valid-design.yaml",
                "tests/fixtures/contracts/valid-design.yaml",
                manifest,
                binding_id=binding_id,
                project_root=project_root,
                fixture_dir=fixture_dir,
            ),
            _fixture_descriptor(
                source_fixtures[1],
                common["output_dir"],
                manifest,
                binding_id=binding_id,
                project_root=project_root,
                fixture_dir=fixture_dir,
            ),
        ]
    return actual_argv, descriptors


def _observation_sequence(
    observations: list[dict[str, Any]],
    primary_argv: list[str],
    strict_primary: bool,
) -> list[dict[str, Any]]:
    sequence: list[dict[str, Any]] = []
    for index, record in enumerate(observations):
        call_index = record.get("call_index", index)
        purpose = record.get("purpose") or (
            "primary" if call_index == 0 else "observation"
        )
        argv_template = (
            primary_argv
            if call_index == 0 and purpose == "primary"
            else list(record["argv"])
        )
        sequence.append(
            {
                "call_index": call_index,
                "purpose": purpose,
                "strict_source": (
                    call_index == 0
                    and purpose == "primary"
                    and strict_primary
                ),
                "argv_template": argv_template,
            }
        )
    if not sequence:
        sequence.append(
            {
                "call_index": 0,
                "purpose": "primary",
                "strict_source": False,
                "argv_template": primary_argv,
            }
        )
    if not any(item["purpose"] == "observation" for item in sequence):
        sequence.append(
            {
                "call_index": "remaining",
                "purpose": "observation",
                "strict_source": False,
            }
        )
    return sequence


def _make_entry(
    case: dict[str, Any],
    binding_id: str,
    observations: list[dict[str, Any]],
    evidence_node: str,
    project_root: Path,
    fixture_dir: Path,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    source_argv = _source_argv(case, binding_id)
    primary = next(
        (
            record
            for record in observations
            if record.get("purpose") == "primary"
            or record.get("call_index") == 0
        ),
        None,
    )
    if primary is None:
        raise AssertionError(
            f"missing primary observation for binding: {binding_id}"
        )
    interface_kind = case.get("interface_kind")
    if interface_kind in {"public_cli", "public_cli_matrix"}:
        observation_kind = "public_cli"
    elif interface_kind == "internal_callable":
        observation_kind = "internal_callable"
    elif interface_kind == "internal_static":
        observation_kind = "static_contract"
    else:
        raise AssertionError(
            f"unsupported source interface_kind: {binding_id}: {interface_kind!r}"
        )
    primary_observed = True
    actual_argv = (
        list(primary["argv"])
        if observation_kind == "public_cli"
        else []
    )
    declared_argv = manifest.get("binding_actual_argv", {}).get(binding_id)
    if declared_argv is not None:
        if observation_kind != "public_cli" or not isinstance(declared_argv, list):
            raise AssertionError(
                f"invalid declared actual argv for {binding_id}"
            )
        actual_argv = list(declared_argv)
    if observation_kind == "public_cli":
        if primary.get("observation_kind") != "public_cli":
            raise AssertionError(
                f"public binding lacks public_cli observation: {binding_id}"
            )
        if (
            len(actual_argv) < 2
            or actual_argv[0] != "python"
            or not actual_argv[1].startswith("scripts/")
        ):
            raise AssertionError(
                f"public binding has incomplete argv: {binding_id}: {actual_argv!r}"
            )
        if interface_kind == "public_cli_matrix" and not source_argv:
            raise AssertionError(
                f"public CLI matrix row has empty source argv: {binding_id}"
            )
    else:
        if primary.get("observation_kind") != "test_node":
            raise AssertionError(
                f"internal/static binding lacks test-node observation: {binding_id}"
            )
        if primary.get("argv"):
            raise AssertionError(
                f"internal/static observation must not contain public argv: "
                f"{binding_id}"
            )
    source_fixtures = _source_fixtures(case, binding_id)
    actual_fixture_values = _actual_fixture_values(actual_argv)
    token_rewrites, _, _ = _alignment(source_argv, actual_argv)
    descriptors: list[dict[str, Any]] = []
    for index, source in enumerate(source_fixtures):
        if source in token_rewrites:
            path = token_rewrites[source]
        elif (project_root / source).exists():
            path = source
        else:
            basename = Path(source).name
            basename_matches = [
                value
                for value in actual_fixture_values
                if Path(value).name == basename
            ]
            path = (
                basename_matches[0]
                if len(basename_matches) == 1
                else actual_fixture_values[index]
                if index < len(actual_fixture_values)
                else f"<tmp_path>/generated/{binding_id}/{basename}"
            )
        descriptors.append(
            _fixture_descriptor(
                source,
                path,
                manifest,
                binding_id=binding_id,
                project_root=project_root,
                fixture_dir=fixture_dir,
            )
        )
    for rule in manifest.get("binding_fixtures", {}).get(binding_id, []):
        rule_source = rule.get("source")
        if (
            not isinstance(rule_source, str)
            or rule_source == "<actual>"
            or (
                rule_source != "<actual>"
                and rule_source not in source_fixtures
                and rule.get("supporting_fixture") is not True
            )
            or any(item["source"] == rule_source for item in descriptors)
        ):
            continue
        candidate = _fixture_descriptor(
            rule_source,
            rule.get("path") or rule_source,
            manifest,
            binding_id=binding_id,
            project_root=project_root,
            fixture_dir=fixture_dir,
        )
        duplicate = next(
            (
                descriptor
                for descriptor in descriptors
                if descriptor["path"] == candidate["path"]
            ),
            None,
        )
        if duplicate is None:
            descriptors.append(candidate)
        elif duplicate.get("mutation") is None and candidate.get("mutation"):
            descriptors[descriptors.index(duplicate)] = candidate
    for value in _fixture_values_after_input_flags(
        actual_argv,
        include_temporary=True,
    ):
        if any(
            descriptor["path"] == value
            or value.startswith(descriptor["path"].rstrip("/") + "/")
            for descriptor in descriptors
        ):
            continue
        descriptors.append(
            _fixture_descriptor(
                "<actual>",
                value,
                manifest,
                binding_id=binding_id,
                project_root=project_root,
                fixture_dir=fixture_dir,
            )
        )
    actual_argv, descriptors = _apply_special(
        binding_id,
        actual_argv,
        source_fixtures,
        descriptors,
        manifest,
        project_root=project_root,
        fixture_dir=fixture_dir,
    )
    if binding_id in manifest.get("common_023_paths", {}):
        common = manifest["common_023_paths"][binding_id]
        source_fixtures = [
            "tests/fixtures/contracts/valid-design.yaml",
            (
                "tests/fixtures/security/output-path-parent"
                if "output_parent" in common
                else "tests/fixtures/security/output-path-symlink"
            ),
        ]
    token_rewrites, additional, deletions = (
        _alignment(source_argv, actual_argv)
        if observation_kind == "public_cli"
        else ({}, [], [])
    )
    if deletions:
        raise AssertionError(
            f"execution binding drops source args: {binding_id}: {deletions!r}"
        )
    return {
        "binding_id": binding_id,
        "test_node": evidence_node,
        "observation_kind": observation_kind,
        "target_callable": (
            case.get("harness", {}) or {}
        ).get("target_callable"),
        "primary_observed": primary_observed,
        "source_argv": source_argv,
        "source_fixtures": source_fixtures,
        "token_rewrites": token_rewrites,
        "additional_actual_args": additional,
        "actual_argv_template": actual_argv,
        "actual_fixtures": descriptors,
        "fixture_generator": (
            "mixed"
            if {item["generator"] for item in descriptors}
            == {"existing", "runtime"}
            else (
                f"runtime:{binding_id}"
                if descriptors and descriptors[0]["generator"] == "runtime"
                else descriptors[0]["generator"]
            )
            if descriptors
            else "not_applicable"
        ),
        "generated_fixture_assertions": [
            item["assertion"]
            for item in descriptors
            if item["assertion"]
        ],
        "expectation": case["expected"],
        "actual_execution": {
            "kind": observation_kind,
            "test_node": evidence_node,
            "target_callable": (
                case.get("harness", {}) or {}
            ).get("target_callable"),
        },
        "call_sequence": _observation_sequence(
            observations,
            actual_argv,
            observation_kind == "public_cli",
        ),
    }


def _load_observations(path: Path) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        node = record["test_node"]
        result.setdefault(node, []).append(record)
    for records in result.values():
        records.sort(
            key=lambda item: (
                item.get("call_index")
                if isinstance(item.get("call_index"), int)
                else 999_999
            )
        )
        for index, record in enumerate(records):
            record.setdefault("call_index", index)
            record.setdefault(
                "purpose",
                "primary" if record["call_index"] == 0 else "observation",
            )
    return result


def _contract_expectations(
    cases: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    parents = {case["id"]: case for case in cases}
    variants: dict[str, dict[str, Any]] = {}
    for case in cases:
        rows = {
            row["variant_id"]: row
            for row in case.get("argv_matrix", [])
            if isinstance(row, dict) and row.get("variant_id")
        }
        variant_ids = set(case.get("variant_ids") or [])
        variant_ids.update(rows)
        for variant_id in variant_ids:
            variants[variant_id] = {
                "parent_id": case["id"],
                "variant_id": variant_id,
                "argv_row": rows.get(variant_id),
                "case": case,
            }
    return parents, variants


def _git(
    project_root: Path,
    *args: str,
    input_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=project_root,
        input=input_bytes,
        stdin=subprocess.DEVNULL if input_bytes is None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _git_show_bytes(project_root: Path, spec: str) -> bytes:
    result = _git(project_root, "show", spec)
    if result.returncode != 0:
        raise AssertionError(
            f"git show failed for {spec}: {result.stderr.decode(errors='replace')}"
        )
    return result.stdout


def _git_blob_sha1(project_root: Path, spec: str) -> str:
    result = _git(project_root, "rev-parse", spec)
    if result.returncode != 0:
        raise AssertionError(
            f"git rev-parse failed for {spec}: "
            f"{result.stderr.decode(errors='replace')}"
        )
    return result.stdout.decode("ascii").strip()


def _collect_inventory(path: Path) -> list[str]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item
        for item in value
    ):
        raise AssertionError(f"invalid collect inventory: {path}")
    if len(value) != len(set(value)):
        raise AssertionError(f"duplicate collect inventory nodes: {path}")
    return value


def _evidence_index(
    values: list[dict[str, Any]],
    key: str,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for value in values:
        owner = value.get(key)
        if not isinstance(owner, str) or owner in result:
            raise AssertionError(f"invalid or duplicate evidence key: {owner!r}")
        result[owner] = value
    return result


def _build_evidence_graph(
    selected_cases: list[dict[str, Any]],
    manifest: dict[str, Any],
    inventory: list[str],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    inventory_set = set(inventory)
    case_evidence = _evidence_index(
        manifest["case_evidence"],
        "contract_case_id",
    )
    variant_evidence = _evidence_index(
        manifest["variant_evidence"],
        "contract_case_id",
    )
    expected_parents = {case["id"] for case in selected_cases}
    expected_variants = {
        variant_id
        for case in selected_cases
        for variant_id in (case.get("variant_ids") or [])
    }
    if set(case_evidence) != expected_parents:
        raise AssertionError("evidence manifest parent set does not match source")
    if set(variant_evidence) != expected_variants:
        raise AssertionError("evidence manifest variant set does not match source")

    parents: list[dict[str, Any]] = []
    variants: list[dict[str, Any]] = []
    counted_records: list[dict[str, Any]] = []
    for case in selected_cases:
        case_id = case["id"]
        group = case_id.split("-")[1]
        declared_variants = list(case.get("variant_ids") or [])
        evidence = case_evidence[case_id]
        if evidence.get("group") != group:
            raise AssertionError(f"parent group mismatch: {case_id}")
        if declared_variants:
            if evidence.get("evidence_mode") != "variants":
                raise AssertionError(f"parent mode mismatch: {case_id}")
            if evidence.get("direct_evidence_node") is not None:
                raise AssertionError(f"variant parent has direct evidence: {case_id}")
            if list(evidence.get("variant_ids") or []) != declared_variants:
                raise AssertionError(f"parent variant set mismatch: {case_id}")
            parents.append({
                "contract_case_id": case_id,
                "group": group,
                "evidence_mode": "variants",
                "variant_ids": declared_variants,
                "direct_evidence_node": None,
            })
            for variant_id in declared_variants:
                variant = variant_evidence[variant_id]
                if variant.get("parent_id") != case_id:
                    raise AssertionError(f"variant parent mismatch: {variant_id}")
                if variant.get("group") != group:
                    raise AssertionError(f"variant group mismatch: {variant_id}")
                node = variant.get("evidence_node")
                if node not in inventory_set:
                    raise AssertionError(f"variant evidence is not collected: {node}")
                variants.append({
                    "contract_case_id": variant_id,
                    "parent_id": case_id,
                    "group": group,
                    "evidence_node": node,
                })
                counted_records.append({
                    "evidence_node": node,
                    "owner_kind": "variant",
                    "owner_id": variant_id,
                    "counted": True,
                })
        else:
            if evidence.get("evidence_mode") != "direct":
                raise AssertionError(f"parent mode mismatch: {case_id}")
            if list(evidence.get("variant_ids") or []):
                raise AssertionError(f"direct parent has variants: {case_id}")
            node = evidence.get("direct_evidence_node")
            if node not in inventory_set:
                raise AssertionError(f"parent evidence is not collected: {node}")
            parents.append({
                "contract_case_id": case_id,
                "group": group,
                "evidence_mode": "direct",
                "variant_ids": [],
                "direct_evidence_node": node,
            })
            counted_records.append({
                "evidence_node": node,
                "owner_kind": "parent",
                "owner_id": case_id,
                "counted": True,
            })

    auxiliary = [dict(item) for item in manifest["auxiliary"]]
    for item in auxiliary:
        if item.get("counted") is not False:
            raise AssertionError("auxiliary evidence must not be counted")
        node = item.get("evidence_node")
        if node not in inventory_set:
            raise AssertionError(f"auxiliary evidence is not collected: {node}")
    evidence_records = [
        {
            **record,
            "counted": False,
        }
        for record in auxiliary
    ]
    evidence_records.extend(counted_records)
    order = {node: index for index, node in enumerate(inventory)}
    evidence_records.sort(key=lambda item: order[item["evidence_node"]])
    nodes = [item["evidence_node"] for item in evidence_records]
    owners = [
        (item["owner_kind"], item["owner_id"])
        for item in evidence_records
        if item["counted"]
    ]
    if len(nodes) != len(set(nodes)):
        raise AssertionError("evidence nodes are not unique")
    if len(owners) != len(set(owners)):
        raise AssertionError("evidence owners are not unique")
    return parents, variants, evidence_records, auxiliary


def _fixture_sha256(
    project_root: Path,
    fixture_dir: Path,
    path: Path,
) -> str:
    relative = path.relative_to(fixture_dir).as_posix()
    if (
        relative in {
            "capture-metadata.json",
            "execution-observations.jsonl",
            "fixture-mutations.json",
        }
        and not fixture_dir.resolve().is_relative_to(project_root.resolve())
    ):
        return sha256_bytes(path.read_bytes())
    return sha256_working_file(
        project_root,
        project_root / "tests" / "fixtures" / "contracts" / relative,
    )


def _source_metadata(
    project_root: Path,
    fixture_dir: Path,
    evidence_manifest: dict[str, Any],
    source_path: Path,
    inventory_path: Path,
    evidence_path: Path,
    fixture_manifest_path: Path,
    capture_metadata_path: Path,
) -> dict[str, Any]:
    provenance = evidence_manifest["provenance"]

    source_snapshot_commit = resolve_commit(
        project_root,
        fixture_dir,
        provenance["source_snapshot_commit"],
        "source_snapshot_commit",
    )
    se_approval_commit = resolve_commit(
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
    approval_path = provenance["approval_path"]
    precedence_path = "docs/testing/interface-test-cases.yaml"
    source_bytes = git_show_bytes(
        project_root,
        source_snapshot_commit,
        "docs/testing/interface-test-cases.yaml",
    )
    approval_bytes = git_show_bytes(
        project_root,
        se_approval_commit,
        approval_path,
    )
    precedence_bytes = git_show_bytes(
        project_root,
        precedence_commit,
        precedence_path,
    )
    if source_path.read_text(encoding="utf-8") != source_bytes.decode("utf-8"):
        raise AssertionError("working source differs from snapshot")
    if (
        (project_root / approval_path).read_text(encoding="utf-8")
        != approval_bytes.decode("utf-8")
    ):
        raise AssertionError("working approval differs from approval commit")
    for commit in (source_snapshot_commit, se_approval_commit, precedence_commit):
        result = _git(project_root, "cat-file", "-t", commit)
        if result.returncode != 0 or result.stdout.decode().strip() != "commit":
            raise AssertionError(f"missing commit: {commit}")
    if not is_ancestor(
        project_root,
        precedence_commit,
        se_approval_commit,
    ):
        raise AssertionError("precedence commit is not an approval ancestor")
    capture_metadata = json.loads(
        capture_metadata_path.read_text(encoding="utf-8")
    )
    fingerprint = capture_fingerprint(capture_metadata)
    if capture_metadata.get("capture_fingerprint_sha256") != fingerprint:
        raise AssertionError("capture metadata fingerprint mismatch")
    current_head = git_head(project_root)
    capture_base_commit = capture_metadata["capture_base_commit"]
    if capture_metadata["head_at_capture"] != capture_base_commit:
        raise AssertionError("capture head and capture base differ")
    validate_capture_head(
        project_root,
        capture_base_commit,
        current_head,
    )
    return {
        "schema_version": "1.1",
        "source": "docs/testing/interface-test-cases.yaml",
        "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "working_tree_sha256": sha256_bytes(source_bytes),
        "source_git_blob_sha1": git_blob_sha1(
            project_root,
            source_snapshot_commit,
            "docs/testing/interface-test-cases.yaml",
        ),
        "approval_path": approval_path,
        "approval_sha256": hashlib.sha256(approval_bytes).hexdigest(),
        "approval_git_blob_sha1": git_blob_sha1(
            project_root,
            se_approval_commit,
            approval_path,
        ),
        "precedence_sha256": hashlib.sha256(precedence_bytes).hexdigest(),
        "precedence_git_blob_sha1": git_blob_sha1(
            project_root,
            precedence_commit,
            precedence_path,
        ),
        "provenance": {
            "source_snapshot_commit": provenance["source_snapshot_commit"],
            "source_snapshot_resolved_commit": source_snapshot_commit,
            "se_approval_commit": provenance["se_approval_commit"],
            "se_approval_resolved_commit": se_approval_commit,
            "precedence_commit": provenance["precedence_commit"],
            "precedence_resolved_commit": precedence_commit,
            "capture_base_commit": capture_metadata["capture_base_commit"],
            "capture_base_resolved_commit": capture_base_commit,
        },
        "requirements": provenance["requirements"],
        "requirements_sha256": sha256_working_file(
            project_root,
            project_root / provenance["requirements"],
        ),
        "requirements_lock": provenance["requirements_lock"],
        "requirements_lock_sha256": sha256_working_file(
            project_root,
            project_root / provenance["requirements_lock"],
        ),
        "scope_groups": list(provenance["scope_groups"]),
        "collect_inventory_sha256": _fixture_sha256(
            project_root,
            fixture_dir,
            inventory_path,
        ),
        "execution_evidence_manifest_sha256": _fixture_sha256(
            project_root,
            fixture_dir,
            evidence_path,
        ),
        "fixture_generator_manifest_sha256": _fixture_sha256(
            project_root,
            fixture_dir,
            fixture_manifest_path,
        ),
        "execution_observations_sha256": _fixture_sha256(
            project_root,
            fixture_dir,
            fixture_dir / "execution-observations.jsonl"
        ),
        "capture_metadata": "capture-metadata.json",
        "capture_metadata_sha256": _fixture_sha256(
            project_root,
            fixture_dir,
            capture_metadata_path,
        ),
        "capture_fingerprint_sha256": fingerprint,
        "capture_selection": capture_metadata["selection"],
        "capture_command": capture_metadata["pytest_command"],
    }


def _execution_binding_content_identity(
    metadata: dict[str, Any],
    expectation_hashes: dict[str, str],
) -> dict[str, Any]:
    return {
        "source_sha256": metadata["source_sha256"],
        "source_git_blob_sha1": metadata["source_git_blob_sha1"],
        "approval_sha256": metadata["approval_sha256"],
        "approval_git_blob_sha1": metadata["approval_git_blob_sha1"],
        "precedence_sha256": metadata["precedence_sha256"],
        "precedence_git_blob_sha1": metadata["precedence_git_blob_sha1"],
        "expectation_hashes": expectation_hashes,
    }


def _merge_fixture_mutations(
    manifest: dict[str, Any],
    path: Path,
) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise AssertionError(f"fixture mutation file must be a list: {path}")
    seen: set[tuple[str, str]] = set()
    for record in records:
        binding_id = record.get("binding_id")
        source = record.get("source")
        mutation = record.get("mutation")
        if not isinstance(binding_id, str) or not isinstance(source, str):
            raise AssertionError(f"invalid fixture mutation record: {record!r}")
        key = (binding_id, source)
        if key in seen:
            raise AssertionError(f"duplicate fixture mutation record: {key!r}")
        seen.add(key)
        matches = [
            rule
            for rule in manifest["binding_fixtures"].get(binding_id, [])
            if rule.get("source") == source
        ]
        if len(matches) != 1:
            raise AssertionError(
                f"fixture mutation has no unique rule: {binding_id}: {source}"
            )
        if not isinstance(mutation, dict):
            raise AssertionError(f"fixture mutation rule is missing: {record!r}")
        if set(mutation) != {
            "function",
            "operations",
            "final_sha256",
            "final_sha256_policy",
        }:
            raise AssertionError(
                f"fixture mutation shape is invalid: {record!r}"
            )
        if mutation["function"] != MUTATION_GENERATOR:
            raise AssertionError(
                f"fixture mutation function is invalid: {record!r}"
            )
        if not isinstance(mutation["operations"], list):
            raise AssertionError(
                f"fixture mutation operations are invalid: {record!r}"
            )
        if (
            not isinstance(mutation["final_sha256"], str)
            or len(mutation["final_sha256"]) != 64
            or any(
                character not in "0123456789abcdef"
                for character in mutation["final_sha256"]
            )
        ):
            raise AssertionError(
                f"fixture mutation hash is invalid: {record!r}"
            )
        if mutation["final_sha256_policy"] not in {
            "fixed",
            "resolved_at_runtime",
        }:
            raise AssertionError(
                f"fixture mutation hash policy is invalid: {record!r}"
            )
        if (
            matches[0].get("path") is not None
            and record.get("path") != matches[0]["path"]
        ):
            raise AssertionError(
                f"fixture mutation path mismatch: {record!r}"
            )
        if record.get("template") != matches[0].get("template"):
            raise AssertionError(
                f"fixture mutation template mismatch: {record!r}"
            )
        declared = matches[0].get("mutation")
        if isinstance(declared, dict) and declared.get("operations"):
            declared_operations = declared["operations"]
            declared_paths = {
                operation.get("path")
                for operation in declared_operations
            }
            merged_operations = [
                *declared_operations,
                *[
                    operation
                    for operation in mutation["operations"]
                    if operation.get("path") not in declared_paths
                ],
            ]
            mutation = {
                **mutation,
                "operations": merged_operations,
                "final_sha256_policy": (
                    "resolved_at_runtime"
                    if mutation_has_placeholders(declared_operations)
                    or mutation["final_sha256_policy"] == "resolved_at_runtime"
                    else "fixed"
                ),
            }
        matches[0]["mutation"] = mutation
    return records


def generate_registry(
    project_root: Path,
    fixture_dir: Path,
) -> dict[str, Any]:
    source_path = project_root / "docs/testing/interface-test-cases.yaml"
    inventory_path = fixture_dir / "collect-inventory.json"
    evidence_path = fixture_dir / "execution-evidence-manifest.json"
    fixture_manifest_path = fixture_dir / "fixture-generator-manifest.json"
    capture_metadata_path = fixture_dir / "capture-metadata.json"
    selected_cases = [
        case
        for case in yaml.safe_load(source_path.read_text(encoding="utf-8"))
        if case["id"].split("-")[1] in GROUPS
    ]
    cases = {case["id"]: case for case in selected_cases}
    inventory = _collect_inventory(inventory_path)
    evidence_manifest = json.loads(evidence_path.read_text(encoding="utf-8"))
    parents, evidence_variants, evidence_records, auxiliary = _build_evidence_graph(
        selected_cases,
        evidence_manifest,
        inventory,
    )
    observations = _load_observations(
        fixture_dir / "execution-observations.jsonl"
    )
    manifest = json.loads(fixture_manifest_path.read_text(encoding="utf-8"))
    mutation_path = fixture_dir / "fixture-mutations.json"
    mutation_records = _merge_fixture_mutations(manifest, mutation_path)
    for generator_ref in manifest["generators"].values():
        generator_path, separator, generator_name = generator_ref.partition("::")
        if not separator or not (project_root / generator_path).is_file():
            raise AssertionError(
                f"fixture generator manifest points to missing module: {generator_ref}"
            )
        if not generator_name:
            raise AssertionError(
                f"fixture generator manifest lacks callable: {generator_ref}"
            )

    evidence_by_owner = {
        record["owner_id"]: record["evidence_node"]
        for record in evidence_records
        if record["counted"]
    }
    bindings: list[dict[str, Any]] = []
    for contract_case_id, case in cases.items():
        variant_ids = list(case.get("variant_ids") or [])
        if variant_ids:
            binding_variants = [
                _make_entry(
                    case,
                    variant_id,
                    observations.get(evidence_by_owner[variant_id], []),
                    evidence_by_owner[variant_id],
                    project_root,
                    fixture_dir,
                    manifest,
                )
                for variant_id in variant_ids
            ]
            direct = None
        else:
            direct = _make_entry(
                case,
                contract_case_id,
                observations.get(evidence_by_owner[contract_case_id], []),
                evidence_by_owner[contract_case_id],
                project_root,
                fixture_dir,
                manifest,
            )
            binding_variants = []
        bindings.append({
            "contract_case_id": contract_case_id,
            "group": case["id"].split("-")[1],
            "source_fixtures": _source_fixtures(case, contract_case_id),
            "source_argv": _source_argv(case, contract_case_id),
            "expectation": case["expected"],
            "direct_binding": direct,
            "variant_bindings": binding_variants,
        })
    parent_expectations, variant_expectations = _contract_expectations(
        selected_cases
    )
    metadata = _source_metadata(
        project_root,
        fixture_dir,
        evidence_manifest,
        source_path,
        inventory_path,
        evidence_path,
        fixture_manifest_path,
        capture_metadata_path,
    )
    metadata["fixture_mutations_sha256"] = (
        _fixture_sha256(project_root, fixture_dir, mutation_path)
        if mutation_path.exists()
        else None
    )
    counts = {
        "parents": len(selected_cases),
        "variants": len(evidence_variants),
        "collected_nodes": len(inventory),
        "behavior_evidence_nodes": len(evidence_variants)
        + sum(
            1
            for parent in parents
            if parent["evidence_mode"] == "direct"
        ),
        "auxiliary_nodes": len(auxiliary),
    }
    expectation_hashes = {
        "algorithm": "sha256-canonical-json-1.0",
        "parents": _hash(parent_expectations),
        "variants": _hash(variant_expectations),
    }
    content_identity = _execution_binding_content_identity(
        metadata,
        expectation_hashes,
    )
    generated = {
        **metadata,
        "fixture_generators": manifest["generators"],
        "expectation_hashes": expectation_hashes,
        "counts": counts,
        "auxiliary": auxiliary,
        "parents": parents,
        "variants": evidence_variants,
        "evidence_records": evidence_records,
        "execution_bindings": {
            "algorithm": "sha256-canonical-json-1.0",
            "content_identity": content_identity,
            "sha256": _hash({
                "content_identity": content_identity,
                "cases": bindings,
            }),
            "cases": bindings,
        },
    }
    if counts["behavior_evidence_nodes"] != sum(
        1 for record in evidence_records if record["counted"]
    ):
        raise AssertionError("behavior evidence count mismatch")
    return generated


def write_registry(project_root: Path, fixture_dir: Path) -> Path:
    path = fixture_dir / "contract-case-registry.json"
    path.write_text(
        json.dumps(
            generate_registry(project_root, fixture_dir),
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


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
    parser.add_argument(
        "--registry",
        type=Path,
        default=None,
        help="Committed registry to compare in --check mode.",
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    project_root = args.project_root.resolve()
    fixture_dir = args.fixture_dir.resolve()
    default_fixture_dir = (
        Path(__file__).resolve().parent.parent / "fixtures" / "contracts"
    ).resolve()
    if (
        fixture_dir == default_fixture_dir
        and args.registry is None
        and not capture_is_active()
    ):
        ensure_current_capture(project_root, fixture_dir)
    generated = generate_registry(project_root, fixture_dir)
    if args.check:
        registry_path = (
            args.registry
            if args.registry is not None
            else fixture_dir / "contract-case-registry.json"
        )
        committed = json.loads(
            registry_path.read_text(encoding="utf-8")
        )
        if generated != committed:
            raise SystemExit("contract case registry is not reproducible")
        return 0
    write_registry(project_root, fixture_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
