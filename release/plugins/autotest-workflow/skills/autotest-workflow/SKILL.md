---
name: autotest-workflow
description: "Design source-backed automated tests or implement saved manual cases in a target pytest repository. Use for requests that explicitly ask for `$autotest-workflow` with the `design` or `implement` action; this release supports Zen XMind and a pytest pilot, not UI, gtest, generic routing, or resume."
---

# autotest-workflow

This skill has exactly two independently callable actions:

- `design`: turn requirements and necessary project context into a test strategy, implementation plan, detailed manual case, `test_cases.yaml`, and Zen XMind.
- `implement`: turn the saved YAML, Zen XMind, and live target repository into scoped pytest code changes and an execution plan.

The case IDs and `test_cases.yaml` are the handoff. Neither action requires `resume`, an internal state machine, or another action's chat history.

## Core rules

- Resolve the skill root as the directory containing this `SKILL.md`. Resolve every script and reference from that directory or the user-supplied working/output directories. Never hard-code the development checkout, a personal skills directory, or an installed plugin cache path.
- Write outputs only to the user-specified directory, or a directory explicitly created for the current request. Do not update global Codex configuration.
- Do not load all references. Read `references/workflow-contract.md` first, then only the references named by the selected action.
- If inputs conflict, a success criterion is absent, an ID is duplicated, or YAML and Zen disagree, report the exact file, case ID, field, and affected path. Do not silently repair business meaning.
- Treat `collect-only`, import, syntax, and static checks as framework evidence only. Never describe them as device or business success.
- Real device execution is outside this release. Record board, serial, NFS, and L3 results as `NOT_RUN` unless the user supplies separate evidence from a real execution.
- This release implements no `resume`, no generic framework router, no unified executor, no gtest/UI support, no global configuration mutation, and no automatic device connection.

## Select an action

Use `design` when the request asks to create a strategy, implementation plan, manual test case, case YAML, or mind map from a requirement.

Use `implement` when the request supplies saved `test_cases.yaml` and Zen XMind plus a target pytest repository, and asks for code changes or an executable plan.

If the user did not name either action and the inputs do not make the choice unambiguous, ask one short question naming only `design` and `implement`. Do not invent a third action.

## design

### Inputs

Read the requirement and only the project background actually supplied. Record:

- each requirement's explicitly supplied IR -> SR -> AR parent chain, exact
  source location, and requirement baseline;
- target object and repository revision when supplied;
- observable success criteria, timeout, input material, exclusions, and any
  cleanup action, object, and timing that the original requirement explicitly
  supplies;
- an independent JSON array of requirement IDs that must be associated with
  automated cases, when one is supplied;
- missing inputs and conflicts.

Keep parent chains separate per requirement. Do not cross-pair IDs from
different entries or infer missing parents. If a chain is incomplete, record
its exact source location and clarification; do not fabricate a complete
chain.

### Ownership boundary

Put device preparation, repository/image/sample versions, board and material
identity, capacity, run identity, log locations, and resource recovery in
`solution.md` or the execution plan.

`test_cases.yaml`, the detailed manual case, and Zen carry only the observable
case preconditions, actions, and success criteria. Do not turn evidence or
metadata requirements into extra business actions or assertions. Preserve every
supplied case ID, node, input and output name, timeout, and explicit absence
criterion.

`cleanup` is source-limited: include only cleanup actions, objects, and timing
explicitly required by the original requirement; write `cleanup: []` when the
source names none. Routine resource release, device restoration, existing
teardown, and plan-proposed additional recovery belong in `solution.md` or the
execution plan, not in the detailed case, coverage matrix, or Zen cleanup. A
required exact-path absence check before a business action remains an explicit
case action and success criterion; it is not cleanup.

### Coverage dispositions

The existing `SOLUTION_CONTEXT` / `CASE_BUSINESS` split controls what belongs
in case business content. Separately, assign every original atomic requirement
exactly one coverage disposition:

- `AUTOMATED_CASE`: name the case whose actual `requirement_ids` contains the
  source ID.
- `MANUAL_CHECK`: name the manual check and why automation is not the selected
  disposition.
