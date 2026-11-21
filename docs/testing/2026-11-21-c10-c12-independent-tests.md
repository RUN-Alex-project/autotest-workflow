# C10-C12 adapter independent tests

Status: `HISTORICAL_RED_SUPERSEDED`

> Historical record: this is the initial RED suite before the first production
> implementation. Its production/test hashes and counts are not current.
> Later correction waves are recorded in
> `2026-11-21-c10-c12-review-fix-tests.md`,
> `2026-11-21-c10-c12-second-review-tests.md`, and
> `2026-11-21-c10-c12-final-review-tests.md`. Final acceptance requires a
> separate current SE verification record.

Date: 2026-11-21

## Scope

This record covers the independent tests for:

- C10 GTest Host adapter.
- C11 GTest device and CppTestLite adapters.
- C12 generic UI adapter and the real `TC_GUI_034` S10 scene.

The test owner write set is limited to the three adapter test files, this
record, the UI pilot README, the independent report, and evidence under
`.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/`. Production
adapter files, schemas, C08/C09 tests, real repositories, installed skills,
and unrelated documentation were not changed.

No build, device, serial, UI automation, or full `tests/contracts` collection
was performed.

## Real inputs

All repository reads were read-only. Hashes are lowercase SHA-256 of the
current bytes.

| Input | Path | SHA-256 |
|---|---|---|
| C10 smoke source | `D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light\tools\test-fw-gtest\cpp\examples\smoke_test.cpp` | `3cb3ec8be7df8073e6fc61bac8d2c061811784afe89bc24dd655bda5a3fcc70a` |
| C10 smoke CMake | `D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light\tools\test-fw-gtest\cpp\CMakeLists.txt` | `100108f2b9eaae4278b77ca9a970cd23e5966e58fccee5d7e2df94ff7c2673aa` |
| C11 ARM GTest binary | `D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light\test-cases-ai-light\build\arm\bin\audio_interface_test` | `acd2ef7c7bb0b4b4b453347e66816f64ab9b90ddc080228c57cbf61ef8a64a63` |
| C11 CppTestLite source | `D:\jiangsongrun\Test\轻智能2.0\openharmony\接口测试穿刺\reference-sources\test\xts\acts\startup_lite\syspara_posix\src\ParameterTest.cpp` | `a5d93767df22804bb291d8a124042953a1ea8251711c8e873abc5fefc8ac91ca` |
| C11 CppTestLite GN | `D:\jiangsongrun\Test\轻智能2.0\openharmony\接口测试穿刺\reference-sources\test\xts\acts\startup_lite\syspara_posix\BUILD.gn` | `cc8c728a8ffa0d505b13a641cc1dd1f8688be1d519f33a0fefe94942f8036cf2` |
| C11 xDevice driver | `D:\jiangsongrun\Test\轻智能2.0\openharmony\接口测试穿刺\reference-sources\test\testfwk\xdevice\plugins\ohos\src\ohos\drivers\cpp_driver_lite.py` | `df6c3649838fa2c277fae00e28f781157111476010cee2f0eee54f99cf8fe478` |
| C12 real UI scene | `D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light\test-cases-ai-light\cases_pytest\test_lvgl_gui.py` | `debed3fa2e66091c1fb4594b1ce6dc918435895d8b09fcdeb66aa641abd9f94a` |

The Host input repository `test-fw-gtest` is on `main` at
`c0a5cc554f53a835858a7de968d957916052eb35` and was clean when inspected.
The device/UI input repository `test-cases-ai-light` is on `main` at
`39d3555490698cf3c43e8dc67d54e31743d6036a` and was clean when inspected.
The OpenHarmony `reference-sources` tree has no `.git` metadata. Its revision
is therefore represented as `UNKNOWN-REFERENCE-SOURCES-NO-GIT`; no generated
commit hash is claimed.

## Test inventory

| Suite | Executable cases | High-value coverage |
|---|---:|---|
| `tests/adapters/test_gtest_adapter.py` | 30 | Six methods, host/device match, unique capability, deep copy, entry gates, source/route/evidence invalidation, configure/build/list/run planning, argv/cwd/env/timeout/artifacts, XML parsing, list-test separation, failure classes, device `NOT_RUN` |
| `tests/adapters/test_cpptestlite_adapter.py` | 30 | Six methods, `openharmony_small/device` gate, unique capability, deep copy, required inputs, GN/xDevice evidence, cross-build/on-target planning, stale evidence rejection, no subprocess execution, XML/result fail-closed |
| `tests/adapters/test_uitest_adapter.py` | 25 | Six methods, real `TC_GUI_034` scene, UI/device gate, deep copy, stable runner/control/result gaps, no framework invention, no fake device plan, route/source invalidation, serial-only/no-backend results never pass |

Total executable cases: 85.

The tests instantiate and call the concrete adapter classes. They do not
reuse a mocked adapter response or treat fixture-authored JSON as an adapter
answer. Test doubles are limited to process-spy assertions that prove planning
does not call `subprocess`, and to raw-result records used as classifier input.

