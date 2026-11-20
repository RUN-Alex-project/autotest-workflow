from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlparse

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource
from referencing.jsonschema import DRAFT202012

from tests.contracts.fixture_runtime import (
    MUTATION_GENERATOR,
    calculate_mutated_fixture_sha256,
    diff_documents,
    file_sha256,
    load_generator,
    mutation_has_placeholders,
    validate_mutated_fixture,
    validate_materialized_fixture,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_FIXTURES = PROJECT_ROOT / "tests" / "fixtures" / "contracts"
BASE_CONTEXT_KEYS = (
    "document_status",
    "validation_mode",
    "acceptance_eligible",
    "release_gate_eligible",
    "assumptions",
    "open_items",
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--production-root",
        action="store",
        type=Path,
        default=None,
        help="Run hardening regressions against an explicit production checkout.",
    )
PROJECTION_CONTEXT_KEYS = (
    *BASE_CONTEXT_KEYS,
    "source_test_cases_path",
    "source_test_cases_sha256",
)


def pytest_collection_modifyitems(
    session: pytest.Session,
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    del session, config
    inventory_path = os.environ.get("CONTRACT_COLLECT_INVENTORY")
    if not inventory_path:
        return
    Path(inventory_path).write_text(
        json.dumps(
            sorted(item.nodeid for item in items),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )


class StdoutProtocolError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def parse_single_json_stdout(stdout: bytes) -> dict[str, Any]:
    try:
        text = stdout.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise StdoutProtocolError(
            "stdout_not_utf8",
            f"stdout is not valid UTF-8: {exc}",
        ) from exc
    if not text.endswith("\n"):
        raise StdoutProtocolError(
            "stdout_missing_final_newline",
            "stdout must end with exactly one newline",
        )
    lines = text.splitlines()
    if len(lines) != 1:
        raise StdoutProtocolError(
            "stdout_not_single_record",
            "stdout must contain exactly one JSON object line",
        )
    try:
        payload = json.loads(lines[0])
    except json.JSONDecodeError as exc:
        raise StdoutProtocolError(
            "stdout_invalid_json",
            f"stdout is not parseable JSON: {exc}",
        ) from exc
    if not isinstance(payload, dict):
        raise StdoutProtocolError(
            "stdout_not_object",
            f"stdout JSON must be an object, got {type(payload).__name__}",
        )
    return payload


def json_pointer(parts: Sequence[Any]) -> str:
    if not parts:
        return ""
    escaped = [
        str(part).replace("~", "~0").replace("/", "~1")
        for part in parts
    ]
    return "/" + "/".join(escaped)


class SchemaRepository:
    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root
        self.schemas_dir = project_root / "schemas"
        if not self.schemas_dir.is_dir():
            pytest.fail(
                f"RED: production schema directory is missing: {self.schemas_dir}",
                pytrace=False,
            )
        self.documents: dict[str, dict[str, Any]] = {}
        self.resources_by_name: dict[str, Resource[Any]] = {}
        for path in sorted(self.schemas_dir.glob("*.schema.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            self.documents[path.name] = document
            self.resources_by_name[path.name] = Resource.from_contents(
                document,
                default_specification=DRAFT202012,
            )

        def retrieve(uri: str) -> Resource[Any]:
            name = Path(urlparse(uri).path).name
            resource = self.resources_by_name.get(name)
            if resource is None:
                raise NoSuchResource(ref=uri)
            return resource

        self.registry = Registry(retrieve=retrieve)

    def validator(self, schema_name: str) -> Draft202012Validator:
        schema = self.documents[schema_name]
        return Draft202012Validator(
            schema,
            registry=self.registry,
            format_checker=FormatChecker(),
        )

    def errors(self, schema_name: str, instance: Any) -> list[Any]:
        return sorted(
            self.validator(schema_name).iter_errors(instance),
            key=lambda error: json_pointer(error.absolute_path),
        )

    def validate(self, schema_name: str, instance: Any) -> None:
        errors = self.errors(schema_name, instance)
        if not errors:
            return
        details = "\n".join(
            f"{json_pointer(error.absolute_path) or '/'}: {error.message}"
            for error in errors
        )
        pytest.fail(
            f"{schema_name} validation failed:\n{details}",
            pytrace=False,
        )


_SCHEMA_REPOSITORIES: dict[Path, SchemaRepository] = {}


def get_schema_repository(project_root: Path = PROJECT_ROOT) -> SchemaRepository:
    root = project_root.resolve()
    repository = _SCHEMA_REPOSITORIES.get(root)
    if repository is None:
        repository = SchemaRepository(root)
        _SCHEMA_REPOSITORIES[root] = repository
    return repository


@dataclass(frozen=True)
class CliResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: bytes
    stderr: bytes
    cwd: Path

    @property
    def stdout_text(self) -> str:
        return self.stdout.decode("utf-8", errors="strict")

    @property
    def stderr_text(self) -> str:
        return self.stderr.decode("utf-8", errors="strict")

    @property
    def json_error(self) -> str | None:
        try:
            parse_single_json_stdout(self.stdout)
        except StdoutProtocolError as exc:
            return f"{exc.code}: {exc}"
        return None

    @property
    def json(self) -> dict[str, Any] | None:
        try:
            return parse_single_json_stdout(self.stdout)
        except StdoutProtocolError:
            return None

    def require_json(self) -> dict[str, Any]:
        try:
            return parse_single_json_stdout(self.stdout)
        except StdoutProtocolError as exc:
            pytest.fail(
                f"{exc.code}: {exc}\nargv={self.argv!r}\n"
                f"stdout={self.stdout_text!r}\nstderr={self.stderr_text!r}",
                pytrace=False,
            )
        raise AssertionError("unreachable")


def _probe_path_key(path: str | Path) -> str:
    value = Path(path).resolve()
    return os.path.normcase(str(value))


def _binding_path_template(value: object) -> str:
    text = str(value).replace("\\", "/")
    fixture_text = str(CONTRACT_FIXTURES).replace("\\", "/")
    project_text = str(PROJECT_ROOT).replace("\\", "/")
    if text == fixture_text or text.startswith(fixture_text + "/"):
        return "<fixture_dir>" + text[len(fixture_text):]
    if text == project_text or text.startswith(project_text + "/"):
        return "<project_root>" + text[len(project_text):]
    text = re.sub(
        (
            r"(?i)(?:[A-Za-z]:)?/{1,2}[^\n'\"]*?pytest-of-[^/]+/"
            r"{1,2}pytest-\d+/{1,2}[^/'\"\s]+"
        ),
        "<tmp_path>",
        text,
    )
    text = text.replace("<tmp_path>//", "<tmp_path>/")
    match = re.match(
        r"(?i)^(.+?/pytest-of-[^/]+/pytest-\d+/[^/]+)(/.*)?$",
        text,
    )
    if match:
        suffix = match.group(2) or ""
        return "<tmp_path>" + suffix
    return text


def _record_binding_observation(
    script: str,
    args: Sequence[object],
    *,
    call_index: int,
    purpose: str,
) -> None:
    observation_path = os.environ.get("CONTRACT_BINDING_OBSERVATIONS")
    if not observation_path:
        return
    node_id = os.environ.get("PYTEST_CURRENT_TEST", "").split(" (", 1)[0]
    if not node_id:
        return
    record = {
        "call_index": call_index,
        "observation_kind": "public_cli",
        "purpose": purpose,
        "target_callable": None,
        "test_node": node_id,
        "script": script,
        "argv": [
            "python",
            f"scripts/{script}",
            *(_binding_path_template(value) for value in args),
        ],
    }
    with open(observation_path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _record_test_node_observation(
    binding: Mapping[str, Any],
    test_node: str,
) -> None:
    observation_path = os.environ.get("CONTRACT_BINDING_OBSERVATIONS")
    if not observation_path or not test_node:
        return
    source_argv = list(binding.get("source_argv", []))
    is_public_cli = (
        len(source_argv) > 1
        and source_argv[1].startswith("scripts/")
    )
    if is_public_cli:
        return
    record = {
        "call_index": 0,
        "purpose": "primary",
        "observation_kind": "test_node",
        "test_node": test_node,
        "target_callable": binding.get("target_callable"),
        "argv": [],
    }
    with open(observation_path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


_RUNTIME_REGISTRY_CACHE: dict[tuple[Path, Path], dict[str, Any]] = {}


def _runtime_registry(project_root: Path, fixture_dir: Path) -> dict[str, Any]:
    key = (project_root.resolve(), fixture_dir.resolve())
    registry = _RUNTIME_REGISTRY_CACHE.get(key)
    if registry is None:
        registry = json.loads(
            (fixture_dir / "contract-case-registry.json").read_text(
                encoding="utf-8"
            )
        )
        _RUNTIME_REGISTRY_CACHE[key] = registry
    return registry


def _current_binding(
    project_root: Path,
    fixture_dir: Path,
) -> Mapping[str, Any] | None:
    node = os.environ.get("PYTEST_CURRENT_TEST", "").split(" (", 1)[0]
    if not node:
        return None
    for parent in _runtime_registry(project_root, fixture_dir)[
        "execution_bindings"
    ]["cases"]:
        entries = (
            [parent["direct_binding"]]
            if parent["direct_binding"] is not None
            else parent["variant_bindings"]
        )
        for entry in entries:
            if entry["test_node"] == node:
                return entry
    return None


def _descriptor_matches_destination(
    descriptor: Mapping[str, Any],
    destination: Path,
    *,
    project_root: Path,
    fixture_dir: Path,
) -> bool:
    template = str(descriptor["path"]).replace("\\", "/")
    target = destination.resolve().as_posix()
    if template.startswith("<tmp_path>/"):
        return target.endswith(template[len("<tmp_path>/"):])
    resolved = (
        template.replace("<fixture_dir>", str(fixture_dir))
        .replace("<project_root>", str(project_root))
    )
    return Path(resolved).resolve() == destination.resolve()


def _fixture_mutation_target(
    destination: Path,
    *,
    project_root: Path = PROJECT_ROOT,
    fixture_dir: Path = CONTRACT_FIXTURES,
) -> tuple[Mapping[str, Any], Mapping[str, Any]] | None:
    binding = _current_binding(project_root, fixture_dir)
    if binding is None:
        return None
    for descriptor in binding["actual_fixtures"]:
        if _descriptor_matches_destination(
            descriptor,
            destination,
            project_root=project_root,
            fixture_dir=fixture_dir,
        ):
            return binding, descriptor
    return None


def _record_fixture_mutation(
    binding: Mapping[str, Any],
    descriptor: Mapping[str, Any],
    mutation: Mapping[str, Any],
) -> None:
    output_path = os.environ.get("CONTRACT_FIXTURE_MUTATIONS")
    if not output_path:
        return
    template_name = descriptor.get("template")
    if not isinstance(template_name, str) or not template_name:
        raise AssertionError(
            f"mutated fixture lacks template generator: {descriptor!r}"
        )
    canonical_mutation = json.loads(
        json.dumps(mutation, ensure_ascii=False, sort_keys=True)
    )
    final_mutation = {
        **canonical_mutation,
        "final_sha256": calculate_mutated_fixture_sha256(
            CONTRACT_FIXTURES / template_name,
            canonical_mutation,
            target=CONTRACT_FIXTURES / f"hash{Path(descriptor['path']).suffix}",
            fixture_dir=CONTRACT_FIXTURES,
            project_root=PROJECT_ROOT,
        ),
        "final_sha256_policy": (
            "resolved_at_runtime"
            if mutation_has_placeholders(canonical_mutation.get("operations"))
            else "fixed"
        ),
    }
    record = {
        "binding_id": binding["binding_id"],
        "source": descriptor["source"],
        "path": descriptor["path"],
        "template": template_name,
        "mutation": final_mutation,
    }
    with open(output_path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(
            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        )


def _normalize_mutation_value(value: Any) -> Any:
    if isinstance(value, str):
        return _binding_path_template(value)
    if isinstance(value, list):
        return [_normalize_mutation_value(item) for item in value]
    if isinstance(value, dict):
        return {
            key: _normalize_mutation_value(child)
            for key, child in value.items()
        }
    return value


def _normalized_mutation_operations(
    before: Any,
    after: Any,
) -> list[dict[str, Any]]:
    return [
        _normalize_mutation_value(operation)
        for operation in diff_documents(before, after)
    ]


def _mutation_tmp_path(
    descriptor: Mapping[str, Any],
    destination: Path,
) -> Path:
    template = Path(str(descriptor["path"]))
    if not template.parts or template.parts[0] != "<tmp_path>":
        return destination.parent
    relative = Path(*template.parts[1:])
    root = destination
    for _ in relative.parts:
        root = root.parent
    return root


def _validate_current_mutation(
    descriptor: Mapping[str, Any],
    destination: Path,
    mutation: Mapping[str, Any],
) -> None:
    template_name = descriptor.get("template")
    if not isinstance(template_name, str) or not template_name:
        raise AssertionError(
            f"mutated fixture lacks template generator: {descriptor!r}"
        )
    validate_mutated_fixture(
        CONTRACT_FIXTURES / template_name,
        destination,
        mutation,
        fixture_dir=CONTRACT_FIXTURES,
        project_root=PROJECT_ROOT,
        tmp_path=_mutation_tmp_path(descriptor, destination),
    )


def _alignment_parts(
    source_argv: Sequence[str],
    actual_argv: Sequence[str],
) -> tuple[list[str], list[str]]:
    inserted: list[str] = []
    deleted: list[str] = []
    matcher = SequenceMatcher(
        a=list(source_argv),
        b=list(actual_argv),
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


def _assert_exact_primary_call(
    binding: Mapping[str, Any],
    script: str,
    args: Sequence[object],
) -> None:
    actual_template = [
        "python",
        f"scripts/{script}",
        *(_binding_path_template(value) for value in args),
    ]
    assert actual_template == binding["actual_argv_template"], (
        "primary CLI argv does not match the generated execution binding: "
        f"expected={binding['actual_argv_template']!r}, "
        f"actual={actual_template!r}"
    )
    mapped_source = [
        binding["token_rewrites"].get(value, value)
        for value in binding["source_argv"]
    ]
    inserted, deleted = _alignment_parts(mapped_source, actual_template)
    assert deleted == [], (
        "primary CLI argv dropped approved source arguments: "
        f"deleted={deleted!r}"
    )
    assert inserted == binding["additional_actual_args"], (
        "primary CLI additional args do not match the approved binding: "
        f"expected={binding['additional_actual_args']!r}, "
        f"actual={inserted!r}"
    )


def _call_plan(
    binding: Mapping[str, Any],
    call_index: int,
) -> Mapping[str, Any]:
    sequence = binding.get("call_sequence", [])
    if call_index == 0 and sequence:
        return sequence[0]
    explicit = [
        call
        for call in sequence
        if call.get("call_index") == call_index
    ]
    if explicit:
        return explicit[0]
    wildcard = [
        call
        for call in sequence
        if call.get("call_index") == "remaining"
    ]
    return wildcard[0] if wildcard else {
        "purpose": "observation",
        "strict_source": False,
    }


@dataclass(frozen=True)
class ReadProbe:
    log_path: Path
    env: Mapping[str, str]

    def events(self) -> list[dict[str, Any]]:
        if not self.log_path.is_file():
            return []
        events: list[dict[str, Any]] = []
        for line in self.log_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            value = json.loads(line)
            if isinstance(value, dict):
                events.append(value)
        return events

    def read_count(self, target: Path) -> int:
        expected = _probe_path_key(target)
        count = 0
        for event in self.events():
            observed = {
                _probe_path_key(event[key])
                for key in ("path", "resolved_path")
                if isinstance(event.get(key), str)
            }
            if expected in observed:
                count += 1
        return count

    def read_count_under(self, root: Path) -> int:
        expected = _probe_path_key(root)
        prefix = expected.rstrip(os.sep) + os.sep
        count = 0
        for event in self.events():
            observed = {
                _probe_path_key(event[key])
                for key in ("path", "resolved_path")
                if isinstance(event.get(key), str)
            }
            if any(
                value == expected or value.startswith(prefix)
                for value in observed
            ):
                count += 1
        return count

    def assert_not_read(self, *targets: Path) -> None:
        assert self.log_path.is_file(), "read probe was not loaded by the child process"
        reads = {
            str(target): self.read_count(target)
            for target in targets
        }
        assert all(count == 0 for count in reads.values()), (
            f"read probe observed unexpected target access: {reads}"
        )

    def assert_not_read_under(self, *roots: Path) -> None:
        assert self.log_path.is_file(), "read probe was not loaded by the child process"
        reads = {
            str(root): self.read_count_under(root)
            for root in roots
        }
        assert all(count == 0 for count in reads.values()), (
            f"read probe observed reads under unexpected roots: {reads}"
        )

    def native_processes(self) -> list[dict[str, Any]]:
        return [
            event
            for event in self.events()
            if event.get("event_type") == "process"
        ]

    def assert_no_native_process(self, *needles: str) -> None:
        assert self.log_path.is_file(), "read probe was not loaded by the child process"
        processes = self.native_processes()
        if not needles:
            assert not processes, (
                f"native process start observed unexpectedly: {processes!r}"
            )
            return
        lowered = tuple(needle.lower() for needle in needles)
        matching = [
            process
            for process in processes
            if any(
                needle in process_text.lower()
                for needle in lowered
                for process_text in (
                    " ".join(process.get("argv", [])),
                    str(process.get("executable") or ""),
                )
            )
        ]
        assert not matching, (
            f"native process start matched {needles!r}: {matching!r}"
        )


@dataclass(frozen=True)
class ExecutionBinding:
    document: Mapping[str, Any]
    fixture_dir: Path
    project_root: Path

    def variant(self, variant_id: str | None = None) -> Mapping[str, Any]:
        direct = self.document["direct_binding"]
        if direct is not None:
            assert variant_id in {None, self.document["contract_case_id"]}
            return direct
        variants = self.document["variant_bindings"]
        assert variant_id is not None, (
            f"{self.document['contract_case_id']} requires an explicit variant"
        )
        matching = [
            variant
            for variant in variants
            if variant["binding_id"] == variant_id
        ]
        assert len(matching) == 1, (
            f"unknown or duplicate execution binding variant: {variant_id}"
        )
        return matching[0]

    def resolve_value(self, value: str, tmp_path: Path) -> str:
        replacements = {
            "<tmp_path>": str(tmp_path),
            "<fixture_dir>": str(self.fixture_dir),
            "<project_root>": str(self.project_root),
        }
        resolved = value
        for placeholder, replacement in replacements.items():
            resolved = resolved.replace(placeholder, replacement)
        return resolved

    def resolve_argv(
        self,
        tmp_path: Path,
        variant_id: str | None = None,
    ) -> list[str]:
        return [
            self.resolve_value(value, tmp_path)
            for value in self.variant(variant_id)["actual_argv_template"]
        ]

    def resolve_fixture(
        self,
        source_fixture: str,
        tmp_path: Path,
        variant_id: str | None = None,
    ) -> Path:
        descriptors = self.variant(variant_id)["actual_fixtures"]
        matching = [
            descriptor
            for descriptor in descriptors
            if descriptor["source"] == source_fixture
        ]
        assert len(matching) == 1, f"missing actual fixture for {source_fixture}"
        return Path(self.resolve_value(matching[0]["path"], tmp_path))

    def resolve_token(
        self,
        source_token: str,
        tmp_path: Path,
        variant_id: str | None = None,
    ) -> Path:
        token_value = self.variant(variant_id)["token_rewrites"][source_token]
        return Path(self.resolve_value(token_value, tmp_path))

    def expectation(self, variant_id: str | None = None) -> Mapping[str, Any]:
        return self.variant(variant_id)["expectation"]


@pytest.fixture(scope="session")
def project_root() -> Path:
    return PROJECT_ROOT


@pytest.fixture(scope="session")
def fixture_dir() -> Path:
    return CONTRACT_FIXTURES


@pytest.fixture(scope="session")
def schema_catalog(fixture_dir: Path) -> dict[str, Any]:
    return json.loads((fixture_dir / "schema-catalog.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def run_cli(
    project_root: Path,
    fixture_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Callable[..., CliResult]:
    runtime_root = tmp_path_factory.mktemp("contract-cli-runtime")
    pycache_root = runtime_root / "pycache"
    pycache_root.mkdir()
    registry = json.loads(
        (fixture_dir / "contract-case-registry.json").read_text(
            encoding="utf-8"
        )
    )
    bindings_by_node: dict[str, Mapping[str, Any]] = {}
    for parent in registry["execution_bindings"]["cases"]:
        entries = (
            [parent["direct_binding"]]
            if parent["direct_binding"] is not None
            else parent["variant_bindings"]
        )
        for entry in entries:
            bindings_by_node[entry["test_node"]] = entry
    call_counts: dict[str, int] = {}

    def _run_cli(
        script: str,
        args: Sequence[object] = (),
        *,
        cwd: Path | str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: int = 300,
    ) -> CliResult:
        invocation_cwd = Path(cwd or project_root).resolve()
        current_node = os.environ.get("PYTEST_CURRENT_TEST", "").split(
            " (",
            1,
        )[0]
        binding = bindings_by_node.get(current_node)
        call_index = call_counts.get(current_node, 0)
        call_counts[current_node] = call_index + 1
        purpose = "primary" if call_index == 0 else "observation"
        _record_binding_observation(
            script,
            args,
            call_index=call_index,
            purpose=purpose,
        )
        planned_call = (
            _call_plan(binding, call_index)
            if binding is not None
            else None
        )
        if planned_call is not None:
            assert planned_call["purpose"] == purpose, (
                "CLI call purpose does not match the execution sequence: "
                f"node={current_node!r}, index={call_index}, "
                f"planned={planned_call!r}, actual={purpose!r}"
            )
        if (
            binding is not None
            and planned_call is not None
            and planned_call.get("strict_source") is True
        ):
            _assert_exact_primary_call(binding, script, args)
        script_path = _require_script(project_root, script)

        argv = (sys.executable, "-B", str(script_path), *(str(value) for value in args))
        child_env = os.environ.copy()
        existing_pythonpath = child_env.get("PYTHONPATH", "")
        pythonpath_parts = [str(project_root)]
        if existing_pythonpath:
            pythonpath_parts.append(existing_pythonpath)
        child_env.update(
            {
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONIOENCODING": "utf-8",
                "PYTHONPATH": os.pathsep.join(pythonpath_parts),
                "PYTHONUTF8": "1",
                "PYTHONPYCACHEPREFIX": str(pycache_root),
                "PYTHONNOUSERSITE": "1",
            }
        )
        if env:
            child_env.update(env)

        completed = subprocess.run(
            argv,
            cwd=invocation_cwd,
            env=child_env,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        return CliResult(
            argv=argv,
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            cwd=invocation_cwd,
        )

    return _run_cli


@pytest.fixture(scope="session")
def read_probe(
    project_root: Path,
    fixture_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Callable[[str], ReadProbe]:
    probe_root = fixture_dir / "read_probe"
    runtime_root = tmp_path_factory.mktemp("contract-read-probe")
    sequence = 0

    def _start(label: str) -> ReadProbe:
        nonlocal sequence
        sequence += 1
        safe_label = re.sub(r"[^A-Za-z0-9_.-]+", "-", label).strip("-")
        log_path = runtime_root / f"{sequence:03d}-{safe_label or 'probe'}.jsonl"
        return ReadProbe(
            log_path=log_path,
            env={
                "READ_PROBE_LOG": str(log_path),
                "PYTHONPATH": os.pathsep.join(
                    (str(probe_root), str(project_root))
                ),
            },
        )

    return _start


@pytest.fixture(autouse=True)
def materialize_execution_fixtures(
    project_root: Path,
    fixture_dir: Path,
    tmp_path: Path,
) -> None:
    registry = json.loads(
        (fixture_dir / "contract-case-registry.json").read_text(
            encoding="utf-8"
        )
    )
    current_node = os.environ.get("PYTEST_CURRENT_TEST", "").split(
        " (",
        1,
    )[0]
    binding = None
    for parent in registry["execution_bindings"]["cases"]:
        entries = (
            [parent["direct_binding"]]
            if parent["direct_binding"] is not None
            else parent["variant_bindings"]
        )
        binding = next(
            (entry for entry in entries if entry["test_node"] == current_node),
            None,
        )
        if binding is not None:
            break
    if binding is None:
        yield
        return

    for descriptor in binding["actual_fixtures"]:
        generator = descriptor["generator"]
        generator_ref = descriptor.get("generator_ref")
        assert generator_ref in registry["fixture_generators"].values(), (
            f"unregistered fixture generator for {descriptor!r}"
        )
        generator_function = load_generator(generator_ref, project_root)
        materialized = generator_function(
            descriptor,
            fixture_dir=fixture_dir,
            project_root=project_root,
            tmp_path=tmp_path,
        )
        assert generator in {"runtime", "existing"}, (
            f"unknown fixture generator: {generator!r}"
        )
        validate_materialized_fixture(
            descriptor,
            materialized,
            fixture_dir=fixture_dir,
            project_root=project_root,
            tmp_path=tmp_path,
        )
    _record_test_node_observation(binding, current_node)
    yield


@pytest.fixture(scope="session")
def execution_binding(
    project_root: Path,
    fixture_dir: Path,
) -> Callable[[str], ExecutionBinding]:
    registry = json.loads(
        (fixture_dir / "contract-case-registry.json").read_text(
            encoding="utf-8"
        )
    )
    bindings = {
        binding["contract_case_id"]: binding
        for binding in registry["execution_bindings"]["cases"]
    }

    def _get(contract_case_id: str) -> ExecutionBinding:
        assert contract_case_id in bindings, (
            f"missing execution binding for {contract_case_id}"
        )
        return ExecutionBinding(
            document=bindings[contract_case_id],
            fixture_dir=fixture_dir,
            project_root=project_root,
        )

    return _get


def _require_script(project_root: Path, script: str) -> Path:
    script_path = project_root / "scripts" / script
    if not script_path.is_file():
        pytest.fail(
            f"RED: production CLI is missing: {script_path}",
            pytrace=False,
        )
    return script_path


@pytest.fixture(scope="session")
def require_cli(project_root: Path) -> Callable[[str], Path]:
    def _require(script: str) -> Path:
        return _require_script(project_root, script)

    return _require


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def semantic_sha256(value: Any) -> str:
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def tree_hashes(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def load_yaml(path: Path) -> dict[str, Any]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict), f"{path} must contain a YAML mapping"
    return document


def write_yaml(path: Path, document: Mapping[str, Any]) -> Path:
    target = _fixture_mutation_target(path)
    capture_mode = bool(os.environ.get("CONTRACT_FIXTURE_MUTATIONS"))
    if target is not None:
        binding, descriptor = target
        mutation = descriptor.get("mutation")
        if path.is_file():
            if load_yaml(path) == dict(document):
                if not capture_mode:
                    if isinstance(mutation, Mapping):
                        _validate_current_mutation(
                            descriptor,
                            path,
                            mutation,
                        )
                    return path
            if not capture_mode:
                pytest.fail(
                    "runtime fixture mutation is not declared by the "
                    f"generator: {descriptor['path']}; rerun the capture runner",
                    pytrace=False,
                )
    before = None
    if capture_mode and target is not None:
        template_name = target[1].get("template")
        if isinstance(template_name, str) and template_name:
            before = load_yaml(CONTRACT_FIXTURES / template_name)
    elif path.is_file():
        try:
            before = load_yaml(path)
        except Exception:
            before = None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(
            dict(document),
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
        newline="\n",
    )
    if target is not None:
        binding, descriptor = target
        mutation = {
            "function": MUTATION_GENERATOR,
            "operations": _normalized_mutation_operations(
                before or {},
                dict(document),
            ),
            "final_sha256": file_sha256(path),
        }
        _record_fixture_mutation(binding, descriptor, mutation)
    return path


def write_json(path: Path, document: Mapping[str, Any] | Sequence[Any]) -> Path:
    target = _fixture_mutation_target(path)
    capture_mode = bool(os.environ.get("CONTRACT_FIXTURE_MUTATIONS"))
    if target is not None:
        binding, descriptor = target
        mutation = descriptor.get("mutation")
        if path.is_file():
            if json.loads(path.read_text(encoding="utf-8")) == document:
                if not capture_mode:
                    if isinstance(mutation, Mapping):
                        _validate_current_mutation(
                            descriptor,
                            path,
                            mutation,
                        )
                    return path
            if not capture_mode:
                pytest.fail(
                    "runtime fixture mutation is not declared by the "
                    f"generator: {descriptor['path']}; rerun the capture runner",
                    pytrace=False,
                )
    before = None
    if capture_mode and target is not None:
        template_name = target[1].get("template")
        if isinstance(template_name, str) and template_name:
            template_path = CONTRACT_FIXTURES / template_name
            before = (
                json.loads(template_path.read_text(encoding="utf-8"))
                if template_path.suffix == ".json"
                else load_yaml(template_path)
            )
    elif path.is_file():
        try:
            before = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            before = None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    if target is not None:
        binding, descriptor = target
        mutation = {
            "function": MUTATION_GENERATOR,
            "operations": _normalized_mutation_operations(
                before or {},
                document,
            ),
            "final_sha256": file_sha256(path),
        }
        _record_fixture_mutation(binding, descriptor, mutation)
    return path


def mutated_yaml(
    source: Path,
    destination: Path,
    mutate: Callable[[dict[str, Any]], None],
) -> Path:
    document = load_yaml(source)
    mutate(document)
    return write_yaml(destination, document)


def assert_cli_json(result: CliResult) -> dict[str, Any]:
    payload = result.require_json()
    schema_repository = get_schema_repository()
    schema_repository.validate("cli-result-1.0.schema.json", payload)

    script_index = 2 if len(result.argv) > 1 and result.argv[1] == "-B" else 1
    command = Path(result.argv[script_index]).name
    assert Path(str(payload["command"]).split()[0]).name == command
    assert payload["exit_code"] == result.returncode
    assert payload["status"] in {"ok", "partial", "error"}
    assert isinstance(payload["invoked_argv_masked"], list)
    assert any(
        command in str(part)
        for part in payload["invoked_argv_masked"]
    ), "invoked_argv_masked must retain the command identity"
    assert isinstance(payload["details"], dict)

    started_at = datetime.fromisoformat(payload["started_at"].replace("Z", "+00:00"))
    finished_at = datetime.fromisoformat(payload["finished_at"].replace("Z", "+00:00"))
    assert finished_at >= started_at

    for error in payload["errors"]:
        assert error["error_id"]
        assert error["type"] in {
            "input_blocker",
            "contract_error",
            "capability_gap",
            "implementation_error",
            "verification_error",
            "execution_failure",
            "review_rejected",
            "external_action_required",
        }
        assert error["stage"]
        assert error["message"]
        assert error["required_action"]
        assert error["owner"] in {
            "user",
            "se",
            "developer",
            "tester",
            "infrastructure",
        }
        assert error["disposition"] in {"open", "resolved", "accepted"}

    for output in payload["outputs"]:
        output_path = Path(output["path"])
        if not output_path.is_absolute():
            output_path = result.cwd / output_path
        assert output_path.is_file(), f"declared cli output is missing: {output_path}"
        assert output["sha256"] == sha256_file(output_path)

    if payload["status"] == "ok":
        assert result.returncode == 0
        assert payload["errors"] == []
    elif payload["status"] == "error":
        assert result.returncode != 0
        assert payload["errors"]
    return payload


def assert_cli_error(
    result: CliResult,
    exit_code: int,
    error_type: str,
    *,
    message_contains: str | None = None,
    exit_name: str | None = None,
) -> dict[str, Any]:
    assert result.returncode == exit_code, (
        f"expected exit {exit_code}, got {result.returncode}; "
        f"stdout={result.stdout_text!r}; stderr={result.stderr_text!r}"
    )
    payload = assert_cli_json(result)
    assert payload["status"] == "error"
    assert payload["errors"], "error envelope must include at least one error record"
    matching = [error for error in payload["errors"] if error.get("type") == error_type]
    assert matching, f"expected error type {error_type!r}, got {payload['errors']!r}"
    if exit_name is not None:
        assert payload.get("exit_name") == exit_name, (
            f"expected exit_name {exit_name!r}, got {payload.get('exit_name')!r}"
        )
    if message_contains is not None:
        assert any(
            message_contains in str(error.get("message", ""))
            for error in matching
        ), f"expected {message_contains!r} in error messages: {matching!r}"
    return payload


def structured_error_paths(payload: Mapping[str, Any]) -> set[str]:
    paths: set[str] = set()
    for error in payload["errors"]:
        for evidence in error["evidence"]:
            if isinstance(evidence, str) and evidence.startswith(("/", "#/")):
                paths.add(evidence)
            elif isinstance(evidence, dict):
                for key in ("path", "json_pointer", "location"):
                    value = evidence.get(key)
                    if isinstance(value, str) and value:
                        paths.add(value)
    return paths


def assert_error_paths(
    payload: Mapping[str, Any],
    expected_paths: Sequence[str],
) -> None:
    actual = structured_error_paths(payload)
    missing = set(expected_paths) - actual
    assert not missing, (
        f"structured error locations missing: {sorted(missing)}; actual={sorted(actual)}"
    )


def assert_error_mentions(
    payload: Mapping[str, Any],
    *required: str,
    any_of: Sequence[str] = (),
    forbidden: Sequence[str] = (),
) -> None:
    fields: list[str] = []
    for error in payload["errors"]:
        fields.extend(
            str(error[key])
            for key in ("message", "case_id", "required_action")
            if error.get(key) is not None
        )
        fields.extend(
            value
            for evidence in error["evidence"]
            for value in (
                [evidence]
                if isinstance(evidence, str)
                else [
                    str(value)
                    for value in evidence.values()
                    if isinstance(value, (str, int, float))
                ]
                if isinstance(evidence, dict)
                else []
            )
        )
    combined = "\n".join(fields)
    for text in required:
        assert text in combined, f"{text!r} not found in structured error fields"
    if any_of:
        assert any(text in combined for text in any_of), (
            f"none of {any_of!r} found in structured error fields"
        )
    for text in forbidden:
        assert text not in combined, (
            f"forbidden {text!r} found in structured error fields"
        )


def document_context(
    document: Mapping[str, Any],
    *,
    include_source: bool = False,
) -> dict[str, Any]:
    keys = PROJECTION_CONTEXT_KEYS if include_source else BASE_CONTEXT_KEYS
    missing = [key for key in keys if key not in document]
    assert not missing, f"document context keys are missing: {missing}"
    return {key: document[key] for key in keys}


def assert_document_context(
    document: Mapping[str, Any],
    expected: Mapping[str, Any],
    *,
    include_source: bool = False,
) -> None:
    assert document_context(
        document,
        include_source=include_source,
    ) == dict(expected)


def design_projection_context(document: Mapping[str, Any]) -> dict[str, Any]:
    artifact = document["artifacts"][0]
    return {
        **document_context(document),
        "source_test_cases_path": artifact["source_test_cases_path"],
        "source_test_cases_sha256": artifact["source_test_cases_sha256"],
    }


class _HtmlDataParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.in_data_block = False
        self.found = False
        self.parts: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        attributes = dict(attrs)
        if tag == "script" and attributes.get("id") == "autotest-data":
            self.in_data_block = True
            self.found = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self.in_data_block:
            self.in_data_block = False

    def handle_data(self, data: str) -> None:
        if self.in_data_block:
            self.parts.append(data)


def extract_html_data(path: Path) -> dict[str, Any]:
    parser = _HtmlDataParser()
    parser.feed(path.read_text(encoding="utf-8"))
    assert parser.found, "HTML must contain script id=autotest-data"
    return json.loads("".join(parser.parts))


def extract_coverage_context(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    match = re.search(
        r"AUTOTEST_COVERAGE_CONTEXT_BEGIN\s*(.*?)\s*"
        r"AUTOTEST_COVERAGE_CONTEXT_END",
        text,
        flags=re.DOTALL,
    )
    assert match, "coverage-matrix.md must contain the fixed context block"
    return json.loads(match.group(1))


def assert_semantic_diff_invariants(diff: Mapping[str, Any]) -> None:
    cases = diff["cases"]
    summary = diff["summary"]
    changed_cases = sum(case["status"] == "changed" for case in cases)
    missing_in_source = sum(case["status"] == "missing_in_source" for case in cases)
    missing_in_candidate = sum(
        case["status"] == "missing_in_candidate" for case in cases
    )
    changed_fields = sum(len(case["changed_fields"]) for case in cases)
    added_fields = sum(len(case["added_fields"]) for case in cases)
    removed_fields = sum(len(case["removed_fields"]) for case in cases)
    assert summary["source_cases"] >= 0
    assert summary["candidate_cases"] >= 0
    assert summary["missing_in_source"] == missing_in_source, (
        "summary.missing_in_source must match cases"
    )
    assert summary["missing_in_candidate"] == missing_in_candidate, (
        "summary.missing_in_candidate must match cases"
    )
    assert summary["changed_cases"] == changed_cases, (
        "summary.changed_cases must match cases"
    )
    assert summary["added_fields"] == added_fields, (
        "summary.added_fields must match cases"
    )
    assert summary["removed_fields"] == removed_fields, (
        "summary.removed_fields must match cases"
    )
    assert changed_fields >= summary["changed_cases"]
    assert diff["equal"] is (
        missing_in_source == 0
        and missing_in_candidate == 0
        and changed_cases == 0
    )


def assert_render_bundle(
    run_cli: Callable[..., CliResult],
    design_path: Path,
    output_dir: Path,
    helpers: SimpleNamespace,
) -> dict[str, Any]:
    schema_repository = get_schema_repository()
    design = helpers.load_yaml(design_path)
    expected_files = {
        "zen": "test_cases.xmind",
        "legacy": "test_cases-legacy.xmind",
        "html": "test_cases.html",
        "coverage_markdown": "coverage-matrix.md",
        "manifest": "mindmap-render-manifest.json",
    }
    assert {path.name for path in output_dir.iterdir() if path.is_file()} == set(
        expected_files.values()
    )
    manifest_path = output_dir / expected_files["manifest"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    schema_repository.validate("mindmap-render-manifest-1.0.schema.json", manifest)
    artifact = design["artifacts"][0]
    expected_context = design_projection_context(design)
    assert_document_context(manifest, expected_context, include_source=True)
    assert Path(manifest["source_design_path"]).resolve() == design_path.resolve()
    assert manifest["source_design_sha256"] == helpers.sha256_file(design_path)
    assert manifest["semantic_case_count"] == len(design["test_cases"])

    artifacts_by_format = {item["format"]: item for item in manifest["artifacts"]}
    assert set(artifacts_by_format) == set(expected_files) - {"manifest"}
    for artifact_format, item in artifacts_by_format.items():
        artifact_path = output_dir / item["path"]
        assert artifact_path.name == expected_files[artifact_format]
        assert artifact_path.is_file()
        assert item["sha256"] == helpers.sha256_file(artifact_path)
        assert_document_context(item, expected_context, include_source=True)
        assert item["source_test_cases_sha256"] == artifact["source_test_cases_sha256"]

    readbacks: dict[str, Path] = {}
    for artifact_format, filename in (
        ("zen", expected_files["zen"]),
        ("legacy", expected_files["legacy"]),
    ):
        output = output_dir / f"{artifact_format}-readback.yaml"
        read_result = run_cli(
            "read_mindmap.py",
            [
                "--input",
                str(output_dir / filename),
                "--output",
                str(output),
                *(["--allow-draft"] if design["validation_mode"] == "draft" else []),
            ],
        )
        assert read_result.returncode == 0
        helpers.assert_cli_json(read_result)
        readback = helpers.load_yaml(output)
        schema_repository.validate("case-semantic-set-1.0.schema.json", readback)
        assert_document_context(readback, expected_context, include_source=True)
        assert len(readback["cases"]) == len(design["test_cases"])
        readbacks[artifact_format] = output

        diff_path = output_dir / f"{artifact_format}-diff.json"
        compare_result = run_cli(
            "compare_case_semantics.py",
            [
                "--source",
                str(design_path),
                "--candidate",
                str(output),
                "--output",
                str(diff_path),
                *(["--allow-draft"] if design["validation_mode"] == "draft" else []),
            ],
        )
        assert compare_result.returncode == 0
        helpers.assert_cli_json(compare_result)
        diff = json.loads(diff_path.read_text(encoding="utf-8"))
        schema_repository.validate("semantic-diff-1.0.schema.json", diff)
        assert_semantic_diff_invariants(diff)
        assert diff["equal"] is True

    html_data = extract_html_data(output_dir / expected_files["html"])
    coverage_data = extract_coverage_context(output_dir / expected_files["coverage_markdown"])
    assert_document_context(html_data, expected_context, include_source=True)
    assert_document_context(coverage_data, expected_context, include_source=True)
    assert len(html_data["test_cases"]) == len(design["test_cases"])
    return manifest


def copy_design_bundle(source_dir: Path, destination_dir: Path) -> tuple[Path, Path]:
    destination_dir.mkdir(parents=True, exist_ok=True)
    design = destination_dir / "design.yaml"
    test_cases = destination_dir / "test_cases.yaml"
    shutil.copyfile(source_dir / "valid-design.yaml", design)
    shutil.copyfile(source_dir / "test_cases.yaml", test_cases)
    return design, test_cases


def make_xmind(
    path: Path,
    semantic_document: Mapping[str, Any],
    *,
    include_context: bool = True,
) -> Path:
    root_context = {
        key: semantic_document[key]
        for key in (
            "document_status",
            "validation_mode",
            "acceptance_eligible",
            "release_gate_eligible",
            "assumptions",
            "open_items",
            "source_test_cases_path",
            "source_test_cases_sha256",
        )
    }
    cases: list[dict[str, Any]] = []
    for case in semantic_document["cases"]:
        envelope = {
            "document": root_context,
            "case": case,
        }
        machine_block = (
            "AUTOTEST_CASE_JSON_BEGIN\n"
            + json.dumps(
                envelope,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\nAUTOTEST_CASE_JSON_END"
        )
        human_block = (
            "前置条件:\n"
            + "\n".join(f"- {item}" for item in case.get("preconditions", []))
            + "\n操作步骤:\n"
            + "\n".join(
                f"{index}. {item}"
                for index, item in enumerate(case.get("actions", []), start=1)
            )
            + "\n预期结果:\n"
            + "\n".join(
                f"{index}. {item}"
                for index, item in enumerate(case.get("success_criteria", []), start=1)
            )
            + f"\n优先级: {case.get('priority')}\n"
            + f"自动化状态: {case.get('automation_status')}\n\n"
        )
        cases.append(
            {
                "id": f"topic-{case['id']}",
                "class": "topic",
                "title": f"[{case['id']}] {case['title']}",
                "notes": {
                    "plain": {
                        "content": human_block + machine_block
                    }
                },
                "children": {"attached": []},
            }
        )
    content = [
        {
            "id": "sheet-1",
            "class": "sheet",
            "title": "Test Cases",
            "rootTopic": {
                "id": "topic-project",
                "class": "topic",
                "title": "项目",
                "notes": (
                    {
                        "plain": {
                            "content": (
                                "AUTOTEST_DOCUMENT_JSON_BEGIN\n"
                                + json.dumps(
                                    root_context,
                                    ensure_ascii=False,
                                    sort_keys=True,
                                    separators=(",", ":"),
                                )
                                + "\nAUTOTEST_DOCUMENT_JSON_END"
                            )
                        }
                    }
                    if include_context
                    else {}
                ),
                "children": {"attached": cases},
            },
        }
    ]
    metadata = {
        "creator": {"name": "contract-fixture", "version": "1.0"},
        "activeSheetId": "sheet-1",
    }
    manifest = {"file-entries": [{"full-path": "content.json"}, {"full-path": "metadata.json"}]}
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr(
            "content.json",
            json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
        archive.writestr(
            "metadata.json",
            json.dumps(metadata, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
    return path


def sync_design_source_hashes(design_path: Path, source_path: Path) -> None:
    source_document = load_yaml(source_path)
    design_document = load_yaml(design_path)
    source_bytes = source_path.read_bytes()
    source_file_hash = hashlib.sha256(source_bytes).hexdigest()
    source_semantic_hash = semantic_sha256(source_document)
    artifacts = design_document.get("artifacts")
    assert isinstance(artifacts, list) and artifacts, "design must contain an artifact"
    artifact = artifacts[0]
    artifact["sha256"] = source_file_hash
    artifact["source_test_cases_sha256"] = source_file_hash
    artifact["source_test_cases_semantic_sha256"] = source_semantic_hash
    artifact["source_test_cases_path"] = source_path.name
    artifact["path"] = source_path.name
    write_yaml(design_path, design_document)


def make_git_repo(root: Path) -> Path:
    if (root / ".git").is_dir():
        assert (root / "tests" / "test_sample.py").is_file()
        return root
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n", encoding="utf-8")
    (root / "tests" / "test_sample.py").write_text(
        "def test_contract_sample():\n    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["git", "init", "-q"],
        cwd=root,
        shell=False,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    subprocess.run(
        ["git", "add", "pytest.ini", "tests/test_sample.py"],
        cwd=root,
        shell=False,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Contract Fixture",
            "-c",
            "user.email=contract@example.invalid",
            "commit",
            "-q",
            "-m",
            "fixture",
        ],
        cwd=root,
        shell=False,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return root


def internal_observation(
    product_callable: Callable[..., Any],
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    try:
        product_result = product_callable(*args, **kwargs)
        product_error = None
    except Exception as exc:  # Product exceptions are part of the observable result.
        product_result = None
        product_error = {
            "type": type(exc).__name__,
            "message": str(exc),
        }
    return {
        "pytest_process_exit_code": 0,
        "product_result": product_result,
        "product_error": product_error,
        "product_exit_code": None,
    }


@pytest.fixture(scope="session")
def contract_helpers() -> SimpleNamespace:
    return SimpleNamespace(
        assert_cli_error=assert_cli_error,
        assert_cli_json=assert_cli_json,
        assert_document_context=assert_document_context,
        assert_error_mentions=assert_error_mentions,
        assert_error_paths=assert_error_paths,
        assert_render_bundle=assert_render_bundle,
        assert_semantic_diff_invariants=assert_semantic_diff_invariants,
        copy_design_bundle=copy_design_bundle,
        design_projection_context=design_projection_context,
        document_context=document_context,
        extract_coverage_context=extract_coverage_context,
        extract_html_data=extract_html_data,
        get_schema_repository=get_schema_repository,
        internal_observation=internal_observation,
        json_pointer=json_pointer,
        load_yaml=load_yaml,
        make_git_repo=make_git_repo,
        make_xmind=make_xmind,
        mutated_yaml=mutated_yaml,
        semantic_sha256=semantic_sha256,
        sha256_file=sha256_file,
        sync_design_source_hashes=sync_design_source_hashes,
        tree_hashes=tree_hashes,
        write_json=write_json,
        write_yaml=write_yaml,
        parse_single_json_stdout=parse_single_json_stdout,
        StdoutProtocolError=StdoutProtocolError,
        structured_error_paths=structured_error_paths,
        test_dependency_versions={
            name: importlib.metadata.version(name)
            for name in ("jsonschema", "packaging", "referencing")
        },
    )
