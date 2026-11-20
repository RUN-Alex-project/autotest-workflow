# Autotest Workflow Design Stage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hi-super-dev:subagent-driven-development (recommended) or hi-super-dev:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在编写生产代码前，完成开发 agent 详细架构、接口控制文档、测试 agent 接口用例以及 SE 两轮评审。

**Architecture:** 以 SE 设计规格为唯一上游，开发 agent 只拥有架构文档写入范围，测试 agent 只拥有测试设计写入范围。SE 通过结构化评审状态文件放行下游阶段，生产实现计划在详细架构批准后单独展开。

**Tech Stack:** Markdown、YAML、JSON、Python 3、PyYAML、Git、Codex `multi_agent_v1`。

## Global Constraints

- 上游基线：`docs/hi-super-dev/specs/2026-11-18-autotest-agent-workflow-design.md`，提交 `8183d08`。
- 契约版本固定为 `strategy_interface 1.1`、`solution_interface 1.1`、`design_interface 1.0`、`implementation_interface 1.0`、`verification_report 1.0`、`workflow_run 1.0`。
- 开发与测试子 agent 使用 `model: "ccs-api/deepseek-v4.1-flash"`，请求 `reasoning_effort: "max"`。
- 每次 spawn/send_input 前附用户指定提示词；该提示不作为模型或额度事实的证明。
- 开发 agent 只能写 `docs/architecture/`；测试 agent 只能写 `docs/testing/`；SE 写 `docs/reviews/` 和计划文件。
- 本阶段不创建或修改生产 Skill、自动化脚本、真实测试仓和已安装 `.agents/skills`。
- 不执行烧录、正式 CI、远端推送或 PR。
- 任何文档不得含未完成标记、匿名占位值或无来源的“已经验证”结论。

---

### Task 1: 开发 agent 详细架构与接口控制文档

**Files:**
- Create: `docs/architecture/detailed-design.md`
- Create: `docs/architecture/interface-control.md`
- Create: `docs/architecture/file-ownership.md`
- Create: `docs/architecture/development-test-plan.md`

**Interfaces:**
- Consumes: SE 设计规格第 4-20 章，现有三个 Skill 的实时 `SKILL.md` 与 references。
- Produces: 模块和文件职责、schema 清单、CLI 签名、适配器接口、错误模型、开发自测计划，供 SE 和测试 agent 使用。

- [ ] **Step 1: 读取上游和现有实现**

开发 agent 必须完整读取：

```text
docs/hi-super-dev/specs/2026-11-18-autotest-agent-workflow-design.md
C:/Users/Administrator/.agents/skills/autotest-strategy/SKILL.md
C:/Users/Administrator/.agents/skills/autotest-solution/SKILL.md
C:/Users/Administrator/.agents/skills/autotest-case/SKILL.md
三个 Skill 各自 references/handoff-contract.md
```

在 `detailed-design.md` 建立“保留 / 修改 / 新增”兼容性清单，逐项对应现有三个 Skill，不能重写为不兼容的新体系。

- [ ] **Step 2: 编写详细模块设计**

`detailed-design.md` 必须包含以下实际章节：

```text
1. 设计依据与兼容边界
2. 模块图与目录结构
3. 每文件职责和依赖方向
4. 数据模型与 JSON Schema 文件清单
5. solution 1.0 -> 1.1 归一化算法
6. XMind Zen/legacy 读写和语义比较算法
7. HTML 单文件投影、安全和交互
8. 路由决策表与适配器接口
9. 仓库探测 ready/skeleton/unsupported/unknown 判定
10. workflow_run 状态机、哈希和 resume 失效传播
11. CLI 参数、退出码、输入输出和异常
12. 日志脱敏、ZIP/路径/命令安全
13. 性能、资源上限和大用例集处理
14. 开发自测与集成验证
15. 与 SE 规格的逐条追踪矩阵
```

适配器接口必须使用统一签名：

```python
match(case: dict, repository: dict) -> dict
probe(repository: dict) -> dict
required_inputs(case: dict) -> list[dict]
implementation_rules() -> dict
verification_plan(case: dict) -> list[dict]
normalize_result(raw: dict) -> dict
```

- [ ] **Step 3: 编写接口控制文档**

`interface-control.md` 为每个 CLI 给出准确的参数、返回结构和退出码。至少覆盖：

```text
validate_handoff.py
normalize_solution.py
render_mindmap.py
read_mindmap.py
compare_case_semantics.py
probe_repository.py
route_cases.py
resume_workflow.py
verify_implementation.py
```

每个 CLI 条目使用以下结构，不能只写命令名称：

