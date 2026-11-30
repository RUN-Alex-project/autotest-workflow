# Workflow contract

## Two independent actions

### design

Input: requirement plus necessary project background.

Output:

```text
strategy.md
solution.md
coverage-and-case.md
test_cases.yaml
test_cases.xmind
```

The action may create internal interfaces when it uses them, but they are not required by `implement`.

### implement

Input: saved `test_cases.yaml`, matching Zen XMind, target repository, and target framework.

Output: scoped code changes plus an implementation plan, report, patch, collection log, and JUnit input under the user-selected output directory.

`implement` can start from existing material without a prior design chat. This release 不实现 `resume` and does not use hidden execution state.

## Common case contract

`test_cases.yaml` is the machine handoff and uses `schema_version: "1.0"`. Each case carries a unique `id`, `requirement_ids`, title, module, layer, priority, target object, preconditions, actions, success criteria, test data, timeout, cleanup, routing, and verification level.

The same `id` appears exactly once in YAML and exactly once in Zen XMind. The pilot identifiers are `SR008_AR003` and `TC_GUI_043`; these are acceptance data, not a generic routing table.

`test_data.node_id` identifies the intended pytest node when supplied. The implement action resolves the file and existing class/method from that value. It must not create a second collectable node for the same case ID.

Exact-path absence means the named path has no directory entry; a dangling symbolic link is still a directory entry and counts as present.

## Design-to-implement handoff

`solution.md` and execution planning own device preparation, repository/image/
sample versions, board and material identity, capacity, run identity, log
locations, and resource recovery. `test_cases.yaml`, the detailed manual case,
and Zen carry only observable case preconditions, actions, and success criteria.
They do not expand evidence or metadata requirements into extra business actions
or assertions, and they preserve supplied IDs, nodes, inputs, outputs, timeouts,
and explicit absence criteria.

Before editing the target, `implement` classifies every saved input requirement
as `EXISTING_CODE`, `CODE_GAP`, or `PLAN_REPORT`. Existing code, fixtures,
logging, configuration, and recovery behavior satisfy a requirement without new
code. Only an observable `CODE_GAP` may produce a source patch; evidence metadata
belongs in the implementation plan or report.

## Conflict and error rules

- A duplicate ID is an error. Report every duplicate with `test_cases[<index>].id`.
- A missing success criterion is an error. Name `test_cases[<index>].success_criteria`.
- A YAML/Zen field conflict is an error. Report the case ID, field, YAML path, and Zen path.
- An unreadable, unsafe, malformed, or ambiguous artifact is an error.
- Do not silently normalize business IDs, steps, expected results, timeouts, inputs, or cleanup semantics.
  不得静默修正业务 ID、步骤、预期、超时、输入或清理语义。

## Evidence levels

- L0: source and document review.
- L1: syntax/import checks.
- L2: framework collection or other non-device framework evidence.
- L3: real device/business execution.

Only L3 can establish the board result. This release leaves L3 and all real-device, serial, NFS, and YUV execution results as `NOT_RUN`.

## Safety boundary

Do not modify global Codex configuration, unrelated plugins, user skills, the original target repository, reference worktrees, or device state. Work in the paths explicitly supplied by the user.
