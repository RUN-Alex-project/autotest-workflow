# C13 Hypium adapter independent tests

Status: `RED`

Date: 2026-11-24

Contract correction: the current contract now requires `support_status=ready`
with `missing=[]`. The six later build/run input codes remain required in
`readiness.build/run.reason_codes` and `required_inputs()`. The original RED
evidence was preserved, and this report's current contract was corrected in
place after the C08 compatibility issue was identified. See
`.hi-super-dev/sdd/c13-test-contract-correction.md`.

Literal correction: the integration test previously expected the misspelled
`actsuittest` / `actsuittestentry`; those values were corrected to
`actsuitest` / `actsuitestentry` after SE confirmed the real `BUILD.gn` targets
are `ActsUiTest` / `ActsUiTestEntry`. The original RED history below remains
unchanged. The initial follow-up strict 135-test run reached 134 passed and 1
failed at the separate line-351 literal `openharmony/testrunner`; after SE
authorized that correction, it was changed to `openharmonytestrunner` and the
final strict run passed all 135 tests. See
`.hi-super-dev/sdd/c13-test-literal-correction.md`.

## Scope

This record covers C13 only. No C14 work was performed.

The independent tests freeze:

- the real public producer path from
  `test/xts/acts/testfwk/uitest` to a `hypium_ui` capability;
- direct consumption of that producer output by `HypiumAdapter.probe()`;
- the six-method adapter protocol;
- discovery, build, and run readiness separation;
- stable required-input codes;
- data-only L1/L2 build planning;
- gated L3 planning;
- exact result coordinates and current evidence bindings;
- safe JUnit and `dumpLayout` result checks;
- malformed input and false-pass rejection.

Production code, schemas, real repositories, OpenHarmony source, Git AI,
HEAD/index/branch, and existing tests were not changed.

## Real input

Reference root:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/reference/
```

Original `test/xts/acts` revision:

```text
37cc613a2dfb0d5517bd03f9483f767d6f5eddea
```

Local execution identity:

```text
UNKNOWN-REFERENCE-SOURCES-NO-GIT
```

Case:

```text
uitestUiWindowTest#testApi9_UiWindow_getBundleName
```

The source uses `Driver.create()`, `findWindow`, `getBundleName()`, and an
assertion that the observed bundle is `com.uitestScene.acts`. The reference
also contains the real `@ohos/hypium` `1.0.11` dependency, `entry_test` module,
`TestAbility`, `OpenHarmonyTestRunner`, `OHJSUnitTest`, and xDevice
`oh_jsunit_driver.py`.

The frozen file hashes are recorded in
[`pilots/hypium-baseline/README.md`](pilots/hypium-baseline/README.md).

## Test inventory

| Suite | Collected cases | Purpose |
|---|---:|---|
| `tests/adapters/test_hypium_adapter.py` | 131 | Protocol, matching, probing, readiness, planning, result normalization, negative controls |
| `tests/integration/test_c13_hypium_probe_adapter.py` | 4 | Real reference signature, real producer contract, producer evidence, producer-to-adapter integration |

Total collected cases: `135`.

The adapter suite uses the real adapter class if present. The integration suite
passes the actual `probe_repository(...)` result directly to
`HypiumAdapter.probe()`; it does not copy producer fields into a second
synthetic DTO.

Controlled positive fixtures are limited to build and L3 mechanics. They create
temporary HAP bytes, a safe JUnit fixture, and a current `dumpLayout` fixture.
They are not described as a real OpenHarmony build or device acceptance.

## RED results

The results below are the preserved original RED history. They were not
overwritten by the later `ready` plus `missing=[]` contract correction.

### Real producer

Command scope: the three producer/control cases, excluding the case that
requires the absent adapter.

| Result | Count |
|---|---:|
| Passed | 1 |
| Failed | 2 |
| Errors | 0 |
| Skipped | 0 |
| Deselected | 1 |

The positive control passed. The two producer contract tests failed:

1. The reference copy inherited the outer workspace Git metadata instead of
   using `UNKNOWN-REFERENCE-SOURCES-NO-GIT`.
2. The capability lacked the real xDevice driver record and the expected
   Hypium UI execution evidence.

Evidence:

- [`producer-red.txt`](../../.hi-super-dev/sdd/evidence/2026-11-24/c13/red/producer-red.txt)
- [`producer-red.xml`](../../.hi-super-dev/sdd/evidence/2026-11-24/c13/red/producer-red.xml)

### Missing adapter

The adapter file did not exist:

```text
autotest_workflow/adapters/hypium_adapter.py
```

The adapter suite result was:

| Result | Count |
|---|---:|
| Passed | 0 |
| Failed | 0 |
| Setup errors | 131 |
| Skipped | 0 |

Every setup error had the same pre-body reason:

```text
production-missing: autotest_workflow/adapters/hypium_adapter.py does not exist
```

There was no collection error, missing real-input fixture, import dependency
error, or unrelated implementation failure.

Evidence:

- [`adapter-red.txt`](../../.hi-super-dev/sdd/evidence/2026-11-24/c13/red/adapter-red.txt)
- [`adapter-red.xml`](../../.hi-super-dev/sdd/evidence/2026-11-24/c13/red/adapter-red.xml)

The producer-to-adapter integration case was then run alone. It produced one
setup error for the same missing production file:

- [`integration-adapter-red.txt`](../../.hi-super-dev/sdd/evidence/2026-11-24/c13/red/integration-adapter-red.txt)
- [`integration-adapter-red.xml`](../../.hi-super-dev/sdd/evidence/2026-11-24/c13/red/integration-adapter-red.xml)

Collection evidence:

- [`collect-only.txt`](../../.hi-super-dev/sdd/evidence/2026-11-24/c13/red/collect-only.txt)

## Forward contract

### Producer

The real producer must emit exactly one `hypium_ui` capability with:

- static discovery `ready`;
- build and run readiness `not_ready`;
- exact node
  `uitestUiWindowTest#testApi9_UiWindow_getBundleName`;
