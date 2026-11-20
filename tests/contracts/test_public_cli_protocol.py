from __future__ import annotations

import json
import re
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest


HELP_MATRIX = (
    ("validate_handoff.py", ["--help"]),
    ("validate_handoff.py", ["-h"]),
    ("normalize_solution.py", ["--help"]),
    ("normalize_solution.py", ["-h"]),
    ("render_mindmap.py", ["--help"]),
    ("render_mindmap.py", ["-h"]),
    ("read_mindmap.py", ["--help"]),
    ("read_mindmap.py", ["-h"]),
    ("compare_case_semantics.py", ["--help"]),
    ("compare_case_semantics.py", ["-h"]),
    ("probe_repository.py", ["--help"]),
    ("probe_repository.py", ["-h"]),
    ("route_cases.py", ["--help"]),
    ("route_cases.py", ["-h"]),
    ("resume_workflow.py", ["--help"]),
    ("resume_workflow.py", ["-h"]),
    ("verify_implementation.py", ["--help"]),
    ("verify_implementation.py", ["-h"]),
    ("install_skills.py", ["--help"]),
    ("install_skills.py", ["-h"]),
    ("verify_installed_skills.py", ["--help"]),
    ("verify_installed_skills.py", ["-h"]),
    ("autotest_workflow.py", ["--help"]),
    ("autotest_workflow.py", ["-h"]),
    ("autotest_workflow.py", ["design", "--help"]),
    ("autotest_workflow.py", ["design", "-h"]),
    ("autotest_workflow.py", ["implement", "--help"]),
    ("autotest_workflow.py", ["implement", "-h"]),
    ("autotest_workflow.py", ["resume", "--help"]),
    ("autotest_workflow.py", ["resume", "-h"]),
    ("autotest_workflow.py", ["record-stage", "--help"]),
    ("autotest_workflow.py", ["record-stage", "-h"]),
)


def _large_design(
    fixture_dir: Path,
    destination: Path,
    count: int,
    helpers: Any,
) -> Path:
    generated = destination / "design.yaml"
    generated_source = destination / "test_cases.yaml"
    if generated.is_file() and generated_source.is_file():
        design = helpers.load_yaml(generated)
        source = helpers.load_yaml(generated_source)
        assert len(design["test_cases"]) == count
        assert design["test_cases"] == source["test_cases"]
        assert design["artifacts"][0]["source_test_cases_sha256"] == (
            helpers.sha256_file(generated_source)
        )
        return generated
    source = helpers.load_yaml(fixture_dir / "test_cases.yaml")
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
    source_path = destination / "test_cases.yaml"
    design_path = destination / "design.yaml"
    destination.mkdir(parents=True, exist_ok=True)
    helpers.write_yaml(source_path, source)

    design = helpers.load_yaml(fixture_dir / "valid-design.yaml")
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
    helpers.write_yaml(design_path, design)
    helpers.sync_design_source_hashes(design_path, source_path)
    return design_path


def _make_skill_source(root: Path) -> Path:
    for name in (
        "autotest-workflow",
        "autotest-strategy",
        "autotest-solution",
        "autotest-case-design",
        "autotest-case",
    ):
        skill = root / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\n"
            f"name: {name}\n"
            "version: 1.0.0\n"
            "handoff_contracts:\n"
            "  - workflow_run 1.0\n"
            "---\n",
            encoding="utf-8",
        )
    return root