## RED evidence

Collection was performed before execution, only for the three new test files:

```text
.venv\Scripts\python.exe -m pytest \
  tests/adapters/test_gtest_adapter.py \
  tests/adapters/test_cpptestlite_adapter.py \
  tests/adapters/test_uitest_adapter.py \
  --collect-only -q
```

Result: 85 tests collected, no collection error.

Each file was then run separately. All failures occurred while resolving the
adapter fixture, before any test body ran:

| Suite | Tests | Setup errors | Failures | Skipped | Only setup reason |
|---|---:|---:|---:|---:|---|
| GTest | 30 | 30 | 0 | 0 | `production-missing: autotest_workflow/adapters/gtest_adapter.py does not exist` |
| CppTestLite | 30 | 30 | 0 | 0 | `production-missing: autotest_workflow/adapters/cpptestlite_adapter.py does not exist` |
| UITest | 25 | 25 | 0 | 0 | `production-missing: autotest_workflow/adapters/uitest_adapter.py does not exist` |

Evidence:

- [Collection log](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/collect-only.txt)
- [Production preflight](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/production-preflight.json)
- [GTest RED text](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/gtest-red.txt)
- [GTest RED JUnit](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/gtest-red.xml)
- [CppTestLite RED text](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/cpptestlite-red.txt)
- [CppTestLite RED JUnit](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/cpptestlite-red.xml)
- [UITest RED text](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/uitest-red.txt)
- [UITest RED JUnit](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/uitest-red.xml)
- [Mechanical RED summary](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/red-summary.json)
- [Real source evidence](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/source-evidence.json)
- [Test file hashes](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/test-file-hashes.json)
- [Final audit](../../.hi-super-dev/sdd/evidence/2026-11-21/c10-c12-independent/final-audit.json)

The RED run contains no `production-import-dependency-missing`, collection
error, missing fixture, real-input `FileNotFoundError`, or internal error.

## Test file hashes

| Test file | Lines | SHA-256 |
|---|---:|---|
| `tests/adapters/test_gtest_adapter.py` | 1305 | `82d8d73dc4ce59e64ad528b0ac47d9cbab91bbc14bb628b0572dc5841ec2b5a0` |
| `tests/adapters/test_cpptestlite_adapter.py` | 1154 | `d62a6475d9019d481c54619b1794eacb42a387b4f80407b2b52f0ac2a5473e2a` |
| `tests/adapters/test_uitest_adapter.py` | 1026 | `b320a75e416bb615ba85f1d1cae4f05779f9950bc1e6b7df683c9b2f2b547cd9` |

## Expected forward behavior

### C10 GTest Host

- A fresh controlled configure/build is planned with
  `FW_GTEST_BUILD_EXAMPLES=ON`.
- `--gtest_list_tests` is a separate registration step and cannot produce a
  product/test pass.
- Host execution XML must contain exactly the two frozen cases
  `SmokeTest.FixtureRuns` and `SmokeTest.StringContains`.
- XML failures, missing target cases, malformed XML, external entities, and
  list-only output fail closed.

No actual configure, build, list, or execution was run by this test owner.

### C11 GTest device

- The existing ARM binary and source/CMake evidence are static inputs only.
- The Windows planner must not execute the ARM binary or connect to a device.
- Device execution remains `NOT_RUN` until a separately authorized target run
  provides device and result evidence.

### C11 CppTestLite

- `ParameterTest.cpp` and `BUILD.gn` are bound by SHA-256.
- The static runner evidence is the real
  `cpp_driver_lite.py::CppTestDriver`, including xDevice collection and
  execution paths.
- Planning may emit cross-build and on-target argv arrays but must not execute
  GN/Ninja, import xDevice, connect to serial, or run the suite.
- A missing xDevice/device/result record remains `not_run`; no OpenHarmony
  device execution is claimed.

### C12 UI

- `TC_GUI_034` is the real
  `cases_pytest/test_lvgl_gui.py::TestLvglGuiCpu::test_01_lvgl_cpu_below_threshold`
  scene. It currently runs through pytest serial fixtures and `busybox top`.
- It has no dedicated UI runner, UI control backend, or structured UI result
  backend.
- The only valid current outcome is `capability_gap`; serial CPU sampling,
  exit zero, a screenshot, or backend labels alone cannot become `passed`.
- No Appium, UiAutomator, UiDriver, or other UI framework may be invented by
  the adapter or this test phase.

## NOT_RUN boundary

The following remain explicitly unexecuted:

- Fresh Host CMake configure/build and two-case `--gtest_list_tests`.
- Any Host GTest execution.
- ARM binary execution on Windows or a target board.
- OpenHarmony CppTestLite cross-build and xDevice run.
- Serial/device access for `TC_GUI_034`.
- Any UI control or result backend operation.
- SE GREEN run, C08 regression, and final acceptance.

These tests freeze the independent contract; they do not constitute C10-C12
implementation acceptance.
