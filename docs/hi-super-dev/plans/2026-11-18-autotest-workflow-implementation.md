# Autotest Workflow Production Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hi-super-dev:subagent-driven-development (recommended) or hi-super-dev:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现五个 Agent Skill、版本化契约、脑图、路由、仓库探测、工作流恢复、分级验证和安装体系，并用真实 pytest/GTest 与 OpenHarmony Host 试点验证。

**Architecture:** 以已批准的详细设计和 418 条接口测试用例为准，采用测试先行的组件交付。测试 agent 独占 `tests/**` 与 `pytest.ini`，开发 agent 独占生产包、schemas、templates、skills 和 requirements；每个组件通过独立评审后才能进入下一组件。

**Tech Stack:** Python 3.11+、PyYAML、jsonschema Draft 2020-12、defusedxml、pytest、Playwright、XMind ZIP/JSON/XML、Git、Codex `multi_agent_v1`。

## Global Constraints

- 上游：`docs/architecture/`、`docs/testing/`、`docs/reviews/test-design-status.json`；测试设计批准提交为 `a943ada`。
- 六个主契约版本不得改变：`strategy_interface 1.1`、`solution_interface 1.1`、`design_interface 1.0`、`implementation_interface 1.0`、`verification_report 1.0`、`workflow_run 1.0`。
- 23 个版本化 schema 的分类以 `docs/architecture/detailed-design.md` 为准；`workflow_event`、`acceptance-matrix`、`review-evidence` 是公开辅助契约。
- 测试 agent 只能写 `tests/**`、`pytest.ini` 和测试报告；开发 agent 只能写生产文件；SE 写评审、集成和最终安装记录。
- 开发与测试子 agent 使用 `model: "ccs-api/deepseek-v4.1-flash"`，请求 `reasoning_effort: "max"`，每次 spawn/send_input 前附用户指定提示词。
- 所有生产函数和 CLI 必须与 `interface-control.md` 一致；禁止用修改测试期望来迁就实现。
- `test_cases.yaml` 是唯一可编辑事实源，`design_interface.test_cases` 是带源哈希的冻结快照。
- 13 个 draft 消费入口默认拒绝 draft，只有显式 `--allow-draft` 才允许草稿 pilot；draft 永远不具备正式验收或发布资格。
- 未执行不能成为 passed；Host 结果不能成为目标板结果；`capability_gap` 不能生成占位可运行代码。
- 不修改真实测试仓或 `.agents/skills`，直到 Task 11 的显式安装门禁。默认不烧录、不触发正式 CI、不推送、不创建 PR。

---

### Task 1: 测试 agent 建立契约测试与 fixture

**Files:**
- Create: `pytest.ini`
- Create: `tests/conftest.py`
- Create: `tests/contracts/test_handoff_contracts.py`
- Create: `tests/contracts/test_solution_normalization.py`
- Create: `tests/contracts/test_public_cli_protocol.py`
- Create: `tests/fixtures/contracts/valid-design.yaml`
- Create: `tests/fixtures/contracts/draft-design.yaml`
- Create: `tests/fixtures/contracts/legacy-solution-1.0.yaml`
- Create: `tests/fixtures/contracts/invalid-missing-success.yaml`
- Create: `tests/fixtures/contracts/schema-catalog.json`

**Interfaces:**
- Consumes: `docs/testing/interface-test-cases.yaml` 中 COMMON、SCHEMA、VALIDATE、NORMALIZE、DRAFT 用例。
- Produces: 可执行的 RED 契约测试和 fixture，供 Task 2 实现到 GREEN。

- [ ] **Step 1: 写 pytest 配置和公共 CLI 辅助**

`pytest.ini` 固定：

```ini
[pytest]
testpaths = tests
addopts = -ra
markers =
    contract: schema and handoff contracts
    mindmap: XMind and HTML projections
    routing: repository probe and framework routing
    integration: workflow and real repository integration
    playwright: browser rendering verification
```

`tests/conftest.py` 提供 `run_cli(script, args, cwd, env)`，返回 argv、returncode、stdout、stderr 和解析后的单 JSON；禁止 shell 字符串执行。

- [ ] **Step 2: 写核心失败测试**

至少包含以下真实测试：

