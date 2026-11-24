from __future__ import annotations

import hashlib
import importlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterator, Mapping

import pytest

from autotest_workflow.probe.repository import (
    preferred_test_node_ids,
    probe_repository,
)


pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_ROOT = ROOT / "tests" / "fixtures" / "hypium" / "reference"
REFERENCE_EVIDENCE_ROOT = (
    ROOT / "tests" / "fixtures" / "hypium" / "reference-evidence"
)
ADAPTER_PATH = ROOT / "autotest_workflow" / "adapters" / "hypium_adapter.py"
ADAPTER_MODULE = "autotest_workflow.adapters.hypium_adapter"

CASE_NODE = "uitestUiWindowTest#testApi9_UiWindow_getBundleName"
DESCRIBE = "uitestUiWindowTest"
IT = "testApi9_UiWindow_getBundleName"
SOURCE_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/"
    "UitestUiWindow.test.ets"
)
OH_PACKAGE_REL = "test/xts/acts/testfwk/uitest/oh-package.json5"
BUILD_GN_REL = "test/xts/acts/testfwk/uitest/BUILD.gn"
TEST_JSON_REL = "test/xts/acts/testfwk/uitest/Test.json"
MODULE_REL = "test/xts/acts/testfwk/uitest/entry/src/ohosTest/module.json5"
TEST_ABILITY_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
    "testability/TestAbility.ets"
)
TEST_RUNNER_REL = (
    "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
    "testrunner/OpenHarmonyTestRunner.ts"
)
XDEVICE_DRIVER_REL = (
    "test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/"
    "oh_jsunit_driver.py"
)
BUNDLE_NAME = "com.uitest.acts"
MODULE_NAME = "entry_test"
HYPIUM_VERSION = "1.0.11"
DRIVER_TYPE = "OHJSUnitTest"
RUNNER = "UiDriver+hdc"
ORIGINAL_REVISION = "37cc613a2dfb0d5517bd03f9483f767d6f5eddea"
UNKNOWN_REVISION = "UNKNOWN-REFERENCE-SOURCES-NO-GIT"
REQUIRED_INPUT_CODES = {
    "hypium_product_sdk",
    "hypium_signing_permission_config",
    "hypium_build_artifacts",
    "hypium_device",
    "hypium_hdc_transport",
    "hypium_result_backend",
}
REFERENCE_HASHES = {
    SOURCE_REL: (
        "7062bf7925a26f806568a2938cece424"
        "556fedc2cecdc03b335a6af4a78e48f5"
    ),
    OH_PACKAGE_REL: (
        "fcda7e9839ea8c8b37527109b2684554"
        "b9067de4b7e7f787522ecc9d334ca234"
    ),
    BUILD_GN_REL: (
        "aa439f3fd3525474d777519df0659d76"
        "fe355ea04f055d7b8d46ba6a509b9946"
    ),
    TEST_JSON_REL: (
        "5b785334cad3931143295c509b66cd4a"
        "6526904648b413ea8fc42921fa402234"
    ),
    MODULE_REL: (
        "03014f8f98572669bb6cae7fdc1b0def"
        "868694f556c94946d3ee4fd4191dad43"
    ),
    TEST_ABILITY_REL: (
        "e2c891e8deb83eb912cb3302810b257f"
        "dfb5bce68f4ba72b52790131d3b63d33"
    ),
    TEST_RUNNER_REL: (
        "0e5dcbe2d8d6171cca4bb1d02d8f5234"
        "e0977ede367811f95aacc3013d3db779"
    ),
    XDEVICE_DRIVER_REL: (
        "5d339ccb24221a3e58e218c5cbb6e375"
        "283584aa9e249bed9b7989ab9a07898c"
    ),
    "build.sh": (
        "510f780f85f68d105292d054791c4fbb"
        "854ab55bd6d9c67481eeb5e83401f04f"
    ),
    "reference-provenance.json": (
        "a35fde2a98fe9827a67403e9a45273ef"
        "fea80c8279c49b643baac60fd3e269e0"
    ),
}
REFERENCE_FILE_HASHES = {
    "build.sh": (
        "510f780f85f68d105292d054791c4fbb"
        "854ab55bd6d9c67481eeb5e83401f04f"
    ),
    XDEVICE_DRIVER_REL: (
        "5d339ccb24221a3e58e218c5cbb6e375"
        "283584aa9e249bed9b7989ab9a07898c"
    ),
    BUILD_GN_REL: (
        "aa439f3fd3525474d777519df0659d76"
        "fe355ea04f055d7b8d46ba6a509b9946"
    ),
    OH_PACKAGE_REL: (
        "fcda7e9839ea8c8b37527109b2684554"
        "b9067de4b7e7f787522ecc9d334ca234"
    ),
    TEST_JSON_REL: (
        "5b785334cad3931143295c509b66cd4a"
        "6526904648b413ea8fc42921fa402234"
    ),
    (
        "test/xts/acts/testfwk/uitest/entry/oh-package.json5"
    ): (
        "4ab5bf021a11b5a1240d518bc8996b3d"
        "f14df97692b26ce8f95508ff8130cc6c"
    ),
    (
        "test/xts/acts/testfwk/uitest/entry/src/main/module.json5"
    ): (
        "7d8908067be59d611a629e614697e710"
        "fc9ea16cb7cec1ad5448b81b33e1a448"
    ),
    MODULE_REL: (
        "03014f8f98572669bb6cae7fdc1b0def"
        "868694f556c94946d3ee4fd4191dad43"
    ),
    (
        "test/xts/acts/testfwk/uitest/entry/src/ohosTest/syscap.json"
    ): (
        "a9456fef3e2d4758a9c6eaddf6135740"
        "7a652635ac7f27e88094a311da228578"
    ),
    (
        "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
        "test/List.test.ets"
    ): (
        "aa75a02d9924c8b821bc7d39cb30d2b8"
        "e3a836419890243da2af9d84a6fdb210"
    ),
    (
        "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
        "test/UitestEnum.test.ets"
    ): (
        "3680950e6b91f87f80a1d4c2caf9d6e"
        "f9f9684c243f294736369c9893e2581cb"
    ),
    SOURCE_REL: (
        "7062bf7925a26f806568a2938cece424"
        "556fedc2cecdc03b335a6af4a78e48f5"
    ),
    TEST_ABILITY_REL: (
        "e2c891e8deb83eb912cb3302810b257f"
        "dfb5bce68f4ba72b52790131d3b63d33"
    ),
    TEST_RUNNER_REL: (
        "0e5dcbe2d8d6171cca4bb1d02d8f5234"
        "e0977ede367811f95aacc3013d3db779"
    ),
}
REFERENCE_EVIDENCE_HASHES = {
    "ActsBootstrapTest.xml": (
        "6ba9162cbe17f167122adaf97133f7398"
        "43923ff4b5ee6d3a969539fe1fb1b0a"
    ),
    "ui_driver_test.cpp": (
        "c0edb73577e1510a25e486b8fc60f6c6"
        "21e6a69218bc92cc045f696b1d9c55c8"
    ),
}
REFERENCE_XML = REFERENCE_EVIDENCE_ROOT / "ActsBootstrapTest.xml"
REFERENCE_UI_DRIVER = REFERENCE_EVIDENCE_ROOT / "ui_driver_test.cpp"
TEST_TARGET = "ActsUiTest"
REPORT_CONVENTION = f"reports/<run-id>/result/{MODULE_NAME}.xml"
EXTERNAL_REFERENCE_HASHES = {
    "build.sh",
    "reference-provenance.json",
}
GITATTRIBUTES_WILDCARD_RULES = (
    "reference/** -text",
    "reference-evidence/** -text",
)
GITATTRIBUTES_CRLF_RULES = (
    "reference/test/xts/acts/testfwk/uitest/oh-package.json5 "
    "text eol=crlf",
    "reference/test/xts/acts/testfwk/uitest/Test.json text eol=crlf",
    "reference/test/xts/acts/testfwk/uitest/entry/oh-package.json5 "
    "text eol=crlf",
    "reference/test/xts/acts/testfwk/uitest/entry/src/main/module.json5 "
    "text eol=crlf",
    "reference/test/xts/acts/testfwk/uitest/entry/src/ohosTest/module.json5 "
    "text eol=crlf",
    "reference/test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
    "testability/TestAbility.ets text eol=crlf",
    "reference/test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/"
    "testrunner/OpenHarmonyTestRunner.ts text eol=crlf",
    "reference-evidence/ActsBootstrapTest.xml text eol=crlf",
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_adapter_class() -> type[Any]:
    if not ADAPTER_PATH.is_file():
        pytest.fail(
            "production-missing: "
            "autotest_workflow/adapters/hypium_adapter.py does not exist",
            pytrace=False,
        )
    try:
        module = importlib.import_module(ADAPTER_MODULE)
    except ModuleNotFoundError as exc:
        pytest.fail(
            "production-import-dependency-missing: "
            f"{exc.name!r}; this is not classified as missing production",
            pytrace=False,
        )
    adapter_class = getattr(module, "HypiumAdapter", None)
    if adapter_class is None:
        pytest.fail(
            "production-missing: HypiumAdapter is not exported",
            pytrace=False,
        )
    return adapter_class


@pytest.fixture(scope="session")
def producer_probe() -> dict[str, Any]:
    preferred_nodes = preferred_test_node_ids([_case()])
    assert preferred_nodes == [CASE_NODE]
    return probe_repository(
        REFERENCE_ROOT,
        ["hypium_ui"],
        preferred_nodes=preferred_nodes,
        max_files=5000,
        max_file_bytes=2 * 1024 * 1024,
        timeout_seconds=300,
    )


@pytest.fixture(scope="session")
def hypium_adapter() -> Any:
    return _load_adapter_class()()


def _case() -> dict[str, Any]:
    return {
        "id": "TC_C13_REAL_PRODUCER",
        "automation_status": "automatable",
        "routing": {
            "test_surface": "ui",
            "execution_target": "device",
            "runtime": "openharmony_standard",
            "framework_hint": "hypium_ui",
        },
        "target_object": {
            "kind": "openharmony_hypium_ui_case",
            "identifier": CASE_NODE,
            "relative_path": SOURCE_REL,
        },
        "test_data": {
            "repository_revision": UNKNOWN_REVISION,
            "original_repository_revision": ORIGINAL_REVISION,
            "node_id": CASE_NODE,
            "source_file": SOURCE_REL,
            "bundle_name": BUNDLE_NAME,
            "module_name": MODULE_NAME,
            "hypium_version": HYPIUM_VERSION,
            "test_ability": "TestAbility",
            "test_runner": "OpenHarmonyTestRunner",
            "xdevice_driver_type": DRIVER_TYPE,
        },
        "required_verification_level": "L3",
    }


def _capability(probe: Mapping[str, Any]) -> Mapping[str, Any]:
    matches = [
        item
        for item in probe.get("capabilities", [])
        if isinstance(item, Mapping)
        and item.get("adapter_id") == "hypium_ui"
    ]
    assert len(matches) == 1, matches
    return matches[0]


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path


def _reference_copy(
    tmp_path: Path,
) -> Path:
    root = tmp_path / "content-bound-reference"
    root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REFERENCE_ROOT, root)
    shutil.copytree(
        REFERENCE_EVIDENCE_ROOT,
        root.parent / "reference-evidence",
    )
    return root


