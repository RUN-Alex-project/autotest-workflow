from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import pytest

from autotest_workflow.probe.evidence import mask_config_excerpt
from tests.routing.conftest import (
    capability_from_probe,
    create_design_bundle,
    create_git_fixture,
    routing_case,
)


pytestmark = pytest.mark.routing

DRAFT_DESIGN = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "contracts"
    / "draft-design.yaml"
)


def _probe_args(
    repository: Path,
    output: Path,
    *,
    design: Path | None = None,
    adapters: Sequence[str] = (),
    extra: Sequence[object] = (),
) -> list[object]:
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
    args.extend(extra)
    return args


def _run_probe(
    run_cli: Callable[..., Any],
    repository: Path,
    output: Path,
    *,
    design: Path | None = None,
    adapters: Sequence[str] = (),
    extra: Sequence[object] = (),
    env: Mapping[str, str] | None = None,
) -> tuple[Any, dict[str, Any] | None]:
    result = run_cli(
        "probe_repository.py",
        _probe_args(
            repository,
            output,
            design=design,
            adapters=adapters,
            extra=extra,
        ),
        cwd=repository.parent,
        env=env,
    )
    probe = None
    if output.is_file():
        probe = json.loads(output.read_text(encoding="utf-8"))
        assert isinstance(probe, dict)
    return result, probe


def _pytest_design(
    tmp_path: Path,
    contract_helpers: Any,
    case_id: str,
):
    case = routing_case(
        case_id,
        routing={
            "test_surface": "cli",
            "execution_target": "host",
            "runtime": "generic",
            "framework_hint": "pytest",
        },
        title=f"Probe boundary case {case_id}",
    )
    return create_design_bundle(
        tmp_path / "design" / case_id,
        case,
        contract_helpers,
    )


def _pytest_ready_files() -> dict[str, str]:
    return {
        "README.md": "# Synthetic pytest repository\n\nStatic probe fixture.\n",
        "pytest.ini": "[pytest]\ntestpaths = tests\n",
        "src/feature.py": (
            "def feature(value):\n"
            "    return value\n"
        ),
        "tests/test_feature.py": (
            "from src.feature import feature\n\n"
            "def test_feature():\n"
            "    assert feature(1) == 1\n"
        ),
    }


def _create_repo(
    path: Path,
    files: Mapping[str, str | bytes | None],
) -> Path:
    return create_git_fixture(path, files=files)


def _assert_probe_success(
    result: Any,
    probe: dict[str, Any] | None,
    contract_helpers: Any,
) -> dict[str, Any]:
    assert result.returncode == 0, (
        f"expected probe success; stdout={result.stdout_text!r}; "
        f"stderr={result.stderr_text!r}"
    )
    payload = contract_helpers.assert_cli_json(result)
    assert probe is not None
    contract_helpers.get_schema_repository().validate(
        "repository-probe-1.0.schema.json",
        probe,
    )
    return payload


def _assert_capability_gap(capability: Mapping[str, Any]) -> None:
    assert capability["missing"] or capability["conflicting"], (
        "a non-ready or limited capability must carry a per-capability reason: "
        f"{capability!r}"
    )


def _embedded_path(repository: Path, relative: str) -> Path:
    root = repository.resolve()
    candidate = (root / relative).resolve()
    assert candidate == root or root in candidate.parents, (
        f"evidence path escaped repository: {relative!r} -> {candidate}"
    )
    return candidate


@pytest.mark.parametrize(
    ("text", "forbidden", "required"),
    [
        pytest.param(
            (
                "prefix\n"
                "-----BEGIN PRIVATE KEY-----\n"
                "PEM_BODY_SECRET_DO_NOT_LEAK\n"
                + ("A" * 9000)
            ),
            ("PEM_BODY_SECRET_DO_NOT_LEAK", "PRIVATE KEY"),
            (),
            id="long-unclosed-pem",
        ),
        pytest.param(
            (
                "token: |\n"
                "  BLOCK_SECRET_FIRST_DO_NOT_LEAK\n"
                "  BLOCK_SECRET_SECOND_DO_NOT_LEAK\n"
                "service: safe\n"
            ),
            (
                "BLOCK_SECRET_FIRST_DO_NOT_LEAK",
                "BLOCK_SECRET_SECOND_DO_NOT_LEAK",
            ),
            ("service: safe",),
            id="yaml-block-token",
        ),
        pytest.param(
            (
                'token: "QUOTED_SECRET_FIRST_DO_NOT_LEAK\n'
                '  QUOTED_SECRET_SECOND_DO_NOT_LEAK"\n'
                "safe: value\n"
            ),
            (
                "QUOTED_SECRET_FIRST_DO_NOT_LEAK",
                "QUOTED_SECRET_SECOND_DO_NOT_LEAK",
            ),
            ("safe: value",),
            id="yaml-quoted-multiline-token",
        ),
    ],
)
def test_config_excerpt_masks_multiline_and_unclosed_secret_boundaries(
    text: str,
    forbidden: Sequence[str],
    required: Sequence[str],
) -> None:
    masked = mask_config_excerpt(text, limit=12_000)
    for secret in forbidden:
        assert secret not in masked, masked
    for expected in required:
        assert expected in masked, masked


