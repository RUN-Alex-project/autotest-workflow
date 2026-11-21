# C10-C12 Final Five Independent RED Tests

Date: 2026-11-21

Status: `HISTORICAL_FINAL_FIVE_RED`

> This is the final-five RED record, not current acceptance. Current SE results
> and final hashes are maintained in
> `2026-11-21-c10-c12-adapter-verification.md`.

Role: independent test owner for the final five review findings.

## Authority And Scope

The binding inputs are:

- `docs/architecture/2026-11-21-c10-c12-second-review-fix.md`, Final Five
  Findings;
- `.hi-super-dev/sdd/c10-c12-release-review-final.md`;
- the current four adapter/integration test files.

Only these files were changed by this test owner:

- `tests/adapters/test_gtest_adapter.py`
- `tests/adapters/test_cpptestlite_adapter.py`
- `tests/adapters/test_uitest_adapter.py`
- `tests/integration/test_c10_c12_probe_adapter.py`
- this test record;
- `.hi-super-dev/sdd/c10-c12-final-five-test-report.md`;
- `evidence/2026-11-21/review-fix/final-five-red/`.

Production adapters, schemas, real source repositories, Git AI configuration,
HEAD, index, and branch were not changed. No commit or push was made.

No assertion was deleted. The four test files contain no skip or xfail marker,
use one final newline, and have no blank EOF line.

## Frozen Inputs

Production SHA-256:

| File | SHA-256 |
|---|---|
| `autotest_workflow/adapters/gtest_adapter.py` | `326adbac0fc3bbc0be4b5ed9d1a325b6f30e6c3df51b63c6753939228e300e61` |
| `autotest_workflow/adapters/cpptestlite_adapter.py` | `e028eccd9a8cde02fcc00f92ae06fb12df96cc2779b58ed564cf2ed2f5b5e698` |
| `autotest_workflow/adapters/uitest_adapter.py` | `8220a7671dfb9e91f56bfe2a553e6f0dd0faeb4b8dbad7dfbfb5a75f93988c4a` |
| `autotest_workflow/probe/repository.py` | `3edcb5e8d10d52e410357b43ecc4ad41ffb6a879a388b89166d116be784c2b4c` |

Test SHA-256:

| File | SHA-256 |
|---|---|
| `tests/adapters/test_gtest_adapter.py` | `d80789f1dcb3de97904b0630c4320204bb55cc83b36e26e82d1deb16f4f539a3` |
| `tests/adapters/test_cpptestlite_adapter.py` | `8a1cf9b5f66bc9d290509a647bf6dad6a6999fceac538e76580cae4b8592abf8` |
| `tests/adapters/test_uitest_adapter.py` | `32f92b2171574a07d85f6f1da820efb95317ff2d4e6b577d8bdce448cbcd9e9e` |
| `tests/integration/test_c10_c12_probe_adapter.py` | `7efaa5e27b5e2ee84d6b12f31fa6a0b93bef9c690d771b799656b3734da63aec` |

The same test hashes are frozen in
`evidence/2026-11-21/review-fix/final-five-red/tests.sha256`.

## Final Strict Run

Exact command source:
`evidence/2026-11-21/review-fix/final-five-red/command.txt`.

```powershell
python -m pytest -W error `
  tests/adapters/test_gtest_adapter.py `
  tests/adapters/test_cpptestlite_adapter.py `
  tests/adapters/test_uitest_adapter.py `
  tests/integration/test_c10_c12_probe_adapter.py `
  -q --tb=short `
  --basetemp=<unique-system-temp-pytest-root> `
  --junitxml=<unique-system-temp-root>/c10-c12-final-five-red.xml