def _reference_with_evidence_junction(
    tmp_path: Path,
) -> tuple[Path, Path]:
    assert os.name == "nt"
    root = tmp_path / "content-bound-reference"
    root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REFERENCE_ROOT, root)
    target = tmp_path / "reference-evidence-target"
    shutil.copytree(REFERENCE_EVIDENCE_ROOT, target)
    link = root.parent / "reference-evidence"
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
    return root, link


def _probe_reference(root: Path) -> dict[str, Any]:
    return probe_repository(
        root,
        ["hypium_ui"],
        preferred_nodes=[CASE_NODE],
        max_files=5000,
        max_file_bytes=2 * 1024 * 1024,
        timeout_seconds=300,
    )


def _selected_it_body(source: str) -> str:
    marker = f"it('{IT}'"
    start = source.index(marker)
    body_start = source.index("{", start)
    depth = 0
    for index in range(body_start, len(source)):
        character = source[index]
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return source[body_start : index + 1]
    raise AssertionError("selected it body is not brace balanced")


def _capability_state(probe: Mapping[str, Any]) -> tuple[str, list[str]]:
    matches = [
        item
        for item in probe.get("capabilities", [])
        if isinstance(item, Mapping)
        and item.get("adapter_id") == "hypium_ui"
    ]
    if not matches:
        return "missing", []
    capability = matches[0]
    reasons = [
        str(item)
        for item in (
            list(capability.get("missing", []))
            + list(capability.get("conflicting", []))
        )
    ]
    return str(capability.get("support_status")), reasons


