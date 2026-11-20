from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Mapping


def _git(
    project_root: Path,
    *args: str,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=project_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def git_head(project_root: Path) -> str:
    result = _git(project_root, "rev-parse", "HEAD")
    if result.returncode != 0:
        raise AssertionError(result.stderr.decode(errors="replace"))
    return result.stdout.decode("ascii").strip()


def git_show_bytes(project_root: Path, commit: str, path: str) -> bytes:
    result = _git(project_root, "show", f"{commit}:{path}")
    if result.returncode != 0:
        raise AssertionError(
            f"cannot read committed fixture {commit}:{path}: "
            f"{result.stderr.decode(errors='replace')}"
        )
    return result.stdout


def git_blob_sha1(project_root: Path, commit: str, path: str) -> str:
    result = _git(project_root, "rev-parse", f"{commit}:{path}")
    if result.returncode != 0:
        raise AssertionError(
            f"cannot resolve committed blob {commit}:{path}: "
            f"{result.stderr.decode(errors='replace')}"
        )
    return result.stdout.decode("ascii").strip()


def is_ancestor(project_root: Path, ancestor: str, descendant: str) -> bool:
    result = _git(
        project_root,
        "merge-base",
        "--is-ancestor",
        ancestor,
        descendant,
    )
    return result.returncode == 0


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _content_reference(
    fixture_dir: Path,
    role: str,
) -> dict[str, str]:
    manifest_path = fixture_dir / "execution-evidence-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    provenance = manifest["provenance"]
    prefixes = {
        "source_snapshot_commit": "source_snapshot",
        "se_approval_commit": "se_approval",
        "precedence_commit": "precedence",
    }
    if role not in prefixes:
        raise AssertionError(
            f"role does not support content-addressed provenance: {role}"
        )
    prefix = prefixes[role]
    path_field = "approval_path" if role == "se_approval_commit" else (
        f"{prefix}_path"
    )
    reference = {
        "original": provenance[f"{prefix}_commit"],
        "path": provenance[path_field],
        "source_blob_sha1": provenance[f"{prefix}_git_blob_sha1"],
        "source_sha256": provenance[f"{prefix}_sha256"],
    }
    for field in ("original", "source_blob_sha1"):
        if len(reference[field]) != 40 or any(
            character not in "0123456789abcdef"
            for character in reference[field]
        ):
            raise AssertionError(f"invalid provenance object ID for {role}")
    if len(reference["source_sha256"]) != 64 or any(
        character not in "0123456789abcdef"
        for character in reference["source_sha256"]
    ):
        raise AssertionError(f"invalid provenance content hash for {role}")
    return reference


def _commit_content_matches(
    project_root: Path,
    commit: str,
    reference: Mapping[str, str],
) -> bool:
    object_type = _git(project_root, "cat-file", "-t", commit)
    if object_type.returncode != 0:
        return False
    if object_type.stdout.decode().strip() != "commit":
        return False
    path = reference["path"]
    blob = _git(project_root, "rev-parse", f"{commit}:{path}")
    if blob.returncode != 0:
        return False
    if blob.stdout.decode("ascii").strip() != reference["source_blob_sha1"]:
        return False
    content = _git(project_root, "show", f"{commit}:{path}")
    return content.returncode == 0 and sha256_bytes(content.stdout) == (
        reference["source_sha256"]
    )


def resolve_commit(
    project_root: Path,
    fixture_dir: Path,
    original: str,
    role: str,
    *,
    current_head: str | None = None,
) -> str:
    observed_head = current_head or git_head(project_root)
    reference = _content_reference(fixture_dir, role)
    if original != reference["original"]:
        raise AssertionError(
            f"original commit does not match declared {role} provenance"
        )
    if is_ancestor(project_root, original, observed_head):
        if not _commit_content_matches(project_root, original, reference):
            raise AssertionError(
                f"original commit content differs for {original}:{reference['path']}"
            )
        return original
    history = _git(
        project_root,
        "log",
        "--all",
        "--format=%H",
        "--",
        reference["path"],
    )
    if history.returncode != 0:
        raise AssertionError(
            f"cannot search history for {reference['path']}: "
            f"{history.stderr.decode(errors='replace')}"
        )
    candidates = list(dict.fromkeys(history.stdout.decode("ascii").splitlines()))
    matching = [
        candidate
        for candidate in candidates
        if is_ancestor(project_root, candidate, observed_head)
        and _commit_content_matches(project_root, candidate, reference)
    ]
    if len(matching) != 1:
        raise AssertionError(
            f"expected one content-equivalent ancestor for {original}:"
            f"{reference['path']} role={role}; found={matching!r}"
        )
    return matching[0]


def working_file_bytes(project_root: Path, path: Path) -> bytes:
    resolved = path.resolve()
    if not resolved.is_file():
        raise AssertionError(f"file to hash is missing: {resolved}")
    try:
        relative = resolved.relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return resolved.read_bytes()
    object_type = _git(project_root, "cat-file", "-e", f"HEAD:{relative}")
    if object_type.returncode != 0:
        return resolved.read_bytes()
    diff = _git(project_root, "diff", "--quiet", "HEAD", "--", relative)
    if diff.returncode == 0:
        return git_show_bytes(project_root, "HEAD", relative)
    if diff.returncode == 1:
        return resolved.read_bytes()
    raise AssertionError(
        f"cannot inspect working tree state for {relative}: "
        f"{diff.stderr.decode(errors='replace')}"
    )


def sha256_working_file(project_root: Path, path: Path) -> str:
    return sha256_bytes(working_file_bytes(project_root, path))
