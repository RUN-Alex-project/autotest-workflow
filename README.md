# Autotest Workflow

面向 Codex 的自动化测试工作流。设计阶段从需求生成测试策略、实施方案、可追溯用例、XMind 脑图和离线 HTML。实现阶段消费已有用例或脑图，按目标测试仓的实际证据选择框架并生成验证计划与结果记录。

## 总体架构

![Codex 自动化测试工作流总体架构](docs/architecture/diagram-design-20261120/workflow-architecture.png)

当前发布形态为一个 Codex 插件、一个统一 Skill，以及 `design` / `implement` 两个独立动作。图中展示固定版本发布与安装、插件内部的 references 和 scripts、YAML/Zen 用例交接、目标 pytest 仓及分级验证证据。板端、真实 CI 和 L3 仍标记为 `NOT_RUN`。

[高清 PNG（5760 × 4080）](docs/architecture/diagram-design-20261120/workflow-architecture.png) · [SVG 矢量图](docs/architecture/diagram-design-20261120/workflow-architecture.svg) · [离线 HTML 源文件](docs/architecture/diagram-design-20261120/workflow-architecture.html)

## 工作流程

![Codex 自动化测试工作流执行流程与验收决策](docs/architecture/diagram-design-20261120/workflow-flow.png)

流程图分别展开 `design` 的需求拆解、方案与用例生成、YAML/Zen 交接门禁，以及 `implement` 的交接检查、编辑前预检、最小补丁和独立验收。底部列出 L0-L3 证据层级及 `PASS`、`HOLD`、`NOT_RUN` 的判定边界。

[高清 PNG（5760 × 4080）](docs/architecture/diagram-design-20261120/workflow-flow.png) · [SVG 矢量图](docs/architecture/diagram-design-20261120/workflow-flow.svg) · [离线 HTML 源文件](docs/architecture/diagram-design-20261120/workflow-flow.html)

## 当前交付

- 23 个版本化契约 schema、YAML/JSON 校验和 `solution_interface 1.0 -> 1.1` 归一化。
- Zen/Legacy XMind 安全生成与回读、语义比较、离线 HTML 搜索/折叠/详情和深链接。
- 有界只读仓库探测、证据哈希失效检查、确定性单入口路由。
- 无状态 `PytestAdapter`：真实 fixture/节点复用、L0-L3 验证计划，以及 fail-closed 的结果证据链。
- `SR008_AR003 -> TC_GUI_043` 试点设计、路由、XMind/HTML 和 L2 单节点收集证据。
- 原始要求五类覆盖处置，以及基于独立需求 ID JSON 基线的实际用例关联检查。

GTest、通用 UITest、OpenHarmony UITest、JS/Native 双入口和统一编排/安装属于后续阶段，不能用本版本冒充已经交付。

## 快速开始

从仓库根目录运行 PowerShell。需要 Python 3.11 或更高版本。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt

# 校验试点设计（draft 必须显式允许）
.\.venv\Scripts\python.exe scripts\validate_handoff.py --kind design --input docs\testing\pilots\h264-baseline\design_interface.yaml --allow-draft

# 生成两种 XMind 和离线 HTML
.\.venv\Scripts\python.exe scripts\render_mindmap.py --input docs\testing\pilots\h264-baseline\design_interface.yaml --output-dir .venv\mindmap --formats zen,legacy,html --allow-draft
```

成功命令返回结构化 JSON，`status=ok`，退出码为 `0`。输入文件保持不变，生成物写入 `.venv`。

## 定向验证

```powershell
# C09 适配器契约：324 项
.\.venv\Scripts\python.exe -B -m pytest tests\adapters\test_c09_pytest_adapter.py -q -p no:cacheprovider

# C08 路由与证据边界：71 项
.\.venv\Scripts\python.exe -B -m pytest tests\routing\test_route_matrix.py tests\routing\test_registry_invalidation.py tests\routing\test_route_decision_boundaries.py -q -p no:cacheprovider

# 脑图：包含桌面和移动浏览器项时需要本机 Chromium 兼容浏览器
$env:AUTOTEST_BROWSER_EXECUTABLE = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
.\.venv\Scripts\python.exe -B -m pytest tests\mindmap -q -p no:cacheprovider
```

C08 正式集合还包括 `tests/routing/test_repository_probe.py::test_route_maps_probe_states_to_routed_gap_or_blocked`。

## 验收资料

- [阶段计划](docs/hi-super-dev/plans/2026-11-19-autotest-workflow-phased-plan.md)
- [C08 路由验收](docs/testing/2026-11-20-c08-routing-verification.md)
- [C09 适配器验收](docs/testing/2026-11-20-c09-pytest-adapter-verification.md)
- [试点索引](docs/testing/pilots/h264-baseline/README.md)

最终结果为 C09 324 项、C08 71 项和脑图 30 项通过；L2 在隔离环境收集到唯一 `TC_GUI_043` 节点。真实 L3 设备执行保持 `NOT_RUN`，合成证据不代表产品通过。
