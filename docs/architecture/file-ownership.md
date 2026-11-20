# Agent 自动化测试工作流文件所有权

| 项目 | 值 |
|---|---|
| 文档版本 | 1.0 |
| 日期 | 2026-11-18 |
| 状态 | Needs fixes 修复完成，待 SE 复审 |
| 目的 | 为开发 agent、测试 agent、SE 建立互不重叠的写入边界和交接证据 |

## 1. 所有权原则

1. 一个可提交文件在同一阶段只能有一个写入角色。
2. SE 拥有基线、评审、计划和集成提交；开发 agent 拥有生产实现；测试 agent 拥有测试实现和测试设计。
3. 读权限不等于写权限。任何角色可以只读评审其他角色的文件，但不得修复对方文件。
4. 开发实现不修改测试断言；测试实现不修改生产代码来换取通过。
5. 上游规格和真实测试仓默认只读。外部动作需要当次明确授权。
6. 冲突通过“停止、登记、请求所有者修改、SE 复审”解决，不允许双写后择一覆盖。
7. 所有权以路径前缀和完整文件名共同定义；通配符不得重叠。

## 2. 当前阶段所有权

当前阶段只允许以下五个文件被创建或修改：

| 文件 | 所有者 | 其他角色权限 |
|---|---|---|
| `docs/architecture/detailed-design.md` | 开发 agent | SE/测试 agent 只读 |
| `docs/architecture/interface-control.md` | 开发 agent | SE/测试 agent 只读 |
| `docs/architecture/file-ownership.md` | 开发 agent | SE/测试 agent 只读 |
| `docs/architecture/development-test-plan.md` | 开发 agent | SE/测试 agent 只读 |
| `.hi-super-dev/sdd/task-1-report.md` | 开发 agent | SE/测试 agent 只读；该文件被 `.hi-super-dev/sdd/.gitignore` 忽略 |

本阶段禁止修改：

- `autotest_workflow/**`
- `scripts/**`
- `schemas/**`
- `templates/**`
- `skills/**`
- `tests/**`
- `docs/testing/**`
- `docs/reviews/**`
- `docs/hi-super-dev/specs/**`
- `docs/hi-super-dev/plans/**`
- 真实测试仓，包括 `D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light`
- 已安装 Skill，包括 `C:\Users\Administrator\.agents\skills`

## 3. 角色写入矩阵

| 路径/对象 | 开发 agent | 测试 agent | SE | 说明 |
|---|---|---|---|---|
| `docs/hi-super-dev/specs/**` | 只读 | 只读 | 独占写 | 上游规格和批准基线 |
| `docs/hi-super-dev/plans/**` | 只读 | 只读 | 独占写 | SE 实施计划 |
| `docs/architecture/**` | 独占写 | 只读 | 只读 | 设计评审通过后冻结；返工由开发 agent 执行 |
| `docs/testing/**` | 只读 | 独占写 | 只读 | 测试计划、用例、验收矩阵 |
| `docs/reviews/**` | 只读 | 只读 | 独占写 | 评审记录和门禁 |
| `autotest_workflow/**` | 独占写 | 只读 | 只读 | 工作流生产代码 |
| `scripts/**` | 独占写 | 只读 | 只读 | CLI 入口 |
| `schemas/**` | 独占写 | 只读 | 只读 | JSON Schema |
| `templates/**` | 独占写 | 只读 | 只读 | 内嵌 HTML 静态模板 |
| `skills/**` | 独占写 | 只读 | 只读 | 仓库内 Skill 快照和修改 |
| `tests/**` | 只读 | 独占写 | 只读 | 契约、脑图、路由、集成测试和 fixture |
| `pytest.ini` | 只读 | 独占写 | 只读 | 测试收集和 marker 配置 |
| `requirements.txt` | 独占写 | 只读 | 只读 | 生产与测试运行依赖 |
| `README.md` | 独占写 | 只读 | 只读 | 使用、安装和限制说明 |
| `.hi-super-dev/sdd/task-*-report.md` | 对应任务 agent | 对应任务 agent | 只读 | task 报告，非产品文件 |
| 已安装 Skill 根目录 | 只读 | 只读 | 只读 | 只能由用户授权后通过安装命令显式写入 |
| 真实测试仓 | 只读 | 只读 | 只读 | 探针/试点验证不得写缓存、构建或日志 |
| run 输出目录之外的运行产物 | 生成者所在命令 | 生成者所在命令 | 只读 | 必须位于本次 run 的显式 output 目录 |

### 3.1 共享文件规则

`requirements.txt` 由开发 agent 维护，测试 agent 只能提出依赖需求，不直接新增测试依赖。`pytest.ini` 由测试 agent 维护，开发 agent 不得为实现方便改 marker、过滤条件或 `python_files`。若生产代码需要测试配置变化，开发 agent 提交变更请求，由测试 agent 修改并由 SE 审核。

