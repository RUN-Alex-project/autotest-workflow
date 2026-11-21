# C10 GTest Host Adapter Design

Date: 2026-11-21

Status: `CURRENT_CONTRACT_GREEN_PRODUCT_RUN_NOT_RUN`

## Scope

`GTestAdapter` is a no-argument, stateless implementation of the existing
six-method adapter protocol:

- `match(case, repository)`
- `probe(repository)`
- `required_inputs(case)`
- `implementation_rules()`
- `verification_plan(context)`
- `normalize_result(raw)`

The adapter consumes the complete `repository_probe 1.0` snapshot. It does not
rescan repositories, install dependencies, invoke CMake, start a driver, or
execute GTest outside `normalize_result`.

## Capability Selection

`match()` and `probe()` select exactly one capability whose `adapter_id` is
`gtest`.

- Zero matches are a capability gap.
- Multiple matches fail closed.
- Wrong adapter IDs, stale capability versions, non-ready support status, or
  non-empty `missing`/`conflicting` lists fail closed.
- `probe()` returns a deep copy, so callers cannot mutate the supplied probe
  snapshot through the result.

Host routing requires:

- `test_surface = native_api`
- `execution_target = host`
- `runtime = embedded_linux`
- frozen cases `SmokeTest.FixtureRuns` and `SmokeTest.StringContains`
- source `cpp/examples/smoke_test.cpp`
- CMake source `cpp`
- `FW_GTEST_BUILD_EXAMPLES=ON`

Device routing may be planned for `native_api/device/embedded_linux`, but no
device result is accepted without explicit `device_result=true` execution
evidence.

## Planning Boundary

`verification_plan()` returns data only. Every step contains argv, cwd, timeout,
preconditions, relative artifacts, environment, and `on_missing=blocked`.

The Host plan contains:

1. An isolated CMake configure whose `-S` source is exactly
   `<repository>/cpp`, with `FW_GTEST_BUILD_EXAMPLES=ON`,
   `CMAKE_CXX_FLAGS=/utf-8`, and an explicit configure precondition for the
   frozen source `cpp/examples/smoke_test.cpp`.
2. A Debug build of `fw_gtest_smoke`.
3. One `--gtest_list_tests` step for registration evidence only.
4. One data-only L2 product-run plan using the current built executable, the
   exact two-case filter, and current-run XML output. This planned step was not
   executed during C10 acceptance.

List-tests is deliberately not classified as product execution. Device planning
separates cross-configure, cross-build, and a future on-target driver command.
The ARM binary is never executed on Windows.

Planning fails closed to `[]` when any of these bindings is stale or invalid:

- case ID, source revision, or status digest
- design, test_cases, probe, or route file bytes
- selected capability identity or version
- route decision, route kind, target, runtime, runner, or dependency mode
- expected GTest node IDs
- selected golden-sample path, hash, or target
- every file-backed implementation, execution, runtime, device, sample, and
  evidence-ref record that lacks its own current SHA-256

The fresh C10 cache independently confirms:

```text
CMAKE_HOME_DIRECTORY=.../tools/test-fw-gtest/cpp
FW_GTEST_BUILD_EXAMPLES=ON
CMAKE_CXX_FLAGS=/utf-8
```

Device planning keeps `--binary` at the real CMake runtime output
`build-arm/bin/<target>` under the current run. The binary name comes from the
case target identity, never from a golden sample's source filename. All samples
in one run share the same source identity and target binary. The stale
repository binary cannot be substituted for the current L2 artifact.

## Result Normalization

`normalize_result()` never mutates raw input and never defaults to a pass.

The following conditions cannot produce `passed`:

- list-tests-only evidence
- missing stdout, stderr, or XML evidence
- missing execution context or current-run directory escape
- device claim without a device result
- nonzero exit, timeout, malformed XML, skipped test, or XML failure
- missing or mismatched expected target cases
- a missing, non-integer, string, boolean, or nonzero process exit, including
  `None` and string `"0"`
- an unknown raw classification
- stale source revision or invalid environment fingerprint
- invalid design/test_cases/probe/route bindings
- stale route, capability, source, or any selected evidence record
- a missing or stale stdout, stderr, XML, or report run ID
- a missing, malformed, or byte-mismatched artifact SHA-256
- an artifact binding whose path does not match its raw result field
- external entity or other unsafe XML

Only an actual integer zero exit with the exact `passed` classification,
`execution_kind=product_test_run`, exact planned argv/cwd, a current binary
artifact binding, the required L2/L3 coordinate, a current source binding,
current-run artifacts bound by run ID and real bytes,
and safe GTest XML whose exact case set matches the frozen case can return
`passed`.

For device results, the expected node comes from `case.test_data` and the
selected device golden sample, not from raw self-reporting. The masked device
ID must match `case.test_data`; any identity declared by selected device
evidence must also match. The result records the case-bound ID rather than
copying an unvalidated raw value.

## Security Boundary

- XML is parsed with `defusedxml`.
- Explicit `DOCTYPE` or `ENTITY` content is rejected before parsing.
- Artifact paths must resolve inside the current run root.
- The adapter does not import or call `subprocess`.
- Shell strings, pipelines, credentials, secrets, and unapproved device actions
  are forbidden by `implementation_rules()`.

## Resolved Context Decisions

SE retained the real CMake target `fw_gtest_smoke`. The Host configure step now
uses the existing `_HOST_SOURCE_FILE` constant to include
`cpp/examples/smoke_test.cpp` explicitly in its preconditions without changing
the target name.

The current independent test file is:

```text
tests/adapters/test_gtest_adapter.py
SHA-256 d80789f1dcb3de97904b0630c4320204bb55cc83b36e26e82d1deb16f4f539a3
92 passed in the final 274-test adapter/producer suite
```

The current production adapter hash is
`ef2c44e0325a54143dbef2696749b8723d3512a0d31cf7f854448615dfb026b8`.
Earlier hashes and 30/45/62/72-test counts are historical snapshots.
The positive Host binary/list evidence remains registration evidence only;
product execution is still `NOT_RUN`.