- `EXECUTION_PLAN`: name the solution or execution-plan location for
  environment, version, capacity, run identity, logging/evidence, or recovery.
- `CLARIFICATION_REQUIRED`: state the unresolved question and its exact source
  location.
- `EXCLUDED`: state the source-backed exclusion reason.

Do not use `AUTOMATED_CASE` merely because a case title resembles the
requirement. The source ID must appear in that case's `requirement_ids`.
For a case derived from an AR, the existing `requirement_ids` must also retain
every explicitly supplied parent ID from that AR's own chain. Parent IDs change
traceability only; they must not change resource thresholds, units, comparison
directions, business actions, or result criteria.
`EXECUTION_PLAN` does not move a business action or result criterion out of the
case.

### Generation order

Follow this order; do not draft the case handoff while decomposing the source:

1. Before writing any output, read each requirement's explicitly supplied
   IR -> SR -> AR parent chain, then split every item in the original
   requirement into atomic clauses and assign each clause to either
   `SOLUTION_CONTEXT` or `CASE_BUSINESS`. Keep chains separate; never
   cross-pair IDs from different requirements or infer a missing parent. A
   compound source item may produce both; never classify the whole item
   together when it mixes an observable result with evidence or execution
   metadata. Classify execution environment, capacity,
   repository/image/sample versions, run identity, logging/evidence, routine
   resource recovery, device restoration, existing teardown, and plan-proposed
   additional cleanup as `SOLUTION_CONTEXT`. An explicit cleanup action, object,
   and timing from the original requirement is `CASE_BUSINESS` and goes only in
   `cleanup`.
   Observable preparation markers, required case configuration, inputs/outputs,
   business timeouts and result criteria remain `CASE_BUSINESS`; do not drop
   them while moving environmental or evidence details to the solution. Assign
   each atomic clause one coverage disposition from the list above before
   drafting outputs.
2. Write `solution.md` before any case artifact. Include the item-by-item
   ownership classification and coverage disposition table, and place all
   `SOLUTION_CONTEXT` there. Record each known parent chain and its exact source
   location in the traceability section before writing case artifacts.
   `strategy.md` may be written before `solution.md`, but
   `coverage-and-case.md`, `test_cases.yaml` and `test_cases.xmind` must not
   exist before this step is complete. For an incomplete chain, record the
   known IDs, exact source location, and `CLARIFICATION_REQUIRED` item.
3. Derive `coverage-and-case.md` and `test_cases.yaml` only from the
   `CASE_BUSINESS` items. Do not carry `SOLUTION_CONTEXT` into case
   preconditions, actions, success criteria or `test_data`, and do not turn it
   into additional source-facing behavior. For each automated case derived
   from an AR, place that AR and every known parent ID from the same source
   chain in the existing `requirement_ids`. Record unknown or incomplete parent
   levels only as clarifications; do not guess IDs.
   Before rendering Zen, reconcile the YAML back to every `CASE_BUSINESS`
   atomic clause: retain each existing business action, marker, configuration
   field, timeout, output criterion, and explicit cleanup action or timing, and
   add no post-result check or implementation step that was not present in the
   original business requirement. In the traceability matrix, mirror every
   original atomic requirement and its coverage disposition; cite the case,
   manual check, execution-plan location, clarification, or exclusion reason.
4. Validate the final `test_cases.yaml`, then render `test_cases.xmind` from that
   YAML. Never draft Zen independently before the YAML is final. Read back and
   align the saved pair only after rendering. If an independent requirement-ID
   baseline was supplied, run the association check before handoff.

### References

Read in this order:

1. `references/workflow-contract.md` for the common handoff, error, and evidence rules.
2. `references/strategy/input-catalog.md`
3. `references/strategy/reasoning-chain.md`
4. `references/strategy/output-template.md`
5. `references/strategy/self-check.md`
6. `references/strategy/handoff-contract.md`

For an embedded or IoT project, continue with:

7. `references/solution/template_schema.md`
8. `references/solution/reasoning-chain.md`
9. `references/solution/handoff-contract.md`
10. `references/solution/domain-embedded.md`

