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

Coverage dispositions are design documentation, not additional YAML fields. Do
not add a disposition field, schema, or Zen node for them.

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

`cleanup` is source-limited: include only cleanup actions, objects, and timing
explicitly required by the original requirement; write `cleanup: []` when the
source names none. Routine resource release, device restoration, existing
teardown, and plan-proposed additional recovery belong in `solution.md` or the
execution plan, not in the detailed case, coverage matrix, or Zen cleanup. A
required exact-path absence check before a business action remains an explicit
case action and success criterion; it is not cleanup.

Requirement parent chains are also design traceability. For each source
requirement, read only the explicitly supplied IR -> SR -> AR IDs and their
exact source location. Keep chains separate; do not cross-pair IDs from
different entries or infer missing levels. Record each known chain in
`solution.md` before writing case artifacts. Each automated case derived from
an AR carries that AR and every known parent ID from its own chain in the
existing `requirement_ids`; missing levels are recorded as clarification items.
Parent IDs do not change business actions, thresholds, units, comparison
directions, or result criteria.

Before editing the target, `implement` classifies every saved input requirement
as `EXISTING_CODE`, `CODE_GAP`, or `PLAN_REPORT`. Existing code, fixtures,
logging, configuration, and recovery behavior satisfy a requirement without new
code. Only an observable `CODE_GAP` may produce a source patch; evidence metadata
belongs in the implementation plan or report.

## Implement selection and pre-edit gate

Case selection is invocation scope, not a new handoff field or CLI. A handoff
with exactly one case defaults to that case. A handoff with more than one case
requires the caller to name the selected case IDs; do not select by title,
order, priority, or filesystem appearance. Validate the complete YAML/Zen pair,
and run any supplied independent requirement-association baseline, before
changing the target. Unknown, missing, duplicated, or unmappable IDs are
`BLOCKED` before target edits.

The selected subset may leave other case IDs in the same handoff. Their missing
node, material, or key criterion does not block a selected case that is
otherwise ready. Before any target edit, the existing `implementation-plan.md`
records the source paths, target HEAD/worktree status, selected IDs and actual
pytest nodes, fixture/helper/config dependencies, shared-node impact, and one
`EXISTING_CODE` / `CODE_GAP` / `PLAN_REPORT` row per saved precondition, action,
and success criterion.

Existing case-specific filenames, paths, markers, and other literals in the
selected node are existing implementation evidence. Lack of a dedicated
configuration key does not make such a literal a `CODE_GAP`. A case-local gap
stays inside the selected pytest method body, without a new shared helper or a
change to another case. The preflight rejects configuration extraction,
required fixture-field additions, generic abstraction, shared refactoring, or
unrelated consistency work unless an explicit saved criterion requires it.

The pre-edit outcome is `READY_TO_EDIT`, `ALREADY_SATISFIED`, or `BLOCKED`.
`ALREADY_SATISFIED` and `BLOCKED` require an empty target diff.
`READY_TO_EDIT` requires an observable `CODE_GAP`, no implementation-blocking
prerequisite, and a patch confined to the selected scope. Only conditions that
affect an implementation criterion or node availability may block. Evidence,
environment metadata, and execution-only prerequisites belong in the existing
plan/report and remain `NOT_RUN` where not executed.

When different case IDs resolve to the same pytest node, record every owner and
the shared file/function. Differing saved criteria or unclear impact on an
unselected owner blocks before editing. A shared node may proceed only when the
required behavior is identical and every case using that node is selected.

## Original-requirement coverage

The `solution.md` atomic-clause disposition table and the
`coverage-and-case.md` traceability matrix must account for every original
requirement clause with exactly one disposition:

- `AUTOMATED_CASE`: cite one or more case IDs whose actual
  `requirement_ids` contain the source requirement ID.
- `MANUAL_CHECK`: cite the retained manual check and why it is not automated.
- `EXECUTION_PLAN`: cite the solution or execution-plan field that owns
  environment, version, capacity, run identity, logging/evidence, or recovery.
- `CLARIFICATION_REQUIRED`: cite the unresolved question and exact source
  location.
- `EXCLUDED`: cite the explicit source-backed exclusion reason.

Use the existing case IDs, YAML fields, templates, and Zen format. The
disposition does not redefine the source: `EXECUTION_PLAN` cannot absorb a
business result, and `AUTOMATED_CASE` cannot be inferred from a title alone.

When an independent JSON array of required automation requirement IDs is
available, run:

```powershell
python scripts/check_requirement_coverage.py --requirements "<requirements.json>" --input "<test_cases.yaml>"

# Optional exact per-case mapping
python scripts/check_requirement_coverage.py --requirements "<requirements.json>" --case-requirements "<case-requirements.json>" --input "<test_cases.yaml>"
```

The CLI checks the union of actual `test_cases[].requirement_ids` across all
cases. A zero exit lists the required and actual covered IDs. A missing ID exits
nonzero, reports the missing ID at `test_cases[].requirement_ids`, and blocks
design handoff. This is separate from YAML/Zen alignment and does not validate
whether an automated case is the appropriate business disposition. When a
separate JSON object is supplied through `--case-requirements`, each listed case
must contain exactly its mapped requirement-ID set; missing cases, missing IDs,
and unexpected IDs are reported together and block design handoff. Cases not
listed in that object are not extra-checked.

Without an independent baseline, record the association result as **design
self-check** and state that independent coverage verification was not run.

## Conflict and error rules

- A duplicate ID is an error. Report every duplicate with `test_cases[<index>].id`.
- A missing success criterion is an error. Name `test_cases[<index>].success_criteria`.
- A YAML/Zen field conflict is an error. Report the case ID, field, YAML path, and Zen path.
- A malformed, empty, duplicate, or partially associated independent requirement baseline is an error.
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
