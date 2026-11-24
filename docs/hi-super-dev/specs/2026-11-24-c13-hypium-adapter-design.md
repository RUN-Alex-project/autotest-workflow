# C13 Hypium UI Adapter Design

Date: 2026-11-24

Status: `APPROVED_FOR_IMPLEMENTATION`

## Goal And Scope

Implement C13 only: an OpenHarmony Hypium UI adapter that distinguishes module
discovery, static validation, build planning, and real-device execution. The
adapter must implement the existing six-method, no-argument, stateless adapter
protocol. It must not infer CV610 support from a standard-system sample.

This task includes the S11 evidence baseline needed by the adapter. It does not
start C14, install an SDK, build a HAP, invoke hdc, access a device, or publish.

## Real Evidence Baseline

The real sample is OpenHarmony `test/xts/acts/testfwk/uitest` at repository
revision `37cc613a2dfb0d5517bd03f9483f767d6f5eddea`.

| Fact | Value |
|---|---|
| Case node | `uitestUiWindowTest#testApi9_UiWindow_getBundleName` |
| Source | `entry/src/ohosTest/ets/test/UitestUiWindow.test.ets` |
| Hypium dependency | `@ohos/hypium` `1.0.11` |
| Bundle / module | `com.uitest.acts` / `entry_test` |
| Test runner | `OpenHarmonyTestRunner` and `Hypium.hypiumTest` |
| xDevice driver type | `OHJSUnitTest` |
| UI operation | `Driver.create()` and `findWindow({bundleName: ...})` |
| Assertion | returned bundle name is `com.uitestScene.acts` |
| Install evidence | `ActsUiTest.hap`, `ActsUiTestScene.hap`, `ActsUiTestEntry.hap` |

The selected case exercises a real UI window query. The enum-only sample and
Hilog unit-test sample are not accepted as substitutes for UI evidence.

The remote source and its Git worktree remain read-only. A bounded reference
copy is stored under `.hi-super-dev/sdd/evidence/2026-11-24/c13/reference/`
for local probe and contract tests. The copy has no Git metadata, so its
execution identity uses `UNKNOWN-REFERENCE-SOURCES-NO-GIT`; the original
OpenHarmony revision is recorded separately in the baseline document.

## Alternatives Considered

1. Recommended: evidence-level adapter with a real baseline and controlled
   positive fixtures. This supports the complete six-method protocol without
   inventing a device or SDK.
2. Gap-only adapter: smaller, but would not satisfy build planning or L3 result
   normalization requirements.
3. Immediate build/run planning against an assumed product: rejected because no
   matching product SDK, HAP, device, permissions, or CV610 runtime was proven.

## Architecture

### Producer

`autotest_workflow/probe/repository.py` gains only Hypium-specific corrections
needed to consume the real module:

- parse `describe(...)` and `it(...)` into `<describe>#<it>` nodes;
- read Hypium dependency, TestAbility/runner, module, BUILD.gn, and Test.json;
- emit a real `OHJSUnitTest` execution entry and static device/runtime records;
- preserve every selected file's own path and SHA-256;
- keep static `ready` separate from runtime `not_verified` and L3 `NOT_RUN`.

No schema or registry version changes are allowed. `adapter_id` remains
`hypium_ui`; runtime is `openharmony_standard`; framework is `hypium`; runner is
`UiDriver+hdc`; dependency mode is `real`.

C08 compatibility rule: when `support_status` is `ready`, the capability's
`missing` list must be empty. Discovery/build/run input gaps are represented
only by `readiness.*.reason_codes` and the adapter's `required_inputs()`.
`missing` is reserved for discovery evidence that prevents static readiness;
using it for later SDK/device inputs would make C08 downgrade the route to
`unknown`.

### Adapter

`autotest_workflow/adapters/hypium_adapter.py` implements:

```python
match(case, repository) -> AdapterMatch
probe(repository) -> AdapterCapability
required_inputs(case) -> list[RequiredInput]
implementation_rules() -> ImplementationRules
verification_plan(context) -> list[VerificationStep]
normalize_result(raw) -> AdapterResult
```

`probe()` deep-copies exactly one matching capability. Planning never rescans a
repository, imports an OpenHarmony module, invokes subprocess, builds, installs,
or accesses hdc/device state.

The adapter has one internal evidence audit that distinguishes:

- discovery: real sample, module, runner, and configuration are present;
- build readiness: approved product/SDK/build inputs are additionally present;
- run readiness: device, HAP artifacts, authorization, and result backend are
  additionally present.

`match()` may report discovery readiness while reporting missing build/run
inputs in `reason_codes` and `required_inputs()`. `verification_plan()` emits
only steps whose prerequisites exist. Missing prerequisites never produce a
placeholder build or device command.

## Level Contract

### L0 Discovery

Require the real case node, source hash, Hypium dependency, module config,
TestAbility/runner, BUILD.gn, Test.json, and xDevice driver. Static ready means
these facts exist, not that the runtime works.

### L1 Static Validation

Require an approved product SDK declaration, module/bundle identity, signing
and permission configuration, and source evidence. L1 is a static contract
check, not an ArkTS compilation claim.

### L2 Build Planning

Require an approved product name, build root, SDK fingerprint, and isolated run
output. A data-only plan may invoke the repository's actual build entry for
`ActsUiTest`. L2 artifacts must include all three HAPs with current paths and
SHA-256. Build success alone never proves the UI case passed.

### L3 Device Result

Require an authorized device, hdc transport, current HAP bytes, module/bundle,
case filter, run ID, xDevice result XML, stdout/stderr, and `dumpLayout` JSON.
The report path follows the real xDevice convention
`reports/result/<module>.xml`.

The UI evidence must tie the window query and assertion to the same case,
device, run, and current UI tree. Screenshot-only, console-only, stale XML,
summary-only, or self-reported backend records cannot pass.

## Result Normalization

A passing L3 result requires all of the following:

- exact coordinates `L3`, `native`, `single`, and valid attempt;
- exact `execution_kind=hypium_ui_automation` and integer exit code zero;
- exact case `uitestUiWindowTest#testApi9_UiWindow_getBundleName`;
- matching bundle/module, Hypium version, product, device, and HAP hashes;
- current design/probe/route source hashes and repository identity;
- current run IDs on every required artifact;
- safe JUnit XML with exact case, no failures/errors/skips/disabled entries,
  and consistent summary counts;
- completed asynchronous execution evidence;
- current `dumpLayout` with the expected window/bundle observation;
- valid timestamps and environment fingerprint.

Missing evidence returns `not_run` or `blocked`. Malformed JSON types return a
schema-shaped result, never an exception. Contradictory classifications and
artifact substitutions cannot produce `passed`.

## Required Inputs

Stable blocking codes are:

- `hypium_product_sdk`;
- `hypium_signing_permission_config`;
- `hypium_build_artifacts`;
- `hypium_device`;
- `hypium_hdc_transport`;
- `hypium_result_backend`.

No code or command is generated when these inputs are missing. The real
baseline is a discovery example, not a CV610 build or device acceptance claim.

## Implementation Files

- Create `autotest_workflow/adapters/hypium_adapter.py`.
- Modify only the Hypium-specific path in
  `autotest_workflow/probe/repository.py` if the real probe requires it.
- Create `tests/adapters/test_hypium_adapter.py`.
- Create `tests/integration/test_c13_hypium_probe_adapter.py`.
- Create `docs/architecture/2026-11-24-c13-hypium-adapter-design.md` by moving
  this approved specification without changing its decisions.
- Create `docs/testing/pilots/hypium-baseline/README.md`.
- Create `docs/testing/2026-11-24-c13-hypium-adapter-verification.md` after
  final verification.

## Verification Strategy