If the requirement names pytest as the intended route, also read:

11. `references/case/repo-conventions.md`
12. `references/case/case-intake.md`
13. `references/case/handoff-contract.md`
14. `references/case/pytest-template.md`

Do not read the implement-only references as substitutes for missing requirement facts.

### Required outputs

Create all of these in the requested output directory:

```text
strategy.md
solution.md
coverage-and-case.md
test_cases.yaml
test_cases.xmind
```

`strategy.md` must cover scope, quality targets, test layers, framework choices,
gates and regression, resources, risks, and traceability. `solution.md` must
explain framework choice, environment topology, data, commands and expected
evidence, CI/reporting, failure handling, and implementation order.
`coverage-and-case.md` must contain a traceability matrix with one explicit
coverage disposition for every original atomic requirement, plus a detailed
manual case table. The documents must be generated for the supplied
requirement; do not copy a frozen example answer.

Every case in `test_cases.yaml` must carry:

```yaml
id:
requirement_ids: []
title:
module:
layer:
priority:
target_object: {type:, identifier:}
preconditions: []
actions: []
success_criteria: []
test_data: {}
timeout_seconds:
cleanup: []
routing: {}
required_verification_level:
```

Preserve a supplied case ID, target node, input filename, output filename, timeout, and exact observable markers. If the requirement says a prior output must be absent before execution, keep that as an explicit success criterion; deleting a wildcard file is preparation, not proof for the named output.

Generate Zen XMind and prove round-trip equality with the plugin scripts. From the skill root:

```powershell
python scripts/render_cases.py --input "<output>/test_cases.yaml" --output "<output>/test_cases.xmind"
python scripts/read_cases.py --input "<output>/test_cases.xmind" --output "<output>/zen-readback.json"
python scripts/check_case_alignment.py --input "<output>/test_cases.yaml" --xmind "<output>/test_cases.xmind"
python scripts/check_requirement_coverage.py --requirements "<requirements.json>" --input "<output>/test_cases.yaml"

# When an exact per-case mapping was supplied:
python scripts/check_requirement_coverage.py --requirements "<requirements.json>" --case-requirements "<case-requirements.json>" --input "<output>/test_cases.yaml"
```

Run the commands from the output directory or any directory outside the skill.
Use absolute paths when needed. Run `check_requirement_coverage.py` only when an
independent JSON array baseline is available. It checks actual
`test_cases[].requirement_ids` across all cases; on missing IDs it exits nonzero
with the missing IDs and blocks design handoff. The optional
`--case-requirements` JSON object maps only the named case IDs to their complete
requirement-ID arrays and reports missing and unexpected IDs for every mismatch
in one failure. If no independent baseline is available, mark the result as
**design self-check** and do not claim that independent requirement coverage was
checked. The alignment command proves YAML/Zen parity only. Mark device
execution as `NOT_RUN`.

Before closing, check that:

- every document is non-empty and contains no unfilled template placeholders;
- every original atomic requirement has exactly one coverage disposition and is
  represented in the traceability matrix;
- every `AUTOMATED_CASE` source ID appears in an actual case
  `requirement_ids`;
- an independent requirement-ID baseline passed, or the result is explicitly
  marked as design self-check;
- every case ID is unique;
- YAML and Zen contain the same preconditions, actions, success criteria, test data, timeout, cleanup, and routing;
- no document claims that a device test passed.

## implement

### Minimal-change rules

- Make the smallest target-repository change that supplies the missing observable criterion. Preserve existing behavior and keep the diff limited to what that criterion requires.
- Existing case-specific filenames, paths, markers, and other literals in the selected node are existing implementation evidence. Do not add a config key or required fixture field, or change a shared configuration fixture, merely to make them configurable.
- A case-local `CODE_GAP` must stay inside the selected pytest method body. Inline the minimum runtime check there; do not add a shared helper or change another case. Use an existing helper only when it already implements the exact behavior, and classify that as `EXISTING_CODE`.
- Reject preflight items whose only justification is configuration extraction, generic abstraction, shared refactoring, or unrelated consistency work.
- Do not add permanent runtime repository-commit assertions, broad telemetry, replacement setup or business-flow implementations, or unrelated teardown merely to restate baseline or evidence metadata.

