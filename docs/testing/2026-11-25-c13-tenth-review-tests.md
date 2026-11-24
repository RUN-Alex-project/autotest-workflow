# C13 Tenth-Review Independent Tests

Date: 2026-11-25

## Scope

The tenth independent review retained zero Critical and Important findings
and identified two remaining recursion boundaries: public deep-coordinate
normalization on Python 3.11 and four producer JSON parsers. The independent
test owner converted them into eight public-path controls before production
repair.

The binding contract is
`docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`, section
`Tenth Review Corrections`.

## Frozen Test Files

| File | SHA-256 |
|---|---|
| `tests/adapters/test_hypium_adapter.py` | `2b25d9acc36598af08d53404f10b559cb82bf57fdd5f0d549105c812160a8107` |
| `tests/adapters/test_hypium_evidence.py` | `1ec64afd63c5a431a4bd031756a606ff0dcae5fca3b8cc32a46b6c9a1b9eb887` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | `5cfa5c43517a082beb6d35b47d74cfb898970621f69b7804a7ff283ce7e9553f` |

Collection increased from 614 to 622 tests. No collection error, skip, xfail,
or `.hi-super-dev` test dependency is present.

## Dual-Runtime RED

| Gate | Python 3.14.3 | Python 3.11.4 |
|---|---:|---:|
| Focused | 4 passed, 4 failed | 1 passed, 7 failed |
| Complete C13 strict | 618 passed, 4 failed | 615 passed, 7 failed |

Both complete runs collected 622 tests with zero errors and zero skipped.
All 614 previous tests remained passing. The 991-level coordinate payload is
decoded in a fresh thread so the fixture itself does not consume the runtime
recursion budget or change the global limit.

Evidence:

```text
.hi-super-dev/sdd/evidence/2026-11-24/c13/tenth-review-red/
```

## Deep Public Coordinates

JSON-loadable 991-level arrays are passed as `case_id`, `contract_id`, and
`vector_id`. Python 3.11 raises while encoding the invalid identifier digest;
Python 3.14 returns blocked. The new contract requires schema-shaped
`hypium_result_coordinates_malformed` on both runtimes with a stable
`INVALID_<KIND>_<16 lowercase hex>` identifier and no global limit change.

Ordinary invalid identifiers retain their exact historical hashes:

- case: `INVALID_CASE_f1e2dcb417517388`;
- contract: `INVALID_CONTRACT_ee268a71b05de985`;
- vector: `INVALID_VECTOR_5994471abb01112a`.

## Producer JSON Boundaries

The public producer paths, not only private helpers, are covered with
50000-level nested JSON:

- `reference-provenance.json`: return `False` and a non-ready public probe;
- C13 `Test.json`: return no configuration match and a non-ready capability;
- `package.json`: return `None` and complete the public scan;
- CppTestLite `Test.json`: return `None` and a non-ready capability.

All four currently leak `RecursionError` on both runtimes. The correction must
return the existing malformed/non-ready outcomes without a producer traceback.

## Compatibility And Boundary

Compatibility suites passed on Python 3.14: C10-C12 274/274, C08 71/71, C07
pure 9/9 with 5 deselected, and C07 boundaries plus schema 40/40.

Python 3.11 execution covers the focused matrix and complete C13 suite only.
C07, C08, and C10-C12 on Python 3.11 remain `NOT_RUN`.

No real OpenHarmony source staging, HAP build, SDK installation, hdc command,
device access, xDevice execution, UI action, screenshot, CV610 execution,
POSIX process-group runtime execution, fixture/schema/Git AI change, commit,
push, or C14 work was performed by the test owner.