1. Independent test Agent writes RED tests for the protocol, real producer,
   level boundaries, plan commands, result bindings, malformed inputs, and
   false-pass paths. Production files do not exist before this RED.
2. Development Agent implements only the two allowed production files.
3. SE verifies real probe-to-adapter behavior and exact source hashes.
4. Final gates include C13 tests, all C10-C12 tests, C07 pure/boundary/schema,
   C08 71 tests, Python compile, and full diff checks.
5. A fresh independent review must close all Critical/Important findings.

All real HAP builds, hdc operations, device installation, UI actions,
screenshots, and CV610 execution remain `NOT_RUN`.

Commit occurs only after final acceptance. Push requires separate user
authorization.

## Final Review Corrections

The first independent review showed that parts of the initial downstream
contract were fixture-invented. The following decisions replace those invented
forms and are binding for the revised tests and implementation.

### Real xDevice Command And Report

The only supported L3 command shape is:

```text
python -m xdevice run acts -l ActsUiTest \
  -ta class:uitestUiWindowTest#testApi9_UiWindow_getBundleName \
  -sn <validated-device-sn> -rp <run-id>
```

`-l` and `-tc` are mutually exclusive and must not be combined. `-sn` is the
device selector; `-d` is not accepted. The class filter uses `-ta class:`.

The xDevice report root is `<run_root>/reports/<run-id>/`, and the result XML
is `reports/<run-id>/result/entry_test.xml`. The L3 plan also declares
stdout/stderr, task logs, HAP manifest, and raw dumpLayout artifacts. Result
normalization validates the exact argv, cwd, device, report root, and backend.

### Real Build Entry

L2 uses the actual OpenHarmony build entry and grammar:

```text
./build.sh --product-name <approved-product> --build-target ActsUiTest
```

The script must exist inside an approved isolated build root. No arbitrary
wrapper, `--product`, `--target`, `--output-root`, or `--sdk-fingerprint`
arguments are accepted. Output and logs belong to a dedicated run directory,
not a real source repository. HAP paths and hashes are computed after the
build and carried into L3 through a validated build manifest.

### Real xDevice XML

The result parser accepts xDevice XML, not an assumed standard-JUnit variant.
The successful case has `status="run"` and `result="completed"`. Root or suite
`skipped` may be absent; when present it must be zero. Failures, errors,
disabled, ignored, unavailable, and skipped outcomes are rejected, whether
represented by attributes or result values. Summary counts must be consistent
and exactly one selected case is allowed.

The backend identity is `xdevice_result_xml`, not a misleading generic JUnit
label. Tests include a real captured xDevice XML shape and its negative
variants.

### Real dumpLayout

The raw `uitest dumpLayout` output is parsed as an object with `attributes`
and `children`; each window child has `attributes.bundleName`. The raw output
does not contain run/device/case metadata, so those bindings live in a
separate validated capture manifest. A capture/conversion step or approved
result backend is required in the L3 plan. No custom wrapper is presented as
the raw command output.

### Normalization And Protocol

- L3 normalization revalidates `_plan_context_valid()`, golden sample source,
  xDevice driver, capability identity, L2 build manifest, and approved result
  backend.
- Loaded route/probe files must equal their in-memory mappings exactly.
- All six public methods expose exactly one argument as in the existing
  adapter protocol; no optional second parameters are added.
- Valid attempts are `1..100`; validated dumpLayout attachments and the actual
  observed bundle are retained in the normalized result.
- Real Git identity requires `git_available=true`, exact current HEAD, and a
  stable status. The bounded reference requires an exact evidence-root grammar,
  no local `.git`, and a matching `reference-provenance.json` marker.
- Producer candidate parsing checks the selected `it` body for the UI operation
  and assertion, not just UI imports elsewhere in the file. Discovery requires
  exact Hypium version, bundle/module/target, three HAPs, AppInstallKit, and
  `uitest dumpLayout` in Test.json.
- Tests include path/symlink escapes and a dynamic parent-HEAD check instead of
  a hard-coded old parent revision.