```python
def test_missing_success_criteria_returns_input_blocker(run_cli, fixture_dir):
    result = run_cli(
        "validate_handoff.py",
        ["--kind", "design", "--input", str(fixture_dir / "invalid-missing-success.yaml")],
    )
    assert result.returncode == 3
    payload = result.json
    assert payload["status"] == "error"
    assert payload["errors"][0]["type"] == "input_blocker"
    assert "success_criteria" in payload["errors"][0]["message"]


def test_legacy_solution_normalization_preserves_unknown_fields(run_cli, fixture_dir, tmp_path):
    output = tmp_path / "normalized.yaml"
    result = run_cli(
        "normalize_solution.py",
        ["--input", str(fixture_dir / "legacy-solution-1.0.yaml"), "--output", str(output)],
    )
    assert result.returncode == 0
    document = yaml.safe_load(output.read_text(encoding="utf-8"))
    payload = document["solution_interface"]
    assert payload["schema_version"] == "1.1"
    assert payload["x_project_extension"] == {"keep": [1, 2, 3]}
    assert payload["validation_mode"] == "formal"
    assert payload["acceptance_eligible"] is False
```

- [ ] **Step 3: 为公开 CLI 和内部 callable 建立明确区分**

公开 CLI 测试使用真实 `argv`；内部测试只允许调用测试计划批准的 `normalize_result`、`resolve_within_root`、`sync_skills`、`execute_stage`。每个内部测试同时断言 `pytest_process_exit_code == 0` 与独立 `product_result`，不把 pytest 进程码当产品码。

- [ ] **Step 4: 运行 RED**

Run:

```powershell
python -m pytest tests/contracts -q
```

Expected: 因生产包和脚本尚不存在而 FAIL，错误为模块/脚本不存在；不得出现 skip 或 xfail。

- [ ] **Step 5: 提交测试**

```bash
git add pytest.ini tests/contracts tests/fixtures/contracts tests/conftest.py
git commit -m "test: add contract verification suite"
```

### Task 2: 开发 agent 实现项目骨架和契约层

**Files:**
- Create: `requirements.txt`
- Create: `autotest_workflow/__init__.py`
- Create: `autotest_workflow/contracts/{constants,errors,loader,validation,versions,solution_normalize,semantics}.py`
- Create: `autotest_workflow/io/{atomic,hashes,paths,redaction}.py`
- Create: `autotest_workflow/security/{paths,redaction}.py`
- Create: `autotest_workflow/cli/{common,validate_handoff,normalize_solution}.py`
- Create: `scripts/{validate_handoff,normalize_solution}.py`
- Create: `schemas/common-1.0.schema.json` 及下方列出的其余 22 个版本化 schema

**Interfaces:**
- Consumes: Task 1 测试、详细设计第 1-5 章、ICD 第 1-4 章。
- Produces: `load_document(path) -> dict`、`validate_document(kind, document, source_path) -> dict`、`normalize_solution(document) -> dict` 和两个稳定 CLI。

Schema 文件清单固定为：

```text
schemas/common-1.0.schema.json
schemas/strategy-interface-1.1.schema.json
schemas/solution-interface-1.0.schema.json
schemas/solution-interface-1.1.schema.json
schemas/design-interface-1.0.schema.json
schemas/implementation-interface-1.0.schema.json
schemas/verification-report-1.0.schema.json
schemas/workflow-run-1.0.schema.json
schemas/workflow-event-1.0.schema.json
schemas/workflow-intake-1.0.schema.json
schemas/repository-probe-1.0.schema.json
schemas/route-decision-1.0.schema.json
schemas/adapter-result-1.0.schema.json
schemas/contract-vector-1.0.schema.json
schemas/case-semantic-set-1.0.schema.json
schemas/mindmap-render-manifest-1.0.schema.json
schemas/semantic-diff-1.0.schema.json
schemas/resume-plan-1.0.schema.json
schemas/repair-manifest-1.0.schema.json
schemas/cli-result-1.0.schema.json
schemas/authorization-1.0.schema.json
schemas/acceptance-matrix-1.0.schema.json
schemas/review-evidence-1.0.schema.json
```

- [ ] **Step 1: 建立依赖与包骨架**

`requirements.txt` 固定：

```text
PyYAML>=6.0.2,<7
jsonschema>=4.23,<5
defusedxml>=0.7.1,<1
pytest>=8.3,<9
playwright>=1.48,<2
```

