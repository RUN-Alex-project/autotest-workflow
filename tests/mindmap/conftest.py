from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

import pytest


MINDMAP_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "mindmap"
MALICIOUS_GENERATOR = MINDMAP_FIXTURES / "malicious-members.py"
CONTEXT_KEYS = (
    "document_status",
    "validation_mode",
    "acceptance_eligible",
    "release_gate_eligible",
    "assumptions",
    "open_items",
    "source_test_cases_path",
    "source_test_cases_sha256",
)


@dataclass(frozen=True)
class MinimalInput:
    design_path: Path
    source_path: Path
    design: Mapping[str, Any]
    source: Mapping[str, Any]

    @property
    def draft_args(self) -> list[str]:
        return ["--allow-draft"]


@pytest.fixture
def minimal_input(
    tmp_path: Path,
    contract_helpers: Any,
) -> MinimalInput:
    design = copy.deepcopy(
        contract_helpers.load_yaml(MINDMAP_FIXTURES / "valid-minimal.yaml")
    )
    source = {
        "schema_version": design["schema_version"],
        **{
            key: copy.deepcopy(design[key])
            for key in (
                "document_status",
                "validation_mode",
                "acceptance_eligible",
                "release_gate_eligible",
                "assumptions",
                "open_items",
            )
        },
        "test_cases": copy.deepcopy(design["test_cases"]),
    }
    source_path = tmp_path / "input" / "test_cases.yaml"
    contract_helpers.write_yaml(source_path, source)
    source_file_hash = contract_helpers.sha256_file(source_path)
    source_semantic_hash = contract_helpers.semantic_sha256(source)
    artifact = design["artifacts"][0]
    artifact.update(
        {
            "path": source_path.name,
            "sha256": source_file_hash,
            "source_test_cases_path": source_path.name,
            "source_test_cases_sha256": source_file_hash,
            "source_test_cases_semantic_sha256": source_semantic_hash,
        }
    )
    design_path = source_path.parent / "design.yaml"
    contract_helpers.write_yaml(design_path, design)
    return MinimalInput(
        design_path=design_path,
        source_path=source_path,
        design=design,
        source=source,
    )


def failure_detail(result: Any) -> str:
    return (
        f"argv={result.argv!r}\n"
        f"stdout={result.stdout_text!r}\n"
        f"stderr={result.stderr_text!r}"
    )


def require_success(result: Any, contract_helpers: Any) -> dict[str, Any]:
    assert result.returncode == 0, (
        f"expected success, got {result.returncode}\n{failure_detail(result)}"
    )
    return contract_helpers.assert_cli_json(result)


def render_bundle(
    run_cli: Callable[..., Any],
    minimal_input: MinimalInput,
    output_dir: Path,
    contract_helpers: Any,
    *,
    formats: str | None = None,
) -> dict[str, Any]:
    args = [
        "--input",
        str(minimal_input.design_path),
        "--output-dir",
        str(output_dir),
        *minimal_input.draft_args,
    ]
    if formats is not None:
        args.extend(["--formats", formats])
    result = run_cli("render_mindmap.py", args)
    return require_success(result, contract_helpers)


def read_mindmap(
    run_cli: Callable[..., Any],
    archive: Path,
    output: Path,
    contract_helpers: Any,
) -> dict[str, Any]:
    result = run_cli(
        "read_mindmap.py",
        [
            "--input",
            str(archive),
            "--output",
            str(output),
            "--format",
            "auto",
            "--allow-draft",
        ],
    )
    return require_success(result, contract_helpers)