def _capability_conflicts(probe: Mapping[str, Any]) -> list[str]:
    matches = [
        item
        for item in probe.get("capabilities", [])
        if isinstance(item, Mapping)
        and item.get("adapter_id") == "hypium_ui"
    ]
    if not matches:
        return []
    return [
        str(item)
        for item in matches[0].get("conflicting", [])
    ]


def _walk_records(value: object) -> Iterator[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        yield value
        for child in value.values():
            yield from _walk_records(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_records(child)


def _semantic_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True).casefold()


def _records_for_path(
    capability: Mapping[str, Any],
    relative_path: str,
) -> list[Mapping[str, Any]]:
    return [
        record
        for record in _walk_records(capability)
        if record.get("relative_path") == relative_path
    ]


def test_real_reference_signature_is_frozen_positive_control() -> None:
    assert REFERENCE_ROOT.is_dir()
    assert not (REFERENCE_ROOT / ".git").exists()
    assert {
        relative_path: _sha256_file(REFERENCE_ROOT / relative_path)
        for relative_path in REFERENCE_HASHES
    } == REFERENCE_HASHES
    build_script = (REFERENCE_ROOT / "build.sh").read_text(encoding="utf-8")
    assert "build/hb/main.py" in build_script
    assert "${args_list[@]}" in build_script
    assert "SOURCE_ROOT_DIR" in build_script
    source = (REFERENCE_ROOT / SOURCE_REL).read_text(encoding="utf-8")
    selected_body = _selected_it_body(source)
    assert f"describe('{DESCRIBE}'" in source
    assert f"it('{IT}'" in source
    assert "driver.findWindow({ bundleName: 'com.uitestScene.acts' })" in (
        selected_body
    )
    assert "window.getBundleName()" in selected_body
    assert "expect(name == 'com.uitestScene.acts').assertTrue()" in (
        selected_body
    )
    test_json_text = (REFERENCE_ROOT / TEST_JSON_REL).read_text(
        encoding="utf-8"
    )
    test_json = json.loads(test_json_text)
    assert test_json["driver"]["type"] == DRIVER_TYPE
    assert test_json["driver"]["bundle-name"] == BUNDLE_NAME
    assert test_json["driver"]["module-name"] == MODULE_NAME
    assert sum(
        kit.get("type") == "AppInstallKit"
        for kit in test_json["kits"]
        if isinstance(kit, Mapping)
    ) == 1
    assert any(
        "uitest dumpLayout" in kit.get("run-command", [])
        for kit in test_json["kits"]
        if isinstance(kit, Mapping)
    )
    assert next(
        kit for kit in test_json["kits"]
        if kit.get("type") == "AppInstallKit"
    )["test-file-name"] == [
        "ActsUiTest.hap",
        "ActsUiTestScene.hap",
        "ActsUiTestEntry.hap",
    ]
    assert REFERENCE_XML.is_file()
    assert REFERENCE_UI_DRIVER.is_file()
    xml_root = ET.parse(REFERENCE_XML).getroot()
    assert xml_root.tag == "testsuites"
    assert "skipped" not in xml_root.attrib
    ui_driver_source = REFERENCE_UI_DRIVER.read_text(encoding="utf-8")
    assert '"attributes"' in ui_driver_source
    assert '"children"' in ui_driver_source
    assert '"bundleName"' in ui_driver_source


def test_reference_provenance_matches_the_bounded_copy_exactly() -> None:
    provenance = json.loads(
        (REFERENCE_ROOT / "reference-provenance.json").read_text(
            encoding="utf-8"
        )
    )
    assert provenance == {
        "schema_version": "1.0",
        "reference_kind": "bounded_openharmony_reference_copy",
        "execution_identity": UNKNOWN_REVISION,
        "source_repository": "test/xts/acts",
        "source_revision": ORIGINAL_REVISION,
        "source_root": "/home/jiangsongrun/aiottest2/openharmony",
        "source_host": "192.168.81.180",
        "module": "test/xts/acts/testfwk/uitest",
        "case_node": CASE_NODE,
        "captured_at": "2026-11-24",
        "files": REFERENCE_FILE_HASHES,
        "supporting_evidence": REFERENCE_EVIDENCE_HASHES,
        "git_metadata_included": False,
    }
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", provenance["captured_at"])
    assert {
        relative_path: _sha256_file(REFERENCE_ROOT / relative_path)
        for relative_path in REFERENCE_FILE_HASHES
    } == REFERENCE_FILE_HASHES
    assert {
        name: _sha256_file(REFERENCE_EVIDENCE_ROOT / name)
        for name in REFERENCE_EVIDENCE_HASHES
    } == REFERENCE_EVIDENCE_HASHES
    assert not (REFERENCE_ROOT / ".git").exists()


def test_gitattributes_and_clean_head_export_preserve_frozen_hashes(
    tmp_path: Path,
) -> None:
    attributes = (REFERENCE_ROOT.parent / ".gitattributes").read_text(
        encoding="utf-8"
    )
    rules = [
        line.strip()
        for line in attributes.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    wildcard_rules = tuple(
        rule for rule in rules
        if rule in GITATTRIBUTES_WILDCARD_RULES
    )
    crlf_rules = tuple(
        rule for rule in rules
        if rule in GITATTRIBUTES_CRLF_RULES
    )
    assert wildcard_rules == GITATTRIBUTES_WILDCARD_RULES
    assert crlf_rules == GITATTRIBUTES_CRLF_RULES
    assert tuple(rules) == (
        GITATTRIBUTES_WILDCARD_RULES + GITATTRIBUTES_CRLF_RULES
    )
    archived = subprocess.run(
        [
            "git",
            "archive",
            "--format=tar",
            "HEAD",
            "tests/fixtures/hypium",
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
    )
    assert archived.returncode == 0, archived.stderr.decode(
        "utf-8",
        errors="replace",
    )
    clean_root = tmp_path / "clean-head"
    clean_root.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archived.stdout), mode="r:") as tar:
        tar.extractall(clean_root, filter="data")
    fixture_root = clean_root / "tests" / "fixtures" / "hypium"
    assert not (fixture_root / ".git").exists()
    mismatches: list[tuple[str, str, str]] = []
    for relative_path, expected in REFERENCE_HASHES.items():
        actual = _sha256_file(fixture_root / "reference" / relative_path)
        if actual != expected:
            mismatches.append((relative_path, actual, expected))
    for name, expected in REFERENCE_EVIDENCE_HASHES.items():
        actual = _sha256_file(
            fixture_root / "reference-evidence" / name
        )
        if actual != expected:
            mismatches.append((name, actual, expected))
    assert mismatches == []


def test_real_git_probe_records_current_head_and_stable_status(
    tmp_path: Path,
) -> None:
    root = tmp_path / "real-git-reference"
    shutil.copytree(REFERENCE_ROOT, root)
    subprocess.run(
        ["git", "init", "--quiet"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "C13 Test"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "c13-test@example.invalid"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "add", "."],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--quiet", "--no-gpg-sign", "-m", "fixture"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    branch = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    probe = _probe_reference(root)
    repository = probe["repository"]
    assert repository["git_available"] is True
    assert repository["git_stable"] is True
    assert repository["git_head"] == head
    assert repository["branch"] == branch
    assert repository["dirty"] is False
    assert _capability_state(probe)[0] == "ready"


def test_content_bound_reference_is_ready_in_an_arbitrary_path(
    tmp_path: Path,
) -> None:
    root = _reference_copy(tmp_path)
    probe = _probe_reference(root)
    repository = probe["repository"]
    assert repository["git_available"] is False
    assert repository["git_head"] is None
    assert repository["git_stable"] is True
    assert not (root / ".git").exists()
    assert _capability_state(probe)[0] == "ready", probe


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-provenance",
        "wrong-provenance",
        "declared-file-hash",
        "declared-file-missing",
        "marker-only-copy",
        "local-git-directory",
    ],
)
def test_bounded_reference_requires_content_bound_marker_and_no_git(
    tmp_path: Path,
    mutation: str,
) -> None:
    root = _reference_copy(tmp_path)
    provenance_path = root / "reference-provenance.json"
    if mutation == "missing-provenance":
        provenance_path.unlink()
    elif mutation == "wrong-provenance":
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
        provenance["execution_identity"] = "FABRICATED-REFERENCE-IDENTITY"
        provenance_path.write_text(
            json.dumps(provenance, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    elif mutation == "declared-file-hash":
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
        provenance["files"][SOURCE_REL] = "0" * 64
        provenance_path.write_text(
            json.dumps(provenance, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    elif mutation == "declared-file-missing":
        (root / SOURCE_REL).unlink()
    elif mutation == "marker-only-copy":
        root = tmp_path / "marker-only-reference"
        root.mkdir()
        shutil.copy2(provenance_path, root / provenance_path.name)
    elif mutation == "local-git-directory":
        (root / ".git").mkdir()
    probe = _probe_reference(root)
    repository = probe["repository"]
    assert repository["git_available"] is False
    assert repository["git_head"] is None
    assert probe["errors"], probe
    assert _capability_state(probe)[0] != "ready"


@pytest.mark.parametrize(
    "mutation",
    ["changed", "missing", "parent-path", "absolute-path"],
)
def test_producer_requires_contained_matching_supporting_evidence(
    tmp_path: Path,
    mutation: str,
) -> None:
    root = _reference_copy(tmp_path)
    evidence_root = root.parent / "reference-evidence"
    evidence_path = evidence_root / "ActsBootstrapTest.xml"
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    if mutation == "changed":
        with evidence_path.open("ab") as handle:
            handle.write(b"\nchanged\n")
    elif mutation == "missing":
        evidence_path.unlink()
    else:
        outside = root.parent / "outside-reference-evidence.xml"
        outside.write_bytes(evidence_path.read_bytes())
        key = (
            "../outside-reference-evidence.xml"
            if mutation == "parent-path"
            else str(outside.resolve())
        )
        provenance["supporting_evidence"] = {
            key: _sha256_file(outside),
        }
        provenance_path.write_text(
            json.dumps(provenance, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    probe = _probe_reference(root)
    state, reasons = _capability_state(probe)
    assert state != "ready", probe
    assert probe["errors"] or reasons or state == "missing", probe


def test_producer_rejects_evidence_junction_without_path_is_junction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, link = _reference_with_evidence_junction(tmp_path)
    attributes = os.lstat(link).st_file_attributes
    assert attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert not link.is_symlink()
    monkeypatch.delattr(Path, "is_junction", raising=False)

    probe = _probe_reference(root)
    state, reasons = _capability_state(probe)
    assert state != "ready", probe
    assert probe["errors"] or reasons or state == "missing", probe


def test_producer_fails_closed_when_evidence_lstat_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, link = _reference_with_evidence_junction(tmp_path)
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
    probe = _probe_reference(root)
    state, reasons = _capability_state(probe)
    assert state != "ready", probe
    assert probe["errors"] or reasons or state == "missing", probe


def test_real_producer_emits_discovery_ready_hypium_ui_capability(
    producer_probe: Mapping[str, Any],
) -> None:
    repository = producer_probe["repository"]
    assert repository["git_available"] is False
    assert repository["git_head"] is None
    assert repository["branch"] is None
    assert repository["dirty"] is False
    assert repository["status_digest"]
    parent_head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert re.fullmatch(r"[0-9a-f]{40,64}", parent_head)
    assert parent_head not in json.dumps(
        producer_probe,
        ensure_ascii=True,
    )

    capability = _capability(producer_probe)
    assert capability["support_status"] == "ready", capability
    assert capability["adapter_id"] == "hypium_ui"
    assert capability["adapter_version"] == "1.0"
    assert capability["readiness"] == {
        "discovery": {"status": "ready", "reason_codes": []},
        "build": {
            "status": "not_ready",
            "reason_codes": [
                "hypium_product_sdk",
                "hypium_signing_permission_config",
            ],
        },
        "run": {
            "status": "not_ready",
            "reason_codes": [
                "hypium_build_artifacts",
                "hypium_device",
                "hypium_hdc_transport",
                "hypium_result_backend",
            ],
        },
    }
    assert capability["missing"] == []
    assert capability["conflicting"] == []

    samples = [
        item
        for item in capability["golden_samples"]
        if isinstance(item, Mapping)
        and item.get("node_id") == CASE_NODE
    ]
    assert len(samples) == 1, capability["golden_samples"]
    sample = samples[0]
    assert sample["describe"] == DESCRIBE
    assert sample["it"] == IT
    assert sample["relative_path"] == SOURCE_REL
    assert sample["sha256"] == REFERENCE_HASHES[SOURCE_REL]
    assert sample["bundle_name"] == BUNDLE_NAME
    assert sample["module_name"] == MODULE_NAME
    assert sample["hypium_version"] == HYPIUM_VERSION
    assert sample["test_ability"] == "TestAbility"
    assert sample["test_runner"] == "OpenHarmonyTestRunner"
    assert sample["xdevice_driver_type"] == DRIVER_TYPE
    assert "Driver.create" in sample["ui_operation"]
    assert "findWindow" in sample["ui_operation"]
    assert "getBundleName" in sample["ui_operation"]


def test_real_producer_evidence_hashes_and_execution_are_exact(
    producer_probe: Mapping[str, Any],
) -> None:
    capability = _capability(producer_probe)
    for relative_path, expected_hash in REFERENCE_HASHES.items():
        if relative_path in EXTERNAL_REFERENCE_HASHES:
            continue
        records = _records_for_path(capability, relative_path)
        assert records, relative_path
        assert expected_hash in {
            record.get("sha256") for record in records
        }, relative_path

    dependency_text = _semantic_text(
        _records_for_path(capability, OH_PACKAGE_REL)
    )
    assert "@ohos/hypium" in dependency_text
    assert HYPIUM_VERSION in dependency_text
    module_text = _semantic_text(
        _records_for_path(capability, MODULE_REL)
    )
    assert BUNDLE_NAME in module_text
    assert MODULE_NAME in module_text
    assert "testability" in module_text
    build_text = _semantic_text(
        _records_for_path(capability, BUILD_GN_REL)
    )
    assert "actsuitest" in build_text
    assert "actsuitestentry" in build_text
    test_json_text = _semantic_text(
        _records_for_path(capability, TEST_JSON_REL)
    )
    assert DRIVER_TYPE.casefold() in test_json_text
    assert BUNDLE_NAME in test_json_text
    assert MODULE_NAME in test_json_text
    runner_text = _semantic_text(
        _records_for_path(capability, TEST_RUNNER_REL)
    )
    assert "openharmonytestrunner" in runner_text
    assert "testability" in runner_text

    execution = [
        item
        for item in capability["execution_entries"]
        if isinstance(item, Mapping)
    ]
    automation = [
        item
        for item in execution
        if item.get("execution_kind") == "hypium_ui_automation"
    ]
    assert len(automation) == 1, execution
    entry = automation[0]
    assert entry["framework"] == "hypium"
    assert entry["runner"] == RUNNER
    assert entry["driver_type"] == DRIVER_TYPE
    assert entry["case_node"] == CASE_NODE
    assert entry["executed"] is False
    assert entry["runtime_availability"] == "not_verified"
    assert entry["argv"][:7] == [
        "python",
        "-m",
        "xdevice",
        "run",
        "acts",
        "-l",
        TEST_TARGET,
    ]
    assert "-ta" in entry["argv"]
    assert f"class:{CASE_NODE}" in entry["argv"]
    assert "-sn" in entry["argv"]
    assert "-rp" in entry["argv"]
    assert "-tc" not in entry["argv"]
    assert "-d" not in entry["argv"]
    assert all(
        name in json.dumps(entry, ensure_ascii=True)
        for name in (
            "ActsUiTest.hap",
            "ActsUiTestScene.hap",
            "ActsUiTestEntry.hap",
        )
    )

    driver_records = [
        item
        for item in execution
        if item.get("relative_path") == XDEVICE_DRIVER_REL
    ]
    assert len(driver_records) == 1, execution
    assert driver_records[0]["driver_type"] == DRIVER_TYPE
    assert driver_records[0]["driver_class"] == "OHJSUnitTestDriver"
    assert driver_records[0]["report_convention"] == REPORT_CONVENTION

    runtime = [
        item
        for item in capability["runtime_evidence"]
        if isinstance(item, Mapping)
    ]
    device = [
        item
        for item in capability["device_evidence"]
        if isinstance(item, Mapping)
    ]
    assert runtime and device
    assert all(
        item.get("availability") == "not_verified"
        for item in runtime + device
    )
    assert any(item.get("framework") == "hypium" for item in runtime)
    assert any(item.get("transport") == "hdc" for item in device)
    assert any(
        item.get("driver_type") == DRIVER_TYPE for item in device
    )


def test_real_producer_output_reaches_adapter_without_dto_rewrite(
    producer_probe: dict[str, Any],
    hypium_adapter: Any,
) -> None:
    capability = _capability(producer_probe)
    selected = hypium_adapter.probe(producer_probe)
    assert selected == capability
    assert selected is not capability
    match = hypium_adapter.match(_case(), producer_probe)
    assert match["adapter_id"] == "hypium_ui"
    assert match["matched"] is True, match
    assert match["reason_codes"]
    assert capability["golden_samples"][0]["node_id"] == CASE_NODE


@pytest.mark.parametrize(
    "variant",
    [
        "enum-helper",
        "hilog-helper",
        "mixed-file",
        "import-only",
        "comment-only",
        "string-only",
    ],
)
def test_selected_it_body_alone_must_contain_ui_operation_and_assertion(
    tmp_path: Path,
    variant: str,
) -> None:
    root = _reference_copy(tmp_path)
    ui_helper = """
async function unrelatedUiHelper() {
  const driver = Driver.create();
  const window = await driver.findWindow(
    { bundleName: 'com.uitestScene.acts' }
  );
  const name = await window.getBundleName();
  expect(name == 'com.uitestScene.acts').assertTrue();
}
"""
    selected_body = "expect(TestType.FUNCTION == 1).assertTrue();"
    imports = (
        "import { describe, it, expect, TestType } "
        "from '@ohos/hypium';\n"
        "import { Driver } from '@ohos.UiTest';\n"
    )
    helper = ui_helper
    extra_it = ""
    suite_prefix = ""
    if variant == "hilog-helper":
        imports += "import hilog from '@ohos.hilog';\n"
        selected_body = (
            "hilog.info(0x0000, 'C13', 'non-ui assertion');\n"
            "expect(TestType.FUNCTION == 1).assertTrue();"
        )
    elif variant == "mixed-file":
        extra_it = """
      it('otherUiCase', TestType.FUNCTION, async () => {
        const driver = Driver.create();
        const window = await driver.findWindow(
          { bundleName: 'com.uitestScene.acts' }
        );
        const name = await window.getBundleName();
        expect(name == 'com.uitestScene.acts').assertTrue();
      });
"""
    elif variant == "import-only":
        helper = ""
    elif variant == "comment-only":
        helper = """
// Driver.create(), findWindow(), and getBundleName() are only comments.
"""
    elif variant == "string-only":
        helper = ""
        suite_prefix = """
    beforeAll(() => {
      Driver.create();
    });
"""
        selected_body = """
      console.info(
        "driver.findWindow({ bundleName: 'com.uitestScene.acts' }); "
        + "window.getBundleName(); "
        + "expect(name == 'com.uitestScene.acts').assertTrue()"
      );
      expect(TestType.FUNCTION == 1).assertTrue();
"""
    source = f"""
{imports}
{helper}
export default function suite() {{
  describe('{DESCRIBE}', () => {{
{suite_prefix}
    it('{IT}', TestType.FUNCTION, async () => {{
      {selected_body}
    }});
{extra_it}
  }});
}}
"""
    _write(root / SOURCE_REL, source)
    probe = _probe_reference(root)
    matching_capabilities = [
        item
        for item in probe.get("capabilities", [])
        if isinstance(item, Mapping)
        and item.get("adapter_id") == "hypium_ui"
    ]
    matching_samples = []
    if matching_capabilities:
        matching_samples = [
            item
            for item in matching_capabilities[0].get("golden_samples", [])
            if isinstance(item, Mapping)
            and item.get("node_id") == CASE_NODE
        ]
    assert matching_samples == []
    if variant != "mixed-file":
        assert _capability_state(probe)[0] != "ready"


def test_comment_only_ui_literals_cannot_bind_the_golden_case(
    tmp_path: Path,
) -> None:
    root = _reference_copy(tmp_path)
    source = f"""
import {{ describe, it, expect, TestType }} from '@ohos/hypium';
import {{ Driver }} from '@ohos.UiTest';

export default function suite() {{
  describe('{DESCRIBE}', () => {{
    it('{IT}', TestType.FUNCTION, async () => {{
      const options = makeWindowOptions();
      const expected = expectedBundleName();
      const driver = Driver.create();
      const window = await driver.findWindow(options);
      const name = await window.getBundleName();
      // {{ bundleName: 'com.uitestScene.acts' }}
      // expect(name == 'com.uitestScene.acts').assertTrue();
      expect(name == expected).assertTrue();
    }});
  }});
}}
"""
    _write(root / SOURCE_REL, source)
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance["files"][SOURCE_REL] = _sha256_file(root / SOURCE_REL)
    provenance_path.write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    probe = _probe_reference(root)
    capability_state, reasons = _capability_state(probe)
    assert capability_state != "ready", probe
    assert reasons or capability_state == "missing", probe
    if probe.get("capabilities"):
        capability = _capability(probe)
        assert not any(
            isinstance(item, Mapping)
            and item.get("node_id") == CASE_NODE
            for item in capability.get("golden_samples", [])
        ), capability


def test_comment_only_describe_cannot_own_an_executable_it_node(
    tmp_path: Path,
) -> None:
    root = _reference_copy(tmp_path)
    source = f"""
import {{ describe, it, expect, TestType }} from '@ohos/hypium';
import {{ Driver }} from '@ohos.UiTest';

export default function suite() {{
  // describe('{DESCRIBE}', () => {{
  Driver.create(
    it('{IT}', TestType.FUNCTION, async () => {{
      const window = await Driver.create().findWindow(
        {{ bundleName: 'com.uitestScene.acts' }}
      );
      const name = await window.getBundleName();
      expect(name == 'com.uitestScene.acts').assertTrue();
    }})
  );
  // }});
}}
"""
    _write(root / SOURCE_REL, source)
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance["files"][SOURCE_REL] = _sha256_file(root / SOURCE_REL)
    provenance_path.write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    probe = _probe_reference(root)
    state, reasons = _capability_state(probe)
    assert state != "ready", probe
    assert reasons or state == "missing", probe
    if probe.get("capabilities"):
        capability = _capability(probe)
        assert not any(
            isinstance(item, Mapping)
            and item.get("node_id") == CASE_NODE
            for item in capability.get("golden_samples", [])
        ), capability


def test_producer_requires_the_exact_c13_source_relative_path(
    tmp_path: Path,
) -> None:
    root = _reference_copy(tmp_path)
    alternative_rel = (
        "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/"
        "AlternativeUi.test.ets"
    )
    original = root / SOURCE_REL
    alternative = root / alternative_rel
    alternative.write_bytes(original.read_bytes())
    original.unlink()
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance["files"].pop(SOURCE_REL)
    provenance["files"][alternative_rel] = _sha256_file(alternative)
    provenance_path.write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    probe = _probe_reference(root)
    state, reasons = _capability_state(probe)
    assert state != "ready", probe
    assert reasons or state == "missing", probe
    if probe.get("capabilities"):
        capability = _capability(probe)
        samples = [
            item
            for item in capability.get("golden_samples", [])
            if isinstance(item, Mapping)
            and item.get("node_id") == CASE_NODE
        ]
        assert samples == [], capability


def test_producer_rejects_duplicate_hypium_node_ids(
    tmp_path: Path,
) -> None:
    root = _reference_copy(tmp_path)
    duplicate_rel = (
        "test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/"
        "DuplicateUi.test.ets"
    )
    duplicate = root / duplicate_rel
    duplicate.write_bytes((root / SOURCE_REL).read_bytes())
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance["files"][duplicate_rel] = _sha256_file(duplicate)
    provenance_path.write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    probe = _probe_reference(root)
    state, reasons = _capability_state(probe)
    assert state != "ready", probe
    assert reasons, probe
    capability = _capability(probe)
    assert _capability_conflicts(probe), capability
    assert not any(
        isinstance(item, Mapping)
        and item.get("execution_kind") == "hypium_ui_automation"
        for item in capability.get("execution_entries", [])
    ), capability


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong-version",
        "wrong-bundle",
        "wrong-module",
        "wrong-target",
        "missing-hap",
        "mismatched-hap",
        "missing-app-install-kit",
        "missing-dump-layout",
    ],
)
def test_discovery_requires_exact_hypium_module_target_hap_and_shellkit(
    tmp_path: Path,
    mutation: str,
) -> None:
    root = _reference_copy(tmp_path)
    package_path = root / OH_PACKAGE_REL
    build_path = root / BUILD_GN_REL
    test_json_path = root / TEST_JSON_REL
    module_path = root / MODULE_REL
    test_json = json.loads(test_json_path.read_text(encoding="utf-8"))
    if mutation == "wrong-version":
        package_text = package_path.read_text(encoding="utf-8")
        package_path.write_text(
            package_text.replace(
                f'"@ohos/hypium": "{HYPIUM_VERSION}"',
                '"@ohos/hypium": "1.0.10"',
            ),
            encoding="utf-8",
        )
    elif mutation == "wrong-bundle":
        test_json["driver"]["bundle-name"] = "wrong.bundle"
    elif mutation == "wrong-module":
        module_text = module_path.read_text(encoding="utf-8")
        module_path.write_text(
            module_text.replace(
                f'"name": "{MODULE_NAME}"',
                '"name": "wrong_module"',
                1,
            ),
            encoding="utf-8",
        )
    elif mutation == "wrong-target":
        build_text = build_path.read_text(encoding="utf-8")
        build_path.write_text(
            build_text.replace(
                f'ohos_js_app_suite("{TEST_TARGET}")',
                'ohos_js_app_suite("WrongTarget")',
            ),
            encoding="utf-8",
        )
    elif mutation == "missing-hap":
        next(
            kit for kit in test_json["kits"]
            if kit.get("type") == "AppInstallKit"
        )["test-file-name"].pop()
    elif mutation == "mismatched-hap":
        next(
            kit for kit in test_json["kits"]
            if kit.get("type") == "AppInstallKit"
        )["test-file-name"][0] = "Wrong.hap"
    elif mutation == "missing-app-install-kit":
        next(
            kit for kit in test_json["kits"]
            if kit.get("type") == "AppInstallKit"
        )["type"] = "OtherKit"
    else:
        shell_kit = next(
            kit for kit in test_json["kits"]
            if kit.get("type") == "ShellKit"
        )
        shell_kit["run-command"].remove("uitest dumpLayout")
    if mutation != "wrong-version" and mutation != "wrong-module" and (
        mutation != "wrong-target"
    ):
        test_json_path.write_text(
            json.dumps(test_json, indent=2) + "\n",
            encoding="utf-8",
        )
    probe = _probe_reference(root)
    state, reasons = _capability_state(probe)
    assert state != "ready", probe
    assert reasons or state == "missing", probe
    if mutation in {
        "wrong-version",
        "wrong-bundle",
        "wrong-module",
        "wrong-target",
        "mismatched-hap",
    }:
        assert _capability_conflicts(probe), probe


@pytest.mark.parametrize(
    "mutation",
    ["wrong-driver-type", "wrong-driver-class", "missing-test-ability"],
)
def test_discovery_requires_real_xdevice_driver_and_test_ability(
    tmp_path: Path,
    mutation: str,
) -> None:
    root = _reference_copy(tmp_path)
    if mutation == "wrong-driver-type":
        path = root / TEST_JSON_REL
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                f'"type": "{DRIVER_TYPE}"',
                '"type": "OtherDriverType"',
            ),
            encoding="utf-8",
        )
    elif mutation == "wrong-driver-class":
        path = root / XDEVICE_DRIVER_REL
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "class OHJSUnitTestDriver",
                "class OtherDriver",
                1,
            ),
            encoding="utf-8",
        )
    else:
        path = root / TEST_ABILITY_REL
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "Hypium.hypiumTest",
                "Hypium.otherApi",
            ),
            encoding="utf-8",
        )
    probe = _probe_reference(root)
    state, reasons = _capability_state(probe)
    assert state != "ready", probe
    assert reasons or state == "missing", probe