```yaml
command: "python scripts/route_cases.py --design <design.yaml> --probe <probe.json> --output <routes.json>"
inputs:
  design: "design_interface 1.0 文件路径"
  probe: "repository_probe 1.0 文件路径"
output: "route_decision 1.0 JSON"
exit_codes:
  0: "全部可路由或显式 capability_gap，结果已写出"
  2: "输入或 schema 错误"
  3: "缺少被测对象、操作或成功判据"
  4: "仓库证据不足，无法形成可信路由"
side_effects: "只写 --output 指定文件；不得修改测试仓"
```

- [ ] **Step 4: 编写文件所有权和开发自测计划**

`file-ownership.md` 把生产实现拆成互不重叠的文件组，明确开发 agent、测试 agent、SE 的写权限。`development-test-plan.md` 至少列出以下测试命令及预期：

```powershell
python -m pytest tests/contracts -q
python -m pytest tests/mindmap -q
python -m pytest tests/routing -q
python -m pytest tests/integration -q
git diff --check
```

每个测试组必须列出覆盖点、负向用例、预期证据和禁止出现的假通过条件。

- [ ] **Step 5: 文档自检并提交**

Run:

```powershell
$files = Get-ChildItem docs/architecture/*.md
foreach ($f in $files) {
  $text = Get-Content -Raw $f.FullName
  if ([regex]::IsMatch($text, '(?i)(\b[T]ODO\b|\b[T]BD\b)')) { throw "$($f.FullName) contains unfinished marker" }
  if (([regex]::Matches($text, '(?m)^```')).Count % 2) { throw "$($f.FullName) has unbalanced fences" }
}
git diff --check
```

Expected: 四个文件存在、无未完成标记、代码围栏成对、`git diff --check` 无错误。

Commit:

```bash
git add docs/architecture
git commit -m "docs: detail autotest workflow architecture"
```

### Task 2: SE 详细架构评审

**Files:**
- Create: `docs/reviews/2026-11-18-detailed-design-review.md`
- Create: `docs/reviews/detailed-design-status.json`

**Interfaces:**
- Consumes: Task 1 的四个架构文件及 Git diff。
- Produces: `approved` 或 `changes_requested` 的结构化门禁；只有 `approved` 能进入 Task 3。

- [ ] **Step 1: 建立规格覆盖检查**

评审文档逐条映射 SE 规格第 4-20 章，至少记录：

```yaml
review_item: "resume 失效传播"
spec_section: "5.3"
architecture_section: "详细设计第 10 章"
result: "pass"
evidence: "输入哈希变化使当前及下游失效，旧证据只读保留"
```

发现冲突时写成 `changes_requested`，每个问题包含严重度、文件、章节、原因和修改要求。

- [ ] **Step 2: 独立运行文档和 Git 检查**

Run:

```powershell
git diff --check 8183d08..HEAD
git status --short
```

Expected: 无空白错误；除评审文件外，Task 1 只修改 `docs/architecture/`。

- [ ] **Step 3: 写入评审结论**

通过时 `detailed-design-status.json` 使用：

```json
{
  "schema_version": "1.0",
  "review": "detailed_design",
  "status": "approved",
  "reviewer": "SE",
  "source_spec_commit": "8183d08",
  "open_blockers": []
}
```

不通过时状态为 `changes_requested`，`open_blockers` 列出具体 ID；开发修复后必须新增复审记录，不删除历史。

- [ ] **Step 4: 提交评审**

```bash
git add docs/reviews
git commit -m "review: assess detailed workflow architecture"
```

### Task 3: 测试 agent 接口用例与验收矩阵

**Files:**
- Create: `docs/testing/test-plan.md`
- Create: `docs/testing/interface-test-cases.yaml`
- Create: `docs/testing/acceptance-matrix.md`
- Create: `docs/testing/verification-strategy.md`

**Interfaces:**
- Consumes: 已批准的详细设计、接口控制文档和 `detailed-design-status.json`。
- Produces: 可供生产实现直接使用的测试输入、预期、命令和验收追踪。

- [ ] **Step 1: 校验上游门禁**

Run:

```powershell
$s = Get-Content -Raw docs/reviews/detailed-design-status.json | ConvertFrom-Json
if ($s.status -ne 'approved' -or $s.open_blockers.Count -ne 0) { throw 'Detailed design is not approved' }
```

Expected: 退出码 0；否则测试 agent 停止，不设计基于未批准接口的用例。

- [ ] **Step 2: 编写接口测试用例**

`interface-test-cases.yaml` 每条用例使用：

```yaml
- id: TEST-CONTRACT-001
  interface: "validate_handoff.py"
  requirement_refs: ["SE-6.4"]
  title: "缺少成功判据时拒绝进入代码生成"
  preconditions:
    - "design_interface 中目标用例的 success_criteria 为空"
  input:
    fixture: "tests/fixtures/contracts/invalid-missing-success.yaml"
  actions:
    - "执行 validate_handoff.py --kind design --input <fixture>"
  expected:
    exit_code: 3
    error_type: "input_blocker"
    output_contains: ["case_id", "success_criteria"]
  evidence:
    - "stdout/stderr 捕获"
    - "结构化错误 JSON"
  priority: P0
