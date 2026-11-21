# C10-C12 Adapter And Producer Verification

Date: 2026-11-21

Status: `READY_TO_COMMIT_LOCAL_STATIC_CONTRACT`

## Scope And Baseline

This is the current SE verification record for C10 GTest Host, C11 GTest
device/CppTestLite, and C12 generic UI. It supersedes earlier RED/GREEN counts
and hashes for current acceptance.

- Base/HEAD before commit: `61cf113c5c15a31cd37c13db2d17628f172a532d`.
- Branch: `codex/autotest-workflow-c01-c09`.
- Production scope: three new adapters plus the demonstrated C07 producer
  corrections in `autotest_workflow/probe/repository.py`.
- Binding design:
  `docs/architecture/2026-11-21-c10-c12-second-review-fix.md`.
- No schema, Git AI, real target source, or OpenHarmony source was modified.

## Fresh SE Results

All pytest groups used Python 3.14.3, `-W error`, and `-p no:cacheprovider`.

| Gate | Fresh SE result | JUnit under `se-release/` |
|---|---:|---|
| C10-C12 adapters + real C07 producer integration | 274 passed, 0 failed/error/skipped | `c10-c12.xml` |
| C07 existing pure probe | 9 passed, 5 deselected | `c07-pure.xml` |
| C07 public boundaries | 25 passed | `c07-boundaries.xml` |
| C07 schema states | 15 passed | `c07-schema.xml` |
| C08 formal regression | 71 passed | `c08.xml` |
| Four production files `py_compile` | exit 0 | source hashes below |

The JUnit directory is
`.hi-super-dev/sdd/evidence/2026-11-21/review-fix/se-commit/`.

JUnit SHA-256:

| File | SHA-256 |
|---|---|
| `c10-c12.xml` | `9aef5cc8eb0c3445f09b080c170d8783424de4b1b506f40e45f02e124f531cbf` |
| `c07-pure.xml` | `0ad4adb66981df3e4af4b73e3023ad08d20494d0c2cbc5b6506130a4dc676513` |
| `c07-boundaries.xml` | `2d7015da5dea9ce3573da2876b8eeb638ab75df995d912c5bad3d36fe41e676f` |
| `c07-schema.xml` | `c9eee7a910421fcc68d23dcbe4228b6a1ffbf92601aba53714de8094882b1c34` |
| `c08.xml` | `b28c47f7b72b36f29b9b26bbab70bfbc84b1179fa525f9219f50ec8cca6c686c` |

## Exact Production And Test Bytes

| Production file | SHA-256 |
|---|---|
| `autotest_workflow/adapters/gtest_adapter.py` | `ef2c44e0325a54143dbef2696749b8723d3512a0d31cf7f854448615dfb026b8` |
| `autotest_workflow/adapters/cpptestlite_adapter.py` | `04132e7b32e537ec57dfbc60d9eab6d320ac46469fe124f31468fa807f5c1527` |
| `autotest_workflow/adapters/uitest_adapter.py` | `7387d5319c425ae933f774ecd7f999e14259a56ce1f8cc33c967f86a06b831f0` |
| `autotest_workflow/probe/repository.py` | `3edcb5e8d10d52e410357b43ecc4ad41ffb6a879a388b89166d116be784c2b4c` |

| Test file | SHA-256 |
|---|---|
| `tests/adapters/test_gtest_adapter.py` | `d80789f1dcb3de97904b0630c4320204bb55cc83b36e26e82d1deb16f4f539a3` |
| `tests/adapters/test_cpptestlite_adapter.py` | `8a1cf9b5f66bc9d290509a647bf6dad6a6999fceac538e76580cae4b8592abf8` |
| `tests/adapters/test_uitest_adapter.py` | `32f92b2171574a07d85f6f1da820efb95317ff2d4e6b577d8bdce448cbcd9e9e` |
| `tests/integration/test_c10_c12_probe_adapter.py` | `7efaa5e27b5e2ee84d6b12f31fa6a0b93bef9c690d771b799656b3734da63aec` |

The development-side exact-byte manifest is
`.hi-super-dev/sdd/evidence/2026-11-21/review-fix/final-five-green/manifest.json`.
The fresh SE JUnit files above were generated after the final test bytes were
frozen. No test content changed after the SE runs.

## Verified Behavior

- Host configure uses `<repository>/cpp`; the data-only plan separates
  configure, build, list-tests, and exact two-case product run.
- GTest device uses `build-arm/bin/<target>`, real ontarget parser arguments,
  repeated case arguments, common source/binary identity, and current L2 bytes.
- Native pass requires exact `passed`, `product_test_run`, integer zero,
  correct L2/L3 level, exact raw argv/cwd, safe XML, current run IDs, and
  recomputed artifact/binary hashes.
- Native XML summary attributes are cross-checked; nonzero failure/error /
  skipped/disabled counts and contradictory test totals cannot pass.
- CppTestLite separates build target `ActsParameterTest` from XML fixture
  `ParameterTest`; the real no-Git producer shape is accepted without
  fabricating a commit.
- UI readiness checks real files, exact sample identity, safe runner/report /
  artifact paths, and nested provenance. Every control result requires a
  current JSON control tree and a locator in that tree, including screenshot
  and visual assertion sources.
- The real `TC_GUI_034` serial CPU scene remains a capability gap. Serial
  assertions cannot be promoted to UI pass/fail evidence.
- Structured enum-like values are scalar-checked, and all UI artifacts reject
  absolute, parent-escaping, and Windows drive-qualified paths.

## Real Static Probe Boundary

| Input | Current static status | Execution boundary |
|---|---|---|
| GTest Host smoke | `ready`; two exact smoke nodes | Product run `NOT_RUN` |
| GTest device | `ready`; real `build-gtest.sh` entry | ARM build/device L3 `NOT_RUN` |
| CppTestLite | `ready`; preferred `ParameterTest` and real xDevice entry | GN/Ninja/xDevice/device L3 `NOT_RUN` |
| Generic UI `TC_GUI_034` | `skeleton`/`capability_gap` | Serial/UI/screenshot/device L3 `NOT_RUN` |

Static ready means implementation, sample, and static entry evidence exist.
It does not mean runtime availability, device authorization, product success,
or release eligibility.

## Review History

The initial implementation, first review-fix, and second correction records
remain historical. Current review inputs are:

- `.hi-super-dev/sdd/c10-c12-final-release-review.md`;
- `.hi-super-dev/sdd/c10-c12-final-review-test-report.md`;
- `.hi-super-dev/sdd/c10-c12-final-fix-dev-report.md`;
- `.hi-super-dev/sdd/c10-c12-release-review-final.md`;
- `.hi-super-dev/sdd/c10-c12-final-five-test-report.md`;
- `.hi-super-dev/sdd/c10-c12-final-five-fix-dev-report.md`;
- this SE record.

The original final-review RED probe bytes were overwritten before the
final-five correction and cannot be truthfully reconstructed. New integration
runs use unique temporary directories; the final-five RED and GREEN archives
are separate and their immutability was checked.

Final commit still requires the independent release review to return no open
Critical/Important finding. Publication is not authorized by this record.

Final independent review: `.hi-super-dev/sdd/c10-c12-commit-review-final.md`
returned `READY`, with zero Critical and zero Important findings. Two Minor
documentation labels were cleaned before commit. All real L3 boundaries remain
`NOT_RUN`; this verdict covers local static and adapter-contract behavior only.
