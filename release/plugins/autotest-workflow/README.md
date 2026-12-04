# autotest-workflow

`autotest-workflow` is a Codex plugin with one visible skill and two independent actions:

- `design` creates a strategy, implementation plan, detailed manual case, `test_cases.yaml`, and Zen XMind from a requirement.
- `implement` applies saved cases and the matching Zen XMind to a target pytest repository, then produces a patch and executable test plan.

Current candidate version: `0.3.0`.

## Requirements

- Python 3.11 or newer.
- The skill's direct third-party dependency is `PyYAML==6.0.3`; install it from:

  ```powershell
  python -m pip install -r plugins/autotest-workflow/skills/autotest-workflow/requirements.txt
  ```

- Python's standard library supplies ZIP, JSON, hashing, path, and validation helpers. There is no runtime dependency on the development repository, a personal `.agents` directory, platform tests, or the original target repository.

## Rebuild a fixed source

The version tags identify the source used for the release archives. The release
acceptance evidence records the exact Git commit behind each tag.

```powershell
git clone https://github.com/RUN-Alex-project/autotest-workflow.git
Set-Location autotest-workflow
git switch --detach autotest-workflow/v0.3.0
git archive --format=zip --output=../autotest-workflow-0.3.0.zip HEAD release
Set-Location ..
Expand-Archive -LiteralPath autotest-workflow-0.3.0.zip -DestinationPath autotest-workflow-0.3.0
Set-Location autotest-workflow-0.3.0/release
```

Use `autotest-workflow/v0.2.0` instead when rebuilding the fixed previous
sample. Keep the two exported directories separate so their manifests and file
hashes can be audited independently.

## Native install

From the root of this release:

```powershell
codex plugin marketplace add .
codex plugin add autotest-workflow@autotest-local --json
codex plugin list --marketplace autotest-local --json
```

Confirm that the list reports `autotest-workflow`, version `0.3.0`, `installed=true`, and `enabled=true`. The `plugin add --json` output includes the actual `installedPath`; use that path when auditing the installed files.

## Upgrade and roll back

For a local marketplace, the current Codex CLI uses a deliberate manual
replacement flow. Set `$targetRelease` to the exported release root for
`0.3.0` when upgrading, or to the fixed `0.2.0` export when rolling back.

```powershell
codex plugin remove autotest-workflow@autotest-local --json
codex plugin marketplace remove autotest-local --json
codex plugin marketplace add $targetRelease --json
codex plugin add autotest-workflow@autotest-local --json
codex plugin list --marketplace autotest-local --json
```

This is a remove-and-reinstall operation, not an in-place upgrade. Check the
reported version and `installedPath` after each transition, and compare the
installed files with the selected frozen export. Use an isolated `CODEX_HOME`
when testing these transitions without changing a working installation.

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

The H.264 evidence covers source-backed design, the same YAML/Zen handoff, a
minimum patch to the selected existing method, L1 syntax validation, and
collection of exactly one target pytest node. It does not execute the H.264
sample on a board.

The second-repository evidence covers `unified-ci` at its fixed test baseline:
the selected pure-host pytest node actually ran and reported `1 passed`, with
JUnit `tests=1` and zero failures, errors, or skips.

Real device execution, serial/NFS interaction, live CI jobs, and L3 business
pass/fail remain explicitly `NOT_RUN`.
