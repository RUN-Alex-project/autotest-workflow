# C05/C07 Independent Test Report

Date: 2026-11-20

Status: PASS for the independent test scope below, with explicit coverage gaps.

Base commit: `f4a824cb766fcf2d020ef7c6058bc73cae12a0c5`

The implementation worktree remained at the requested base commit. This report
does not include a Git commit, reset, fixture rewrite, schema edit, dependency
installation, device action, CI action, browser action, or network request.

## Scope

The review basis was:

- `docs/architecture/2026-11-20-c07-repository-probe-design.md`
- ICD section 8 in `docs/architecture/interface-control.md`
- `tests/mindmap/test_semantic_drift.py`
- `tests/routing/test_repository_probe.py`

Only these independent test artifacts were added for C05/C07:

- `tests/mindmap/test_context_diagnostics.py`
- `tests/routing/test_probe_schema_states.py`
- `tests/routing/test_probe_boundaries.py`

The C05 tests use the public `compare_case_semantics.py` CLI. C07 boundary tests
invoke the public `probe_repository.py` CLI, except the explicitly requested
direct regression for `mask_config_excerpt`.

No production or schema file was edited by this independent test session. No
frozen fixture was changed.

## Final Results

### C05

Command:

```powershell
python -m pytest tests/mindmap/test_context_diagnostics.py -q --tb=short --junitxml=.hi-super-dev/sdd/evidence/2026-11-20/c07/c05-context-diagnostics-final.xml
```

Result: `7 passed`.

The tests independently assert:

- actions-only and success-criteria-only changes exit 3 while
  `context_equal=true`;
- case addition and removal exit 3 with the exact changed case ID;
- document-context-only drift exits 3 with `context_equal=false`, exact diff
  paths, a zero case-change count, and all case records `unchanged`;
- context-plus-case drift reports both dimensions;
- NFC, CRLF/LF, and trailing-whitespace-equivalent context exits 0 while raw
  input descriptors remain observably different.

### Schema

Initial RED command:

```powershell
python -m pytest tests/routing/test_probe_schema_states.py -q --tb=short --junitxml=.hi-super-dev/sdd/evidence/2026-11-20/c07/schema-before.xml
```

Initial RED: `7 failed, 3 passed`.

The original schema incorrectly rejected empty implementation/execution arrays
for legitimate non-ready states and accepted a ready capability with no golden
sample.

Final command:

```powershell
python -m pytest tests/routing/test_probe_schema_states.py -q --tb=short --junitxml=.hi-super-dev/sdd/evidence/2026-11-20/c07/schema-final-v2.xml
```

Final result: `15 passed`.

Coverage includes:

- ready requires implementation, golden sample, and execution evidence;
- skeleton, unsupported, and unknown allow empty core-evidence arrays when a
  per-capability `missing` or `conflicting` reason exists;
- a global `errors[]` record does not substitute for a capability-specific gap;
- an invalid support-status enum still reports status plus the legacy empty
  implementation/execution paths.

### C07 Public Boundary

Final command:

```powershell
python -m pytest tests/routing/test_probe_boundaries.py -q --tb=short --junitxml=.hi-super-dev/sdd/evidence/2026-11-20/c07/probe-boundaries-final.xml
```

Final result: `25 passed`.

The independent file covers:

- README-only and source/sample-without-runner are never ready;
- top-level target source containing a file-write statement is statically read
  but not executed;
- comments-only or malformed INI/TOML is never runner evidence;
- a valid root `pytest.ini` remains effective beside ordinary `[project]`
  metadata in `pyproject.toml`;
- syntax-invalid Python and empty templates are not implementation evidence;
- `max-files` and `max-file-bytes` pressure degrades to `unknown` with a
  capability-local reason and exit 0;
- `.env` and private keys are not opened, while a relevant `config.yaml` token
  is absent from serialized output and from its masked excerpt;
