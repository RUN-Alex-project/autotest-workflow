# 三套自动化测试 Skill 交接契约

本 Skill 可选读取 `solution_interface` 1.x。使用以下字段保留方案追溯：

- `project.repository`：仅作为候选路径，仍需检查实际存在性。
- `traceability`：继承需求 ID、模块、层级和优先级。
- `framework_routes`：作为路由建议，实时仓库证据优先。
- `environment`：提取设备、连接和配置来源，不把环境值硬编码进源码。
- `case_candidates`：提取标题、前置、动作和成功判据。
- `assumptions/conflicts/open_items`：在落地结果中继续披露。

最小候选结构：

```yaml
case_candidates:
  - id: "TC-001"
    requirement_ids: ["SR-001"]
    title: ""
    priority: P0
    automation_route: pytest | gtest | unsupported
    preconditions: []
    actions: []
    success_criteria: []
```

若被测对象、actions 或 success_criteria 不完整，必须先索要具体用例；不得根据候选标题自行发明业务断言。

## Implement case scope

`implement` may consume a handoff containing multiple cases. Exactly one case
defaults to that case; multiple cases require the caller to name the selected
case IDs. Selection stays in the invocation and `implementation-plan.md`; do not
add a selector field to YAML, Zen, or another schema. Unknown, missing,
duplicated, or unmappable selected IDs block before target edits.

Validate the complete YAML/Zen pair before selection. If independent requirement
association inputs are supplied, run the existing association check before
target edits. Cases left unselected remain in the handoff, and their missing
node/material does not block another selected case that is ready.

The existing plan records each selected ID, actual pytest node,
fixture/helper/config dependency, shared-node impact, and each saved
precondition/action/success criterion under `EXISTING_CODE`, `CODE_GAP`, or
`PLAN_REPORT`. The plan outcome is `READY_TO_EDIT`, `ALREADY_SATISFIED`, or
`BLOCKED`; only the first may change target code. Only a missing or ambiguous
condition affecting a criterion or node availability blocks. Do not add a new
report schema for these records.

Existing case-specific filenames, paths, markers, and other literals in the
selected node are existing implementation evidence. Do not turn them into a
config key or required fixture field merely to make the case configurable. A
case-local `CODE_GAP` is inlined in the selected pytest method body; it does not
justify a shared helper, a change to another case, or a general refactor.

## Original-requirement reconciliation

`coverage-and-case.md` must reconcile every original atomic requirement with
exactly one of `AUTOMATED_CASE`, `MANUAL_CHECK`, `EXECUTION_PLAN`,
`CLARIFICATION_REQUIRED`, or `EXCLUDED`; `EXCLUDED` always carries its reason.
For `AUTOMATED_CASE`, the cited source ID must occur in at least one actual
case's `requirement_ids`; for `EXECUTION_PLAN`, cite the owning solution or
execution-plan section.

This is documentation reconciliation, not a new YAML or Zen field. When an
independent requirements JSON array exists, use
`check_requirement_coverage.py`; it reports missing IDs at
`test_cases[].requirement_ids`. If a separate per-case mapping also exists,
pass it with `--case-requirements`; the script checks every listed case's
complete ID set, reports missing and unexpected IDs together, and blocks design
handoff on any mismatch. Without that independent baseline, label the result
**design self-check** and do not claim independent coverage. The older
`check_case_alignment.py` remains a YAML/Zen parity check only.
