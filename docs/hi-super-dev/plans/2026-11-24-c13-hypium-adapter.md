# C13 Hypium Adapter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hi-super-dev:subagent-driven-development (recommended) or hi-super-dev:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement and independently verify a Hypium UI adapter and its real repository-producer contract without executing an OpenHarmony build or device action.

**Architecture:** Build the real C07 producer first, then the stateless six-method adapter. Separate discovery, build readiness, and L3 result evidence so missing SDK/device facts cannot become false build or pass claims.

**Tech Stack:** Python 3.11+, pytest, JSON, JUnit XML, OpenHarmony Hypium/UiDriver, xDevice.

## Global Constraints

- Production changes are limited to `autotest_workflow/probe/repository.py`,
  `autotest_workflow/adapters/hypium_adapter.py`, and
  `autotest_workflow/adapters/hypium_evidence.py`.
- Tests and test evidence belong to the independent test owner; SE owns design, review, and final acceptance.
- Use the real `ActsUiTest` baseline and `uitestUiWindowTest#testApi9_UiWindow_getBundleName` from `37cc613a2dfb0d5517bd03f9483f767d6f5eddea`.
- Keep static discovery, SDK/build readiness, and device/L3 readiness separate.
- No schema/version, real repository, OpenHarmony source, Git AI, or device configuration changes.
- No HAP build, hdc, device, UI action, screenshot, or CV610 execution.
- Subagents use `ccs-api/deepseek-v4.1-flash` with `reasoning_effort=max`; the main agent acts as SE.

---

### Task 1: Real Baseline And Hypium Producer

**Files:**
- Create: `docs/testing/pilots/hypium-baseline/README.md`
- Create: `tests/integration/test_c13_hypium_probe_adapter.py`
- Modify: `autotest_workflow/probe/repository.py`

**Interfaces:** The public `probe_repository()` consumes the bounded reference copy and emits a unique `hypium_ui` capability with canonical `describe#it` nodes and a real `OHJSUnitTest` execution entry.

- [ ] **Step 1: Preserve the real baseline**

Record the real source revision, selected case, Hypium `1.0.11`, bundle
`com.uitest.acts`, module `entry_test`, three HAP names, and current SHA-256
values in the baseline README. Preserve the original bounded capture under
`.hi-super-dev/sdd/evidence/2026-11-24/c13/reference/` for audit history, and
use `tests/fixtures/hypium/reference/` plus
`tests/fixtures/hypium/reference-evidence/` as the authoritative tracked test
fixtures.

- [ ] **Step 2: Write producer RED tests**

```python
def test_real_hypium_probe_emits_ui_case_and_xdevice_entry(real_reference):
    probe = probe_repository(repository=real_reference, adapters=["hypium_ui"])
    capability = unique_hypium_capability(probe)
    assert capability["support_status"] == "ready"
    assert "uitestUiWindowTest#testApi9_UiWindow_getBundleName" in {
        item["node_id"] for item in capability["golden_samples"]
    }
    assert any(
        "OHJSUnitTest" in json.dumps(item)
        for item in capability["execution_entries"]
    )
```

- [ ] **Step 3: Run the producer test and confirm RED**

Run: `python -B -m pytest tests/integration/test_c13_hypium_probe_adapter.py -q -W error`
Expected: failure for missing producer fields or incorrect sample/runner parsing.

- [ ] **Step 4: Implement only Hypium-specific producer corrections**

Parse `describe`/`it`, Hypium dependency, module/test config, and the real
`OHJSUnitTest` entry. Preserve per-file hashes and runtime `not_verified`.

- [ ] **Step 5: Re-run producer and existing C07/C08 tests**

Run: `python -B -m pytest tests/integration/test_c13_hypium_probe_adapter.py tests/routing/test_probe_schema_states.py -q -W error`
Expected: all pass without schema changes.

### Task 2: Six-Method Hypium Adapter

**Files:**
- Create: `autotest_workflow/adapters/hypium_adapter.py`
- Create: `autotest_workflow/adapters/hypium_evidence.py`
- Create: `tests/adapters/test_hypium_adapter.py`
- Create: `tests/adapters/test_hypium_evidence.py`

**Interfaces:** Implement the same `Adapter` Protocol used by the existing adapters, with exact `L3`, `native`, `single`, `hypium_ui_automation`, and `reports/result/<module>.xml` contracts.

- [ ] **Step 1: Write adapter RED tests**

Cover six methods, deep copy, route/capability mismatch, discovery/build/run
gaps, build argv, L3 result evidence, malformed JSON, async completion, XML
summary validation, HAP/device/run/hash binding, and false-pass rejection.

```python
def test_l3_pass_requires_current_hap_xml_and_ui_tree(valid_l3_raw):
    result = HypiumAdapter().normalize_result(valid_l3_raw)
    assert result["verdict"] == "passed"

def test_missing_dump_layout_cannot_pass(valid_l3_raw):
    valid_l3_raw["execution_evidence"].pop("dump_layout")
    assert HypiumAdapter().normalize_result(valid_l3_raw)["verdict"] != "passed"
```

- [ ] **Step 2: Run adapter tests and confirm RED**

Run: `python -B -m pytest tests/adapters/test_hypium_adapter.py -q -W error`
Expected: setup failure only because the production adapter is absent.

- [ ] **Step 3: Implement the adapter**

Use one evidence audit for discovery/build/run readiness. Plan only currently
supported steps. Require current HAP, XML, stdout/stderr, dumpLayout, device,
run, and source bindings for L3 pass.

- [ ] **Step 4: Run adapter and real-producer integration tests**

Run: `python -B -m pytest tests/adapters/test_hypium_adapter.py tests/integration/test_c13_hypium_probe_adapter.py -q -W error`
Expected: all pass with valid positive controls and no real device action.

### Task 3: Final Verification And Acceptance

**Files:**
- Create: `docs/testing/2026-11-24-c13-hypium-adapter-verification.md`
- Modify: `docs/architecture/2026-11-24-c13-hypium-adapter-design.md`

**Interfaces:** Final exact-byte production/test/JUnit evidence and independent review verdict.

- [ ] **Step 1: Run complete regression**

Run all C13 tests, all C10-C12 tests, C07 pure/boundary/schema groups, and C08
71 tests with warnings treated as errors.

- [ ] **Step 2: Compile and check the complete diff**

Run `python -B -m py_compile` on all three production files and a temporary-index
`git diff --cached --check` that includes every new file.

- [ ] **Step 3: Perform independent final review**

Review the full diff and exact-byte evidence. Fix all Critical/Important
findings before acceptance; record Minor findings without hiding them.

- [ ] **Step 4: Record acceptance and commit C13 only**

Record hashes, test counts, real probe status, all NOT_RUN boundaries, and the
review verdict. Commit only reviewed C13 paths. Do not push and do not start
C14.