TENTH_REVIEW_PRODUCER_JSON_DEPTH = 50000
REPOSITORY_MODULE = "autotest_workflow.probe.repository"


def _tenth_review_deeply_nested_json_text() -> str:
    return (
        "[" * TENTH_REVIEW_PRODUCER_JSON_DEPTH
        + "0"
        + "]" * TENTH_REVIEW_PRODUCER_JSON_DEPTH
        + "\n"
    )


def test_tenth_review_public_probe_handles_deep_reference_provenance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _reference_copy(tmp_path)
    _write(
        root / "reference-provenance.json",
        _tenth_review_deeply_nested_json_text(),
    )
    module = importlib.import_module(REPOSITORY_MODULE)
    observed: list[bool] = []
    original = module._is_explicit_reference_root

    def observe(candidate: Path) -> bool:
        value = original(candidate)
        observed.append(value)
        return value

    monkeypatch.setattr(module, "_is_explicit_reference_root", observe)

    probe = _probe_reference(root)

    assert observed == [False, False]
    assert _capability_state(probe)[0] != "ready"


def test_tenth_review_public_probe_handles_deep_c13_test_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _reference_copy(tmp_path)
    test_json_path = root / TEST_JSON_REL
    _write(test_json_path, _tenth_review_deeply_nested_json_text())
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance["files"][TEST_JSON_REL] = _sha256_file(test_json_path)
    provenance_path.write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    module = importlib.import_module(REPOSITORY_MODULE)
    observed: list[tuple[Any, Mapping[str, Any]]] = []
    original = module._hypium_test_json

    def observe(files: Any, source: Any) -> tuple[Any, Mapping[str, Any]]:
        value = original(files, source)
        observed.append(value)
        return value

    monkeypatch.setattr(module, "_hypium_test_json", observe)

    probe = _probe_reference(root)

    assert len(observed) == 1
    assert observed[0][0] is None
    assert observed[0][1] == {}
    assert _capability_state(probe)[0] != "ready"