### Inputs

Require:

- saved `test_cases.yaml`;
- saved Zen XMind for the same cases;
- live target repository path;
- target framework, which is `pytest` in this release;
- output directory for implementation artifacts.

If the object under test, actions, or success criteria are missing, stop and name the exact case/field. Do not manufacture a business assertion from a title.

A caller may name one or more case IDs from the saved handoff to select implementation scope. This is invocation scope only, not a new YAML/Zen field, CLI flag, schema, action, or executor.

### References

Read in this order:

1. `references/workflow-contract.md`
2. `references/case/repo-conventions.md`
3. `references/case/case-intake.md`
4. `references/case/handoff-contract.md`
5. `references/case/pytest-template.md`

Do not load strategy or solution references for this action unless the user explicitly introduces a conflict that cannot be resolved from the saved cases.

### Implement workflow

1. Before selecting or editing target code, validate the complete saved pair:

   ```powershell
   python scripts/check_case_alignment.py --input "<test_cases.yaml>" --xmind "<test_cases.xmind>"
   ```

   If an independent `requirements.json` baseline or per-case
   `case-requirements.json` mapping is supplied, also run the existing
   `check_requirement_coverage.py` checks before any target edit. A failed
   alignment or association check blocks the complete handoff. Without an
   independent baseline, record requirement association as not independently
   checked; YAML/Zen alignment alone does not prove it.
2. Resolve and record the selected scope in `implementation-plan.md` before
   reading or editing target code:

   - exactly one case in the handoff is the default selection;
   - more than one case requires explicit case IDs from the caller; absence of
     an explicit selection is `BLOCKED`, and the plan names the input path and
     case count;
   - each selected ID must exist exactly once. An unknown, missing, duplicated,
     or otherwise unmappable selected ID is `BLOCKED` before any target edit;
   - do not infer selection from a case title, order, priority, or filesystem
     appearance;
   - record the input path(s), selector source, all case IDs, selected case IDs,
     and unselected case IDs.

   Unselected cases remain in the handoff. A missing node, material, or key
   criterion in an unselected case does not block a selected case that is
   otherwise ready.
3. Record `git rev-parse HEAD` and `git status --porcelain`. Stop on an
   unexpected dirty target or a commit mismatch that changes a selected case.
4. For each selected case, resolve the target file and actual pytest node from
   `test_data.node_id`. Confirm the node exists exactly once with collection;
   missing, duplicated, or unmappable nodes are `BLOCKED`. Do not assume a
   global path, infer a node from a title, or add a second implementation of the
   same case ID.

   Read the live `pytest.ini`, `conftest.py`, relevant config, the existing node,
   its directly used fixtures/helpers, and one or two adjacent golden samples.
   `同一用例 ID 只保留一个可收集节点。`

   Build the case-to-node map for selected cases and any unselected case that
   shares a selected node. When two different case IDs resolve to the same
   pytest node, record both IDs and the shared file/function. If their saved
   criteria differ or the effect on any unselected owner is not explicit,
   return `BLOCKED` before editing. Proceed for a shared node only when the
   required behavior is identical and every case using that node is selected.
5. Before the first target edit, complete the repository preflight in
   `implementation-plan.md`:

   - selected case ID and actual pytest node;
   - relevant fixture, helper, and configuration dependencies;
   - shared-node ownership and impact on other cases;
   - patch scope for every `CODE_GAP`; a case-local gap is the selected pytest
     method body only;
   - one disposition row per saved precondition, action, and success criterion,
     including its case ID and original field path;
   - blocking prerequisites, limited to conditions that affect an
     implementation criterion or node availability.

   Use exactly one disposition from this table:

   ```text
   EXISTING_CODE: name the existing node/helper/fixture/config/log capability.
   CODE_GAP: identify only an observable criterion not covered by existing code.
   PLAN_REPORT: identify the plan/report field or evidence location that satisfies it.
   ```

   Existing helpers, fixtures, logging, configuration, and recovery behavior
   count as satisfaction; do not add code merely to restate them. Only
   `CODE_GAP` rows may produce a source patch. `PLAN_REPORT` rows belong in the
   existing plan or report and never justify target code. After editing, append
   actual commands and results to the plan, but keep the pre-edit selection and
   disposition tables visible.

   Lack of a dedicated configuration key does not turn an existing case-specific
   literal into `CODE_GAP`. Before accepting `READY_TO_EDIT`, reject a planned
   patch that adds a config key or fixture field, adds a shared helper, changes
   another case, or generalizes or refactors shared code without an explicit
   saved criterion.