生产模块只承担架构登记的职责，脚本只做参数解析和 `cli_result 1.0` 输出。

- [ ] **Step 2: 实现安全读取和 schema 校验**

关键接口：

```python
def load_document(path: Path) -> dict:
    """Safe-load YAML/JSON with duplicate-key, alias, size and encoding checks."""


def validate_document(kind: str, document: dict, source_path: Path) -> dict:
    """Return normalized validation details or raise ContractError/InputBlocker."""
```

实现 envelope 检查、23 schema 的本地 `$ref`、业务 ID 校验、final 非空、draft 默认拒绝和 `--allow-draft`、未知字段透传。

- [ ] **Step 3: 实现 legacy solution 归一化**

```python
def normalize_solution(document: dict) -> dict:
    """Preserve envelope/unknown fields and deterministically derive 1.1 context."""
```

规则为：显式 context 优先且冲突阻断；`draft -> draft/false/false`，`final -> formal/false/false`；旧 `automation_route` 只生成 hint；缺 `source_strategy_schema` 返回退出 2；不改写输入对象。

- [ ] **Step 4: 运行契约测试**

Run:

```powershell
python -m pip install -r requirements.txt
python -m pytest tests/contracts -q
```

Expected: Task 2 负责的 validate/normalize、23 schema、公共 CLI 协议和相关内部函数全部 PASS，0 skip、0 xfail、0 未解释 warning。完整 contracts 套件中的剩余失败只能来自 Task 4 的 render/read/compare、Task 6 的 probe/route、Task 8 的 workflow/resume/verify/install/execute_stage，以及尚未交付的适配器；不得为追求本阶段全套绿灯而越界实现这些组件，也不得修改或跳过测试。

- [ ] **Step 5: 提交实现**

```bash
git add requirements.txt autotest_workflow scripts schemas
git commit -m "feat: implement handoff contracts and normalization"
```

### Task 3: 测试 agent 建立脑图、HTML 和安全测试

**Files:**
- Create: `tests/mindmap/test_xmind_roundtrip.py`
- Create: `tests/mindmap/test_semantic_drift.py`
- Create: `tests/mindmap/test_html_projection.py`
- Create: `tests/mindmap/test_browser_projection.py`
- Create: `tests/mindmap/test_archive_security.py`
- Create: `tests/fixtures/mindmap/valid-minimal.yaml`
- Create: `tests/fixtures/mindmap/machine-human-priority-conflict.xmind`
- Create: `tests/fixtures/mindmap/duplicate-case-id.xmind`
- Create: `tests/fixtures/mindmap/malicious-members.py`

**Interfaces:**
- Consumes: RENDER、READ、COMPARE、SECURITY、Playwright 用例以及 Task 2 契约实现。
- Produces: Zen/legacy 往返、漂移、HTML、恶意归档和浏览器 RED 测试。

- [ ] **Step 1: 写两种格式语义往返测试**

```python
@pytest.mark.parametrize("artifact", ["test_cases.xmind", "test_cases-legacy.xmind"])
def test_xmind_roundtrip_preserves_case_semantics(run_cli, valid_design, tmp_path, artifact):
    rendered = run_cli("render_mindmap.py", ["--design", str(valid_design), "--output-dir", str(tmp_path)])
    assert rendered.returncode == 0
    read = run_cli("read_mindmap.py", ["--input", str(tmp_path / artifact), "--output", str(tmp_path / f"{artifact}.json")])
    assert read.returncode == 0
    compared = run_cli(
        "compare_case_semantics.py",
        ["--source", str(valid_design), "--candidate", str(tmp_path / f"{artifact}.json"), "--output", str(tmp_path / "diff.json")],
    )
    assert compared.returncode == 0
    assert compared.json["details"]["equal"] is True
```

- [ ] **Step 2: 写冲突和安全测试**

覆盖 root/leaf=2、人机冲突=3、重复 ID=2、缺业务字段=3、真实 NUL、ZIP slip、绝对路径、重名、DTD/ENTITY、ZIP bomb、路径穿越和源/run hash 不一致。恶意 ZIP 由 `malicious-members.py` 在 tmp 目录生成，不能写入源树。

- [ ] **Step 3: 写浏览器测试**

使用 Playwright 同步 API，桌面 `1440x1000` 和移动 `390x844` 检查：