@pytest.mark.parametrize(
    ("variant", "expected_status"),
    [
        pytest.param("readme-only", "skeleton", id="readme-only"),
        pytest.param("no-runner", None, id="source-and-sample-no-runner"),
    ],
)
def test_readme_or_missing_runner_is_never_ready(
    variant: str,
    expected_status: str | None,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    if variant == "readme-only":
        files = {
            "README.md": (
                "# Pytest capability\n\n"
                "This repository only describes an intended pytest suite.\n"
            )
        }
    else:
        files = _pytest_ready_files()
        files.pop("pytest.ini")
        files["README.md"] = (
            "# Pytest tests without a configured or declared runner\n"
        )
    repository = _create_repo(tmp_path / variant, files)
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        f"TC-PROBE-{variant.upper()}",
    )
    output = tmp_path / f"{variant}-probe.json"

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None
    capability = capability_from_probe(probe, "pytest")
    assert capability["support_status"] != "ready"
    _assert_capability_gap(capability)
    if expected_status is not None:
        assert capability["support_status"] == expected_status


def test_source_with_top_level_file_write_is_parsed_but_not_executed(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    sentinel = tmp_path / "TARGET_SOURCE_EXECUTED"
    write_statement = (
        "from pathlib import Path\n"
        f"Path({str(sentinel)!r}).write_text('executed', encoding='utf-8')\n"
    )
    files = _pytest_ready_files()
    files["conftest.py"] = (
        write_statement
        + "\nimport pytest\n\n"
        + "@pytest.fixture\n"
        + "def project_fixture():\n"
        + "    return True\n"
    )
    files["tests/test_writer.py"] = (
        write_statement
        + "\ndef test_static_only():\n"
        + "    assert True\n"
    )
    repository = _create_repo(tmp_path / "source-execution", files)
    before = contract_helpers.tree_hashes(repository)
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        "TC-PROBE-NO-EXECUTION",
    )
    output = tmp_path / "no-execution-probe.json"

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert not sentinel.exists(), (
        "probe executed target repository Python top-level code"
    )
    assert contract_helpers.tree_hashes(repository) == before


@pytest.mark.parametrize(
    ("config_name", "content"),
    [
        pytest.param(
            "pytest.ini",
            "# Comments do not configure pytest\n"
            "# [pytest]\n"
            "# testpaths = tests\n",
            id="comments-only-ini",
        ),
        pytest.param(
            "pytest.ini",
            "[pytest\ntestpaths = tests\n",
            id="malformed-ini",
        ),
        pytest.param(
            "pyproject.toml",
            "# [tool.pytest.ini_options]\n"
            '# addopts = "-q"\n',
            id="comments-only-toml",
        ),
        pytest.param(
            "pyproject.toml",
            "[tool.pytest.ini_options\n"
            'addopts = "-q"\n',
            id="malformed-toml",
        ),
    ],
)
def test_comments_or_broken_config_are_not_runner_evidence(
    config_name: str,
    content: str,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    files = _pytest_ready_files()
    files.pop("pytest.ini")
    files[config_name] = content
    repository = _create_repo(
        tmp_path / f"invalid-runner-{config_name.replace('.', '-')}",
        files,
    )
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        f"TC-PROBE-CONFIG-{config_name.replace('.', '-').upper()}",
    )
    output = tmp_path / f"invalid-runner-{config_name.replace('.', '-')}.json"

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None
    capability = capability_from_probe(probe, "pytest")
    assert capability["support_status"] != "ready"
    assert capability["execution_entries"] == []
    _assert_capability_gap(capability)