```

Result:

| Suite | Tests | Passed | Failed | Errors | Skipped |
|---|---:|---:|---:|---:|---:|
| GTest adapter | 92 | 74 | 18 | 0 | 0 |
| CppTestLite adapter | 84 | 62 | 22 | 0 | 0 |
| UI adapter | 87 | 72 | 15 | 0 | 0 |
| Real producer integration | 11 | 11 | 0 | 0 | 0 |
| Total | 274 | 219 | 55 | 0 | 0 |

Pytest exit code: `1`, expected for meaningful RED.
Warning policy: `-W error`.
JUnit timestamp: `2026-11-21T13:42:14.256524+08:00`.

All 55 failures are assertion failures or explicit caught-exception failures.
There are no collection/setup errors, warnings, skips, xfails, or uncaught
`TypeError` failures.

JUnit:
`evidence/2026-11-21/review-fix/final-five-red/c10-c12-final-five-red.xml`

JUnit SHA-256:
`ab7ae9f67d515c78401d86a7b60963f852d9197f559bdfe367ecbcd0d202d9fc`

Manifest:
`evidence/2026-11-21/review-fix/final-five-red/manifest.json`

Manifest SHA-256:
`ed7f69421a08b1d0a9c629206158879aad225ae680312cbd7cb7720fbbe559e3`

## Finding Mapping

The mapping partitions all 55 failures exactly once.

| Finding | Failed tests | Observed RED |
|---|---:|---|
| 1. Native XML summary | 24 | GTest: 12. CppTestLite: 12. Root and suite `failures`, `errors`, `skipped`, and `disabled` values of 1, plus low/high contradictory `tests` counts, still reached `passed` when no failure child existed. |
| 2. Structured enum fail-closed | 26 | GTest: 6. CppTestLite: 8. UI: 12. Array/object values escaped from public `match()`/`verification_plan()` as `TypeError`, or remained eligible instead of producing a gap/empty plan/blocked result. |
| 3. UI drive-relative artifact | 3 | Runner artifact, report artifact, and result-backend artifact each accepted `C:outside/...`; `match()` returned true and planning remained available. |
| 4. Cpp planned report identity | 2 | An unplanned `reports/xdevice-report.json` and a wrong-suite `reports/result/OtherTest.xml` report binding still reached `passed`. |
| 5. Integration probe isolation | 0 | The new unique-temporary-directory control passed. Four live probes were written below `tmp_path_factory`; the historical RED probe roots were never fixture destinations. |

## Finding 1 Coverage

Both GTest and CppTestLite preserve their legal-summary positive controls.
Their new negative matrices use the exact expected case set and contain no
child `<failure>`, `<error>`, or `<skipped>` element.

Each parser is now challenged independently at root and suite scope for:

- nonzero `failures`;
- nonzero `errors`;
- nonzero `skipped`;
- nonzero `disabled`;
- declared `tests` below the actual case count;
- declared `tests` above the actual case count.

## Finding 2 Coverage

GTest array/object coverage:

- `case.target_object.kind`;
- `capability.golden_samples[*].framework`.

CppTestLite array/object coverage:

- `capability.golden_samples[*].framework`;
- `repository.git_head`.

UI array/object coverage:

- control, result, and device `availability`;
- control, result, and device `status`.

Each family is exercised through public `match()` plus
`verification_plan()` and separately through `normalize_result()`. Expected
outcomes are a typed unmatched/gap result, an empty plan, and a schema-valid
`blocked` or `not_run` result.

## Findings 3 And 4 Coverage

UI runner artifacts, report artifacts, and result-backend artifacts are checked
for all three forms:

- drive-absolute `C:/outside/...`;
- drive-relative `C:outside/...`;
- parent-escaping `../outside/...`.

The new `C:outside/...` cases are RED against the reviewed production bytes.

CppTestLite's positive raw fixture now binds both `report` and `xml` roles to
the same planned file:

`reports/result/ActsParameterTest.xml`.

`report_path` and `xml_path` are both that current-run XML path. A separate
negative fixture proves that a self-consistent but unplanned JSON report or
wrong-suite XML report cannot pass.

## Finding 5 Coverage And Evidence Policy

The integration fixture now uses a session-scoped
`tmp_path_factory.mktemp("c10-c12-final-five-probes")` directory. It asserts
that the resolved directory:

- is below pytest's session temporary base;
- is not the historical `final-review-red/probes` directory;
- is not below `.hi-super-dev/sdd/evidence`;
- is not below `evidence/`;
- contains exactly the four expected probe files.

The final strict run wrote all test artifacts to a unique system temporary
root. Only after that run completed were the JUnit, pytest output, command,
environment, probe hashes, and four probes copied once into
`final-five-red`. `copy-verification.txt` records a hash match for every
copied file. The archived RED is immutable for this wave; later GREEN runs must
use another run-specific path.

The historical `final-review-red/probes` hashes were identical before and after
the final run:

| Probe | SHA-256 |
|---|---|
| CppTestLite | `e40bc50e26df8979d728f3a679e766852f9296a915cbd764a013105a87f3b540` |
| Device | `d1e15bc641f32090135cece28b85a93028fe173fe11584801c38262d5df9adca` |
| Host | `5052dc04ea363833fa15d8f21ba7f76e72c3f5885858483bf939e159bf55d57e` |
| UI | `2bad6ddd62813bb2181f3c817b3839536e0df85afb46a15819b2ef8b2c90b519` |

The earlier review already established that the original historical RED bytes
had been overwritten before this correction wave. They cannot be truthfully
reconstructed. The current before/after files prove only that this final run
did not touch the remaining historical bytes.

## Final Archive Inventory

Final probe SHA-256:

| Probe | SHA-256 |
|---|---|
| CppTestLite | `60c999390539a8e6bfaf49950bd32f657c80ed0df1049857bb42fb033e060d00` |
| Device | `f1a5db6a3e1cc99448d2df89348f8fdf7f57c028535ba86124f4b7fb103f2a92` |
| Host | `a9ac82ccf93e1fa616eccf80fe845e5e9296fc00a6ba26afc658df40433bea6c` |
| UI | `81e7f64454ecc4ee5623959943764a7e733d7ff9d33737cfe8d02a793ff4f7c4` |

The manifest also hashes every archive artifact except `manifest.json` itself.

## Positive Controls

- Legal GTest and CppTestLite XML summaries remain green.
- CppTestLite's complete current-run result with report/XML path equality
  remains green.
- Existing adapter positives, negative controls, schema checks, and real
  producer-to-adapter tests that are outside the five contested branches
  remain green.
- The probe fixture isolation assertion is green.

## Boundaries

- No production code was fixed by this agent.
- No schema or real repository was changed.
- No commit or push was performed.
- No real L3, device, serial, ARM execution, GN/Ninja build, xDevice run, UI
  automation, screenshot capture, or screenshot acceptance was performed.
- C10-C12 remain blocked until production closes the 55 RED tests and an
  independent GREEN run uses separate immutable evidence paths.