```

用例至少覆盖：

```text
四种核心契约与 workflow_run
solution 1.0 兼容和未知字段保留
现代/legacy XMind 语义往返
HTML 转义、移动/桌面交互和零外部请求
路由矩阵全部分支及 capability_gap
真实 pytest/GTest 仓库探测
JS/Native 一侧未执行时一致性未执行
resume 哈希失效和旧证据保留
ZIP 路径穿越、敏感日志、未授权外部动作
安装同步、Skill 发现和最终验收
```

- [ ] **Step 3: 编写测试计划和验收矩阵**

`test-plan.md` 明确测试环境、依赖、fixture、命令、产物和失败分类。`acceptance-matrix.md` 将 SE 第 16 章的 12 条最终验收标准逐条映射到一个或多个测试 ID，不允许只有文档检查而没有可观察证据。

`verification-strategy.md` 明确哪些测试必须真实执行，哪些只需静态检查，哪些因无设备只能标 `not_run`。

- [ ] **Step 4: 校验 YAML 和追溯**

Run:

```powershell
python -c "import yaml,pathlib; p=pathlib.Path('docs/testing/interface-test-cases.yaml'); d=yaml.safe_load(p.read_text(encoding='utf-8')); ids=[x['id'] for x in d]; assert len(ids)==len(set(ids)); assert all(x['actions'] and x['expected'] for x in d); print(len(ids),'test cases validated')"
```

Expected: 退出码 0，打印实际用例数；任何缺少 actions/expected 的用例都失败。

- [ ] **Step 5: 提交测试设计**

```bash
git add docs/testing
git commit -m "test: design workflow interface verification"
```

### Task 4: SE 测试设计评审与实现计划交接

**Files:**
- Create: `docs/reviews/2026-11-18-test-design-review.md`
- Create: `docs/reviews/test-design-status.json`
- Create: `docs/hi-super-dev/plans/2026-11-18-autotest-workflow-implementation.md`

**Interfaces:**
- Consumes: Task 3 测试设计和 Task 1 已批准架构。
- Produces: 测试设计门禁和按实际文件/接口展开的生产实现计划。

- [ ] **Step 1: 检查测试独立性和判据**

评审每个 P0 用例是否具备可观察预期、准确退出码/状态、失败分类和证据。重点拒绝：

```text
只检查文件存在而不检查内容
把 Agent 自报成功当作通过
把 Host 结果写成目标板结果
把 capability_gap 写成 ready
把 not_run 计入 passed
为追求覆盖而发明业务断言
```

- [ ] **Step 2: 检查验收覆盖**

SE 第 16 章 12 条验收必须全部映射。缺少映射时状态为 `changes_requested`，测试 agent 补充后复审。

- [ ] **Step 3: 写入测试评审状态**

通过时：

```json
{
  "schema_version": "1.0",
  "review": "test_design",
  "status": "approved",
  "reviewer": "SE",
  "detailed_design_review": "approved",
  "uncovered_acceptance_items": [],
  "open_blockers": []
}
```

- [ ] **Step 4: 编写生产实现计划**

实现计划必须根据开发 agent 的真实文件和 CLI 设计展开，每个生产任务包含精确文件、失败测试、最小实现、运行命令、预期输出和提交步骤。开发与测试写入集合不得重叠。

- [ ] **Step 5: 提交评审和实现计划**

```bash
git add docs/reviews docs/hi-super-dev/plans
git commit -m "review: approve test design and plan implementation"
```

## Plan Self-Review

- 规范覆盖：SE 第 19 章要求的开发详细设计和测试 agent 接口文档均有任务与门禁。
- 类型一致：契约版本、适配器函数签名、评审状态字段在任务间一致。
- 可执行性：每个任务给出实际文件、命令、预期和提交步骤。
- 阶段边界：生产实现不在架构和测试设计批准前开始，实现计划由真实详细设计驱动。
- 评审独立性：开发不评审自己，测试不改生产实现，SE 通过证据放行。
