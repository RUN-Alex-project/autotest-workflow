# C10-C12 Second Review Correction Design

Date: 2026-11-21

Status: `READY_TO_COMMIT_LOCAL_STATIC_CONTRACT`

## Purpose

This is a correction wave inside C10-C12, not a new roadmap group. The first
review-fix closed the original findings, but the final independent review found
additional producer/consumer and result-evidence defects. C10-C12 remain
uncommitted and unpublished.

The binding inputs are:

- `docs/hi-super-dev/plans/2026-11-21-c10-c12-adapter-group.md`;
- `.hi-super-dev/sdd/c10-c12-final-review.md`;
- `.hi-super-dev/sdd/c10-c12-se-independent-review.md`;
- the real read-only probe snapshots under
  `.hi-super-dev/sdd/evidence/2026-11-21/review-fix/se-second-review/`.

## Review Disposition

| Finding | SE disposition |
|---|---|
| C-01 producer/consumer DTO | Accept. Test real C07 output with the adapters. Make the smallest C07 GTest/CppTestLite producer corrections; do not change schemas or pretend missing device evidence is ready. |
| C-02 planned artifact paths | Accept. Use the real GTest CMake output. Do not invent a CppTestLite GN output path; bind the executor-supplied suite artifact explicitly. Use xDevice `reports/result/<suite>.xml`. |
| C-03 non-passed classification | Accept. Only exact string `passed` can enter either native pass gate. |
| C-04 CppTestLite XML identity | Accept. Separate build target `ActsParameterTest` from GTest fixture `ParameterTest`. |
| C-05 invocation and product binding | Accept. Bind raw argv/cwd to the planned execution step and bind the current L2 binary/suite bytes. |
| C-06 UI control evidence | Accept. Every control result requires current UI-tree evidence and a locator present in that tree. |
| I-01 result levels | Accept. Host GTest pass is L2; device GTest/CppTestLite pass is L3. |
| I-02 malformed JSON types | Accept. Enum-like values must fail closed without `TypeError` or other escapes. |
| I-03 UI serial match | Accept. `match()` must apply serial and case-specific evidence gates. |
| I-04 UI anonymous sample | Accept. Require an exact sample node match; a declared case ID must also match. |
| I-05 UI report path | Accept. Report artifacts must be safe run-relative paths and equal the actual raw report. |
| I-06 nested UI provenance | Accept. An invalid nested declaration cannot fall back to a valid parent record. |
| I-07 multiple GTest device nodes | Accept only because the real `ontarget.py` supports repeated `--case`. Use exact sample/case sets and repeated case arguments; do not invent another CLI. |
| I-08 historical RED document | Accept as an SE documentation action. Preserve RED bytes and add an explicit superseded header plus current GREEN links after verification. |
| M-01 serial substring matching | Accept as a bounded UI correction. Match normalized complete tokens/known enum values, not arbitrary substrings. |

Additional SE finding: the existing GTest device plan uses `--device` and
`--device-path`, which the real `fw_gtest_driver.ontarget` parser does not
provide. The correction must use the actual parser contract. Missing serial,
NFS, device authorization, or run inputs remain blocking inputs.

Additional SE strict-gate finding: rerunning the independent RED suite with
`-W error` produced 105 passed, 59 failed, and one setup error caused by
`ResourceWarning` from unclosed subprocess reader pipes in C07 `_run_git`.
The independent agent's non-strict run was 105 passed, 60 failed, zero errors.
Both records are valid for their respective warning gates. The production
correction must close process resources; the final integration gate uses
`-W error`, so this warning cannot be hidden or downgraded.

## Producer To Adapter Contract

No schema version or schema shape changes are authorized.

### GTest Host

The real `test-fw-gtest` probe has the two smoke nodes and a real build entry,
but currently reports `skeleton` because it incorrectly requires unrelated
product implementation source in a test-framework repository. C07 may use the
selected test source/configuration as automation implementation evidence, as
the existing pytest assessment already does. Host ready still requires real
sample, build/configuration, and execution-entry evidence.

The adapter must accept the real generic GTest sample form
`<relative source>::<Suite>.<Case>` and derive the canonical GTest node
`<Suite>.<Case>`. It must not require test-only synthetic fields when the same
fact is already present in the generic probe record.

The integration test must call the public C07 producer on the real read-only
Host repository and pass its actual capability to the adapter. It must prove
the selected samples, source hashes, and planned Host configure/build/list/run
chain without executing a product test.

### GTest Device

The real device source/build evidence may support static generation and
cross-build planning, but a missing on-target runner, serial, NFS, or device
declaration must remain an explicit gap. No integration test may manufacture
those missing facts and call the real repository ready.

The controlled ready fixture may represent a complete future context. Its
execution command must be valid for the real `ontarget.py`: use repeated
`--case`, plus approved `--serial`, `--nfs-dir`, `--nfs-mount`, and `--run-id`
inputs. Do not use unsupported `--device` or `--device-path` arguments.

