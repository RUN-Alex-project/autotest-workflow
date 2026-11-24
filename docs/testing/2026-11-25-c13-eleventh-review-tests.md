# C13 Eleventh-Review Independent Tests

Date: 2026-11-25

## Scope

The eleventh independent review retained zero Critical and Important findings
and identified oversized integer coordinates/provenance, producer/adapter
origin metadata disagreement, and an under-specified Windows clean-status
command. The independent test owner converted them into public controls before
production repair.

The binding contract is
`docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`, section
`Eleventh Review Corrections`.

## Frozen Test Files

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `d0a3d655160f5ca21b4f1b25406e1b8884e79821abd6cc091e9428fe24bddb8e` |
| `tests/adapters/test_hypium_evidence.py` | `1ec64afd63c5a431a4bd031756a606ff0dcae5fca3b8cc32a46b6c9a1b9eb887` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `6ddbe47d61675da4a712ed91d43b786fad68ec5053084f61206d62be5623c6b9` |

Collection increased from 622 to 633 tests. No collection error, skip, xfail,
or `.hi-super-dev` test dependency is present.

## Dual-Runtime RED

| Gate | Python 3.14.3 | Python 3.11.4 |
|---|---:|---:|
| Focused | 4 passed, 7 failed | 4 passed, 7 failed |
| Complete C13 strict | 626 passed, 7 failed | 626 passed, 7 failed |

Both complete runs collected 633 tests with zero errors and zero skipped.
All 622 previous tests remained passing.

Evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/eleventh-review-red/
```

## Numeric Evidence Controls

`case_id`, `contract_id`, and `vector_id` set to `10**5000` must not leak
`ValueError` or `RecursionError`. Public normalization returns schema-shaped
`hypium_result_coordinates_malformed`. The exact small-integer identifier
`INVALID_VECTOR_5994471abb01112a` remains unchanged.

A provenance document containing a 5000-digit integer must return `False` and
a non-ready public probe instead of aborting during integer conversion.

## Origin Metadata Controls

The public producer and adapter are tested independently with forged values:

- `source_root=/forged/openharmony`;
- `source_host=192.0.2.44`.

Neither may report ready. The exact recorded origin remains
`/home/jiangsongrun/aiottest2/openharmony` and `192.168.81.180`; the local
fixture location itself remains path-independent.

## Windows Clean-Status Control

The verification record must include the explicit command:

```powershell
git -c core.longpaths=true status --short --branch
```

The setting is per-command and does not alter repository or system Git
configuration. SE separately executes this command and records the clean
result; production agents do not modify Git configuration.

## Compatibility And Boundary

Compatibility suites passed on Python 3.14: C10-C12 274/274, C08 71/71, C07
pure 9/9 with 5 deselected, and C07 boundaries plus schema 40/40.

Python 3.11 execution covers the focused matrix and complete C13 suite only.
C07, C08, and C10-C12 on Python 3.11 remain `NOT_RUN`.

No real OpenHarmony source staging, HAP build, SDK installation, hdc command,
device access, xDevice execution, UI action, screenshot, CV610 execution,
POSIX process-group runtime execution, fixture/schema/Git AI change, commit,
push, or C14 work was performed by the test owner.
