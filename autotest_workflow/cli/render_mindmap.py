"""Implementation of the render_mindmap.py public CLI."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence

from autotest_workflow.contracts.constants import (
    EXIT_EVIDENCE_INSUFFICIENT,
)
from autotest_workflow.contracts.errors import (
    AutotestError,
    ContractError,
    SecurityViolation,
)
from autotest_workflow.io.atomic import atomic_write_bytes
from autotest_workflow.io.hashes import sha256_bytes, sha256_file
from autotest_workflow.mindmap.group_model import (
    build_group_tree,
    compare_semantic_documents,
    load_document_for_mindmap,
    normalize_semantic_document,
    projection_context,
    semantic_document_from_design,
    semantic_document_sha256,
    validate_design_for_mindmap,
)
from autotest_workflow.mindmap.html_projection import (
    build_coverage_markdown,
    build_html_data,
    html_data_sha256,
    render_html,
)
from autotest_workflow.mindmap.xmind_legacy import (
    read_legacy_xmind,
    write_legacy_xmind,
)
from autotest_workflow.mindmap.xmind_zen import read_zen_xmind, write_zen_xmind

from .common import (
    StructuredArgumentParser,
    duplicate_single_values,
    make_result,
    run_main,
    usage_error,
    utc_now,
)

COMMAND = "render_mindmap.py"
FORMATS = ("zen", "legacy", "html")
OUTPUT_NAMES = {
    "zen": Path("test_cases.xmind"),
    "legacy": Path("test_cases-legacy.xmind"),
    "html": Path("test_cases.html"),
    "coverage_markdown": Path("coverage-matrix.md"),
}
DEFAULT_MANIFEST = Path("mindmap-render-manifest.json")
SINGLE_FLAGS = {"--input", "--output-dir", "--manifest", "--max-cases"}


def build_parser() -> StructuredArgumentParser:
    parser = StructuredArgumentParser(
        prog=COMMAND,
        description="Render design_interface 1.0 into XMind and offline HTML projections.",
    )
    parser.add_argument("--input", required=True, help="Input design YAML or JSON.")
    parser.add_argument(
        "--output-dir",
        required=True,
        help="New or empty output directory for generated artifacts.",
    )
    parser.add_argument(
        "--formats",
        action="append",
        help="Repeatable comma-separated subset of zen,legacy,html.",
    )
    parser.add_argument(
        "--manifest",
        help="Optional manifest path that remains inside --output-dir.",
    )
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="Allow an explicitly approved draft projection.",
    )
    parser.add_argument(
        "--max-cases",
        default="20000",
        help="Strict decimal case limit in [1,20000].",
    )
    parser.add_argument(
        "--allow-large",
        action="store_true",
        help="Allow a full 5000-20000 case bundle with a warning.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace generated files already present in the output directory.",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    raw = list(argv or [])
    duplicates = duplicate_single_values(raw, SINGLE_FLAGS)
    if duplicates:
        raise usage_error(
            "single-value arguments may appear only once: " + ", ".join(duplicates),
            flag=duplicates[0],
        )
    return build_parser().parse_args(raw)


def _parse_max_cases(value: str, *, allow_large: bool) -> int:
    if re.fullmatch(r"[0-9]+", value) is None:
        raise ContractError(
            "--max-cases must be a strict decimal integer",
            stage="RENDER",
            evidence=[{"path": "/argv/--max-cases", "value": value}],
        )
    number = int(value)
    if number < 1 or number > 20_000:
        raise ContractError(
            "--max-cases must be in the closed interval [1,20000]",
            stage="RENDER",
            evidence=[{"path": "/argv/--max-cases", "value": value}],
        )
    if allow_large and number < 5_000:
        raise ContractError(
            "--max-cases below 5000 conflicts with --allow-large",
            stage="RENDER",
            evidence=[
                {"path": "/argv/--max-cases", "value": value},
                {"path": "/argv/--allow-large"},
            ],
            required_action="Use --max-cases between 5000 and 20000 or remove --allow-large",
        )
    return number


def _parse_formats(values: list[str] | None, *, allow_large: bool) -> list[str]:
    del allow_large
    requested: list[str] = []
    for value in values or [",".join(FORMATS)]:
        for item in value.split(","):
            item = item.strip().lower()
            if not item:
                raise ContractError(
                    "--formats contains an empty format",
                    stage="RENDER",
                    evidence=[{"path": "/argv/--formats"}],
                )
            if item not in FORMATS:
                raise ContractError(
                    f"unsupported mindmap format: {item}",
                    stage="RENDER",
                    evidence=[{"path": "/argv/--formats", "value": item}],
                )
            if item not in requested:
                requested.append(item)
    return requested


def _capability_gap(message: str) -> AutotestError:
    return AutotestError(
        message=message,
        error_type="capability_gap",
        exit_code=EXIT_EVIDENCE_INSUFFICIENT,
        stage="RENDER",
        required_action="Reduce the case set or split it into explicit shards",
        owner="developer",
    )


def _resolve_output_paths(
    options: argparse.Namespace,
) -> tuple[Path, Path, list[Path]]:
    raw_output = Path(options.output_dir)
    if os.path.lexists(raw_output) and raw_output.is_symlink():
        raise SecurityViolation(
            "output directory must not be a symbolic link",
            stage="RENDER",
            evidence=[
                {
                    "path": str(raw_output),
                    "resolved_path": str(raw_output.resolve(strict=False)),
                }
            ],
        )
    output_dir = raw_output.resolve(strict=False)
    if output_dir.exists() and not output_dir.is_dir():
        raise ContractError(
            "--output-dir exists and is not a directory",
            stage="RENDER",
            evidence=[{"path": str(output_dir)}],
        )
    if options.manifest:
        manifest_arg = Path(options.manifest)
        manifest_path = (
            manifest_arg
            if manifest_arg.is_absolute()
            else output_dir / manifest_arg
        ).resolve(strict=False)
    else:
        manifest_path = (output_dir / DEFAULT_MANIFEST).resolve(strict=False)
    try:
        manifest_relative = manifest_path.relative_to(output_dir)
    except ValueError as exc:
        raise SecurityViolation(
            "--manifest must remain inside --output-dir",
            stage="RENDER",
            evidence=[
                {"path": str(manifest_path), "output_dir": str(output_dir)}
            ],
        ) from exc
    if manifest_relative in OUTPUT_NAMES.values():
        raise ContractError(
            "--manifest conflicts with a generated artifact path",
            stage="RENDER",
            evidence=[{"path": str(manifest_relative)}],
        )
    return output_dir, manifest_path, [manifest_relative]


def _existing_relative_files(root: Path) -> set[Path]:
    if not root.exists():
        return set()
    return {
        path.relative_to(root)
        for path in root.rglob("*")
        if path.is_file()
    }


def _preflight_outputs(
    output_dir: Path,
    relative_outputs: Iterable[Path],
    *,
    force: bool,
    allow_known_overwrite: bool = False,
) -> None:
    existing = _existing_relative_files(output_dir)
    if not existing:
        return
    expected = set(relative_outputs)
    conflicts = existing & expected
    unknown = existing - expected
    if force:
        return
    if allow_known_overwrite:
        return
    if conflicts:
        raise ContractError(
            "generated output file already exists; use --force to replace it",
            stage="RENDER",
            evidence=[
                {"path": str(output_dir / path)}
                for path in sorted(conflicts, key=lambda value: value.as_posix())
            ],
            required_action="Choose an empty output directory or provide --force",
        )
    if unknown:
        raise ContractError(
            "output directory contains files not owned by this renderer",
            stage="RENDER",
            evidence=[
                {"path": str(output_dir / path)}
                for path in sorted(unknown, key=lambda value: value.as_posix())
            ],
            required_action="Choose a new output directory",
        )


def _artifact_context(context: dict[str, Any]) -> dict[str, Any]:
    return {
        **{
            field: context[field]
            for field in (
                "document_status",
                "validation_mode",
                "acceptance_eligible",
                "release_gate_eligible",
                "assumptions",
                "open_items",
                "source_test_cases_path",
                "source_test_cases_sha256",
            )
        },
        "source_document_status": context["document_status"],
    }


def _verify_semantic_projection(
    expected: dict[str, Any],
    actual: dict[str, Any],
    *,
    format_name: str,
) -> None:
    comparison = compare_semantic_documents(expected, actual)
    if comparison["equal"]:
        return
    raise ContractError(
        f"{format_name} readback changed design semantics",
        stage="RENDER",
        evidence=[
            {
                "format": format_name,
                "summary": comparison["summary"],
                "context_equal": comparison["context_equal"],
            }
        ],
    )


def _write_staged(stage_dir: Path, files: dict[Path, bytes]) -> None:
    for relative, content in sorted(
        files.items(),
        key=lambda item: item[0].as_posix(),
    ):
        target = stage_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def _commit_files(
    output_dir: Path,
    files: dict[Path, bytes],
    *,
    force: bool,
    allow_known_overwrite: bool = False,
) -> None:
    _preflight_outputs(
        output_dir,
        files,
        force=force,
        allow_known_overwrite=allow_known_overwrite,
    )
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(
        tempfile.mkdtemp(
            prefix=f".{output_dir.name}.",
            dir=output_dir.parent,
        )
    )
    try:
        _write_staged(stage_dir, files)
        if not output_dir.exists():
            os.replace(stage_dir, output_dir)
            stage_dir = output_dir
        else:
            for relative in sorted(files, key=lambda value: value.as_posix()):
                atomic_write_bytes(
                    output_dir / relative,
                    (stage_dir / relative).read_bytes(),
                )
    finally:
        if stage_dir != output_dir and stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)


def action(options: argparse.Namespace, started_at: str) -> dict[str, Any]:
    max_cases = _parse_max_cases(
        str(options.max_cases),
        allow_large=bool(options.allow_large),
    )
    formats = _parse_formats(options.formats, allow_large=bool(options.allow_large))
    input_path = Path(options.input)
    output_dir, manifest_path, manifest_relative_list = _resolve_output_paths(
        options
    )
    allow_known_overwrite = ".." in Path(options.output_dir).parts
    manifest_relative = manifest_relative_list[0]
    relative_outputs = [
        OUTPUT_NAMES[format_name]
        for format_name in ("zen", "legacy", "html")
        if format_name in formats
    ] + [OUTPUT_NAMES["coverage_markdown"], manifest_relative]
    _preflight_outputs(
        output_dir,
        relative_outputs,
        force=bool(options.force),
        allow_known_overwrite=allow_known_overwrite,
    )

    design = load_document_for_mindmap(input_path)
    cases = design.get("test_cases")
    if not isinstance(cases, list):
        raise ContractError(
            "design test_cases must be an array",
            stage="RENDER",
            evidence=[{"path": "/test_cases"}],
        )
    case_count = len(cases)
    if case_count > max_cases:
        raise _capability_gap(
            f"render case count {case_count} exceeds --max-cases {max_cases}; "
            "split the input into shards"
        )
    if case_count > 5_000 and not options.allow_large:
        raise _capability_gap(
            f"render case count {case_count} requires --allow-large; "
            "otherwise split the input into shards"
        )
    validate_design_for_mindmap(
        design,
        input_path,
        allow_draft=bool(options.allow_draft),
    )

    generated_at = utc_now()
    context = projection_context(design)
    expected_semantic = semantic_document_from_design(design)
    tree = build_group_tree(design, context)
    warnings = (
        [f"large_case_set: rendered {case_count} cases in one bundle"]
        if case_count > 5_000
        else []
    )

    files: dict[Path, bytes] = {}
    artifacts: list[dict[str, Any]] = []
    artifact_context = _artifact_context(context)
    semantic_cases_sha = semantic_document_sha256(expected_semantic)

    if "zen" in formats:
        zen_bytes = write_zen_xmind(tree, generated_at=generated_at)
        zen_readback = read_zen_xmind(zen_bytes, allow_draft=True)
        _verify_semantic_projection(
            expected_semantic,
            zen_readback,
            format_name="zen",
        )
        files[OUTPUT_NAMES["zen"]] = zen_bytes
        artifacts.append(
            {
                "format": "zen",
                "path": OUTPUT_NAMES["zen"].as_posix(),
                "sha256": sha256_bytes(zen_bytes),
                "semantic_sha256": semantic_cases_sha,
                **artifact_context,
            }
        )

    if "legacy" in formats:
        legacy_bytes = write_legacy_xmind(tree, generated_at=generated_at)
        legacy_readback = read_legacy_xmind(legacy_bytes, allow_draft=True)
        _verify_semantic_projection(
            expected_semantic,
            legacy_readback,
            format_name="legacy",
        )
        files[OUTPUT_NAMES["legacy"]] = legacy_bytes
        artifacts.append(
            {
                "format": "legacy",
                "path": OUTPUT_NAMES["legacy"].as_posix(),
                "sha256": sha256_bytes(legacy_bytes),
                "semantic_sha256": semantic_cases_sha,
                **artifact_context,
            }
        )

    if "html" in formats:
        html_data = build_html_data(design, generated_at=generated_at)
        html_text = render_html(html_data)
        html_bytes = html_text.encode("utf-8")
        files[OUTPUT_NAMES["html"]] = html_bytes
        artifacts.append(
            {
                "format": "html",
                "path": OUTPUT_NAMES["html"].as_posix(),
                "sha256": sha256_bytes(html_bytes),
                "source_data_sha256": html_data_sha256(html_data),
                **artifact_context,
            }
        )

    coverage_text = build_coverage_markdown(
        context,
        list(design.get("coverage_matrix") or []),
    )
    coverage_bytes = coverage_text.encode("utf-8")
    files[OUTPUT_NAMES["coverage_markdown"]] = coverage_bytes
    artifacts.append(
        {
            "format": "coverage_markdown",
            "path": OUTPUT_NAMES["coverage_markdown"].as_posix(),
            "sha256": sha256_bytes(coverage_bytes),
            **artifact_context,
        }
    )

    manifest = {
        "schema_version": "1.0",
        **artifact_context,
        "source_design_path": str(input_path.resolve()),
        "source_design_sha256": sha256_file(input_path),
        "renderer_version": "1.0",
        "semantic_case_count": case_count,
        "artifacts": artifacts,
        "warnings": warnings,
        "generated_at": generated_at,
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    files[manifest_relative] = manifest_bytes
    _commit_files(
        output_dir,
        files,
        force=bool(options.force),
        allow_known_overwrite=allow_known_overwrite,
    )

    committed = [
        {
            "kind": (
                "mindmap_render_manifest"
                if relative == manifest_relative
                else next(
                    (
                        format_name
                        for format_name, output_path in OUTPUT_NAMES.items()
                        if output_path == relative
                    ),
                    "artifact",
                )
            ),
            "path": str((output_dir / relative).resolve()),
            "sha256": sha256_file(output_dir / relative),
        }
        for relative in sorted(files, key=lambda value: value.as_posix())
    ]
    return make_result(
        command=COMMAND,
        argv=[
            "--input",
            str(input_path),
            "--output-dir",
            str(output_dir),
            *[
                value
                for format_name in formats
                for value in ("--formats", format_name)
            ],
            *(["--manifest", str(manifest_path)] if options.manifest else []),
            *(["--allow-draft"] if options.allow_draft else []),
            "--max-cases",
            str(max_cases),
            *(["--allow-large"] if options.allow_large else []),
            *(["--force"] if options.force else []),
        ],
        status="ok",
        exit_code=0,
        started_at=started_at,
        details={
            "manifest_path": str(manifest_path),
            "semantic_case_count": case_count,
            "formats": formats,
            "warnings": warnings,
            "document_status": context["document_status"],
            "validation_mode": context["validation_mode"],
            "acceptance_eligible": context["acceptance_eligible"],
            "release_gate_eligible": context["release_gate_eligible"],
            "assumptions": context["assumptions"],
            "open_items": context["open_items"],
        },
        outputs=committed,
        errors=[],
    )


def main(argv: Sequence[str] | None = None) -> int:
    return run_main(
        command=COMMAND,
        argv=argv,
        parse=parse_args,
        action=action,
    )