`README.md` 不得由测试 agent 用来记录测试结果；测试证据写入 `docs/testing/**` 或 run 输出目录。

### 3.2 上游规格和计划

开发 agent 可以只读 SE 规格和计划，发现矛盾时写入 task 报告并返回 `NEEDS_CONTEXT` 或 `BLOCKED`，不得直接改上游。SE 修复上游时需要新增版本或批准记录，开发 agent 重新读取后才能实施。

## 4. 生产实现文件组

以下文件组均由开发 agent 独占，按详细设计第 3 章实施：

### 4.1 包与 CLI

| 文件组 | 所有者 | 说明 |
|---|---|---|
| `autotest_workflow/__init__.py` | 开发 | 包版本和常量导出 |
| `autotest_workflow/cli/*.py` | 开发 | 所有命令适配层 |
| `autotest_workflow/contracts/*.py` | 开发 | 契约、版本、错误、归一化和语义 |
| `autotest_workflow/io/*.py` | 开发 | 哈希、原子写、路径和脱敏适配 |
| `autotest_workflow/mindmap/*.py` | 开发 | 树、notes、Zen/legacy、HTML |
| `autotest_workflow/probe/*.py` | 开发 | 仓库探测和证据聚合 |
| `autotest_workflow/routing/*.py` | 开发 | 路由规则和引擎 |
| `autotest_workflow/adapters/*.py` | 开发 | 六方法适配器 |
| `autotest_workflow/security/*.py` | 开发 | 路径、归档、XML、HTML、命令和脱敏 |
| `autotest_workflow/workflow/*.py` | 开发 | 状态、迁移、失效和编排 |
| `autotest_workflow/verification/*.py` | 开发 | L0-L3、执行、归一化和证据 |
| `autotest_workflow/install/*.py` | 开发 | Skill inventory、同步、备份和安装验证 |
| `scripts/*.py` | 开发 | 薄 CLI wrapper 和安装检查 |

任何新增生产文件必须先在架构或实现计划中登记；未登记文件不得由开发 agent 擅自创建。

### 4.2 Schema 和模板

| 文件组 | 所有者 | 说明 |
|---|---|---|
| `schemas/*.schema.json` | 开发 | 所有版本化 JSON Schema 和公共定义 |
| `templates/mindmap/index.html` | 开发 | 单文件 HTML 源模板 |
| `templates/mindmap/styles.css` | 开发 | 内联样式源 |
| `templates/mindmap/app.js` | 开发 | 内联只读交互源 |

### 4.3 Skill 文件

| 文件组 | 所有者 | 说明 |
|---|---|---|
| `skills/autotest-workflow/**` | 开发 | 新总入口 Skill |
| `skills/autotest-case-design/**` | 开发 | 新手用例设计 Skill |
| `skills/autotest-strategy/**` | 开发 | 现有 Skill 的兼容修改 |
| `skills/autotest-solution/**` | 开发 | 现有 Skill 的兼容修改 |
| `skills/autotest-case/**` | 开发 | 现有 Skill 的兼容修改 |

开发 agent 不得直接修改 `C:\Users\Administrator\.agents\skills`。必须先改仓库内 `skills/`，经 SE 审核后由用户或明确授权的安装命令同步。

## 5. 测试实现文件组

以下文件组均由测试 agent 独占：

| 文件组 | 所有者 | 对应测试命令 |
|---|---|---|
| `tests/contracts/**` | 测试 | `python -m pytest tests/contracts -q` |
| `tests/mindmap/**` | 测试 | `python -m pytest tests/mindmap -q` |
| `tests/routing/**` | 测试 | `python -m pytest tests/routing -q` |
| `tests/integration/**` | 测试 | `python -m pytest tests/integration -q` |
| `tests/fixtures/contracts/**` | 测试 | 契约正反 fixture |
| `tests/fixtures/mindmap/**` | 测试 | Zen/legacy/ZIP/HTML fixture |
| `tests/fixtures/routing/**` | 测试 | 仓库探针、路由和能力状态 fixture |
| `tests/fixtures/integration/**` | 测试 | run、恢复、授权、安装 fixture |
| `pytest.ini` | 测试 | marker、testpaths、收集规则 |

测试 agent 可以创建 `conftest.py`、fixture、辅助 pytest 模块，但必须只位于上述 `tests/**` 前缀。测试辅助脚本不得放到 `scripts/`。

测试 agent 不得：

- 修改生产代码来让测试通过。
- 修改 schema 以放宽被测接口。
- 删除失败用例、增加无依据 skip 或把 `not_run` 计入 passed。
- 修改 fixture 的期望来迁就实现。
- 读取真实凭据或把明文设备信息写入 fixture。
- 在 `tests/` 外留下生成的 `.pytest_cache`、XML、截图或日志。

