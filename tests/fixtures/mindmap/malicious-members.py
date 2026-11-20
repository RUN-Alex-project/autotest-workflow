from __future__ import annotations

import argparse
import json
import struct
import zipfile
import zlib
from pathlib import Path


FIXED_TIME = (1980, 1, 1, 0, 0, 0)
CONTENT_JSON = b"[]"
METADATA_JSON = b'{"creator":{"name":"mindmap-e2e","version":"1.0"}}'
MANIFEST_JSON = b'{"file-entries":[{"full-path":"content.json"}]}'


def _info(
    name: str,
    *,
    compress_type: int = zipfile.ZIP_STORED,
    external_attr: int = 0,
) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
    info.compress_type = compress_type
    info.external_attr = external_attr
    return info


def _write_zip(
    output: Path,
    entries: list[tuple[zipfile.ZipInfo, bytes]],
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w") as archive:
        for info, data in entries:
            archive.writestr(info, data)


def _write_raw_zip(
    output: Path,
    entries: list[tuple[bytes, bytes]],
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    local_records: list[bytes] = []
    central_records: list[bytes] = []
    offset = 0
    for name, data in entries:
        crc = zlib.crc32(data) & 0xFFFFFFFF
        local = (
            struct.pack(
                "<IHHHHHIIIHH",
                0x04034B50,
                20,
                0,
                0,
                0,
                0,
                crc,
                len(data),
                len(data),
                len(name),
                0,
            )
            + name
            + data
        )
        local_records.append(local)
        central_records.append(
            struct.pack(
                "<IHHHHHHIIIHHHHHII",
                0x02014B50,
                20,
                20,
                0,
                0,
                0,
                0,
                crc,
                len(data),
                len(data),
                len(name),
                0,
                0,
                0,
                0,
                0,
                offset,
            )
            + name
        )
        offset += len(local)

    central = b"".join(central_records)
    end = struct.pack(
        "<IHHHHIIH",
        0x06054B50,
        0,
        0,
        len(entries),
        len(entries),
        len(central),
        offset,
        0,
    )
    output.write_bytes(b"".join(local_records) + central + end)


def _safe_entries() -> list[tuple[zipfile.ZipInfo, bytes]]:
    return [
        (_info("content.json"), CONTENT_JSON),
        (_info("metadata.json"), METADATA_JSON),
        (_info("manifest.json"), MANIFEST_JSON),
    ]


def _write_legacy_with_dtd(output: Path) -> None:
    content = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmap-content [
  <!ENTITY xxe SYSTEM "file:///definitely-not-read">
]>
<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" version="2.0">
  <sheet id="sheet-1"><title>Test Cases</title>
    <topic id="topic-project"><title>&xxe;</title></topic>
  </sheet>
</xmap-content>
"""
    _write_zip(output, [(_info("content.xml"), content)])


def _write_zip_bomb(output: Path) -> None:
    payload = b"[" + (b"0," * 400_000) + b"0]"
    _write_zip(
        output,
        [
            (
                _info(
                    "content.json",
                    compress_type=zipfile.ZIP_DEFLATED,
                ),
                payload,
            )
        ],
    )


def _write_truncated(output: Path) -> None:
    target = output.with_suffix(".complete.zip")
    _write_zip(target, _safe_entries())
    data = target.read_bytes()
    target.unlink()
    output.write_bytes(data[:-24])


def build(output: Path, variant: str) -> None:
    if variant == "zip-slip":
        _write_zip(
            output,
            [*_safe_entries(), (_info("../evil.json"), b"{}")],
        )
        return
    if variant == "absolute":
        _write_zip(
            output,
            [*_safe_entries(), (_info("/evil.json"), b"{}")],
        )
        return
    if variant == "windows-absolute":
        _write_zip(
            output,
            [*_safe_entries(), (_info("C:/evil.json"), b"{}")],
        )
        return
    if variant == "backslash-traversal":
        _write_raw_zip(
            output,
            [
                (b"content.json", CONTENT_JSON),
                (b"metadata.json", METADATA_JSON),
                (b"manifest.json", MANIFEST_JSON),
                (rb"..\evil.json", b"{}"),
            ],
        )
        return
    if variant == "case-collision":
        _write_zip(
            output,
            [*_safe_entries(), (_info("CONTENT.JSON"), CONTENT_JSON)],
        )
        return
    if variant == "symlink":
        symlink_attr = (0o120777 << 16)
        _write_zip(
            output,
            [
                *_safe_entries(),
                (
                    _info("linked-content.json", external_attr=symlink_attr),
                    b"content.json",
                ),
            ],
        )
        return
    if variant == "dtd-entity":
        _write_legacy_with_dtd(output)
        return
    if variant == "zip-bomb":
        _write_zip_bomb(output)
        return
    if variant == "nul-member":
        _write_raw_zip(
            output,
            [
                (b"content.json", CONTENT_JSON),
                (b"metadata.json", METADATA_JSON),
                (b"manifest.json", MANIFEST_JSON),
                (b"content.json\x00shadow", b"{}"),
            ],
        )
        return
    if variant == "truncated":
        _write_truncated(output)
        return
    raise SystemExit(f"unknown variant: {variant}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--variant",
        required=True,
        choices=[
            "absolute",
            "backslash-traversal",
            "case-collision",
            "dtd-entity",
            "nul-member",
            "symlink",
            "truncated",
            "windows-absolute",
            "zip-bomb",
            "zip-slip",
        ],
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.output, args.variant)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "variant": args.variant,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