```python
assert page.locator("#mindmap-root").is_visible()
assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
assert external_requests == []
assert page.locator("[data-case-id='TC-MIND-001']").count() == 1
```

同时检查展开/折叠、搜索、用例详情、draft 标识和文本不重叠。

- [ ] **Step 4: 运行 RED**

Run:

```powershell
python -m pytest tests/mindmap -q
```

Expected: 因 render/read/compare 和 HTML 尚未实现而 FAIL，无 skip/xfail。

- [ ] **Step 5: 提交测试**

```bash
git add tests/mindmap tests/fixtures/mindmap
git commit -m "test: add mindmap and browser verification suite"
```

### Task 4: 开发 agent 实现 XMind、HTML 和语义比较

**Files:**
- Create: `autotest_workflow/mindmap/{group_model,notes,xmind_zen,xmind_legacy,html_projection}.py`
- Create: `autotest_workflow/security/{archives,xml_safe,html_safe}.py`
- Create: `autotest_workflow/cli/{render_mindmap,read_mindmap,compare_case_semantics}.py`
- Create: `scripts/{render_mindmap,read_mindmap,compare_case_semantics}.py`
- Create: `templates/mindmap/{index.html,projection.css,projection.js}`

**Interfaces:**
- Consumes: Task 2 契约层和 Task 3 测试。
- Produces: `render_mindmap(design, output_dir) -> dict`、`read_mindmap(path) -> dict`、`compare_case_semantics(source, candidate) -> dict` 和单文件 HTML。

- [ ] **Step 1: 实现统一树和完整 notes**

按“项目/模块/测试层/对象/维度/用例”稳定排序。每个叶节点包含完整 case envelope、document context、`input_order` 和固定人类标签，不得只写 ID。

- [ ] **Step 2: 实现 Zen 与 legacy 读写**

现代格式使用 ZIP + `content.json/metadata.json/manifest.json`；legacy 使用 defusedxml 和固定 XMind 8 namespace。实现归档大小、条数、压缩比、路径、重名和 XML 安全检查。

- [ ] **Step 3: 实现语义比较和漂移报告**

```python
def compare_case_semantics(source: dict, candidate: dict) -> dict:
    """Compare normalized cases and document context; return structured semantic diff."""
```

比较 `document_status`、validation mode、eligibility、assumptions、open_items、case fields 和 source hash；敏感值只输出指纹，超长值截断并保留全文 SHA-256。

- [ ] **Step 4: 实现单文件 HTML**

HTML/CSS/JS 全部内嵌，严格转义 JSON 和文本；包含响应式树、展开/折叠、搜索、详情、draft context、coverage matrix 和零外部资源。不得使用外部 CDN 或网络字体。

- [ ] **Step 5: 运行脑图和浏览器测试**

Run:

```powershell
python -m pytest tests/mindmap -q
python -m playwright install chromium
python -m pytest tests/mindmap/test_browser_projection.py -q
```

Expected: 全部 PASS；两种 XMind 语义往返一致，浏览器无外部请求、无横向溢出和脚本错误。

- [ ] **Step 6: 提交实现**

```bash
git add autotest_workflow scripts templates
git commit -m "feat: implement mindmap projections and semantic comparison"
```

### Task 5: 测试 agent 建立仓库探测和路由测试

**Files:**
- Create: `tests/routing/test_repository_probe.py`
- Create: `tests/routing/test_route_matrix.py`
- Create: `tests/routing/test_dual_contract_routes.py`
- Create: `tests/routing/test_registry_invalidation.py`
- Create: `tests/fixtures/routing/repositories/ready-pytest/pytest.ini`
- Create: `tests/fixtures/routing/repositories/skeleton-ui/README.md`
- Create: `tests/fixtures/routing/repositories/oh-host/jsunit_lite/README.md`
- Create: `tests/fixtures/routing/route-cases.yaml`

**Interfaces:**
- Consumes: PROBE、ROUTE 和路由相关 SECURITY 用例。
- Produces: 四态能力、全路由矩阵、dual route、registry/source hash 失效和 capability gap RED 测试。

- [ ] **Step 1: 写能力状态测试**

