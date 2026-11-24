# C13 Hypium Adapter Verification

Date: 2026-11-24

Workspace:

`C:\Users\Administrator\.codex\worktrees\contract-implementation\autotest-agent-workflow`

## Scope

This document records exact-byte SHA-256 evidence for the C13 production
implementation and the frozen tests. It does not claim a real HAP build,
device access, xDevice execution, or UI completion.

Production files:

| File | SHA-256 |
|---|---|
| `autotest_workflow/adapters/hypium_adapter.py` | `0cac85e8e3e6cc8770e645638dbd9d7bfac6cce552268f3507c33fcb3fec3cd8` |
| `autotest_workflow/adapters/hypium_evidence.py` | `926e49f5bc44da1659075de5d62d8dc142bf5714793601762b454b2c8d496f29` |
| `autotest_workflow/probe/repository.py` | `da8be9a72791b0e3f6fff58553766f6c0e6b0df71f74f3f151cb7555a2df7a12` |

Frozen test files:

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `d0a3d655160f5ca21b4f1b25406e1b8884e79821abd6cc091e9428fe24bddb8e` |
| `tests/adapters/test_hypium_evidence.py` | `1ec64afd63c5a431a4bd031756a606ff0dcae5fca3b8cc32a46b6c9a1b9eb887` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `6ddbe47d61675da4a712ed91d43b786fad68ec5053084f61206d62be5623c6b9` |

Fixture provenance:

`tests/fixtures/hypium/reference/reference-provenance.json`

SHA-256:

`a35fde2a98fe9827a67403e9a45273effea80c8279c49b643baac60fd3e269e0`

## Finding Closure Evidence

### CR-V3-1 Implementation Evidence

Stage requires an independently approved canonical source-tree digest and
verifies it on both original and staged trees. The approved `build.sh` hash is
rechecked before execution and before manifests. Build refuses a pre-existing
output root, preserves the child exit code, and requires three newly generated
HAPs after exit zero. The successful write order is HAP manifest, build
receipt, then build manifest. The receipt binds the stage and HAP manifest
hashes; the post-build rewrite step has been removed from the plan.

### CR-V3-2

Output parents and final files are containment-checked before writing.
Symlinks and Windows junctions are rejected for staged output, build output,
build logs, manifests, capture parents, raw dump JSON, and capture metadata.

### CR-V3-3

The fixture byte policy is preserved by the eight exact CRLF path entries in
`tests/fixtures/hypium/.gitattributes`. Neither the fixtures nor that attribute
file were modified by this implementation run.

### CR-V3-4

The xDevice `devices` parser accepts plain JSON and the captured escaped-CDATA
shape. It removes only the outer CDATA markers, requires the current device SN
and in-run timestamps, and returns a non-pass result for malformed CDATA
without raising.

### IM-V3-1

Selected `it` bundle and assertion literals are extracted only from executable
code. Comment text cannot bind a UI golden sample.

### IM-V3-2

Producer and adapter open and hash every declared supporting-evidence file
under the sibling `reference-evidence` directory. Changed, missing, parent,
absolute, and out-of-root paths are rejected.

### MI-V3-1

This verification document is the approved MI-V3-1 path.

## Fourth-Review Implementation Evidence

The following implementation evidence is subject to the fifth-round
independent review; it is not a unilateral acceptance claim.

### C-V4-1 and C-V4-2

`stage_manifest` and `build_receipt` are required L3 artifact roles.
Normalization opens both documents and binds the approved source digest,
staged directory, script, log, run/product/target/argv, output root, HAP
manifest, and all current HAP bytes. Approved inputs, receipt, build manifest,
HAP manifest, and every HAP parent must resolve to the same contained output
root. The positive fixture consumes actual `stage_source()` and
`execute_build()` outputs; it does not replace the staged script or hand-write
success receipts.

### I-V4-1 through I-V4-3

- A declared RFC3339 offset is applied to naive xDevice XML and task-log
  timestamps, including non-UTC positive controls in both supported forms.
- Exactly one total xDevice suite and one selected testcase are accepted;
  nested suite summaries cannot be hidden.
- `evidence_paths` must be a unique list of non-empty strings before artifact
  membership checks.

### M-V4-1

Every approved build, approved run, and execution HAP record requires a
non-boolean integer `size_bytes` equal to the current file size.

### I-V4-4

This document uses the current production/test hashes. The candidate and
complete diff are regenerated only after this document and the clean-checkout
evidence are frozen.

## Fifth-Review Implementation Evidence

Normal Git directories and worktree `.git` files are excluded consistently
from source hashing and stage copying. The original source has no top-level
`out`; source-only staged digest and file count are revalidated before manifest
projection and during L3 normalization, excluding only that build output.

