from __future__ import annotations

import hashlib
import importlib
import inspect
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping

import pytest


pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_PATH = (
    ROOT / "autotest_workflow" / "adapters" / "hypium_evidence.py"
)
EVIDENCE_MODULE = "autotest_workflow.adapters.hypium_evidence"
REFERENCE_ROOT = ROOT / "tests" / "fixtures" / "hypium" / "reference"
REFERENCE_EVIDENCE_ROOT = (
    ROOT / "tests" / "fixtures" / "hypium" / "reference-evidence"
)

RUN_ID = "RUN-C13-EVIDENCE"
PRODUCT_NAME = "controlled_standard_product"
BUILD_TARGET = "ActsUiTest"
DEVICE_ID = "OH-STANDARD-****-C13"
CASE_NODE = "uitestUiWindowTest#testApi9_UiWindow_getBundleName"
BUNDLE_NAME = "com.uitest.acts"
MODULE_NAME = "entry_test"
UI_BUNDLE = "com.uitestScene.acts"
RUN_STARTED_AT = "2026-11-24T10:00:00Z"
RUN_FINISHED_AT = "2026-11-24T10:00:10Z"
CAPTURED_AT = "2026-11-24T10:00:08Z"

STAGED_SOURCE_REL = "source-root"
BUILD_LOG_REL = "logs/build.log"
BUILD_MANIFEST_REL = "artifacts/build-manifest.json"
HAP_MANIFEST_REL = "artifacts/hap-manifest.json"
BUILD_RECEIPT_REL = "artifacts/build-execution.json"
STAGE_MANIFEST_REL = "artifacts/stage-manifest.json"
REPORT_ROOT_REL = f"reports/{RUN_ID}"
TASK_LOG_REL = f"{REPORT_ROOT_REL}/log/task_log.log"
LEGACY_TASK_LOG_REL = "logs/xdevice.task.log"
DUMP_LAYOUT_REL = "captures/dumpLayout.raw.json"
CAPTURE_MANIFEST_REL = "captures/dumpLayout.capture.json"
HAP_NAMES = (
    "ActsUiTest.hap",
    "ActsUiTestScene.hap",
    "ActsUiTestEntry.hap",
)
REQUIRED_SOURCE_PATHS = (
    ".gn",
    "build.sh",
    "build/hb/main.py",
    "build/scripts/tools_checker.py",
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_tree_digest(
    root: Path,
    *,
    exclude_top_level_out: bool = False,
) -> tuple[str, int]:
    resolved_root = root.resolve()
    records: list[tuple[str, Path]] = []
    for current, directory_names, file_names in os.walk(
        resolved_root,
        topdown=True,
        followlinks=False,
    ):
        current_path = Path(current)
        directory_names[:] = sorted(
            name
            for name in directory_names
            if name != ".git"
            and not (
                exclude_top_level_out
                and current_path == resolved_root
                and name == "out"
            )
        )
        for name in sorted(file_names):
            if name == ".git":
                continue
            path = current_path / name
            if path.is_file() and not path.is_symlink():
                records.append(
                    (path.relative_to(resolved_root).as_posix(), path)
                )
    digest = hashlib.sha256()
    for relative_path, path in sorted(records, key=lambda item: item[0]):
        digest.update(relative_path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(path.stat().st_size).encode("ascii"))
        digest.update(b"\0")
        digest.update(_sha256_file(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest(), len(records)


def _write(path: Path, content: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8", newline="\n")
    else:
        path.write_bytes(content)
    return path


def _json(path: Path, value: Mapping[str, Any]) -> Path:
    return _write(
        path,
        json.dumps(
            value,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )


def _require_evidence_production() -> None:
    if not EVIDENCE_PATH.is_file():
        pytest.fail(
            "production-missing: "
            "autotest_workflow/adapters/hypium_evidence.py does not exist",
            pytrace=False,
        )


def _load_evidence_module() -> Any:
    _require_evidence_production()
    return importlib.import_module(EVIDENCE_MODULE)


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    _require_evidence_production()
    environment = os.environ.copy()
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        str(ROOT)
        if not existing
        else str(ROOT) + os.pathsep + existing
    )
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            EVIDENCE_MODULE,
            *arguments,
        ],
        cwd=ROOT,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )


def _assert_success(
    completed: subprocess.CompletedProcess[str],
) -> None:
    assert completed.returncode == 0, (
        completed.stdout,
        completed.stderr,
    )


def _assert_failure(
    completed: subprocess.CompletedProcess[str],
    *tokens: str,
) -> None:
    assert completed.returncode != 0, completed.stdout
    text = (completed.stdout + "\n" + completed.stderr).casefold()
    assert "invalid choice:" not in text, text
    assert any(token.casefold() in text for token in tokens), text


def _source_root(tmp_path: Path) -> Path:
    root = tmp_path / "openharmony-source"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REFERENCE_ROOT / "build.sh", root / "build.sh")
    for relative_path, content in {
        ".gn": "# C13 controlled OpenHarmony structure fixture\n",
        "build/hb/main.py": "# C13 controlled hb entry marker\n",
        "build/scripts/tools_checker.py": (
            "# C13 controlled tools_checker marker\n"
        ),
    }.items():
        _write(root / relative_path, content)
    _write(root / "vendor" / "c13" / "marker.txt", "source-marker\n")
    assert not (root / "prebuilts").exists()
    return root


def _run_root(tmp_path: Path) -> Path:
    root = tmp_path / "run"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _stage(
    tmp_path: Path,
) -> tuple[Path, Path]:
    source = _source_root(tmp_path)
    run_root = _run_root(tmp_path)
    completed = _run_stage(source, run_root)
    _assert_success(completed)
    staged = run_root / STAGED_SOURCE_REL
    assert staged.is_dir()
    return run_root, staged


def _run_stage(
    source: Path,
    run_root: Path,
) -> subprocess.CompletedProcess[str]:
    expected_digest, _ = _canonical_tree_digest(source)
    return _run_cli(
        "stage",
        "--source-root",
        str(source.resolve()),
        "--run-root",
        str(run_root.resolve()),
        "--expected-tree-sha256",
        expected_digest,
    )


def _write_haps(
    staged: Path,
    *,
    hap_names: tuple[str, ...] = HAP_NAMES,
) -> list[Path]:
    output = staged / "out" / PRODUCT_NAME / "packages" / "phone"
    return [
        _write(
            output / name,
            f"controlled-post-build:{name}\n".encode("utf-8"),
        )
        for name in hap_names
    ]


def _directory_link(
    link: Path,
    target: Path,
    *,
    kind: str,
    preserve_existing: bool = False,
) -> None:
    assert kind in {"symlink", "junction"}
    link.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    if link.exists():
        assert link.is_dir()
        contents = list(link.iterdir())
        if contents:
            assert preserve_existing
            shutil.copytree(link, target, dirs_exist_ok=True)
            shutil.rmtree(link)
        else:
            link.rmdir()
    if kind == "junction" and os.name == "nt":
        completed = subprocess.run(
            [
                "cmd.exe",
                "/d",
                "/c",
                "mklink",
                "/J",
                str(link.resolve()),
                str(target.resolve()),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert completed.returncode == 0, (
            completed.stdout,
            completed.stderr,
        )
        assert link.is_dir()
    else:
        link.symlink_to(target, target_is_directory=True)


def _process_is_running(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(
            process_query_limited_information,
            False,
            pid,
        )
        if not handle:
            return False
        try:
            exit_code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(
                handle,
                ctypes.byref(exit_code),
            ):
                return True
            return exit_code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _force_kill_pid(pid: int) -> None:
    if not _process_is_running(pid):
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/PID", str(pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=5,
        )
    else:
        os.kill(pid, 9)


def _controlled_build_process(
    run_root: Path,
    *,
    hap_names: tuple[str, ...] = HAP_NAMES,
    exit_code: int = 0,
    mutate_build_script: bool = False,
    sleep_seconds: float = 0,
    post_build_mutation: str | None = None,
) -> Path:
    lines = [
        "import pathlib",
        "import sys",
        "import time",
        "",
        "cwd = pathlib.Path.cwd()",
        f"run_root = pathlib.Path({str(run_root.resolve())!r})",
        '(run_root / "build-argv.txt").write_text(',
        '    "\\n".join(sys.argv[1:]) + "\\n", encoding="utf-8"',
        ")",
        'print("controlled-build-stdout", flush=True)',
        'print("controlled-build-stderr", file=sys.stderr, flush=True)',
    ]
    if sleep_seconds:
        lines.append(f"time.sleep({sleep_seconds!r})")
    if hap_names:
        lines.extend(
            [
                f'output = cwd / "out" / {PRODUCT_NAME!r} / '
                '"packages" / "phone"',
                "output.mkdir(parents=True, exist_ok=True)",
            ]
        )
        for index, name in enumerate(hap_names, start=1):
            payload = f"controlled-build:{name}:{index}\n".encode()
            lines.append(
                f"(output / {name!r}).write_bytes({payload!r})"
            )
    lines.append(
        '(run_root / "build-ran.txt").write_text('
        '"controlled-child-process\\n", encoding="utf-8")'
    )
    if mutate_build_script:
        lines.append(
            'with (cwd / "build.sh").open("ab") as handle: '
            'handle.write(b"\\n# changed-by-child\\n")'
        )
    if post_build_mutation == "changed":
        lines.extend(
            [
                'source_marker = cwd / "vendor" / "c13" / "marker.txt"',
                'source_marker.write_text("changed-by-child\\n", '
                'encoding="utf-8")',
            ]
        )
    elif post_build_mutation == "added":
        lines.extend(
            [
                'source_addition = cwd / "vendor" / "c13" / '
                '"added-by-child.txt"',
                'source_addition.write_text("added-by-child\\n", '
                'encoding="utf-8")',
            ]
        )
    elif post_build_mutation == "deleted":
        lines.append(
            '(cwd / "vendor" / "c13" / "marker.txt").unlink()'
        )
    elif post_build_mutation == "nested-out-added":
        lines.extend(
            [
                'nested_out = cwd / "vendor" / "out" / '
                '"added-by-child.txt"',
                'nested_out.parent.mkdir(parents=True, exist_ok=True)',
                'nested_out.write_text("nested-out\\n", encoding="utf-8")',
            ]
        )
    lines.extend([f"raise SystemExit({exit_code})", ""])
    return _write(
        run_root.parent / "controlled-build-process.py",
        "\n".join(lines),
    )


def _build(
    run_root: Path,
    *,
    hap_names: tuple[str, ...] = HAP_NAMES,
    exit_code: int = 0,
    mutate_build_script: bool = False,
    sleep_seconds: float = 0,
    timeout_seconds: float | int = 3600,
    post_build_mutation: str | None = None,
) -> subprocess.CompletedProcess[str]:
    _require_evidence_production()
    module = importlib.import_module(EVIDENCE_MODULE)
    harness = _controlled_build_process(
        run_root,
        hap_names=hap_names,
        exit_code=exit_code,
        mutate_build_script=mutate_build_script,
        sleep_seconds=sleep_seconds,
        post_build_mutation=post_build_mutation,
    )

    def controlled_process_argv(
        logical_argv: list[str],
    ) -> list[str]:
        return [sys.executable, str(harness.resolve()), *logical_argv]

    command = [
        "build",
        "--run-root",
        str(run_root.resolve()),
        "--run-id",
        RUN_ID,
        "--product-name",
        PRODUCT_NAME,
    ]
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(
            module,
            "_process_build_argv",
            controlled_process_argv,
        )
        try:
            parameters = inspect.signature(
                module.execute_build
            ).parameters
            timeout_arguments = (
                {"timeout_seconds": timeout_seconds}
                if "timeout_seconds" in parameters
                else {}
            )
            return_code, value = module.execute_build(
                str(run_root.resolve()),
                RUN_ID,
                PRODUCT_NAME,
                BUILD_TARGET,
                **timeout_arguments,
            )
        except (module.EvidenceError, OSError, ValueError) as exc:
            return subprocess.CompletedProcess(
                command,
                2,
                "",
                str(exc),
            )
        stdout = (
            json.dumps(value, ensure_ascii=True, sort_keys=True)
            if value is not None
            else ""
        )
        stderr = (
            f"staged build exited with code {return_code}"
            if return_code != 0
            else ""
        )
        return subprocess.CompletedProcess(
            command,
            return_code,
            stdout,
            stderr,
        )


def _completed_build(
    tmp_path: Path,
    *,
    hap_names: tuple[str, ...] = HAP_NAMES,
) -> tuple[Path, Path, list[Path], subprocess.CompletedProcess[str]]:
    run_root, staged = _stage(tmp_path)
    completed = _build(
        run_root,
        hap_names=hap_names,
    )
    haps = [
        staged / "out" / PRODUCT_NAME / "packages" / "phone" / name
        for name in hap_names
    ]
    return run_root, staged, haps, completed


def _dump_layout_payload(
    bundle_name: str = UI_BUNDLE,
) -> dict[str, Any]:
    return {
        "attributes": {
            "windowId": "12",
            "bundleName": bundle_name,
            "componentType": "Root",
            "accessibilityId": "1",
            "content": "Window",
            "rectInScreen": "0,0,100,100",
        },
        "children": [
            {
                "attributes": {
                    "windowId": "12",
                    "bundleName": bundle_name,
                    "componentType": "List",
                    "accessibilityId": "2",
                    "content": "List",
                    "rectInScreen": "0,0,100,100",
                },
                "children": [],
            },
            {
                "attributes": {
                    "windowId": "13",
                    "bundleName": BUNDLE_NAME,
                    "componentType": "Window",
                    "accessibilityId": "3",
                    "content": "Runner",
                    "rectInScreen": "0,0,50,50",
                },
                "children": [],
            },
        ],
    }


def _write_task_log(
    run_root: Path,
    *,
    marker: bool = True,
    raw: Mapping[str, Any] | None = None,
    timestamp: str = "2026-11-24 10:00:08.000",
) -> Path:
    payload = dict(raw or _dump_layout_payload())
    lines = [
        "[xdevice] selected ActsUiTest\n",
        (
            f"[{timestamp}] [ShellKit] "
            + ("uitest dumpLayout\n" if marker else "uitest other\n")
        ),
        (
            f"[{timestamp}] "
            + json.dumps(
                payload,
                ensure_ascii=True,
                separators=(",", ":"),
            )
            + "\n"
        ),
    ]
    return _write(run_root / TASK_LOG_REL, "".join(lines))


def _write_run_xml(
    run_root: Path,
    *,
    starttime: str,
    endtime: str,
) -> Path:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<testsuites tests="1" failures="0" errors="0" '
        f'disabled="0" starttime="{starttime}" '
        f'endtime="{endtime}">'
        '<testsuite name="entry_test" tests="1" failures="0" '
        'errors="0" disabled="0" timestamp="'
        f'{starttime}">'
        '<testcase classname="uitestUiWindowTest" '
        'name="testApi9_UiWindow_getBundleName" status="run" '
        f'result="completed" timestamp="{starttime}"/>'
        "</testsuite></testsuites>\n"
    )
    return _write(run_root / f"reports/{RUN_ID}/result/{MODULE_NAME}.xml", xml)


def _write_unknown_encoding_run_xml(
    run_root: Path,
    *,
    starttime: str = "2026-11-24 10:00:01",
    endtime: str = "2026-11-24 10:00:09",
) -> Path:
    path = _write_run_xml(
        run_root,
        starttime=starttime,
        endtime=endtime,
    )
    content = path.read_text(encoding="utf-8").replace(
        'encoding="UTF-8"',
        'encoding="does-not-exist"',
        1,
    )
    assert 'encoding="does-not-exist"' in content
    return _write(path, content)


def _capture(
    run_root: Path,
    *,
    started_at: str | None = RUN_STARTED_AT,
    finished_at: str | None = RUN_FINISHED_AT,
    naive_timestamp_offset: str | None = "Z",
) -> subprocess.CompletedProcess[str]:
    arguments = [
        "capture",
        "--run-root",
        str(run_root.resolve()),
        "--run-id",
        RUN_ID,
        "--device-id-masked",
        DEVICE_ID,
        "--case-node",
        CASE_NODE,
        "--bundle-name",
        UI_BUNDLE,
        "--module-name",
        MODULE_NAME,
    ]
    if started_at is not None or finished_at is not None:
        assert started_at is not None and finished_at is not None
        arguments.extend(
            [
                "--started-at",
                started_at,
                "--finished-at",
                finished_at,
            ]
        )
    if naive_timestamp_offset is not None:
        arguments.extend(
            ["--naive-timestamp-offset", naive_timestamp_offset]
        )
    return _run_cli(*arguments)


def test_evidence_cli_exposes_only_the_four_controlled_commands() -> None:
    completed = _run_cli("--help")
    _assert_success(completed)
    text = completed.stdout.casefold()
    for command in ("stage", "build", "build-manifest", "capture"):
        assert command in text
    for forbidden in ("hdc", "device-run", "screenshot"):
        assert forbidden not in text


def test_build_cli_defaults_and_explicit_values_to_approved_plan_timeout() -> None:
    completed = _run_cli("build", "--help")
    _assert_success(completed)
    assert "--timeout-seconds" in completed.stdout
    module = importlib.import_module(EVIDENCE_MODULE)
    parser = module._build_parser()
    common = [
        "build",
        "--run-root",
        str(ROOT),
        "--run-id",
        RUN_ID,
        "--product-name",
        PRODUCT_NAME,
    ]
    assert parser.parse_args(common).timeout_seconds == 3600
    assert parser.parse_args(
        [*common, "--timeout-seconds", "3600"]
    ).timeout_seconds == 3600


def test_stage_copies_a_real_structured_root_without_prebuilts(
    tmp_path: Path,
) -> None:
    run_root, staged = _stage(tmp_path)
    source = tmp_path / "openharmony-source"
    for relative_path in REQUIRED_SOURCE_PATHS:
        assert (staged / relative_path).is_file(), relative_path
    assert not (staged / "prebuilts").exists()
    assert (staged / "vendor/c13/marker.txt").read_text(
        encoding="utf-8"
    ) == "source-marker\n"
    assert not (staged / ".git").exists()
    assert (source / "vendor/c13/marker.txt").read_text(
        encoding="utf-8"
    ) == "source-marker\n"
    assert not (source / "artifacts").exists()
    assert not (source / "logs").exists()
    assert (run_root / STAGED_SOURCE_REL).resolve().is_relative_to(
        run_root.resolve()
    )
    assert _sha256_file(staged / "build.sh") == _sha256_file(
        REFERENCE_ROOT / "build.sh"
    )


@pytest.mark.parametrize("git_marker", ["directory", "file"])
def test_stage_requires_an_independently_approved_tree_digest(
    tmp_path: Path,
    git_marker: str,
) -> None:
    source = _source_root(tmp_path)
    if git_marker == "directory":
        _write(
            source / ".git" / "ignored-object",
            "must-not-affect-digest\n",
        )
    else:
        _write(
            source / ".git",
            "gitdir: ../worktrees/c13\n",
        )
    run_root = _run_root(tmp_path)
    expected_digest, expected_file_count = _canonical_tree_digest(source)
    completed = _run_cli(
        "stage",
        "--source-root",
        str(source.resolve()),
        "--run-root",
        str(run_root.resolve()),
        "--expected-tree-sha256",
        expected_digest,
    )
    _assert_success(completed)
    manifest = json.loads(
        (run_root / "artifacts/stage-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest.get("source_root") == str(source.resolve())
    assert manifest.get("source_tree_sha256") == expected_digest
    assert manifest.get("file_count") == expected_file_count
    assert not (run_root / STAGED_SOURCE_REL / ".git").exists()
    assert (
        _canonical_tree_digest(run_root / STAGED_SOURCE_REL)
        == (expected_digest, expected_file_count)
    )


def test_stage_rejects_a_missing_expected_tree_digest(
    tmp_path: Path,
) -> None:
    source = _source_root(tmp_path)
    run_root = _run_root(tmp_path)
    completed = _run_cli(
        "stage",
        "--source-root",
        str(source.resolve()),
        "--run-root",
        str(run_root.resolve()),
    )
    _assert_failure(completed, "expected-tree-sha256", "required")
    assert not (run_root / STAGED_SOURCE_REL).exists()


def test_stage_rejects_an_approved_source_with_top_level_out(
    tmp_path: Path,
) -> None:
    source = _source_root(tmp_path)
    _write(
        source / "out" / PRODUCT_NAME / "stale.hap",
        b"stale-build-output",
    )
    run_root = _run_root(tmp_path)
    completed = _run_stage(source, run_root)
    _assert_failure(
        completed,
        "output",
        "out",
        "source root",
        "pre-existing",
    )
    assert not (run_root / STAGED_SOURCE_REL).exists()
    assert not (run_root / STAGE_MANIFEST_REL).exists()


def test_stage_rejects_a_tree_that_differs_from_the_approved_digest(
    tmp_path: Path,
) -> None:
    source = _source_root(tmp_path)
    expected_digest, _ = _canonical_tree_digest(source)
    _write(source / "vendor/c13/marker.txt", "tampered-source\n")
    run_root = _run_root(tmp_path)
    completed = _run_cli(
        "stage",
        "--source-root",
        str(source.resolve()),
        "--run-root",
        str(run_root.resolve()),
        "--expected-tree-sha256",
        expected_digest,
    )
    assert "unrecognized arguments" not in (
        completed.stdout + "\n" + completed.stderr
    ).casefold()
    _assert_failure(completed, "tree", "digest", "source root")
    assert not (run_root / STAGED_SOURCE_REL).exists()


@pytest.mark.parametrize("mutation", ["tree", "build-script"])
def test_build_rejects_a_staged_source_changed_after_staging(
    tmp_path: Path,
    mutation: str,
) -> None:
    run_root, staged = _stage(tmp_path)
    if mutation == "tree":
        target = staged / "vendor/c13/marker.txt"
        target.write_text("tampered-staged-tree\n", encoding="utf-8")
        expected = ("staged", "tree", "digest")
    else:
        target = staged / "build.sh"
        target.write_bytes(target.read_bytes() + b"\n# tampered\n")
        expected = ("staged", "build.sh", "digest", "script")
    completed = _build(run_root)
    _assert_failure(completed, *expected)
    assert not (staged / "build-ran.txt").exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()
    assert not (run_root / BUILD_RECEIPT_REL).exists()
    assert not (run_root / BUILD_MANIFEST_REL).exists()


def test_build_rechecks_the_script_before_writing_manifests(
    tmp_path: Path,
) -> None:
    run_root, staged = _stage(tmp_path)
    completed = _build(
        run_root,
        mutate_build_script=True,
    )
    _assert_failure(
        completed,
        "build.sh",
        "script",
        "digest",
        "changed",
    )
    assert (run_root / "build-ran.txt").is_file()
    assert not (staged / "build-ran.txt").exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()
    assert not (run_root / BUILD_RECEIPT_REL).exists()
    assert not (run_root / BUILD_MANIFEST_REL).exists()


@pytest.mark.parametrize(
    "mutation",
    ["changed", "added", "deleted", "nested-out-added"],
)
def test_build_rejects_post_process_source_changes_before_projection(
    tmp_path: Path,
    mutation: str,
) -> None:
    run_root, staged = _stage(tmp_path)
    completed = _build(
        run_root,
        post_build_mutation=mutation,
    )
    assert completed.returncode != 0, (
        completed.stdout,
        completed.stderr,
    )
    assert (run_root / "build-ran.txt").is_file()
    assert (run_root / BUILD_LOG_REL).is_file()
    assert not (run_root / HAP_MANIFEST_REL).exists()
    assert not (run_root / BUILD_RECEIPT_REL).exists()
    assert not (run_root / BUILD_MANIFEST_REL).exists()
    assert not (staged / "build-ran.txt").exists()


@pytest.mark.parametrize("prepopulate", [False, True])
def test_build_refuses_a_preexisting_output_root(
    tmp_path: Path,
    prepopulate: bool,
) -> None:
    run_root, staged = _stage(tmp_path)
    output_root = (
        staged / "out" / PRODUCT_NAME / "packages" / "phone"
    )
    output_root.mkdir(parents=True)
    if prepopulate:
        for name in HAP_NAMES:
            _write(output_root / name, f"old:{name}\n")
    completed = _build(run_root, hap_names=())
    _assert_failure(
        completed,
        "output",
        "root",
        "exist",
        "prepopulated",
        "tree",
        "digest",
    )
    assert not (staged / "build-ran.txt").exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()
    assert not (run_root / BUILD_RECEIPT_REL).exists()
    assert not (run_root / BUILD_MANIFEST_REL).exists()


@pytest.mark.parametrize("relative_path", REQUIRED_SOURCE_PATHS)
def test_stage_rejects_a_root_missing_required_structure(
    tmp_path: Path,
    relative_path: str,
) -> None:
    source = _source_root(tmp_path)
    (source / relative_path).unlink()
    run_root = _run_root(tmp_path)
    completed = _run_stage(source, run_root)
    _assert_failure(completed, "source root", relative_path)
    assert not (run_root / STAGED_SOURCE_REL).exists()


def test_stage_rejects_a_self_made_build_script(
    tmp_path: Path,
) -> None:
    source = _source_root(tmp_path)
    _write(
        source / "build.sh",
        "#!/bin/sh\n"
        "SOURCE_ROOT_DIR=.\n"
        "python build/hb/main.py \"$@\"\n",
    )
    run_root = _run_root(tmp_path)
    completed = _run_stage(source, run_root)
    _assert_failure(completed, "build.sh", "source root")
    assert not (run_root / STAGED_SOURCE_REL).exists()


def test_stage_rejects_the_bounded_sample_as_a_build_root(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    completed = _run_stage(REFERENCE_ROOT, run_root)
    _assert_failure(completed, "source root", ".gn")
    assert not (run_root / STAGED_SOURCE_REL).exists()


def test_stage_rejects_a_symlink_that_escapes_the_source_root(
    tmp_path: Path,
) -> None:
    source = _source_root(tmp_path)
    outside = _write(tmp_path / "outside.txt", "outside\n")
    (source / "vendor" / "outside-link.txt").symlink_to(outside)
    run_root = _run_root(tmp_path)
    completed = _run_stage(source, run_root)
    _assert_failure(completed, "symlink", "outside", "source root")
    assert not (run_root / STAGED_SOURCE_REL).exists()


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_stage_rejects_a_linked_final_output_directory(
    tmp_path: Path,
    kind: str,
) -> None:
    source = _source_root(tmp_path)
    run_root = _run_root(tmp_path)
    outside = tmp_path / "outside-stage"
    _directory_link(
        run_root / STAGED_SOURCE_REL,
        outside,
        kind=kind,
    )
    completed = _run_stage(source, run_root)
    _assert_failure(
        completed,
        "symlink",
        "junction",
        "outside",
        "run root",
        "source-root",
    )
    assert list(outside.iterdir()) == []
    assert not (run_root / STAGED_SOURCE_REL / "build.sh").is_file()


def test_evidence_link_guard_rejects_windows_reparse_without_path_is_junction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert os.name == "nt"
    module = _load_evidence_module()
    link = tmp_path / "evidence-junction"
    target = tmp_path / "evidence-junction-target"
    _directory_link(link, target, kind="junction")
    attributes = os.lstat(link).st_file_attributes
    assert attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert not link.is_symlink()
    monkeypatch.delattr(Path, "is_junction", raising=False)

    assert module._is_link_like(link) is True


def test_evidence_link_guard_fails_closed_when_lstat_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert os.name == "nt"
    module = _load_evidence_module()
    link = tmp_path / "evidence-lstat-junction"
    target = tmp_path / "evidence-lstat-target"
    _directory_link(link, target, kind="junction")
    expected = os.path.normcase(os.fspath(link))
    real_lstat = os.lstat

    def failing_lstat(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        *args: Any,
        **kwargs: Any,
    ) -> os.stat_result:
        if os.path.normcase(os.fspath(path)) == expected:
            raise OSError("controlled lstat failure")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.delattr(Path, "is_junction", raising=False)
    monkeypatch.setattr(os, "lstat", failing_lstat)
    assert module._is_link_like(link) is True


def test_build_executes_the_staged_script_and_hashes_exactly_three_haps(
    tmp_path: Path,
) -> None:
    run_root, staged, haps, completed = _completed_build(tmp_path)
    _assert_success(completed)
    manifest_path = run_root / BUILD_MANIFEST_REL
    hap_manifest_path = run_root / HAP_MANIFEST_REL
    receipt_path = run_root / BUILD_RECEIPT_REL
    stage_manifest_path = run_root / STAGE_MANIFEST_REL
    assert manifest_path.is_file()
    assert hap_manifest_path.is_file()
    assert receipt_path.is_file()
    assert stage_manifest_path.is_file()
    build_log = run_root / BUILD_LOG_REL
    assert build_log.is_file()
    build_log_text = build_log.read_text(encoding="utf-8")
    assert "controlled-build-stdout" in build_log_text
    assert "controlled-build-stderr" in build_log_text
    assert (run_root / "build-ran.txt").is_file()
    assert not (staged / "build-ran.txt").exists()
    assert (run_root / "build-argv.txt").read_text(
        encoding="utf-8"
    ).splitlines() == [
        "./build.sh",
        "--product-name",
        PRODUCT_NAME,
        "--build-target",
        BUILD_TARGET,
    ]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    hap_manifest = json.loads(
        hap_manifest_path.read_text(encoding="utf-8")
    )
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    stage_manifest = json.loads(
        stage_manifest_path.read_text(encoding="utf-8")
    )
    source = tmp_path / "openharmony-source"
    source_tree_sha256, source_file_count = _canonical_tree_digest(source)
    staged_tree_sha256, staged_file_count = _canonical_tree_digest(
        staged,
        exclude_top_level_out=True,
    )
    assert stage_manifest.get("source_tree_sha256") == source_tree_sha256
    assert stage_manifest.get("file_count") == source_file_count
    assert (
        staged_tree_sha256,
        staged_file_count,
    ) == (source_tree_sha256, source_file_count)
    assert stage_manifest.get("build_script_sha256") == _sha256_file(
        REFERENCE_ROOT / "build.sh"
    )
    assert _sha256_file(staged / "build.sh") == _sha256_file(
        REFERENCE_ROOT / "build.sh"
    )
    assert manifest["schema_version"] == "1.0"
    assert manifest["manifest_kind"] == "openharmony_hap_build"
    assert manifest["run_id"] == RUN_ID
    assert manifest["product_name"] == PRODUCT_NAME
    assert manifest["build_target"] == BUILD_TARGET
    assert manifest["build_argv"] == [
        "./build.sh",
        "--product-name",
        PRODUCT_NAME,
        "--build-target",
        BUILD_TARGET,
    ]
    assert manifest["build_cwd"] == str(staged.resolve())
    assert manifest["staged_source_root"] == STAGED_SOURCE_REL
    assert manifest["source_root"]
    output_root = Path(manifest["output_root"]).resolve(strict=True)
    assert output_root.is_relative_to(run_root.resolve())
    assert output_root == (
        staged / "out" / PRODUCT_NAME / "packages" / "phone"
    ).resolve(strict=True)
    assert output_root == haps[0].parent.resolve()
    assert manifest["build_log_path"] == BUILD_LOG_REL
    assert manifest["build_log_sha256"] == _sha256_file(
        build_log
    )
    assert manifest.get("stage_manifest_path") == STAGE_MANIFEST_REL
    assert manifest.get("stage_manifest_sha256") == _sha256_file(
        stage_manifest_path
    )
    assert manifest.get("build_receipt_path") == BUILD_RECEIPT_REL
    assert manifest.get("build_receipt_sha256") == _sha256_file(
        receipt_path
    )
    assert manifest.get("source_tree_sha256") == source_tree_sha256
    assert manifest["hap_manifest_path"] == HAP_MANIFEST_REL
    assert manifest["hap_manifest_sha256"] == _sha256_file(
        hap_manifest_path
    )
    assert manifest["completed"] is True
    assert manifest["exit_code"] == 0
    assert receipt["schema_version"] == "1.0"
    assert receipt["receipt_kind"] == "c13_build_execution"
    assert receipt["run_id"] == RUN_ID
    assert receipt["product_name"] == PRODUCT_NAME
    assert receipt["build_target"] == BUILD_TARGET
    assert receipt["build_argv"] == [
        "./build.sh",
        "--product-name",
        PRODUCT_NAME,
        "--build-target",
        BUILD_TARGET,
    ]
    assert receipt["build_cwd"] == str(staged.resolve())
    assert receipt["source_root"] == str(source.resolve())
    assert receipt["staged_source_root"] == STAGED_SOURCE_REL
    assert receipt.get("stage_manifest_path") == STAGE_MANIFEST_REL
    assert receipt.get("stage_manifest_sha256") == _sha256_file(
        stage_manifest_path
    )
    assert receipt.get("source_tree_sha256") == source_tree_sha256
    assert receipt.get("build_script_sha256") == _sha256_file(
        staged / "build.sh"
    )
    assert receipt["build_log_path"] == BUILD_LOG_REL
    assert receipt["build_log_sha256"] == _sha256_file(build_log)
    assert receipt.get("hap_manifest_path") == HAP_MANIFEST_REL
    assert receipt.get("hap_manifest_sha256") == _sha256_file(
        hap_manifest_path
    )
    assert Path(receipt["output_root"]) == output_root
    assert receipt["exit_code"] == 0
    assert receipt["completed"] is True
    assert receipt.get("timed_out") is False
    assert receipt.get("timeout_seconds") == 3600
    assert manifest.get("timeout_seconds") == 3600
    assert "build_manifest_path" not in receipt
    assert "build_receipt_path" not in hap_manifest
    records = manifest["hap_artifacts"]
    assert isinstance(records, list)
    assert [record["name"] for record in records] == list(HAP_NAMES)
    assert hap_manifest["hap_artifacts"] == records
    for record, source_path in zip(records, haps, strict=True):
        assert record["run_id"] == RUN_ID
        assert record["sha256"] == _sha256_file(source_path)
        assert type(record["size_bytes"]) is int
        assert record["size_bytes"] == source_path.stat().st_size
        relative = Path(record["path"])
        assert not relative.is_absolute()
        assert ".." not in relative.parts
        resolved = (run_root / relative).resolve(strict=True)
        assert resolved.is_relative_to(run_root.resolve())
        assert resolved == source_path.resolve()


def test_build_manifest_projection_cannot_rewrite_after_the_receipt(
    tmp_path: Path,
) -> None:
    run_root, staged, _haps, completed = _completed_build(tmp_path)
    _assert_success(completed)
    hap_manifest_path = run_root / HAP_MANIFEST_REL
    build_manifest_path = run_root / BUILD_MANIFEST_REL
    hap_manifest = json.loads(
        hap_manifest_path.read_text(encoding="utf-8")
    )
    hap_manifest["hap_artifacts"][0]["size_bytes"] = True
    _json(hap_manifest_path, hap_manifest)
    before_hap_manifest = _sha256_file(hap_manifest_path)
    before_build_manifest = _sha256_file(build_manifest_path)
    projected = _run_cli(
        "build-manifest",
        "--run-root",
        str(run_root.resolve()),
        "--run-id",
        RUN_ID,
        "--product-name",
        PRODUCT_NAME,
        "--build-target",
        BUILD_TARGET,
    )
    _assert_failure(
        projected,
        "receipt",
        "hap manifest",
        "stale",
        "projection",
    )
    assert _sha256_file(hap_manifest_path) == before_hap_manifest
    assert _sha256_file(build_manifest_path) == before_build_manifest


@pytest.mark.parametrize("missing_name", HAP_NAMES)
def test_build_rejects_a_missing_post_build_hap_without_manifests(
    tmp_path: Path,
    missing_name: str,
) -> None:
    run_root, staged = _stage(tmp_path)
    completed = _build(
        run_root,
        hap_names=tuple(
            name for name in HAP_NAMES if name != missing_name
        ),
    )
    _assert_failure(completed, "build", "hap", missing_name, "missing")
    assert (run_root / BUILD_LOG_REL).is_file()
    assert not (run_root / BUILD_MANIFEST_REL).exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()


def test_build_manifest_requires_the_real_build_log(
    tmp_path: Path,
) -> None:
    run_root, staged = _stage(tmp_path)
    _write_haps(staged)
    completed = _run_cli(
        "build-manifest",
        "--run-root",
        str(run_root.resolve()),
        "--run-id",
        RUN_ID,
        "--product-name",
        PRODUCT_NAME,
    )
    _assert_failure(completed, "build log", BUILD_LOG_REL)
    assert not (run_root / BUILD_MANIFEST_REL).exists()


def test_build_manifest_rejects_a_hap_symlink_escape(
    tmp_path: Path,
) -> None:
    run_root, staged = _stage(tmp_path)
    output = staged / "out" / PRODUCT_NAME / "packages" / "phone"
    output.mkdir(parents=True, exist_ok=True)
    outside = _write(tmp_path / "outside" / HAP_NAMES[0], b"outside-hap")
    (output / HAP_NAMES[0]).symlink_to(outside)
    completed = _build(run_root)
    _assert_failure(completed, "build", "hap", "outside", "symlink")
    assert not (run_root / BUILD_MANIFEST_REL).exists()


def test_failed_build_records_log_and_preserves_the_real_exit_code(
    tmp_path: Path,
) -> None:
    run_root, staged = _stage(tmp_path)
    completed = _build(
        run_root,
        hap_names=(),
        exit_code=7,
    )
    assert completed.returncode == 7, (
        completed.stdout,
        completed.stderr,
    )
    build_log = run_root / BUILD_LOG_REL
    assert build_log.is_file()
    text = build_log.read_text(encoding="utf-8")
    assert "controlled-build-stdout" in text
    assert "controlled-build-stderr" in text
    assert not (run_root / BUILD_MANIFEST_REL).exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()


def test_build_timeout_writes_failed_incomplete_receipt(
    tmp_path: Path,
) -> None:
    run_root, staged = _stage(tmp_path)
    timeout_seconds = 0.2
    completed = _build(
        run_root,
        hap_names=(),
        sleep_seconds=0.6,
        timeout_seconds=timeout_seconds,
    )
    assert completed.returncode == 124, (
        completed.stdout,
        completed.stderr,
    )
    build_log = run_root / BUILD_LOG_REL
    assert build_log.is_file()
    build_log_text = build_log.read_text(encoding="utf-8").casefold()
    assert "controlled-build-stdout" in build_log_text
    assert "timed out" in build_log_text or "timeout" in build_log_text
    receipt_path = run_root / BUILD_RECEIPT_REL
    assert receipt_path.is_file()
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt.get("exit_code") == 124
    assert receipt.get("completed") is False
    assert receipt.get("timed_out") is True
    assert receipt.get("timeout_seconds") == timeout_seconds
    assert not (run_root / HAP_MANIFEST_REL).exists()
    assert not (run_root / BUILD_MANIFEST_REL).exists()
    assert not (staged / "build-ran.txt").exists()
    assert (run_root / "build-ran.txt").exists() is False


def test_build_timeout_owns_the_full_process_tree_and_stable_log(
    tmp_path: Path,
) -> None:
    _require_evidence_production()
    module = importlib.import_module(EVIDENCE_MODULE)
    run_root, _staged = _stage(tmp_path)
    direct_pid_path = run_root / "tree-direct.pid"
    grandchild_pid_path = run_root / "tree-grandchild.pid"
    late_write_path = run_root / "tree-late-write.txt"
    grandchild = _write(
        tmp_path / "controlled-grandchild.py",
        "import pathlib\n"
        "import sys\n"
        "import time\n"
        "run_root = pathlib.Path(sys.argv[1])\n"
        "time.sleep(0.8)\n"
        "print('controlled-grandchild-late-write', flush=True)\n"
        "(run_root / 'tree-late-write.txt').write_text(\n"
        "    'late-write\\n', encoding='utf-8')\n",
    )
    direct = _write(
        tmp_path / "controlled-direct.py",
        "import os\n"
        "import pathlib\n"
        "import subprocess\n"
        "import sys\n"
        "import time\n"
        "run_root = pathlib.Path(sys.argv[1])\n"
        "grandchild = pathlib.Path(sys.argv[2])\n"
        "(run_root / 'tree-direct.pid').write_text(\n"
        "    str(os.getpid()), encoding='utf-8')\n"
        "child = subprocess.Popen(\n"
        "    [sys.executable, str(grandchild), str(run_root)],\n"
        "    stdout=sys.stdout,\n"
        "    stderr=subprocess.STDOUT,\n"
        "    close_fds=False,\n"
        ")\n"
        "(run_root / 'tree-grandchild.pid').write_text(\n"
        "    str(child.pid), encoding='utf-8')\n"
        "print('controlled-direct-start', flush=True)\n"
        "time.sleep(5)\n",
    )

    def controlled_process_argv(
        logical_argv: list[str],
    ) -> list[str]:
        return [
            sys.executable,
            str(direct.resolve()),
            str(run_root.resolve()),
            str(grandchild.resolve()),
            *logical_argv,
        ]

    direct_pid: int | None = None
    grandchild_pid: int | None = None
    observations: dict[str, Any] = {}
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setattr(
                module,
                "_process_build_argv",
                controlled_process_argv,
            )
            return_code, value = module.execute_build(
                str(run_root.resolve()),
                RUN_ID,
                PRODUCT_NAME,
                BUILD_TARGET,
                timeout_seconds=0.2,
            )
        assert direct_pid_path.is_file(), sorted(
            path.name for path in run_root.iterdir()
        )
        assert grandchild_pid_path.is_file(), sorted(
            path.name for path in run_root.iterdir()
        )
        direct_pid = int(
            direct_pid_path.read_text(encoding="utf-8")
        )
        grandchild_pid = int(
            grandchild_pid_path.read_text(encoding="utf-8")
        )
        build_log = run_root / BUILD_LOG_REL
        observations = {
            "platform": os.name,
            "return_code": return_code,
            "value": value,
            "observation_interval_seconds": 1.0,
            "direct_pid": direct_pid,
            "grandchild_pid": grandchild_pid,
            "direct_alive_at_return": _process_is_running(direct_pid),
            "grandchild_alive_at_return": _process_is_running(
                grandchild_pid
            ),
            "log_sha256_at_return": _sha256_file(build_log),
            "late_write_at_return": late_write_path.exists(),
        }
        time.sleep(1.0)
        observations.update(
            {
                "direct_alive_after_interval": _process_is_running(
                    direct_pid
                ),
                "grandchild_alive_after_interval": _process_is_running(
                    grandchild_pid
                ),
                "log_sha256_after_interval": _sha256_file(build_log),
                "late_write_after_interval": late_write_path.exists(),
            }
        )
        receipt = json.loads(
            (run_root / BUILD_RECEIPT_REL).read_text(encoding="utf-8")
        )
        observations["receipt"] = {
            "exit_code": receipt.get("exit_code"),
            "timed_out": receipt.get("timed_out"),
            "timeout_seconds": receipt.get("timeout_seconds"),
        }
        print(
            "PROCESS_TREE_OBSERVATION="
            + json.dumps(
                observations,
                ensure_ascii=True,
                sort_keys=True,
            )
        )
        assert return_code == 124, observations
        assert value is None, observations
        assert not observations["direct_alive_at_return"], observations
        assert not observations["grandchild_alive_at_return"], observations
        assert not observations["direct_alive_after_interval"], observations
        assert not observations["grandchild_alive_after_interval"], observations
        assert (
            observations["log_sha256_after_interval"]
            == observations["log_sha256_at_return"]
        ), observations
        assert observations["late_write_after_interval"] is False, observations
        assert not (run_root / HAP_MANIFEST_REL).exists(), observations
        assert not (run_root / BUILD_MANIFEST_REL).exists(), observations
    finally:
        for pid in (grandchild_pid, direct_pid):
            if pid is not None:
                _force_kill_pid(pid)


def test_successful_build_waits_for_the_owned_process_tree_before_hashing(
    tmp_path: Path,
) -> None:
    _require_evidence_production()
    module = importlib.import_module(EVIDENCE_MODULE)
    run_root, staged = _stage(tmp_path)
    direct_pid_path = run_root / "normal-direct.pid"
    grandchild_pid_path = run_root / "normal-grandchild.pid"
    late_write_path = run_root / "normal-late-write.txt"
    grandchild = _write(
        tmp_path / "normal-grandchild.py",
        "import pathlib\n"
        "import sys\n"
        "import time\n"
        "run_root = pathlib.Path(sys.argv[1])\n"
        "time.sleep(0.8)\n"
        "print('normal-grandchild-late-write', flush=True)\n"
        "(run_root / 'normal-late-write.txt').write_text(\n"
        "    'late-write\\n', encoding='utf-8')\n",
    )
    direct = _write(
        tmp_path / "normal-direct.py",
        "import os\n"
        "import pathlib\n"
        "import subprocess\n"
        "import sys\n"
        "run_root = pathlib.Path(sys.argv[1])\n"
        "grandchild = pathlib.Path(sys.argv[2])\n"
        "(run_root / 'normal-direct.pid').write_text(\n"
        "    str(os.getpid()), encoding='utf-8')\n"
        "child = subprocess.Popen(\n"
        "    [sys.executable, str(grandchild), str(run_root)],\n"
        "    stdout=sys.stdout,\n"
        "    stderr=subprocess.STDOUT,\n"
        "    close_fds=False,\n"
        ")\n"
        "(run_root / 'normal-grandchild.pid').write_text(\n"
        "    str(child.pid), encoding='utf-8')\n"
        "output = pathlib.Path.cwd() / 'out' / "
        f"{PRODUCT_NAME!r} / 'packages' / 'phone'\n"
        "output.mkdir(parents=True, exist_ok=True)\n"
        f"for name in {HAP_NAMES!r}:\n"
        "    (output / name).write_text(\n"
        "        'normal-completion-hap\\n', encoding='utf-8')\n",
    )

    def controlled_process_argv(
        logical_argv: list[str],
    ) -> list[str]:
        return [
            sys.executable,
            str(direct.resolve()),
            str(run_root.resolve()),
            str(grandchild.resolve()),
            *logical_argv,
        ]

    direct_pid: int | None = None
    grandchild_pid: int | None = None
    observations: dict[str, Any] = {}
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setattr(
                module,
                "_process_build_argv",
                controlled_process_argv,
            )
            return_code, value = module.execute_build(
                str(run_root.resolve()),
                RUN_ID,
                PRODUCT_NAME,
                BUILD_TARGET,
            )
        direct_pid = int(
            direct_pid_path.read_text(encoding="utf-8")
        )
        grandchild_pid = int(
            grandchild_pid_path.read_text(encoding="utf-8")
        )
        build_log = run_root / BUILD_LOG_REL
        observations = {
            "platform": os.name,
            "return_code": return_code,
            "value_is_manifest": isinstance(value, Mapping),
            "observation_interval_seconds": 1.0,
            "direct_pid": direct_pid,
            "grandchild_pid": grandchild_pid,
            "direct_alive_at_return": _process_is_running(direct_pid),
            "grandchild_alive_at_return": _process_is_running(
                grandchild_pid
            ),
            "late_write_at_return": late_write_path.exists(),
            "log_sha256_at_return": _sha256_file(build_log),
        }
        time.sleep(1.0)
        observations.update(
            {
                "direct_alive_after_interval": _process_is_running(
                    direct_pid
                ),
                "grandchild_alive_after_interval": _process_is_running(
                    grandchild_pid
                ),
                "late_write_after_interval": late_write_path.exists(),
                "log_sha256_after_interval": _sha256_file(build_log),
            }
        )
        print(
            "NORMAL_PROCESS_TREE_OBSERVATION="
            + json.dumps(
                observations,
                ensure_ascii=True,
                sort_keys=True,
            )
        )
        assert return_code == 0, observations
        assert observations["value_is_manifest"] is True, observations
        assert not observations["direct_alive_at_return"], observations
        assert not observations["grandchild_alive_at_return"], observations
        assert not observations["direct_alive_after_interval"], observations
        assert not observations["grandchild_alive_after_interval"], observations
        assert (
            observations["log_sha256_after_interval"]
            == observations["log_sha256_at_return"]
        ), observations
        assert (run_root / HAP_MANIFEST_REL).is_file(), observations
        assert (run_root / BUILD_MANIFEST_REL).is_file(), observations
    finally:
        for pid in (grandchild_pid, direct_pid):
            if pid is not None:
                _force_kill_pid(pid)


@pytest.mark.parametrize(
    "stale_manifests",
    [
        (HAP_MANIFEST_REL,),
        (BUILD_MANIFEST_REL,),
        (HAP_MANIFEST_REL, BUILD_MANIFEST_REL),
    ],
    ids=["hap", "build", "both"],
)
def test_build_rejects_reused_success_manifests_before_process_launch(
    tmp_path: Path,
    stale_manifests: tuple[str, ...],
) -> None:
    run_root, _staged = _stage(tmp_path)
    for stale_manifest in stale_manifests:
        _json(run_root / stale_manifest, {"stale": True})
    completed = _build(
        run_root,
        hap_names=(),
        sleep_seconds=0.6,
        timeout_seconds=0.2,
    )
    assert completed.returncode != 0, (
        completed.stdout,
        completed.stderr,
    )
    assert not (run_root / "build-ran.txt").exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()
    assert not (run_root / BUILD_MANIFEST_REL).exists()


def test_build_manifest_cannot_self_attest_a_build_that_never_ran(
    tmp_path: Path,
) -> None:
    run_root, staged = _stage(tmp_path)
    _write(run_root / BUILD_LOG_REL, "fabricated successful build log\n")
    _write_haps(staged)
    completed = _run_cli(
        "build-manifest",
        "--run-root",
        str(run_root.resolve()),
        "--run-id",
        RUN_ID,
        "--product-name",
        PRODUCT_NAME,
    )
    _assert_failure(
        completed,
        "build",
        "execution",
        "receipt",
        "manifest",
        "not found",
    )
    assert not (run_root / BUILD_MANIFEST_REL).exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_build_rejects_a_linked_output_root_before_writing_outside(
    tmp_path: Path,
    kind: str,
) -> None:
    run_root, staged = _stage(tmp_path)
    outside = tmp_path / "outside-output"
    _directory_link(
        staged / "out" / PRODUCT_NAME / "packages" / "phone",
        outside,
        kind=kind,
    )
    completed = _build(run_root)
    _assert_failure(
        completed,
        "build",
        "symlink",
        "junction",
        "outside",
        "run root",
        "output",
    )
    assert list(outside.iterdir()) == []
    assert not (run_root / BUILD_MANIFEST_REL).exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()


def test_build_rejects_a_final_build_log_symlink(
    tmp_path: Path,
) -> None:
    run_root, staged = _stage(tmp_path)
    outside = _write(tmp_path / "outside-build.log", "outside-sentinel\n")
    link = run_root / BUILD_LOG_REL
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside)
    completed = _build(run_root)
    _assert_failure(
        completed,
        "build",
        "symlink",
        "outside",
        "build log",
        "run root",
    )
    assert outside.read_text(encoding="utf-8") == "outside-sentinel\n"
    assert not (run_root / BUILD_MANIFEST_REL).exists()
    assert not (run_root / HAP_MANIFEST_REL).exists()


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_build_rejects_a_linked_manifest_parent(
    tmp_path: Path,
    kind: str,
) -> None:
    run_root, staged = _stage(tmp_path)
    outside = tmp_path / "outside-artifacts"
    _directory_link(
        run_root / "artifacts",
        outside,
        kind=kind,
        preserve_existing=True,
    )
    completed = _build(run_root)
    _assert_failure(
        completed,
        "build",
        "symlink",
        "junction",
        "outside",
        "artifacts",
        "run root",
    )
    assert [path.name for path in outside.iterdir()] == [
        "stage-manifest.json"
    ]


@pytest.mark.parametrize(
    "relative_path",
    [BUILD_RECEIPT_REL, BUILD_MANIFEST_REL, HAP_MANIFEST_REL],
)
def test_build_rejects_a_final_manifest_symlink(
    tmp_path: Path,
    relative_path: str,
) -> None:
    run_root, staged = _stage(tmp_path)
    outside = _write(
        tmp_path / "outside" / Path(relative_path).name,
        "outside-sentinel\n",
    )
    link = run_root / relative_path
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside)
    completed = _build(run_root)
    _assert_failure(
        completed,
        "build",
        "symlink",
        "outside",
        "receipt",
        "manifest",
        "run root",
    )
    assert outside.read_text(encoding="utf-8") == "outside-sentinel\n"
    for sibling in (HAP_MANIFEST_REL, BUILD_MANIFEST_REL):
        assert not (run_root / sibling).exists()
    if relative_path != BUILD_RECEIPT_REL:
        assert not (run_root / BUILD_RECEIPT_REL).exists()


def test_capture_extracts_dump_layout_and_writes_separate_manifest(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    task_log = _write_task_log(run_root)
    completed = _capture(run_root)
    _assert_success(completed)
    raw_path = run_root / DUMP_LAYOUT_REL
    capture_path = run_root / CAPTURE_MANIFEST_REL
    assert raw_path.is_file()
    assert capture_path.is_file()
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    assert raw == _dump_layout_payload()
    assert set(raw) == {"attributes", "children"}
    for metadata in (
        "run_id",
        "device_id_masked",
        "case_node",
        "captured_at",
    ):
        assert metadata not in raw
    capture = json.loads(capture_path.read_text(encoding="utf-8"))
    assert capture["schema_version"] == "1.0"
    assert capture["manifest_kind"] == "uitest_dump_layout_capture"
    assert capture["tool"] == "uitest dumpLayout"
    assert capture["run_id"] == RUN_ID
    assert capture["device_id_masked"] == DEVICE_ID
    assert capture["case_node"] == CASE_NODE
    assert capture["bundle_name"] == BUNDLE_NAME
    assert capture["module_name"] == MODULE_NAME
    assert capture["task_log_path"] == TASK_LOG_REL
    assert capture["task_log_sha256"] == _sha256_file(task_log)
    assert capture["raw_path"] == DUMP_LAYOUT_REL
    assert capture["raw_sha256"] == _sha256_file(raw_path)
    assert capture["captured_at"] == CAPTURED_AT
    assert capture.get("naive_timestamp_offset") == "Z"
    assert capture["query"] == {
        "operation": "findWindow",
        "bundle_name": UI_BUNDLE,
    }
    assert capture["observation"] == {"bundle_name": UI_BUNDLE}
    assert capture["assertion"] == {
        "expected": UI_BUNDLE,
        "actual": UI_BUNDLE,
        "passed": True,
    }


def test_capture_applies_a_non_utc_naive_timestamp_offset(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(
        run_root,
        timestamp="2026-11-24 10:00:08.000",
    )
    _write_run_xml(
        run_root,
        starttime="2026-11-24 10:00:01",
        endtime="2026-11-24 10:00:09",
    )
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
        naive_timestamp_offset="+08:00",
    )
    _assert_success(completed)
    capture = json.loads(
        (run_root / CAPTURE_MANIFEST_REL).read_text(encoding="utf-8")
    )
    assert capture["captured_at"] == "2026-11-24T02:00:08Z"
    assert capture.get("naive_timestamp_offset") == "+08:00"


def test_capture_accepts_t_separated_naive_task_and_xml_timestamps(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(
        run_root,
        timestamp="2026-11-24T10:00:08.000",
    )
    _write_run_xml(
        run_root,
        starttime="2026-11-24T10:00:01",
        endtime="2026-11-24T10:00:09",
    )
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
        naive_timestamp_offset="+08:00",
    )
    _assert_success(completed)
    capture = json.loads(
        (run_root / CAPTURE_MANIFEST_REL).read_text(encoding="utf-8")
    )
    assert capture["captured_at"] == "2026-11-24T02:00:08Z"


@pytest.mark.parametrize(
    (
        "marker_timestamp",
        "started_at",
        "finished_at",
        "naive_timestamp_offset",
    ),
    [
        (
            "2026-11-24T10:00:08.000Z",
            "2026-11-24T10:00:01Z",
            "2026-11-24T10:00:09Z",
            "+08:00",
        ),
        (
            "2026-11-24T18:00:08.000+08:00",
            "2026-11-24T18:00:01+08:00",
            "2026-11-24T18:00:09+08:00",
            "Z",
        ),
    ],
    ids=["aware-z", "aware-non-utc-offset"],
)
def test_capture_binds_the_single_aware_timestamp_on_the_marker_line(
    tmp_path: Path,
    marker_timestamp: str,
    started_at: str,
    finished_at: str,
    naive_timestamp_offset: str,
) -> None:
    run_root = _run_root(tmp_path)
    _write(
        run_root / TASK_LOG_REL,
        f"[{marker_timestamp}] "
        "[ShellKit] uitest dumpLayout "
        + json.dumps(
            _dump_layout_payload(),
            ensure_ascii=True,
            separators=(",", ":"),
        )
        + "\n",
    )
    _write_run_xml(
        run_root,
        starttime=started_at,
        endtime=finished_at,
    )
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
        naive_timestamp_offset=naive_timestamp_offset,
    )
    _assert_success(completed)
    capture = json.loads(
        (run_root / CAPTURE_MANIFEST_REL).read_text(encoding="utf-8")
    )
    assert capture["captured_at"] == "2026-11-24T10:00:08Z"


@pytest.mark.parametrize(
    "mutation",
    ["missing", "multiple", "malformed", "date-only"],
)
def test_capture_requires_one_full_timestamp_on_the_marker_line(
    tmp_path: Path,
    mutation: str,
) -> None:
    run_root = _run_root(tmp_path)
    earlier = "[2026-11-24 10:00:01.000] unrelated earlier timestamp\n"
    if mutation == "missing":
        marker = "[ShellKit] uitest dumpLayout"
    elif mutation == "multiple":
        marker = (
            "[2026-11-24 10:00:01.000] "
            "[2026-11-24T10:00:08.000Z] uitest dumpLayout"
        )
    elif mutation == "malformed":
        marker = (
            "[2026-11-24T10:00:08BAD] uitest dumpLayout"
        )
    else:
        marker = "[2026-11-24] uitest dumpLayout"
    _write(
        run_root / TASK_LOG_REL,
        earlier
        + marker
        + " "
        + json.dumps(
            _dump_layout_payload(),
            ensure_ascii=True,
            separators=(",", ":"),
        )
        + "\n",
    )
    _write_run_xml(
        run_root,
        starttime="2026-11-24 10:00:00",
        endtime="2026-11-24 10:00:09",
    )
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
        naive_timestamp_offset="Z",
    )
    _assert_failure(
        completed,
        "timestamp",
        "marker",
        "captured_at",
    )
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


@pytest.mark.parametrize("offset", [None, "", "UTC", "+8:00", "+24:00"])
def test_capture_rejects_a_missing_or_invalid_naive_timestamp_offset(
    tmp_path: Path,
    offset: str | None,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root)
    _write_run_xml(
        run_root,
        starttime="2026-11-24 10:00:01",
        endtime="2026-11-24 10:00:09",
    )
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
        naive_timestamp_offset=offset,
    )
    assert "unrecognized arguments" not in (
        completed.stdout + "\n" + completed.stderr
    ).casefold()
    _assert_failure(
        completed,
        "naive-timestamp-offset",
        "offset",
        "required",
        "invalid",
    )
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


def test_capture_requires_the_uitest_dump_layout_marker(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root, marker=False)
    completed = _capture(run_root)
    _assert_failure(completed, "dumpLayout", TASK_LOG_REL)
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


def test_capture_rejects_malformed_dump_layout_json(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write(
        run_root / TASK_LOG_REL,
        "[2026-11-24 10:00:08.000] uitest dumpLayout\n"
        "[2026-11-24 10:00:08.100] {\"attributes\":\n",
    )
    completed = _capture(run_root)
    _assert_failure(completed, "json", "dumpLayout", TASK_LOG_REL)
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


def test_xml_run_interval_wraps_defused_parse_error(
    tmp_path: Path,
) -> None:
    assert os.name == "nt"
    module = _load_evidence_module()
    run_root = _run_root(tmp_path)
    _write(
        run_root / f"reports/{RUN_ID}/result/{MODULE_NAME}.xml",
        "<testsuites",
    )
    with pytest.raises(module.EvidenceError, match="malformed"):
        module._xml_run_interval(run_root, RUN_ID, "Z")


def test_capture_malformed_result_xml_exits_two_without_artifacts(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root)
    _write(
        run_root / f"reports/{RUN_ID}/result/{MODULE_NAME}.xml",
        "<testsuites",
    )
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
    )
    combined = (completed.stdout + "\n" + completed.stderr).casefold()
    assert completed.returncode == 2, (
        completed.returncode,
        completed.stdout,
        completed.stderr,
    )
    assert "traceback" not in combined
    assert "run result xml is malformed" in combined
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


def test_xml_run_interval_wraps_unknown_xml_encoding(
    tmp_path: Path,
) -> None:
    assert os.name == "nt"
    module = _load_evidence_module()
    run_root = _run_root(tmp_path)
    _write_unknown_encoding_run_xml(run_root)
    with pytest.raises(module.EvidenceError, match="malformed"):
        module._xml_run_interval(run_root, RUN_ID, "Z")


def test_capture_unknown_xml_encoding_exits_two_without_artifacts(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root)
    _write_unknown_encoding_run_xml(run_root)
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
    )
    combined = (completed.stdout + "\n" + completed.stderr).casefold()
    assert completed.returncode == 2, (
        completed.returncode,
        completed.stdout,
        completed.stderr,
    )
    assert "traceback" not in combined
    assert "run result xml is malformed" in combined
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


