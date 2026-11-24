# C13 Final-Review Test Corrections

Date: 2026-11-24

Role: C13 independent test Agent

Status: `RED`

Decision: `HOLD`

Workspace:

```text
C:\Users\Administrator\.codex\worktrees\contract-implementation\autotest-agent-workflow
```

Observed workspace HEAD at verification:

```text
cbb0355c1bf2716f7f2f854f203790bd7cb7d759
```

## Scope

Only C13 tests, C13 test documentation, the C13 baseline README, and the
review-fix RED evidence were changed. Production code, schemas, other tests,
real repositories, OpenHarmony sources, Git AI state, index, branch, HAPs,
hdc, devices, and UI execution were not changed.

No HAP build, hdc command, device access, installation, UI action, screenshot,
CV610 execution, commit, or push was performed.

## Authority

The tests follow the `Final Review Corrections` section in:

```text
docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md
```

and the findings in:

```text
.hi-super-dev/sdd/c13-final-review.md
```

The real reference shapes were taken from:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/reference/build.sh
.hi-super-dev/sdd/evidence/2026-11-24/c13/reference/reference-provenance.json
.hi-super-dev/sdd/evidence/2026-11-24/c13/reference-evidence/ActsBootstrapTest.xml
.hi-super-dev/sdd/evidence/2026-11-24/c13/reference-evidence/ui_driver_test.cpp
```

## Contract Corrections

### L3 xDevice

The only accepted L3 argv is:

```text
python -m xdevice run acts -l ActsUiTest \
  -ta class:uitestUiWindowTest#testApi9_UiWindow_getBundleName \
  -sn <validated-device-sn> -rp <run-id>
```

Tests reject `-l` plus `-tc`, `-d`, missing or wrong `-sn`, missing or wrong
`-rp`, and whole-suite-only execution. The expected result path is:

```text
reports/<run-id>/result/entry_test.xml
```

The L3 plan declares stdout, stderr, task log, result XML, build manifest, HAP
manifest, raw `dumpLayout`, and capture manifest artifacts.

### L2 OpenHarmony build

The controlled build root is an isolated copy of the bounded reference and
contains the real `build.sh` bytes. The only accepted command is:

```text
./build.sh --product-name <approved-product> --build-target ActsUiTest
```

Tests reject wrappers, `python build.sh`, `bash build.sh`, `--product`,
`--target`, `--output-root`, `--sdk-fingerprint`, parent paths, absolute path
escapes, symlink escapes, shared Git-backed roots, and logs or output outside
the current run.

HAP records are created only after the simulated post-build stage and are
carried through a build manifest. Result normalization compares run HAPs with
that build manifest.

### xDevice XML

Positive controls use the real xDevice shape:

- root `testsuites`;
- no required root `skipped` attribute;
- suite `skipped` absent or zero;
- selected case `status="run"` and `result="completed"`;
- exactly one selected case and consistent counts.

Negative controls cover root/suite skipped, disabled, ignored, unavailable,
failed status/result, failure/error/skipped children, wrong case, wrong
`test_type`, wrong device metadata, extra cases, and inconsistent counts.

### dumpLayout

The raw dump fixture is the real `attributes`/`children` object. Window bundle
observations are read from `children[].attributes.bundleName`. Run, device,
case, raw hash, query, observation, assertion, and capture time are stored only
in a separate capture manifest.

Legacy fixtures containing `completed`, `windows`, or `ui_tree` are explicit
negative controls.

### Normalization And Producer

Tests require exact protocol signatures, current route/probe JSON mappings,
golden-sample and xDevice-driver hashes, capability readiness/uniqueness,
post-build HAP provenance, approved `xdevice_result_xml` backend identity,
attempts `1..100`, observed bundle retention, and validated attachment
propagation.

Producer controls require the selected `it` body, not file-scoped markers, to
contain the UI operation and bundle assertion. Enum-only, Hilog-only,
mixed-file, import-only, and comment-only negative controls are present.
Discovery also rejects wrong Hypium version, bundle, module, build target,
HAP set, missing `AppInstallKit`, missing `uitest dumpLayout`, wrong xDevice
driver, and missing TestAbility.

## Test Inventory

| Suite | Collected |
|---|---:|
| `tests/adapters/test_hypium_adapter.py` | 233 |
| `tests/integration/test_c13_hypium_probe_adapter.py` | 26 |
| Total | 259 |

No skip, xfail, or EOF blank is present.

## Current Production RED

Command:

```powershell
.\.venv\Scripts\python.exe -B -m pytest -W error -p no:cacheprovider `
  tests/adapters/test_hypium_adapter.py `
  tests/integration/test_c13_hypium_probe_adapter.py `
  --junitxml=.hi-super-dev/sdd/evidence/2026-11-24/c13/review-fix-red/c13-259-strict.xml
```