```python
def test_readme_only_ui_repository_is_skeleton_not_ready(run_cli, ui_skeleton, tmp_path):
    result = run_cli("probe_repository.py", ["--repository", str(ui_skeleton), "--output", str(tmp_path / "probe.json")])
    assert result.returncode == 0
    capability = result.json["details"]["capabilities"][0]
    assert capability["support_status"] == "skeleton"
    assert capability["evidence"]


def test_blocked_unknown_and_skeleton_gap_have_distinct_exit_codes(run_cli, design_with_two_routes, probe_with_two_routes, tmp_path):
    output = tmp_path / "routes.json"
    blocked = run_cli("route_cases.py", ["--design", str(design_with_two_routes["blocked"]), "--probe", str(probe_with_two_routes["blocked"]), "--output", str(output)])
    assert blocked.returncode == 4
    gap = run_cli("route_cases.py", ["--design", str(design_with_two_routes["skeleton"]), "--probe", str(probe_with_two_routes["skeleton"]), "--output", str(output)])
    assert gap.returncode == 0
```

- [ ] **Step 2: 写全矩阵和 dual route 测试**

覆盖 pytest、GTest Host/device、CppTestLite、纯 JS、JSI/NAPI、jsunit_lite、ArkTS、通用 UI、鸿蒙 UI、scenario 和 cross_contract。双侧结果必须按 `case_id + contract_id + vector_id + side + level + attempt` 唯一配对，任一侧 not_run 时一致性 not_run。

- [ ] **Step 3: 写证据失效测试**

改变 adapter registry、design SHA、test YAML SHA、probe SHA 或黄金样本时，route 必须退出 2，不能复用旧 ready 证据。

- [ ] **Step 4: 运行 RED**

Run:

```powershell
python -m pytest tests/routing -q
```

Expected: 因 probe/route/adapters 尚未实现而 FAIL，无 skip/xfail。

- [ ] **Step 5: 提交测试**

```bash
git add tests/routing tests/fixtures/routing
git commit -m "test: add repository and routing verification suite"
```

### Task 6: 开发 agent 实现仓库探测、适配器和路由

**Files:**
- Create: `autotest_workflow/probe/{repository,evidence}.py`
- Create: `autotest_workflow/routing/{engine,rules}.py`
- Create: `autotest_workflow/adapters/{base,pytest_adapter,gtest_adapter,uitest_adapter,hypium_adapter,node_js_adapter,js_binding_host_adapter,jsunit_lite_adapter,cpptestlite_adapter,cross_contract_adapter}.py`
- Create: `autotest_workflow/security/commands.py`
- Create: `autotest_workflow/cli/{probe_repository,route_cases}.py`
- Create: `scripts/{probe_repository,route_cases}.py`

**Interfaces:**
- Consumes: Task 2/4 契约和 Task 5 测试。
- Produces: `probe(repository) -> dict`、`match/probe/required_inputs/implementation_rules/verification_plan/normalize_result` 六方法适配器接口和 route decisions。

- [ ] **Step 1: 实现只读仓库探测**

记录 Git、配置文件、黄金样本、构建入口、运行时、adapter registry 和源 design/test hash。`ready` 必须同时具备实现、样本和执行入口；README/空目录只能是 skeleton。

- [ ] **Step 2: 实现适配器与路由优先级**

六方法签名固定：

```python
match(case: dict, repository: dict) -> dict
probe(repository: dict) -> dict
required_inputs(case: dict) -> list[dict]
implementation_rules() -> dict
verification_plan(case: dict) -> list[dict]
normalize_result(raw: dict) -> dict
```

路由先检查业务输入，再做匹配与证据消歧；唯一 ready 才可生成代码，skeleton/unsupported 返回 capability gap，unknown/平局返回 blocked。

- [ ] **Step 3: 实现 single/dual route 和跨入口配对**

`route_kind=dual` 时使用 `routes_by_side.js` 与 `.native`，两侧各自携带 target/framework/runner/dependency_mode。比较向量包含 contract/vector/side，缺任一侧结果时一致性 not_run。

- [ ] **Step 4: 实现安全命令计划**

只生成 argv，不用 shell 字符串；所有超时和数值边界按 ICD 校验。L3 或外部动作没有有效 authorization 时返回退出 6，不连接设备。

- [ ] **Step 5: 运行路由测试**

Run:

```powershell
python -m pytest tests/routing -q
python -m pytest tests/contracts tests/mindmap -q
```

Expected: 新路由测试和既有契约/脑图回归全部 PASS。