def test_capture_does_not_read_the_legacy_task_log_path(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    payload = {
        "attributes": {"bundleName": UI_BUNDLE},
        "children": [],
    }
    _write(
        run_root / LEGACY_TASK_LOG_REL,
        "[2026-11-24 10:00:08.000] uitest dumpLayout\n"
        + json.dumps(payload, separators=(",", ":"))
        + "\n",
    )
    completed = _capture(run_root)
    _assert_failure(completed, TASK_LOG_REL, "not found", "missing")
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


def test_capture_binds_timestamp_inside_the_current_run(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root)
    completed = _capture(
        run_root,
        started_at="2026-11-24T10:00:09Z",
        finished_at=RUN_FINISHED_AT,
    )
    _assert_failure(completed, "timestamp", "run interval", "captured_at")
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


def test_capture_rejects_date_only_run_interval(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(
        run_root,
        timestamp="2026-11-24 00:00:08.000",
    )
    _write_run_xml(
        run_root,
        starttime="2026-11-23",
        endtime="2026-11-25",
    )
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
    )
    _assert_failure(completed, "timestamp", "run interval", "date")
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


@pytest.mark.parametrize("separator", [" ", "T"])
def test_capture_rejects_reversed_run_interval(
    tmp_path: Path,
    separator: str,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root)
    _write_run_xml(
        run_root,
        starttime=f"2026-11-24{separator}10:00:09",
        endtime=f"2026-11-24{separator}10:00:01",
    )
    completed = _capture(
        run_root,
        started_at=None,
        finished_at=None,
    )
    _assert_failure(completed, "interval", "increasing", "timestamp")
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_capture_rejects_a_linked_capture_parent(
    tmp_path: Path,
    kind: str,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root)
    outside = tmp_path / "outside-captures"
    _directory_link(run_root / "captures", outside, kind=kind)
    completed = _capture(run_root)
    _assert_failure(
        completed,
        "symlink",
        "junction",
        "outside",
        "captures",
        "run root",
    )
    assert list(outside.iterdir()) == []


def test_capture_rejects_a_raw_dump_final_symlink(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root)
    outside = _write(
        tmp_path / "outside-dump.json",
        "outside-sentinel\n",
    )
    raw_link = run_root / DUMP_LAYOUT_REL
    raw_link.parent.mkdir(parents=True, exist_ok=True)
    raw_link.symlink_to(outside)
    completed = _capture(run_root)
    _assert_failure(
        completed,
        "symlink",
        "outside",
        "raw",
        "dump",
        "run root",
    )
    assert outside.read_text(encoding="utf-8") == "outside-sentinel\n"
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()


def test_capture_rejects_a_manifest_final_symlink(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write_task_log(run_root)
    outside = _write(
        tmp_path / "outside-capture.json",
        "outside-sentinel\n",
    )
    manifest_link = run_root / CAPTURE_MANIFEST_REL
    manifest_link.parent.mkdir(parents=True, exist_ok=True)
    manifest_link.symlink_to(outside)
    completed = _capture(run_root)
    _assert_failure(
        completed,
        "symlink",
        "outside",
        "manifest",
        "run root",
    )
    assert outside.read_text(encoding="utf-8") == "outside-sentinel\n"
    assert not (run_root / DUMP_LAYOUT_REL).exists()


DEEPLY_NESTED_JSON_MARKER = "__C13_DEEPLY_NESTED_JSON_MARKER__"
DEEPLY_NESTED_MANIFEST_DEPTH = 50000
DEEPLY_NESTED_DUMP_DEPTH = 5000


def _deeply_nested_json_array(
    depth: int = DEEPLY_NESTED_MANIFEST_DEPTH,
) -> str:
    return "[" * depth + "0" + "]" * depth


def _deeply_nested_manifest_text(value: Mapping[str, Any]) -> str:
    content = json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )
    marker_literal = json.dumps(DEEPLY_NESTED_JSON_MARKER)
    assert content.count(marker_literal) == 1
    return content.replace(marker_literal, _deeply_nested_json_array()) + "\n"


def _deeply_nested_dump_layout_json(
    depth: int = DEEPLY_NESTED_DUMP_DEPTH,
) -> str:
    branch = '{"attributes":{},"children":['
    leaf = '{"attributes":{},"children":[]}'
    return branch * depth + leaf + "]}" * depth


def _deeply_nested_dump_node(
    depth: int = DEEPLY_NESTED_DUMP_DEPTH,
) -> dict[str, Any]:
    root: dict[str, Any] = {"attributes": {}, "children": []}
    current = root
    for _ in range(depth):
        child: dict[str, Any] = {"attributes": {}, "children": []}
        current["children"].append(child)
        current = child
    return root


def _guard_recursion_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int, list[int]]:
    before = sys.getrecursionlimit()
    attempted_limits: list[int] = []

    def forbid_global_change(limit: int) -> None:
        attempted_limits.append(limit)
        raise AssertionError(
            "C13 deeply nested JSON must not change the global recursion limit"
        )

    monkeypatch.setattr(sys, "setrecursionlimit", forbid_global_change)
    return before, attempted_limits