def test_tenth_review_public_scan_handles_deep_package_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _reference_copy(tmp_path)
    _write(root / "package.json", _tenth_review_deeply_nested_json_text())
    module = importlib.import_module(REPOSITORY_MODULE)
    observed: list[dict[str, Any] | None] = []
    original = module._parse_package_json

    def observe(relative_path: str, text: str) -> dict[str, Any] | None:
        value = original(relative_path, text)
        if relative_path == "package.json":
            observed.append(value)
        return value

    monkeypatch.setattr(module, "_parse_package_json", observe)

    probe = _probe_reference(root)

    assert isinstance(probe, dict)
    assert observed == [None]


def test_tenth_review_public_probe_handles_deep_cpptestlite_test_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "cpptestlite-producer"
    _write(
        root / "suite" / "BUILD.gn",
        'hcpptest_suite("DeepSuite") {\n}\n',
    )
    _write(
        root / "suite" / "src" / "deep_test.cpp",
        "HWTEST_F(DeepSuite, DeepCase, TestSize.Level0) {\n}\n",
    )
    _write(
        root / "suite" / "Test.json",
        _tenth_review_deeply_nested_json_text(),
    )
    module = importlib.import_module(REPOSITORY_MODULE)
    observed: list[str | None] = []
    original = module._cpptestlite_device_label

    def observe(suite_files: Any) -> str | None:
        value = original(suite_files)
        if any(
            item.relative_path == "suite/Test.json"
            for item in suite_files
        ):
            observed.append(value)
        return value

    monkeypatch.setattr(module, "_cpptestlite_device_label", observe)

    probe = probe_repository(
        root,
        ["cpptestlite"],
        preferred_nodes=["DeepSuite.DeepCase"],
        max_files=100,
        max_file_bytes=2 * 1024 * 1024,
        timeout_seconds=60,
    )

    assert observed == [None]
    assert _capability_state(probe)[0] != "ready"


