# C10-C12 Adapter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hi-super-dev:subagent-driven-development (recommended) or hi-super-dev:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement GTest Host, GTest device/CppTestLite, and generic UI adapter boundaries with truthful build, registration, capability-gap, and NOT_RUN evidence.

**Architecture:** Keep the existing no-argument, stateless six-method adapter contract. Each adapter consumes the complete `repository_probe 1.0` and the same read-only execution-context envelope as C09. Use real repository samples and fail closed; do not create business cases or build artifacts in the original repositories.

**Tech Stack:** Python 3.11+, pytest, JSON Schema 2020-12, CMake/GTest, OpenHarmony CppTestLite/xDevice evidence.

## Global Constraints

- The original adapter-only production scope is extended by the binding second-review correction design in `docs/architecture/2026-11-21-c10-c12-second-review-fix.md`. The only additional production file is `autotest_workflow/probe/repository.py`, limited to demonstrated GTest/CppTestLite producer/consumer mismatches. Tests and test evidence belong to the independent test owner.
- All adapters implement `match`, `probe`, `required_inputs`, `implementation_rules`, `verification_plan`, and `normalize_result` without constructor-injected state.
- `probe()` selects and deep-copies its capability from the complete probe snapshot. No adapter may rescan a repository, install a dependency, invoke a device, or execute a build while planning.
- `verification_plan()` only returns argv/cwd/env/timeout/artifact plans. It must not invoke subprocesses.
- Raw results require truthful source/case/run bindings and valid coordinates. Missing execution evidence remains `not_run` or `blocked`, never `passed`.
- Real target and OpenHarmony source trees are read-only. Host builds and logs go to a controlled run output directory.
- ARM binaries are not executed on Windows. Static ARM registration is distinguished from actual device execution. All real device L3 results are `NOT_RUN`.
- The UI task includes the real `TC_GUI_034` scene as its S10 input. No Appium/UI backend may be invented; missing runner/control/result evidence produces `capability_gap`.
- Subagents use `ccs-api/deepseek-v4.1-flash` with `reasoning_effort=max`. Main agent acts as SE, one production agent and one independent test agent own disjoint write sets.

## Real Inputs

- Host: `tools/test-fw-gtest/cpp/examples/smoke_test.cpp`, built independently with `FW_GTEST_BUILD_EXAMPLES=ON`. Expected registered cases are `SmokeTest.FixtureRuns` and `SmokeTest.StringContains`.
- GTest device: existing `test-cases-ai-light/build/arm/bin/audio_interface_test` plus its source/CMake evidence. No Windows execution of the ARM ELF.
- CppTestLite: `test/xts/acts/startup_lite/syspara_posix/src/ParameterTest.cpp` and `BUILD.gn`, using `hcpptest_suite("ActsParameterTest")` and the real xDevice entry.
- UI: `cases_pytest/test_h264_decode.py` is not a UI case. Use `cases_pytest/test_lvgl_gui.py::TestLvglGuiCpu::test_01_lvgl_cpu_below_threshold`, case ID `TC_GUI_034`, only to prove the current serial UI scenario lacks a dedicated UI runner/control/result backend.

### Task 1: C10 GTest Host adapter

**Files:**
- Create: `autotest_workflow/adapters/gtest_adapter.py`
- Create: `tests/adapters/test_gtest_adapter.py`
- Create: `docs/architecture/2026-11-21-c10-gtest-host-design.md`
- Create: `docs/testing/2026-11-21-c10-c12-verification.md`

**Interfaces:** The class is `GTestAdapter`. It supports `native_api/host/embedded_linux`, selects the unique `gtest` capability, and plans configure/build/list-test steps. `normalize_result` parses real GTest XML and never treats list-tests alone as product execution.

- [ ] **Step 1: Write failing tests.** Cover six methods, deep copy, capability mismatch, non-host rejection, source/route invalidation, configure/build/list argv, list-test versus run classification, and missing execution evidence.
- [ ] **Step 2: Observe RED.** Missing production file is the only setup cause.
- [ ] **Step 3: Implement the adapter.** No new schema or generation CLI. Use `confidence_for` and `ADAPTER_RULES_BY_ID["gtest"]`.
- [ ] **Step 4: Run adapter tests and C08 regression.**
- [ ] **Step 5: Build fresh Host smoke in a controlled directory, run `--gtest_list_tests`, and record the two expected cases. Do not use the stale May binary as current-source evidence.

### Task 2: C11 GTest device and CppTestLite adapters

**Files:**
- Create: `autotest_workflow/adapters/cpptestlite_adapter.py`
- Extend: `autotest_workflow/adapters/gtest_adapter.py`
- Create: `tests/adapters/test_cpptestlite_adapter.py`
- Extend: `tests/adapters/test_gtest_adapter.py`

**Interfaces:** `GTestAdapter` adds `native_api/device/embedded_linux` planning using the on-target driver. `CppTestLiteAdapter` supports `native_api/device/openharmony_small`. Both separate static registration evidence from actual device execution.

- [ ] **Step 1: Add failing tests.** Check target selection, cross-build argv, on-target registration planning, missing build/runtime/device inputs, and NOT_RUN normalization for no device result.
- [ ] **Step 2: Observe RED before production changes.**
- [ ] **Step 3: Implement both device paths.** Do not execute ARM on Windows or fabricate an xDevice run. CppTestLite may only produce a capability gap when build/runner/device evidence is incomplete.
- [ ] **Step 4: Run both adapter suites and the C08 71-test regression.**
- [ ] **Step 5: Record ARM ELF/source/CMake evidence and CppTestLite source/GN/xDevice evidence, with actual unexecuted levels explicitly marked.

### Task 3: C12 generic UI adapter and S10 scene input

**Files:**
- Create: `autotest_workflow/adapters/uitest_adapter.py`
- Create: `tests/adapters/test_uitest_adapter.py`
- Create: `docs/testing/pilots/ui-baseline/README.md`

**Interfaces:** `UITestAdapter` recognizes `ui/device` for supported general UI runtimes. It reports runner/control/result evidence when present, otherwise stable `capability_gap` inputs. Skeleton or missing backend never produces code or a passing result.

- [ ] **Step 1: Freeze the real TC_GUI_034 scene.** Record its source, current serial execution model, and missing dedicated UI runner/control/result backend.
- [ ] **Step 2: Write failing tests for six methods, capability_gap, missing controls, route/capability mismatch, and no false pass.
- [ ] **Step 3: Implement only evidence evaluation and gap diagnostics plus valid future verification planning. Do not add a UI framework.
- [ ] **Step 4: Run UI adapter tests, all three adapter suites, C08 71 tests, and SE final review.

## Group Verification

- Adapter-specific RED/GREEN JUnit and source hashes.
- Fresh Host configure/build and two-case list-test output.
- ARM static registration evidence and CppTestLite source evidence, all device L3 `NOT_RUN`.
- UI `capability_gap` evidence with no code generation.
- C08 71 tests unchanged and `git diff --check` clean.
- Final SE acceptance record and recovery checkpoint. Commit only after the evidence is complete; publication is a separate authorization decision.

## Binding Review Correction Wave

The second independent review is part of this same C10-C12 group, not a new
roadmap item. Its accepted findings, exact producer/artifact/argv/XML/result
contracts, deferred boundaries, and required RED/GREEN evidence are defined in
`docs/architecture/2026-11-21-c10-c12-second-review-fix.md`.

The group cannot be committed while that design remains HOLD. Real producer
integration, C07 regression, and the additional result/UI negative controls
are mandatory group-verification inputs.
