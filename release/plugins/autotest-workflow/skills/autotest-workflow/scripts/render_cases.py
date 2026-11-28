#!/usr/bin/env python3
"""Render case YAML as deterministic Zen XMind."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from case_documents import (
    document_context,
    load_case_document,
    render_case_note,
    render_document_note,
)
from errors import ContractError, PluginError, emit_error
from hashes import sha256_bytes
from xmind_zen import MindmapTopic, write_zen_xmind


GENERATED_AT = "1970-01-01T00:00:00Z"


def _token(value: str) -> str:
    result = re.sub(r"[^A-Za-z0-9_.:-]+", "-", value).strip("-")
    return result or "item"


def build_topic_tree(document: dict[str, Any]) -> MindmapTopic:
    groups: dict[str, list[dict[str, Any]]] = {}
    group_order: list[str] = []
    for case in document["test_cases"]:
        module = case["module"]
        if module not in groups:
            groups[module] = []
            group_order.append(module)
        groups[module].append(case)

    group_topics: list[MindmapTopic] = []
    for group_index, module in enumerate(group_order, start=1):
        case_topics = [
            MindmapTopic(
                node_id=f"case-{_token(case['id'])}",
                title=f"[{case['id']}] {case['title']}",
                note=render_case_note(case),
            )
            for case in groups[module]
        ]
        group_topics.append(
            MindmapTopic(
                node_id=f"group-{group_index}-{_token(module)}",
                title=module,
                children=case_topics,
            )
        )
    project = document["project"]
    project_name = project.get("name") if isinstance(project, dict) else None
    title = f"{project_name} - 测试用例" if project_name else "测试用例"
    return MindmapTopic(
        node_id="root",
        title=title,
        note=render_document_note(document),
        children=group_topics,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render test_cases.yaml into a Zen XMind file."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        document = load_case_document(args.input)
        archive = write_zen_xmind(
            build_topic_tree(document),
            generated_at=GENERATED_AT,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(archive)
        print(
            json.dumps(
                {
                    "status": "ok",
                    "output": str(args.output),
                    "case_count": len(document["test_cases"]),
                    "sha256": sha256_bytes(archive),
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 0
    except PluginError as exc:
        return emit_error(exc)
    except OSError as exc:
        return emit_error(
            ContractError(
                f"file operation failed: {exc}",
                stage="RENDER",
            )
        )


if __name__ == "__main__":
    sys.exit(main())
