# C12 UI baseline: TC_GUI_034

Status: `CAPABILITY_GAP`, `NOT_RUN`

## Real scene

The S10 input is the existing test node:

```text
cases_pytest/test_lvgl_gui.py::TestLvglGuiCpu::test_01_lvgl_cpu_below_threshold
```

Case ID: `TC_GUI_034`

Repository:
`D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light\test-cases-ai-light`

Repository revision:
`39d3555490698cf3c43e8dc67d54e31743d6036a`

Source SHA-256:
`debed3fa2e66091c1fb4594b1ce6dc918435895d8b09fcdeb66aa641abd9f94a`

## Current execution model

The node is a pytest serial test. It uses:

- `serial_command`
- `serial_read_until`
- `clean_buffer`
- `busybox top -bn2`
- a `TOPCPU:<number>` observation and a `< 10%` CPU assertion

The test demonstrates LVGL sample CPU sampling on a provisioned board. It is
not a general UI runner and does not prove UI control, navigation, rendering,
accessibility, or interaction behavior.

## Frozen capability gap

The current scene has no repository evidence for:

- `ui_runner`: a dedicated UI test runner with stable identity, argv, version,
  and report output.
- `ui_control_backend`: a real backend that can issue and confirm commands such
  as launch, tap, swipe, key input, text input, wait, and close.
- `ui_result_backend`: structured control results plus inspectable UI evidence,
  such as deterministic screen capture and hash, or an approved accessibility
  or test-ID result source.

The serial CPU probe is scene input only. It cannot substitute for these
missing controls.

## Adapter contract

For this evidence set:

- `match` must not report a ready UI route.
- `required_inputs` must contain the stable blocking codes `ui_runner`,
  `ui_control_backend`, and `ui_result_backend`.
- `implementation_rules` must not select an implementation target, fixture, or
  template, because no UI implementation can be generated safely.
- `verification_plan` must return an empty plan rather than fabricate commands.
- `normalize_result` must return `not_run` or `blocked`, never `passed`, for a
  serial-only result, exit zero alone, a screenshot alone, or free-text
  backend names.

No Appium, UiAutomator, UiDriver, or other UI framework is installed, selected,
or implied by this baseline.

## Future evidence requirements

Before this scene can become a ready UI pilot, the repository snapshot must
identify actual, inspectable evidence for all three missing capabilities. The
future verification plan may then provide governed argv/cwd/env/timeout/
artifact steps, but those steps still require separate execution authorization.

## Current result

No serial command, UI command, device action, screenshot, build, or test run was
performed. The current product and UI acceptance levels are `NOT_RUN`.

Independent test evidence:
[`2026-11-21-c10-c12-independent-tests.md`](../../2026-11-21-c10-c12-independent-tests.md)
