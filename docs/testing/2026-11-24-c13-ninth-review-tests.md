# C13 Ninth-Review Independent Tests

Date: 2026-11-24

## Scope

The ninth independent review closed every Critical and Important finding and
left one Minor error-boundary gap: deeply nested JSON can raise
`RecursionError` through normalization or capture. The independent test owner
converted that gap into eight public-path controls before production repair.

The binding contract is
`docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`, section
`Ninth Review Corrections`.

## Frozen Test Files

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `b456c8b4befd2ed2c2bd41a8c18e0d2d5f123da25d6bc64af242a1bb89555046` |
| `tests/adapters/test_hypium_evidence.py` | `1ec64afd63c5a431a4bd031756a606ff0dcae5fca3b8cc32a46b6c9a1b9eb887` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `ed75cac06a44a12b3476f97b2ce5176e9309403c4ae53b6ff3b15724976aa02b` |

Collection increased from 606 to 614 tests. No collection error, skip, xfail,
or `.hi-super-dev` test dependency is present.

## Dual-Runtime RED

| Gate | Python 3.14.3 | Python 3.11.4 |
|---|---:|---:|
| Focused | 8 failed | 8 failed |
| Complete C13 strict | 606 passed, 8 failed | 606 passed, 8 failed |

Both complete runs collected 614 tests with zero errors and zero skipped.
All 606 previous tests remained passing. The eight new cases directly expose
`RecursionError` or its recursive dump-validator equivalent.

Evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/ninth-review-red/
```

Full strict JUnit SHA-256:

- Python 3.14: `a7b9e9d2567cec281e29bd898adff6695e40dc1fbce6ad2c38cfdfb81edb5181`
- Python 3.11: `e252a15006fdc4a689c774c88d67f8d5e87f1b3a377144307181762566fbdd44`

## Public Normalization Boundaries

The following paths use 50000-level nested JSON so the actual recursion
boundary is reached on both runtimes rather than passing early through an
unrelated mapping mismatch:

- execution-context probe JSON: `hypium_plan_context_stale`;
- route-decision JSON: `hypium_plan_context_stale`;
- xDevice `devices` JSON: `hypium_xdevice_result_devices_invalid`;
- raw dumpLayout JSON: `hypium_dump_layout_malformed`.

Normalization must return a schema-shaped non-pass result without an escaped
exception. The tests also reject any attempt to call
`sys.setrecursionlimit()`.

## Loader, Validator, And Capture Boundaries

- Adapter manifest loader returns `None` for 50000-level JSON.
- Evidence manifest loader raises controlled `EvidenceError`, not
  `RecursionError`.
- Recursive dump-node validation returns `False` for a 5000-level tree.
- Capture with a 5000-level dumpLayout object exits exactly 2, prints no
  traceback, and writes neither raw dump nor capture manifest.

The separate capture diagnostic confirms the pre-fix behavior was exit 1 with
a traceback and no artifacts. This issue does not create a false pass; it is a
deterministic error-boundary defect.

## Compatibility And Boundary

Compatibility suites passed on Python 3.14: C10-C12 274/274, C08 71/71, C07
pure 9/9 with 5 deselected, and C07 boundaries plus schema 40/40.

Python 3.11 execution covers the focused matrix and complete C13 suite only.
C07, C08, and C10-C12 on Python 3.11 remain `NOT_RUN`.

No real OpenHarmony source staging, HAP build, SDK installation, hdc command,
device access, xDevice execution, UI action, screenshot, CV610 execution,
POSIX process-group runtime execution, fixture/schema/Git AI change, commit,
push, or C14 work was performed by the test owner.
