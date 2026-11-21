# C11 GTest Device and CppTestLite Adapter Design

Date: 2026-11-21

Status: `CURRENT_STATIC_CONTRACT_GREEN_WITH_DEVICE_L3_NOT_RUN`

## Scope

C11 completes the native device adapter boundary for:

- GTest `native_api/device/embedded_linux`
- CppTestLite `native_api/device/openharmony_small`

Both adapters are no-argument, stateless implementations of the existing
six-method protocol:

- `match(case, repository)`
- `probe(repository)`
- `required_inputs(case)`
- `implementation_rules()`
- `verification_plan(context)`
- `normalize_result(raw)`

The C10 GTest implementation contains the data-only device branch. C11 adds
the CppTestLite production adapter and applies the final review-fix rules to
both native device adapters. The current GTest bytes are therefore a reviewed
successor to the earlier C10 candidate, not the pre-review-fix artifact.

Planning never scans or modifies a repository, imports or calls `subprocess`,
starts a shell, executes an ARM binary, runs CMake, GN, Ninja, xDevice, or
accesses a serial port or device.

## Capability Selection

`match()` and `probe()` consume the complete `repository_probe 1.0` snapshot.
Each adapter selects exactly one capability with its own `adapter_id`.

The common fail-closed rules are:

- zero capabilities is a capability gap;
- duplicate capabilities are rejected;
- a different adapter ID is rejected;
- an adapter version mismatch is rejected;
- `support_status` other than `ready` is rejected;
- non-empty `missing` or `conflicting` lists are rejected;
- `probe()` returns a deep copy, so the caller cannot mutate the supplied
  complete-probe snapshot.

`match()` reuses:

- `confidence_for(case, ADAPTER_RULES_BY_ID[adapter_id])`
- the canonical surface, target, runtime, runner, and dependency-mode rules in
  `autotest_workflow/routing/rules.py`.

## GTest Device Routing

GTest device routing accepts only:

```text
test_surface   = native_api
execution_target = device
runtime        = embedded_linux
framework      = gtest
runner         = on_target_gtest_driver
dependency     = real
```

The selected capability must bind the real ARM artifact, source, CMake,
on-target runner, runtime, and static registration evidence. Every selected
record with a `relative_path` must also carry its own matching SHA-256. The
artifact is not executable on Windows.

The verification plan describes:

1. an isolated ARM cross-configure;
2. an ARM cross-build;
3. an `fw_gtest_driver.ontarget` data-only invocation whose `--binary`
   argument is the current run's `build-arm/bin/<binary>` output from step 2.

An approved toolchain, serial/transfer configuration, device, and current-run
artifact hash remain preconditions. Missing inputs keep the plan blocked and
cannot become a pass result.

The plan never substitutes the pre-existing repository
`build/arm/bin/<binary>` for the current L2 artifact.

The golden sample `relative_path` remains the test source. The binary name is
derived from `case.target_object.identifier`, and every selected device sample
must share one source path/hash and target binary. The real producer emits
canonical GTest nodes and selects `scripts/build-gtest.sh`, not the
dependency-only `bootstrap.sh`.

List-tests output and static ELF symbols are registration evidence only. They
are never product execution.

## CppTestLite Routing

CppTestLite accepts only:

```text
test_surface    = native_api
execution_target = device
runtime         = openharmony_small
framework       = CppTestLite
runner          = xDevice+CppTestLite
dependency      = real
```

The frozen real inputs are:

```text
source: test/xts/acts/startup_lite/syspara_posix/src/ParameterTest.cpp
build:  test/xts/acts/startup_lite/syspara_posix/BUILD.gn
suite:  hcpptest_suite("ActsParameterTest")
case:   SUB_START_Para_Setting_Legal_0010
driver: test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/cpp_driver_lite.py
```

The reference source has no Git metadata. Its truthful revision is
`UNKNOWN-REFERENCE-SOURCES-NO-GIT`; a fabricated commit ID is rejected.
The adapter accepts the producer's real `git_available=false`, empty Git head,
and current status-digest shape while preserving that sentinel at the case
boundary. Static ready does not assert device availability or L3 execution.

The selected source, BUILD.gn, xDevice driver, README, golden sample, runtime,
device, and evidence-ref records are independently hash-checked. One locally
valid record cannot mask a missing hash on another selected record.

The plan contains three data-only steps:

1. `gn gen` with an explicit controlled output directory, product, target OS,
   and ARM target arguments;
