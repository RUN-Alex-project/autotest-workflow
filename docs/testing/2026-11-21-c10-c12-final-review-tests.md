# C10-C12 Final Review Independent RED Tests

Date: 2026-11-21

Status: `HISTORICAL_FINAL_REVIEW_RED`

> This is the final correction wave's RED record, not current acceptance.
> Current SE results and exact production/test/JUnit hashes are in
> `2026-11-21-c10-c12-adapter-verification.md`.

Role: independent test owner for the C10-C12 final-review correction wave.

## Authority And Scope

The binding authority is the `Final Review Correction Addendum` in
`docs/architecture/2026-11-21-c10-c12-second-review-fix.md`.
The final findings are recorded in
`.hi-super-dev/sdd/c10-c12-final-release-review.md`.

This record supersedes earlier test counts for exact-byte acceptance. The old
165-test RED and GREEN records remain historical because they predate the final
fixture and integration-test corrections.

Only the three adapter tests, the real-producer integration test, this test
record, the final test report, and the `final-review-red` evidence directory
were changed. Production adapters, schemas, source repositories, Git
configuration, HEAD, index, and branch were not modified.

No real device, ARM binary, GN/Ninja build, xDevice run, serial operation, UI
operation, or screenshot capture was executed. Real L3 remains `NOT_RUN`.

## Frozen Inputs

Production HEAD:
`61cf113c5c15a31cd37c13db2d17628f172a532d`

Production SHA-256:

| File | SHA-256 |
|---|---|
| `autotest_workflow/adapters/gtest_adapter.py` | `12eab7bfdb028ee3e8632713d8ceaae2f8e1febaaf8c982b96c5440f52f67219` |
| `autotest_workflow/adapters/cpptestlite_adapter.py` | `0fe2ef063b818c9481824485ac93491a17930bb22fe469be6a58c2862d49f3d0` |
| `autotest_workflow/adapters/uitest_adapter.py` | `5c7bcc0a2b033e0832ceba8c8ef80f9be3a0a1b93febc00ac4512e1685ee33ce` |
| `autotest_workflow/probe/repository.py` | `4ad5eced9ca3ea6555e47ccceb71fc0e2504ffd97b1564be452a1303f4dd1ff4` |

Test SHA-256:

| File | SHA-256 |
|---|---|
| `tests/adapters/test_gtest_adapter.py` | `5b3e5c718f73be1c4ec5f59483e0cc4c37d4b9e5c9364f512ba5e0c370af8e70` |
| `tests/adapters/test_cpptestlite_adapter.py` | `2c18a9ce07fc9354e6769bdaca2f9fae0926ad8af5a41e5720d62d963f17a722` |
| `tests/adapters/test_uitest_adapter.py` | `3276a40d9b31762acbc09edadb3a18d6314368788956ae88d9698e2ad271ea59` |
| `tests/integration/test_c10_c12_probe_adapter.py` | `00ff1463b7b41c9856447d7784ab2c6504e8375363b7672da4742d9c700f2037` |

All four files parse as Python, contain no trailing whitespace, end with one
newline, and do not contain an EOF blank line.

## Final Strict Run

Command:

```powershell
python -m pytest -W error `
  tests/adapters/test_gtest_adapter.py `
  tests/adapters/test_cpptestlite_adapter.py `
  tests/adapters/test_uitest_adapter.py `
  tests/integration/test_c10_c12_probe_adapter.py `
  -q `
  --junitxml=.hi-super-dev/sdd/evidence/2026-11-21/review-fix/final-review-red/c10-c12-final-review-red.xml
```

Result:

| Suite | Tests | Passed | Failed | Error | Skipped |
|---|---:|---:|---:|---:|---:|
| GTest adapter | 72 | 59 | 13 | 0 | 0 |
| CppTestLite adapter | 62 | 45 | 17 | 0 | 0 |
| UI adapter | 58 | 42 | 16 | 0 | 0 |
| Real producer integration | 10 | 4 | 6 | 0 | 0 |
| Total | 202 | 150 | 52 | 0 | 0 |

JUnit:
`.hi-super-dev/sdd/evidence/2026-11-21/review-fix/final-review-red/c10-c12-final-review-red.xml`

JUnit SHA-256:
`49eb31176158ea8d25ff75d5532dc901f0b2e22daea270680576e4063dbbc99b`

JUnit timestamp: `2026-11-21T12:45:54.707326+08:00`.

All 52 failures are assertions. There are no collection errors, fixture errors,
`TypeError` escapes, uncaught warnings, skips, or xfails.

## Finding Mapping

Each failed testcase has one primary finding mapping. Overlapping contracts are
named explicitly, so the total remains 52.

