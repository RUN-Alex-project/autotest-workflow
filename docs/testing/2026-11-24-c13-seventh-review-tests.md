# C13 Seventh-Review Independent Tests

Date: 2026-11-24

## Scope

The seventh independent review closed the sixth-review findings on Python
3.14 and identified a Python 3.11 junction-compatibility defect plus two
malformed-XML error-boundary gaps. The independent test owner converted them
into executable controls before production repair.

The binding contract is
`docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`, section
`Seventh Review Corrections`. The Python 3.11 runtime floor is retained.

## Frozen Test Files

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `a4badb7b076c430942b3567cdbda2936e77fac5d69665181f25432ba6da67adf` |
| `tests/adapters/test_hypium_evidence.py` | `6cf96a88f3068153b8f356f360f9538a303fbd532bf38d36631adc5506ef92d2` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `ed75cac06a44a12b3476f97b2ce5176e9309403c4ae53b6ff3b15724976aa02b` |

Collection increased from 570 to 582 tests. No collection error, skip, xfail,
or `.hi-super-dev` test dependency is present.

## Dual-Runtime RED

| Gate | Python 3.14.3 | Python 3.11.4 |
|---|---:|---:|
| Focused | 1 passed, 11 failed | 1 passed, 11 failed |
| Complete C13 strict | 571 passed, 11 failed | 571 passed, 11 failed |

Both complete runs collected 582 tests with zero errors and zero skipped.
All 570 previous tests remained passing. The 11 failures were the same
behavioral gaps on both runtimes.

Evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/seventh-review-red/
```

Full strict JUnit SHA-256:

- Python 3.14: `8c53412adf4e31fc1d59d1558a22ae0d9772c0400806150d78bcb3a0f141fb35`
- Python 3.11: `0db2ecf56ab425ad23f7556504df993f97e3ac9097394c39f288a0306fbf6e57`

## Python 3.11 Junction Evidence

Python 3.11.4 was installed in an isolated evidence-local venv without
changing global Python or downloading a browser. `Path.is_junction` is absent
on this runtime.

The existing system junction and a controlled `mklink /J` junction both have
the reparse-point attribute and `is_symlink() == False`. Before repair, all
three production guards missed these junctions when `Path.is_junction` was
unavailable. Forced `os.lstat` failure was also not fail-closed.

The new controls exercise:

- adapter and evidence link predicates directly;
- producer supporting-evidence validation through `probe_repository()`;
- real junctions with `Path.is_junction` removed;
- controlled `lstat` failures.

The earlier junction matrix also passed on 3.11 for unrelated path reasons,
so it is not used as a substitute for these direct predicate and producer
checks.

## XML Error Boundaries

Root, suite, and selected-testcase `failures` values containing 5000 decimal
digits previously escaped normalization as `ValueError`. The new contract
requires a schema-valid non-pass result without changing Python's global
integer conversion limit. Ordinary outcome counts remain a positive control.

Malformed result XML `<testsuites` previously leaked `ParseError`, making the
capture CLI exit 1 with a traceback. The new contract requires a controlled
exit 2, no traceback, and no dump or capture manifest on both runtimes.

All previous source, HAP, receipt, process-tree, XML, classification,
timestamp, and producer contracts remain active.

## Compatibility And Boundary

Compatibility suites passed on Python 3.14: C10-C12 274/274, C08 71/71, C07
pure 9/9 with 5 deselected, and C07 boundaries plus schema 40/40.

Python 3.11 execution covers the focused matrix and complete C13 suite only.
C07, C08, and C10-C12 on Python 3.11 are `NOT_RUN`.

No real OpenHarmony source staging, HAP build, SDK installation, hdc command,
device access, xDevice execution, UI action, screenshot, CV610 execution,
POSIX process-group runtime execution, Playwright browser installation,
fixture/schema/Git AI change, commit, push, or C14 work was performed by the
test owner.
