# C13 Second-Review Independent Tests

Date: 2026-11-24

Role: C13 second-round independent test Agent

Status: `RED`

Decision: `HOLD`

Workspace:

```text
C:\Users\Administrator\.codex\worktrees\contract-implementation\autotest-agent-workflow
```

Observed HEAD:

```text
dafcb890a4354a30a61021c2a9a47c3a49509804
```

## Scope

This round follows the latest authority:

- `docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`,
  `Second Review Corrections`;
- `.hi-super-dev/sdd/c13-final-review-v2.md`;
- the tracked reference files under `tests/fixtures/hypium/`.

Only these test surfaces were changed or created:

- `tests/adapters/test_hypium_adapter.py`;
- `tests/adapters/test_hypium_evidence.py`;
- `tests/integration/test_c13_hypium_probe_adapter.py`.

No production, schema, unrelated test, real repository, OpenHarmony source,
Git AI state, HEAD, index, or branch was changed by this test Agent. Existing
unrelated and pre-existing working-tree changes were preserved.

The C13 tracked fixtures were read without modification. Tests no longer
depend on `.hi-super-dev` paths.

No HAP build, hdc command, device access, installation, UI action, screenshot,
CV610 execution, commit, or push was performed.

## Latest Build-Root Correction

SE reported that the real server source root contains:

```text
.gn
build.sh
build/hb/main.py
build/scripts/tools_checker.py
```

and does not contain `prebuilts/`.

The tests therefore require exactly those four structural entries and
explicitly require `prebuilts/` not to be a gate. A complete server source root
is not part of a clean checkout, so positive unit fixtures construct a
controlled structural root using the tracked real `build.sh` bytes. This
validates admission and staging behavior only. It is not a real OpenHarmony
build claim.

## Test Inventory

| Suite | Collected | Passed | Failed |
|---|---:|---:|---:|
| `tests/adapters/test_hypium_adapter.py` | 277 | 256 | 21 |
| `tests/adapters/test_hypium_evidence.py` | 20 | 0 | 20 |
| `tests/integration/test_c13_hypium_probe_adapter.py` | 32 | 27 | 5 |
| Total | 329 | 283 | 46 |

JUnit reports `0 errors`, `0 skipped`, and no collection error.

## Frozen Contract

### Evidence executor

The new CLI is exercised only through:

```text
python -m autotest_workflow.adapters.hypium_evidence stage ...
python -m autotest_workflow.adapters.hypium_evidence build-manifest ...
python -m autotest_workflow.adapters.hypium_evidence capture ...
```

The tests require:

- `stage` to validate `.gn`, real `build.sh` bytes,
  `build/hb/main.py`, and `build/scripts/tools_checker.py`;
- no `prebuilts/` dependency;
- rejection of the bounded sample directory, self-made scripts, missing
  structure, and escaping symlinks;
- copying to the isolated `<run-root>/source-root`, never the real source;
- `build-manifest` to run after the build, require the build log, locate
  exactly three HAPs, compute their hashes, and write both build and HAP
  manifests;
- `capture` to read only
  `reports/<run-id>/log/task_log.log`, require the `uitest dumpLayout` marker,
  extract the raw JSON object, and write separate raw and capture manifests;
- capture manifest fields binding run ID, device ID, case, bundle, module,
  task-log path and hash, raw path and hash, and an in-run timestamp.

### Plan orchestration

The adapter plan must contain:

```text
L1 static contract
L2 stage
L2 ./build.sh --product-name <product> --build-target ActsUiTest
L2 build-manifest
L3 canonical xdevice run
L3 capture
```

Planning remains data-only. It may not execute the executor, scan a
repository, build, call hdc, or touch a device.

The canonical task log is:

```text
reports/<run-id>/log/task_log.log
```

The legacy `logs/xdevice.task.log` is a negative control only.

### Time and path binding

- `run_id` must match
  `^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$`.
- Parent paths, root/absolute paths, drive paths, separators, dot components,
  whitespace, leading punctuation, and over-length IDs are rejected before
  L3 output.
- Report roots and every L3 artifact are containment-checked under the run
  root.
- XML root `starttime`, `endtime`, `timestamp`, suite timestamp, and testcase
  timestamp must all lie inside the current run interval.
- September/November mixtures and values before/after the run are rejected.
- The captured September XML remains a static real-shape control only; it is
  never the current-run pass fixture.

### Reference identity

The tracked reference marker is content-bound at:

```text
tests/fixtures/hypium/reference/reference-provenance.json
```

It declares every reference source hash and the supporting evidence hashes.
Tests require:

- matching bytes for every declared file;
- no local `.git`;
- readiness in an arbitrary copied path when the marker and bytes match;
- rejection of a copied marker, missing file, changed file, or local Git
  directory;
- real Git identity to use the current HEAD and stable status, independently
  from the bounded no-Git reference.

### Producer and protocol