## Second Review Corrections

The second review exposed remaining producer/executor gaps. These decisions
replace the earlier incomplete chain.

### Tracked Fixtures And Reference Identity

All required reference files now live under
`tests/fixtures/hypium/reference/` and
`tests/fixtures/hypium/reference-evidence/`. No test depends on ignored
`.hi-super-dev` content for correctness.

Reference identity is content-bound, not path-bound. The
`reference-provenance.json` marker declares every required source file and its
SHA-256. Both producer and adapter must validate the marker, all declared file
hashes, and absence of local `.git`. A copied marker without matching source
bytes is not sufficient. Real Git identity still requires an available stable
Git repository and exact current HEAD.

### Evidence Executor

Add `autotest_workflow/adapters/hypium_evidence.py` as the controlled evidence
executor. `hypium_adapter.py` remains responsible for matching, planning, and
normalization; the executor owns actual file staging and conversion when a
later authorized runner invokes the plan. It is never executed during planning.

The executor exposes these commands:

```text
python -m autotest_workflow.adapters.hypium_evidence stage
python -m autotest_workflow.adapters.hypium_evidence build-manifest
python -m autotest_workflow.adapters.hypium_evidence capture
```

`stage` validates a real OpenHarmony root (including `.gn`,
`build/hb/main.py`, `build/scripts/tools_checker.py`, and `build.sh`) and
copies it into an isolated run source root. The L2 positive fixture uses the
real server source root, never the bounded sample directory. This keeps build
output outside the real repository.

`build.sh --product-name <product> --build-target ActsUiTest` runs only in the
staged source root. `build-manifest` computes the three HAP paths and hashes
after the build and writes the manifest consumed by L3.

### Real Task Log And UI Capture

The task log path is the real
`reports/<run-id>/log/task_log.log`, not `logs/xdevice.task.log`.

After xDevice completes, `capture` reads the real task log, extracts the raw
`uitest dumpLayout` JSON object, writes the raw JSON and a separate capture
manifest, and binds the case/device/run/timestamp/source hash. This is the only
approved dumpLayout conversion path. Tests execute this helper only on
controlled files, never on a device.

### Time And Path Binding

The xDevice XML root `starttime`, `endtime`, `timestamp`, and testcase
timestamps must all lie inside the current run interval. Old XML cannot pass by
rewriting run IDs or artifact hashes. Positive fixtures use current-run
timestamps instead of preserving the captured September dates.

`run_id` must match `^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$`. Report roots are
containment-checked before any L3 plan is emitted.

### Producer And Protocol

- The selected `it` analysis masks string literals as well as comments, so UI
  text inside a log string cannot create a UI case.
- Producer readiness requires the exact C13 source path and rejects duplicate
  node IDs instead of silently selecting the first file.
- `verification_plan(case)` uses the same execution-context envelope as the
  existing C09-C12 adapters. The base Protocol accepts `JsonObject`; no second
  parameter or alternate case-only planner is introduced.

## Third Review Corrections

The third review found the remaining build/evidence containment issues.

### Build Execution And Exit Binding

Add `python -m autotest_workflow.adapters.hypium_evidence build` to the
executor. It runs the real staged `build.sh` with the approved argv, captures
stdout/stderr into `logs/build.log`, records the actual process exit code, and
writes the HAP/build manifests only when that exit code is zero and all three
HAPs exist with current bytes.

`build-manifest` alone never asserts success. The manifest contains the actual
build argv, cwd, log hash, exit code, output root, and HAP identities. Output
root and staged source root must both be inside the isolated run root. The
real server root structure is checked separately by SE; no bounded sample is
claimed as a buildable root.

### Output Containment

Every output parent and final output file is checked before writing. Reject
symlink/junction parents, a final-file symlink, and any resolved path outside
the run root. This includes manifests, raw dump JSON, capture metadata, build
logs, and staged output. Tests cover linked `artifacts/`, `captures/`, and the
raw dump file itself.