def _assert_recursion_limit_unchanged(
    before: int,
    attempted_limits: list[int],
) -> None:
    assert attempted_limits == []
    assert sys.getrecursionlimit() == before


def test_evidence_manifest_loader_wraps_deeply_nested_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_evidence_module()
    path = _write(
        tmp_path / "deep-stage-manifest.json",
        _deeply_nested_manifest_text(
            {
                "manifest_kind": "c13_stage",
                "_c13_deeply_nested_json": DEEPLY_NESTED_JSON_MARKER,
            }
        ),
    )
    before, attempted_limits = _guard_recursion_limit(monkeypatch)

    with pytest.raises(module.EvidenceError, match="not valid JSON"):
        module._load_json_file(path, "deep stage manifest")

    _assert_recursion_limit_unchanged(before, attempted_limits)


def test_valid_dump_node_rejects_deeply_nested_tree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_evidence_module()
    before, attempted_limits = _guard_recursion_limit(monkeypatch)

    assert module._valid_dump_node(_deeply_nested_dump_node()) is False

    _assert_recursion_limit_unchanged(before, attempted_limits)


def test_capture_deeply_nested_dump_layout_exits_two_without_artifacts(
    tmp_path: Path,
) -> None:
    run_root = _run_root(tmp_path)
    _write(
        run_root / TASK_LOG_REL,
        "[2026-11-24 10:00:08.000] uitest dumpLayout\n"
        + _deeply_nested_dump_layout_json()
        + "\n",
    )

    completed = _capture(run_root)

    combined = (completed.stdout + "\n" + completed.stderr).casefold()
    assert completed.returncode == 2, (
        completed.returncode,
        completed.stdout,
        completed.stderr,
    )
    assert "traceback" not in combined
    assert "recursionerror" not in combined
    assert "dumplayout" in combined
    assert not (run_root / DUMP_LAYOUT_REL).exists()
    assert not (run_root / CAPTURE_MANIFEST_REL).exists()