| Finding | Failed tests | Covered behavior and current RED |
|---|---:|---|
| `C-01` | 4 | Real GTest device and CppTestLite remain `skeleton`; GTest selects `bootstrap.sh`; CppTestLite emits `python cpp_driver_lite.py` instead of the real xDevice CLI. |
| `C-02` / `I-04` | 7 | GTest device source samples are converted into `build-arm/bin/<source>.cpp`; mixed sample sources are accepted; the corrected device positive is blocked; the real producer-to-plan path is empty. |
| `C-03` | 6 | Positive and bypass controls for `deterministic_screenshot`, `screenshot_hash`, and `visual_hash` show that a non-tree assertion source can replace the mandatory control tree. |
| `C-04` | 18 | Unknown/empty `execution_kind`, contradictory `failure_class`, and filtered null/object/array/empty-string argv elements can still reach passed in GTest, CppTestLite, and UI. |
| `I-01` | 1 | A UI sample with `case_id` but no `node_id` still enters `match()`, plan generation, and result passing. |
| `I-02` | 1 | UI plan argv retains the relative `{runner_path}` contract instead of resolving the repository runner to an absolute read-only path. |
| `I-03` | 4 | Runner and result-backend plan artifacts accept absolute and `..` paths. |
| `I-05` | 11 | The real no-Git producer shape cannot reach a ready plan; related Cpp plan, XML, binary-binding, run-ID, and hash positive controls are blocked by the same no-Git gate. |

`I-06` and `I-07` are SE final-evidence and documentation actions. They are not
represented as synthetic pytest cases.

## Fixture Corrections

### GTest Device

- Device `golden_samples.relative_path` now identifies
  `cases_gtest/audio_interface_test.cpp`, never the ARM binary.
- All device samples use the same real source path and SHA-256.
- The planned binary name comes from `target_object.identifier` and maps to
  `build-arm/bin/audio_interface_test`.
- The controlled static entry is `scripts/build-gtest.sh`, not
  `scripts/bootstrap.sh`.
- A mixed-source mutation uses another real GTest source file, so fail-closed
  behavior is tested without a missing-file shortcut.

### CppTestLite No-Git

- The fixture mirrors the live producer:
  `git_available=false`, JSON `null` `git_head` and `branch`, `dirty=false`, and
  the current `70d8773a...` status digest.
- Current/case identity uses only `UNKNOWN-REFERENCE-SOURCES-NO-GIT`; no commit
  hash is fabricated.
- A separate controlled legacy sentinel context is used only to isolate C-04
  metadata and argv result-gate tests from the upstream no-Git plan failure.

### UI

- Ready UI samples now require exact `node_id`; a case-only sample is rejected
  at match, plan, and result levels.
- Every result carries an independent current JSON `control_tree` with path,
  current SHA-256, and run ID.
- Each control evidence path must equal that tree path and each control locator
  must exist in that tree.
- `deterministic_screenshot`, `screenshot_hash`, and `visual_hash` are assertion
  sources only. They have positive and negative control-tree tests.
- The runner fixture uses `{runner_path}` and requires the plan to substitute
  the real repository script as an absolute path.
- Runner and result-backend artifacts exercise valid paths, absolute paths, and
  `..` escape paths.

## Positive Controls

- The GTest Host four-step configure/build/list/product-run plan remains green.
- The GTest Host product result remains green.
- The existing controlled Cpp result positive remains a valid baseline before
  each C-04 mutation in the isolated legacy-sentinel context.
- The UI accessibility-tree ready plan and result remain green.
- Every malformed-argv test first proves the unmodified controlled raw result
  passes before adding the invalid element.
- The real GTest Host producer remains ready.
- The real UI producer remains a truthful `skeleton`/capability gap.

## Live Probe Evidence

The integration fixture called the public `probe_repository()` on the read-only
Host, device, OpenHarmony, and UI repositories. It did not copy old SE probe
JSON into a new DTO.

| Probe | Status | SHA-256 |
|---|---|---|
| `host-probe.json` | `ready` | `f65ba331dd2f1b9e32b4a77c4fe47df4dc13ab92edb7b7c780dd80ea6d6f7136` |
| `device-probe.json` | `skeleton` | `9b1673e92c92ccc001268c3f31c146e6a002da9246944695e2480d13698cd9ca` |
| `cpptestlite-probe.json` | `skeleton` | `81795c16f3c07228bf8df5c3a78d6b25bfdfeb7b954ff73dee2425aba9becae7` |
| `uitest-probe.json` | `skeleton` | `c8ca5129e67dec3ae9207567c1ee2b6db371cbd0fc1fb6061d715d08ba2c1fd9` |

## Boundaries

- No production change was made by this test owner.
- No assertion was deleted, skipped, xfailed, or weakened.
- No commit or push was performed.
- Real GTest device execution, ARM build, CppTestLite GN/Ninja/xDevice, UI
  automation, serial access, screenshots, and device L3 remain `NOT_RUN`.

C10-C12 remain on `HOLD` until the production owner closes the mapped RED cases,
SE reruns the strict exact-byte gates, and the SE-owned `I-06`/`I-07` records
are updated.