### Real xDevice Device Encoding

The XML device parser accepts both plain JSON and the real escaped-CDATA form:

```text
<![CDATA[[{"sn":"local_COM12", ...}]]]>
```

After XML unescaping, the parser removes only the outer CDATA markers before
JSON decoding. The captured `ActsBootstrapTest.xml` shape is used in a positive
normalization test with current-run timestamps and the expected device SN.

### Remaining Evidence And Producer Rules

- `supporting_evidence` files are opened and hashed in both producer and
  adapter, with paths contained in the sibling `reference-evidence` directory.
- UI argument/assertion literals are extracted only from executable code,
  never from comments. Comment-only literals cannot bind a UI case.
- `tests/fixtures/hypium/.gitattributes` is part of the final candidate and
  clean-checkout verification, so CRLF cannot change reference hashes.
- `docs/testing/2026-11-24-c13-hypium-adapter-verification.md` is created
  before commit with exact-byte evidence and all NOT_RUN boundaries.

## Fourth Review Corrections

The fourth review demonstrated that an executor receipt is insufficient when
the staged script can change after staging and when L3 does not consume the
stage/build receipts. The following rules are binding for the correction.

### Approved Source Identity

`approved_inputs.build.source_tree_sha256` is required. Stage receives it as
`--expected-tree-sha256`; it is not inferred from a mutable source directory
after copying.

The canonical tree digest covers every regular file below the source root,
excluding any `.git` directory. Sort by the UTF-8 relative POSIX path and hash
the concatenation of:

```text
<relative-path-utf8> NUL <decimal-file-size> NUL <lowercase-file-sha256> LF
```

Symlinks and junctions remain forbidden. Stage verifies the original digest,
copies the tree, verifies the staged digest again, and records the approved
digest and file count in `stage-manifest.json`. Before process launch, build
revalidates the same staged tree digest and requires the real approved
`build.sh` SHA-256. The script hash is checked again before manifest creation.

The synthetic source tree used by controlled tests is only a process harness;
it is not evidence that a real OpenHarmony product tree was staged or built.
The real static producer remains bound to the separate ActsUiTest reference.

### Fresh Build Products And Receipt Order

The exact staged output directory
`source-root/out/<product>/packages/phone` must not exist before the build.
Build refuses a pre-populated output rather than deleting or reusing it. A
zero exit code is not enough: all three required HAPs must appear below that
new directory.

The successful order is:

1. Run the unchanged approved script and capture its actual combined log and
   exit code.
2. On exit zero, validate the three new HAPs and write `hap-manifest.json`
   once, including byte size, SHA-256, path, and run ID.
3. Write `build-execution.json` with the stage manifest path/hash, source tree
   digest, exact argv/cwd, approved script hash, log path/hash, absolute
   contained output root, HAP manifest path/hash, exit code, and completion.
4. Write `build-manifest.json` as a projection of the existing HAP manifest
   and receipt, including both hashes. Never rewrite the HAP manifest after
   the receipt is emitted.

The separate post-build `build-manifest` step is removed from the verification
plan. The helper command may remain only as a manifest projection that
validates the existing receipt and HAP manifest; it cannot create a new HAP
identity or self-attest a build.

### L3 Receipt Consumption

`stage_manifest` and `build_receipt` join the required artifact roles. Their
canonical paths are `artifacts/stage-manifest.json` and
`artifacts/build-execution.json`. Raw execution evidence, approved build
inputs, artifact bindings, attachments where applicable, and
`evidence_paths` must bind their current bytes.

L3 normalization must open and validate both documents, not merely check
their names. It requires:

- the approved source root and tree digest;
- an existing contained staged source directory and the exact build cwd;
- the approved script, log, stage manifest, HAP manifest, and receipt hashes;
- identical run/product/target/argv and a zero, completed build;
- one resolved output root shared by approved inputs, receipt, build manifest,
  HAP manifest, and every HAP parent directory.

