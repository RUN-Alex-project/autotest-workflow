# C13 Fifth-Review Independent Tests

Date: 2026-11-24

## Scope

The fifth independent review found source compatibility and freshness, HAP
lexical identity, XML namespace, classification, timestamp, path-metadata,
documentation, whitespace-gate, and build-timeout gaps. The independent test
owner converted them into executable controls before production repair.

The binding contract is
`docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`, section
`Fifth Review Corrections`. This document preserves the RED evidence; final
SE results are recorded in
`docs/testing/2026-11-24-c13-hypium-adapter-verification.md`.

## Frozen Test Files

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `376e424d24dc227c8648e5e86106aa29ad90b4de232b3808396e163235f1a176` |
| `tests/adapters/test_hypium_evidence.py` | `49342999e61623f340088d3fac237609d13dd40100c51e869a8a285e90958708` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `a6d1344f9bde1c1f88bbc18dda18e1797185d458f2cfa297f3948a121d724ad0` |

Collection increased from 435 to 497 tests. No skip or xfail marker and no
`.hi-super-dev` dependency exists in the test files.

## RED Evidence

| Gate | Result | Meaning |
|---|---:|---|
| Minimal reproduction | 8/8 failed | Git eligibility, HAP substitution, namespaced XML, contradictory classification, staged drift, timestamps, and timeout |
| Focused fifth-review contract | 50 failed, 15 passed | 65 cases covering all new findings and positive controls |
| Complete C13 strict run | 447 passed, 50 failed | 497 collected, zero errors and zero skipped |

The failures were behavioral assertion failures, not import, collection,
fixture-setup, or runtime errors.

Evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/fifth-review-red/
```

Full strict JUnit SHA-256:

`92484d57ce3e4f5ee44dbb485e47e3a31f72d4c9de09f8da143166547fea3110`

## Source And HAP Controls

Normal Git directories and worktree `.git` files are eligible source metadata
and are consistently excluded from canonical hashing and stage copying.
Shared test repositories and mismatched source/build roots remain invalid.
The original source cannot contain a top-level `out` at stage time.

After build, source-only revalidation excludes only top-level `out`. Changed,
added, deleted, and nested-output source files fail before manifest projection
and during L3 normalization. Controlled harness markers live under the run
root, not the staged source tree.

HAP records require an exact canonical relative path and basename. Same-root
final links, linked components, junctions, byte-identical role swaps, renamed
copies, and absolute-inside-root paths all fail. Hash, current size, parent,
and run ID remain bound.

## XML, Classification, And Time Controls

Only namespace-free `testsuites`, `testsuite`, and `testcase` elements are
accepted. Namespaced failure/skipped/nested-suite elements and unexpected
standard elements cannot bypass the exactly-one-suite/case rule.

Pass classification has exact keys and null failure/reason fields. Contrary
top-level verdict, failure class, or reason code fails. All six
execution-evidence artifact paths must match both top-level values and
canonical roles.

Date-only timestamps and reversed root intervals fail in both space-separated
and `T`-separated forms. Full datetime values retain the approved naive offset
and current-run bounds. Capture applies the same grammar and ordering.

## Timeout And Compatibility

The build plan and CLI carry the timeout into `subprocess.run`. A short real
controlled child timeout produces a retained log, exit 124, a failed
incomplete receipt with `timed_out=true` and `timeout_seconds`, and no success
HAP/build manifest. Successful receipts carry `timed_out=false`.

During the independent RED run, C10-C12 passed 274/274, C08 passed 71/71, C07
pure passed 9/9 with 5 deselected, and C07 boundaries plus schema passed
40/40. The unchanged real producer integration remained 38/38 green.

No real OpenHarmony source staging, HAP build, SDK installation, hdc command,
device access, xDevice execution, UI action, screenshot, CV610 execution,
fixture/schema/Git AI change, commit, push, or C14 work was performed by the
test owner. The controlled process, dummy HAP bytes, and receipts are process
contract evidence only.