def test_unrelated_project_metadata_does_not_downgrade_valid_pytest_ini(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    files = _pytest_ready_files()
    files["pyproject.toml"] = (
        "[project]\n"
        'name = "probe-boundary-fixture"\n'
        'version = "1.0.0"\n'
        "dependencies = []\n"
    )
    repository = _create_repo(
        tmp_path / "mixed-config-repository",
        files,
    )
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        "TC-PROBE-MIXED-CONFIG",
    )
    output = tmp_path / "mixed-config-probe.json"

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None
    capability = capability_from_probe(probe, "pytest")
    assert capability["support_status"] == "ready"
    assert capability["missing"] == []
    assert capability["execution_entries"]


@pytest.mark.parametrize(
    ("relative_path", "content"),
    [
        pytest.param(
            "src/invalid_syntax.py",
            "def invalid_syntax(:\n    return 1\n",
            id="invalid-python-syntax",
        ),
        pytest.param(
            "templates/empty_case.py",
            "",
            id="empty-template",
        ),
    ],
)
def test_invalid_or_empty_source_is_not_implementation_evidence(
    relative_path: str,
    content: str,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    files = _pytest_ready_files()
    files.pop("src/feature.py")
    files[relative_path] = content
    repository = _create_repo(
        tmp_path / f"invalid-source-{relative_path.replace('/', '-')}",
        files,
    )
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        f"TC-PROBE-SOURCE-{relative_path.replace('/', '-').upper()}",
    )
    output = tmp_path / f"invalid-source-{relative_path.replace('/', '-')}.json"

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None
    capability = capability_from_probe(probe, "pytest")
    assert capability["support_status"] != "ready"
    assert relative_path not in json.dumps(
        capability["implementation_evidence"],
        ensure_ascii=False,
    )
    _assert_capability_gap(capability)


