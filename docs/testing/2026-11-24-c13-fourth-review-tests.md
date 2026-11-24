# C13 Fourth-Review Independent Tests

Date: 2026-11-24

## Scope

The fourth independent review found build/source identity, L3 receipt binding,
timestamp, XML structure, evidence-list, HAP-size, and documentation gaps.
The independent test owner converted those findings into executable controls
before production repair. The binding design is
`docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`, section
`Fourth Review Corrections`.

This document records the test contract and RED evidence. Final SE results and
exact runtime hashes are recorded separately in
`docs/testing/2026-11-24-c13-hypium-adapter-verification.md`.

## Frozen Test Files

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `c0b7bfaadc1e712f6d6732c5986358893a2c4c8dd5f9ad4128208ebc5f92ae55` |
| `tests/adapters/test_hypium_evidence.py` | `85e72734de97d45f8ca358e7d7c56a77d33ef17328d36255a192d9f9a3b36f0a` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `a6d1344f9bde1c1f88bbc18dda18e1797185d458f2cfa297f3948a121d724ad0` |

The collection increased from 361 to 435 tests. No skip or xfail marker and no
`.hi-super-dev` dependency exists in these files.

## RED Evidence

| Gate | Result | Meaning |
|---|---:|---|
| Minimal reproduction | 6/6 failed | Missing stage digest, scalar evidence paths, nested suite outcomes, and naive offset support |
| Focused fourth-review contract | 64 failed, 7 passed | 71 cases covering every new finding and positive control |
| Complete C13 strict run | 330 passed, 105 failed | 435 collected, zero errors and zero skipped |

The failures were assertion failures caused by missing production behavior,
not collection, import, fixture-setup, or test-runtime errors.

Evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/fourth-review-red/
```

Full strict JUnit SHA-256:

`7d29916a58de700a5410423346ee205850cf12929d57fef25f4144c772ef2e8e`

## Build And L3 Contract

The tests independently compute the canonical source-tree digest. Stage must
receive that approved digest, verify original and staged trees, and preserve
the approved `build.sh` bytes. Build rejects staged source/script changes and
a pre-existing output root.

The successful evidence order is:

1. A real child process creates three new controlled HAP files and a combined
   build log.
2. Production writes the HAP manifest.
3. Production writes the execution receipt binding the stage and HAP manifests.
4. Production writes the build manifest as a projection of those documents.

L3 normalization must require and open both `stage-manifest.json` and
`build-execution.json`. Approved inputs, receipt, manifests, and every HAP
parent must resolve to one contained output root. Deleted or altered receipts,
manifests, script bytes, source files, and HAPs cannot pass. The verification
plan no longer contains a separate post-build manifest step.

The positive fixture calls real `stage_source()` and `execute_build()` and
feeds their outputs into `normalize_result()`. Only the existing
`_process_build_argv()` seam is substituted with a real Python child process.
The staged `build.sh` is not replaced, and success receipts or manifests are
not hand-written by the fixture.

This is a controlled process-contract harness, not a real OpenHarmony build.

## Remaining Controls

- A declared naive timestamp offset is required and applied consistently to
  xDevice XML and task-log capture. Positive controls use non-UTC `+08:00`
  with both space-separated and `T`-separated forms.
- Exactly one total xDevice suite and one selected testcase are accepted;
  nested failure or skipped summaries cannot be hidden.
- `evidence_paths` must be a unique list of non-empty strings. Scalar,
  mixed-type, duplicate, and empty forms cannot pass or raise.
- HAP `size_bytes` must be a non-boolean integer equal to current file size in
  approved build, approved run, and execution-evidence records.
- The previous real static producer integration remains unchanged and green.

## Compatibility And Boundary

During the independent RED run, C10-C12 passed 274/274, C08 passed 71/71, C07
pure passed 9/9 with 5 deselected, and C07 boundaries plus schema passed
40/40.

No real OpenHarmony source staging, HAP build, SDK installation, hdc command,
device access, xDevice execution, UI action, screenshot, CV610 execution,
schema/fixture change, Git AI change, commit, push, or C14 work was performed
by the test owner.