### CppTestLite

C07 must identify real `HWTEST_F` nodes, including fixture and case identity,
and recognize the real `cpp_driver_lite.py` entry. Preferred design nodes must
select `ParameterTest.cpp`, not an unrelated first HILog sample. The xDevice
driver, `Test.json` product/device declaration, source, and BUILD.gn records
must retain their own current hashes.

The real source tree has no Git metadata. Keep
`UNKNOWN-REFERENCE-SOURCES-NO-GIT`; do not invent a revision.

### Generic UI

The real `TC_GUI_034` probe remains `skeleton`/`capability_gap`. No C07 UI
backend synthesis is authorized. Controlled ready UI fixtures are valid only
for generic adapter mechanics.

## Build And Invocation Contract

### GTest Host

The plan contains data-only steps for configure, build, list-tests, and product
run. Configure uses `<repository>/cpp`; build uses the controlled
`build-host`; list-tests remains registration only.

The product-run step uses the actual built executable with an explicit GTest
filter for exactly `SmokeTest.FixtureRuns` and `SmokeTest.StringContains` and
an XML output below the current run root. A Host pass requires raw level L2,
raw argv/cwd equal to this run step, and the current binary binding.

### GTest Device

`add_embedded_test()` sets `RUNTIME_OUTPUT_DIRECTORY` to
`${CMAKE_BINARY_DIR}/bin`. The current L2 binary is therefore
`<run_root>/build-arm/bin/<binary>`. L2 declares that exact artifact and L3
passes the same path to `--binary`. No implicit copy to `artifacts/` remains.

The pass gate requires raw level L3, exact planned argv/cwd, exact case set,
and a `binary` artifact binding with current run ID, raw path, and recomputed
SHA-256. The binary is not executed on Windows.

### CppTestLite

The GN output directory is not proof of the executable's final path. Do not
declare `artifacts/cpptestlite/<suite>` as though Ninja guaranteed it. The
executor must supply the actual current L2 suite artifact as a run-local
`suite_binary` binding with path, SHA-256, run ID, and build target.

The xDevice result contract uses `reports/result/<suite>.xml`, matching
`CppTestLiteDriver.merge_xml()` and `set_file_name()`. Raw argv/cwd must match
the planned xDevice step. A pass requires L3 and current suite-binary bytes.

## Result And UI Hardening

- Native `passed` requires exact string classification `passed`;
  `malformed_xml`, `device_unavailable`, unknown values, arrays, and objects
  cannot enter the pass gate.
- All enum-like raw values are type-checked before set membership. Malformed
  JSON-shaped values return schema-shaped `blocked`/`not_run`, not exceptions.
- CppTestLite `case.test_data` carries `xml_fixture_name=ParameterTest`; the
  selected source/sample must bind that fixture. Expected XML nodes are
  `ParameterTest.<known case>`, not `ActsParameterTest.<known case>`.
- UI serial/case gates apply in `match()` as well as planning/normalization.
- UI sample node identity is mandatory; a supplied case identity must agree.
- UI runner report artifacts are relative, non-escaping run paths. The raw
  runner declaration and actual `report_path` must resolve to the same file.
- A nested UI provenance declaration, when present, must itself be complete
  and valid. Parent provenance is inherited only when nested path/hash are
  both absent.
- Every UI control result requires `evidence_path` equal to the selected
  current UI result source. Its locator must exist in that same UI tree.
- Serial proxy detection uses known normalized values/tokens, not arbitrary
  substring matching.

## Required RED To GREEN Evidence

The independent test owner writes tests first and records fresh RED against
the current production hashes. Coverage includes every accepted finding,
positive controls, real producer-to-adapter inputs, real static CMake/xDevice
rules, malformed JSON types, and multi-node repeated `--case` planning.

The production owner then makes the minimal corrections. Production write
scope is limited to:

- `autotest_workflow/adapters/gtest_adapter.py`;
- `autotest_workflow/adapters/cpptestlite_adapter.py`;
- `autotest_workflow/adapters/uitest_adapter.py`;
- `autotest_workflow/probe/repository.py` for C-01 only.

Tests and test evidence remain with the independent test owner. SE owns this
design, review records, final acceptance, and recovery ledger.

Final gates:

1. New review tests demonstrate meaningful RED before production changes.
2. All three adapter suites and the new producer integration tests pass with
   warnings treated as errors.
3. Existing C07 pure/boundary/schema tests and C08 71-test regression pass.
4. Python compile and `git diff --check` pass on the final bytes.
5. SE performs final review and records current production/test/JUnit hashes.
6. Real ARM, GN/Ninja, xDevice, serial, UI, screenshot, and device L3 remain
   `NOT_RUN` unless separately authorized and actually observed.

No commit or push is allowed while any accepted Critical/Important finding is
open. C13-C15 are outside this correction wave.

## Final Review Correction Addendum

