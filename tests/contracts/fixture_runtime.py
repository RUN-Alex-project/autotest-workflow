from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable, Mapping

import yaml

from tests.contracts.provenance import (
    sha256_working_file,
    working_file_bytes,
)


EXISTING_GENERATOR = "tests/contracts/fixture_runtime.py::validate_existing_fixture"
MUTATION_GENERATOR = "tests/contracts/fixture_runtime.py::apply_patch_operations"


def _resolve_value(
    value: str,
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> str:
    return (
        value.replace("<fixture_dir>", str(fixture_dir))
        .replace("<project_root>", str(project_root))
        .replace("<tmp_path>", str(tmp_path))
    )


def resolve_path(
    value: str,
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> Path:
    return Path(
        _resolve_value(
            value,
            fixture_dir=fixture_dir,
            project_root=project_root,
            tmp_path=tmp_path,
        )
    )


def tree_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    for child in sorted(path.rglob("*")):
        if not child.is_file():
            continue
        relative = child.relative_to(path).as_posix()
        if relative in {
            ".git/index",
            ".git/COMMIT_EDITMSG",
        } or relative.startswith(".git/logs/"):
            continue
        digest.update(relative.encode("utf-8"))
        digest.update(child.read_bytes())
    return digest.hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _semantic_sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _load_structured(path: Path) -> Any:
    if path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _write_structured_as(path: Path, document: Any, format_path: Path) -> None:
    if format_path.suffix == ".json":
        path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return
    path.write_text(
        yaml.safe_dump(
            document,
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
        newline="\n",
    )


def _write_structured(path: Path, document: Any) -> None:
    _write_structured_as(path, document, path)


def mutation_has_placeholders(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            mutation_has_placeholders(item) for item in value.values()
        )
    if isinstance(value, str):
        return any(
            token in value
            for token in (
                "<fixture_dir>",
                "<project_root>",
                "<tmp_path>",
                "<fixture_sha256:",
                "<runtime_fixture_sha256:",
            )
        )
    if isinstance(value, list):
        return any(mutation_has_placeholders(item) for item in value)
    return False


def _resolve_fixture_sha256_tokens(
    value: Any,
    *,
    fixture_dir: Path,
    project_root: Path,
) -> Any:
    if isinstance(value, str):
        match = re.fullmatch(
            r"<(runtime_)?fixture_sha256:([^>]+)>",
            value,
        )
        if match is None:
            return value
        source = fixture_dir / match.group(2)
        if not source.is_file():
            raise AssertionError(f"fixture hash source is missing: {source}")
        if match.group(1) == "runtime_":
            return file_sha256(source)
        return sha256_working_file(project_root, source)
    if isinstance(value, list):
        return [
            _resolve_fixture_sha256_tokens(
                item,
                fixture_dir=fixture_dir,
                project_root=project_root,
            )
            for item in value
        ]
    if isinstance(value, dict):
        return {
            key: _resolve_fixture_sha256_tokens(
                item,
                fixture_dir=fixture_dir,
                project_root=project_root,
            )
            for key, item in value.items()
        }
    return value


def resolve_mutation_values(
    value: Any,
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> Any:
    if isinstance(value, str):
        hashed_value = _resolve_fixture_sha256_tokens(
            value,
            fixture_dir=fixture_dir,
            project_root=project_root,
        )
        if hashed_value != value:
            return hashed_value
        return _resolve_value(
            value,
            fixture_dir=fixture_dir,
            project_root=project_root,
            tmp_path=tmp_path,
        )
    if isinstance(value, list):
        return [
            resolve_mutation_values(
                item,
                fixture_dir=fixture_dir,
                project_root=project_root,
                tmp_path=tmp_path,
            )
            for item in value
        ]
    if isinstance(value, dict):
        return {
            key: resolve_mutation_values(
                item,
                fixture_dir=fixture_dir,
                project_root=project_root,
                tmp_path=tmp_path,
            )
            for key, item in value.items()
        }
    return value


def _pointer_parts(pointer: str) -> list[str]:
    if pointer in {"", "/"}:
        return []
    if not pointer.startswith("/"):
        raise ValueError(f"invalid JSON pointer: {pointer!r}")
    return [
        part.replace("~1", "/").replace("~0", "~")
        for part in pointer[1:].split("/")
    ]


def _get_parent(document: Any, pointer: str) -> tuple[Any, str]:
    parts = _pointer_parts(pointer)
    if not parts:
        raise ValueError("mutation cannot replace the document root")
    current = document
    for part in parts[:-1]:
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current, parts[-1]


def apply_patch_operations(document: Any, operations: list[Mapping[str, Any]]) -> Any:
    for operation in operations:
        op = operation.get("op")
        pointer = str(operation.get("path", ""))
        parent, key = _get_parent(document, pointer)
        if op == "remove":
            if isinstance(parent, list):
                del parent[int(key)]
            else:
                del parent[key]
        elif op in {"add", "replace"}:
            value = operation.get("value")
            if isinstance(parent, list):
                index = int(key)
                if op == "add":
                    parent.insert(index, value)
                else:
                    parent[index] = value
            else:
                parent[key] = value
        else:
            raise ValueError(f"unsupported mutation operation: {op!r}")
    return document


def diff_documents(before: Any, after: Any, pointer: str = "") -> list[dict[str, Any]]:
    if type(before) is not type(after):
        return [{"op": "replace", "path": pointer or "/", "value": after}]
    if isinstance(before, dict):
        operations: list[dict[str, Any]] = []
        for key in sorted(set(before) - set(after)):
            operations.append({"op": "remove", "path": f"{pointer}/{key}"})
        for key in sorted(set(after) - set(before)):
            operations.append({
                "op": "add",
                "path": f"{pointer}/{key}",
                "value": after[key],
            })
        for key in sorted(set(before) & set(after)):
            operations.extend(
                diff_documents(before[key], after[key], f"{pointer}/{key}")
            )
        return operations
    if isinstance(before, list):
        if len(before) != len(after):
            return [{"op": "replace", "path": pointer or "/", "value": after}]
        operations = []
        for index, (left, right) in enumerate(zip(before, after)):
            operations.extend(
                diff_documents(left, right, f"{pointer}/{index}")
            )
        return operations
    if before != after:
        return [{"op": "replace", "path": pointer or "/", "value": after}]
    return []


def apply_declared_mutation(
    path: Path,
    mutation: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> Path:
    function = mutation.get("function")
    if function != MUTATION_GENERATOR:
        raise AssertionError(f"unknown mutation function: {function!r}")
    operations = resolve_mutation_values(
        mutation.get("operations"),
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    if not isinstance(operations, list):
        raise AssertionError(f"mutation operations are missing: {mutation!r}")
    document = _load_structured(path)
    apply_patch_operations(document, operations)
    _write_structured(path, document)
    return path


def validate_declared_mutation(
    path: Path,
    mutation: Mapping[str, Any],
) -> None:
    expected = mutation.get("final_sha256")
    if not isinstance(expected, str) or file_sha256(path) != expected:
        raise AssertionError(
            f"final mutated fixture hash mismatch: {path}: "
            f"{file_sha256(path)} != {expected!r}"
        )


def validate_mutated_fixture(
    template: Path,
    path: Path,
    mutation: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> None:
    resolved = {
        **mutation,
        "operations": resolve_mutation_values(
            mutation.get("operations"),
            fixture_dir=fixture_dir,
            project_root=project_root,
            tmp_path=tmp_path,
        ),
    }
    expected = calculate_mutated_fixture_sha256(
        template,
        resolved,
        target=path,
        fixture_dir=fixture_dir,
        project_root=project_root,
    )
    observed = file_sha256(path)
    if observed != expected:
        raise AssertionError(
            f"final mutated fixture hash mismatch: {path}: "
            f"{observed} != {expected}"
        )


def calculate_mutated_fixture_sha256(
    template: Path,
    mutation: Mapping[str, Any],
    *,
    target: Path,
    fixture_dir: Path | None = None,
    project_root: Path,
) -> str:
    document = _load_structured(template)
    operations = mutation.get("operations")
    if not isinstance(operations, list):
        raise AssertionError(f"mutation operations are missing: {mutation!r}")
    operations = _resolve_fixture_sha256_tokens(
        operations,
        fixture_dir=fixture_dir or target.parent,
        project_root=project_root,
    )
    apply_patch_operations(document, operations)
    temporary = (
        target.parent
        / f".{target.stem}.mutation-expected{target.suffix}"
    )
    temporary.parent.mkdir(parents=True, exist_ok=True)
    _write_structured_as(temporary, document, target)
    try:
        return file_sha256(temporary)
    finally:
        temporary.unlink(missing_ok=True)


def _write_sentinels(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "sentinel.txt").write_text(
        "generated contract fixture\n",
        encoding="utf-8",
    )
    nested = root / "nested" / "sentinel.txt"
    nested.parent.mkdir(parents=True, exist_ok=True)
    nested.write_text(
        "nested generated contract fixture\n",
        encoding="utf-8",
    )


def _target(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> Path:
    return resolve_path(
        str(descriptor["path"]),
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )


def materialize_template_fixture(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    template_name = descriptor.get("template")
    if not isinstance(template_name, str) or not template_name:
        raise AssertionError(f"template fixture lacks explicit template: {descriptor!r}")
    template = fixture_dir / template_name
    if not template.is_file():
        raise AssertionError(f"explicit fixture template is missing: {template}")
    target.parent.mkdir(parents=True, exist_ok=True)
    mutation = descriptor.get("mutation")
    if template.resolve() == target.resolve() and not isinstance(mutation, Mapping):
        return {
            "path": str(target),
            "kind": "file",
            "sha256": sha256_working_file(project_root, target),
            "created": True,
            "template": template_name,
            "mutation": mutation,
        }
    if not isinstance(mutation, Mapping) and template.suffix == target.suffix:
        target.write_bytes(working_file_bytes(project_root, template))
        return {
            "path": str(target),
            "kind": "file",
            "sha256": file_sha256(target),
            "created": True,
            "template": template_name,
            "mutation": mutation,
        }
    document = _load_structured(template)
    if isinstance(mutation, Mapping):
        if mutation.get("function") != MUTATION_GENERATOR:
            raise AssertionError(
                f"unknown mutation function: {mutation.get('function')!r}"
            )
        operations = resolve_mutation_values(
            mutation.get("operations"),
            fixture_dir=fixture_dir,
            project_root=project_root,
            tmp_path=tmp_path,
        )
        if not isinstance(operations, list):
            raise AssertionError(f"mutation operations are missing: {mutation!r}")
        apply_patch_operations(document, operations)
    _write_structured_as(target, document, target)
    if isinstance(mutation, Mapping):
        validate_mutated_fixture(
            template,
            target,
            mutation,
            fixture_dir=fixture_dir,
            project_root=project_root,
            tmp_path=tmp_path,
        )
    return {
        "path": str(target),
        "kind": "file",
        "sha256": file_sha256(target),
        "created": True,
        "template": template_name,
        "mutation": mutation,
    }


def materialize_git_repository(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    target.mkdir(parents=True, exist_ok=True)
    (target / "pytest.ini").write_text(
        "[pytest]\ntestpaths = tests\n",
        encoding="utf-8",
    )
    sample = target / "tests" / "test_sample.py"
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_text(
        "def test_contract_sample():\n"
        "    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )
    git_dir = target / ".git"
    if not git_dir.is_dir():
        subprocess.run(
            ["git", "init", "-q"],
            cwd=target,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
    subprocess.run(
        ["git", "config", "user.name", "Contract Fixture"],
        cwd=target,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "contract@example.invalid"],
        cwd=target,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    subprocess.run(
        ["git", "add", "pytest.ini", "tests/test_sample.py"],
        cwd=target,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    staged = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=target,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if staged.returncode != 0:
        env = os.environ.copy()
        env.update(
            {
                "GIT_AUTHOR_DATE": "2026-11-18T00:00:00Z",
                "GIT_COMMITTER_DATE": "2026-11-18T00:00:00Z",
            }
        )
        subprocess.run(
            ["git", "commit", "-q", "-m", "fixture"],
            cwd=target,
            env=env,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
    return {
        "path": str(target),
        "kind": "directory",
        "sha256": tree_sha256(target),
        "created": True,
        "structure": "git_repository",
        "git_dir": str(git_dir),
    }


def materialize_run_tree(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    target.mkdir(parents=True, exist_ok=True)
    (target / "run.yaml").write_text(
        'schema_version: "1.0"\n'
        'run_id: "RUN-CONTRACT-RUN-TREE"\n'
        'status: "in_progress"\n',
        encoding="utf-8",
    )
    nested = target / "nested" / "candidate.yaml"
    nested.parent.mkdir(parents=True, exist_ok=True)
    nested.write_text(
        'schema_version: "1.0"\n'
        'run_id: "RUN-CONTRACT-NESTED"\n',
        encoding="utf-8",
    )
    return {
        "path": str(target),
        "kind": "directory",
        "sha256": tree_sha256(target),
        "created": True,
        "structure": "run_tree",
    }


def materialize_target_tree(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    _write_sentinels(target)
    return {
        "path": str(target),
        "kind": "directory",
        "sha256": tree_sha256(target),
        "created": True,
        "structure": "target_tree",
    }


def materialize_skills_source(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    target.mkdir(parents=True, exist_ok=True)
    for index in range(5):
        skill = target / f"skill-{index}"
        skill.mkdir(parents=True, exist_ok=True)
        (skill / "SKILL.md").write_text(
            "---\n"
            f"name: skill-{index}\n"
            "version: 1.0.0\n"
            "handoff_contracts: []\n"
            "---\n",
            encoding="utf-8",
        )
    return {
        "path": str(target),
        "kind": "directory",
        "sha256": tree_sha256(target),
        "created": True,
        "structure": "skills_source",
    }


def materialize_output_tree(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    target.mkdir(parents=True, exist_ok=True)
    (target / "test_cases.xmind").write_text(
        "existing output fixture\n",
        encoding="utf-8",
    )
    nested = target / "nested" / "sentinel.txt"
    nested.parent.mkdir(parents=True, exist_ok=True)
    nested.write_text("nested output sentinel\n", encoding="utf-8")
    return {
        "path": str(target),
        "kind": "directory",
        "sha256": tree_sha256(target),
        "created": True,
        "structure": "output_tree",
    }


def materialize_large_design(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    target.mkdir(parents=True, exist_ok=True)
    count = descriptor.get("count")
    if not isinstance(count, int) or count < 1:
        raise AssertionError(
            f"large design fixture lacks a positive count: {descriptor!r}"
        )
    source = _load_structured(fixture_dir / "test_cases.yaml")
    template = source["test_cases"][0]
    cases: list[dict[str, Any]] = []
    case_ids: list[str] = []
    for index in range(count):
        case = deepcopy(template)
        case_id = f"TC-BULK-{index:05d}"
        case["id"] = case_id
        case["requirement_ids"] = ["SR-BULK-001"]
        case["input_order"] = index
        cases.append(case)
        case_ids.append(case_id)
    source["test_cases"] = cases
    source_path = target / "test_cases.yaml"
    _write_structured(source_path, source)

    design = _load_structured(fixture_dir / "valid-design.yaml")
    design["test_cases"] = cases
    design["requirement_traceability"] = [
        {
            "requirement_id": "SR-BULK-001",
            "module": "contracts",
            "layer": "interface",
            "case_ids": case_ids,
        }
    ]
    design["coverage_matrix"] = [
        {
            "module": "contracts",
            "layer": "interface",
            "target_object": "bulk-render",
            "dimensions": ["normal"],
            "case_ids": case_ids,
            "exclusion_reason": None,
        }
    ]
    artifact = design["artifacts"][0]
    source_hash = file_sha256(source_path)
    artifact.update(
        {
            "path": "test_cases.yaml",
            "source_test_cases_path": "test_cases.yaml",
            "sha256": source_hash,
            "source_test_cases_sha256": source_hash,
            "source_test_cases_semantic_sha256": _semantic_sha256(source),
        }
    )
    _write_structured(target / "design.yaml", design)
    return {
        "path": str(target),
        "kind": "directory",
        "sha256": tree_sha256(target),
        "created": True,
        "structure": "large_design",
        "case_count": count,
    }


def materialize_fixture_tree(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    _write_sentinels(target)
    return {
        "path": str(target),
        "kind": "directory",
        "sha256": tree_sha256(target),
        "created": True,
        "structure": "fixture_tree",
    }


def materialize_symlink(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    link_target_value = descriptor.get("link_target")
    if not isinstance(link_target_value, str) or not link_target_value:
        raise AssertionError(f"symlink fixture lacks link_target: {descriptor!r}")
    link_target = resolve_path(
        link_target_value,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    _write_sentinels(link_target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        if not target.is_symlink() or target.resolve() != link_target.resolve():
            raise AssertionError(f"invalid existing symlink fixture: {target}")
    else:
        target.symlink_to(link_target, target_is_directory=True)
    return {
        "path": str(target),
        "kind": "symlink",
        "sha256": None,
        "target": str(link_target),
        "created": True,
        "structure": "symlink",
    }


def materialize_runtime_fixture(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    structure = descriptor.get("structure")
    dispatch = {
        "git_repository": materialize_git_repository,
        "large_design": materialize_large_design,
        "run_tree": materialize_run_tree,
        "target_tree": materialize_target_tree,
        "skills_source": materialize_skills_source,
        "output_tree": materialize_output_tree,
        "fixture_tree": materialize_fixture_tree,
        "symlink": materialize_symlink,
    }
    if structure in dispatch:
        return dispatch[structure](
            descriptor,
            fixture_dir=fixture_dir,
            project_root=project_root,
            tmp_path=tmp_path,
        )
    return materialize_template_fixture(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )


def validate_existing_fixture(
    descriptor: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> dict[str, Any]:
    target = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    if not target.exists():
        raise AssertionError(f"missing existing contract fixture: {target}")
    return {
        "path": str(target),
        "kind": "directory" if target.is_dir() else "file",
        "sha256": tree_sha256(target) if target.is_dir() else file_sha256(target),
        "created": False,
        "template": None,
    }


def load_generator(
    generator_ref: str,
    project_root: Path,
) -> Callable[..., dict[str, Any]]:
    path_text, separator, function_name = generator_ref.partition("::")
    if not separator or not path_text or not function_name:
        raise AssertionError(f"invalid fixture generator reference: {generator_ref!r}")
    module_path = project_root / path_text
    spec = importlib.util.spec_from_file_location(
        f"contract_fixture_generator_{abs(hash(module_path))}",
        module_path,
    )
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import fixture generator: {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    candidate = getattr(module, function_name, None)
    if not callable(candidate):
        raise AssertionError(
            f"fixture generator is not callable: {generator_ref!r}"
        )
    return candidate


def _pointer_value(document: Any, pointer: str) -> Any:
    fragment = pointer[1:] if pointer.startswith("#") else pointer
    if not fragment.startswith("/"):
        raise KeyError(pointer)
    current = document
    for part in fragment[1:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        current = current[int(key)] if isinstance(current, list) else current[key]
    return current


def _check_content_assertions(target: Path, assertions: Any) -> None:
    for assertion in assertions or []:
        if not isinstance(assertion, Mapping):
            raise AssertionError(f"invalid content assertion: {assertion!r}")
        relative = assertion.get("path")
        pointer = assertion.get("json_pointer")
        if not isinstance(relative, str) or not isinstance(pointer, str):
            raise AssertionError(f"incomplete content assertion: {assertion!r}")
        content_path = target / relative if target.is_dir() else target
        document = json.loads(content_path.read_text(encoding="utf-8"))
        observed = _pointer_value(document, pointer)
        if "equals" in assertion and observed != assertion["equals"]:
            raise AssertionError(
                f"fixture content mismatch at {relative}{pointer}: "
                f"{observed!r} != {assertion['equals']!r}"
            )


def validate_materialized_fixture(
    descriptor: Mapping[str, Any],
    materialized: Mapping[str, Any],
    *,
    fixture_dir: Path,
    project_root: Path,
    tmp_path: Path,
) -> None:
    expected_path = _target(
        descriptor,
        fixture_dir=fixture_dir,
        project_root=project_root,
        tmp_path=tmp_path,
    )
    observed_path = Path(str(materialized["path"]))
    if observed_path != expected_path:
        raise AssertionError(
            f"fixture generator path mismatch: {observed_path} != {expected_path}"
        )
    if materialized.get("kind") == "file":
        if not expected_path.is_file():
            raise AssertionError(f"generated fixture is not a file: {expected_path}")
        if file_sha256(expected_path) != materialized["sha256"]:
            raise AssertionError(
                f"generated file hash is not current: {expected_path}"
            )
    if materialized.get("kind") == "directory":
        if not expected_path.is_dir():
            raise AssertionError(
                f"generated fixture is not a directory: {expected_path}"
            )
        if tree_sha256(expected_path) != materialized["sha256"]:
            raise AssertionError(
                f"generated directory hash is not current: {expected_path}"
            )
        if descriptor.get("structure") == "git_repository":
            if not (expected_path / ".git").is_dir():
                raise AssertionError(f"generated Git repository lacks .git: {expected_path}")
        if descriptor.get("structure") == "run_tree":
            if not (expected_path / "run.yaml").is_file():
                raise AssertionError(f"generated run tree lacks run.yaml: {expected_path}")
        if descriptor.get("structure") == "large_design":
            for filename in ("design.yaml", "test_cases.yaml"):
                if not (expected_path / filename).is_file():
                    raise AssertionError(
                        f"large design fixture lacks {filename}: {expected_path}"
                    )
    if materialized.get("kind") == "symlink":
        if not expected_path.is_symlink():
            raise AssertionError(f"generated fixture is not a symlink: {expected_path}")
        if expected_path.resolve() != Path(str(materialized["target"])).resolve():
            raise AssertionError(
                f"generated symlink target is not current: {expected_path}"
            )
    _check_content_assertions(
        expected_path,
        descriptor.get("content_assertions"),
    )


GENERATORS = {
    "tests/contracts/fixture_runtime.py::materialize_runtime_fixture": materialize_runtime_fixture,
    "tests/contracts/fixture_runtime.py::materialize_template_fixture": materialize_template_fixture,
    "tests/contracts/fixture_runtime.py::materialize_git_repository": materialize_git_repository,
    "tests/contracts/fixture_runtime.py::materialize_run_tree": materialize_run_tree,
    "tests/contracts/fixture_runtime.py::materialize_target_tree": materialize_target_tree,
    "tests/contracts/fixture_runtime.py::materialize_skills_source": materialize_skills_source,
    "tests/contracts/fixture_runtime.py::materialize_output_tree": materialize_output_tree,
    "tests/contracts/fixture_runtime.py::materialize_large_design": materialize_large_design,
    "tests/contracts/fixture_runtime.py::materialize_fixture_tree": materialize_fixture_tree,
    "tests/contracts/fixture_runtime.py::materialize_symlink": materialize_symlink,
    EXISTING_GENERATOR: validate_existing_fixture,
}