- [ ] **Step 6: 提交实现**

```bash
git add autotest_workflow scripts
git commit -m "feat: implement repository probing and framework routing"
```

### Task 7: 测试 agent 建立工作流、恢复、验收和集成测试

**Files:**
- Create: `tests/integration/test_workflow_resume.py`
- Create: `tests/integration/test_verification_results.py`
- Create: `tests/integration/test_formal_acceptance.py`
- Create: `tests/integration/test_install_skills.py`
- Create: `tests/integration/test_real_repository_pilot.py`
- Create: `tests/integration/test_openharmony_pilot.py`
- Create: `tests/fixtures/integration/formal-gate/README.md`
- Create: `tests/fixtures/integration/runs/README.md`

**Interfaces:**
- Consumes: WORKFLOW、RESUME、VERIFY、ACCEPT、INSTALL、PILOT、E2E 用例和前序组件。
- Produces: 状态机、resume、L0-L3、formal gate、安装和真实试点测试。

- [ ] **Step 1: 写状态和恢复测试**

覆盖 pre-start 12/0、启动后 11/1、record-stage、哈希失效、下游 superseded、repair manifest 可选、retry 0-2、旧证据只读、draft resume 显式 allow 和 fixture mutation 恢复。

- [ ] **Step 2: 写验证与正式门禁测试**

```python
def test_automatable_not_run_cannot_pass_acceptance_gate(run_cli, formal_run_with_not_run, tmp_path):
    result = run_cli(
        "autotest_workflow.py",
        ["record-stage", "--run", str(formal_run_with_not_run), "--event", "acceptance_gate", "--output", str(tmp_path / "run.json")],
    )
    assert result.returncode == 3
    run = yaml.safe_load((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert run["summary"]["eligibility_gate"]["acceptance_eligible"] is False
```

同时覆盖 manual 有效人工证据、blocked accepted_exclusion、unknown case/requirement/evidence、SE identity/revision/previous chain、source/run 双 hash、两 run 隔离和独立 release authorization。

- [ ] **Step 3: 写安装和真实试点测试**

安装只用临时 target，检查 dry-run、备份、本地修改冲突、五 Skill 发现和 hash。真实试点读取当前 `ws-ai-light` 与 OpenHarmony Host 资产，先验证 probe 和 L0-L2；设备 L3 没有当次授权时必须 not_run。

- [ ] **Step 4: 运行 RED**

Run:

```powershell
python -m pytest tests/integration -q
```

Expected: 工作流、验证和安装尚未实现而 FAIL；不得将环境缺失的用例改成 skip。

- [ ] **Step 5: 提交测试**

```bash
git add tests/integration tests/fixtures/integration
git commit -m "test: add workflow acceptance and integration suite"
```

### Task 8: 开发 agent 实现工作流、验证、门禁和安装

**Files:**
- Create: `autotest_workflow/workflow/{state,transitions,invalidation,orchestrator}.py`
- Create: `autotest_workflow/verification/{levels,executor,normalize,evidence}.py`
- Create: `autotest_workflow/install/{inventory,sync,verify}.py`
- Create: `autotest_workflow/cli/{workflow,resume_workflow,verify_implementation}.py`
- Create: `scripts/{autotest_workflow,resume_workflow,verify_implementation,install_skills,verify_installed_skills}.py`

**Interfaces:**
- Consumes: Task 7 测试及前序契约、路由、安全组件。
- Produces: `execute_stage(run, stage) -> dict`、`sync_skills(source, target, backup, selected, dry_run) -> dict`、workflow/resume/verify/install CLI。

- [ ] **Step 1: 实现 run 状态机和 record-stage**

实现合法迁移、阶段产物登记、workflow_event、summary 重算、source revision 和 run-relative evidence archive。design 启动后计数固定为 pending 11、in_progress 1。

- [ ] **Step 2: 实现 resume 和失效传播**

重算输入、registry、source 和 artifact hash，找到最早失效阶段并传播；旧证据标 superseded 而不删除。`repair_manifest` 可选并绑定 run/error/retry_count。

- [ ] **Step 3: 实现分级验证和结果归一化**

支持 L0-L3、argv 执行、超时、stdout/stderr/XML/截图、py_compile 显式 cfile、产品/测试/基础设施失败和 not_run。所有结果含六元 result key。

