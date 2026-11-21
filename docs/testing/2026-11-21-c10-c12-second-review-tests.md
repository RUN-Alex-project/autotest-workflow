# C10-C12 Second Review Independent Tests

Date: 2026-11-21

Status: `HISTORICAL_SECOND_REVIEW_RED_SUPERSEDED`

> Historical record: this is the second correction wave's RED snapshot. The
> later final-review RED and its exact-byte manifest are in
> `2026-11-21-c10-c12-final-review-tests.md`. Neither RED record is current
> acceptance evidence; use the final SE verification record when issued.

Role: independent C10-C12 second-review test owner

Production HEAD:
`61cf113c5c15a31cd37c13db2d17628f172a532d`

## Authority And Scope

The test design authority is
`docs/architecture/2026-11-21-c10-c12-second-review-fix.md`.
The producer/consumer review is
`.hi-super-dev/sdd/c10-c12-se-independent-review.md`.
The implementation plan is
`docs/hi-super-dev/plans/2026-11-21-c10-c12-adapter-group.md`.

Only tests, test records, and RED evidence were written. Production adapters,
schemas, repository/OpenHarmony source trees, Git AI configuration, HEAD,
index, and branch were not modified. No commit or push was performed.

The team-skill routing check found no match in the
`requesting-custom-implement-skill` registry. This task is Python adapter and
producer contract testing, not UI product generation, hardware bring-up, or
third-party cross-compilation.

No device, ARM binary, GN/Ninja build, xDevice run, serial operation, UI action,
or screenshot was executed. All real-device L3 gates remain `NOT_RUN`.

## Baseline And Final RED

Before changing the review tests, the existing three adapter suites produced:

- 116 passed, 0 failed, 0 error, 0 skipped.
- JUnit:
  `.hi-super-dev/sdd/evidence/2026-11-21/review-fix/second-review-red/baseline-existing.xml`.

The final independent RED command was:

```powershell
python -m pytest `
  tests/adapters/test_gtest_adapter.py `
  tests/adapters/test_cpptestlite_adapter.py `
  tests/adapters/test_uitest_adapter.py `
  tests/integration/test_c10_c12_probe_adapter.py `
  -q --junitxml=.hi-super-dev/sdd/evidence/2026-11-21/review-fix/second-review-red/c10-c12-second-review-red.xml
