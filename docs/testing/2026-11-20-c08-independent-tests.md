# C08 Independent Route Boundary Tests

Status: ACCEPTED / 26 INDEPENDENT CASES PASS

Base snapshot: `f4a824cb766fcf2d020ef7c6058bc73cae12a0c5`

## Scope

This slice independently verifies the C08 single-entry routing decisions defined
by:

- `docs/architecture/2026-11-20-c08-routing-design.md`
- ICD section 9 in `docs/architecture/interface-control.md`
- detailed design section 8 in `docs/architecture/detailed-design.md`

The test file is `tests/routing/test_route_decision_boundaries.py`. It does not
modify production, schemas, or frozen fixtures.

Cross-entry `cross_contract` pairing and comparison remain C16 work. Real
repository consumption of `TC_GUI_043` is not claimed in this first test slice.

## Evidence Strategy

The tests reuse the existing routing helpers and frozen contract fixtures:

- `routing_case` and `create_design_bundle` establish the design fact source.
- `capability` and `probe_document` establish schema-valid probe evidence.
- `run_cli` invokes only the public `route_cases.py` boundary.
- `route_case_result` selects the exact case decision for assertions.

No confidence field is inserted into design or probe documents. Near-tie cases
use the defined `js_api` host domain with `node_js` and `js_binding_host`
capabilities. `framework_hint` remains a design field and never acts as
repository evidence.

The exit-4 boundary cases validate the public CLI error envelope separately from
the route document written by `--output`. They schema-validate the output file,
check its recalculated summary, and then inspect the blocked case record. The
CLI envelope is never treated as a `route_decision` document, and production is
not allowed to add a non-contract top-level `cases` field.

The draft fixture is loaded through its artifact contract. The runtime
`draft-test-cases.yaml` file is CRLF with raw SHA
`ebf7c4748fdde4809d0868343a4269bb03eeea7886c2c1d80a9b76dc1996a5e2`.
Route metadata must use the frozen normalized artifact SHA
`8f2102a24ed00679600d06399d35a9db45443c40cfcdabc0f14b7d67f10b45f2`.
The design and probe file hashes remain raw-byte SHA-256.

Input/output conflicts assert exit 2, unchanged input bytes and directory
trees, and no successful route document. Temporary Git repositories use the
existing empty global Git config only through the test process environment;
the user's global Git configuration is not modified.

## Cases

The file collects 25 parameterized cases from fifteen independent decision
groups:

1. Manual and blocked cases become explicit `capability_gap` records and retain
   their upstream reason text without producing a route.
2. Missing and empty `target_object`, `actions`, and `success_criteria` variants
   each fail with exit 3 and `input_blocker`, without output.
3. A schema type error wins over a simultaneous missing business field:
   exit 2 and `contract_error`, without output.
4. A cross-domain `framework_hint=gtest` cannot promote ready GTest evidence or
   move a `js_api` case out of its supported domain.
5. In the same domain, ready support status outranks a hint to a skeleton
   adapter.
6. A near tie between Node and binding-host candidates is blocked without a
   unique exact hint.
7. The same near tie is resolved only when the unique exact Node hint is present.
8. Incomplete supported-domain facts block instead of selecting an adapter by
   default.
9. Probe source-design and source-test path conflicts fail with exit 2 and no
   route output.
10. Two capability records for the same adapter, one ready and one skeleton,
    fail with exit 2 and no route output. Adapter-version metadata is supplied
    once so this does not duplicate the separate adapter-version test.
11. Duplicate adapter version metadata, both identical duplicates and conflicting
   versions, fails with exit 2 and no route output.
12. Draft routing is rejected without `--allow-draft`; explicit allowance
   preserves draft context, hashes, and closed eligibility flags.
13. An output path equal to the design or probe input fails with exit 2 and
    leaves both input files and their containing directory trees unchanged.
14. A ready temporary Git repository is made dirty before probing. A second
    edit of the same golden file keeps the porcelain bytes and status digest
    unchanged, but route still fails exit 2 because the file SHA changed.
15. An external synthetic ready probe is recorded as `supplied_snapshot`; a
    C07 live probe is first marked with live/current semantic validation, then
    deleting the real repository root makes reuse fail exit 2 without output.

## Collection and Prior RED

Collection command:

```powershell
.\.venv\Scripts\python.exe -B -m pytest tests/routing/test_route_decision_boundaries.py --collect-only -q
```

Observed collection:

- Collected: 25
- Collection or import errors: 0

Historical RED before the SE-review additions:

- Collected: 17
- Passed: 0
- Failed: 17
- Collection errors: 0

Every historical failure has the same explicit cause:

```text
RED: production CLI is missing: scripts/route_cases.py
```

Evidence:

`\.hi-super-dev/sdd/evidence/2026-11-20/c07/c08-route-boundaries-before-v2.xml`

This is a pre-implementation RED observation, not a product conclusion. C07
closeout remains the first priority. The expanded 25-case file will not repeat
the known missing-CLI RED and will run only after the C08 public CLI exists. It
will not be mixed with C16 dual-entry cases.

## Gaps

- No numeric confidence formula is invented. Near-tie behavior is exercised only
  through the concrete Node/binding host case shape allowed by the fixed matrix.
- Cross-domain hint behavior is asserted through decision outcome, not an
  invented schema field.
- Empty `target_object` means an empty object, which passes the published type
  schema but remains a business-input blocker.
- C16 dual-entry pairing, duplicate vector keys, and cross-vector pairing remain
  out of scope for this file.
- Real `TC_GUI_043` routing is covered by the final SE acceptance below.

## Final acceptance update

The independent suite now has 26 cases. The added case deterministically covers
transient Windows `WinError 32` cleanup locks with a 10 ms poll and one-second
deadline; unrelated exceptions and timeout remain failures. The complete C08
production set passed 71/71 in the final SE recheck.

The public draft pair passed 2/2 after the test fixture was corrected to bind
the raw CRLF design bytes. The two registry/fixture checks also passed in
capture-in-progress static mode. No production hash rule or public assertion
was weakened.

See `docs/testing/2026-11-20-c08-routing-verification.md` for the final matrix,
real route and evidence links.