- [ ] **Step 4: 实现 acceptance/release gate**

验证 case_scopes 的全集和唯一性，分别处理 automated passed evidence、manual 人工证据和 accepted_exclusion 的 SE 批准。校验需求、用例、结果、SE agent、source revision、previous review 和 source/run 双 hash；release 另需独立 authorization。

- [ ] **Step 5: 实现安装同步与发现检查**

dry-run 默认只读；`--apply` 才写临时 target 或批准 target，并先备份。未知本地修改、hash 不一致或语义冲突退出 3；不得直接改 source。

- [ ] **Step 6: 运行集成测试和全量回归**

Run:

```powershell
python -m pytest tests/integration -q
python -m pytest -q
```

Expected: 所有已实现测试 PASS，0 skip/xfail；真实设备未授权结果保持 not_run，不被计入通过。

- [ ] **Step 7: 提交实现**

```bash
git add autotest_workflow scripts
git commit -m "feat: implement workflow verification and installation"
```

### Task 9: 开发 agent 完成五个 Skill 和使用文档

**Files:**
- Create: `skills/autotest-workflow/SKILL.md` 及其 references/scripts
- Create: `skills/autotest-case-design/SKILL.md` 及其 references/scripts
- Modify: `skills/autotest-strategy/**`
- Modify: `skills/autotest-solution/**`
- Modify: `skills/autotest-case/**`
- Create: `README.md`

**Interfaces:**
- Consumes: 已通过的 Task 2/4/6/8 组件和现有三个 Skill 的实时文件。
- Produces: 五个可发现 Skill、兼容契约、使用说明和安装输入。

- [ ] **Step 1: 原样导入现有三个 Skill**

保留现有正文结构、9 章策略、14 章方案、pytest/GTest 模板、assets 和 scripts。修改只允许增加 workflow 调用边界、solution 1.1、新路由和 design/implementation 交接，不得丢失现有专业规则。

- [ ] **Step 2: 新增 workflow 与 case-design**

`autotest-workflow` 声明 design/implement/resume、输入盘点、阶段门禁和错误传播；`autotest-case-design` 声明测试维度、完整用例字段、覆盖矩阵、XMind/HTML 生成与回读。两者都引用实际 CLI，不复制生产业务逻辑。

- [ ] **Step 3: 扩展 solution 与 case**

solution 默认输出 1.1 并兼容 1.0；case 增加 design interface、route decision、全部适配器、L0 和 implementation interface。保留实时仓库漂移检查及 pytest/GTest 黄金样本要求。

- [ ] **Step 4: 编写 README**

包含设计模式、实现模式、恢复模式、输入输出示例、精确命令、安装预览、验证级别、限制和试点路径。不得把未执行环境写成已通过。

提供同事从独立工作流仓库副本安装到自己 Codex 的步骤。说明 Python 依赖、Skill 安装位置、仓库副本的位置要求，以及目标测试仓和设备环境的配置入口。命令和已安装 Skill 的资源引用使用调用者配置或相对路径，适配含空格的仓库路径与 Skill 安装路径。

- [ ] **Step 5: 运行 Skill 静态与安装预览检查**

Run:

```powershell
python scripts/install_skills.py --source skills --target <临时target>
python scripts/install_skills.py --source skills --target <临时target> --apply --backup-dir <临时backup>
python scripts/verify_installed_skills.py --root <临时target> --expected-source skills
python -m pytest tests/integration/test_install_skills.py -q
```

Expected: 五个 Skill 均可发现，契约引用和职责检查通过，真实 `.agents/skills` 未修改。

在路径含空格的全新目录准备一份工作流仓库副本，使用单独的 Python 环境和自定义 Skill 目标做安装与校验。从副本外的工作目录按照 README 运行统一入口的本地冒烟验证，确认已安装 Skill 引用的脚本和契约可从副本解析。此验证使用仓库自带示例，测试仓访问及 SDK、板卡能力在真实试点阶段另行验证。

- [ ] **Step 6: 提交 Skill 与文档**

```bash
git add skills README.md
git commit -m "feat: package five agent testing skills"
```

### Task 10: 测试 agent 执行全量测试和真实试点

**Files:**
- Create: `docs/testing/execution-report.md`
- Create: `docs/testing/pilot-evidence.md`
- Create: `docs/testing/final-verification.json`

