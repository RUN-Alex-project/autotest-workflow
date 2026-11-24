# C13 Sixth-Review Independent Tests

Date: 2026-11-24

## Scope

The sixth independent review closed all fifth-review findings and identified
case outcome attributes, process-tree lifecycle, timeout identity, aware task
timestamps, reused-run manifests, plan consistency, and comment-only describe
gaps. The independent test owner converted them into executable controls
before production repair.

The binding contract is
`docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`, section
`Sixth Review Corrections`. This document preserves RED evidence and platform
boundaries; final SE results are recorded separately.

## Frozen Test Files

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `06d2fcc4e6f143f1994bf4cfa9b95ded199339bd4e52977f5a937cf353e79d42` |
| `tests/adapters/test_hypium_evidence.py` | `800e5855eae63c78cd5683322f69097148f77396d3fbe21ba5128e8a74b2e75f` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `4e559cffaa69d85c34df940eb0055b05d8c6b64341dd871c90b67d2b27798291` |

Collection increased from 497 to 570 tests. No collection error, skip, xfail,
or `.hi-super-dev` test dependency is present.

## RED Evidence

| Gate | Result | Meaning |
|---|---:|---|
| Minimal reproduction | 7/7 failed | All six review areas |
| Focused sixth-review contract | 54 failed, 22 passed | 76 cases with new matrices and positive controls |
| Complete C13 strict run | 512 passed, 58 failed | 570 collected, zero errors and zero skipped |

The initial invalid integration fixture was rejected as a false RED and
corrected by binding its temporary provenance to the changed source bytes.
The final failures are behavioral assertion failures.

Evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/sixth-review-red/
```

Full strict JUnit SHA-256:

`ff29af855f44b2e85576d20288544b4a0698916f7bd2e539a8a3fad5ece63c92`

## Process-Tree Evidence

The Windows controlled test uses a real direct Python child and grandchild,
an inherited `logs/build.log` writer, a 0.2-second timeout, and a bounded
one-second observation interval.

Before production repair, timeout returned 124 and killed the direct process,
but the grandchild remained alive and changed the log after the executor had
hashed it. Normal completion likewise returned a manifest while the grandchild
retained the writer and changed the log after return.

The new contract requires:

- suspended Windows creation, Job Object assignment before resume, and
  kill-on-close ownership;
- full-tree termination and zero active processes before log hashing;
- a dedicated POSIX process group and group termination;
- no surviving direct child, grandchild, or inherited writer on normal or
  timeout return;
- a stable log hash across the observation interval and no success manifests
  on timeout.

Windows process-tree behavior is directly exercised. POSIX process-group
runtime execution remains `NOT_RUN` on this Windows host; the implementation
contract is not presented as a POSIX test result.

## Remaining Controls

- Root, suite, and selected-case failure/error attributes accept only absent
  or numeric zero. Negative, fractional, nonnumeric, and nonzero values fail.
- Approved build timeout 3600 is identical in plan, CLI/API, successful
  receipt, build manifest, and L3 normalization. Short values belong only to
  isolated timeout tests.
- Reused HAP/build success manifests are rejected before launch.
- The dumpLayout marker line carries exactly one full timestamp. Aware `Z`
  and non-UTC offsets retain their own instant; naive values use the approved
  offset. Earlier-line fallback, missing, multiple, malformed, and date-only
  values fail.
- Comment-only describe cannot own an executable `it` node. The temporary
  provenance is content-bound so parser behavior cannot be hidden by stale
  fixture hashes.

All previous source, HAP, receipt, XML, classification, timestamp, and real
executor-to-normalize contracts remain active.

## Compatibility And Boundary

During the independent RED run, C10-C12 passed 274/274, C08 passed 71/71, C07
pure passed 9/9 with 5 deselected, and C07 boundaries plus schema passed
40/40.

No real OpenHarmony source staging, HAP build, SDK installation, hdc command,
device access, xDevice execution, UI action, screenshot, CV610 execution,
POSIX runtime execution, fixture/schema/Git AI change, commit, push, or C14
work was performed by the test owner. Controlled processes, dummy HAPs, and
receipts are process-contract evidence only.
