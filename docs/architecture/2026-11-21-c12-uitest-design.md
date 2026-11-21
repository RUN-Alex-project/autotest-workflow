# C12 Generic UI Adapter Design

Status: `CURRENT_CONTRACT_GREEN_WITH_UI_L3_NOT_RUN`

Date: 2026-11-21

## Scope

`UITestAdapter` is the generic, device-side UI adapter boundary for test
surfaces declared as `ui/device` on `embedded_linux`, `android`, or `ios`.
It does not install, select, or generate an Appium, UiAutomator, UiDriver, or
other UI framework.

The S10 input is the real serial scene:

```text
cases_pytest/test_lvgl_gui.py::TestLvglGuiCpu::test_01_lvgl_cpu_below_threshold
case: TC_GUI_034
source SHA-256: debed3fa2e66091c1fb4594b1ce6dc918435895d8b09fcdeb66aa641abd9f94a
```

That scene uses `serial_command`, `serial_read_until`, `clean_buffer`,
`busybox top -bn2`, and a `TOPCPU` assertion. It is scene input only. It does
not provide a UI locator model, a control operation, a rendering assertion, or
an inspectable UI result backend.

## Adapter Contract

The adapter is a no-argument, stateless object with exactly six public methods:

```python
match(case, repository)
probe(repository)
required_inputs(case)
implementation_rules()
verification_plan(case)
normalize_result(raw)
```

`probe()` selects exactly one capability whose `adapter_id` is `uitest` and
returns a deep copy. Missing, duplicate, or mismatched capabilities return an
empty mapping and do not fall back to a repository rescan.

`match()` uses the existing `ADAPTER_RULES_BY_ID["uitest"]`,
`confidence_for()`, framework aliases, route shape, and capability evidence.
Recognition never means readiness. A skeleton capability produces a
capability gap even when the case itself is a valid `ui/device` case.

## Capability Evidence

Readiness requires current, structured evidence in four groups.

### Runner

The capability must select one dedicated UI runner with:

- stable runner identity and version;
- non-empty argv;
- a report or result artifact;
- a repository-contained evidence path and SHA-256 recomputed from current
  file bytes;
- device execution target;
- no serial CPU probe identity.

### Control

The runtime evidence must contain a structured control backend, not a Boolean
or name. The record must identify:

- a backend identity;
- `launch`, `tap`, `wait`, and `close`;
- at least one interaction operation such as swipe, key input, or text input;
- at least one locator mode;
- available/documented status and provenance.

### Result and Assertion

The runtime evidence must contain a structured result backend with:

- a result backend identity;
- a deterministic result source such as an accessibility tree, test-ID tree,
  or deterministic screenshot hash;
- at least one assertion mode;
- a result/report schema;
- available/documented status and provenance.

Screenshots, free text, or a self-reported backend name do not satisfy this
requirement by themselves.

Every file-backed capability record is resolved beneath
`repository.resolved_path`, checked for containment and existence, and hashed
from current bytes. A `config_sha256` or `schema_sha256` is not a substitute
for a file path and matching file SHA-256. Missing, stale, or escaped
provenance keeps the capability in a gap and prevents `match()` from reporting
readiness or `verification_plan()` from producing a command.

### Device

The device evidence must identify a target label and transport with
available/documented status and provenance. The expected masked device identity
comes from `case.test_data`; if the selected device evidence declares
`device_id_masked`, it must equal that case-bound value.

Missing evidence is normalized to the stable codes:

```text
ui_runner
ui_control_backend
ui_result_backend
```

The real `TC_GUI_034` capability is `skeleton`; all three codes remain
blocking. `required_inputs()` therefore returns typed, blocking records with
stable paths. `implementation_rules()` returns no target roots, templates, or
fixtures, so downstream generation cannot treat the gap as an implementation
task.

## Planning Boundary

`verification_plan()` is data-only and never imports or invokes `subprocess`.
It returns an empty plan unless all of the following are current and mutually
consistent:

- a real, non-serial UI case;
- automatable `ui/device` routing;
- one selected ready `uitest` capability;
- actual design, test_cases, probe, and route hashes;
- a routed single-entry decision;
- matching registry, adapter, repository HEAD, and status digest;
- runner, control, result/assertion, and device evidence.

Only a fully ready context may produce one governed `L3-ui-run` step. The step
contains argv, cwd, timeout, preconditions, artifacts, allowlisted environment,
and `on_missing=blocked`. It still requires separate device execution
authorization.
The runner script is resolved from repository provenance to its read-only
absolute path in argv. Every declared runner/result/report artifact is a safe
run-relative path; absolute and parent-escaping outputs invalidate the plan.

The real `TC_GUI_034` proxy cannot be promoted by changing labels:
`support_status=ready`, clearing `missing`, adding a dedicated-runner Boolean,
or setting one backend Boolean does not bypass evidence validation. The serial
scene is explicitly rejected from future plan generation. The implementation
rules also state that the real case is scene/input/baseline evidence and a
`capability_gap`; they do not authorize a UI backend or device command.

## Result Normalization

`normalize_result()` always returns a schema-shaped `adapter_result 1.0`
without mutating raw input. Coordinates are validated and the result ID is
derived deterministically from:

```text
case_id, contract_id, vector_id, side, level, attempt
```

The following cannot produce `passed`:

- serial CPU sampling, even with exit code zero and CPU below threshold;
- process exit zero alone;
- a screenshot without a deterministic, structured result source;
- a self-reported backend name;
- a `capability_gap` result;
- a timeout or unknown nonzero exit;
- a serial scene whose current execution model is not dedicated UI automation.

A future `passed` verdict requires a ready routed context plus structured
runner, control, assertion, result, and real device evidence, current-run files,
source bindings, timestamps, environment fingerprint, and current repository
HEAD. It additionally requires:

- raw runner identity, version, report identity, and expanded argv to match the
  selected capability runner;
- raw control identity, version, operations, and locator modes to match the
  selected capability control backend;
- raw result identity, version, sources, assertion modes, and report schema to
  match the selected capability result backend;
- assertions to reference selected sources and locators, with observed values
  matching the current UI tree artifact;
- control results to use actions declared by the selected control backend and
  to reference a mandatory current-run JSON `control_tree`; every control
  locator must exist in that tree and every control evidence path must equal
  the tree path, including screenshot/visual assertion sources;
- parsed report and UI tree run IDs, raw masked device ID, case, and selected
  device evidence to agree;
- stdout, stderr, report, every declared attachment, and every artifact binding
  to carry the current `run_id`, the corresponding raw path, and a recomputed
  SHA-256.

The current baseline has no dedicated backend, so this generic pass path remains
controlled-test evidence rather than a real UI acceptance claim.

## Failure Classification

- timeout: `infrastructure_failed` / `timeout`;
- unknown nonzero process: `infrastructure_failed` / `unknown`;
- structured UI assertion failure: `test_failed` / `assertion_error`;
- serial CPU probe: `not_run`; the serial gate runs before
  `ui_assertion_failed`, so a serial assertion cannot become `test_failed`;
- exit-code-only or screenshot-only claim: `not_run`;
- capacity/backend gap: `blocked`;
- missing/invalid run evidence: `not_run` or `blocked`.

## Acceptance Boundary

The production implementation is based on real test input and does not modify the
test repository, schemas, Git AI configuration, or publication configuration.
No Appium/UI framework was installed or invoked. No serial command, screenshot,
device action, or real UI L3 execution was performed.

The current UI suite is
`87 passed / 0 failed / 0 errors / 0 skipped`. The aggregate C10-C12 suite,
including real producer integration, is `274 passed`, and the independent C08
formal production set is `71 passed`.

Final production hash:

```text
autotest_workflow/adapters/uitest_adapter.py
7387d5319c425ae933f774ecd7f999e14259a56ce1f8cc33c967f86a06b831f0
```

Earlier hashes and 25/30/43/58-test counts are historical snapshots.

This is adapter/planning verification, not real UI acceptance. All real
device/UI L3 results remain `NOT_RUN`.