```

Final result:

| Suite | Tests | Passed | Failed | Error | Skipped |
|---|---:|---:|---:|---:|---:|
| GTest | 62 | 40 | 22 | 0 | 0 |
| CppTestLite | 54 | 34 | 20 | 0 | 0 |
| UI | 43 | 30 | 13 | 0 | 0 |
| Real producer integration | 6 | 1 | 5 | 0 | 0 |
| Total | 165 | 105 | 60 | 0 | 0 |

Every failure is an assertion or an explicit caught-exception failure. There
are no collection errors, fixture errors, skips, or xfails.

JUnit SHA-256:
`9911657cf653ed2005f992c0313df48294ac46043adcbe3e762e2596624ef87f`.

## Frozen Production And Test Bytes

Production SHA-256:

| File | SHA-256 |
|---|---|
| `autotest_workflow/adapters/gtest_adapter.py` | `27f9aa7a88e4a3ad36b3aeddb1cf2c00da9bd42a296f5ac53c16cf930a7b6d86` |
| `autotest_workflow/adapters/cpptestlite_adapter.py` | `c329b7070da35f79e16ad655b12918bce722bd8107dc222f09b7167b412c6128` |
| `autotest_workflow/adapters/uitest_adapter.py` | `351c0b36a540a31fb359cd4d395cec810815d7b45756fdd32ba0a6c696477134` |

Test SHA-256:

| File | SHA-256 |
|---|---|
| `tests/adapters/test_gtest_adapter.py` | `08bb107148360eef5a8360c69e88b0aab477d8f5bfd61af9ea3dfee1adb63574` |
| `tests/adapters/test_cpptestlite_adapter.py` | `5129023c3cb0ce8f982b9c6767c8dd29832c63c1a2eb8dcfc8b1f08ed92a1cd1` |
| `tests/adapters/test_uitest_adapter.py` | `f44a7324e1e55331727fd3840ef10b907982b6369ac4fbbf7f18a887e7cca5ee` |
| `tests/integration/test_c10_c12_probe_adapter.py` | `36575f85b8c78f0971cb8077c8eae04605a3fa7671462cfee36ddb5448b7c255` |

## Fixture Contract Changes

The following existing fixtures were deliberately tightened rather than
weakened:

- GTest device case data now carries explicit `expected_cases`, `serial`,
  `nfs_dir`, `nfs_mount`, and `run_id`.
- GTest L3 uses only options present in real
  `fw_gtest_driver/ontarget.py`: repeated `--case`, `--serial`, `--nfs-dir`,
  `--nfs-mount`, and `--run-id`.
- GTest Host run uses the real CMake executable
  `build-host/bin/Debug/fw_gtest_smoke.exe`, the exact two-case
  `--gtest_filter`, a current-run XML path, and integer L2 evidence.
- GTest device L2/L3 uses `build-arm/bin/audio_interface_test`, not
  `artifacts/audio_interface_test`.
- GTest binary and CppTestLite `suite_binary` are current-run artifact
  bindings with path, run ID, and recomputed SHA-256.
- CppTestLite keeps the build target `ActsParameterTest` but uses real GTest
  fixture/XML identity `ParameterTest`.
- CppTestLite xDevice report is `reports/result/ActsParameterTest.xml`.
- CppTestLite does not invent a GN output path; the executor supplies the
  current L2 suite artifact.
- UI positive controls now require control `locator` plus `evidence_path`, and
  report paths must be safe run-relative paths equal to the raw report.

The CppTestLite real input was not treated as missing:
`ParameterTest.cpp` exists and its frozen SHA-256 is
`a5d93767df22804bb291d8a124042953a1ea8251711c8e873abc5fefc8ac91ca`.
Its absence from the unfiltered selected samples is a producer ranking defect,
not a missing source file.

## Accepted Finding Coverage

| Finding | Independent tests | RED against current production |
|---|---|---|
| C-01 producer/consumer DTO | `test_real_c07_host_probe_reaches_adapter_with_cmake_and_plan`, `test_real_gtest_capabilities_evidence_tracked_cmake_sources[host]`, `[device]`, `test_real_gtest_device_stays_gap_without_runner_transport_and_inputs`, `test_real_cpptestlite_preferred_probe_selects_parameter_fixture_not_hilog`, `test_real_ui_probe_remains_capability_gap_without_ready_synthesis` | Host real probe is `skeleton`; tracked Host/device `CMakeLists.txt` are absent from capability evidence refs; device nodes retain source-prefixed `::`; CppTestLite still selects HILog because the preferred `ParameterTest` node is not represented. The real UI probe remains a gap. |
| C-02 planned artifact paths | `test_host_plan_configures_builds_lists_and_runs_exact_smoke_cases`, `test_single_sample_device_plan_uses_real_cmake_runtime_output`, `test_legacy_plannable_contract_exposes_real_xdevice_report_path` | Host plan has no product-run step; GTest L2 declares `artifacts/audio_interface_test`; CppTestLite declares `artifacts/cpptestlite/ActsParameterTest`. |
| C-03 non-passed classification | `test_normalize_truthful_non_passed_kind_with_valid_xml_cannot_pass` in GTest and CppTestLite | `malformed_xml` plus valid XML still reaches `passed`; GTest also lets `device_unavailable` pass. |
| C-04 CppTestLite XML identity | `test_real_parameter_fixture_is_distinct_from_build_target`, `test_normalize_complete_device_result_is_positive_control` | Real `ParameterTest.<case>` XML is `not_run`; current code still maps XML identity from build target. |
| C-05 invocation and product binding | `test_host_pass_binds_exact_product_argv_cwd_and_binary`, `test_device_pass_binds_exact_ontarget_argv_cwd_and_l2_binary`, `test_pass_binds_argv_cwd_and_current_suite_binary`, plus run-ID/hash tests | Corrected native positives are blocked; current pass gates do not accept/require current `binary` or `suite_binary` roles and do not compare raw argv to the planned step. |
| C-06 UI control evidence | `test_every_ui_control_requires_current_tree_locator_and_evidence` | Missing evidence path, missing locator, and a locator absent from the selected tree can still pass. |
| I-01 result levels | `test_normalize_host_pass_requires_exact_l2`, `test_normalize_device_pass_requires_exact_l3`, `test_normalize_cpptestlite_pass_requires_exact_l3` | L0/L1/L3 Host, L0/L1/L2 device, and L0/L1/L2 CppTestLite can still pass. |
| I-02 malformed JSON types | `test_normalize_malformed_json_enum_types_never_raise` in all three suites | `side`, `level`, `kind`, and `failure_class` arrays/objects escape as `TypeError`; malformed `execution_kind` can pass. |
| I-03 UI serial/case match gate | `test_match_rejects_real_serial_scene_even_when_ready_capability_exists` | A real `TC_GUI_034` case matches a ready UI capability when checked at `match()` time. |
| I-04 UI anonymous sample | `test_match_and_plan_require_exact_golden_sample_identity` | A golden sample with no `case_id` or `node_id` still matches. |
| I-05 UI report path | `test_ui_report_artifact_must_be_safe_and_equal_actual_raw_path` | `../ui-result.json` matches, and a raw report path different from the declared artifact can pass. |
| I-06 nested UI provenance | `test_invalid_nested_ui_provenance_never_falls_back_to_parent` | Invalid runner/control/result nested provenance falls back to a valid parent and still matches. |
| I-07 multiple GTest device nodes | `test_device_plan_is_static_cross_build_and_on_target_only`, `test_device_plan_binds_binary_to_current_l2_cross_build_artifact`, `test_device_plan_uses_only_real_ontarget_parser_options` | Two exact device samples produce no plan; current code remains single-sample-only. |
| I-08 historical RED document | No pytest is appropriate; this is an SE documentation action. | `NEEDS_CONTEXT`: the old document still calls obsolete hashes current, but it is outside this agent's authorized write set. |
| M-01 serial substring | `test_serial_proxy_uses_complete_tokens_not_arbitrary_substrings` | The non-serial model `serialless_ui` is rejected and produces no plan because `serial` is matched as a substring. |

The `ontarget.py` parser correction is covered jointly by C-02, C-05, and I-07.
The test reads the real parser source and rejects `--device` and
`--device-path`, while requiring repeated `--case`.

## Positive Control Status

Positive controls that remain valid under the current truthful gap contract
pass:

- Real UI probe remains `skeleton`/`capability_gap` with no synthesized plan.
- Real `TC_GUI_034` remains serial scene input only.
- Controlled ready UI fixture still plans and passes its existing positive
  result.
- Existing UI run, device, artifact, and serial non-pass controls continue to
  pass.

Corrected native positive controls are intentionally RED until production
implements the accepted contract:

- Correct GTest Host/device result fixtures include current-run binary bytes
  and exact planned argv/cwd.
- Correct CppTestLite fixture uses `ParameterTest` XML and current
  `suite_binary` bytes.
- The current adapters reject these corrected fixtures rather than accepting
  legacy self-consistent DTOs.

The GTest C-03 and I-01 negative fixtures intentionally omit the new product
binding so the current false-pass behavior is observable independently of the
not-yet-supported binary role. Correct positive fixtures cover the new binding
contract.

## Real Producer Evidence

The integration fixture calls public `probe_repository()` directly against the
read-only Host, device, OpenHarmony, and UI repositories. Explicit
`case.test_data.node_id` values are passed through production
`preferred_test_node_ids()` before probing.

Live probe JSON written by the test:

- `.hi-super-dev/sdd/evidence/2026-11-21/review-fix/second-review-red/probes/host-probe.json`
- `.hi-super-dev/sdd/evidence/2026-11-21/review-fix/second-review-red/probes/device-probe.json`
- `.hi-super-dev/sdd/evidence/2026-11-21/review-fix/second-review-red/probes/cpptestlite-probe.json`
- `.hi-super-dev/sdd/evidence/2026-11-21/review-fix/second-review-red/probes/uitest-probe.json`

Current live-probe SHA-256:

| Probe | SHA-256 |
|---|---|
| Host | `9e228b62a557407f9d3c8378245f916c904762caa46833a824aade26840d95bb` |
| Device | `4575bf89c14dbc2f8fb3f3d6f3ab151a0f5e0de88759586a2dbb856b1106262e` |
| CppTestLite | `5bfec62ca24ce4254835d819bf8b45ff172bbb11070e64554e7b23119898d7f9` |
| UI | `9473487c7edcbf911824c04d68b2ee96ec34bf4475718d4d90e5e1b88e59ede8` |

The integration tests do not copy the four SE probe JSON files into a new DTO.
They consume the live public-producer output.

## Holds And Boundaries

- `I-08`: `NEEDS_CONTEXT`. SE must mark
  `docs/testing/2026-11-21-c10-c12-review-fix-tests.md` as historical and add
  current GREEN links after production fixes. That file was not in this
  agent's allowed write set.
- Real GTest device, ARM build/execution, CppTestLite GN/Ninja/xDevice, UI
  runner/control/result, serial, and screenshots remain `NOT_RUN`.
- No production acceptance or GREEN claim is made by this record.