**Interfaces:**
- Consumes: Task 9 的完整实现和全部测试。
- Produces: 真实命令、退出码、测试统计、真实仓/Host/Playwright 证据和剩余 not_run。

- [ ] **Step 1: 执行全量自测**

Run:

```powershell
python -m pytest tests/contracts -q
python -m pytest tests/mindmap -q
python -m pytest tests/routing -q
python -m pytest tests/integration -q
python -m pytest -q
git diff --check
```

Expected: 全部 PASS，无 skip/xfail、无未解释 warning；记录实际总数和时长。

- [ ] **Step 2: 执行真实仓和 OpenHarmony 试点**

真实读取 `D:/jiangsongrun/Test/autotest-fresh-pull/ws-ai-light/test-cases-ai-light` 的 pytest.ini、conftest、配置、黄金样本和 CMake；在环境允许时执行 pytest collect 与 GTest Host 构建。OpenHarmony 执行现有 JS Host 和 Native Host 命令；没有真实入口、依赖或设备时给 capability_gap/not_run，不伪造成功。

- [ ] **Step 3: 执行浏览器与安装验收**

运行桌面/移动 Playwright、零外部请求和交互检查；对临时 target 安装五个 Skill 并验证发现、职责和契约。

- [ ] **Step 4: 分类所有结果**

每个失败标为 product_failed、test_failed、infrastructure_failed、blocked 或 not_run。开发修复前不得把失败改成 expected，测试 agent 不修改生产代码。

- [ ] **Step 5: 提交测试报告**

```bash
git add docs/testing/execution-report.md docs/testing/pilot-evidence.md docs/testing/final-verification.json
git commit -m "test: verify workflow and real host pilots"
```

### Task 11: SE 最终回归、安装和交付门禁

**Files:**
- Create: `docs/reviews/final-acceptance.md`
- Create: `docs/reviews/installation-record.json`
- Create: `docs/reviews/final-verification.json`

**Interfaces:**
- Consumes: Task 10 报告、完整 Git diff 和所有未解决项。
- Produces: SE 最终验收结论、真实安装记录和用户交付说明。

- [ ] **Step 1: 独立复核 diff 和测试证据**

SE 检查每个提交、文件所有权、生产/测试覆盖、失败分类和 not_run。Agent 自述不能代替 diff 与命令输出。

- [ ] **Step 2: 修复后全量回归**

若 Task 10 有产品缺陷，开发 agent 在独立修复提交中处理，测试 agent 复测；修复计划必须含具体文件和回归用例。只有全部 P0/P1 测试通过或形成明确外部阻塞后才进入安装。

- [ ] **Step 3: 备份并安装五个 Skill**

先执行 dry-run 和原 Skill 快照，再执行：

```powershell
python scripts/install_skills.py --source skills --target C:/Users/Administrator/.agents/skills --apply --backup-dir <带时间戳的备份目录>
python scripts/verify_installed_skills.py --root C:/Users/Administrator/.agents/skills --expected-source skills
```

Expected: 五个 Skill 安装后可发现，现有三个 Skill 的专业文件保留，hash/契约检查通过。

- [ ] **Step 4: 形成最终验收记录**

记录最终提交、全量测试、真实仓/Host 证据、安装结果、未执行 L3、UI/Hypium 骨架限制、已知风险和用户使用入口。正式证据不足时不得声明全部验收通过。

- [ ] **Step 5: 提交最终评审**

```bash
git add docs/reviews
git commit -m "review: record workflow delivery verification"
```

## Plan Self-Review

- 规范覆盖：契约、脑图、路由、仓库探测、workflow/resume、L0-L3、formal gate、五个 Skill、安装和真实试点均有对应任务。
- 测试先行：每个生产组件前先由测试 agent 建立真实 RED 测试，开发只负责实现到 GREEN。
- 类型一致：六方法适配器、`normalize_result`、`resolve_within_root`、`sync_skills`、`execute_stage` 与测试计划批准接口一致。
- 文件所有权：`tests/**` 归测试 agent，生产包/schemas/templates/skills 归开发 agent，评审和最终安装记录归 SE。
- 证据边界：所有真实执行和未执行都保留 verdict，不把设计、fixture 或静态检查当成最终验收。
- 范围控制：每个任务都有精确文件、接口、命令和提交，未加入独立的 UI/Hypium 框架内核建设。