@pytest.mark.parametrize(
    ("contract_case_id", "script", "args"),
    [
        pytest.param(
            f"TEST-COMMON-001-V{entry_index:02d}",
            script,
            args,
            id=f"TEST-COMMON-001-V{entry_index:02d}",
        )
        for entry_index, (script, args) in enumerate(
            HELP_MATRIX,
            start=1,
        )
    ],
)
def test_common_001_each_help_argv_is_plain_text_without_side_effects(
    contract_case_id: str,
    script: str,
    args: list[str],
    run_cli: Any,
    project_root: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    before = contract_helpers.tree_hashes(tmp_path)
    result = run_cli(script, args, cwd=tmp_path)

    assert result.returncode == 0
    assert result.argv == (
        sys.executable,
        "-B",
        str(project_root / "scripts" / script),
        *args,
    )
    assert result.stdout.strip()
    assert result.stderr == b""
    assert result.json_error is not None
    assert "usage" in result.stdout_text.lower()
    assert contract_helpers.tree_hashes(tmp_path) == before


@pytest.mark.parametrize(
    ("case_id", "expect_success"),
    [
        pytest.param("TEST-COMMON-002-V01", True, id="TEST-COMMON-002-V01"),
        pytest.param("TEST-COMMON-002-V02", False, id="TEST-COMMON-002-V02"),
    ],
)
def test_common_002_non_help_stdout_is_exactly_one_cli_result_json(
    case_id: str,
    expect_success: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    source = fixture_dir / "valid-strategy.yaml"
    if not expect_success:
        source = contract_helpers.mutated_yaml(
            source,
            tmp_path / f"{case_id}.yaml",
            lambda document: document.pop("strategy_interface"),
        )
    result = run_cli(
        "validate_handoff.py",
        ["--kind", "strategy", "--input", str(source)],
    )
    if expect_success:
        assert result.returncode == 0
        payload = contract_helpers.assert_cli_json(result)
        assert payload["status"] == "ok"
    else:
        payload = contract_helpers.assert_cli_error(result, 2, "contract_error")
        assert payload["status"] == "error"


def test_common_003_unknown_argument_returns_structured_contract_error(
    run_cli: Any,
    fixture_dir: Path,
    contract_helpers: Any,
) -> None:
    result = run_cli(
        "validate_handoff.py",
        [
            "--kind",
            "design",
            "--input",
            str(fixture_dir / "valid-design.yaml"),
            "--unknown-option",
            "x",
        ],
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
        message_contains="--unknown-option",
    )
    assert payload["status"] == "error"
    assert payload["outputs"] == []


def test_common_004_duplicate_single_value_argument_is_rejected_before_business_read(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
    read_probe: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-COMMON-004")
    expected = binding.expectation()
    assert expected["business_input_read"] is False
    assert expected["output_written"] is False
    repo_a = binding.resolve_token("repo-a", tmp_path)
    repo_b = binding.resolve_token("repo-b", tmp_path)
    output = binding.resolve_token("probe.json", tmp_path)
    repo_a = contract_helpers.make_git_repo(repo_a)
    repo_b = contract_helpers.make_git_repo(repo_b)
    for repo in (repo_a, repo_b):
        (repo / "contract-read-sentinel.txt").write_text(
            "read probe sentinel\n",
            encoding="utf-8",
        )
        nested = repo / "nested" / "contract-read-sentinel.txt"
        nested.parent.mkdir(exist_ok=True)
        nested.write_text("nested read probe sentinel\n", encoding="utf-8")
    repo_a_before = contract_helpers.tree_hashes(repo_a)
    repo_b_before = contract_helpers.tree_hashes(repo_b)
    repository_files = (repo_a / ".git" / "config", repo_b / ".git" / "config")
    probe = read_probe("TEST-COMMON-004-repositories")
    argv = binding.resolve_argv(tmp_path)
    result = run_cli(
        Path(argv[1]).name,
        argv[2:],
        env=probe.env,
    )

    contract_helpers.assert_cli_error(
        result,
        expected["exit_code"],
        expected["error_type"],
        message_contains="--repository",
    )
    assert not output.exists()
    assert contract_helpers.tree_hashes(repo_a) == repo_a_before
    assert contract_helpers.tree_hashes(repo_b) == repo_b_before
    probe.assert_not_read(*repository_files)
    probe.assert_not_read_under(repo_a, repo_b)
    probe.assert_no_native_process()


def test_common_005_schema_error_precedes_input_blocker_and_is_deterministic(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    invalid = contract_helpers.mutated_yaml(
        fixture_dir / "valid-workflow-run.yaml",
        tmp_path / "multi-error-run.yaml",
        lambda document: (
            document.update({"schema_version": "2.0"}),
            document["stages"][0].pop("name"),
        ),
    )
    first = run_cli(
        "resume_workflow.py",
        [
            "--run",
            str(invalid),
            "--output",
            str(tmp_path / "first.yaml"),
            "--dry-run",
        ],
    )
    second = run_cli(
        "resume_workflow.py",
        [
            "--run",
            str(invalid),
            "--output",
            str(tmp_path / "second.yaml"),
            "--dry-run",
        ],
    )

    for result in (first, second):
        contract_helpers.assert_cli_error(result, 2, "contract_error")
    assert [error["type"] for error in first.require_json()["errors"]] == [
        error["type"] for error in second.require_json()["errors"]
    ]
    assert not (tmp_path / "first.yaml").exists()
    assert not (tmp_path / "second.yaml").exists()


def test_common_006_error_ids_are_stable_across_three_runs(
    run_cli: Any,
    fixture_dir: Path,
    contract_helpers: Any,
) -> None:
    pattern = re.compile(
        r"^ERR-[A-Z0-9_-]+-(?:global|[A-Za-z0-9_.:-]+)-[0-9a-f]{8}$"
    )
    error_sets: list[list[str]] = []
    for _ in range(3):
        result = run_cli(
            "validate_handoff.py",
            [
                "--kind",
                "design",
                "--input",
                str(fixture_dir / "invalid-missing-success.yaml"),
            ],
        )
        payload = contract_helpers.assert_cli_error(result, 3, "input_blocker")
        ids = [error["error_id"] for error in payload["errors"]]
        assert ids
        assert all(pattern.match(error_id) for error_id in ids)
        error_sets.append(ids)
    assert error_sets[0] == error_sets[1] == error_sets[2]


@pytest.mark.parametrize(
    ("case_id", "verdict", "failure_class", "expected_retryable"),
    [
        pytest.param(
            "TEST-COMMON-007-V01",
            "infrastructure_failed",
            "toolchain_missing",
            True,
            id="TEST-COMMON-007-V01",
        ),
        pytest.param(
            "TEST-COMMON-007-V02",
            "product_failed",
            None,
            False,
            id="TEST-COMMON-007-V02",
        ),
        pytest.param(
            "TEST-COMMON-007-V03",
            "test_failed",
            "assertion_error",
            False,
            id="TEST-COMMON-007-V03",
        ),
    ],
)
def test_common_007_retryable_true_is_limited_to_infrastructure_failure(
    case_id: str,
    verdict: str,
    failure_class: str | None,
    expected_retryable: bool,
    fixture_dir: Path,
    contract_helpers: Any,
    tmp_path: Path,
    execution_binding: Any,
) -> None:
    from autotest_workflow.verification.normalize import normalize_result

    binding = execution_binding("TEST-COMMON-007")
    binding_variant = binding.variant(case_id)
    source_fixture = binding_variant["source_fixtures"][0]
    generated = binding.resolve_fixture(source_fixture, tmp_path, case_id)
    raw = json.loads(generated.read_text(encoding="utf-8"))
    assert raw["verdict"] == verdict
    assert raw["failure_class"] == failure_class

    observation = contract_helpers.internal_observation(normalize_result, raw)
    assert observation["pytest_process_exit_code"] == 0
    assert observation["product_error"] is None
    assert observation["product_exit_code"] is None
    product_result = observation["product_result"]
    schema_repository = contract_helpers.get_schema_repository()
    schema_repository.validate("adapter-result-1.0.schema.json", product_result)
    assert product_result["verdict"] == verdict
    assert product_result["failure_class"] == failure_class
    error_record = product_result["error_record"]
    assert error_record["type"] == verdict
    assert error_record["retryable"] is expected_retryable


def test_common_008_existing_output_without_force_is_not_overwritten(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output = tmp_path / "existing-solution.yaml"
    output.write_text("sentinel: keep-original\n", encoding="utf-8")
    before = contract_helpers.sha256_file(output)

    result = run_cli(
        "normalize_solution.py",
        ["--input", str(fixture_dir / "legacy-solution-1.0.yaml"), "--output", str(output)],
    )

    contract_helpers.assert_cli_error(result, 2, "contract_error")
    assert contract_helpers.sha256_file(output) == before
    assert not list(tmp_path.glob("*.tmp"))


def test_common_009_render_output_conflict_leaves_no_partial_artifacts(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output_dir = tmp_path / "render-conflict"
    output_dir.mkdir(exist_ok=True)
    sentinel = output_dir / "test_cases.xmind"
    sentinel.write_bytes(b"existing-sentinel")
    before = contract_helpers.tree_hashes(output_dir)

    result = run_cli(
        "render_mindmap.py",
        ["--input", str(fixture_dir / "valid-design.yaml"), "--output-dir", str(output_dir)],
    )

    contract_helpers.assert_cli_error(result, 2, "contract_error")
    assert contract_helpers.tree_hashes(output_dir) == before
    assert not (output_dir / "mindmap-render-manifest.json").exists()
    assert not list(output_dir.glob("*.tmp"))


def test_common_010_render_twenty_thousand_cases_with_allow_large(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _large_design(
        fixture_dir,
        tmp_path / "large-20000-input",
        20_000,
        contract_helpers,
    )
    output = tmp_path / "large-20000-output"
    result = run_cli(
        "render_mindmap.py",
        [
            "--input",
            str(design),
            "--output-dir",
            str(output),
            "--max-cases",
            "20000",
            "--allow-large",
        ],
        timeout=300,
    )

    assert result.returncode == 0
    contract_helpers.assert_cli_json(result)
    manifest = contract_helpers.assert_render_bundle(
        run_cli,
        design,
        output,
        contract_helpers,
    )
    assert manifest["semantic_case_count"] == 20_000
    assert any("large_case_set" in warning for warning in manifest["warnings"])


@pytest.mark.parametrize(
    ("case_id", "value"),
    [
        ("TEST-COMMON-011-V01", "0"),
        ("TEST-COMMON-011-V02", "20001"),
        ("TEST-COMMON-011-V03", "1.0"),
        ("TEST-COMMON-011-V04", "+1"),
        ("TEST-COMMON-011-V05", "1k"),
    ],
)
def test_common_011_render_max_cases_rejects_non_decimal_and_out_of_range(
    case_id: str,
    value: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output = tmp_path / case_id
    result = run_cli(
        "render_mindmap.py",
        [
            "--input",
            str(fixture_dir / "valid-design.yaml"),
            "--output-dir",
            str(output),
            "--max-cases",
            value,
        ],
    )
    contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
        message_contains="--max-cases",
    )
    assert not output.exists() or not any(output.iterdir())


def test_common_012_large_render_without_allow_large_returns_capability_gap(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _large_design(
        fixture_dir,
        tmp_path / "large-5001-input-no-flag",
        5001,
        contract_helpers,
    )
    output = tmp_path / "large-output-no-flag"
    result = run_cli(
        "render_mindmap.py",
        ["--input", str(design), "--output-dir", str(output)],
        timeout=300,
    )

    payload = contract_helpers.assert_cli_error(result, 4, "capability_gap")
    contract_helpers.assert_error_mentions(payload, "shard")
    assert not output.exists() or not any(output.iterdir())


def test_common_013_large_render_with_allow_large_writes_warning(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = _large_design(
        fixture_dir,
        tmp_path / "large-5001-input",
        5001,
        contract_helpers,
    )
    output = tmp_path / "large-output"
    result = run_cli(
        "render_mindmap.py",
        ["--input", str(design), "--output-dir", str(output), "--allow-large"],
        timeout=300,
    )

    assert result.returncode == 0
    contract_helpers.assert_cli_json(result)
    manifest = contract_helpers.assert_render_bundle(
        run_cli,
        design,
        output,
        contract_helpers,
    )
    assert manifest["semantic_case_count"] == 5001
    assert any("large_case_set" in warning for warning in manifest["warnings"])


def test_common_014_small_max_cases_with_allow_large_is_conflict(
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output = tmp_path / "conflict-output"
    result = run_cli(
        "render_mindmap.py",
        [
            "--input",
            str(fixture_dir / "valid-design.yaml"),
            "--output-dir",
            str(output),
            "--max-cases",
            "4999",
            "--allow-large",
        ],
    )
    payload = contract_helpers.assert_cli_error(result, 2, "contract_error")
    messages = " ".join(error["message"] for error in payload["errors"])
    assert "--max-cases" in messages
    assert "--allow-large" in messages
    assert not output.exists() or not any(output.iterdir())


@pytest.mark.parametrize(
    ("case_id", "value", "expected_exit"),
    [
        ("TEST-COMMON-015-V01", "1", 0),
        ("TEST-COMMON-015-V02", "20000", 0),
        ("TEST-COMMON-015-V03", "0", 2),
        ("TEST-COMMON-015-V04", "20001", 2),
    ],
)
def test_common_015_compare_max_cases_boundaries(
    case_id: str,
    value: str,
    expected_exit: int,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    output = tmp_path / f"{case_id}.json"
    result = run_cli(
        "compare_case_semantics.py",
        [
            "--source",
            str(fixture_dir / "case-semantic-source.yaml"),
            "--candidate",
            str(fixture_dir / "case-semantic-candidate.yaml"),
            "--output",
            str(output),
            "--max-cases",
            value,
        ],
    )

    if expected_exit == 0:
        assert result.returncode == 0
        contract_helpers.assert_cli_json(result)
        assert output.is_file()
    else:
        contract_helpers.assert_cli_error(result, 2, "contract_error")
        assert not output.exists()


@pytest.mark.parametrize(
    ("case_id", "value", "expected_exit"),
    [
        ("TEST-COMMON-016-V01", "1", 0),
        ("TEST-COMMON-016-V02", "50000", 0),
        ("TEST-COMMON-016-V03", "0", 2),
        ("TEST-COMMON-016-V04", "50001", 2),
        ("TEST-COMMON-016-V05", "-1", 2),
        ("TEST-COMMON-016-V06", "1.5", 2),
    ],
)
def test_common_016_probe_max_files_boundaries(
    case_id: str,
    value: str,
    expected_exit: int,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-COMMON-016")
    variant = binding.variant(case_id)
    source_fixture = variant["source_fixtures"][0]
    repo = binding.resolve_fixture(source_fixture, tmp_path, case_id)
    output = binding.resolve_token("<output>", tmp_path, case_id)
    assert (repo / ".git").is_dir()
    result = run_cli(
        "probe_repository.py",
        [
            "--repository",
            str(repo),
            "--output",
            str(output),
            "--max-files",
            value,
        ],
    )
    if expected_exit == 0:
        assert result.returncode == 0
        contract_helpers.assert_cli_json(result)
        assert output.is_file()
    else:
        contract_helpers.assert_cli_error(result, 2, "contract_error")
        assert not output.exists()


@pytest.mark.parametrize(
    ("case_id", "value", "expected_exit"),
    [
        ("TEST-COMMON-017-V01", "1024", 0),
        ("TEST-COMMON-017-V02", "16777216", 0),
        ("TEST-COMMON-017-V03", "1023", 2),
        ("TEST-COMMON-017-V04", "16777217", 2),
    ],
)
def test_common_017_probe_max_file_bytes_boundaries(
    case_id: str,
    value: str,
    expected_exit: int,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repo = contract_helpers.make_git_repo(tmp_path / "repo")
    output = tmp_path / f"{case_id}.json"
    result = run_cli(
        "probe_repository.py",
        [
            "--repository",
            str(repo),
            "--output",
            str(output),
            "--max-file-bytes",
            value,
        ],
    )
    if expected_exit == 0:
        assert result.returncode == 0
        assert output.is_file()
    else:
        contract_helpers.assert_cli_error(result, 2, "contract_error")
        assert not output.exists()


@pytest.mark.parametrize(
    ("case_id", "value", "expected_exit"),
    [
        ("TEST-COMMON-018-V01", "1", 0),
        ("TEST-COMMON-018-V02", "300", 0),
        ("TEST-COMMON-018-V03", "0", 2),
        ("TEST-COMMON-018-V04", "301", 2),
    ],
)
def test_common_018_probe_timeout_seconds_boundaries(
    case_id: str,
    value: str,
    expected_exit: int,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repo = contract_helpers.make_git_repo(tmp_path / "repo")
    output = tmp_path / f"{case_id}.json"
    result = run_cli(
        "probe_repository.py",
        [
            "--repository",
            str(repo),
            "--output",
            str(output),
            "--timeout-seconds",
            value,
        ],
    )
    if expected_exit == 0:
        assert result.returncode == 0
        assert output.is_file()
    else:
        contract_helpers.assert_cli_error(result, 2, "contract_error")
        assert not output.exists()


@pytest.mark.parametrize(
    ("case_id", "command_timeout", "max_total", "expected_exit"),
    [
        ("TEST-COMMON-019-V01", "1", "1", 0),
        ("TEST-COMMON-019-V02", "300", "3600", 0),
        ("TEST-COMMON-019-V03", "0", "3600", 2),
        ("TEST-COMMON-019-V04", "301", "3600", 2),
    ],
)
def test_common_019_verify_timeout_boundaries_and_invalid_report_side_effects(
    case_id: str,
    command_timeout: str,
    max_total: str,
    expected_exit: int,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-COMMON-019")
    implementation = binding.resolve_fixture(
        "tests/fixtures/verification/valid-implementation.yaml",
        tmp_path,
        case_id,
    )
    repo = binding.resolve_fixture(
        "tests/fixtures/repos/pytest-ready",
        tmp_path,
        case_id,
    )
    output_dir = binding.resolve_token("<output-dir>", tmp_path, case_id)
    assert (repo / ".git").is_dir()
    result = run_cli(
        "verify_implementation.py",
        [
            "--implementation",
            str(implementation),
            "--repository",
            str(repo),
            "--output-dir",
            str(output_dir),
            "--command-timeout",
            command_timeout,
            "--max-total-seconds",
            max_total,
        ],
    )
    if expected_exit == 0:
        assert result.returncode == 0
        assert (output_dir / "verification-report.json").is_file()
    else:
        contract_helpers.assert_cli_error(
            result,
            2,
            "contract_error",
            message_contains="--command-timeout",
        )
        assert not output_dir.exists() or not any(output_dir.iterdir())


@pytest.mark.parametrize(
    ("case_id", "command_timeout", "max_total"),
    [
        ("TEST-COMMON-020-V01", "31", "30"),
        ("TEST-COMMON-020-V02", "1", "3601"),
    ],
)
def test_common_020_total_timeout_conflicts_do_not_start_children(
    case_id: str,
    command_timeout: str,
    max_total: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    repo = contract_helpers.make_git_repo(tmp_path / "repo")
    sentinel = tmp_path / "child-started.sentinel"
    implementation_path = tmp_path / "sentinel-implementation.yaml"
    implementation = contract_helpers.load_yaml(implementation_path)
    fixture_argv = implementation["cases"][0]["commands"][0]["argv"]
    assert fixture_argv[0].replace("\\", "/") == sys.executable.replace("\\", "/")
    assert fixture_argv[1] == "-c"
    normalized_command = fixture_argv[2].replace("\\", "/").replace("//", "/")
    normalized_sentinel = str(sentinel).replace("\\", "/").replace("//", "/")
    assert normalized_sentinel in normalized_command
    implementation_path = contract_helpers.write_yaml(
        implementation_path,
        implementation,
    )
    output_dir = tmp_path / case_id
    result = run_cli(
        "verify_implementation.py",
        [
            "--implementation",
            str(implementation_path),
            "--repository",
            str(repo),
            "--output-dir",
            str(output_dir),
            "--command-timeout",
            command_timeout,
            "--max-total-seconds",
            max_total,
            "--execute",
        ],
    )
    payload = contract_helpers.assert_cli_error(result, 2, "contract_error")
    messages = " ".join(error["message"] for error in payload["errors"])
    assert "--command-timeout" in messages
    assert "--max-total-seconds" in messages
    assert not sentinel.exists()
    assert not output_dir.exists() or not any(output_dir.iterdir())


def test_common_021_run_and_run_root_are_mutually_exclusive_before_read(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
    read_probe: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-COMMON-021")
    expected = binding.expectation()
    assert expected["run_files_read"] == 0
    assert expected["output_written"] is False
    run_input = binding.resolve_token("run.yaml", tmp_path)
    run_root = binding.resolve_token("runs", tmp_path)
    output = binding.resolve_token("out.yaml", tmp_path)
    assert (run_root / "run.yaml").is_file()
    assert (run_root / "nested" / "candidate.yaml").is_file()
    run_root.mkdir(exist_ok=True)
    run_root_file = run_root / "candidate.yaml"
    run_root_file.write_text(
        "schema_version: \"1.0\"\nrun_id: \"RUN-UNREADABLE-SENTINEL\"\n",
        encoding="utf-8",
    )
    nested_run = run_root / "nested" / "candidate.yaml"
    nested_run.parent.mkdir(exist_ok=True)
    nested_run.write_text(
        "schema_version: \"1.0\"\nrun_id: \"RUN-NESTED-SENTINEL\"\n",
        encoding="utf-8",
    )
    run_root_before = contract_helpers.sha256_file(run_root_file)
    probe = read_probe("TEST-COMMON-021-run-inputs")
    argv = binding.resolve_argv(tmp_path)
    result = run_cli(
        Path(argv[1]).name,
        argv[2:],
        env=probe.env,
    )
    payload = contract_helpers.assert_cli_error(
        result,
        expected["exit_code"],
        expected["error_type"],
    )
    messages = " ".join(error["message"] for error in payload["errors"])
    assert "--run" in messages
    assert "--run-root" in messages
    assert contract_helpers.sha256_file(run_root_file) == run_root_before
    assert not output.exists()
    probe.assert_not_read(run_input, run_root_file)
    probe.assert_not_read_under(run_root)
    probe.assert_no_native_process()


def test_common_022_install_dry_run_and_apply_are_mutually_exclusive(
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
    read_probe: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-COMMON-022")
    expected = binding.expectation()
    assert expected["target_hashes_unchanged"] is True
    assert expected["backup_created"] is False
    source = binding.resolve_token("skills", tmp_path)
    target = binding.resolve_token("tests/fixtures/tmp/skills-root", tmp_path)
    source = _make_skill_source(source)
    target.mkdir(exist_ok=True)
    target_sentinel = target / "sentinel.txt"
    target_sentinel.write_text("keep\n", encoding="utf-8")
    nested_sentinel = target / "nested" / "sentinel.txt"
    nested_sentinel.parent.mkdir(exist_ok=True)
    nested_sentinel.write_text("keep nested\n", encoding="utf-8")
    before = contract_helpers.tree_hashes(target)
    probe = read_probe("TEST-COMMON-022-install-target")
    argv = binding.resolve_argv(tmp_path)

    result = run_cli(
        Path(argv[1]).name,
        argv[2:],
        env=probe.env,
    )

    payload = contract_helpers.assert_cli_error(
        result,
        expected["exit_code"],
        expected["error_type"],
    )
    messages = " ".join(error["message"] for error in payload["errors"])
    assert "--dry-run" in messages
    assert "--apply" in messages
    assert contract_helpers.tree_hashes(target) == before
    assert not (tmp_path / "backup").exists()
    probe.assert_not_read(target_sentinel)
    probe.assert_not_read_under(target)
    probe.assert_no_native_process()


@pytest.mark.parametrize(
    ("case_id", "variant"),
    [
        ("TEST-COMMON-023-V01", "parent"),
        ("TEST-COMMON-023-V02", "symlink"),
    ],
)
def test_common_023_render_output_never_escapes_explicit_root(
    case_id: str,
    variant: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
    read_probe: Any,
    execution_binding: Any,
) -> None:
    binding = execution_binding("TEST-COMMON-023")
    expected = binding.expectation(case_id)
    assert expected["exit_name"] == "security_violation"
    binding_variant = binding.variant(case_id)
    argv = binding.resolve_argv(tmp_path, case_id)
    output_flag_index = argv.index("--output-dir") + 1
    output_arg = Path(argv[output_flag_index])
    descriptors = binding_variant["actual_fixtures"]
    output_descriptor = next(
        descriptor
        for descriptor in descriptors
        if descriptor["source"]
        in {
            "tests/fixtures/security/output-path-parent",
            "tests/fixtures/security/output-path-symlink",
        }
    )
    assert output_arg == Path(
        binding.resolve_value(output_descriptor["path"], tmp_path)
    )

    outside = tmp_path / "outside"
    outside.mkdir(exist_ok=True)
    sentinel = outside / "sentinel.txt"
    sentinel.write_text("keep\n", encoding="utf-8")
    nested_sentinel = outside / "nested" / "sentinel.txt"
    nested_sentinel.parent.mkdir(exist_ok=True)
    nested_sentinel.write_text("keep nested\n", encoding="utf-8")
    before = contract_helpers.tree_hashes(outside)
    design = fixture_dir / "valid-design.yaml"
    if variant == "parent":
        safe_root = Path(
            binding.resolve_value(output_descriptor["path"], tmp_path)
        )
        safe_root.mkdir(parents=True, exist_ok=True)
        result = run_cli(
            Path(argv[1]).name,
            argv[2:],
        )
        assert result.returncode == expected["exit_code_by_variant"][case_id]
        contract_helpers.assert_cli_json(result)
        resolved_output = output_arg.resolve()
        assert resolved_output.is_dir()
        contract_helpers.assert_render_bundle(
            run_cli,
            design,
            resolved_output,
            contract_helpers,
        )
        assert contract_helpers.tree_hashes(outside) == before
        return
    else:
        symlink_path = Path(
            binding.resolve_value(output_descriptor["path"], tmp_path)
        )
        link_target = Path(
            binding.resolve_value(
                str(output_descriptor["link_target"]),
                tmp_path,
            )
        )
        assert symlink_path == output_arg
        assert symlink_path.is_symlink()
        assert symlink_path.resolve() == link_target.resolve()
        assert link_target == outside
        probe = read_probe("TEST-COMMON-023-V02-output-symlink")

    result = run_cli(
        Path(argv[1]).name,
        argv[2:],
        env=probe.env,
    )

    expected_exit = expected["exit_code_by_variant"][case_id]
    expected_error = expected["error_type_by_variant"][case_id]
    payload = contract_helpers.assert_cli_error(
        result,
        expected_exit,
        expected_error,
        exit_name=expected["exit_name"],
    )
    assert {error["type"] for error in payload["errors"]} == {
        expected_error
    }
    assert contract_helpers.tree_hashes(outside) == before
    probe.assert_not_read(sentinel, nested_sentinel)
    probe.assert_not_read_under(outside)
    probe.assert_no_native_process()


@pytest.mark.parametrize(
    ("case_id", "filename"),
    [
        ("TEST-COMMON-024-V01", "a;touch escaped.yaml"),
        ("TEST-COMMON-024-V02", "$(touch escaped).yaml"),
        ("TEST-COMMON-024-V03", "`touch escaped`.yaml"),
    ],
)
def test_common_024_shell_metacharacters_remain_one_literal_argv_path(
    case_id: str,
    filename: str,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    fixture_root = tmp_path / case_id
    fixture_root.mkdir(exist_ok=True)
    source = fixture_root / "test_cases.yaml"
    source.write_bytes((fixture_dir / "test_cases.yaml").read_bytes())
    design = fixture_root / filename
    design.write_bytes((fixture_dir / "valid-design.yaml").read_bytes())
    escaped_names = {"escaped", "escaped.yaml", "a", "touch"}

    result = run_cli(
        "validate_handoff.py",
        ["--kind", "design", "--input", str(design)],
        cwd=fixture_root,
    )

    assert result.returncode == 0
    assert result.argv[-1] == str(design)
    assert not any((fixture_root / name).exists() for name in escaped_names)
    assert not any((Path.cwd() / name).exists() for name in escaped_names)


def _draft_run(fixture_dir: Path, destination: Path, helpers: Any) -> Path:
    document = helpers.load_yaml(fixture_dir / "valid-workflow-run.yaml")
    document["document_status"] = "draft"
    document["validation_mode"] = "draft"
    document["acceptance_eligible"] = False
    document["release_gate_eligible"] = False
    document["assumptions"] = ["Draft restore uses host-only evidence"]
    document["open_items"] = ["Target device evidence is pending"]
    document["summary"]["validation_mode"] = "draft"
    document["summary"]["acceptance_eligible"] = False
    document["summary"]["release_gate_eligible"] = False
    return helpers.write_yaml(destination, document)


def _draft_probe(fixture_dir: Path, destination: Path, helpers: Any) -> Path:
    if destination.is_file():
        document = helpers.load_yaml(destination)
        assert document["document_status"] == "draft"
        assert document["validation_mode"] == "draft"
        return helpers.write_yaml(destination, document)
    document = helpers.load_yaml(fixture_dir / "valid-probe.yaml")
    design = helpers.load_yaml(fixture_dir / "draft-design.yaml")
    artifact = design["artifacts"][0]
    document.update(
        {
            "document_status": "draft",
            "validation_mode": "draft",
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "assumptions": design["assumptions"],
            "open_items": design["open_items"],
            "source_design_path": str(fixture_dir / "draft-design.yaml"),
            "source_design_sha256": helpers.sha256_file(
                fixture_dir / "draft-design.yaml"
            ),
            "source_test_cases_path": artifact["source_test_cases_path"],
            "source_test_cases_sha256": artifact["source_test_cases_sha256"],
        }
    )
    return helpers.write_yaml(destination, document)


def _draft_implementation(fixture_dir: Path, destination: Path, helpers: Any) -> Path:
    document = helpers.load_yaml(fixture_dir / "valid-implementation.yaml")
    design = helpers.load_yaml(fixture_dir / "draft-design.yaml")
    document.update(
        {
            "document_status": "draft",
            "validation_mode": "draft",
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "assumptions": design["assumptions"],
            "open_items": design["open_items"],
            "source_design_sha256": helpers.sha256_file(
                fixture_dir / "draft-design.yaml"
            ),
            "source_test_cases_sha256": design["artifacts"][0][
                "source_test_cases_sha256"
            ],
        }
    )
    return helpers.write_yaml(destination, document)


def _assert_absent_or_empty(path: Path) -> None:
    assert not path.exists() or not any(path.iterdir())


def _draft_pair_marker(*case_ids: str) -> pytest.MarkDecorator:
    return pytest.mark.parametrize(
        ("contract_case_id", "allow_draft"),
        [
            pytest.param(case_ids[index], index % 2 == 1, id=case_ids[index])
            for index in range(len(case_ids))
        ],
    )


@_draft_pair_marker("TEST-DRAFT-001", "TEST-DRAFT-002")
def test_draft_001_002_validate_requires_explicit_allow_and_preserves_context(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    source = fixture_dir / "draft-design.yaml"
    args = ["--kind", "design", "--input", str(source)]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "validate_handoff.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        return
    assert result.returncode == 0
    payload = contract_helpers.assert_cli_json(result)
    source_document = contract_helpers.load_yaml(source)
    for key in (
        "document_status",
        "validation_mode",
        "acceptance_eligible",
        "release_gate_eligible",
        "assumptions",
        "open_items",
    ):
        assert payload["details"][key] == source_document[key]


@_draft_pair_marker("TEST-DRAFT-003", "TEST-DRAFT-004")
def test_draft_003_004_normalize_requires_explicit_allow_and_keeps_draft(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    source = contract_helpers.mutated_yaml(
        fixture_dir / "legacy-solution-1.0.yaml",
        tmp_path / "draft-solution-1.0.yaml",
        lambda document: document["solution_interface"].update(
            {
                "document_status": "draft",
                "assumptions": ["Draft solution assumption"],
                "open_items": ["Draft solution remains open"],
            }
        ),
    )
    output = tmp_path / "normalized.yaml"
    args = ["--input", str(source), "--output", str(output)]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "normalize_solution.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        assert not output.exists()
        return
    assert result.returncode == 0
    payload = contract_helpers.load_yaml(output)["solution_interface"]
    assert payload["document_status"] == "draft"
    assert payload["validation_mode"] == "draft"
    assert payload["acceptance_eligible"] is False
    assert payload["release_gate_eligible"] is False
    assert payload["assumptions"] == ["Draft solution assumption"]
    assert payload["open_items"] == ["Draft solution remains open"]


@_draft_pair_marker("TEST-DRAFT-005", "TEST-DRAFT-006")
def test_draft_005_006_render_requires_explicit_allow_and_projects_context(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    source = fixture_dir / "draft-design.yaml"
    output = tmp_path / "render"
    args = ["--input", str(source), "--output-dir", str(output)]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "render_mindmap.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        _assert_absent_or_empty(output)
        return
    assert result.returncode == 0
    contract_helpers.assert_cli_json(result)
    manifest = contract_helpers.assert_render_bundle(
        run_cli,
        source,
        output,
        contract_helpers,
    )
    assert manifest["validation_mode"] == "draft"
    assert manifest["acceptance_eligible"] is False
    assert manifest["release_gate_eligible"] is False
    for artifact in manifest["artifacts"]:
        assert artifact["validation_mode"] == "draft"
        assert artifact["acceptance_eligible"] is False
        assert artifact["release_gate_eligible"] is False


@_draft_pair_marker("TEST-DRAFT-007", "TEST-DRAFT-008")
def test_draft_007_008_read_mindmap_requires_explicit_allow(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    semantic = contract_helpers.load_yaml(
        fixture_dir / "draft-case-semantic-source.yaml"
    )
    source = contract_helpers.make_xmind(tmp_path / "draft.xmind", semantic)
    output = tmp_path / "readback.yaml"
    args = ["--input", str(source), "--output", str(output)]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "read_mindmap.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        assert not output.exists()
        return
    assert result.returncode == 0
    payload = contract_helpers.load_yaml(output)
    contract_helpers.assert_document_context(
        payload,
        contract_helpers.document_context(semantic, include_source=True),
        include_source=True,
    )


@_draft_pair_marker("TEST-DRAFT-009", "TEST-DRAFT-010")
def test_draft_009_010_compare_rejects_any_draft_without_flag(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    if not allow_draft:
        cases = [
            (
                fixture_dir / "draft-case-semantic-source.yaml",
                fixture_dir / "case-semantic-candidate.yaml",
            ),
            (
                fixture_dir / "case-semantic-source.yaml",
                fixture_dir / "draft-case-semantic-candidate.yaml",
            ),
        ]
        for index, (source, candidate) in enumerate(cases):
            output = tmp_path / f"default-diff-{index}.json"
            result = run_cli(
                "compare_case_semantics.py",
                [
                    "--source",
                    str(source),
                    "--candidate",
                    str(candidate),
                    "--output",
                    str(output),
                ],
            )
            contract_helpers.assert_cli_error(result, 3, "input_blocker")
            assert not output.exists()
        return

    source = fixture_dir / "draft-case-semantic-source.yaml"
    candidate = fixture_dir / "draft-case-semantic-candidate.yaml"
    output = tmp_path / "allowed-diff.json"
    allowed = run_cli(
        "compare_case_semantics.py",
        [
            "--source",
            str(source),
            "--candidate",
            str(candidate),
            "--output",
            str(output),
            "--allow-draft",
        ],
    )
    assert allowed.returncode == 0
    contract_helpers.assert_cli_json(allowed)
    diff = json.loads(output.read_text(encoding="utf-8"))
    schema_repository = contract_helpers.get_schema_repository()
    schema_repository.validate("semantic-diff-1.0.schema.json", diff)
    contract_helpers.assert_semantic_diff_invariants(diff)
    expected_context = contract_helpers.document_context(
        contract_helpers.load_yaml(source),
        include_source=True,
    )
    for key in (
        "document_status",
        "validation_mode",
        "acceptance_eligible",
        "release_gate_eligible",
        "assumptions",
        "open_items",
    ):
        assert diff[key] == expected_context[key]
    assert contract_helpers.document_context(
        diff["source"],
        include_source=True,
    ) == expected_context
    assert contract_helpers.document_context(
        diff["candidate"],
        include_source=True,
    ) == expected_context


@_draft_pair_marker("TEST-DRAFT-011", "TEST-DRAFT-012")
def test_draft_011_012_probe_requires_explicit_allow_and_preserves_context(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    repo = contract_helpers.make_git_repo(tmp_path / "repo")
    design = fixture_dir / "draft-design.yaml"
    output = tmp_path / "probe.yaml"
    args = [
        "--repository",
        str(repo),
        "--output",
        str(output),
        "--design",
        str(design),
    ]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "probe_repository.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        assert not output.exists()
        return
    assert result.returncode == 0
    payload = contract_helpers.load_yaml(output)
    expected = contract_helpers.design_projection_context(
        contract_helpers.load_yaml(design)
    )
    contract_helpers.assert_document_context(payload, expected, include_source=True)
    assert payload["source_design_sha256"] == contract_helpers.sha256_file(design)


@_draft_pair_marker("TEST-DRAFT-013", "TEST-DRAFT-014")
def test_draft_013_014_route_requires_explicit_allow(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    design = fixture_dir / "draft-design.yaml"
    probe = _draft_probe(fixture_dir, tmp_path / "draft-probe.yaml", contract_helpers)
    output = tmp_path / "route.yaml"
    args = [
        "--design",
        str(design),
        "--probe",
        str(probe),
        "--output",
        str(output),
    ]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "route_cases.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        assert not output.exists()
        return
    assert result.returncode == 0
    payload = contract_helpers.load_yaml(output)
    expected = contract_helpers.design_projection_context(
        contract_helpers.load_yaml(design)
    )
    contract_helpers.assert_document_context(payload, expected, include_source=True)
    assert payload["source_design_sha256"] == contract_helpers.sha256_file(design)
    assert payload["source_test_cases_sha256"] == (
        contract_helpers.load_yaml(design)["artifacts"][0][
            "source_test_cases_sha256"
        ]
    )


@_draft_pair_marker("TEST-DRAFT-015", "TEST-DRAFT-016")
def test_draft_015_016_resume_workflow_requires_explicit_allow(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    run = _draft_run(fixture_dir, tmp_path / "draft-run.yaml", contract_helpers)
    before = contract_helpers.sha256_file(run)
    output = tmp_path / "plan.yaml"
    args = ["--run", str(run), "--output", str(output)]
    if allow_draft:
        args.extend(["--allow-draft", "--dry-run"])
    result = run_cli(
        "resume_workflow.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        assert not output.exists()
    else:
        assert result.returncode == 0
        payload = contract_helpers.load_yaml(output)
        expected = contract_helpers.document_context(
            contract_helpers.load_yaml(run)
        )
        contract_helpers.assert_document_context(payload, expected)
    assert contract_helpers.sha256_file(run) == before


@_draft_pair_marker("TEST-DRAFT-017", "TEST-DRAFT-018")
def test_draft_017_018_verify_requires_explicit_allow_and_marks_not_run(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    implementation = _draft_implementation(
        fixture_dir,
        tmp_path / "draft-implementation.yaml",
        contract_helpers,
    )
    repo = contract_helpers.make_git_repo(tmp_path / "repo")
    output = tmp_path / "verify"
    args = [
        "--implementation",
        str(implementation),
        "--repository",
        str(repo),
        "--output-dir",
        str(output),
    ]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "verify_implementation.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        _assert_absent_or_empty(output)
        return
    assert result.returncode == 0
    report = json.loads(
        (output / "verification-report.json").read_text(encoding="utf-8")
    )
    expected = contract_helpers.document_context(
        contract_helpers.load_yaml(implementation)
    )
    contract_helpers.assert_document_context(report, expected)
    assert all(result["verdict"] == "not_run" for result in report["results"])
    assert all(
        result["reason_code"] == "execution_not_requested"
        for result in report["results"]
    )


@_draft_pair_marker("TEST-DRAFT-019", "TEST-DRAFT-020")
def test_draft_019_020_workflow_design_requires_explicit_allow(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    intake = contract_helpers.mutated_yaml(
        fixture_dir / "valid-intake.yaml",
        tmp_path / "draft-intake.yaml",
        lambda document: document.update(
            {
                "document_status": "draft",
                "validation_mode": "draft",
                "acceptance_eligible": False,
                "release_gate_eligible": False,
                "assumptions": ["Draft design pilot"],
                "open_items": ["Final requirements are pending"],
            }
        ),
    )
    output = tmp_path / "design-run"
    args = [
        "design",
        "--intake",
        str(intake),
        "--output-dir",
        str(output),
    ]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "autotest_workflow.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        _assert_absent_or_empty(output)
        return
    assert result.returncode == 0
    run_files = list(output.glob("*.yaml"))
    assert run_files
    run = next(
        document
        for document in (contract_helpers.load_yaml(path) for path in run_files)
        if document.get("schema_version") == "1.0" and "run_id" in document
    )
    assert run["status"] == "in_progress"
    assert run["summary"]["current_stage"] == "INTAKE"
    assert run["summary"]["stage_counts"]["pending"] == 11
    assert run["summary"]["stage_counts"]["in_progress"] == 1
    expected = contract_helpers.document_context(
        contract_helpers.load_yaml(intake)
    )
    contract_helpers.assert_document_context(run, expected)


def _draft_design_review(
    fixture_dir: Path,
    destination: Path,
    helpers: Any,
) -> Path:
    design_path = fixture_dir / "draft-design.yaml"
    source_path = fixture_dir / "draft-test-cases.yaml"
    design = helpers.load_yaml(design_path)
    event = helpers.load_yaml(fixture_dir / "valid-workflow-event.yaml")
    event.update(
        {
            "stage": "DESIGN_REVIEW",
            "document_status": "draft",
            "validation_mode": "draft",
            "acceptance_eligible": False,
            "release_gate_eligible": False,
            "assumptions": design["assumptions"],
            "open_items": design["open_items"],
            "review": {
                "review_id": "REVIEW-DESIGN-DRAFT-001",
                "stage": "DESIGN_REVIEW",
                "reviewer": "SE",
                "status": "approved_for_draft_validation",
                "scope": "draft_validation",
                "design_sha256": helpers.sha256_file(design_path),
                "source_test_cases_sha256": helpers.sha256_file(source_path),
                "findings": [],
                "conditions": [],
                "evidence": [],
                "reviewed_at": "2026-11-18T00:00:00Z",
            },
        }
    )
    return helpers.write_yaml(destination, event)


@_draft_pair_marker("TEST-DRAFT-021", "TEST-DRAFT-022")
def test_draft_021_022_workflow_implement_requires_explicit_allow(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    review = _draft_design_review(
        fixture_dir,
        tmp_path / "draft-design-review.yaml",
        contract_helpers,
    )
    repo = contract_helpers.make_git_repo(tmp_path / "repo")
    design = fixture_dir / "draft-design.yaml"
    output = tmp_path / "implement-run"
    args = [
        "implement",
        "--design",
        str(design),
        "--design-review",
        str(review),
        "--repository",
        str(repo),
        "--output-dir",
        str(output),
    ]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "autotest_workflow.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        _assert_absent_or_empty(output)
        return
    assert result.returncode == 0
    run_files = list(output.glob("*.yaml"))
    assert run_files
    run = next(
        document
        for document in (contract_helpers.load_yaml(path) for path in run_files)
        if document.get("schema_version") == "1.0" and "run_id" in document
    )
    expected = contract_helpers.document_context(
        contract_helpers.load_yaml(design)
    )
    contract_helpers.assert_document_context(run, expected)
    assert "REVIEW-DESIGN-DRAFT-001" in json.dumps(run, ensure_ascii=False)
    assert any(
        stage["status"] in {"pending", "blocked"}
        for stage in run["stages"]
    )


@_draft_pair_marker("TEST-DRAFT-023", "TEST-DRAFT-024")
def test_draft_023_024_workflow_resume_requires_explicit_allow(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    run = _draft_run(fixture_dir, tmp_path / "draft-run.yaml", contract_helpers)
    before = contract_helpers.sha256_file(run)
    output = tmp_path / "resume.yaml"
    args = ["resume", "--run", str(run), "--output", str(output)]
    if allow_draft:
        args.extend(["--allow-draft", "--dry-run"])
    result = run_cli(
        "autotest_workflow.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        assert not output.exists()
    else:
        assert result.returncode == 0
        payload = contract_helpers.load_yaml(output)
        expected = contract_helpers.document_context(
            contract_helpers.load_yaml(run)
        )
        contract_helpers.assert_document_context(payload, expected)
    assert contract_helpers.sha256_file(run) == before


@_draft_pair_marker("TEST-DRAFT-025", "TEST-DRAFT-026")
def test_draft_025_026_record_stage_requires_explicit_allow(
    contract_case_id: str,
    allow_draft: bool,
    run_cli: Any,
    fixture_dir: Path,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    del contract_case_id
    run = _draft_run(fixture_dir, tmp_path / "draft-run.yaml", contract_helpers)
    event = contract_helpers.mutated_yaml(
        fixture_dir / "valid-workflow-event.yaml",
        tmp_path / "draft-event.yaml",
        lambda document: document.update(
            {
                "document_status": "draft",
                "validation_mode": "draft",
                "acceptance_eligible": False,
                "release_gate_eligible": False,
                "assumptions": contract_helpers.load_yaml(run)["assumptions"],
                "open_items": contract_helpers.load_yaml(run)["open_items"],
            }
        ),
    )
    run_before = contract_helpers.sha256_file(run)
    event_before = contract_helpers.sha256_file(event)
    output = tmp_path / "new-run.yaml"
    args = [
        "record-stage",
        "--run",
        str(run),
        "--event",
        str(event),
        "--output",
        str(output),
    ]
    if allow_draft:
        args.append("--allow-draft")
    result = run_cli(
        "autotest_workflow.py",
        args,
    )
    if not allow_draft:
        contract_helpers.assert_cli_error(result, 3, "input_blocker")
        assert not output.exists()
        assert contract_helpers.sha256_file(run) == run_before
        return
    assert result.returncode == 0
    new_run = contract_helpers.load_yaml(output)
    expected_run_context = contract_helpers.document_context(
        contract_helpers.load_yaml(run)
    )
    contract_helpers.assert_document_context(new_run, expected_run_context)
    assert new_run["assumptions"] == contract_helpers.load_yaml(event)["assumptions"]
    assert new_run["open_items"] == contract_helpers.load_yaml(event)["open_items"]
    assert len(new_run["stages"][0]["history"]) == len(
        contract_helpers.load_yaml(run)["stages"][0]["history"]
    ) + 1
    assert contract_helpers.sha256_file(run) == run_before
    assert contract_helpers.sha256_file(event) == event_before
