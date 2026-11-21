# C10-C12 review-fix independent tests

Status: `HISTORICAL_REVIEW_RED_SUPERSEDED`

> Historical record: the 89/27 result and production hashes below apply only to
> the explicitly listed pre-fix snapshot. They are not the current delivery.
> Subsequent RED/GREEN waves are recorded in
> `2026-11-21-c10-c12-second-review-tests.md` and
> `2026-11-21-c10-c12-final-review-tests.md`. Do not use this document as
> current acceptance evidence.

Date: 2026-11-21

## Scope

At its creation, this record superseded the earlier independent-test inventory
for that snapshot only. The old RED records and the later 85-test JUnit stay
unchanged as history.

The old `final-audit.json` also stays unchanged. Its legacy
`test_hashes_current: true` is historical, not a current review-fix claim.

The independent test owner changed only:

- `tests/adapters/test_gtest_adapter.py`
- `tests/adapters/test_cpptestlite_adapter.py`
- `tests/adapters/test_uitest_adapter.py`
- this test record
- `.hi-super-dev/sdd/c10-c12-review-fix-test-report.md`
- `.hi-super-dev/sdd/evidence/2026-11-21/review-fix/`

No production adapter, schema, real repository, Git AI configuration, commit,
or push was changed.

## Historical production snapshot

Repository HEAD:
`61cf113c5c15a31cd37c13db2d17628f172a532d`

Production adapter hashes:

| Adapter | Lines | SHA-256 |
|---|---:|---|
| `autotest_workflow/adapters/gtest_adapter.py` | 1932 | `fe0d6d4b140e3e598a8374ddc2f353de7ef976d9de3b011707c1a5c28f65b3b8` |
| `autotest_workflow/adapters/cpptestlite_adapter.py` | 1874 | `db065b10fce872601d9433b6ca6f5ca3dfdfd6b20bf1960ca88a8c5f1fa9e06d` |
| `autotest_workflow/adapters/uitest_adapter.py` | 1896 | `8c4db0712999e869468132c468ca0a0e58129aba8ec9970206730d158888cf1d` |

Test environment: Python `3.14.3`, pytest `8.4.2`, Windows.

## Test inventory

| Suite | Cases | Passed | Failed |
|---|---:|---:|---:|
| GTest | 45 | 32 | 13 |
| CppTestLite | 41 | 32 | 9 |
| UI | 30 | 25 | 5 |
| Total | 116 | 89 | 27 |

There were no errors or skips.

Current test hashes:

| Test file | Lines | SHA-256 |
|---|---:|---|
| `tests/adapters/test_gtest_adapter.py` | 1679 | `5e4c84b9c403280608919e9326ca4dab152b2ce6e80ad9992cc7d4ca68b3de42` |
| `tests/adapters/test_cpptestlite_adapter.py` | 1412 | `819ef54394b9595ec5a935b97ce6401f97d1019acf698fe1129ca34b53e9aa6d` |
| `tests/adapters/test_uitest_adapter.py` | 1742 | `d447e0bb3df582a6640ec952ddc936f1d2d3ae7ec1555bdfdad93fc63b4bd062` |

## Evidence contract exercised by the tests

Current-run evidence uses `execution_evidence.artifact_bindings` entries:

```json
{
  "role": "stdout",
  "path": "logs/gtest.stdout.log",
  "sha256": "<actual lowercase SHA-256>",
  "run_id": "<current run ID>"
}
```

The required role set is:

- GTest and CppTestLite: `stdout`, `stderr`, `xml`, `report`
- UI: `stdout`, `stderr`, `report`, plus each declared attachment role

The binding path must identify the file named by the corresponding raw result
field. Each hash must be recomputed from current bytes. Every binding run ID
must equal `execution_evidence.run_id`.

## Positive controls

These pass against current production:

- complete Host GTest XML with integer zero;
- complete GTest device result with matching case, device, and XML;
- complete CppTestLite device/xDevice result with exact `VALID_XML`;
- fully ready UI capability backed by real files, a matching route, a
  non-empty plan, and a structurally complete UI result.

The UI ready control is a test-controlled repository fixture. It validates the
generic adapter mechanics; it does not claim that the real `TC_GUI_034` scene
has a UI backend.

## Review RED groups

GTest:

- Host configure `-S` resolves to the repository root instead of `<root>/cpp`.
- Device L3 `--binary` resolves to the pre-existing repository ARM binary
  instead of the L2 current-run artifact.
- Missing, `None`, string `"0"`, boolean `True`, and unknown classifications
  can reach `passed`; integer zero is not required.
- Wrong device node and wrong device ID can independently reach `passed`.
- Removing individual SHA-256 fields still permits plans; exact loopholes are
  recorded in `review-red-summary.json`.
- Artifact run IDs and declared/missing/actual hashes are ignored.

CppTestLite:

- The same invalid exit/classification cases reach `passed`.
- Wrong device ID reaches `passed`.
- Individual record SHA-256 removal is insufficient.
- Artifact run IDs and declared/missing/actual hashes are ignored.

UI:

- Missing files, wrong file digests, and a config-only hash still produce a
  ready match and a non-empty plan.
- Runner, argv, control, result, assertion, report schema, and device mismatches
  can still pass.
- Artifact and attachment run IDs and hashes are ignored.
- Serial `pytest_serial_cpu_probe` plus `ui_assertion_failed` returns
  `test_failed` before the serial gate instead of `not_run` or `blocked`.

## Evidence

All current evidence is under
`.hi-super-dev/sdd/evidence/2026-11-21/review-fix/`.

Key records:

- `collect-only.txt`
- `gtest-review-red.txt` / `.xml`
- `cpptestlite-review-red.txt` / `.xml`
- `uitest-review-red.txt` / `.xml`
- `junit-summary.json`
- `failure-groups.json`
- `review-red-summary.json`
- `test-file-hashes.json`
- `production-file-hashes.json`
- `source-evidence.json`
- `old-evidence-supersession.md`

## NOT_RUN

- Host CMake configure/build/product execution.
- GTest ARM execution on a device.
- OpenHarmony GN/Ninja cross-build and xDevice execution.
- Serial, UI, screenshot, or device action for `TC_GUI_034`.
- Full `tests/contracts` collection or execution.

No build or product/device pass is claimed by this RED record.