def compare_semantics(
    run_cli: Callable[..., Any],
    source: Path,
    candidate: Path,
    output: Path,
    contract_helpers: Any,
    *,
    expected_exit: int,
) -> dict[str, Any]:
    result = run_cli(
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
    if expected_exit == 0:
        require_success(result, contract_helpers)
    else:
        contract_helpers.assert_cli_error(
            result,
            expected_exit,
            "input_blocker",
        )
    assert output.is_file(), (
        f"semantic diff was not written\n{failure_detail(result)}"
    )
    diff = json.loads(output.read_text(encoding="utf-8"))
    assert isinstance(diff, dict)
    return diff


def expected_case_order(cases: Sequence[Mapping[str, Any]]) -> list[str]:
    return [
        str(case["id"])
        for case in sorted(
            cases,
            key=lambda case: (int(case["input_order"]), str(case["id"])),
        )
    ]


def projection_context(document: Mapping[str, Any]) -> dict[str, Any]:
    artifact = document["artifacts"][0]
    return {
        **{
            key: document[key]
            for key in (
                "document_status",
                "validation_mode",
                "acceptance_eligible",
                "release_gate_eligible",
                "assumptions",
                "open_items",
            )
        },
        "source_test_cases_path": artifact["source_test_cases_path"],
        "source_test_cases_sha256": artifact["source_test_cases_sha256"],
    }


def assert_projection_context(
    document: Mapping[str, Any],
    design: Mapping[str, Any],
) -> None:
    expected = projection_context(design)
    actual = {key: document[key] for key in CONTEXT_KEYS}
    assert actual == expected


def walk_attached_topics(
    topic: Mapping[str, Any],
) -> Iterator[dict[str, Any]]:
    writable = topic if isinstance(topic, dict) else dict(topic)
    yield writable
    children = writable.get("children", {}).get("attached", [])
    for child in children:
        yield from walk_attached_topics(child)


def load_zen_content(path: Path) -> list[Any]:
    with zipfile.ZipFile(path) as archive:
        value = json.loads(archive.read("content.json").decode("utf-8"))
    assert isinstance(value, list)
    return value


def rewrite_zen_content(path: Path, content: Sequence[Any]) -> None:
    replacement = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    rewrite_zip_member(path, "content.json", replacement)


def rewrite_zip_member(path: Path, member: str, replacement: bytes) -> None:
    temporary = path.with_name(f"{path.name}.rewrite")
    with zipfile.ZipFile(path) as source:
        entries = [
            (info, replacement if info.filename == member else source.read(info))
            for info in source.infolist()
        ]
    with zipfile.ZipFile(temporary, "w") as target:
        for info, data in entries:
            target.writestr(info, data)
    os.replace(temporary, path)


def find_leaf(
    content: list[Any],
    case_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    root = content[0]["rootTopic"]
    for topic in walk_attached_topics(root):
        title = str(topic.get("title", ""))
        if title.startswith(f"[{case_id}]"):
            children = topic.get("children", {}).get("attached", [])
            assert children == [], f"case topic {case_id} is not a leaf"
            return content[0], topic
    raise AssertionError(f"case topic not found: {case_id}")


def topic_note(topic: Mapping[str, Any]) -> str:
    return str(topic["notes"]["plain"]["content"])


def set_topic_note(topic: dict[str, Any], content: str) -> None:
    topic["notes"]["plain"]["content"] = content


def replace_case_envelope(
    note: str,
    mutator: Callable[[dict[str, Any]], None],
) -> str:
    begin = "AUTOTEST_CASE_JSON_BEGIN\n"
    end = "\nAUTOTEST_CASE_JSON_END"
    prefix, separator, remainder = note.partition(begin)
    assert separator, "case machine block begin marker is missing"
    payload, separator, suffix = remainder.partition(end)
    assert separator, "case machine block end marker is missing"
    envelope = json.loads(payload)
    assert isinstance(envelope, dict)
    mutator(envelope)
    encoded = json.dumps(
        envelope,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return prefix + begin + encoded + end + suffix


def replace_document_envelope(
    note: str,
    mutator: Callable[[dict[str, Any]], None],
) -> str:
    begin = "AUTOTEST_DOCUMENT_JSON_BEGIN\n"
    end = "\nAUTOTEST_DOCUMENT_JSON_END"
    prefix, separator, remainder = note.partition(begin)
    assert separator, "document machine block begin marker is missing"
    payload, separator, suffix = remainder.partition(end)
    assert separator, "document machine block end marker is missing"
    document = json.loads(payload)
    assert isinstance(document, dict)
    mutator(document)
    encoded = json.dumps(
        document,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return prefix + begin + encoded + end + suffix


def mutate_human_priority(note: str, replacement: str) -> str:
    label = "\u4f18\u5148\u7ea7: "
    match = re.search(rf"(?m)^{re.escape(label)}(P[0-3])$", note)
    assert match, "human priority line is missing"
    return note[: match.start()] + label + replacement + note[match.end() :]


def mutate_case_priority(path: Path, case_id: str, priority: str) -> None:
    content = load_zen_content(path)
    _, topic = find_leaf(content, case_id)
    note = topic_note(topic)

    def update(envelope: dict[str, Any]) -> None:
        envelope["case"]["priority"] = priority

    note = replace_case_envelope(note, update)
    set_topic_note(topic, mutate_human_priority(note, priority))
    rewrite_zen_content(path, content)


def mutate_human_priority_only(path: Path, case_id: str, priority: str) -> None:
    content = load_zen_content(path)
    _, topic = find_leaf(content, case_id)
    set_topic_note(topic, mutate_human_priority(topic_note(topic), priority))
    rewrite_zen_content(path, content)


def duplicate_case_topic(path: Path, case_id: str) -> None:
    content = load_zen_content(path)
    sheet, topic = find_leaf(content, case_id)
    parent = next(
        candidate
        for candidate in walk_attached_topics(sheet["rootTopic"])
        if any(child is topic for child in candidate.get("children", {}).get("attached", []))
    )
    duplicate = copy.deepcopy(topic)
    duplicate["id"] = f"{topic['id']}-duplicate"
    parent["children"]["attached"].append(duplicate)
    rewrite_zen_content(path, content)


def mutate_document_context(path: Path) -> dict[str, Any]:
    content = load_zen_content(path)
    root = content[0]["rootTopic"]
    changed: dict[str, Any] = {}

    def update(document: dict[str, Any]) -> None:
        document["open_items"] = [
            *document.get("open_items", []),
            "External XMind edit kept root and leaf context aligned",
        ]
        document["assumptions"] = [
            *document.get("assumptions", []),
            "Context changed by a human editor",
        ]
        changed.update(copy.deepcopy(document))

    set_topic_note(root, replace_document_envelope(topic_note(root), update))
    for topic in walk_attached_topics(root):
        if not str(topic.get("title", "")).startswith("[TC-"):
            continue

        def update_leaf(envelope: dict[str, Any]) -> None:
            envelope["document"] = copy.deepcopy(changed)

        set_topic_note(
            topic,
            replace_case_envelope(topic_note(topic), update_leaf),
        )
    rewrite_zen_content(path, content)
    return changed


def mutate_layout_only(path: Path) -> None:
    content = load_zen_content(path)
    root = content[0]["rootTopic"]
    for index, topic in enumerate(walk_attached_topics(root)):
        topic["id"] = f"layout-{index:03d}"
        topic["style"] = {
            "id": "layout-only",
            "properties": {"line-color": "#123456"},
        }
    content[0]["topicPositioning"] = "floating"
    rewrite_zen_content(path, content)


def generate_malicious_archive(
    project_root: Path,
    tmp_path: Path,
    variant: str,
) -> Path:
    del project_root
    output = tmp_path / f"{variant}.xmind"
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            str(MALICIOUS_GENERATOR),
            "--variant",
            variant,
            "--output",
            str(output),
        ],
        cwd=tmp_path,
        shell=False,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
    )
    assert result.returncode == 0, (
        f"fixture generator failed for {variant}: "
        f"stdout={result.stdout!r}, stderr={result.stderr!r}"
    )
    assert output.is_file()
    return output