The positive L3 fixture must feed actual `stage_source()` and
`execute_build()` outputs into `normalize_result()`. A controlled test may
substitute only the process argv at the existing `_process_build_argv()` seam
while running a real child process. It must not replace the staged
`build.sh`, rewrite receipts, or hand-build a success manifest. Removing or
altering either receipt, changing the output root, replacing a HAP after the
receipt, or using a pre-existing output must fail.

### Explicit Naive Timestamp Offset

`run.result_backend.naive_timestamp_offset` is required and accepts only `Z`
or an RFC3339 `+HH:MM` / `-HH:MM` offset. It describes the host timezone for
timezone-naive xDevice XML and task-log timestamps; aware values keep their
own offset. The execution backend must carry the same value.

The capture command receives `--naive-timestamp-offset` and applies it to the
XML run interval and task-log capture time before converting `captured_at` to
UTC. L3 XML validation uses the same approved offset. Positive controls must
cover a non-UTC offset and both space-separated and `T`-separated naive forms.

### XML, Evidence List, And HAP Size

Require exactly one total `testsuite` below the `testsuites` root and exactly
one selected testcase. Nested suites are rejected, so an inner failure or
skipped summary cannot be hidden from root/direct-suite validation.

Before any pass check, `evidence_paths` must be a list of unique, non-empty
strings. Membership checks use that validated list. A scalar string, mixed
list, duplicate entry, or sanitized empty list cannot satisfy artifact roles.

Every HAP record requires a non-boolean integer `size_bytes` equal to the
current file size in both build and run record validation.

### Verification Freeze

The verification report must use the corrected test hashes and must not claim
CR-V3-1 closed before this correction passes independent review. After tests
and documents are frozen, regenerate the candidate and complete diff. No
document or code edit is allowed during the final re-review; any subsequent
change requires a new candidate and review.

## Fifth Review Corrections

The fifth review found boundary gaps after the receipt-chain correction. These
rules extend, rather than weaken, the fourth-review contract.

### Git Checkouts And Canonical Source Trees

A normal Git checkout or linked worktree is an eligible isolated source input.
Do not reject `build_root/.git` merely because it exists. The existing
`source_root == build_root`, approved-input, and shared-test-repository checks
remain binding.

Canonical tree hashing and stage copying must both exclude `.git`, whether it
is a directory or a regular file. Add positive plan/stage controls for both
forms. A shared test repository or mismatched source/build roots remains
invalid.

The original approved source root must not contain a top-level `out` directory
at stage time. Stage computes the original digest without build-output
exclusions and therefore records a source-only tree. Build recomputes that
same digest before launch.

After the child runs, source-only revalidation excludes the top-level `out`
directory but includes every other non-`.git` file. The resulting digest and
file count must equal the stage manifest immediately before manifest
projection and again during L3 normalization. Any new, removed, or changed
non-output source file fails. Controlled test markers belong under the run
root, not the staged source root.

### Exact HAP Identity

HAP paths are canonical run-root-relative POSIX paths. Absolute paths are
invalid even when they resolve inside the approved output root. Each record
must satisfy all of:

- `name` equals the required basename;
- the lexical path equals `<approved-output-root-relative>/<name>`;
- no path component is a symlink or junction;
- the lexical final path is an existing regular file;
- resolved parent, current SHA-256, current size, and run ID match.

Same-root links, role swaps with byte-identical content, renamed copies, and
absolute-inside-root paths must all fail.

### Closed XML Vocabulary And Time Interval

The accepted pass XML vocabulary is exactly `testsuites`, `testsuite`, and
`testcase`. Reject every namespaced element and every other element anywhere
in the document before counting suites or outcomes. The root has exactly one
direct and total suite, and the suite has exactly one direct and total selected
case. Namespaced failure/skipped elements and nested suites cannot bypass the
checks.

