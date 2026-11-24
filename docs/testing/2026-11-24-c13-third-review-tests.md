# C13 Third-Review Independent Tests

Date: 2026-11-24

Role: C13 third-review independent test Agent

Status: `RED`

Decision: `HOLD`

Workspace:

```text
C:\Users\Administrator\.codex\worktrees\contract-implementation\autotest-agent-workflow
```

Observed HEAD:

```text
0768350cfc0169afffc74a19f8fce3b667e0022c
```

## Authority And Scope

This test contract follows, in order:

1. `docs/hi-super-dev/specs/2026-11-24-c13-hypium-adapter-design.md`,
   `Third Review Corrections`;
2. `.hi-super-dev/sdd/c13-final-review-v3.md`;
3. the three existing C13 test files and tracked Hypium fixtures.

Only these test surfaces were changed:

- `tests/adapters/test_hypium_adapter.py`;
- `tests/adapters/test_hypium_evidence.py`;
- `tests/integration/test_c13_hypium_probe_adapter.py`.

This Agent did not modify production code, schemas, unrelated tests,
fixtures, the real repository, OpenHarmony source, Git AI state, HEAD, index,
or branch.

No HAP build, hdc command, device access, installation, xDevice execution, UI
action, screenshot, CV610 execution, commit, or push was performed.

## Controlled Build Harness

The new `build` CLI is exercised against a controlled shell script written
only into a pytest temporary `source-root` after `stage` has accepted the real
tracked `build.sh`, required OpenHarmony structure, and isolated copy.

The harness records the arguments it receives, writes controlled stdout and
stderr, creates or omits controlled HAP files, and returns controlled exit
codes. It is not an OpenHarmony build and is not evidence that a HAP was built.

The tests freeze the executor contract:

- the staged script receives exactly
  `--product-name <product> --build-target ActsUiTest`;
- the manifest records `./build.sh` as logical `build_argv[0]`;
- `build_cwd` is the staged source root;
- stdout and stderr are captured together in `logs/build.log`;
- the actual child exit code is propagated and recorded;
- build and HAP manifests are written only after exit zero and exactly three
  current HAPs are present;
- `build-manifest` cannot manufacture success without `build` execution
  evidence.

The real server OpenHarmony source root and a real HAP build remain separate SE
and implementation gates. They are `NOT_RUN` here.

## Inventory

The original 329 C13 cases remain collected. This round adds 32 independent
negative or boundary cases for a collected total of 361.

| Suite | Original | Added | Collected |
|---|---:|---:|---:|
| Adapter | 277 | 11 | 288 |
| Evidence executor | 20 | 15 | 35 |
| Producer/adapter integration | 32 | 6 | 38 |
| Total | 329 | 32 | 361 |

No test uses `skip`, `xfail`, or an EOF blank-line sentinel.

## Finding Mapping

| V3 finding | Frozen tests | Required observation |
|---|---|---|
| `CR-V3-1` build/exit binding | `test_l2_plan_runs_the_logging_build_executor_not_a_bare_script`; `test_build_executes_the_staged_script_and_hashes_exactly_three_haps`; `test_build_rejects_a_missing_post_build_hap_without_manifests`; `test_failed_build_records_log_and_preserves_the_real_exit_code`; `test_build_manifest_cannot_self_attest_a_build_that_never_ran` | Plan uses the logging executor; real staged argv and cwd are recorded; combined log exists; nonzero exit is preserved; zero exit plus three HAPs are mandatory before manifests. |
| `CR-V3-2` output containment | `test_stage_rejects_a_linked_final_output_directory`; `test_build_rejects_a_linked_output_root_before_writing_outside`; `test_build_rejects_a_final_build_log_symlink`; `test_build_rejects_a_linked_manifest_parent`; `test_build_rejects_a_final_manifest_symlink`; `test_capture_rejects_a_linked_capture_parent`; `test_capture_rejects_a_raw_dump_final_symlink`; `test_capture_rejects_a_manifest_final_symlink` | Symlink and Windows junction parents are rejected, final-file symlinks are rejected, outside sentinels remain unchanged, and no output escapes the run root. |
| `CR-V3-3` clean fixture bytes | `test_gitattributes_and_clean_head_export_preserve_frozen_hashes` | `.gitattributes` contains both `-text` rules and a clean `git archive HEAD` export reproduces every frozen reference and supporting-evidence SHA-256. |
| `CR-V3-4` real devices encoding | `test_result_accepts_reference_shaped_escaped_cdata_devices`; `test_result_rejects_reference_shaped_device_encoding_negatives` | The captured XML shape, escaped CDATA `devices`, current-run timestamps, and expected SN pass. Wrong SN, stale timestamps, and malformed CDATA do not pass. |
| `IM-V3-1` executable literals | `test_comment_only_ui_literals_cannot_bind_the_golden_case` | UI method names may be present in code, but the bundle argument and assertion literals in comments cannot create a golden sample. |
| `IM-V3-2` supporting evidence | `test_producer_requires_contained_matching_supporting_evidence`; `test_result_rejects_changed_or_uncontained_supporting_evidence` | Producer and adapter open and hash sibling `reference-evidence` files; changed, missing, parent, and absolute paths are rejected. |
| `MI-V3-1` verification document | `test_required_verification_document_uses_the_approved_path` | `docs/testing/2026-11-24-c13-hypium-adapter-verification.md` exists with exact-byte evidence and explicit `NOT_RUN` boundaries. |