## 6. 文档和评审文件组

| 文件组 | 所有者 | 内容 |
|---|---|---|
| `docs/architecture/**` | 开发 | 详细设计、ICD、所有权和开发测试计划 |
| `docs/testing/test-plan.md` | 测试 | 测试环境、依赖、命令、失败分类 |
| `docs/testing/interface-test-cases.yaml` | 测试 | 可机器统计的接口用例 |
| `docs/testing/acceptance-matrix-<run_id>.json` | 测试 | `acceptance-matrix 1.0` 正式门禁 source，artifact_id=`ART-ACCEPTANCE-MATRIX` |
| `docs/testing/acceptance-matrix-<run_id>.md` | 测试 | JSON 的人类可读投影，不作为 formal gate 机器输入 |
| `docs/testing/verification-strategy.md` | 测试 | 真执行、静态检查和 `not_run` 边界 |
| `docs/reviews/2026-11-18-detailed-design-review.md` | SE | 架构评审 |
| `docs/reviews/detailed-design-status.json` | SE | 架构门禁 |
| `docs/reviews/2026-11-18-test-design-review.md` | SE | 测试设计评审 |
| `docs/reviews/test-design-status.json` | SE | 测试设计门禁 |
| `docs/reviews/se-review-evidence-<review_id>.json` | SE | `review-evidence 1.0` source，artifact_id=`ART-SE-REVIEW-EVIDENCE` |
| `docs/reviews/release-authorization-<run_id>.json` | SE | 独立 `authorization 1.0` source，artifact_id=`ART-RELEASE-AUTHORIZATION` |
| `docs/hi-super-dev/plans/2026-11-18-autotest-workflow-implementation.md` | SE | 根据真实架构拆分的实现计划 |

### 6.1 正式证据的 source 与 run archive 所有权

| 对象 | 写入者 | 规则 |
|---|---|---|
| `docs/testing/acceptance-matrix-<run_id>.json` | 测试 agent | `run_id` source；不得被另一个 run 复用 |
| `docs/testing/acceptance-matrix-<run_id>.md` | 测试 agent | 仅供人读，不能作为 formal gate 输入 |
| run-relative `evidence/acceptance-matrix.json` | `record-stage` | 开发 agent 的实现原子复制；SE/测试 agent 不直接写 run |
| run-relative `evidence/manual/<case_id>.json` | 测试 agent | 人工验收证据；`evidence_path`/`sha256` 必须匹配，`record-stage` 登记为 `type=manual_acceptance_evidence`，不能当作自动化 result |
| `docs/reviews/se-review-evidence-<review_id>.json` | SE | `review_id` 全局唯一 source；previous-review 链可追溯 |
| run-relative `evidence/reviews/<review_id>.json` | `record-stage` | 开发 agent 的实现原子复制；gate 只读此版本 |
| `docs/reviews/release-authorization-<run_id>.json` | SE | 独立发布授权 source |
| run-relative `evidence/reviews/release-authorization.json` | `record-stage` | 开发 agent 的实现原子复制；发布 gate 只读此版本 |

source 文件是可审计原件，run archive 是该 run 的冻结消费副本。复制时必须同时登记 source 与 run 的 SHA-256；任一 hash、路径或 run_id/review_id 不一致即阻断。不同 run 不得通过同名 source 或同名 run archive 互相覆盖。

`manual_acceptance_items[].evidence_path` 固定指向 run-relative `evidence/manual/` 下的实际文件，由测试 agent 产生；其 `sha256` 必须由 gate 重新计算，SE review 只评审证据和结论，不把人工结果转写为自动化 verification result。

测试 agent 读取架构前必须确认 `detailed-design-status.json` 为 `approved` 且 `open_blockers=[]`。开发 agent 读取测试设计前必须确认 `test-design-status.json` 为 `approved` 且没有未覆盖验收项。

## 7. 文件级交接协议

### 7.1 开发到 SE

开发 agent 提交时必须提供：

1. 允许路径内的实际文件清单。
2. `git diff --name-only` 和 `git diff --check` 输出。
3. 文档自检或生产自测命令、退出码和关键输出。
4. 提交 SHA、主题和基准提交。
5. 未决问题、假设和未执行项。

SE 独立读取提交和文件，不依赖开发 agent 的自述。发现越界文件或失败自测时，状态必须为 `changes_requested`。

### 7.2 SE 到测试

SE 只读锁定：

- 详细设计提交 SHA。
- 架构评审状态。
- 接口控制文档 SHA-256。
- 测试 agent 允许写入集合。

测试 agent 再次运行门禁检查，不能基于未批准或已变化的架构生成用例。

### 7.3 测试到开发

