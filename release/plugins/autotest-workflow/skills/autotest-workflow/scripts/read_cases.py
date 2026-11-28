#!/usr/bin/env python3
"""Read case semantics from a Zen XMind archive."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from case_documents import (
    CASE_BEGIN,
    parse_case_note,
    parse_document_note,
    validate_document,
    write_json,
)
from errors import ContractError, PluginError, emit_error
from xmind_zen import read_zen_xmind, walk_topics


def recover_semantic(path: Path) -> dict[str, Any]:
    snapshot = read_zen_xmind(path)
    context = parse_document_note(snapshot.root.note, path="rootTopic.notes")
    cases: list[dict[str, Any]] = []
    case_paths: list[str] = []
    seen: dict[str, str] = {}
    for topic, topic_path in list(walk_topics(snapshot.root))[1:]:
        if not topic.note or CASE_BEGIN not in topic.note:
            continue
        case_path = f"zen.cases[{len(cases)}]"
        case = parse_case_note(topic.note, path=case_path)
        assert case is not None
        case_id = case["id"]
        if case_id in seen:
            raise ContractError(
                f"duplicate case id {case_id} in Zen",
                stage="ZEN",
                case_id=case_id,
                evidence=[
                    {"path": f"{seen[case_id]}.id", "case_id": case_id},
                    {"path": f"{case_path}.id", "case_id": case_id},
                ],
            )
        seen[case_id] = case_path
        cases.append(case)
        case_paths.append(topic_path)
    document = {**context, "test_cases": cases}
    validate_document(document)
    return {
        **context,
        "source": {
            "path": path.name,
            "format": "zen",
            "sha256": snapshot.source_sha256,
            "entries": list(snapshot.entries),
        },
        "case_count": len(cases),
        "case_topic_paths": case_paths,
        "cases": cases,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read deterministic case semantics from Zen XMind."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        semantic = recover_semantic(args.input)
        write_json(args.output, semantic)
        print(
            json.dumps(
                {
                    "status": "ok",
                    "output": str(args.output),
                    "case_count": semantic["case_count"],
                    "source_sha256": semantic["source"]["sha256"],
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
                stage="READ",
            )
        )


if __name__ == "__main__":
    sys.exit(main())