xDevice timestamps must match a full date-time grammar with seconds, optional
fraction, and either a space or `T` separator. Date-only values are invalid.
Aware values may use `Z` or an RFC3339 offset; naive values use the approved
offset. Apply the same full-date-time rule in capture. Require root
`starttime < endtime`, in addition to the existing current-run bounds, for
both separator forms.

### Non-Contradictory Classification

`adapter_classification` has exactly `kind`, `failure_class`, and
`reason_code`. A pass requires kind `hypium_ui_passed` and null failure/reason
fields. Top-level raw `verdict` may be absent or `passed`; top-level
`failure_class` and `reason_code` may be absent or null. Every contradictory
value fails instead of being normalized into a pass.

Execution-evidence `stdout_path`, `stderr_path`, `task_log_path`, `xml_path`,
`dump_layout_path`, and `capture_manifest_path` must equal both their
top-level counterparts and the canonical artifact roles.

### Build Timeout

The L2 build timeout is 3600 seconds by default and is passed to
`subprocess.run(timeout=...)`. A timeout is logged and returns exit code 124
with a failed, incomplete receipt containing the timeout value and
`timed_out=true`; no successful HAP or build manifest is emitted. Successful
receipts carry `timed_out=false` and the same timeout used by the plan.
Controlled timeout tests use a short explicit test timeout, not a real build.

### Documentation And Whitespace Gate

Update the historical 361 count to 435, distinguish the original bounded
evidence copy from the tracked fixture, and keep review-status wording valid
both before and after the final verdict.

The six upstream fixture trailing-whitespace locations are intentional bytes
protected by provenance hashes. Do not normalize them. The complete diff gate
consists of:

1. `git diff --check` over every non-reference path;
2. exact path-scoped exclusion of `tests/fixtures/hypium/reference/**` and
   `tests/fixtures/hypium/reference-evidence/**`;
3. verification of every declared fixture and supporting-evidence hash.

Record those six known locations and the scoped command in the verification
document. No unscoped whitespace error is silently ignored.

## Sixth Review Corrections

The sixth review closed all fifth-review findings and exposed four remaining
runtime/evidence boundaries and three smaller consistency gaps.

### Case Outcome Attributes

At the selected testcase, `failures`, `errors`, `failure`, and `error`
attributes may be absent or numeric zero only. Malformed, negative, or nonzero
values fail even when root and suite summary counters are zero. Apply the same
rule to singular/plural attributes if they appear on root or suite.

### Bounded Process-Tree Timeout

Replace the bare `subprocess.run(timeout=...)` lifecycle with an explicit
`Popen` process-tree owner.

On Windows, create the direct process suspended, create and configure a Job
Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, assign the process before
resuming it, and then resume the initial process/thread. On timeout, terminate
the Job Object, wait for the direct process, and wait until the Job reports
zero active processes before hashing the log. Failure to establish the Job or
to reap the tree fails closed without a success manifest. Close the Job and
parent log handles only after those guarantees.

On POSIX, use a new session/process group and terminate that group on timeout,
then reap the direct process. In both cases, normal completion also requires
the owned process tree and all inherited log writers to be gone before current
log hashing and manifest creation.

The controlled timeout test must include a direct child and a grandchild that
attempts a late write. Verify both processes are gone and the log hash remains
stable after a bounded observation interval; a direct-only child is not enough.

### Timeout Identity And Reused Runs

`approved_inputs.build.timeout_seconds` is required and is exactly `3600` for
the C13 plan. Plan, CLI/API, successful receipt, build manifest, and L3
normalization all carry and compare the same value. A successful receipt using
60, 0.2, or a larger value is invalid. Short explicit timeouts remain valid
only for isolated timeout tests, never for an approved L3 success.

Before process launch, HAP and build manifest paths must be absent. A reused
staged run cannot retain an old success manifest after a new failed or timed
out build.

### Marker-Line Task Timestamp

The task-log timestamp grammar accepts full date-time values with optional
fraction and optional `Z` or RFC3339 offset. Naive values use the approved
offset; aware values retain their own offset.

