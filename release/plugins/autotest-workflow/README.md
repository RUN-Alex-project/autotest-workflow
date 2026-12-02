# autotest-workflow

`autotest-workflow` is a Codex plugin with one visible skill and two independent actions:

- `design` creates a strategy, implementation plan, detailed manual case, `test_cases.yaml`, and Zen XMind from a requirement.
- `implement` applies saved cases and the matching Zen XMind to a target pytest repository, then produces a patch and executable test plan.

## Requirements

- Python 3.11 or newer.
- The skill's direct third-party dependency is `PyYAML==6.0.3`; install it from:

  ```powershell
  python -m pip install -r plugins/autotest-workflow/skills/autotest-workflow/requirements.txt
  ```

- Python's standard library supplies ZIP, JSON, hashing, path, and validation helpers. There is no runtime dependency on the development repository, a personal `.agents` directory, platform tests, or the original target repository.

## Native install

From the root of this release:

```powershell
codex plugin marketplace add .
codex plugin add autotest-workflow@autotest-local --json
codex plugin list --marketplace autotest-local --json
```

Confirm that the list reports `autotest-workflow`, version `0.2.0`, `installed=true`, and `enabled=true`. The `plugin add --json` output includes the actual `installedPath`; use that path when auditing the installed files.

## Invoke design

```text
Use $autotest-workflow with the design action. Read the supplied requirement and write strategy.md, solution.md, coverage-and-case.md, test_cases.yaml, and test_cases.xmind to the requested output directory. Render and read back Zen, keep every case ID, and mark real device execution NOT_RUN.
```

## Invoke implement

```text
Use $autotest-workflow with the implement action. Use the supplied test_cases.yaml, matching test_cases.xmind, live pytest repository, and output directory. Follow the repository's current pytest and serial fixtures, update the existing node instead of adding a duplicate, produce the patch and implementation report, and do not run real-device execution.
```

When the handoff contains multiple cases, name the case IDs to implement in the
request. A one-case handoff keeps the default selection. Selection is invocation
scope only; it does not add a YAML/Zen field, CLI, schema, action, or executor.
`implement` records the selected IDs and pre-edit outcome
(`READY_TO_EDIT`, `ALREADY_SATISFIED`, or `BLOCKED`) in the existing
`implementation-plan.md` before any target edit.

## Check independent requirement association

When a separate JSON array of requirement IDs that must be associated with
automated cases is available, run:

```powershell
python scripts/check_requirement_coverage.py --requirements "<requirements.json>" --input "<test_cases.yaml>"

# Optional exact per-case association check
python scripts/check_requirement_coverage.py --requirements "<requirements.json>" --case-requirements "<case-requirements.json>" --input "<test_cases.yaml>"
```

A complete association exits `0` and reports the required and actual covered
IDs. Missing IDs exit nonzero and identify `test_cases[].requirement_ids`, which
blocks design handoff. When `--case-requirements` is supplied as a JSON object
mapping each listed case ID to its complete requirement-ID array, those cases
are checked individually for missing and unexpected IDs. All mismatches are
reported together and block design handoff; cases not listed in the mapping are
not extra-checked. This check is separate from the existing YAML/Zen alignment
script. Without an independent baseline, a design can report only a design
self-check.

## Evidence status

The release's acceptance exercises document generation, deterministic Zen round-trip, real installation, two fresh Codex sessions, a target H.264 pytest patch, and `collect-only`. It does not execute the H.264 sample on a board. Real device execution, serial/NFS interaction, output-file freshness, and business pass/fail remain explicitly `NOT_RUN`.