- The selected `it` body masks comments and string literals.
- A string-only UI false positive is covered explicitly.
- The producer requires the exact C13 `SOURCE_REL`.
- Duplicate node IDs become conflicting and not ready.
- `verification_plan(case)` has one parameter named `case`, with no second
  parameter and no alternate case-only planner.
- `case` carries the same single execution-context envelope used by C09-C12.

### Existing valid controls

The suite retains valid controls for matching, probing, discovery readiness,
required inputs, malformed JSON, XXE rejection, false-pass rejection,
noncanonical xdevice argv, HAP and UI path escapes, attempts, observed values,
and attachment propagation.

## Finding Mapping

| Finding | Current RED count | Evidence |
|---|---:|---|
| Evidence executor production missing | 20 | Every evidence CLI case reports only `production-missing: autotest_workflow/adapters/hypium_evidence.py does not exist` |
| CR-1 and CR-4 task-log/capture scheduling | 3 | L3 plan lacks canonical task-log, manifest, and capture chain |
| CR-2 build root, staging, post-build manifest | 7 | Planner still accepts incomplete/forged roots and omits stage/build-manifest |
| Chained L3 normalization | 9 | Positive L3 controls stop at `hypium_run_authorization_missing` before the XML/dump/timestamp/run-id chain |
| CR-6 and IM-1 reference identity | 2 | Fixture parent Git is selected instead of the content-bound marker; arbitrary copied root remains unknown |
| IM-2 string literal masking | 1 | String-only selected body emits a golden sample |
| IM-3 exact source and duplicate IDs | 2 | Alternative source still emits the node; duplicate node still emits automation |
| IM-4 protocol envelope | 2 | Method parameter is still named `context` |
| Total | 46 | `20 production-missing + 26 v2 finding failures` |

The 10 XML timestamp cases and 15 invalid `run_id` cases are present without
skip/xfail. They currently reject before isolating CR-3 or CR-5 because the
positive L3 chain is blocked earlier by CR-1/CR-2. The report does not claim
those two findings as independently observed in this dirty production state.

The current positive L3 result returns:

```text
verdict=blocked
reason_code=hypium_run_authorization_missing
```

## RED Evidence

Strict command:

```powershell
.\.venv\Scripts\python.exe -B -m pytest -W error -p no:cacheprovider `
  tests/adapters/test_hypium_adapter.py `
  tests/adapters/test_hypium_evidence.py `
  tests/integration/test_c13_hypium_probe_adapter.py `
  --junitxml=.hi-super-dev/sdd/evidence/2026-11-24/c13/second-review-red/c13-second-review-strict.xml
```

Observed JUnit:

| Tests | Passed | Failures | Errors | Skipped |
|---:|---:|---:|---:|---:|
| 329 | 283 | 46 | 0 | 0 |

Evidence directory:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/second-review-red/
```

Files:

- `c13-second-review-strict.log`;
- `c13-second-review-strict.xml`;
- `evidence-production-missing.log`;
- `evidence-production-missing.xml`;
- `junit-summary.json`;
- `failure-map.json`;
- `collect-only.log`;
- `py-compile.log`;
- `git-state.log`;
- `test-file-hashes.json`;
- `integrity-summary.json`;
- `evidence-files.sha256`.

## Test Hygiene

| File | Lines | SHA-256 |
|---|---:|---|
| `tests/adapters/test_hypium_adapter.py` | 3597 | `c77ab763c7c21c17e57dc8353752384908e71bb6364facb817f90d5acea09163` |
| `tests/adapters/test_hypium_evidence.py` | 645 | `784a7541d153be0f8846323e5a5a8007b8206fcbfeabe8875ed05671edc2e7c8` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | 1116 | `fb48723be22c4e2599a9b7766f5b85398fd4899b6df7dbad79ba4d885ae17151` |

Additional checks:

- `py_compile` exit code: `0`;
- collected tests: `329`;
- skip/xfail markers: `0`;
- `.hi-super-dev` test dependencies: `0`;
- EOF blank files: `0`;
- evidence-only result: `20 failed`, all `production-missing`;
- real reference provenance SHA-256:
  `a35fde2a98fe9827a67403e9a45273effea80c8279c49b643baac60fd3e269e0`.

## Execution Status

| Activity | Status |
|---|---|
| Unit/integration contract tests | `RUN` |
| Real HAP build | `NOT_RUN` |
| SDK installation | `NOT_RUN` |
| hdc command | `NOT_RUN` |
| Device connection/authorization | `NOT_RUN` |
| HAP installation | `NOT_RUN` |
| xDevice execution | `NOT_RUN` |
| UI action | `NOT_RUN` |
| Screenshot | `NOT_RUN` |
| OpenHarmony/CV610 runtime | `NOT_RUN` |

## Conclusion

The revised tests are RED for the expected reasons and contain no hidden
fixture dependency in `.hi-super-dev`. The response is `HOLD` until the
evidence executor exists, the planner schedules the controlled chain, the
content-bound reference is authoritative, the producer ambiguity/string cases
are closed, and the protocol parameter/envelope matches C09-C12.
