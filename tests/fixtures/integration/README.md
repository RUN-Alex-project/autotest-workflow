# Dynamic formal-gate integration fixtures

The formal-gate tests do not commit a ready-to-run acceptance bundle. Each
test builds a complete synthetic workspace below pytest's `tmp_path`, so hash
mutations cannot leak into another test.

The generated bundle contains one final/formal workflow run with completed
prior stages, an automated case with a passed L2 result, an adjacent `not_run`
result, a manual acceptance item with an actual hash and registered reviewer,
and a blocked case covered by an approved SE exclusion. A later SE
TEST_REVIEW approval closes the acceptance chain. Release-gate tests add an
independent, unexpired authorization bound to the same run.

For the release chain, a normal stage transition moves `DELIVERY` from
`pending` to `in_progress`, and the `release_gate` event uses the
`in_progress -> ready_for_review` migration from section 10.3. The gate
eligibility flags, not an undocumented `in_progress -> approved` shortcut, are
the release assertions.

Field basis:

- `docs/architecture/detailed-design.md` sections 4.10-4.13, 10.1.1, 10.2,
  and 10.3;
- `docs/architecture/interface-control.md` sections 2 and 12;
- approved `TEST-ACCEPT-*`, `TEST-E2E-004`, and `TEST-E2E-005` cases.

The production entry point is always:

```text
python scripts/autotest_workflow.py record-stage \
  --run <run.yaml> --event <event.yaml> --output <new-run.yaml>
```

No positional event token is used. Negative tests mutate one field or one
run-relative archive from the positive structure and rebuild the event hashes
so the intended check is independently exercised.

Deferred from this first batch: resume/invalidation, installation, real pilot
repositories, browser checks, external CI, device actions, and upstream
design/implement acquisition before the formal gate.