6. Select one plan outcome before editing:

   - `READY_TO_EDIT`: at least one observable `CODE_GAP` remains, no blocker
     exists, and the patch can stay inside the selected case scope; a case-local
     gap uses only the selected pytest method body;
   - `ALREADY_SATISFIED`: every selected requirement is owned by
     `EXISTING_CODE` or `PLAN_REPORT`, so the target diff must be empty;
   - `BLOCKED`: a required node, material, key criterion, or unambiguous shared
     node mapping is unavailable, so the target diff must be empty and the plan
     names the selected ID and continuation condition.

   Missing unselected material does not change this outcome. Evidence metadata
   and execution-only prerequisites do not block implementation by themselves;
   carry them in the plan/report and keep any real-device result `NOT_RUN`.
7. A shell command's echoed text does not satisfy an assertion. For a
   selected-method-local path criterion, perform a separate runtime check inline
   after preparation cleanup and before decode or another business action. The
   check must prove that the exact named path has no directory entry; a dangling
   symbolic link still counts as present. Emit an execution-derived sentinel,
   read it back, and assert the result. Bind the subsequent output marker to the
   same run. Do not add a shared helper for this case-local check.
8. Reuse only repository fixtures and registered markers. Leave device reset to the repository's autouse fixture unless reboot is the tested action.
9. Before the first pytest or Python import probe in a fresh target, set `PYTHONDONTWRITEBYTECODE=1` and invoke Python as `python -B`. If deliberate bytecode output is needed, set `PYTHONPYCACHEPREFIX` to a directory under the requested output. For L1 syntax checks, use in-memory `compile(...)` or `py_compile` with an explicit output path under the run directory; plain `py_compile` with `-B` is not cache-free. Use the target repository's actual Python/tooling for available L1 and L2 checks, and use `collect-only` with `-p no:cacheprovider`. Direct logs, JUnit input, cache paths, and reports to the requested output directory.
10. After all checks, scan the whole target repository, including ignored files, for `__pycache__`, `.pyc`, `.pyo`, and `.pytest_cache`; the expected count is zero.
11. Never count successful collection as case execution. Do not execute the serial node unless the user separately authorizes a real-device run. Keep L3 and device results as `NOT_RUN`.
    真实设备执行本轮保持 `NOT_RUN`。

### Required implementation artifacts

Write these to the requested output directory:

```text
implementation-plan.md
implementation-report.json
<case-id>.patch
logs/collect-only.log
logs/<case-id>.junit.xml
```

`implementation-plan.md` must retain the pre-edit selection, shared-node,
repository, and disposition records and state working directory, exact argv,
preconditions, environment variables, log directory, result criteria, cleanup,
and `L3: NOT_RUN`. `implementation-report.json` must, for each selected case,
include the target commit, case ID, node ID, node count before/after, file
SHA-256 before/after, exact commands, exit codes, and separately labeled
L1/L2/L3 status. Never fill a result that the current process did not observe.
No additional report schema or file is required for selection.

Before returning, verify:

- `git diff --check` succeeds;
- only the files justified by the selected case scope are changed;
- each unique case ID still has one collectable node;
- the generated patch matches the live target diff;
- collection output and JUnit locations are under the requested output directory;
- no real-device result is claimed.

## Failure output

CLI failures are JSON records on stderr with a nonzero exit. Preserve them as evidence. Do not rewrite a failed or missing result as success. If a minimum repair cannot resolve an environment blocker, return `BLOCKED` with the exact command, exit code, log path, and next prerequisite.