- real source, `@ohos/hypium` `1.0.11`, `entry_test`, `TestAbility`,
  `OpenHarmonyTestRunner`, `BUILD.gn`, `Test.json`, `OHJSUnitTest`, and
  xDevice driver evidence;
- each evidence file bound to its own current SHA-256;
- no fabricated local Git revision.

### Adapter six-method protocol

The adapter must implement:

```text
match(case, repository)
probe(repository)
required_inputs(case)
implementation_rules()
verification_plan(context)
normalize_result(raw)
```

`probe()` returns one matching capability by deep copy. Planning must not scan
a repository, import an OpenHarmony module, invoke a subprocess, build,
install, or query hdc/device state.

### Readiness and planning

Discovery readiness remains separate from build and run readiness.

Because C08 downgrades a `ready` capability to `unknown` when `missing` is
non-empty, the corrected C13 contract requires:

```text
support_status = ready
missing = []
```

The six later build/run inputs are not discovery-missing evidence. They remain
in `readiness.build/run.reason_codes` and in `required_inputs()`.

The stable input codes are:

```text
hypium_product_sdk
hypium_signing_permission_config
hypium_build_artifacts
hypium_device
hypium_hdc_transport
hypium_result_backend
```

No planning step is emitted when required product/SDK/signing inputs are
missing. Approved build inputs may produce data-only L1/L2 steps. L3 appears
only with an authorized device, hdc transport, current HAP bytes, result
backend, and the report path:

```text
reports/result/entry_test.xml
```

### Result normalization

A UI pass requires all of:

- `L3`, `native`, `single`, and a valid attempt;
- `execution_kind = hypium_ui_automation`;
- integer exit code zero;
- the exact case, bundle, module, Hypium version, product, device, and runner;
- three current HAP byte sets bound to the current run;
- current design, test-case, probe, route, and repository identity bindings;
- safe JUnit containing exactly the selected case without
  failures/errors/skips/disabled entries and with consistent counts;
- completed asynchronous execution evidence;
- current `dumpLayout` evidence for the selected case, device, bundle, run, and
  window query/assertion;
- valid timestamps and environment fingerprint.

Malformed JSON types return a schema-shaped blocked/not-run result instead of
raising. Stale hashes, wrong identifiers, wrong artifacts, malformed XML,
incomplete async execution, missing UI tree evidence, build success, console
output, screenshots, and self-reported pass fields cannot produce `passed`.

## Test-file hygiene

| File | Lines | SHA-256 | EOF blank | Skip/Xfail |
|---|---:|---|---|---|
| `tests/adapters/test_hypium_adapter.py` | 1928 | `337b8abb44f03bd92f9cabb22c37f9124759c1685615462517c3c1798484f0a6` | No | No |
| `tests/integration/test_c13_hypium_probe_adapter.py` | 431 | `e5574b733a6cdadb92ac6a26b67f85fc35d1a696f7215e213a082fba3aebf75a` | No | No |

Both files end with exactly one newline byte and contain no skip or xfail
markers. Both pass `python -m py_compile`.

## NOT_RUN boundary

The following were not run:

- HAP build;
- SDK installation;
- hdc invocation;
- device connection or authorization;
- HAP installation;
- UI action;
- screenshot;
- CV610 execution;
- OpenHarmony runtime execution;
- C14 implementation;
- GREEN implementation or final acceptance.

The controlled build and L3 fixtures validate adapter mechanics only. They are
not real OpenHarmony product, device, or UI acceptance evidence.
