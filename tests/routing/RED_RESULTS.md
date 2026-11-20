# Routing RED Result

Base snapshot: `e70383d`

Acceptance snapshot:

- `docs/reviews/contract-test-design-approval.json` is approved.
- The current `docs/testing/interface-test-cases.yaml` Git blob is
  `38f2356e91c4c9ab359b8315279b105375c6b894`, matching the approved snapshot.

Commands:

```powershell
python -m pytest tests/routing --collect-only -q
python -m pytest tests/routing -q --tb=no -ra
```

Results:

- Collected: 60
- Collection or import errors: 0
- Failed: 60
- Passed: 0
- Skipped: 0
- Xfailed: 0

Failure buckets:

- `scripts/route_cases.py` missing: 43 tests
- `scripts/probe_repository.py` missing: 14 tests
- `scripts/validate_handoff.py` missing: 2 tests
- Task 6 production probe/route modules missing: 1 manifest test

The failures are explicit RED assertions. No test was converted to skip or
xfail, and no fixture or collection error was hidden as a product failure.

Covered in this slice:

- Temporary Git fixtures distinguish `ready`, `skeleton`, `unsupported`, and
  `unknown`.
- Ready, skeleton, unsupported, and unknown probe results map to routed,
  capability-gap, or blocked decisions with the required exit semantics.
- The single-route matrix covers pytest device, GTest Host/device, CppTestLite,
  pure JS, JSI/NAPI binding Host, jsunit_lite, ArkTS, generic UI, and Hypium UI.
- Every matrix route is also checked with a missing runner and with unknown
  evidence.
- Dual routing keeps JS and Native side metadata distinct and maps one
  skeleton/unknown side to a gap/blocked decision.
- A verification report with one `not_run` side requires a `not_run`
  comparison and cannot infer `passed` from the other side.
- Registry version, adapter version, design hash, test-case hash, null source
  metadata, changed probe evidence, and golden-sample changes invalidate old
  ready evidence.

Not covered in this first slice:

- `TEST-ROUTE-012` multi-interface scenario composition. The accepted
  documents describe the outcome but do not define a component-join input
  shape, so no new contract was invented.
- Manual/blocked automation cases, low-confidence/tie/hint disambiguation,
  legacy mapping, and mixed-summary route cases.
- Dual missing-side, duplicate-vector, and cross-vector pairing are not driven
  through a fabricated adapter result. Contract-shape rejection remains with
  the existing route schema tests.
- Route-to-execution-to-comparison `not_run` propagation remains a Task 7
  verification integration item. This slice validates the published
  verification-report contract only.
- Real-repository evidence acquisition and symlink/security probes are outside
  this task's allowed environment.