2. `ninja` for the real `ActsParameterTest` suite;
3. `python -m xdevice run acts -l ActsParameterTest`.

The plan records the real `CppTestDriver`, product/kernel, masked device binding,
and xDevice configuration as preconditions. Cross-build or runner omissions
remain blocked. A missing device/xDevice result remains `NOT_RUN`.

## Result Normalization

`normalize_result()` never mutates raw input and never defaults to `passed`.

Both adapters preserve result coordinates and compute a deterministic
`result_id`. Pass claims require:

- a complete routed execution context whose design, test cases, probe, route,
  capability, and selected evidence hashes still match current bytes;
- current-run stdout, stderr, result XML, and report paths inside the run root;
- an explicit current `execution_evidence.run_id`;
- a binding for each of `stdout`, `stderr`, `xml`, and `report` whose own
  `run_id` equals that current run ID;
- each binding path equal to the corresponding raw result path;
- each binding SHA-256 recomputed from the current file bytes;
- a real device result flag for device targets, including the xDevice flag for
  CppTestLite;
- an actual integer zero process exit with the known `passed` classification;
- timezone-aware RFC3339 timestamps in order;
- a lowercase 64-hex environment fingerprint;
- a truthful source revision;
- the exact frozen target suite/cases derived from `case.test_data`, with the
  selected sample node bound to those cases;
- a reported masked device ID equal to `case.test_data.device_id_masked`; any
  identity declared by selected device evidence must match the same value;
- safe XML without failures, errors, or skipped tests.

The following cannot pass:

- list-tests-only evidence;
- static source, GN, ELF symbol, or registration evidence;
- missing device, xDevice, XML, stdout, or stderr evidence;
- stale design/test_cases/probe/route/capability bytes;
- source revision fabrication or mismatch;
- test assertions, malformed XML, nonzero exit, or timeout;
- missing, `None`, string, boolean, unknown, or unsupported exit/classification
  values;
- stale, missing, zeroed, or byte-changed artifact/run bindings;
- external entities or other unsafe XML.

XML is parsed with `defusedxml`. Explicit `DOCTYPE` or `ENTITY` content is
rejected before parsing.

## Capability Gaps

`required_inputs()` returns typed, blocking records for missing build, runner,
device, output, and result configuration.

Manual, upstream-blocked, and capability-gap cases remain separate:

- manual review blockers are not reported as upstream blocked;
- upstream blockers are not reported as manual review;
- a shell command, implicit credential, or unapproved device action is never
  synthesized as a substitute.

The planners set `on_missing` to `blocked` for build/configuration steps and
`not_run` for CppTestLite device execution. GTest's accepted plan uses
`blocked` for all planned steps, while result normalization independently
returns `not_run` when the real device result is absent.

## Static Evidence Boundary

### ARM GTest

The existing artifact is a 32-bit ARM EABI5 ELF. It contains the symbol:

```text
AcapTest_init_null_attr_returns_enullptr_Test::TestBody()
```

This proves a compiled/static registration fact only. The ARM artifact was not
executed on Windows.

### CppTestLite

The real `ParameterTest.cpp` contains the frozen HWTEST case and the real
`BUILD.gn` declares `hcpptest_suite("ActsParameterTest")`. The real xDevice
driver contains `CppTestDriver`, `--gtest_list_tests`, and `run_cpp_test`.

These source facts do not prove cross-build success or device execution.

## Verification Levels

Completed:

- CppTestLite adapter suite: 84 passed
- GTest adapter suite: 92 passed
- C10-C12 aggregate including real producer integration: 274 passed
- C08 formal production regression: 71 passed
- Python compile/syntax gates for GTest and CppTestLite

Final hashes:

```text
gtest_adapter.py       ef2c44e0325a54143dbef2696749b8723d3512a0d31cf7f854448615dfb026b8
cpptestlite_adapter.py 04132e7b32e537ec57dfbc60d9eab6d320ac46469fe124f31468fa807f5c1527
```

Earlier hashes and 30/41/45/62/72-test counts are historical snapshots.

Not run:

- GN/Ninja cross-build L2
- xDevice device L3
- GTest ARM on-target L3
- Serial, device, screenshot, or hardware execution

All real device L3 results remain `NOT_RUN`.

## Security Boundary

- no constructor state;
- no repository rescans during planning;
- no subprocess execution during planning;
- no shell strings or pipelines in argv;
- no credential, token, secret, or private configuration copying;
- no write to the pilot or real source repository;
- no device access without explicit authorization;
- no pass without current-run product execution evidence.