HAP records require an exact canonical relative path and basename. Every
lexical component is checked for links, and absolute paths, same-root links,
role swaps, and renamed copies fail. XML accepts only namespace-free
`testsuites`, `testsuite`, and `testcase` elements with one total suite/case.
Timestamps require full date-time values and increasing root start/end.

Pass classification has exact non-contradictory keys and null failure/reason
fields. Execution-evidence paths match top-level canonical roles. The build
executor passes its declared timeout to the child; timeout returns 124 with a
failed incomplete receipt and no success manifests.

## Sixth-Review Implementation Evidence

Root, suite, and selected-case failure/error attributes accept only absent or
numeric zero. The build executor owns the full process tree: Windows uses
suspended creation, Job Object assignment before resume, full-tree termination,
and active-process draining; POSIX uses a dedicated process group. Normal and
timeout returns both require owned log writers to be gone before hashing.

Approved build timeout 3600 is identical in plan, CLI/API, successful receipt,
build manifest, and L3 normalization. Reused success manifests are rejected
before launch. The dumpLayout marker line carries exactly one full timestamp,
with aware `Z` or RFC3339 offset support and no earlier-line fallback. Every
producer describe match passes the comment/string mask.

## Seventh-Review Implementation Evidence

All three production link guards inspect `os.lstat()` and reject Windows
reparse points without requiring `Path.is_junction()`. Actual Python 3.11
junction and `lstat`-failure controls pass alongside the current runtime.
Oversized XML outcome counters return schema-shaped non-pass results without
changing the process integer limit. Capture wraps malformed XML `ParseError`
and exits 2 without a traceback or output artifacts.

## Eighth-Review Implementation Evidence

Every XML outcome counter has an independent 18-decimal-digit bound before
`int()`, including under `-X int_max_str_digits=0`. Unknown XML encodings are
handled through `LookupError` boundaries. Oversized numeric JSON is bounded
and returns stable non-pass results in both context and raw dumpLayout paths
without changing global interpreter limits.

## Ninth-Review Implementation Evidence

Deeply nested JSON and recursive dump validation convert `RecursionError`
into stable non-pass or controlled evidence errors at manifest loaders,
probe/route context, xDevice devices, raw dumpLayout, capture extraction, and
the CLI fail-safe. No global recursion or integer limit is changed, and
malformed nested capture input produces no traceback or output artifact.

## Tenth-Review Implementation Evidence

Recursive identifier digest failures convert to stable 16-hex invalid IDs
while ordinary invalid-ID hashes remain unchanged. Public normalization has a
final `RecursionError` guard returning schema-shaped
`hypium_result_coordinates_malformed`. Provenance, C13 Test.json, package.json,
and CppTestLite Test.json return existing malformed/non-ready outcomes without
a producer recursion traceback.

## Eleventh-Review Implementation Evidence

Oversized integer coordinates return schema-shaped
`hypium_result_coordinates_malformed` through `ValueError` and
`RecursionError` guards, while the exact small-integer digest is preserved.
Oversized numeric provenance is non-ready. Producer and adapter require the
same recorded `source_root` and `source_host`, independent of local fixture
location. Windows clean-status evidence uses per-command
`git -c core.longpaths=true status --short --branch` with empty change output.

## Fresh SE Verification

All gates used `-W error`, `--strict-config`, `--strict-markers`, and
`-p no:cacheprovider`. Every JUnit file has zero failures, errors, and skipped
tests. Evidence is under
`.hi-super-dev/sdd/evidence/2026-11-24/c13/se-final-v13/`.

| Gate | Result | JUnit SHA-256 |
|---|---:|---|
| C13 adapter + evidence + real producer integration, Python 3.14 | 633/633 | `86dc766cb6df7f4b33c9323afbdfb55297ee0d06c9116321f094004768d5031d` |
| C13 adapter + evidence + real producer integration, Python 3.11 | 633/633 | `8f6d8c4ef2764766e062beb1a3bde8edf2b7f84bad0431b9976c00d3682f9fb4` |
| C10-C12 adapters + real producer integration | 274/274 | `5dd23887244e5b29e6843fed02bdb740113d126b5c6bbb4e0a7cbde1dda5efcb` |
| C07 pure probe | 9/9, 5 deselected | `d334178332e8b94cf82ad28f80dd50cd97b6840d9374a3ed086a527d9602e5b4` |
| C07 public boundaries | 25/25 | `7f2eab7ebd60ed391c84d92b08da8a846444744cc64c81cf62530e8f3d9b8671` |
| C07 schema states | 15/15 | `434095af8542f76dd9b2a8ede7be6e6c19e250e4231a53561f6d8f8eaf80b05b` |
| C08 formal routing | 71/71 | `856ec6ddae7e7019dd7c915d0aec23f09a4fc2b44b7018ab5aeda2b1f64098eb` |