The `uitest dumpLayout` marker line must contain exactly one timestamp used
for `captured_at`. Do not scan backward and select an earlier unrelated line.
Missing, multiple, malformed, or out-of-run marker-line timestamps fail.
Positive controls cover aware `Z` and non-UTC offset values.

### Plan And Producer Consistency

Update the implementation plan to include `hypium_evidence.py`, its tests,
tracked fixture roots, and all three production files. Preserve the original
bounded capture only as historical evidence.

Every `describe` match must pass the same comment/string mask check as the
selected `it` match. A comment-only describe followed by an executable `it`
cannot become a golden UI case.

## Seventh Review Corrections

The declared runtime floor remains Python 3.11. On Windows, every link-like
guard in all three production files must inspect `os.lstat(path)` and reject
`stat.FILE_ATTRIBUTE_REPARSE_POINT`; `Path.is_junction()` is only an optional
additional check, never the sole junction detector. Missing attributes on a
non-Windows platform are not errors, but an `lstat` failure fails closed.
Run the actual junction matrix on Python 3.11 as well as the current runtime.

XML outcome counters reject oversized decimal strings before integer
conversion and return the existing schema-shaped invalid-summary result.
Malformed capture XML catches `xml.etree.ElementTree.ParseError` in
`_xml_run_interval()` and at the CLI error boundary, producing deterministic
exit 2 with no dump or capture manifest.

## Eighth Review Corrections

Every XML outcome counter has an independent maximum of 18 decimal digits,
checked before `int()` regardless of Python's `int_max_str_digits` setting.
Oversized all-zero and nonzero values fail at root, suite, and testcase.

Include `LookupError` in adapter and capture XML error boundaries so unknown
XML encodings return schema-shaped non-pass results or controlled CLI exit 2
without a traceback/artifact. Catch `ValueError` from oversized numeric JSON
in `_json_file_mapping()` and the raw dumpLayout parser, returning the existing
stable non-pass reason without changing global interpreter limits.

## Ninth Review Corrections

Convert `RecursionError` from deeply nested JSON into the existing stable
malformed/stale/blocked outcomes at every JSON boundary: manifest loaders,
probe/route context JSON, xDevice `devices`, raw dumpLayout, capture task-log
extraction, and the CLI fail-safe. Apply the same boundary to recursive dump
node validation. Do not change global recursion or integer limits, and do not
permit a traceback or capture artifact from this malformed evidence class.

## Tenth Review Corrections

`_safe_identifier()` preserves its existing deterministic invalid-ID format
for ordinary values but converts `RecursionError` during digest generation to
a stable invalid identifier. Public `normalize_result()` has a final
`RecursionError` guard returning the existing schema-shaped
`hypium_result_coordinates_malformed` result. Deep `case_id`, `contract_id`,
and `vector_id` values are covered on both runtimes without global limit
changes.

The producer's four JSON boundaries (`reference-provenance.json`, C13
`Test.json`, `package.json`, and CppTestLite `Test.json`) catch
`RecursionError` and return their existing malformed/non-ready outcomes:
`False`, no configuration match, or `None` as appropriate. No public probe or
producer parser exposes a recursion traceback.

## Eleventh Review Corrections

The invalid-identifier and final public-normalization boundaries catch both
`ValueError` and `RecursionError`, returning the existing schema-shaped
malformed result for oversized integer coordinates while preserving the exact
small-integer digest. Provenance parsing applies the same `ValueError`
malformed/non-ready rule.

Producer provenance validation requires the exact recorded origin metadata:
`source_root=/home/jiangsongrun/aiottest2/openharmony` and
`source_host=192.168.81.180`. This does not constrain the local fixture path;
it only prevents producer readiness from disagreeing with the adapter.

Windows clean-clone evidence records `git -c core.longpaths=true status
--short --branch` and its empty change output. The long-path setting is a
per-command option, not a repository or system configuration change.