The final release review is
`.hi-super-dev/sdd/c10-c12-final-release-review.md`. Its Critical/Important
findings are accepted with the following binding clarifications.

### Static Ready Is Not Device Authorization

C07 `ready` means only that implementation, one or two samples, and a
supported static argv/cwd entry are present. Runtime availability remains
separate and may be `not_verified`. Device authorization, serial, NFS, and L3
results belong to adapter inputs and evidence gates, not C07 static `missing`.

Remove unconditional non-Host GTest and CppTestLite gap forcing. Restore
evidence-based static ready for both Host and device.

- GTest device must select the real `scripts/build-gtest.sh` entry rather than
  the dependency-install-only `bootstrap.sh`. If no real build/run entry is
  present, skeleton remains correct.
- CppTestLite must derive an xDevice CLI entry from the real driver,
  `Test.json`, and BUILD.gn: `python -m xdevice run acts -l
  ActsParameterTest`. Do not emit `python cpp_driver_lite.py`, because that
  file is a driver module, not a standalone `__main__` entry.
- Real CppTestLite may therefore be static ready while runtime and device L3
  stay unverified/NOT_RUN.

### Native Product Identity And Exact Metadata

- A GTest golden sample's `relative_path` is source, never a binary. Derive the
  binary name from the case's explicit target object identity and map it to
  `build-arm/bin/<target>`. All samples in one device run must share the same
  source path and SHA-256 and bind to the same target binary; otherwise reject.
- The real producer's device capability must be accepted directly in
  integration tests without moving an ARM record into `golden_samples`.
- GTest/CppTestLite pass requires exact `execution_kind=product_test_run` and
  no contradictory classification failure class.
- Raw argv and other compared string arrays must be exact lists of strings.
  Never filter out null, object, array, or empty elements before comparison.

### No-Git CppTestLite Identity

Accept the real no-Git producer shape: `git_available=false`, empty Git head,
and a current status digest. The case/current identity uses the explicit
`UNKNOWN-REFERENCE-SOURCES-NO-GIT` sentinel, while the original repository
metadata remains truthful. Do not require null branch/dirty/status fields and
do not invent a commit. Add a real no-Git producer-to-plan test.

### UI Control Tree And Plan Safety

- Every control result requires a current UI tree regardless of assertion
  result-source kind. `ui_result.control_tree` identifies a run-local JSON UI
  tree with current hash/run binding. Each control `evidence_path` equals that
  tree path and each control locator exists in that tree.
- Screenshot/visual hashes may be assertion evidence but never substitute for
  the control tree. Cover deterministic screenshot, screenshot hash, and
  visual hash positive/negative controls.
- UI golden sample `node_id` is mandatory and exact; a supplied case ID must
  also match.
- Resolve the controlled runner script from its repository provenance and put
  that read-only absolute script path into the planned argv (or an explicit
  staged equivalent). Do not emit `python ui_runner.py` under an unrelated run
  cwd.
- Validate every runner/result-backend plan artifact with the same safe
  run-relative rules as `report_artifact`; reject absolute and `..` paths.

### Final Evidence And Documentation

The earlier final 165-test JUnit predates the whitespace-only integration-test
cleanup and is historical for exact-byte acceptance. After the final test
bytes are frozen, rerun strict 165/C07/C08 gates and record the new hashes.

SE will mark all RED/old-hash records as historical/superseded, update the
C10/C11/C12 plans and current hashes, and link the final verification record.
No document may describe an old snapshot as current.

The independent test owner must first add RED coverage for these corrections.
The production owner may then modify only the same four authorized production
files. No new roadmap item or real device execution is introduced.

## Final Five Findings

The release review in `.hi-super-dev/sdd/c10-c12-release-review-final.md`
found five bounded issues. They are accepted as follows:

1. Native XML parsing must reject nonzero failure/error/skipped/disabled
   summary attributes and inconsistent declared test counts even when no
   failure child element exists. Add valid-summary positive controls and
   contradictory-summary negatives for GTest and CppTestLite.
2. Enum-like case/probe/capability fields must be scalar-checked before set
   membership. Public match/plan/result calls must return typed gap/blocked
   results for arrays/objects instead of raising `TypeError`.
3. UI artifact paths reject Windows drive-qualified forms such as
   `C:outside/ui.trace.json` in addition to absolute and parent-escaping paths.
4. CppTestLite's generic `report` role aliases the real planned xDevice XML.
   `report_path` and `xml_path` must both equal
   `reports/result/<suite>.xml`; no unplanned JSON report is accepted.
5. Real-producer integration tests must write probes under a unique temporary
   run directory, never a historical evidence directory. The final RED
   archive is copied once and not overwritten by GREEN runs.

The prior final-review RED probe bytes were overwritten before this correction
and cannot be truthfully reconstructed with their original timestamps/hashes.
The final record must state that limitation rather than claiming those bytes
remain available. New RED/GREEN evidence must use separate immutable paths.