The three production files also pass `python -B -m py_compile` on both
runtimes.

## Clean Git Checkout

Validation candidate `bb3d658da9940208dc66f464ffaac52267aebe5b` was
materialized through the Git index in a separate clean clone. Its checkout was
clean before and after both test runs.

The required Windows clean-status command is:

```powershell
git -c core.longpaths=true status --short --branch
```

It reports empty change output: only `## c13-clean-validation` and no
changed-file entries. The option is supplied per command. This is not a repository or system configuration change.
The 263-character `OpenHarmonyTestRunner.ts` fixture path in this clone
requires the per-command option for an auditable Windows status.

| Gate | Result | JUnit SHA-256 |
|---|---:|---|
| Clean-clone C13, Python 3.14 | 633/633 | `56f88e4e60423a1658ef98b920a0b54936da6627b21670b168931fce07f8c979` |
| Clean-clone C13, Python 3.11 | 633/633 | `ccbac6a1aa7fcbd37b66fde3aa580fef6e6cccae9263073f513febf5c1dc6c22` |

Evidence is under
`.hi-super-dev/sdd/evidence/2026-11-24/c13/clean-v13-results/`.
The final candidate is regenerated after recording these results, with no
production or test blob change. The six production/test files have no textual
difference from the main workspace when normal Git line-ending conversion is
ignored. The production and test hashes above describe the exact main-workspace
runtime bytes. The Hypium reference and supporting-evidence bytes are governed
by the tracked `.gitattributes`; all reference hash assertions passed in the
clean clone. The three C13 test files contain no `.hi-super-dev` dependency
and no skip or xfail marker.


## Execution Boundaries During Verification

| Operation | Status |
|---|---|
| Controlled pytest build harness | `RUN` |
| Controlled Windows direct-child/grandchild process tree | `RUN` |
| POSIX process-group runtime | `NOT_RUN` on this Windows host |
| Python 3.11 C13 suite | `RUN` |
| Python 3.11 C07/C08/C10-C12 suites | `NOT_RUN` |
| Real OpenHarmony source staging | `NOT_RUN` |
| Real HAP build | `NOT_RUN` |
| SDK installation | `NOT_RUN` |
| hdc command | `NOT_RUN` |
| Device access or installation | `NOT_RUN` |
| xDevice execution | `NOT_RUN` |
| UI action or screenshot | `NOT_RUN` |
| CV610 execution | `NOT_RUN` |
| OpenHarmony source modification | `NOT_RUN` |
| Git AI modification | `NOT_RUN` |
| Commit | `NOT_RUN` during verification; local-only after review |
| Push | `NOT_RUN` |

## Resolved Test Contract Corrections

The independent test owner resolved the former three-case contract mismatch
without changing production behavior:

1. L2-only planning tests now require and replan the deterministic
   `C13-BUILD-<12 lowercase hex>` ID derived from the build context. They no
   longer require an unauthorized L3 run ID.
2. The clean-export test now requires the complete ordered attribute policy:
   two wildcard rules plus the eight exact CRLF paths. It still exports the
   candidate through `git archive HEAD` and validates every declared reference
   and supporting-evidence hash.

The focused correction passed 3/3. The fourth-review C13 gate subsequently
passed 435/435. No HAP or runtime success is inferred from these contract
tests.

## Independent Review

This verification record is not an acceptance vote. The current independent
verdict is stored separately in the C13 review report under
`.hi-super-dev/sdd/`. Commit is authorized only when that verdict is ready and
every Critical or Important finding is closed.

## Scoped Whitespace Gate

The following six upstream reference locations intentionally contain trailing
whitespace. Their bytes are protected by the reference hashes and must not be
normalized:

```text
tests/fixtures/hypium/reference/build.sh:20
tests/fixtures/hypium/reference/build.sh:39
tests/fixtures/hypium/reference/test/xts/acts/testfwk/uitest/entry/oh-package.json5:15
tests/fixtures/hypium/reference/test/xts/acts/testfwk/uitest/entry/src/main/module.json5:15
tests/fixtures/hypium/reference/test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/testability/TestAbility.ets:15
tests/fixtures/hypium/reference/test/xts/acts/testfwk/uitest/oh-package.json5:15
```

Run `git diff --check` over the complete candidate with exactly these two
pathspec exclusions:

```text
:(exclude)tests/fixtures/hypium/reference/**
:(exclude)tests/fixtures/hypium/reference-evidence/**
```

Every other path must pass without an exception. The scoped gate is complete
only when all declared reference and supporting-evidence hashes also match;
it does not permit any new whitespace error outside those frozen files.