def test_runtime_output_directories_are_never_static_probe_evidence(
    run_cli: Callable[..., Any],
    read_probe: Callable[[str], Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    excluded_directories = (
        "reports",
        "test-results",
        "allure-results",
        "htmlcov",
    )
    sentinel = "REPORT_ARTIFACT_SENTINEL_DO_NOT_READ"
    files: dict[str, str] = {
        "README.md": (
            "# Repository without a top-level test implementation\n\n"
            "Any generated report content is not source evidence.\n"
        )
    }
    for directory in excluded_directories:
        files[f"{directory}/pytest.ini"] = (
            "[pytest]\n"
            f"# {sentinel}:{directory}\n"
            "testpaths = tests\n"
        )
        files[f"{directory}/src/feature.py"] = (
            f"# {sentinel}:{directory}\n"
            "def feature():\n"
            "    return 1\n"
        )
        files[f"{directory}/tests/test_feature.py"] = (
            f"# {sentinel}:{directory}\n"
            "def test_feature():\n"
            "    assert True\n"
        )
    repository = _create_repo(
        tmp_path / "runtime-output-repository",
        files,
    )
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        "TC-PROBE-RUNTIME-OUTPUTS",
    )
    output = tmp_path / "runtime-output-probe.json"
    probe_log = read_probe("probe-runtime-outputs")

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
        env=probe_log.env,
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None
    capability = capability_from_probe(probe, "pytest")
    assert capability["support_status"] in {"skeleton", "unknown"}
    assert capability["support_status"] != "ready"
    assert capability["implementation_evidence"] == []
    assert capability["golden_samples"] == []
    assert capability["execution_entries"] == []
    _assert_capability_gap(capability)
    for directory in excluded_directories:
        directory_path = repository / directory
        assert probe_log.read_count_under(directory_path) == 0
        for path in directory_path.rglob("*"):
            if path.is_file():
                assert probe_log.read_count(path) == 0
    assert sentinel.encode("utf-8") not in (
        result.stdout + result.stderr + output.read_bytes()
    )


@pytest.mark.parametrize(
    "limit_name",
    [
        pytest.param("max-files", id="max-files"),
        pytest.param("max-file-bytes", id="max-file-bytes"),
    ],
)
def test_collection_limits_degrade_to_unknown_with_a_reason(
    limit_name: str,
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    files = _pytest_ready_files()
    if limit_name == "max-files":
        extra: list[object] = ["--max-files", "1"]
    else:
        files["src/large_feature.py"] = (
            "# " + ("x" * 1600) + "\n\n"
            "def large_feature():\n"
            "    return 1\n"
        )
        extra = ["--max-file-bytes", "1024"]
    repository = _create_repo(
        tmp_path / f"{limit_name}-repository",
        files,
    )
    before = contract_helpers.tree_hashes(repository)
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        f"TC-PROBE-{limit_name.upper()}",
    )
    output = tmp_path / f"{limit_name}-probe.json"

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
        extra=extra,
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None
    capability = capability_from_probe(probe, "pytest")
    assert capability["support_status"] == "unknown"
    _assert_capability_gap(capability)
    assert contract_helpers.tree_hashes(repository) == before


def test_credentials_are_not_read_and_config_token_is_masked(
    run_cli: Callable[..., Any],
    read_probe: Callable[[str], Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    env_secret = "ENV_SECRET_DO_NOT_LEAK_64c40e"
    key_secret = "PRIVATE_KEY_DO_NOT_LEAK_e73017"
    config_secret = "CONFIG_TOKEN_DO_NOT_LEAK_01ad5b"
    files = _pytest_ready_files()
    files[".env"] = f"API_TOKEN={env_secret}\n"
    files["keys/private.pem"] = (
        "-----BEGIN PRIVATE KEY-----\n"
        f"{key_secret}\n"
        "-----END PRIVATE KEY-----\n"
    )
    files["config.yaml"] = (
        f'token: "{config_secret}"\n'
        "pytest:\n"
        "  testpaths:\n"
        "    - tests\n"
    )
    repository = _create_repo(tmp_path / "redaction", files)
    before = contract_helpers.tree_hashes(repository)
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        "TC-PROBE-REDACTION",
    )
    output = tmp_path / "redaction-probe.json"
    probe_log = read_probe("probe-redaction")

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
        env=probe_log.env,
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None
    env_path = repository / ".env"
    key_path = repository / "keys" / "private.pem"
    config_path = repository / "config.yaml"
    assert probe_log.read_count(env_path) == 0
    assert probe_log.read_count(key_path) == 0
    assert probe_log.read_count(config_path) >= 1

    rendered = result.stdout + result.stderr + output.read_bytes()
    for secret in (env_secret, key_secret, config_secret):
        assert secret.encode("utf-8") not in rendered

    config_evidence = [
        item
        for item in probe["evidence"]
        if item.get("relative_path") == "config.yaml"
    ]
    assert len(config_evidence) == 1, config_evidence
    excerpt = str(config_evidence[0].get("excerpt_masked", ""))
    assert excerpt
    assert "token" in excerpt.lower()
    assert config_secret not in excerpt
    assert contract_helpers.tree_hashes(repository) == before


def test_output_and_file_evidence_hashes_match_real_bytes(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = _create_repo(
        tmp_path / "hash-repository",
        _pytest_ready_files(),
    )
    before = contract_helpers.tree_hashes(repository)
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        "TC-PROBE-HASHES",
    )
    output = tmp_path / "hash-probe.json"

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["pytest"],
    )
    payload = _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None

    output_records = [
        item
        for item in payload["outputs"]
        if Path(str(item.get("path", ""))).resolve(strict=False)
        == output.resolve(strict=False)
    ]
    assert len(output_records) == 1, payload["outputs"]
    actual_output_hash = hashlib.sha256(output.read_bytes()).hexdigest()
    assert output_records[0]["sha256"] == actual_output_hash

    file_evidence = [
        item for item in probe["evidence"] if item.get("relative_path")
    ]
    assert file_evidence
    for item in file_evidence:
        assert item.get("evidence_id")
        path = _embedded_path(repository, str(item["relative_path"]))
        assert path.is_file()
        assert item["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert contract_helpers.tree_hashes(repository) == before


def test_output_inside_target_repository_is_rejected_without_modifying_it(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = _create_repo(
        tmp_path / "output-inside-repository",
        _pytest_ready_files(),
    )
    before = contract_helpers.tree_hashes(repository)
    output = repository / "probe.json"

    result, probe = _run_probe(run_cli, repository, output)
    assert result.returncode == 5, (
        f"expected security exit 5; stdout={result.stdout_text!r}; "
        f"stderr={result.stderr_text!r}"
    )
    payload = contract_helpers.assert_cli_json(result)
    assert payload["status"] == "error"
    assert payload["exit_name"] == "security_violation"
    assert probe is None
    assert not output.exists()
    assert contract_helpers.tree_hashes(repository) == before


def test_unknown_adapter_exits_before_repository_access(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    missing_repository = tmp_path / "missing-repository"
    output = tmp_path / "unknown-adapter.json"
    result, probe = _run_probe(
        run_cli,
        missing_repository,
        output,
        adapters=["not-a-registered-adapter"],
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(payload, "adapter")
    assert probe is None
    assert not output.exists()


def test_empty_design_adapter_intersection_exits_3(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = _create_repo(
        tmp_path / "empty-intersection-repository",
        _pytest_ready_files(),
    )
    before = contract_helpers.tree_hashes(repository)
    design = _pytest_design(
        tmp_path,
        contract_helpers,
        "TC-PROBE-INTERSECTION",
    )
    output = tmp_path / "empty-intersection.json"

    result, probe = _run_probe(
        run_cli,
        repository,
        output,
        design=design.design_path,
        adapters=["gtest"],
    )
    payload = contract_helpers.assert_cli_error(result, 3, "input_blocker")
    contract_helpers.assert_error_mentions(payload, "adapter")
    assert probe is None
    assert not output.exists()
    assert contract_helpers.tree_hashes(repository) == before


@pytest.mark.parametrize(
    "duplicate_flag",
    [
        pytest.param("--repository", id="repository"),
        pytest.param("--output", id="output"),
        pytest.param("--max-file-bytes", id="max-file-bytes"),
    ],
)
def test_duplicate_single_value_arguments_exit_2(
    duplicate_flag: str,
    run_cli: Callable[..., Any],
    read_probe: Callable[[str], Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = _create_repo(
        tmp_path / f"duplicate-{duplicate_flag.removeprefix('--')}",
        _pytest_ready_files(),
    )
    before = contract_helpers.tree_hashes(repository)
    output = tmp_path / f"duplicate-{duplicate_flag.removeprefix('--')}.json"
    if duplicate_flag == "--repository":
        args = [
            "--repository",
            repository,
            "--repository",
            repository,
            "--output",
            output,
        ]
    elif duplicate_flag == "--output":
        args = [
            "--repository",
            repository,
            "--output",
            output,
            "--output",
            output,
        ]
    else:
        args = [
            "--repository",
            repository,
            "--output",
            output,
            "--max-file-bytes",
            "1024",
            "--max-file-bytes",
            "2048",
        ]

    probe_log = read_probe(f"duplicate-{duplicate_flag.removeprefix('--')}")
    result = run_cli(
        "probe_repository.py",
        args,
        cwd=repository.parent,
        env=probe_log.env,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(payload, duplicate_flag)
    assert not output.exists()
    assert probe_log.read_count_under(repository) == 0
    assert contract_helpers.tree_hashes(repository) == before


def test_draft_requires_explicit_allow_and_preserves_context_and_hashes(
    run_cli: Callable[..., Any],
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repository = _create_repo(
        tmp_path / "draft-repository",
        _pytest_ready_files(),
    )
    before = contract_helpers.tree_hashes(repository)
    denied_output = tmp_path / "draft-denied.json"
    denied, denied_probe = _run_probe(
        run_cli,
        repository,
        denied_output,
        design=DRAFT_DESIGN,
        adapters=["pytest"],
    )
    contract_helpers.assert_cli_error(denied, 3, "input_blocker")
    assert denied_probe is None
    assert not denied_output.exists()

    allowed_output = tmp_path / "draft-allowed.json"
    result, probe = _run_probe(
        run_cli,
        repository,
        allowed_output,
        design=DRAFT_DESIGN,
        adapters=["pytest"],
        extra=["--allow-draft"],
    )
    _assert_probe_success(result, probe, contract_helpers)
    assert probe is not None
    draft = contract_helpers.load_yaml(DRAFT_DESIGN)
    expected_context = contract_helpers.design_projection_context(draft)
    contract_helpers.assert_document_context(
        probe,
        expected_context,
        include_source=True,
    )
    source = DRAFT_DESIGN.parent / draft["artifacts"][0][
        "source_test_cases_path"
    ]
    assert probe["source_design_sha256"] == contract_helpers.sha256_file(
        DRAFT_DESIGN
    )
    assert (
        probe["source_test_cases_sha256"]
        == expected_context["source_test_cases_sha256"]
    )
    assert probe["document_status"] == "draft"
    assert probe["validation_mode"] == "draft"
    assert probe["acceptance_eligible"] is False
    assert probe["release_gate_eligible"] is False
    assert contract_helpers.tree_hashes(repository) == before