- long unclosed PEM plus YAML block and quoted multiline secrets are masked;
- output and file-evidence hashes match real bytes read during the test;
- an output inside the target repository is rejected with exit 5 and no
  repository modification;
- unknown adapters exit 2 before repository access;
- empty design/explicit-adapter intersection exits 3;
- duplicate single-value arguments exit 2 before repository access;
- draft context and the frozen source hash are preserved only with explicit
  `--allow-draft`;
- `reports`, `test-results`, `allure-results`, and `htmlcov` are not read as
  static evidence; a sentinel inside them is not read or emitted;
- a top-level README without real evidence remains skeleton/unknown.

### Existing Pure Probe

Final command:

```powershell
python -m pytest tests/routing/test_repository_probe.py -q --tb=short -k "not route and not components" --junitxml=.hi-super-dev/sdd/evidence/2026-11-20/c07/existing-pure-probe-final.xml
```

Result: `9 passed, 5 deselected`.

Only pure probe tests were selected. Route-mapping and production-manifest tests
were left for their owning stages.

## Git Verification Environment

The user-level Git configuration on this machine includes a Git AI
`trace2.eventtarget` and `core.hookspath`. Git commands create
`.git/ai/working_logs/.../.archived_at` inside temporary repositories even when
the probe itself is read-only.

A targeted ready probe without isolation failed only on this extra `.git/ai`
file. Re-running the same test with a per-process empty `GIT_CONFIG_GLOBAL`
passed. Final test commands therefore set `GIT_CONFIG_GLOBAL` only in the test
process environment and set `GIT_CONFIG_NOSYSTEM=1`.

The user's global Git configuration was not modified. This is an environment
observation, not a C07 product write.

## Draft Fixture Source Hash

The checked-out `draft-test-cases.yaml` currently has 43 CRLF sequences:

- runtime raw-byte SHA-256:
  `ebf7c4748fdde4809d0868343a4269bb03eeea7886c2c1d80a9b76dc1996a5e2`
- frozen artifact/source SHA-256:
  `8f2102a24ed00679600d06399d35a9db45443c40cfcdabc0f14b7d67f10b45f2`

The independent test now asserts that C07 preserves the frozen-artifact source
hash from document context. No new normalization rule was introduced for
documentation or frozen sources. The CRLF working-tree versus frozen-source
convention is recorded here as a fixture fact.

## Evidence

| Evidence | Path |
|---|---|
| C05 final | `.hi-super-dev/sdd/evidence/2026-11-20/c07/c05-context-diagnostics-final.xml` |
| Schema initial RED | `.hi-super-dev/sdd/evidence/2026-11-20/c07/schema-before.xml` |
| Schema final | `.hi-super-dev/sdd/evidence/2026-11-20/c07/schema-final-v2.xml` |
| Existing pure probe final | `.hi-super-dev/sdd/evidence/2026-11-20/c07/existing-pure-probe-final.xml` |
| New C07 boundaries final | `.hi-super-dev/sdd/evidence/2026-11-20/c07/probe-boundaries-final.xml` |
| Git-isolation proof | `.hi-super-dev/sdd/evidence/2026-11-20/c07/ready-isolated-git.xml` |

## Coverage Gaps

- File-symlink traversal was not exercised by this independent session because
  the Windows environment was not proven capable of creating that link safely.
  No skip/xfail was added and no product conclusion is inferred from that
  environment limit.
- SE separately exercised a Windows directory junction with an external
  sentinel at
  `.hi-super-dev/sdd/evidence/2026-11-20/c07/windows-junction/probe.json` and
  `se-verification.json`. The observed result was exit 0, unknown capability,
  `skipped_links=1`, `collection_complete=false`, one README file considered,
  and no out-of-root file or sentinel evidence.
- The independent C07 slice does not run route behavior. That belongs to C08.
- The independent C07 slice does not rerun the real `TC_GUI_043` probe. The SE
  separately reported the real probe PASS and locked `H264`.
- Static ready is not L1/L2/L3 execution evidence and is not a device, CI, or
  release-gate pass.