测试 agent 提交后，开发 agent 只读获得：

- 失败测试和 fixture。
- 每个接口的退出码、错误类型、输出 schema 和副作用预期。
- 阻断器与未覆盖验收项。

开发 agent 修生产代码，不改测试断言。若测试设计本身错误，停止并由测试 agent 修改，重新评审。

### 7.4 集成

SE 是集成提交的唯一发起者，但不是文件内容的所有者。SE 可以按已评审 SHA 合并、staging 和创建提交；不得手工修改另一角色文件来“收尾”。发生冲突时恢复所有者提交并重新验证。

## 8. 写入边界检测

每个角色结束前运行：

```powershell
git diff --cached --check
git diff --check
$changed = @(
  git diff --name-only --cached
  git diff --name-only HEAD
  git ls-files --others --exclude-standard
) | Where-Object { $_ } | Sort-Object -Unique
```

建议的路径检查：

```powershell
$allowed = @(
  'docs/architecture/'
)
$bad = $changed | Where-Object { $p=$_; -not ($allowed | Where-Object { $p.StartsWith($_) }) }
if ($bad) { throw "Out-of-scope file(s): $($bad -join ', ')" }
```

该组合必须同时覆盖：

- 已暂存文件。
- 已跟踪的未暂存文件。
- 未跟踪且未被 ignore 的文件。
- `git diff --cached --check` 和普通 `git diff --check` 的空白错误。

被 `.gitignore` 明确忽略的 `task-1-report.md` 不进入 `$changed`，必须用固定绝对/项目相对路径单独验证其存在、允许范围和内容。

对测试 agent，将 `$allowed` 替换为 `docs/testing/`、`tests/` 和 `pytest.ini`。对 SE，允许 `docs/reviews/`、`docs/hi-super-dev/plans/` 及明确分配的集成文件。

该脚本是边界辅助检查，不能替代 `git diff` 人工审阅。

## 9. 真实仓库和输出目录

所有命令显式接收 repository 和 output 路径：

- 探针只读真实仓库。
- 编译/collect 使用 out-of-tree 目录，设置 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPYCACHEPREFIX=<run-dir>/pycache`、`PYTEST_ADDOPTS=-p no:cacheprovider` 或项目等价设置。
- 显式 `py_compile` 必须传 `cfile=<run-dir>/pyc/<name>.pyc`；只设置环境变量不足以约束显式 cfile。
- 设备日志、截图、XML 和 stdout/stderr 写入 run 输出目录。
- 输出目录必须不位于真实测试仓内，除非该次任务明确授权。
- 不修改用户已存在未提交内容；dirty 工作区只影响风险和可复现性。

## 10. 冲突与返工

### 10.1 同一文件冲突

如果两个角色都需要修改同一文件：

1. 立即停止该文件的写入。
2. 在 task 报告或评审中记录文件、变更意图、来源提交和冲突证据。
3. 由当前文件所有者实施一次变更。
4. SE 重新锁定新 SHA，另一角色重新验证。
5. 禁止通过 rebase、reset、checkout 或手工合并不留痕地解决。

### 10.2 生产与测试冲突

- 生产实现不满足已批准接口：开发修复，测试复测。
- 测试期望不符合契约：测试修复，SE 重新评审。
- 真实仓库能力不足：路由为 `capability_gap`/`unknown`，不能通过改测试把缺口当通过。
- 真实产品行为失败：保留 `product_failed`，不修改判据来求绿。

### 10.3 返工提交

返工只能修改原所有者路径。SE 的评审记录追加，不删除旧评审；测试与开发的旧证据保留并标注 superseded。

## 11. 提交和忽略文件

- `docs/architecture/**` 由开发 agent 在 detached HEAD 提交，提交信息由任务简报指定。
- `.hi-super-dev/sdd/task-1-report.md` 被 `.gitignore` 忽略，用于交付自述，不进入产品提交。
- 测试 agent 的提交只包含 `docs/testing/**`、`tests/**`、`pytest.ini`。
- SE 的提交只包含 `docs/reviews/**`、`docs/hi-super-dev/plans/**` 和明确批准的集成文件。
- 不允许把 `.pytest_cache`、`__pycache__`、运行日志、临时 ZIP、设备输出或备份文件提交。

## 12. 所有权自检

- 每个拟创建/修改文件都能映射到唯一角色。
- 当前 Task 1 的五个允许文件与用户指令一致。
- 生产实现、schema、模板和 Skill 只属于开发 agent。
- 契约/脑图/路由/集成测试和 fixture 只属于测试 agent。
- 评审状态和最终实现计划只属于 SE。
- 上游规格、真实测试仓和已安装 Skill 的写权限未被误授予。
- 交接协议包含真实 SHA、命令输出和失败保留，不依赖自述通过。