Observed result:

| Collected | Passed | Failed | Errors | Skipped | Exit |
|---:|---:|---:|---:|---:|---:|
| 259 | 227 | 32 | 0 | 0 | 1 |

There is no collection error, setup error, missing-reference error, or
unhandled fixture exception.

## Finding Mapping

| Finding | Representative current RED | Observed cause |
|---|---|---|
| C1 | producer evidence; L3 plan tests | Producer argv still lacks `-ta`/class selection and the current run gate rejects `xdevice_result_xml` |
| C2 | two L2 positive tests | Current planner still expects preexisting HAP records and does not emit the corrected real build plan |
| C3 | four real XML positive controls | Contract is reached by the tests, but the current positive result is blocked before XML acceptance |
| C4 | L3 pass, HAP provenance, backend, source/capability tests | Current normalization is blocked at run authorization and does not implement the corrected revalidation chain |
| C5 | dump capture positive controls | Contract is frozen, but the earlier C4 block prevents an isolated C5 pass |
| I2 | five selected-`it` negatives | Current producer emits the selected node from file-scoped UI markers |
| I3 | eight discovery negatives | Current producer remains `ready` for wrong version/bundle/module/target/HAP/AppInstallKit/dumpLayout |
| I4 | protocol signature test | `probe()` still exposes an optional second `case` parameter |
| I5 | bounded-reference negatives; real-Git positive | Current reference-root classifier ignores date/provenance/local-`.git`; downstream positive remains blocked |
| M1/M2 | attempt 1, 2, and 100 positives | Current result is `blocked`, returns no verified attachments, and does not preserve the observed bundle |
| M3 | path escape controls | Current path-containment negatives pass; these controls remain in the suite to prevent regression |

The positive result currently reports:

```text
verdict = blocked
reason_code = hypium_run_authorization_missing
attachments = []
```

Because this blocker appears before XML and dump acceptance, C3/C5 are covered
by contract and positive controls but are not claimed as independently reached
in the current production run.

## Valid Positive Controls

The following controls pass against the current workspace:

- the ten frozen reference hashes;
- exact recorded `reference-provenance.json`;
- real `build.sh`, XML, and `dumpLayout` source-shape checks;
- real bounded-reference static discovery;
- real Git temporary-repository producer identity with current HEAD and stable
  status;
- match/probe selection, discovery/build/run separation, typed required inputs,
  C08 `ready` plus `missing=[]`, malformed-input safety, XXE rejection, false
  pass rejection, and path/symlink containment negatives.

## Integrity

Final test hashes are recorded after the report is written in:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/review-fix-red/test-file-hashes.json
```

RED evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/review-fix-red/c13-259-strict.log
.hi-super-dev/sdd/evidence/2026-11-24/c13/review-fix-red/c13-259-strict.xml
.hi-super-dev/sdd/evidence/2026-11-24/c13/review-fix-red/collect-only.log
.hi-super-dev/sdd/evidence/2026-11-24/c13/review-fix-red/py-compile.log
.hi-super-dev/sdd/evidence/2026-11-24/c13/review-fix-red/integrity-check.log
```

## NOT_RUN

- HAP build;
- SDK installation;
- hdc invocation;
- device connection or authorization;
- HAP installation;
- UI action;
- screenshot;
- CV610 execution;
- OpenHarmony runtime execution;
- real xDevice execution;
- C14;
- commit;
- push.