`test_third_review_test_plan_maps_every_v3_finding` checks that this document
retains the complete CR/IM/MI mapping.

## Additional Frozen Details

- Reference copies place `reference-evidence/` beside the copied
  `reference/` directory; tests no longer pass merely because a hash-shaped
  mapping is present in `reference-provenance.json`.
- The escaped-CDATA fixture is derived from the committed
  `ActsBootstrapTest.xml` shape, then rewritten only for the current case,
  device, and run interval.
- Normalization must return a schema-shaped non-pass result for malformed
  CDATA rather than raise.
- The original 329 positive and negative cases remain present, including
  discovery, required inputs, plan gates, xdevice argv, XML outcomes,
  timestamps, dumpLayout, HAP bindings, source bindings, malformed JSON,
  false-pass controls, and exact source/duplicate handling.

## RED Command And Evidence

Strict command:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
python -B -m pytest -W error -p no:cacheprovider `
  tests/adapters/test_hypium_adapter.py `
  tests/adapters/test_hypium_evidence.py `
  tests/integration/test_c13_hypium_probe_adapter.py `
  --junitxml=.hi-super-dev/sdd/evidence/2026-11-24/c13/third-review-red/c13-third-review-strict.xml
```

Final JUnit and SHA-256 values are recorded in
`.hi-super-dev/sdd/c13-third-review-test-report.md`.

## Observed Strict Result

The strict run collected 361 tests:

| Suite | Collected | Passed | Failed |
|---|---:|---:|---:|
| Adapter | 288 | 278 | 10 |
| Evidence executor | 35 | 17 | 18 |
| Producer/adapter integration | 38 | 33 | 5 |
| Total | 361 | 328 | 33 |

JUnit records `0 errors` and `0 skipped`. Strict elapsed time is `70.364s`.

JUnit SHA-256:

```text
a1592031c488fe2e24d8c5a7431deb85e43f64a6f72186197c7dd8558f26ab7a
```

Console log SHA-256:

```text
95becf6dc806233aff4b8f9cbd10034ab89a76a803f95879e044460ae22c186a
```

| Test file | Lines | SHA-256 |
|---|---:|---|
| `tests/adapters/test_hypium_adapter.py` | 3866 | `347504d249dfa9c62a567af1396350f167b9f9c49114964e19c1eaad95adf96c` |
| `tests/adapters/test_hypium_evidence.py` | 1032 | `78d0bdfca3477fb74debc8366344f438348a39d199fa291f4adb5ab3977231f2` |
| `tests/integration/test_c13_hypium_probe_adapter.py` | 1248 | `69c7e02d30a599c1447fa807efccd14746ef2697f2580fa72af10642ee6b3cda` |

Current RED counts by finding:

| Finding | Failed cases |
|---|---:|
| `CR-V3-1` | 11 |
| `CR-V3-2` | 11 |
| `CR-V3-3` | 1 |
| `CR-V3-4` | 1 |
| `IM-V3-1` | 0 |
| `IM-V3-2` | 8 |
| `MI-V3-1` | 1 |

The comment-only literal negative already passes, so `IM-V3-1` is retained as
a regression guard rather than claimed as a current RED count.

The clean `git archive HEAD` check reports eight byte mismatches under
`core.autocrlf=true`: seven declared source/config files plus
`reference-evidence/ActsBootstrapTest.xml`. Exact actual and expected hashes
are in `clean-export-mismatches.json`.

## Execution Status

| Activity | Status |
|---|---|
| C13 contract tests | `RUN` |
| Controlled shell execution | `RUN` |
| Real OpenHarmony build | `NOT_RUN` |
| Real HAP generation | `NOT_RUN` |
| SDK installation | `NOT_RUN` |
| hdc/device/install/xDevice | `NOT_RUN` |
| UI action/screenshot/CV610 | `NOT_RUN` |
| Commit/push | `NOT_RUN` |
