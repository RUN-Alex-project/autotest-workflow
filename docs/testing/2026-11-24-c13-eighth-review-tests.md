# C13 Eighth-Review Independent Tests

Date: 2026-11-24

## Scope

The eighth independent review confirmed the Python 3.11 junction and
`ParseError` fixes, then identified an interpreter-independent numeric-bound
gap and two additional XML/JSON error-boundary gaps. The independent test
owner converted them into executable controls before production repair.

The binding contract is
`docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`, section
`Eighth Review Corrections`.

## Frozen Test Files

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `f0cffcb3bda6bcb8fdd1947a60a85ee4e68606601719dce2193101977247f1f4` |
| `tests/adapters/test_hypium_evidence.py` | `03f1278c6a72fe64e7a7adab3d0f9ebce11a889c5f7fa18efc1c415b4ac296c8` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `ed75cac06a44a12b3476f97b2ce5176e9309403c4ae53b6ff3b15724976aa02b` |

Collection increased from 582 to 606 tests. No collection error, skip, xfail,
or `.hi-super-dev` test dependency is present.

## Dual-Runtime RED

| Gate | Python 3.14.3 | Python 3.11.4 |
|---|---:|---:|
| Focused | 10 passed, 14 failed | 10 passed, 14 failed |
| Complete C13 strict | 592 passed, 14 failed | 592 passed, 14 failed |

The focused set contains 24 cases. Both complete runs collected 606 tests
with zero errors and zero skipped. All 582 previous tests remained passing.

Evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/eighth-review-red/
```

## Interpreter-Independent Counter Bound

The negative controls run with `-X int_max_str_digits=0`, so Python's default
integer-string limit cannot hide missing validation. Root, suite, and selected
case `failures` values containing 5000 zeroes or 5000 nines must fail before
`int()` and must not pass.

The approved independent maximum is 18 decimal digits. Ordinary zero and
small counters remain valid. No test changes the process-wide integer limit.

## XML And JSON Error Boundaries

An XML declaration using `encoding="does-not-exist"` must not leak
`LookupError`. Adapter normalization returns a stable non-pass result; capture
exits 2 without a traceback and writes no dump or capture manifest.

Execution-context probe/route JSON and raw dumpLayout JSON containing a
5000-digit numeric literal must not leak `ValueError`. Normalization returns a
stable non-pass result, while ordinary JSON behavior remains unchanged.

All previous junction, process-tree, timeout, receipt, HAP, XML, timestamp,
classification, and producer contracts remain active.

## Compatibility And Boundary

Compatibility suites passed on Python 3.14: C10-C12 274/274, C08 71/71, C07
pure 9/9 with 5 deselected, and C07 boundaries plus schema 40/40.

Python 3.11 execution covers the focused matrix and complete C13 suite only.
C07, C08, and C10-C12 on Python 3.11 remain `NOT_RUN`.

No real OpenHarmony source staging, HAP build, SDK installation, hdc command,
device access, xDevice execution, UI action, screenshot, CV610 execution,
POSIX process-group runtime execution, fixture/schema/Git AI change, commit,
push, or C14 work was performed by the test owner.
