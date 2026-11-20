from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.mindmap.conftest import (
    MinimalInput,
    generate_malicious_archive,
    render_bundle,
)


pytestmark = pytest.mark.mindmap


@pytest.mark.parametrize(
    "variant",
    [
        "zip-slip",
        "absolute",
        "windows-absolute",
        "backslash-traversal",
        "case-collision",
        "symlink",
        "dtd-entity",
        "zip-bomb",
        "nul-member",
    ],
)
def test_unsafe_archive_members_are_rejected_before_semantic_read(
    variant: str,
    project_root: Path,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    archive = generate_malicious_archive(project_root, tmp_path, variant)
    output = tmp_path / f"{variant}.yaml"
    result = run_cli(
        "read_mindmap.py",
        [
            "--input",
            str(archive),
            "--output",
            str(output),
            "--format",
            "auto",
        ],
    )
    contract_helpers.assert_cli_error(
        result,
        5,
        "contract_error",
        exit_name="security_violation",
    )
    assert not output.exists()


def test_truncated_zip_is_contract_error_not_semantic_drift(
    project_root: Path,
    run_cli: Any,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    archive = generate_malicious_archive(project_root, tmp_path, "truncated")
    output = tmp_path / "truncated.yaml"
    result = run_cli(
        "read_mindmap.py",
        [
            "--input",
            str(archive),
            "--output",
            str(output),
        ],
    )
    contract_helpers.assert_cli_error(result, 2, "contract_error")
    assert not output.exists()


def test_render_rejects_source_snapshot_hash_mismatch_before_writing(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    design = contract_helpers.load_yaml(minimal_input.design_path)
    design["artifacts"][0]["source_test_cases_sha256"] = "0" * 64
    invalid_design = tmp_path / "mismatched-design.yaml"
    contract_helpers.write_yaml(invalid_design, design)
    output_dir = tmp_path / "mismatched-output"

    result = run_cli(
        "render_mindmap.py",
        [
            "--input",
            str(invalid_design),
            "--output-dir",
            str(output_dir),
            "--allow-draft",
        ],
    )
    payload = contract_helpers.assert_cli_error(
        result,
        2,
        "contract_error",
    )
    contract_helpers.assert_error_mentions(
        payload,
        "source_test_cases_sha256",
    )
    assert not output_dir.exists() or not any(output_dir.iterdir())


def test_render_path_escape_uses_security_exit_without_partial_outputs(
    run_cli: Any,
    minimal_input: MinimalInput,
    tmp_path: Path,
    contract_helpers: Any,
) -> None:
    safe_output = tmp_path / "safe-output"
    escaped_manifest = tmp_path / "outside.json"
    result = run_cli(
        "render_mindmap.py",
        [
            "--input",
            str(minimal_input.design_path),
            "--output-dir",
            str(safe_output),
            "--manifest",
            str(escaped_manifest),
            "--allow-draft",
        ],
    )
    contract_helpers.assert_cli_error(
        result,
        5,
        "contract_error",
        exit_name="security_violation",
    )
    assert not safe_output.exists() or not any(safe_output.iterdir())
    assert not escaped_manifest.exists()