ELEVENTH_REVIEW_OVERSIZED_INTEGER_DIGITS = 5000


def test_eleventh_review_public_probe_handles_oversized_provenance_integer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _reference_copy(tmp_path)
    provenance_path = root / "reference-provenance.json"
    text = provenance_path.read_text(encoding="utf-8")
    revision_field = (
        '"source_revision": "37cc613a2dfb0d5517bd03f9483f767d6f5eddea"'
    )
    assert revision_field in text
    _write(
        provenance_path,
        text.replace(
            revision_field,
            '"source_revision": '
            + ("9" * ELEVENTH_REVIEW_OVERSIZED_INTEGER_DIGITS),
        ),
    )
    module = importlib.import_module(REPOSITORY_MODULE)
    observed: list[bool] = []
    original = module._is_explicit_reference_root

    def observe(candidate: Path) -> bool:
        value = original(candidate)
        observed.append(value)
        return value

    monkeypatch.setattr(module, "_is_explicit_reference_root", observe)

    probe = _probe_reference(root)

    assert observed and not any(observed), observed
    assert _capability_state(probe)[0] != "ready", probe


@pytest.mark.parametrize(
    ("field", "forged_value"),
    [
        ("source_root", "/forged/openharmony"),
        ("source_host", "192.0.2.44"),
    ],
)
def test_eleventh_review_producer_and_adapter_reject_forged_origin(
    tmp_path: Path,
    hypium_adapter: Any,
    field: str,
    forged_value: str,
) -> None:
    root = _reference_copy(tmp_path)
    provenance_path = root / "reference-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance[field] = forged_value
    _write(
        provenance_path,
        json.dumps(provenance, indent=2, sort_keys=True) + "\n",
    )

    probe = _probe_reference(root)
    producer_state = _capability_state(probe)[0]
    match = hypium_adapter.match(_case(), probe)

    assert producer_state != "ready" and match["matched"] is False, {
        "producer_state": producer_state,
        "adapter_match": match,
    }


def test_eleventh_review_legal_origin_is_path_independent(
    tmp_path: Path,
    hypium_adapter: Any,
) -> None:
    root = _reference_copy(tmp_path)
    assert root.resolve() != REFERENCE_ROOT.resolve()
    provenance = json.loads(
        (root / "reference-provenance.json").read_text(encoding="utf-8")
    )
    assert provenance["source_root"] == (
        "/home/jiangsongrun/aiottest2/openharmony"
    )
    assert provenance["source_host"] == "192.168.81.180"

    probe = _probe_reference(root)
    producer_state = _capability_state(probe)[0]
    capability = _capability(probe)
    selected = hypium_adapter.probe(probe)
    match = hypium_adapter.match(_case(), probe)

    assert producer_state == "ready", probe
    assert selected == capability
    assert match["adapter_id"] == "hypium_ui"
    assert match["matched"] is True, match
