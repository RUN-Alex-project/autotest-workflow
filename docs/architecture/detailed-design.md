# Agent 自动化测试工作流详细设计

| 项目 | 值 |
|---|---|
| 文档版本 | 1.0 |
| 日期 | 2026-11-18 |
| 状态 | Needs fixes 修复完成，待 SE 复审 |
| 上游 | `docs/hi-super-dev/specs/2026-11-18-autotest-agent-workflow-design.md` V1.0 |
| 主契约基线 | `strategy_interface 1.1`、`solution_interface 1.1`（兼容读取 1.0）、`design_interface 1.0`、`implementation_interface 1.0`、`verification_report 1.0`、`workflow_run 1.0` |
| 公开辅助契约 | `workflow_event 1.0`、`acceptance-matrix 1.0`、`review-evidence 1.0`（SE 已批准；不扩张六个主契约） |

## 1. 设计依据与兼容边界

### 1.1 设计依据

本设计完整消费 SE 规格第 4-20 章，并把其转换为可实施模块、文件边界、版本化数据契约、命令接口、异常模型、算法和验证计划。发生冲突时采用以下优先级：

1. 用户本轮明确指令。
2. SE 规格中的目标、支持范围、契约版本和验收结论。
3. 当前真实仓库、运行时、工具链和设备证据。
4. 现有三个 Skill 的已发布契约。
5. 本文给出的工程默认值。

本文与 SE 规格的逐条追踪见第 15 章。任何改变契约主版本、路由枚举、验证 verdict 或最终验收范围的决定，都必须记录原值、新值、原因、影响和 SE 评审结论。

### 1.2 固定设计值

| 项目 | 固定值 |
|---|---|
| 设计链 | `autotest-strategy -> autotest-solution -> autotest-case-design -> design_interface 1.0` |
| 实现链 | `design_interface 1.0 -> repository_probe 1.0 -> route_decision 1.0 -> adapter -> implementation_interface 1.0 -> verification_report 1.0` |
| 用例机器事实源 | `test_cases.yaml` |
| 下游用例快照 | `design_interface.test_cases`，必须带 `test_cases.yaml` 源路径和 SHA-256 |
| 旧方案兼容 | 读入 `solution_interface 1.0`，在内存中确定性归一化为 1.1，不删除未知字段 |
| 路由事实 | 仓库证据优先；`framework_hint`、旧 `automation_route` 只作为建议 |
| 能力状态 | `ready`、`skeleton`、`unsupported`、`unknown` |
| 验证级别 | `L0`、`L1`、`L2`、`L3` |
| verdict | `passed`、`product_failed`、`test_failed`、`infrastructure_failed`、`blocked`、`not_run` |
| 草稿试点 | 默认拒绝 draft；显式 `--allow-draft` 后必须贯穿 run/route/report 的 `validation_mode=draft`，且 `acceptance_eligible=false`、`release_gate_eligible=false` |
| 外部动作默认值 | 不烧录、不触发正式 CI、不推送、不创建 PR、不修改测试仓 |

### 1.3 与现有 Skill 的兼容清单

| Skill / 当前版本 | 保留 | 修改 | 新增 |
|---|---|---|---|
| `autotest-strategy` 2.0.0，`strategy_interface 1.1` | Skill 身份、9 章正文、输入盘点、正式/草稿规则、现有字段语义 | 只把交接契约中的“消费方忽略未知字段”细化为“保留并透传”；不改变 1.1 字段和版本 | 在入口文档声明可被 `autotest-workflow` 调用，并引用统一 schema 文件 |
| `autotest-solution` 2.0.0，当前输出 1.0 | 14 章 + 附录 A、正式/草稿规则、现有 1.0 字段、嵌入式护栏 | 默认输出升级为 `solution_interface 1.1`；扩展 `framework_routes` 和 `case_candidates.routing`；写入时保留旧字段和未知扩展字段 | 新增路由提示、能力状态、探针要求与归一化说明 |
| `autotest-case` 3.0.0，当前消费 `case_candidates` | pytest/GTest 范围、实时仓库漂移检查、最小输入、黄金样本、L1-L3、既有模板 | 增加消费 `design_interface 1.0` 和 `route_decision 1.0`；增加 L0；实际路由必须由仓库证据确认 | 统一六方法适配器接口、结果归一化和 `implementation_interface 1.0` 输出 |
| `autotest-workflow` | 无既有 Skill | 无 | 新增总入口、模式编排、状态、哈希、门禁、恢复和错误传播 |
| `autotest-case-design` | 无既有 Skill | 无 | 新增需求到手工用例、覆盖矩阵、YAML、现代/legacy XMind、HTML 和语义回读 |

兼容规则如下：

- 任何下游不得静默改写需求 ID、优先级、门禁或环境约束。
- 1.0 文档中的已知字段必须保留；未知字段必须原值透传。读取 1.0 后新增的归一化字段不得覆盖同名的有效扩展字段。
- 新增可选字段保持次版本兼容；消费方只拒绝不支持的主版本或无法解释的字段类型变化。
- 现有 Skill 的正文结构不重构，只增加工作流调用边界和契约文件引用。
- `autotest-case` 的 pytest/GTest 专业规则继续留在原 Skill，总工作流不复制这些规则。
- 现有 `strategy_interface` 和 `solution_interface` 文件继续使用原顶层 envelope key；1.1 solution 仍在 `solution_interface:` 下写入，不改为无包装的新格式。
- `design_interface`、`implementation_interface`、`verification_report`、`workflow_run` 等新契约按 SE 规格直接以 `schema_version` 为根字段。

### 1.4 非目标

- 不实现 Appium、Hypium、xDevice、OpenHarmony 运行时、设备平台或 Jenkins。
- 不将 `skeleton`、README、空目录或框架名称当作可执行能力。
- 不将 Host 结果、模拟器结果或 `not_run` 写成目标板通过。
- 不自动执行烧录、正式 CI、设备租约变更或破坏性异常测试。
- 不在本阶段创建生产 Skill、Python 实现或测试代码。

## 2. 模块图与目录结构

### 2.1 模块图

```text
Agent / SE
    |
    v
scripts/autotest_workflow.py
    |
    +--> workflow.orchestrator --> workflow.state / transitions / invalidation
    |          |
    |          +--> contracts.loader + validation + versions
    |          +--> repository probe
    |          +--> routing.engine
    |          +--> adapters
    |          +--> verification
    |
    +--> case-design Skill
    |          |
    |          +--> test_cases.yaml
    |          +--> mindmap renderer / reader / semantic comparer
    |          +--> single-file HTML projector
    |
    +--> stable CLI wrappers --> structured CLI result + atomic artifacts
```

数据流是单向的：Skill 生成文档与 YAML；确定性 Python 模块负责校验、投影、探测、路由、状态、恢复和结果归一化。适配器只提供框架领域规则，不负责运行整个工作流。

### 2.2 目标目录

```text
autotest-agent-workflow/
├── autotest_workflow/
│   ├── __init__.py
│   ├── cli/
│   ├── contracts/
│   ├── io/
│   ├── mindmap/
│   ├── probe/
│   ├── routing/
│   ├── adapters/
│   ├── install/
│   ├── security/
│   ├── workflow/
│   └── verification/
├── scripts/
├── schemas/
├── templates/
│   └── mindmap/
├── skills/
│   ├── autotest-workflow/
│   ├── autotest-strategy/
│   ├── autotest-solution/
│   ├── autotest-case-design/
│   └── autotest-case/
├── tests/
│   ├── contracts/
│   ├── mindmap/
│   ├── routing/
│   ├── integration/
│   └── fixtures/
├── docs/
├── requirements.txt
├── pytest.ini
└── README.md
```

## 3. 每文件职责和依赖方向

### 3.1 Python 包文件

| 文件 | 单一职责 | 允许依赖 |
|---|---|---|
| `autotest_workflow/__init__.py` | 工具版本、Schema 版本和公开常量 | 标准库 |
| `autotest_workflow/cli/common.py` | 参数错误、JSON stdout、退出码、异常到 `cli-result` 的映射 | `contracts.errors`、`security.redaction` |
| `autotest_workflow/cli/workflow.py` | `design`、`implement`、`resume` 总入口编排 | `workflow.orchestrator`、`cli.common` |
| `autotest_workflow/cli/validate_handoff.py` | 契约校验命令适配 | `contracts`、`cli.common` |
| `autotest_workflow/cli/normalize_solution.py` | solution 1.0/1.1 归一化命令适配 | `contracts.solution_normalize` |
| `autotest_workflow/cli/render_mindmap.py` | 脑图与 HTML 投影命令适配 | `mindmap`、`contracts` |
| `autotest_workflow/cli/read_mindmap.py` | XMind 回读命令适配 | `mindmap`、`contracts` |
| `autotest_workflow/cli/compare_case_semantics.py` | 语义比较命令适配 | `contracts.semantics`、`mindmap` |
| `autotest_workflow/cli/probe_repository.py` | 仓库探测命令适配 | `probe` |
| `autotest_workflow/cli/route_cases.py` | 路由命令适配 | `routing` |
| `autotest_workflow/cli/resume_workflow.py` | run 重算和恢复计划命令适配 | `workflow.invalidation` |
| `autotest_workflow/cli/verify_implementation.py` | 分级验证命令适配 | `verification` |
| `autotest_workflow/cli/install_skills.py` | Skill 安装命令适配 | `install.sync`、`cli.common` |
| `autotest_workflow/cli/verify_installed_skills.py` | 已安装 Skill 检查命令适配 | `install.verify`、`cli.common` |
| `autotest_workflow/contracts/constants.py` | 固定枚举、版本、状态和退出码 | 无业务模块 |
| `autotest_workflow/contracts/errors.py` | `error_record 1.0`、异常类型、稳定 `error_id` | `constants`、`io.hashes` |
| `autotest_workflow/contracts/loader.py` | 安全 YAML/JSON 读取、重复键/别名限制 | `security.paths`、第三方解析器 |
| `autotest_workflow/contracts/validation.py` | JSON Schema Draft 2020-12 校验和业务校验 | `loader`、`constants` |
| `autotest_workflow/contracts/versions.py` | 版本解析、主次版本兼容策略 | `constants` |
| `autotest_workflow/contracts/solution_normalize.py` | solution 1.0 到 1.1 的纯函数归一化 | `versions`、`errors` |
| `autotest_workflow/contracts/semantics.py` | 用例语义规范化与结构化 diff | `loader`、`errors` |
| `autotest_workflow/contracts/validation_context.py` | 统一提取/校验 draft context、源哈希和全命令 `--allow-draft` 门禁 | `contracts`、`errors` |
| `autotest_workflow/io/atomic.py` | 同目录临时文件、fsync、原子替换 | `security.paths` |
| `autotest_workflow/io/hashes.py` | 文件哈希、规范化语义哈希、组合依赖哈希 | 标准库 |
| `autotest_workflow/io/paths.py` | UTF-8/换行、相对路径和输出目录处理 | `security.paths` |
| `autotest_workflow/io/redaction.py` | 日志和结构化字段的脱敏适配 | `security.redaction` |
| `autotest_workflow/mindmap/group_model.py` | 用例到模块/层/对象/维度树的分组与稳定排序 | `contracts.semantics` |
| `autotest_workflow/mindmap/notes.py` | 叶节点人类可读文本和机器元数据编解码 | `contracts.semantics` |
| `autotest_workflow/mindmap/xmind_zen.py` | 现代 XMind ZIP/JSON 读写 | `security.archives`、`notes` |
| `autotest_workflow/mindmap/xmind_legacy.py` | legacy XMind ZIP/XML 读写 | `security.archives`、`security.xml_safe`、`notes` |
| `autotest_workflow/mindmap/html_projection.py` | 单文件 HTML 数据、模板和交互资源嵌入 | `security.html_safe`、`notes` |
| `autotest_workflow/probe/repository.py` | Git、文件树、配置、样本和 runner 证据采集 | `security.paths`、`adapters.base` |
| `autotest_workflow/probe/evidence.py` | 证据摘要、哈希、脱敏和状态聚合 | `io.hashes`、`security.redaction` |
| `autotest_workflow/routing/engine.py` | 用例校验、适配器匹配、消歧和决策输出 | `routing.rules`、`adapters` |
| `autotest_workflow/routing/rules.py` | 固定矩阵、优先级和 reason code | `contracts.constants` |
| `autotest_workflow/adapters/base.py` | 六方法 Protocol、输入校验和结果 schema | `contracts` |
| `autotest_workflow/adapters/registry.py` | adapter registry version、adapter ID/version 映射和 probe/route 一致性校验 | `contracts.constants`、`adapters.base` |
| `autotest_workflow/adapters/pytest_adapter.py` | pytest/串口/SSH/项目 fixture 路由证据 | `adapters.base`、`security.commands` |
| `autotest_workflow/adapters/gtest_adapter.py` | Host 或设备 GTest、CMake、工具链和 driver | `adapters.base`、`security.commands` |
| `autotest_workflow/adapters/uitest_adapter.py` | 通用 UI runner 路由或能力缺口 | `adapters.base` |
| `autotest_workflow/adapters/hypium_ui_adapter.py` | OpenHarmony 标准系统 Hypium/UiDriver/hdc UI 路由或缺口 | `adapters.base` |
| `autotest_workflow/adapters/node_js_adapter.py` | 纯 JS Wrapper Host；Node test/Jest 证据与 module stub/fake 路由 | `adapters.base`、`security.commands` |
| `autotest_workflow/adapters/js_binding_host_adapter.py` | JSI/NAPI Binding Host；专用宿主与 fake 依赖路由 | `adapters.base`、`security.commands` |
| `autotest_workflow/adapters/jsunit_lite_adapter.py` | JS 北向接口、外部完成门和 xDevice 证据 | `adapters.base` |
| `autotest_workflow/adapters/cpptestlite_adapter.py` | Native 北向接口、CppTestLite/xDevice 证据 | `adapters.base` |
| `autotest_workflow/adapters/arkts_adapter.py` | OpenHarmony 标准系统 ArkTS API；Hypium/arkxtest/xDevice 路由或缺口 | `adapters.base` |
| `autotest_workflow/adapters/cross_contract_adapter.py` | JS/Native 共享向量和双侧完成比较 | `adapters.base`、`verification` |
| `autotest_workflow/security/paths.py` | 根目录约束、路径穿越、符号链接和绝对/相对路径规则 | 标准库 |
| `autotest_workflow/security/redaction.py` | 字段名与高置信模式脱敏 | 标准库 |
| `autotest_workflow/security/archives.py` | ZIP 条数、大小、压缩比、重名和路径安全 | `security.paths` |
| `autotest_workflow/security/commands.py` | argv 执行、禁止 shell、超时、输出上限和环境白名单 | `security.redaction` |
| `autotest_workflow/security/xml_safe.py` | 禁止 DTD/实体的受限 XML 解析 | `security.archives` |
| `autotest_workflow/security/html_safe.py` | JSON 嵌入、HTML/CSS/JS 字符串转义和外部资源检查 | 标准库 |
| `autotest_workflow/workflow/state.py` | run 加载、状态读取、总体状态汇总 | `contracts`、`io.atomic` |
| `autotest_workflow/workflow/transitions.py` | 阶段状态合法迁移和门禁条件 | `contracts.constants` |
| `autotest_workflow/workflow/events.py` | `workflow_event 1.0` 校验、transition/artifact/review 原子追加和 summary 更新 | `workflow.state`、`contracts` |
| `autotest_workflow/workflow/invalidation.py` | 输入重算、最早失效阶段和下游传播 | `io.hashes`、`workflow.transitions` |
| `autotest_workflow/workflow/orchestrator.py` | 三种模式、阶段命令、评审门禁和产物登记 | 各业务模块的公开接口 |
| `autotest_workflow/verification/levels.py` | L0-L3 提升规则与 requested/allowed 判定 | `contracts.constants` |
| `autotest_workflow/verification/executor.py` | 受控命令执行、超时、证据捕获 | `security.commands` |
| `autotest_workflow/verification/normalize.py` | 原始结果到 verdict/failure_class 的归一化 | `contracts` |
| `autotest_workflow/verification/evidence.py` | stdout/stderr/XML/截图/设备指纹归档 | `io.atomic`、`security.redaction` |
| `autotest_workflow/install/inventory.py` | Skill frontmatter、版本、handoff contract 和文件哈希盘点 | `contracts.loader`、`io.hashes` |
| `autotest_workflow/install/sync.py` | dry-run、冲突检测、备份和显式 apply | `security.paths`、`io.atomic` |
| `autotest_workflow/install/verify.py` | 安装发现、版本/哈希一致性检查 | `install.inventory`、`contracts` |

### 3.2 脚本入口

| 文件 | 职责 |
|---|---|
| `scripts/autotest_workflow.py` | 统一 `design`、`implement`、`resume` 入口；调用 `cli.workflow` |
| `scripts/validate_handoff.py` | 校验任一核心契约；参数和退出码见 ICD |
| `scripts/normalize_solution.py` | 归一化 solution 1.0/1.1 |
| `scripts/render_mindmap.py` | 从 design interface 生成现代/legacy XMind 和 HTML |
| `scripts/read_mindmap.py` | 回读 XMind 为 `case_semantic_set 1.0` |
| `scripts/compare_case_semantics.py` | 比较 YAML/回读结果并输出漂移 |
| `scripts/probe_repository.py` | 只读生成 `repository_probe 1.0` |
| `scripts/route_cases.py` | 生成 `route_decision 1.0` |
| `scripts/resume_workflow.py` | 重算哈希并生成恢复计划 |
| `scripts/verify_implementation.py` | 生成 `verification_report 1.0` |
| `scripts/install_skills.py` | 默认预览、显式 `--apply` 时同步 Skill 快照 |
| `scripts/verify_installed_skills.py` | 只读检查已安装 Skill 的发现、版本和契约文件 |

所有脚本只做参数解析、调用包内实现和输出 `cli-result 1.0`；不得复制业务逻辑。

### 3.3 依赖方向

- `cli -> domain package -> contracts/io/security`。
- `routing.engine -> adapters.base -> contracts`。
- `routing.engine -> adapters.registry`；probe 和 route 都读取同一 registry snapshot，禁止各自维护版本常量。
- `probe.repository -> adapters`，但适配器只返回证据，不写文件。
- `cli.install_skills -> install.sync -> install.inventory`；`cli.verify_installed_skills -> install.verify -> install.inventory`。
- `workflow.orchestrator` 可调用各 domain package；任何包都不得反向导入 `cli` 或 `workflow`。
- 适配器之间不得导入彼此，不得共享可变全局对象、缓存或执行结果。
- `contracts`、`io`、`security` 不得导入 `adapters`、`routing` 或 `workflow`。
- `skills/` 是 Agent 说明与模板，不被 Python 运行时作为业务代码导入。

## 4. 数据模型与 JSON Schema 文件清单

### 4.1 Schema 清单

所有正式 Schema 使用 JSON Schema Draft 2020-12、UTF-8、`$id` 和本地 `$ref`。YAML 和 JSON 都解析为等价映射后校验。

| Schema 文件 | 根对象 | 上游依据 | 分类 | 兼容承诺 | 生产者 → 主要消费者 |
|---|---|---|---|---|---|
| `schemas/common-1.0.schema.json` | 公共 `$defs` | SE 6.1/6.4/6.5/6.6 | 内部模型 | 不单独发布；重构不得改变引用它的公开字段语义 | 架构基线 → 全部 Schema |
| `schemas/strategy-interface-1.1.schema.json` | 顶层 `strategy_interface` envelope | SE 6.1；现有 strategy Skill | 公开主契约 | 同主版本只做可选字段扩展；未知字段保留；主版本破坏需迁移 | `autotest-strategy` → `autotest-solution` |
| `schemas/solution-interface-1.0.schema.json` | 顶层 `solution_interface` envelope | 现有 solution Skill | 公开主契约 | 冻结只读兼容；不得删除已知字段 | 既有方案产物 → `normalize_solution.py` |
| `schemas/solution-interface-1.1.schema.json` | 顶层 `solution_interface` envelope | SE 6.3 | 公开主契约 | 1.x 向后兼容；写回保留未知字段；破坏性变化升主版本 | 归一化器/新版方案 Skill → `autotest-case-design` |
| `schemas/design-interface-1.0.schema.json` | `design_interface 1.0` | SE 6.4/7.2 | 公开主契约 | 跨 Skill 冻结；1.x 只增可选字段；`test_cases.yaml` 为事实源快照 | `autotest-case-design` → 脑图、路由、实现 |
| `schemas/implementation-interface-1.0.schema.json` | `implementation_interface 1.0` | SE 6.5 | 公开主契约 | 跨阶段冻结；结果索引字段不可静默改名 | `autotest-case`/实现阶段 → 验证和评审 |
| `schemas/verification-report-1.0.schema.json` | `verification_report 1.0` | SE 6.6/10 | 公开主契约 | verdict/failure_class 枚举只可加法扩展；历史报告保持可读 | `verify_implementation.py` → 测试评审、SE |
| `schemas/workflow-run-1.0.schema.json` | `workflow_run 1.0` | SE 5/6.2 | 公开主契约 | 状态、哈希和 resume 事实冻结；旧 run 必须可恢复 | 总入口/恢复器 → 总入口、评审 |
| `schemas/workflow-event-1.0.schema.json` | `workflow_event 1.0` | SE 5.1/5.2；SE 本轮批准为导出状态推进契约 | 公开辅助 | 只允许原子追加 transition/review/artifact；1.x 加法兼容 | `autotest_workflow.py record-stage` → workflow |
| `schemas/workflow-intake-1.0.schema.json` | `workflow_intake 1.0` | SE 3/19；统一入口 | 公开辅助 | 输入字段加法兼容；未识别主版本阻断 | Agent/用户 → `design`/`implement` |
| `schemas/repository-probe-1.0.schema.json` | `repository_probe 1.0` | SE 8/9 | 公开辅助 | 路由输入冻结；证据字段只做可选扩展 | `probe_repository.py` → `route_cases.py` |
| `schemas/route-decision-1.0.schema.json` | `route_decision 1.0` | SE 8/9 | 公开辅助 | 单侧/双侧 route discriminator 和状态冻结 | `route_cases.py` → 实现、评审 |
| `schemas/adapter-result-1.0.schema.json` | `adapter_result 1.0` | SE 8.3 | 公开辅助 | 适配器边界冻结；结果字段加法兼容 | 适配器 → 路由、验证 |
| `schemas/contract-vector-1.0.schema.json` | `contract_vector 1.0` | SE 8.4 | 公开辅助 | shared-vector 语义和 normalizer 版本必须显式 | 用例/测试设计 → JS/Native 比较 |
| `schemas/case-semantic-set-1.0.schema.json` | `case_semantic_set 1.0` | SE 7.4 | 公开辅助 | 回读和 diff 输入冻结；1.x 只增可选字段 | XMind 回读/语义规范化 → compare |
| `schemas/mindmap-render-manifest-1.0.schema.json` | `mindmap_render_manifest 1.0` | SE 7.4/10.3 | 内部模型 | 工具中间模型；随 renderer 版本演进但必须可追踪 | `render_mindmap.py` → 评审、恢复 |
| `schemas/semantic-diff-1.0.schema.json` | `semantic_diff 1.0` | SE 7.4 | 公开辅助 | 漂移定位结构冻结；值展示字段可加法扩展 | compare → 评审、实现门禁 |
| `schemas/resume-plan-1.0.schema.json` | `resume_plan 1.0` | SE 5.3 | 公开辅助 | resume 决策可审计；新增可选原因码保持兼容 | `resume_workflow.py` → 总入口 |
| `schemas/repair-manifest-1.0.schema.json` | `repair_manifest 1.0` | SE 5.3/11 | 公开辅助 | error-id 绑定、retry_count 和 max_retries 冻结 | 修复责任方 → resume |
| `schemas/cli-result-1.0.schema.json` | `cli_result 1.0` | SE 19；接口可测试性要求 | 公开辅助 | 所有非 help 调用的机器 stdout 冻结 | 全部 CLI → Agent、测试、SE |
| `schemas/authorization-1.0.schema.json` | `authorization 1.0` | SE 13 | 公开辅助 | action/target/期限/scope 必须精确匹配；不保存秘密 | 用户/SE → 外部命令 |
| `schemas/acceptance-matrix-1.0.schema.json` | `acceptance-matrix 1.0` | SE 6.6/10 + 本轮正式门禁决定 | 公开辅助 | run/hash/case_scopes/automated、manual、exclusion/open blocker 冻结；1.x 加法兼容 | Test Agent → formal acceptance gate |
| `schemas/review-evidence-1.0.schema.json` | `review-evidence 1.0` | 本轮正式门禁决定 | 公开辅助 | reviewer 身份、reviewed artifact 当前 hash 和 decision 冻结 | SE → formal acceptance gate |

分类规则：

- 表中固定 23 个版本化 schema：六类主契约占 7 个物理版本文件（solution 同时保留 1.0 兼容文件），14 个公开辅助契约，2 个内部模型。
- “公开主契约”是 SE 6.1 的六个版本链契约；删除字段、改类型、改枚举或改状态语义必须升级主版本。
- “公开辅助”是跨 CLI 或 Test Agent 可锁定契约；`workflow_event 1.0` 已由本轮 SE 明确批准为公开辅助，不改变六主契约基线。
- “内部模型”只用于实现中间数据；可随实现版本调整，但仍必须文件哈希、schema_version 和测试可追踪。

### 4.2 公共标量约束

| 字段类别 | 约束 |
|---|---|
| `schema_version` | 精确的十进制主次版本字符串，不接受浮点数或隐式转换 |
| ID | 非空、去除首尾空格后全局唯一；用例 ID 只允许 ASCII 字母、数字、`_`、`.`、`:`、`-`，长度 2-128 |
| 时间 | RFC 3339 UTC，带 `Z`，精确到秒或毫秒 |
| 哈希 | 小写十六进制 SHA-256，长度 64 |
| 路径 | 契约内保存规范化路径；run 产物必须使用相对 run 目录的路径；实现接口的仓库根路径可保存绝对路径 |
| 枚举 | 大小写敏感；未识别主版本或枚举立即阻断 |
| 数组顺序 | `actions`、`success_criteria`、验证结果顺序有语义；`requirement_ids`、`dimensions` 按集合语义规范化 |
| 未知字段 | 保留并透传；不得因写入器不认识而删除或改名 |

### 4.2.1 Draft 验证上下文

所有可能承载 draft 的输入、投影、回读、比较、运行状态和验证报告必须使用同一组顶层字段：

```yaml
document_status: draft | final
validation_mode: draft | formal
acceptance_eligible: false
release_gate_eligible: false
assumptions: []
open_items: []
```

规则：

- `document_status=draft` 时 `validation_mode` 必须为 `draft`，两个 eligibility 字段必须为 `false`。
- `document_status=final` 时 `validation_mode` 必须为 `formal`；eligibility 由后续评审/验证门禁计算，不能因为文本 final 就自动设为 true。
- 所有可能消费 draft 的 CLI 都必须显式提供 `--allow-draft`。默认发现任一输入为 draft 时退出 3；一个 flag 覆盖该命令的全部输入文件、run、event 和引用 artifact。
- `--allow-draft` 只授权继续处理，不改变 `document_status`、不生成 formal eligibility，也不允许丢弃 assumptions/open_items。
- XMind、HTML、read/compare 结果缺少或互相冲突的 draft 上下文字段时，视为语义不完整并退出 3；不得默认为 final。

### 4.2.2 Legacy handoff context 派生

已发布 `strategy_interface 1.1` 和 `solution_interface 1.0` 可能只有 `document_status`，没有新增 context 字段。`validate_handoff.py` 和归一化器必须在内存副本上确定性派生：

```text
derive_legacy_context(payload):
    require document_status is draft or final
    copy payload and all unknown fields
    if validation_mode missing:
        draft  -> validation_mode = draft
        final  -> validation_mode = formal
    if acceptance_eligible missing:
        acceptance_eligible = false
    if release_gate_eligible missing:
        release_gate_eligible = false

    explicit fields win if present and consistent
    draft + validation_mode != draft -> contract_error
    final + validation_mode != formal -> contract_error
    draft + (acceptance or release true) -> contract_error
    release_gate_eligible=true + acceptance_eligible=false -> contract_error
    any eligibility=true in strategy/solution/design handoff -> contract_error;
    only workflow_run acceptance/release gate may compute true
    return derived_in_memory copy + derived_field_names
```

约束：

- `validate_handoff.py` 只在内存派生并校验，原件字节和语义字段均不改写。
- `normalize_solution.py` 把派生的完整 context 写入 1.1 输出，并在报告中列出 `derived_fields`。
- 显式字段不会被默认值覆盖；显式值与 `document_status` 冲突时退出 2。
- `final` 的 acceptance/release 默认均为 false，后续只由正式 eligibility 门禁计算。

### 4.3 用例事实源与冻结快照

`autotest-case-design` 的一个设计输出目录固定包含：

```text
test_cases.yaml          唯一用例事实源
design_interface.yaml    机器交接文件，内嵌 test_cases.yaml 的冻结快照
test_cases.xmind         现代 XMind 投影
test_cases-legacy.xmind  legacy XMind 投影
test_cases.html          离线单文件投影
coverage-matrix.md       人工评审覆盖矩阵
```

权威关系：

- `test_cases.yaml` 是用例内容在源文件层的唯一可编辑事实源。
- `design_interface.yaml.test_cases` 只是从该文件生成的下游冻结快照，不是第二事实源。
- `design_interface.yaml.artifacts` 必须记录 `source_test_cases_path`、`source_test_cases_sha256` 和 `source_test_cases_semantic_sha256`。
- 每个 design artifact 还必须带 document_status、validation_mode、两个 eligibility 字段以及 assumptions/open_items。
- 下游实现只消费通过 `validate_handoff.py` 校验的 `design_interface.yaml`；校验必须证明快照与 `test_cases.yaml` 语义一致且源哈希匹配。
- `source_test_cases_path` 可以是 run 外部的只读源路径；run 内 artifact path 仍必须是 run 相对路径，二者不得混淆。
- XMind、HTML 和 Markdown 均为投影；编辑它们不直接改变事实源。
- `coverage-matrix.md` 文件开头固定写以下不可见 context block，字段与 XMind/HTML/manifest 完全一致：

```text
<!-- AUTOTEST_COVERAGE_CONTEXT_BEGIN
{document context JSON}
AUTOTEST_COVERAGE_CONTEXT_END -->
```

- 外部修改 XMind 后必须通过 `read_mindmap.py` 得到候选 `case_semantic_set`，经 `compare_case_semantics.py` 展示差异并由用例责任人确认，随后修改 `test_cases.yaml` 并重新生成 `design_interface.yaml` 和全部投影。
- 任何 `test_cases.yaml` 与 `design_interface.test_cases` 的差异都是 `contract_error`，不得任选一份继续实施。

`test_cases.yaml` 的根结构固定为：

```yaml
schema_version: "1.0"
document_status: draft | final
validation_mode: draft | formal
acceptance_eligible: false
release_gate_eligible: false
test_cases: []
assumptions: []
open_items: []
```

其中每个数组项复用 `design-interface-1.0.schema.json` 的 test case 定义：

- `document_status=draft` 允许空数组，以支持 OpenHarmony 草稿试点录入。
- `document_status=final` 时 `test_cases` 至少 1 项。空数组是 `input_blocker`，不得以 0 退出形成空成功。
- `design_interface.yaml` 的 `test_cases` 必须与该数组语义完全相同，并固定源哈希；冻结后只能由新一轮 `CASE_DESIGN` 更新。

### 4.4 `design_interface.test_cases` 冻结快照约束

除 SE 规格第 6.4 节字段外，设计明确以下约束：

- `id` 在 `test_cases` 和 `coverage_matrix` 引用集合中唯一。
- `requirement_ids` 至少一项，或 `traceability_exclusion_reason` 非空。
- `requirement_traceability[]` 以非空且唯一的 `requirement_id` 作为需求身份；不得用标题或 ID 前缀推断。
- `preconditions: []` 合法，但必须有 `preconditions_note` 解释为什么为空。
- `actions` 和 `success_criteria` 均为至少一项的非空字符串数组。
- `target_object` 必须同时给出对象类型和对象标识：`{type, identifier}`。
- `dimensions` 使用稳定枚举：`normal`、`boundary`、`error`、`state`、`permission`、`timeout`、`async`、`data_integrity`、`resource`、`configuration`、`cross_entry`、`ui`。
- `routing` 是声明式提示，允许部分字段为 `unknown`；最终可执行路由只能来自 `route_decision 1.0`。
- `automation_status=blocked` 时 `automation_blockers` 至少一项；`manual` 时说明不自动化理由。
- `required_verification_level` 是可选的兼容扩展字段；若存在必须是 `L0 | L1 | L2 | L3`。缺失时由 route/verification plan 的最大必需 level 派生，显式值与派生值冲突时退出 3。该派生不新增或改变 `design_interface 1.0` 主契约。
- `automation_status` 到 acceptance scope 的映射固定为：`automatable -> automated`、`manual -> manual`、`blocked -> accepted_exclusion`；不得用 `not_run`、伪造 passed 或任意自定义 mode 替代。
- `traceability_exclusion_reason` 非空时，设计快照允许该 case 的 `requirement_ids=[]`；acceptance matrix 的对应 case scope 必须携带完全相同的 reason，`requirement_refs` 与 design `requirement_ids` 精确一致（因此合法空 requirement_ids 对应空 refs；若 design 提供 requirement_ids，则仍按需求并集校验）。reason 缺失、空串或任一侧不一致均退出 3。
- traceability exclusion 只改变 requirement 绑定，不改变 case 的 acceptance mode 或证据要求；automated/manual/accepted_exclusion 三条路径仍分别成立。
- 所有推断写入 `assumptions`，不得藏在标题、步骤或测试数据中。
- `document_status=final` 时快照非空；`draft` 时 `validation_mode=draft`，所有 `assumptions` 和 `open_items` 必须原样传给 route、run 和 report。

### 4.5 路由模型

上游提示对象 `routing`：

```yaml
test_surface: cli | native_api | js_api | ui | scenario | cross_contract | unknown
execution_target: host | device | unknown
runtime: embedded_linux | openharmony_small | openharmony_standard | android | ios | generic | unknown
framework_hint: "<字符串或以 null 表示未声明>"
support_status: ready | skeleton | unsupported | unknown
resolution_source: declared | legacy_mapping | inferred
```

单侧最终 route：

```yaml
test_surface: cli | native_api | js_api | ui | scenario
execution_target: host | device
runtime: embedded_linux | openharmony_small | openharmony_standard | android | ios | generic
framework: "<从仓库证据选定的框架>"
runner: "<从仓库证据选定的执行入口>"
dependency_mode: real | fake | gmock | module_stub | wrap | controlled_fault
support_status: ready
```

`route_decision.cases[]` 使用 `route_kind` 判别：

- `route_kind=single`：`route` 为上述单侧对象，`routes_by_side=null`。
- `route_kind=dual`：仅用于 `test_surface=cross_contract`；`route=null`，`routes_by_side` 必须同时有 `js` 和 `native`。

双侧 route：

```yaml
routes_by_side:
  js:
    side: js
    adapter_id: "node_js | js_binding_host | jsunit_lite"
    test_surface: "js_api"
    execution_target: "host | device"
    runtime: "openharmony_small | generic"
    framework: "<仓库证据确定>"
    runner: "<仓库证据确定>"
    dependency_mode: "real | fake | module_stub | wrap | controlled_fault"
    support_status: "ready"
    evidence_refs: []
  native:
    side: native
    adapter_id: "gtest | cpptestlite"
    test_surface: "native_api"
    execution_target: "host | device"
    runtime: "embedded_linux | openharmony_small"
    framework: "<仓库证据确定>"
    runner: "<仓库证据确定>"
    dependency_mode: "real | fake | gmock | module_stub | wrap | controlled_fault"
    support_status: "ready"
    evidence_refs: []
comparison:
  mode: "shared_contract_vector"
  vectors:
    - contract_id: "CTR-NORTH-KV"
      vector_id: "VEC-SET-EMPTY-001"
      required_sides: ["js", "native"]
```

`routes_by_side` 只允许完成路由的 `ready` 单侧。任一侧 skeleton、unsupported、unknown 或缺少 runner 时，整条 `cross_contract` 不得为 `routed`：显式能力缺口用 `capability_gap`，未知/歧义用 `blocked`。

最终路由不得包含 `unknown`。未知信息应成为 `blocked` 决策和 `evidence_insufficient` 错误，而不是猜测值。

### 4.6 `repository_probe 1.0`

顶层字段：

```yaml
schema_version: "1.0"
adapter_registry_version: "1.0"
adapter_versions:
  - adapter_id: "gtest"
    adapter_version: "1.0"
source_design_path: "<design_interface.yaml路径或null>"
source_design_sha256: "<SHA256或null>"
source_test_cases_path: "<test_cases.yaml路径或null>"
source_test_cases_sha256: "<SHA256或null>"
document_status: final | draft | null
validation_mode: formal | draft
acceptance_eligible: true | false
release_gate_eligible: false
assumptions: []
open_items: []
repository:
  requested_path: "<绝对路径>"
  resolved_path: "<绝对路径>"
  git_head: "<完整 SHA 或 null>"
  branch: "<分支名或 detached>"
  dirty: true | false
  status_digest: "<工作区状态规范化后的 SHA-256>"
  remote_masked: "<脱敏远端或 null>"
capabilities:
  - adapter_id: "<稳定 ID>"
    adapter_version: "<版本>"
    support_status: ready | skeleton | unsupported | unknown
    implementation_evidence: []
    golden_samples: []
    execution_entries: []
    runtime_evidence: []
    device_evidence: []
    missing: []
    conflicting: []
evidence:
  - evidence_id: "EV-<sha12>"
    kind: file | git | config | sample | entrypoint | runtime | device | error
    relative_path: "<相对仓库路径或 null>"
    sha256: "<文件哈希或证据摘要哈希>"
    excerpt_masked: "<受限摘录>"
errors: []
generated_at: "<RFC3339>"
```

`dirty=true` 只影响风险与可复现性，不自动把能力改为 `unknown`。当前文件内容通过 `status_digest` 和后继验证固定。

### 4.7 `route_decision 1.0`

```yaml
schema_version: "1.0"
source_design_sha256: "<哈希>"
source_test_cases_sha256: "<哈希>"
source_probe_sha256: "<哈希>"
adapter_registry_version: "<版本>"
source_document_status: draft | final
validation_mode: formal | draft
acceptance_eligible: true | false
release_gate_eligible: true | false
assumptions: []
open_items: []
cases:
  - case_id: "<ID>"
    decision: routed | capability_gap | blocked
    adapter_id: "<单侧adapter、cross_contract或null>"
    route_kind: single | dual | null
    route: "<单侧最终路由或null>"
    routes_by_side: "<双侧最终路由或null>"
    comparison: "<双侧比较元数据或null>"
    support_status: ready | skeleton | unsupported | unknown
    evidence_refs: ["EV-..."]
    reason_codes: ["..."]
    required_inputs: []
    errors: []
summary:
  total: 0
  routed: 0
  capability_gap: 0
  blocked: 0
generated_at: "<RFC3339>"
```

草稿规则：

- 默认要求 `source_document_status=final`；draft 必须由显式 `--allow-draft` 放行。
- `validation_mode=draft` 时固定 `acceptance_eligible=false`、`release_gate_eligible=false`，并复制 draft 的 `assumptions` 和 `open_items`。
- draft route 只能驱动草稿 pilot；验证报告和交付摘要必须继续携带相同标志，不能成为正式验收或发布门禁证据。

### 4.8 `implementation_interface` 与验证结果

`implementation_interface.cases[]` 必须保留 SE 规格第 6.5 节字段，并补充：

- `route.source_decision_sha256`：证明使用哪一份路由决定。
- `files[].role`：`test`、`fixture`、`config`、`build`、`data` 或 `helper`。
- `commands[].argv`：不依赖 shell 的 argv 数组；否则只能作为展示文本，不能执行。
- `verification_results[]` 引用 `verification_report 1.0` 的 `result_id`。
- `source_revision` 和 `environment_fingerprint` 不明确时，最高级别只能是 L0/L1。
- `validation_mode` 必须继承 route decision；draft 继续固定 `acceptance_eligible=false`、`release_gate_eligible=false`。
- verification report 中的 eligibility 只是报告快照，不是授予权限；workflow_run 只能按第 10.1.1 节重算。

每个验证结果必须有 `result_id`、`case_id`、`level`、`verdict`、`failure_class`、命令/argv、cwd、退出码、时间、证据路径、源码修订、环境指纹和期望/观察。`not_run` 必须有 `reason_code`。

`verification_report 1.0` 额外固定：

- `results[]` 必须含 `contract_id`、`vector_id`、`side`、`attempt`，并与 `adapter_result` 同名字段一致。
- `result_id` 唯一键统一为 `(case_id, contract_id, vector_id, side, level, attempt)`；重复键或重复 `result_id` 是 contract error。
- `comparisons[]` 每项含 `{comparison_id, case_id, contract_id, vector_id, result_ids_by_side: {js, native}, verdict, compared_fields, reason_code}`。
- 同一 `(case_id, contract_id, vector_id)` 只能有一个 active comparison；缺少任一侧结果、任一侧 `not_run` 或 infrastructure_failed 时 comparison verdict 固定 `not_run`。

`failure_class` 的稳定取值：

- `test_failed`：`assertion_error`、`fixture_error`、`test_data_error`、`test_code_error`。
- `infrastructure_failed`：`toolchain_missing`、`device_unavailable`、`network_unavailable`、`permission_denied`、`service_unavailable`、`timeout`、`unknown`。
- `passed`、`product_failed`、`blocked`、`not_run`：`failure_class` 为 `null`；`not_run` 另填 `reason_code`。

### 4.9 扩展字段策略

- Schema 默认允许额外属性，但已知属性的类型和枚举仍严格校验。
- 读取器深拷贝未知属性，写入器重新序列化时保留值。
- 若同名未知字段与新版可选字段发生类型冲突，返回 `contract_error`，不得择一覆盖。
- YAML 注释、锚点名称和格式不属于语义层，不承诺保留；解析后的数据和未知字段保留。
- 禁止把函数、日期对象、二进制或自定义标签写入契约。

### 4.10 `authorization 1.0`

授权文件只证明“谁在什么范围和时间允许某个外部动作”，不包含凭据。

```yaml
schema_version: "1.0"
authorization_id: "AUTH-20261118-DEVICE-01"
action: device_execution | burn | formal_ci | remote_push | pull_request |
        destructive_test | lease_change | install_skills | release_gate
targets:
  - "<仓库、设备别名、流水线名或安装根的逻辑标识>"
granted_by: "<用户或SE身份>"
granted_at: "<RFC3339>"
expires_at: "<RFC3339>"
scope:
  max_level: L3
  commands: []
  exclusions: []
  release_approver: "<指定发布批准人或null>"
reference: "<对话或评审记录的非敏感标识>"
conditions: []
```

约束：

- 授权必须同时匹配 `action` 和 `targets`；通用“允许测试”不能替代烧录或正式 CI 授权。
- 已过期、目标不匹配或条件未满足时返回 `external_action_required`。
- 授权不能被复制为其他 run、设备或流水线授权。
- `commands` 为空表示只按 `scope` 约束 action，不表示可执行任意命令；仍需 adapter 计划和路径检查。
- `action=release_gate` 必须绑定待发布 run、明确 `release_approver`，且仅由 release-gate workflow event 消费。
- 不保存 Token、密码、私钥或证书内容。

### 4.11 `acceptance-matrix 1.0`

测试 agent 生产的正式门禁输入，源路径固定为 `docs/testing/acceptance-matrix-<run_id>.json`；record-stage 将其复制到目标 run 的 `evidence/acceptance-matrix.json`。根字段：

```yaml
schema_version: "1.0"
artifact_id: "ART-ACCEPTANCE-MATRIX"
run_id: "<run id>"
project:
  name: "<project name>"
  requirement_baseline: "<baseline>"
source_design_sha256: "<design_interface.yaml SHA256>"
source_test_cases_sha256: "<test_cases.yaml SHA256>"
case_scopes:
  - case_id: "TC-AUTO-001"
    acceptance_mode: automated
    reason: "design automation_status=automatable"
    owner: "TEST-AGENT"
    requirement_refs: ["SR-001"]
    evidence_ids: ["VR-..."]
    exclusion_review_id: null
  - case_id: "TC-MANUAL-001"
    acceptance_mode: manual
    reason: "需要人工观察交互结果"
    owner: "TEST-AGENT"
    requirement_refs: ["SR-002"]
    evidence_ids: ["MEV-001"]
    exclusion_review_id: null
  - case_id: "TC-BLOCKED-001"
    acceptance_mode: accepted_exclusion
    reason: "设备不可用，SE 已批准本轮排除"
    owner: "SE"
    requirement_refs: ["SR-003"]
    evidence_ids: []
    exclusion_review_id: "SE-REVIEW-EXC-001"
items:
  - acceptance_id: "ACC-001"
    requirement_refs: ["SR-001"]
    test_case_ids: ["TC-AUTO-001"]
    status: covered | not_covered
    evidence_ids: ["VR-..."]
manual_acceptance_items:
  - acceptance_id: "MAN-001"
    evidence_id: "MEV-001"
    test_case_ids: ["TC-MANUAL-001"]
    requirement_refs: ["SR-002"]
    status: passed | failed | not_run
    reviewer: "TEST-AGENT"
    evidence_path: "evidence/manual/TC-MANUAL-001.json"
    sha256: "<64 hex>"
    reviewed_at: "<RFC3339>"
uncovered_acceptance_items: []
open_blockers: []
created_at: "<RFC3339>"
```

校验规则：

- `run_id` 必须等于目标 workflow run。
- `source_design_sha256`、`source_test_cases_sha256` 必须匹配当前 active artifacts。
- `case_scopes[]` 必须覆盖且只覆盖当前 design 全部 case ID；不得重复、遗漏或含未知 case。每项至少包含 `case_id`、`acceptance_mode`、`reason`、`owner`、`requirement_refs`、`evidence_ids` 和 `exclusion_review_id`。
- `acceptance_mode` 必须严格映射设计状态：`automatable -> automated`、`manual -> manual`、`blocked -> accepted_exclusion`。`reason`/`owner` 必须非空；owner 必须匹配同 run 注册的 agent/role。
- `automated`/`manual` scope 的 `exclusion_review_id` 必须为 `null`；只有 `accepted_exclusion` scope 可以使用非空 review ID。
- `items[]` 是 automated acceptance item 集合；其 `test_case_ids` 并集必须精确等于全部 `acceptance_mode=automated` 的 case ID，不得包含 manual/accepted_exclusion case。`test_case_ids`/`evidence_ids` 非空；`requirement_refs` 只有在 item 覆盖的全部 case 都存在与 design 完全一致的 traceability exclusion reason 且 design `requirement_ids=[]` 时才可为空，否则必须非空。没有 automated case 时 `items=[]` 合法。
- `manual_acceptance_items[]` 是独立的人工验收集合；每个 manual case 恰好对应一个 item，且其 `test_case_ids` 并集必须精确等于全部 `acceptance_mode=manual` 的 case ID，不得包含 automated/accepted_exclusion case。
- `accepted_exclusion` 不进入 `items[]` 或 `manual_acceptance_items[]`；对应 case_scope 本身就是 exclusion item，必须由 `exclusion_review_id` 闭环。
- `items[].acceptance_id`、`manual_acceptance_items[].acceptance_id` 和 `manual_acceptance_items[].evidence_id` 在整个 acceptance matrix 中各自全局唯一，不能用于交叉冒充。
- `case_scopes[].requirement_refs` 必须精确等于对应 design case 的 `requirement_ids`。`traceability_exclusion_reason` 非空 case 允许该集合为 `[]`，但只要提供了 requirement ref，仍必须逐项存在于 `requirement_traceability[].requirement_id`；scope `reason` 与 design reason 必须完全一致。
- `items[].requirement_refs` 必须等于其 `test_case_ids` 对应 automated scope requirement refs 的并集；`manual_acceptance_items[].requirement_refs` 必须等于其 manual case scope requirement refs。所有非空 requirement ref 必须存在于 `requirement_traceability[].requirement_id`。
- `items[].evidence_ids` 必须精确等于其 `test_case_ids` 对应 automated scope evidence_ids 的并集；不得遗漏、增加或把 manual evidence_id 混入 automated item。
- 对 automated scope，`case_scopes[].evidence_ids` 必须精确引用 `verification_report.results[].result_id`，不得引用人工 acceptance ID 或文件路径；每个引用结果必须 `verdict=passed`、`result.case_id` 等于该 scope case，且 level 不低于 `required_verification_level`。`items[]` 必须包含该 case 的 eligible evidence；not_run、失败、case mismatch 或 level 不足均阻断。
- 对 manual scope，`case_scopes[].evidence_ids` 必须精确引用一个 `manual_acceptance_items[].evidence_id`；人工 item 必须 `status=passed`，`reviewer` 是注册的 run agent，`evidence_path` 是 `evidence/manual/` 下的 run-relative 规范化路径，`sha256` 与文件实际值一致，`reviewed_at` 是 RFC3339，且不得要求或伪造自动化 verification result。绝对路径、`..` 或 symlink 逃逸退出 5。`record-stage` 必须将该文件登记为 `type=manual_acceptance_evidence` 的 run artifact；未登记、hash 不一致或 artifact 被标成自动 result 均阻断。
- 对 accepted_exclusion scope，`evidence_ids=[]`；`reason` 必须非空，`exclusion_review_id` 必须精确等于同 run 的有效 `review-evidence 1.0.review_id`，其 `decision=approved`、`open_blockers=[]`、SE 身份/revision/previous-review 链和 reviewed artifact hash 均有效，并明确覆盖该 exclusion。`not_run`、任意 passed result 或未批准的 review 不能替代 exclusion approval。
- `uncovered_acceptance_items` 只允许引用 automated `items[].acceptance_id`；manual/accepted_exclusion 的证据缺口必须写入各自 item/scope 的失败原因和 `open_blockers`，不能伪造成自动化未覆盖项。
- formal gate 要求 `uncovered_acceptance_items=[]`、`open_blockers=[]`，所有 automated item `status=covered`，所有 manual item `status=passed`，所有 exclusion scope 有有效 SE approval；任一 scope 未闭合均返回 `input_blocker` 退出 3。
- `acceptance-matrix-<run_id>.md` 只是该 JSON 的人工投影，不参与 gate hash 校验。
- `case_scopes[]`、`manual_acceptance_items[]` 和人工证据字段是 `acceptance-matrix 1.0` 的加法字段；不新增 schema 文件，不改变六主契约版本。

gate 按以下顺序求集合，任一断言失败即退出 3，不产生 `acceptance_eligible=true`：

```text
D = set(design.test_cases[].id)
T = set(design.requirement_traceability[].requirement_id)
SL = [scope.case_id for scope in case_scopes]
S = set(SL)
C = {case.case_id: case for case in design.test_cases}
M = {case.case_id: case.automation_status for case in design.test_cases}
A = set(case_id where M[case_id] == automatable)
N = set(case_id where M[case_id] == manual)
X = set(case_id where M[case_id] == blocked)
R = union(case.requirement_ids for case in design.test_cases)
Q = union(scope.requirement_refs for scope in case_scopes)
I = union(item.test_case_ids for item in items)
J = union(item.test_case_ids for item in manual_acceptance_items)
results = {result.result_id: result for result in verification_report.results}

assert len(SL) == len(S)
assert S == D
assert I == A
assert J == N
assert each manual_acceptance_item.test_case_ids has exactly one case
assert no duplicate manual_acceptance_item.test_case_ids
assert X == set(scope.case_id where scope.acceptance_mode == accepted_exclusion)
assert R == Q
assert Q subset T
for item in items:
    item_scopes = [scope for scope in case_scopes if scope.case_id in item.test_case_ids]
    assert item.status == covered
    assert item.evidence_ids == union(scope.evidence_ids for scope in item_scopes)
for scope in case_scopes:
    assert scope.requirement_refs == C[scope.case_id].requirement_ids
    if C[scope.case_id].traceability_exclusion_reason is nonempty:
        assert scope.reason == C[scope.case_id].traceability_exclusion_reason
    if scope.case_id in A:
        assert scope.acceptance_mode == automated
        assert scope.evidence_ids is nonempty and subset keys(results)
        assert all result.case_id == scope.case_id and result.verdict == passed
        assert all level_rank(result.level) >= level_rank(resolve_required_level(scope.case_id))
        assert scope.evidence_ids is reflected by an item with status=covered
    elif scope.case_id in N:
        assert scope.acceptance_mode == manual
        assert scope.evidence_ids has exactly one manual item evidence_id
        assert manual item.status == passed
        assert manual evidence file exists at run-relative path and hash matches
        assert manual item.reviewer is a registered run agent
    else:
        assert scope.acceptance_mode == accepted_exclusion
        assert scope.evidence_ids == []
        assert scope.reason is nonempty and scope.exclusion_review_id resolves to
            same-run approved review-evidence with valid SE identity and revision
```

### 4.12 `review-evidence 1.0`

SE 生产的正式 review 证据，源路径固定为 `docs/reviews/se-review-evidence-<review_id>.json`；record-stage 将其复制到目标 run 的 `evidence/reviews/<review_id>.json`。根字段：

```yaml
schema_version: "1.0"
artifact_id: "ART-SE-REVIEW-EVIDENCE"
review_id: "SE-REVIEW-<project>-<sequence>"
run_id: "<run id>"
reviewer_role: "SE"
reviewer_session_id: "<run.agents[] role=SE 的 agent_id>"
decision: approved | approved_with_conditions | changes_requested
source_revision: "<commit SHA>"
reviewed_artifacts:
  - artifact_id: "ART-ACCEPTANCE-MATRIX"
    sha256: "<64 hex>"
findings: []
open_blockers: []
created_at: "<RFC3339>"
previous_review_id: null
```

身份与完整性规则：

- `reviewer_role` 必须精确为 `SE`。
- `reviewer_session_id` 必须直接等于同一 run `agents[]` 中 role=SE 的 `agent_id`；不建立平行 session 映射。该 run 必须恰有一个本条可匹配的 SE agent 记录，重复或歧义退出 3。
- `source_revision` 必须等于 `workflow_run.source_control.revision`；`record-stage` 每次从 Git `rev-parse HEAD` 读取后只写入 run 的 `source_control.revision`，只读比较 review evidence 的 `source_revision`，不重写 source evidence，不接受 event/agent 自报覆盖；不一致退出 3。
- `previous_review_id=null` 仅用于该 run 首份 review evidence；后续 review 必须精确解析到同 run、同一 append 顺序中紧邻的上一份 review evidence。
- previous review 的 `run_id` 必须一致，链必须无环、无重复、以首份 `null` 结束，reviewed artifact lineage 必须能追溯到同一 registry；当前 approved 不得引用不存在、其他 run、非紧邻或未激活 review。`review_id` 在 source root 内全局唯一。
- reviewed artifact 的 `artifact_id` 必须存在于 artifact registry，`sha256` 必须等于当前 active artifact hash。
- 至少 reviewed artifacts 包含 acceptance matrix；formal gate 还要求 decision=`approved`、open_blockers 为空、review_id 唯一。
- 不要求密码学签名；身份由受控 SE session 记录、run agent registry、artifact hash 和 previous_review_id 链共同验证。

### 4.13 Source-doc 与 run artifact 路径

acceptance/review/release evidence 都区分 source 与 run archive：

| 类型 | source_path | run-relative path |
|---|---|---|
| acceptance matrix | `docs/testing/acceptance-matrix-<run_id>.json` | `evidence/acceptance-matrix.json` |
| SE review evidence | `docs/reviews/se-review-evidence-<review_id>.json` | `evidence/reviews/<review_id>.json` |
| release authorization | `docs/reviews/release-authorization-<run_id>.json` | `evidence/reviews/release-authorization.json` |

规则：

- source_path 由 producer 写；acceptance 只允许在 `docs/testing/acceptance-matrix-<run_id>.json`，review 只允许在 `docs/reviews/se-review-evidence-<review_id>.json`，release authorization 只允许在 `docs/reviews/release-authorization-<run_id>.json`；必须位于允许根内，拒绝 `..`、绝对路径和 symlink 逃逸。
- 源文件名中的 `run_id`/`review_id` 必须与内容一致；`review_id` 全局唯一，source path 不允许被另一个 run 或 review 复用。
- `record-stage` 源文件只读，复制到目标 run 路径，使用同目录临时文件、fsync 和 rename 原子提交，并比较 source/run 两个 SHA-256；任一不一致退出 2。
- `workflow_run.artifacts[]` 同时记录 source-root-relative `source_path`、source `source_sha256`、run-relative `path` 和 run-copy `sha256`；两路径哈希与 artifact_id 共同登记。
- formal gate 只读取 run-relative copy；source 文件只用于审计和追溯，不直接参与 gate 内容判定。
- 同名 run archive 已存在且 hash 不同则阻断；同 hash 也必须有同一 run/event 的可重放证据，不能作为另一个 run 的归档。不同 run 使用独立 run 目录和 run_id/review_id 文件名，不得互相覆盖。

## 5. `solution_interface 1.0 -> 1.1` 归一化算法

### 5.1 输入与输出保证

`normalize_solution.py` 接受 1.0 或 1.1：

- 1.0：确定性转换为 1.1。
- 1.1：通过 schema 校验后原样语义返回；只允许规范格式重写。
- 其他主版本：返回 `contract_error`，退出码 2。
- 输出不修改解决方案的业务字段、顺序、需求 ID、case candidate ID 或未知扩展字段。
- 同一输入、归一化器版本和规范序列化配置必须生成相同语义哈希。

1.1 文件保持顶层 `solution_interface:` envelope，并在 payload 中至少包含：

```yaml
schema_version: "1.1"
source_strategy_schema: "1.1"
document_status: final | draft
validation_mode: formal | draft
acceptance_eligible: false
release_gate_eligible: false
project: {}
traceability: []
framework_routes: []
environment: {}
ci_pipeline: {}
case_candidates: []
assumptions: []
conflicts: []
open_items: []
```

`framework_routes[]` 和 `case_candidates[].routing` 使用第 4.5 节的 hint 字段。`framework`、`runner`、`execution_target` 和 `runtime` 可以暂时为 `unknown`/`null`，但必须带 `resolution_source` 和 `requires_probe`；最终实现必须由 route decision 补齐。

直接产出的 1.1 不要求 `normalization_metadata`；由 `normalize_solution.py` 转换或重写时可增加该可选字段，消费方必须透传。

### 5.2 算法

```text
load_contract(input)
require top-level envelope key `solution_interface`
extract payload while retaining the envelope and all unknown wrapper fields
detect declared schema_version without requiring new context fields
derived = derive_legacy_context(payload)
preserve all explicit context values; fail on any conflict
validate derived payload against "@1.0 or @1.1"
if version == 1.1:
    apply derived missing context to output copy
    validate_solution_1_1()
    add/update normalization_metadata.derived_fields
    return output copy

copy all mappings, arrays and derived context
copy source_strategy_schema; if absent, contract_error
set schema_version = "1.1"

for each legacy framework_route:
    preserve condition, route, reason and unknown fields
    derive hint-only fields:
        pytest -> test_surface=scenario, framework=pytest
        gtest  -> test_surface=native_api, framework=gtest
        unsupported -> test_surface=unknown, framework=null
    execution_target = unknown unless explicitly present
    runtime = unknown unless explicitly present
    runner = null unless explicitly present
    support_status = unknown
    resolution_source = legacy_mapping
    requires_probe = true

for each case_candidate:
    preserve all existing fields
    if routing exists:
        validate it as declared or inferred and keep it
    else if automation_route exists:
        add routing:
            test_surface from legacy table
            execution_target = unknown
            runtime = unknown
            framework_hint from legacy table
            support_status = unknown
            resolution_source = legacy_mapping
    do not synthesize target_object, actions, success_criteria or test data

add normalization_metadata:
    source_schema_version
    target_schema_version
    normalizer_version
    source_sha256
    derived_fields
validate_solution_1_1()
wrap normalized payload under the original `solution_interface` key
return
```

旧路径与优先关系：

| 旧字段 | 1.1 提示 | 约束 |
|---|---|---|
| `framework_routes[].route=pytest` | `test_surface=scenario`、`framework=pytest`、`support_status=unknown` | 只用于候选匹配；runner、runtime 和目标仍需探针 |
| `framework_routes[].route=gtest` | `test_surface=native_api`、`framework=gtest`、`support_status=unknown` | Host/设备 GTest 仍需仓库和执行证据 |
| `framework_routes[].route=unsupported` | `test_surface=unknown`、`framework=null`、`support_status=unknown` | 下游可以探测到新能力，不得把旧结论变成永久禁止 |
| `case_candidates[].automation_route=pytest/gtest` | `routing.framework_hint` 同名值 | 不覆盖 `target_object`、动作或成功判据 |

### 5.3 冲突处理

- 旧 `automation_route` 与新 `routing.framework_hint` 冲突时，以声明的新字段为提示值，保留旧字段，并新增 `conflicts` 项。
- 1.0 的未知扩展字段名恰好是 `routing` 且通过 1.1 routing schema，则视为声明值，不再生成映射。
- 同名但类型不兼容时阻断。
- `document_status=draft` 默认不得归一化、投影、回读或进入实现；只有每一步显式 `--allow-draft` 时仅允许草稿 pilot，结果必须保留 `validation_mode=draft` 且不得成为正式验收/发布证据。
- `document_status=final` 但含未关闭 `conflicts` 或影响范围的 `open_items` 时，归一化可成功，路由必须阻断并列出冲突。
- `strategy_interface 1.1` 不由 normalize 改写；`validate_handoff.py` 使用同一 `derive_legacy_context` 在内存校验，输出报告列出 derived fields，输入文件 SHA 不变。

### 5.4 写入规则

- 默认拒绝覆盖已存在输出，除非显式 `--force`。
- 输出必须继续使用顶层 `solution_interface` envelope，不能只写裸 payload。
- 先写同目录临时文件，完成 schema 校验和读回后原子替换。
- 使用稳定 block YAML；映射键排序仅用于比较，不要求源文件键顺序。
- 归一化报告记录输入/输出 SHA-256、新增提示数、冲突数和未知字段计数，不记录敏感内容。

## 6. XMind Zen/legacy 读写和语义比较算法

### 6.1 树结构

生成树严格使用以下层级：

```text
项目
  模块
    测试层
      被测对象或场景
        测试维度
          用例叶节点
```

分组键使用原始字段值，稳定排序规则为：

1. `module`
2. `layer`
3. `target_object.type`
4. `target_object.identifier`
5. `dimensions` 的字典序稳定表示
6. `priority`
7. 输入顺序
8. `id`

`input_order` 写入叶节点机器元数据，保证语义往返时不丢失原用例顺序。

### 6.2 叶节点表示

叶节点标题：

```text
[<case_id>] <title>
```

叶节点 notes 的规范文本固定为：

```text
前置条件:
- <前置项 1>
- <前置项 2>
操作步骤:
1. <操作 1>
2. <操作 2>
预期结果:
1. <预期 1>
2. <预期 2>
优先级: P0
自动化状态: automatable
路由: test_surface=native_api; execution_target=host; runtime=embedded_linux; framework_hint=gtest

AUTOTEST_CASE_JSON_BEGIN
{
  "document": {
    "document_status": "draft",
    "validation_mode": "draft",
    "acceptance_eligible": false,
    "release_gate_eligible": false,
    "assumptions": ["OpenHarmony 运行时仍处于试点"],
    "open_items": ["目标设备运行时尚未部署"],
    "source_test_cases_path": "test_cases.yaml",
    "source_test_cases_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
  },
  "case": {
    "id": "TC-NT-ADP-001",
    "requirement_ids": ["SR-NORTH-002"],
    "title": "空输出指针返回参数错误",
    "module": "north_api",
    "layer": "interface",
    "priority": "P0",
    "target_object": {
      "type": "native_api",
      "identifier": "Service_Get(...)"
    },
    "preconditions": ["Fake service 已注册"],
    "actions": ["以空输出指针调用公开 API"],
    "success_criteria": ["返回参数错误", "不进入业务服务"],
    "test_data": {},
    "cleanup": [],
    "dimensions": ["error"],
    "routing": {
      "test_surface": "native_api",
      "execution_target": "host",
      "runtime": "embedded_linux",
      "framework_hint": "gtest",
      "support_status": "unknown",
      "resolution_source": "declared"
    },
    "automation_status": "automatable",
    "required_verification_level": "L2",
    "automation_blockers": [],
    "assumptions": [],
    "input_order": 0
  }
}
AUTOTEST_CASE_JSON_END
```

root topic context block fixed 为：

```text
AUTOTEST_DOCUMENT_JSON_BEGIN
{document context}
AUTOTEST_DOCUMENT_JSON_END
```

格式规则：

- 标签为固定 UTF-8 文本；标题、序号、冒号、分号、标记和 `(empty)` 使用固定字符形式。
- 每个列表项占一行；项内反斜杠先写成 `\\`，换行统一为 LF 后写成字面量 `\n`，避免破坏行级 fallback。
- `preconditions` 为空时写 `- (empty)`，具体原因只取 `preconditions_note` 并作为下一行固定字段 `前置说明: ...`。
- `routing` 使用固定键顺序和 `键=值`；值为 `null` 时写 `unknown`。
- 机器 JSON 是 `AUTOTEST_CASE_ENVELOPE 1.0`：顶层固定 `document` 和 `case`；`case` 必须通过 `design-interface-1.0` 的完整用例校验并包含 `input_order`。
- root topic notes 必须包含相同的 `document` context，使用 `AUTOTEST_DOCUMENT_JSON_BEGIN/END` 标记；root 与叶节点 context 的语义必须一致。
- 机器 JSON 使用 `ensure_ascii=False`、键排序和紧凑分隔符，与人类字段表达同一语义。
- 标记各出现一次且必须位于行首；标记外的人类文本用于显示和 fallback，不覆盖机器 JSON。

读取时优先解析机器信封；缺失时严格按上述标签和序号恢复，并记录 `recovered_fields`。语法正确但缺 `case` 必填字段、`input_order` 或完整 document context 时返回 `input_blocker` 并退出 3。机器块与人类文本冲突同样返回 `input_blocker` 并退出 3；机器块重复、root/leaf context 不一致或用例 ID 非法返回 `contract_error` 并退出 2，不得静默采用一侧。

机器块外层为单行标记：

```text
AUTOTEST_CASE_JSON_BEGIN
{AUTOTEST_CASE_ENVELOPE 1.0，包含 document 与完整 case}
AUTOTEST_CASE_JSON_END
```

### 6.3 现代 XMind 写入

现代格式使用 ZIP 包，至少写入：

- `content.json`：一个 JSON 数组，包含一个 `sheet`；根 topic 为项目，子节点按第 6.1 节树结构组织。
- `metadata.json`：创建器信息、locale 和内容版本信息。
- `manifest.json`：列出实际写入的包条目。

实现要求：

1. 仅使用 `json.dumps(..., ensure_ascii=False, separators=(",", ":"), sort_keys=True)` 生成机器 JSON。
2. 节点 `id` 使用 `sha256(sheet_index + parent_path + semantic_key)[:24]` 稳定生成，避免随机值影响测试。
3. 只使用 `children.attached` 表示层级；不生成 floating、summary 或关系线。
4. notes 同时保留固定标记 JSON 和人类文本；不依赖 XMind 私有字段恢复机器事实。
5. ZIP 条目固定排序并使用固定时间戳；内容字段按确定性顺序写入。语义比较不依赖二进制哈希，但固定输出便于调试。
6. 不写外部链接、远程图片、脚本、宏或附件。

最小 JSON 形状：

```json
[
  {
    "id": "sheet-1",
    "class": "sheet",
    "title": "Test Cases",
    "topicPositioning": "fixed",
    "rootTopic": {
      "id": "topic-project",
      "class": "topic",
      "title": "项目",
      "notes": {"plain": {"content": "AUTOTEST_DOCUMENT_JSON_BEGIN\n{\"document_status\":\"draft\",\"validation_mode\":\"draft\",\"acceptance_eligible\":false,\"release_gate_eligible\":false,\"assumptions\":[\"OpenHarmony 运行时仍处于试点\"],\"open_items\":[\"目标设备运行时尚未部署\"],\"source_test_cases_path\":\"test_cases.yaml\",\"source_test_cases_sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\"}\nAUTOTEST_DOCUMENT_JSON_END"}},
      "children": {
        "attached": [
          {
            "id": "topic-module-north-api",
            "class": "topic",
            "title": "north_api",
            "children": {"attached": [{
              "id": "topic-layer-interface",
              "class": "topic",
              "title": "interface",
              "children": {"attached": [{
                "id": "topic-object-service-get",
                "class": "topic",
                "title": "Service_Get(...)",
                "children": {"attached": [{
                  "id": "topic-dimension-error",
                  "class": "topic",
                  "title": "error",
                  "children": {"attached": [{
                    "id": "topic-case-TC-NT-ADP-001",
                    "class": "topic",
                    "title": "[TC-NT-ADP-001] 空输出指针返回参数错误",
                    "notes": {"plain": {"content": "前置条件:\n- Fake service 已注册\n操作步骤:\n1. 以空输出指针调用公开 API\n预期结果:\n1. 返回参数错误\n2. 不进入业务服务\n优先级: P0\n自动化状态: automatable\n路由: test_surface=native_api; execution_target=host; runtime=embedded_linux; framework_hint=gtest\n\nAUTOTEST_CASE_JSON_BEGIN\n{\"document\":{\"document_status\":\"draft\",\"validation_mode\":\"draft\",\"acceptance_eligible\":false,\"release_gate_eligible\":false,\"assumptions\":[\"OpenHarmony 运行时仍处于试点\"],\"open_items\":[\"目标设备运行时尚未部署\"],\"source_test_cases_path\":\"test_cases.yaml\",\"source_test_cases_sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\"},\"case\":{\"id\":\"TC-NT-ADP-001\",\"requirement_ids\":[\"SR-NORTH-002\"],\"title\":\"空输出指针返回参数错误\",\"module\":\"north_api\",\"layer\":\"interface\",\"priority\":\"P0\",\"target_object\":{\"type\":\"native_api\",\"identifier\":\"Service_Get(...)\"},\"preconditions\":[\"Fake service 已注册\"],\"actions\":[\"以空输出指针调用公开 API\"],\"success_criteria\":[\"返回参数错误\",\"不进入业务服务\"],\"test_data\":{},\"cleanup\":[],\"dimensions\":[\"error\"],\"routing\":{\"test_surface\":\"native_api\",\"execution_target\":\"host\",\"runtime\":\"embedded_linux\",\"framework_hint\":\"gtest\",\"support_status\":\"unknown\",\"resolution_source\":\"declared\"},\"automation_status\":\"automatable\",\"required_verification_level\":\"L2\",\"automation_blockers\":[],\"assumptions\":[],\"input_order\":0}}\nAUTOTEST_CASE_JSON_END"}},
                    "children": {"attached": []}
                  }]}
                }]}
              }]}
            }]}
          }
        ]
      }
    }
  }
]
```

`manifest.json` 的 `file-entries` 只列出实际存在的 `content.json` 和 `metadata.json`。不生成缩略图时不得在 manifest 声明缩略图。

### 6.4 legacy XMind 写入

legacy 格式使用 ZIP 包的 `content.xml`、`meta.xml` 和 `META-INF/manifest.xml`：

1. `content.xml` 根命名空间固定为 `urn:xmind:xmap:xmlns:content:2.0`，版本 `2.0`，根为 `xmap-content`，包含一个 `sheet` 和一个 `topic`。
2. 每个主题使用稳定 `id` 和 `title`。
3. root topic 写 `<notes><plain>AUTOTEST_DOCUMENT_JSON_BEGIN...` document context；用例叶节点写第 6.2 节案例信封；module/layer/object/dimension 分组节点不写 notes。
4. `meta.xml` 使用 `urn:xmind:xmap:xmlns:meta:2.0`，只写工具名、版本和生成时间；生成时间不参与语义比较。
5. `META-INF/manifest.xml` 使用 `urn:xmind:xmap:xmlns:manifest:1.0`，声明 `content.xml` 和 `meta.xml`，不把 manifest 自身列入。
6. XML 由 `xml.etree.ElementTree` 生成并统一 UTF-8 编码，不拼接未转义文本。

完整最小 `content.xml` 形状：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" modified-by="autotest-workflow" timestamp="2026-11-18T00:00:00Z" version="2.0">
  <sheet id="sheet-1" modified-by="autotest-workflow" timestamp="2026-11-18T00:00:00Z">
    <title>Test Cases</title>
    <topic id="topic-project" structure-class="org.xmind.ui.logic.right">
      <title>项目</title>
      <notes>
        <plain>AUTOTEST_DOCUMENT_JSON_BEGIN
{"document_status":"draft","validation_mode":"draft","acceptance_eligible":false,"release_gate_eligible":false,"assumptions":["OpenHarmony 运行时仍处于试点"],"open_items":["目标设备运行时尚未部署"],"source_test_cases_path":"test_cases.yaml","source_test_cases_sha256":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"}
AUTOTEST_DOCUMENT_JSON_END</plain>
      </notes>
      <children>
        <topics type="attached">
          <topic id="topic-module-north-api">
            <title>north_api</title>
            <children>
              <topics type="attached">
                <topic id="topic-layer-interface">
                  <title>interface</title>
                  <children>
                    <topics type="attached">
                      <topic id="topic-object-service-get">
                        <title>Service_Get(...)</title>
                        <children>
                          <topics type="attached">
                            <topic id="topic-dimension-error">
                              <title>error</title>
                              <children>
                                <topics type="attached">
                                  <topic id="topic-case-TC-NT-ADP-001">
                                    <title>[TC-NT-ADP-001] 空输出指针返回参数错误</title>
                                    <notes>
                                      <plain>前置条件:
- Fake service 已注册
操作步骤:
1. 以空输出指针调用公开 API
预期结果:
1. 返回参数错误
2. 不进入业务服务
优先级: P0
自动化状态: automatable
路由: test_surface=native_api; execution_target=host; runtime=embedded_linux; framework_hint=gtest

AUTOTEST_CASE_JSON_BEGIN
{"document":{"document_status":"draft","validation_mode":"draft","acceptance_eligible":false,"release_gate_eligible":false,"assumptions":["OpenHarmony 运行时仍处于试点"],"open_items":["目标设备运行时尚未部署"],"source_test_cases_path":"test_cases.yaml","source_test_cases_sha256":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"},"case":{"id":"TC-NT-ADP-001","requirement_ids":["SR-NORTH-002"],"title":"空输出指针返回参数错误","module":"north_api","layer":"interface","priority":"P0","target_object":{"type":"native_api","identifier":"Service_Get(...)"},"preconditions":["Fake service 已注册"],"actions":["以空输出指针调用公开 API"],"success_criteria":["返回参数错误","不进入业务服务"],"test_data":{},"cleanup":[],"dimensions":["error"],"routing":{"test_surface":"native_api","execution_target":"host","runtime":"embedded_linux","framework_hint":"gtest","support_status":"unknown","resolution_source":"declared"},"automation_status":"automatable","required_verification_level":"L2","automation_blockers":[],"assumptions":[],"input_order":0}}
AUTOTEST_CASE_JSON_END</plain>
                                    </notes>
                                  </topic>
                                </topics>
                              </children>
                            </topic>
                          </topics>
                        </children>
                      </topic>
                    </topics>
                  </children>
                </topic>
              </topics>
            </children>
          </topic>
        </topics>
      </children>
    </topic>
  </sheet>
</xmap-content>
```

完整最小 `meta.xml`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<meta xmlns="urn:xmind:xmap:xmlns:meta:2.0" version="2.0">
  <Creator>
    <Name>autotest-workflow</Name>
    <Version>1.0</Version>
  </Creator>
  <Create>
    <Time>2026-11-18T00:00:00Z</Time>
  </Create>
</meta>
```

完整最小 `META-INF/manifest.xml`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0">
  <file-entry full-path="content.xml" media-type="text/xml"/>
  <file-entry full-path="meta.xml" media-type="text/xml"/>
</manifest>
```

XML 中任何 `<`、`>`、`&`、引号和换行由 ElementTree 序列化并保持 UTF-8；解析器拒绝 DOCTYPE、ENTITY、额外命名空间前缀注入和未知根元素。

### 6.5 读取算法

```text
detect archive by ZIP signature and expected member names
apply archive limits and path safety
if content.json:
    parse JSON, validate root/sheet/topic shape
    traverse attached children
elif content.xml:
    reject DTD/ENTITY, parse restricted XML
    traverse topic children
else:
    contract_error

parse root AUTOTEST_DOCUMENT_JSON_BEGIN/END context
if root context missing or draft without --allow-draft:
    input_blocker

for every topic:
    detect leaf by case-id marker or required note labels
    decode AUTOTEST_CASE_ENVELOPE 1.0 first
    require document context equal to root context
    validate full case required fields and input_order
    fallback to labeled human text
    validate fields with design test_case rules
    record source member, node id and recovered_fields

if duplicate case id, missing business-required field, input_order or context mismatch:
    input_blocker or contract_error per 6.2
if conflicting duplicate marker:
    contract_error
sort by input_order, then case id for comparison
emit case_semantic_set 1.0 with document context and source hashes
```

ZIP 中出现多个 `content.json`/`content.xml`、大小写重名、绝对路径、`..` 路径、符号链接、加密条目或超出任一安全上限时立即拒绝。

### 6.6 语义比较

比较对象先规范化为 `case_semantic_set 1.0`：

- 删除 XMind 节点 ID、坐标、样式、主题、时间戳、ZIP 元数据和布局。
- `requirement_ids` 和 `dimensions` 去重并按字典序排序。
- 字符串统一 NFC、LF 换行，并去除行尾空白；不折叠正文内部空格。
- 映射按键排序；`actions`、`success_criteria`、`verification` 等数组保持顺序。
- `null` 与缺失字段视为语义相同，除非 schema 对该字段有必填要求。
- 未登记字段参与比较，并保留原结构。
- `document_status`、`validation_mode`、两个 eligibility 字段、assumptions、open_items、source test path/hash 属于语义字段，必须比较。
- source/candidate 任一 context 缺失或上下文不一致时退出 3；不能把缺失 context 视为 final。

输出 `semantic_diff 1.0` 按用例 ID 分组，记录 `missing_in_source`、`missing_in_candidate`、`changed_fields`、`added_fields`、`removed_fields`、旧值、新值和规范化路径。没有差异退出 0；业务语义漂移退出 3；结构非法或重复 ID 退出 2。

### 6.7 往返目标

- `YAML -> Zen XMind -> case_semantic_set` 与原设计的所有机器字段语义一致。
- `YAML -> legacy XMind -> case_semantic_set` 与原设计的所有机器字段语义一致。
- root context 和 case envelope 的 document status/validation mode/eligibility/assumptions/open_items/source hash 必须无损回读。
- 每条 case 的全部业务必填字段与 `input_order` 必须保留；仅 JSON/XML 语法正确不能算往返成功。
- 外部修改只改变布局或主题时无语义漂移。
- 外部修改步骤、预期、优先级、路由或移除 ID 时精确报告。

## 7. HTML 单文件投影、安全和交互

### 7.1 输出结构

`test_cases.html` 是单个 UTF-8 文件，内嵌：

- 一个 `<script type="application/json" id="autotest-data">` 数据块。
- 内联 CSS。
- 内联 JavaScript。
- 无外部图片、字体、脚本、样式、iframe、worker 或网络请求。

嵌入数据至少包含：

```yaml
document_status: draft | final
validation_mode: draft | formal
acceptance_eligible: false
release_gate_eligible: false
assumptions: []
open_items: []
source_test_cases_path: "<test_cases.yaml路径>"
source_test_cases_sha256: "<64 hex>"
project: {}
generator_version: "1.0"
test_cases: []
statistics: {}
generated_at: "<RFC3339>"
```

HTML 数据块、XMind root context、叶节点机器信封和 render manifest 的文档上下文字段必须语义一致；生成时间只显示，不参与语义比较。

### 7.2 安全算法

JSON 数据嵌入前：

1. `json.dumps` 使用 `ensure_ascii=False`。
2. 将 `<` 替换为 `\u003c`、`>` 替换为 `\u003e`、`&` 替换为 `\u0026`。
3. 将 U+2028 和 U+2029 转义为 JSON Unicode 转义。
4. 确保序列化结果不出现字面量 `</script`。

页面包含 CSP：

```text
default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';
img-src data:; connect-src 'none'; font-src 'none'; object-src 'none';
base-uri 'none'; form-action 'none'; frame-ancestors 'none'
```

所有业务文本通过 `textContent` 写入 DOM；禁止把业务文本传入 `innerHTML`、`eval`、`Function`、动态 `<script>` 或 URL 导航。CSS 类名由内部枚举映射，不直接拼接用户文本。

### 7.3 交互

- 树节点可折叠、展开，支持“全部展开/收起”。
- 搜索覆盖用例 ID、标题、被测对象、前置、步骤和预期。
- 按优先级、自动化状态、模块和层过滤。
- 选中叶节点显示完整详情；URL hash 可定位 `#case=<case_id>`。
- 键盘支持上下移动、左右展开/收起、Enter 选择、`/` 聚焦搜索、Escape 清空筛选。
- 桌面使用树 + 详情双栏；窄屏改为单栏抽屉；任何视口不得横向溢出或文本重叠。
- 交互只读，不修改原 YAML，不生成代码，不上传数据。

### 7.4 性能与可读性

- 初次载入只渲染展开路径和最多 500 个可见节点。
- 超过 500 个叶节点时使用分批渲染或虚拟滚动；详情按需渲染。
- 搜索和筛选由预建索引完成，避免每次遍历全部字符串拼接。
- 所有按钮有可访问名称和焦点样式；颜色不是状态的唯一表达。
- HTML 不得请求网络，也不得使用 `data:` 以外的外部资源。

## 8. 路由决策表与适配器接口

### 8.1 路由优先级

对每条用例按以下顺序决策：

1. 先执行 envelope/schema 校验，再校验 `target_object`、`actions`、`success_criteria`。三个业务字段缺失或为空为 `blocked/input_blocker` 退出 3；存在但类型错误或其他 schema 错误为 `contract_error` 退出 2，且 schema 错误优先。设计 schema 对这三个业务字段只在存在时校验类型，业务校验负责缺失与空值。
2. 若 `automation_status=manual`，生成 `capability_gap/manual_case`，不生成代码。
3. 若 `automation_status=blocked`，生成 `capability_gap` 并保留上游 blockers。
4. 调用所有适配器 `match`，只保留 `matched=true` 且 `confidence >= 0.60` 的候选。
5. 对匹配项使用仓库探针中的能力证据和 `required_inputs` 过滤。
6. 先按 support status 的 `ready > skeleton > unsupported > unknown` 排序；仓库证据等级优先于框架名。
7. 同一最高 support 的候选按 confidence 降序。最高分比第二名高至少 `0.10` 时唯一胜出。
8. 同一最高 support 且 confidence 差小于 `0.10` 时，只有 `framework_hint` 精确匹配其中恰好一个候选才能用它打破平局。
9. 仍不能唯一选择时生成 `blocked/ambiguous_route`，不得按 adapter ID 字典序或历史样例任意选一个。
10. 没有达到 0.60 的候选时，surface 明确不在支持表为 `unsupported`；surface 在支持域但证据不足为 `unknown/blocked`。

`confidence` 必须位于闭区间 `[0.0, 1.0]`，由适配器根据确定性证据规则产生并写入 `reason_codes`。`framework_hint` 只在上述同等级、近分平局时使用；不能覆盖 `skeleton`、`unknown` 或缺少 runner 的事实。

### 8.2 固定路由矩阵

| 测试对象 | `test_surface` | `execution_target` | 首选框架/runner | 依赖模式 | 仓库条件 |
|---|---|---|---|---|---|
| 串口、Shell、系统行为 | `scenario`/`cli` | `device` | pytest + 项目设备 fixture | `real` | pytest 配置、fixture、设备命令入口 |
| Native adapter 白盒 | `native_api` | `host` | GTest + `fw_gtest_driver` | `fake/gmock/wrap` | 公开头、库、构建与样本 |
| Native 公开接口 | `native_api` | `device` | GTest + on-target driver | `real` | 交叉构建、runner、设备证据 |
| Native 北向接口，小型系统 | `native_api` | `device` | CppTestLite + xDevice | `real` | 运行时、xDevice 配置、样本 |
| 纯 JS Wrapper | `js_api` | `host` | `node_js_adapter` + Node test/Jest 辅助 | `module_stub/fake` | JS 项目入口、wrapper 源码、测试宿主 |
| JS Binding/JSI/NAPI | `js_api` | `host` | `js_binding_host_adapter` + 目标运行时测试宿主 | `fake` | Binding 宿主、binding 入口和可观测错误契约 |
| JS 北向接口，小型系统 | `js_api` | `device` | jsunit_lite + 外部完成门 + xDevice | `real` | 运行时、完成信号、设备 |
| ArkTS API | `js_api` | `device` | `arkts_adapter` + Hypium/arkxtest + xDevice | `real` | 标准系统运行时、API runner、样本 |
| 通用 App/嵌入式 UI | `ui` | `device` | UITest/Appium/图像后端 | `real` | 框架、样本、驱动、设备 |
| 鸿蒙 UI | `ui` | `device` | `hypium_ui_adapter` + Hypium/UiDriver + hdc | `real` | 标准系统与设备 |
| JS/Native 一致性 | `cross_contract` | 由 `routes_by_side` 分别给出 | 共享向量 + `js`/`native` 两个 driver + pytest 比较 | 每侧分别 `real/fake/module_stub/gmock/wrap` | 两侧都 ready；任一侧未执行则比较为 `not_run` |
| 多接口业务场景 | `scenario` | `device` | 项目实际 runner + pytest 编排 | `real/controlled_fault` | 所有组成能力 ready 或显式缺口 |

### 8.3 适配器统一签名

每个适配器模块导出无状态对象，并严格实现：

```python
match(case: dict, repository: dict) -> dict
probe(repository: dict) -> dict
required_inputs(case: dict) -> list[dict]
implementation_rules() -> dict
verification_plan(case: dict) -> list[dict]
normalize_result(raw: dict) -> dict
```

参数语义：

- `match` 的 `case` 是未经改写的 design case，`repository` 是基础仓库事实快照。
- `probe` 的 `repository` 包含路径、Git、allowlist 文件清单和已脱敏证据；不得读取任意额外秘密。
- `required_inputs` 的 `case` 是未经改写的 design case。
- `verification_plan` 的 `case` 是只读执行上下文：`{"case": 原始用例, "route_kind": "single|dual", "route": 单侧路由或null, "routes_by_side": 双侧路由或null, "comparison": 比较元数据或null, "capability": 探针能力项, "repository": 仓库事实快照}`。
- `normalize_result` 的 `raw` 至少包含执行上下文、argv、cwd、退出码、时间、stdout/stderr 证据路径和 adapter 原始分类。

`match` 返回：

```yaml
schema_version: "1.0"
adapter_id: "<稳定ID>"
matched: true | false
confidence: 0.0
reason_codes: []
evidence_refs: []
required_probe_sections: []
```

`probe` 返回适配器能力项，字段与 `repository_probe.capabilities[]` 一致。探针只读；不得修改仓库、安装依赖、执行构建或连接设备。

`required_inputs` 返回：

```yaml
- code: "missing_runtime"
  field: "capability.runtime_evidence"
  message: "<可操作描述>"
  blocking: true
```

`implementation_rules` 固定返回：

```yaml
schema_version: "1.0"
adapter_id: "<稳定ID>"
target_roots: []
allowed_extensions: []
template_ids: []
fixture_ids: []
config_files: []
required_capabilities: []
golden_sample_patterns: []
forbidden_actions: []
max_files_per_case: 20
```

字段要求：

- 所有列表字段为非空字符串数组，可为空；`max_files_per_case` 必须是 `[1, 200]` 的整数。
- `target_roots` 必须是仓库相对路径；`forbidden_actions` 至少禁止复制凭据、修改无关文件、无授权外部动作和 shell 拼接。
- `required_capabilities` 引用 `repository_probe.capabilities[]` 中真实存在的字段名，不引用未建模的聚合对象。

`verification_plan` 返回有序步骤：

```yaml
- step_id: "L2-collect"
  level: L2
  argv: ["python", "-m", "pytest", "--collect-only"]
  cwd: "<相对仓库路径>"
  timeout_seconds: 300
  preconditions: []
  artifacts: ["junit.xml"]
  env:
    PYTHONDONTWRITEBYTECODE: "1"
  on_missing: blocked
```

`timeout_seconds` 的闭区间为 `[1, 300]`；`artifacts` 必须位于 run 输出目录，`env` 只允许白名单键。

`normalize_result` 返回 `adapter_result 1.0`：

```yaml
schema_version: "1.0"
adapter_id: "<稳定ID>"
case_id: "<ID>"
contract_id: "<契约ID>"
vector_id: "<向量ID>"
side: single | js | native
attempt: 1
result_id: "VR-<sha24(case_id,contract_id,vector_id,side,level,attempt)>"
route_kind: single | dual
level: L0 | L1 | L2 | L3
command: []
cwd: "<run输出目录内的执行目录>"
exit_code: 0
started_at: "<RFC3339>"
finished_at: "<RFC3339>"
verdict: passed | product_failed | test_failed | infrastructure_failed | blocked | not_run
failure_class: "<允许值或null>"
reason_code: "<not_run/blocked原因或null>"
stdout_path: "<run相对路径或null>"
stderr_path: "<run相对路径或null>"
xml_path: "<run相对路径或null>"
attachments: []
expected: "<脱敏期望>"
observed: "<脱敏观察>"
source_revision: "<SHA>"
environment_fingerprint: "<SHA256>"
device_id_masked: "<脱敏ID或null>"
retry_count: 0
evidence_refs: []
```

`adapter_result.failure_class` 与 `verification_report` 使用同一枚举；`not_run` 必须 `failure_class=null` 且 `reason_code` 非空。适配器无法分类时输出 `infrastructure_failed/unknown` 或 `blocked`，并保留 raw 证据引用，不得把非零退出码直接解释为产品失败。

`result_id` 必须唯一；唯一键至少为 `(case_id, contract_id, vector_id, side, level, attempt)`，`attempt` 为 `[1, 100]` 的整数。单侧用例使用 `side=single`。同一 case 的不同 vector、不同 side 或 retry attempt 不得复用 result ID。

### 8.4 JS/Native 跨入口一致性

共享向量固定字段：

```yaml
contract_id: "<ID>"
vector_id: "<ID>"
api_id: "<ID>"
input: {}
expected_semantics:
  business_outcome: success | failure
  error_category: "<稳定类别>"
  key_data: {}
  defaults: {}
  state_change: {}
  async_final_result: {}
error_category: "<稳定类别或none>"
normalizer_version: "1.0"
```

比较规则：

- 同一 case 可以声明一个或多个 `(contract_id, vector_id)`；每个 vector 都必须从 `routes_by_side.js` 和 `routes_by_side.native` 分别取得同键、同 side 的 result ID，禁止跨 vector 配对。
- `adapter_result`、`verification_report.results` 和 `verification_report.comparisons` 都必须携带 `contract_id`、`vector_id`、`side`；`side` 只允许 `js`、`native`、`single`。
- `result_id` 唯一性至少由 `(case_id, contract_id, vector_id, side, level, attempt)` 决定，并建议实现为 `VR-` + 该规范元组 SHA-256 的前 24 位；禁止仅由 case ID 或自增序号生成。
- `verification_report.comparisons[]` 以 `(case_id, contract_id, vector_id)` 唯一定位比较项，记录 `result_ids_by_side`；重复键、缺侧或跨 vector 引用退出 2。
- 只有 JS 和 Native 两侧都有有效 `passed` 或可比较的失败结果时才计算一致性。
- 任一侧 `not_run`、`blocked` 或 `infrastructure_failed` 时，一致性结果为 `not_run`，原因引用对应 result ID。
- 两侧对象结构可以不同，但业务成功/失败、错误类别、关键数据、默认值、状态变化和异步最终结果必须一致。
- 框架专有错误字符串不直接比较；先经 normalizer 映射。
- `test_failed` 不得被当成产品不一致；必须单独报告。

## 9. 仓库探测 ready/skeleton/unsupported/unknown 判定

### 9.1 路径选择

按以下顺序解析，每一步都记录请求值和实际采用值：

1. CLI `--repository`。
2. `solution_interface.project.repository` 或 run 中已确认路径。
3. 当前工作区中满足至少一个适配器指纹的目录。
4. 已验证存在的候选路径。

只存在一个高置信候选时可采用；多个候选并发满足时返回 `evidence_insufficient` 并要求明确路径。历史绝对路径只作为候选，不能直接采用。

### 9.2 证据采集

- Git：通过 argv 执行只读 `rev-parse`、`branch --show-current`、`status --porcelain=v1`、`remote get-url`；远端保存脱敏值。
- 文件：按适配器 allowlist 查找配置、源码入口、模板、黄金样本、构建文件和 runner 脚本。
- 内容：只读取达到证据所需的文本片段，记录相对路径、SHA-256、大小和脱敏摘要。
- 排除：`.git` 内部对象、凭据文件、密钥、海量二进制、依赖缓存和无关 home 目录。
- 所有状态都附至少一个证据或错误；禁止只有文字结论。

### 9.3 状态判定

| 状态 | 判定 |
|---|---|
| `ready` | 同一能力同时存在实现证据、1-2 个黄金样本和可识别执行入口；所需运行时/设备入口存在；无冲突证据 |
| `skeleton` | 存在目录、README、空模板或初始化工程，但实现/样本/执行入口至少一项缺失 |
| `unsupported` | 用例声明的 surface/runtime 不在已声明适配器支持表，或产品/仓库明确声明该能力不存在；必须有声明证据 |
| `unknown` | 仓库路径不可读、Git/文件读取失败、权限阻断、证据超过上限、关键证据冲突或无法区分 skeleton 与不支持 |

判定规则：

- 只有 README 或目录名时强制定为 `skeleton`，不得升级为 ready。
- 找不到某个文件本身不等于 unsupported；若无法证明“不支持”，归为 skeleton 或 unknown。
- 多个适配器给出互斥能力结论时，聚合状态为 `unknown` 并记录全部冲突证据。
- 设备未连接不会把 Host 能力降为 skeleton；设备类 L3 能力可标 `blocked`，但静态路由证据仍保留。
- `probe_repository.py` 的静态结论不是 L2 执行证明；最终报告必须写明“入口可识别，未执行”或实际验证级别。

### 9.4 聚合

`repository_probe.capabilities` 按 adapter ID 独立保存，不生成不可追溯的总分。路由只读取与当前用例相关的 capability。项目的总体缺失清单由各 capability 的 `missing` 和 `conflicting` 合并生成。

probe 固定记录 `adapter_registry_version`、参与 adapter 的 ID/version，以及 source design/test_cases 哈希。route 必须要求这些值与当前 registry 和实际输入完全一致；任何漂移都退出 2，并把 `REPOSITORY_PROBE` 及下游标记为失效，不得复用旧 ready 证据。

## 10. `workflow_run` 状态机、哈希和 resume 失效传播

`run_id` 格式固定为 `RUN-<UTC-yyyyMMddTHHmmssZ>-<project-slug>-<8 lowercase hex>`；随机后缀只在创建 run 时生成一次，后续 resume 继续沿用。`project-slug` 只保留 ASCII 字母、数字和连字符，最长 32 个字符。`created_at` 创建后不变，`updated_at` 每次原子写更新。

### 10.1 `workflow_run 1.0` 结构

除 SE 规格字段外，固定以下对象：

| 字段 | 结构 |
|---|---|
| `document_status` / `validation_mode` | `draft|final` / `draft|formal`；run 自身的 draft context |
| `acceptance_eligible` / `release_gate_eligible` | draft 时固定 `false/false` |
| `assumptions` / `open_items` | run 顶层完整保留，不因阶段推进丢失 |
| `project` | `{name, type, requirement_baseline, repository_candidates[], selected_repository}` |
| `source_control` | `{revision, captured_at, dirty}`；revision 为 record-stage 写入时的当前 Git HEAD |
| `summary` | `{current_stage, resume_from, validation_mode, acceptance_eligible, release_gate_eligible, eligibility_gate, stage_counts}` |
| `source_files[]` | `{source_id, path, file_sha256, read_status, captured_at}`；`read_status=readable|missing|unreadable` |
| `stages[]` | `{name, status, attempt, actor, started_at, finished_at, input_hashes[], output_hashes[], message, history[]}` |
| `reviews[]` | `{review_id, stage, reviewer, status, findings[], conditions[], evidence[], reviewed_at}` |
| `agents[]` | `{role, agent_id, model_request, reasoning_effort, task_ref, write_scope[], spawned_at}` |
| `artifacts[]` | `{artifact_id, type, source_path, path, sha256, source_sha256, semantic_sha256, source_stage, status, supersedes, source_test_cases_path, source_test_cases_sha256, document_status, validation_mode, acceptance_eligible, release_gate_eligible, assumptions, open_items}` |
| `errors[]` | `error_record 1.0`；解决时追加 `resolution`，不删除原错误 |

`source_control`、artifact 的 source/run 双路径字段和 `eligibility_gate` 的 source/run 双 hash 字段是对 `workflow_run 1.0` 的兼容可选扩展；仍使用同一主契约版本，不改变六主契约版本链。

`summary.validation_mode` 只允许 `formal`、`draft`。`pre-start` 持久对象可以保留纯创建状态：

```yaml
current_stage: null
resume_from: null
validation_mode: formal | draft
acceptance_eligible: false
release_gate_eligible: false
eligibility_gate:
  acceptance_eligible: false
  release_gate_eligible: false
  acceptance_matrix_artifact_id: null
  acceptance_matrix_source_path: null
  acceptance_matrix_run_path: null
  acceptance_matrix_source_sha256: null
  acceptance_matrix_run_sha256: null
  verification_report_artifact_id: null
  verification_report_sha256: null
  test_review_id: null
  se_review_evidence_artifact_id: null
  se_review_evidence_source_path: null
  se_review_evidence_run_path: null
  se_review_evidence_source_sha256: null
  se_review_evidence_run_sha256: null
  se_review_id: null
  release_authorization_artifact_id: null
  release_authorization_source_path: null
  release_authorization_run_path: null
  release_authorization_source_sha256: null
  release_authorization_run_sha256: null
  release_approver: null
  acceptance_blocking_reasons: ["formal_gate_not_evaluated"]
  release_blocking_reasons: ["acceptance_not_eligible", "release_authorization_missing"]
stage_counts:
  pending: 12
  in_progress: 0
  blocked: 0
  ready_for_review: 0
  approved: 0
  failed: 0
  completed: 0
  skipped: 0
```

`pre-start` 只允许用于 preflight/dry-run 说明；它不能作为 `autotest_workflow.py design` 的成功返回值。

`design` 成功启动 INTAKE 后返回的 `summary` 固定为：

```yaml
current_stage: "INTAKE"
resume_from: null
validation_mode: formal | draft
acceptance_eligible: false
release_gate_eligible: false
eligibility_gate:
  acceptance_eligible: false
  release_gate_eligible: false
  acceptance_matrix_artifact_id: null
  acceptance_matrix_source_path: null
  acceptance_matrix_run_path: null
  acceptance_matrix_source_sha256: null
  acceptance_matrix_run_sha256: null
  verification_report_artifact_id: null
  verification_report_sha256: null
  test_review_id: null
  se_review_evidence_artifact_id: null
  se_review_evidence_source_path: null
  se_review_evidence_run_path: null
  se_review_evidence_source_sha256: null
  se_review_evidence_run_sha256: null
  se_review_id: null
  release_authorization_artifact_id: null
  release_authorization_source_path: null
  release_authorization_run_path: null
  release_authorization_source_sha256: null
  release_authorization_run_sha256: null
  release_approver: null
  acceptance_blocking_reasons: ["formal_gate_not_evaluated"]
  release_blocking_reasons: ["acceptance_not_eligible", "release_authorization_missing"]
stage_counts:
  pending: 11
  in_progress: 1
  blocked: 0
  ready_for_review: 0
  approved: 0
  failed: 0
  completed: 0
  skipped: 0
```

该状态对应 run 总体 `status=in_progress`；`pre-start` 对应总体 `status=pending`。二者不得混用。

`design`/`implement` 的 `--allow-draft` 决定初始 `validation_mode`；一旦创建，resume 不得把 draft 静默升级为 formal，必须新建正式 run 或重新走完整设计门禁。只有 `validation_mode=formal` 且全部正式门禁完成时，`acceptance_eligible` 和 `release_gate_eligible` 才可为 true。

`autotest_workflow.py design` 可以原子执行“创建全部 pending run + 将 INTAKE 置为 in_progress”两步，但不得在同一次调用把 STRATEGY 或任何下游阶段标记完成。若只创建 run 而不开始 intake，则总体 status 必须为 `pending`；成功设计启动必须是 `pending=11, in_progress=1`。

`reviews[].status` 允许 `approved`、`approved_with_conditions`、`approved_for_draft_validation`、`changes_requested`。`approved_with_conditions` 在所有 conditions 关闭前不能放行阶段；`approved_for_draft_validation` 只能放行草稿 pilot，不能放行正式验收或发布。

`summary.eligibility_gate` 固定为：

```yaml
acceptance_eligible: false
release_gate_eligible: false
acceptance_matrix_artifact_id: null
acceptance_matrix_source_path: null
acceptance_matrix_run_path: null
acceptance_matrix_source_sha256: null
acceptance_matrix_run_sha256: null
verification_report_artifact_id: null
verification_report_sha256: null
test_review_id: null
se_review_evidence_artifact_id: null
se_review_evidence_source_path: null
se_review_evidence_run_path: null
se_review_evidence_source_sha256: null
se_review_evidence_run_sha256: null
se_review_id: null
release_authorization_artifact_id: null
release_authorization_source_path: null
release_authorization_run_path: null
release_authorization_source_sha256: null
release_authorization_run_sha256: null
release_approver: null
acceptance_blocking_reasons: ["formal_gate_not_evaluated"]
release_blocking_reasons: ["acceptance_not_eligible", "release_authorization_missing"]
```

### 10.1.1 Formal eligibility 门禁

`acceptance_eligible=true` 只有在同一次 `acceptance_gate` workflow event 中被以下全部条件共同满足时才允许：

1. run 的 `document_status=final`、`validation_mode=formal`。
2. `INTAKE` 到 `TEST_REVIEW` 的所有必需阶段均为 `completed`；implement 入口的四个 skipped 阶段只有在 entry basis、源哈希和 DESIGN_REVIEW approval 全部有效时才视为满足。
3. 仅针对 automated scope 的必需 verification result 已完成；这些结果不得为 `not_run`、`blocked`、`test_failed` 或 `infrastructure_failed`。manual/accepted_exclusion case 不要求也不得伪造自动化 verification result。
4. 当前 run 的 `evidence/acceptance-matrix.json` 遵循 `acceptance-matrix 1.0`，`run_id` 和 source design/test hash 匹配；`case_scopes[]` 与 design case ID 集合精确相等且无重复。
5. 每个 case 的 `acceptance_mode` 与 design `automation_status` 精确对应；所有 scope 的 `requirement_refs` 精确等于 design `requirement_ids`，traceability-exclusion case 的 reason 与 design 完全一致；空 requirement_refs 仅在 design 的 requirement_ids 为空且 exclusion reason 精确匹配时合法。
6. `items[]` 仅覆盖 automated scope，并满足第 4.11 节 passed/case/level/evidence 集合校验；所有 automated case 有满足最低级别的 passed result，not_run 不得通过。`uncovered_acceptance_items=[]`。
7. `manual_acceptance_items[]` 与 manual scope 一一对应，status=passed，reviewer 是注册 run agent，evidence_path/hash/reviewed_at 有效且登记为 `manual_acceptance_evidence` run artifact；不得把人工证据映射成 verification result。
8. `blocked` scope 均为 accepted_exclusion，reason/owner 非空，exclusion_review_id 解析到同 run 的有效 SE review evidence 且 decision=approved；未批准时保持 false，不能用 not_run 或 passed 替代。
9. run、errors、reviews 和 open_items 中没有 open blocker。
10. `TEST_REVIEW` review decision 为 `approved`。
11. source review evidence 的 run copy 遵循 `review-evidence 1.0`，reviewer_role=SE、reviewer_session_id 直接等于 run 中 SE `agent_id`、source_revision=run.source_control.revision、decision=approved、open_blockers=[]、reviewed artifacts hash 与当前 active artifacts 一致、run_id 匹配，且 previous_review_id 链完整可追溯。

`release_gate_eligible=true` 还必须额外满足：

1. `acceptance_eligible=true`。
2. 存在独立 `docs/reviews/release-authorization-<run_id>.json` 的 `authorization 1.0` artifact 及其 run archive，`artifact_id=ART-RELEASE-AUTHORIZATION`、`action=release_gate`、target 指向当前 run、未过期。
3. authorization 记录指定 `release_approver`，且与 release event 中的 `release_approver` 一致。
4. 只有 `event_type=release_gate` 的 workflow event 可以置为 true。

`acceptance_gate` 的 stage 固定为 `TEST_REVIEW`；`release_gate` 的 stage 固定为 `DELIVERY`。两类 event 只计算/修改 eligibility 和对应 review/delivery 状态，不能跳过缺失阶段或补造 evidence。

任何条件未满足、证据哈希变化、新增 blocker 或下游失效都会把两个 flags 重算为 false。普通 `stage_transition` event 中携带 true 时退出 3；任何 Agent 自报字段不能代替上述 evidence refs。

`artifacts[].status` 允许 `active`、`superseded`、`quarantined`。路径必须相对 run 目录；输入源文件可以通过 `source_files` 保存 run 外部的只读路径，但不能把敏感内容复制进 run。

`agents[].model_request` 只记录请求值，不能证明实际路由模型或额度；需要模型证据时以会话和路由日志为准。

### 10.2 阶段与依赖

| 顺序 | Stage | 依赖 |
|---:|---|---|
| 1 | `INTAKE` | 输入文件 |
| 2 | `STRATEGY` | `INTAKE` |
| 3 | `SOLUTION` | `STRATEGY` |
| 4 | `CASE_DESIGN` | `SOLUTION` |
| 5 | `DESIGN_REVIEW` | `CASE_DESIGN` |
| 6 | `REPOSITORY_PROBE` | `DESIGN_REVIEW` |
| 7 | `ROUTE_REVIEW` | `REPOSITORY_PROBE` + route decision |
| 8 | `IMPLEMENTATION` | `ROUTE_REVIEW` |
| 9 | `IMPLEMENTATION_REVIEW` | `IMPLEMENTATION` |
| 10 | `VERIFICATION` | `IMPLEMENTATION_REVIEW` |
| 11 | `TEST_REVIEW` | `VERIFICATION` |
| 12 | `ITERATION` 或 `DELIVERY` | `TEST_REVIEW` |

`implement` 模式可从已有 `design_interface 1.0` 进入，但只能跳过 `INTAKE`、`STRATEGY`、`SOLUTION`、`CASE_DESIGN` 四个阶段。每个 skip 记录 `entry_basis_artifact_id`、哈希、原因和 `test_cases.yaml` 源哈希；`DESIGN_REVIEW` 必须保留并显式执行。

`DESIGN_REVIEW` 放行必须引用 `design_review_evidence` artifact，至少含：

```yaml
review_id: "REVIEW-DESIGN-<run>"
reviewer: "SE"
status: approved | approved_for_draft_validation
design_sha256: "<design_interface.yaml SHA256>"
source_test_cases_sha256: "<test_cases.yaml SHA256>"
reviewed_at: "<RFC3339>"
open_blockers: []
evidence: []
scope: formal | draft_validation
```

`formal` run 只接受 `status=approved` 且 `scope=formal`；`draft` run 接受 `approved_for_draft_validation` 且 `scope=draft_validation`。缺少 evidence、哈希不匹配或 blocker 非空时，`REPOSITORY_PROBE` 及全部下游保持 pending/blocked。

### 10.3 阶段状态迁移

```text
pending -> in_progress | skipped
in_progress -> ready_for_review | blocked | failed
ready_for_review -> approved | blocked | failed
approved -> completed
blocked -> pending | in_progress | failed
failed -> in_progress
completed -> pending       仅由 invalidation 产生，并追加 history
skipped -> pending         仅由 invalidation 或明确入口变更产生
```

禁止 `pending -> approved`、`in_progress -> completed`、`failed -> completed` 和删除历史后重新开始。每次迁移追加：

```yaml
at: "<RFC3339>"
actor: "<role或agent id>"
from: "<状态>"
to: "<状态>"
input_hash: "<SHA-256>"
output_hash: "<SHA-256或null>"
message: "<脱敏消息>"
```

总体 `status` 规则：

- 所有阶段均为 `pending` 且尚未开始执行时，总体为 `pending`。
- 任一活动阶段 `in_progress` 或 `ready_for_review` 时，总体上为 `in_progress`。
- 无活动阶段但存在 `blocked` 时，总体为 `blocked`。
- 无活动阶段但存在 `failed` 且没有可立即重试状态时，总体为 `failed`。
- 所有阶段均为 `completed` 或 `skipped` 时，总体为 `completed`。

阶段推进只能通过 `autotest_workflow.py record-stage --run <run> --event <event> --output <new-run>`。该命令验证 `workflow_event 1.0`，计算实际 artifact 哈希，原子追加：

- 一条合法 transition；
- 一个或多个 artifact 登记；
- 可选 review 记录；
- 重算后的 `summary.stage_counts`、`current_stage`、总体 status 和 `summary.eligibility_gate`。

CLI 每次输出新的 run 文件，不原地改写。其他脚本不得直接编辑 `stages[]`、`reviews[]` 或 `artifacts[]`。

`workflow_event.event_type` 只允许 `stage_transition`、`acceptance_gate`、`release_gate`。`stage_transition` 不得直接提高 eligibility；`acceptance_gate` 按第 10.1.1 节验证 acceptance matrix、verification report、TEST_REVIEW 和 SE review evidence；`release_gate` 还必须验证独立 release authorization 和指定 release approver。任一条件未满足时退出 3，且 flags 保持或回落为 false。

### 10.4 哈希

使用三类哈希：

1. `file_sha256`：原始字节 SHA-256，用于固定输入和证据文件。
2. `semantic_sha256`：规范化契约数据的 SHA-256，用于 1.0/1.1 等价比较。
3. `dependency_sha256`：按构件 ID 排序后对 `artifact_id + semantic_sha256 + schema_version + producer_version + adapter_registry_version` 做规范 JSON 哈希。

时间戳、绝对输出路径、日志文本、ZIP 二进制和格式空白默认不参与语义哈希。仓库相关阶段额外包含：

- `git_head`
- `status_digest`
- 使用到的适配器 ID 和版本
- 探针证据 ID 集合

### 10.5 恢复算法

```text
read run with workflow_run 1.0
verify current contract major versions
verify output path differs from input path
recompute source_files file_sha256
recompute existing stage input dependency_sha256
recompute repository HEAD/status digest when required
find earliest stage whose:
    input hash differs
    status is blocked/failed and repair declares it ready
    schema/skill/script/adapter version is incompatible or changed

when a stage is invalidated:
    append old status, outputs and hashes to stage.history
    set stage.status = pending
    append superseded marker to prior artifacts
    set every downstream stage to pending
    mark downstream ready_for_review/approved/completed outputs superseded
    preserve all prior evidence files unchanged
    set summary.resume_from = earliest stage
    force summary.acceptance_eligible = false
    force summary.release_gate_eligible = false

if only failed step has retryable infrastructure evidence:
    clear retry gate only when repair_manifest binds the exact run_id/error_ids
    and 0 <= retry_count < max_retries(2)
    and repaired evidence satisfies the original error's required_action
else if content changed:
    resume from earliest changed input
else:
    return no-op resume plan

write new run artifact atomically
never overwrite the input run in place
```

`repair_manifest 1.0` 是两个 resume CLI 唯一的重试/修复输入：

- `--repair-manifest` 在两个入口中均为可选。
- 未提供时只允许基于输入哈希变化传播失效或生成 no-op plan；不能清除 failed/blocked。
- 每个 repair 必须绑定当前 `run_id` 和非空 `error_ids`；任一 ID 不存在、已 resolved、跨 run 或不可重试时退出 3。
- `retry_count` 为已经执行的 retry 次数，闭区间 `[0, 2]`；`max_retries` 固定为 `2`。达到上限后不得再次重试。
- `resolved=true` 必须有 run 目录内证据路径和关闭说明；原错误保留并追加 resolution。

### 10.6 失效传播表

| 变化 | 最早失效阶段 | 下游影响 |
|---|---|---|
| 需求、范围或 KPI 变化 | `INTAKE` 或 `STRATEGY` | 全部 |
| strategy interface 变化 | `SOLUTION` | 全部 |
| solution interface 变化 | `CASE_DESIGN` | 全部 |
| `test_cases.yaml` 变化 | `CASE_DESIGN` | 重新生成下游 `design_interface.test_cases` 快照、脑图、路由、实现、验证 |
| `design_interface.test_cases` 与源 `test_cases.yaml` 的哈希或语义不一致 | `CASE_DESIGN` | 阻断 DESIGN_REVIEW 及全部下游 |
| 只改变 XMind 布局 | 无 | 无语义失效；重新记录展示产物哈希 |
| 路由 schema、adapter registry 或仓库 HEAD 变化 | `REPOSITORY_PROBE` 或 `ROUTE_REVIEW` | 路由、实现、L0-L2、L3 证据关联 |
| route decision 变化 | `IMPLEMENTATION` | 实现、验证 |
| 实现文件或配置变化 | `IMPLEMENTATION_REVIEW` | 验证、测试评审 |
| 验证脚本、工具链或环境指纹变化 | `VERIFICATION` | 验证、测试评审 |
| 设备固件/镜像变化 | `VERIFICATION` | 仅相关设备结果 |

任何失效传播都先关闭 formal eligibility flags；重新满足第 10.1.1 节全部条件后，只能由新的 acceptance/release gate event 重新打开。

`resume` 不自动执行阶段；它生成可验证的 `resume_plan 1.0` 和新 run 文件。真正的阶段执行仍由 `autotest_workflow.py` 或 Agent 在门禁允许后进行。

统一入口允许显式 `--run`，或从一个显式 `--run-root` 中选择 `updated_at` 最新的未完成 run。存在同时间、不可读或多个无法消歧的候选时返回 `evidence_insufficient`，不得按目录名猜测。

`resume_workflow.py` 和统一入口的 `resume` 默认拒绝 `validation_mode=draft` 的 run；显式 `--allow-draft` 才可恢复，且输出 plan/run 继续固定 `validation_mode=draft`、`acceptance_eligible=false`、`release_gate_eligible=false`。

## 11. CLI 参数、退出码、输入输出和异常

完整逐命令接口见 `docs/architecture/interface-control.md`。所有命令遵守以下公共规则：

- 除 `--help/-h` 外，stdout 只输出一个 `cli_result 1.0` JSON；`--help/-h` 是唯一纯文本 stdout 例外，要求 stderr 为空、退出 0、不校验其它必选参数。
- 成功和可预期失败均给出稳定 `error_id`、`type`、`stage`、`case_id`、`required_action`、`retryable` 和 `owner`。
- 输出文件使用同目录临时文件 + fsync + 原子替换。
- 已有输出默认拒绝覆盖，除非命令明确提供 `--force`。
- 参数优先使用 argv 数组；任何仓库命令不得经 shell 拼接。
- 所有整数参数使用 ICD 第 2.9 节的闭区间；零、负值、越界、重复单值参数或冲突组合统一退出 2。
- `document_status=draft` 默认阻断 validate、normalize、render、read、compare、probe、route、resume、verify、workflow design/implement/resume 和 record-stage；每个命令显式 `--allow-draft` 才可继续。
- 一个 `--allow-draft` 覆盖该命令全部输入、run、event 和引用 artifact；不存在 render/read 预览例外或 run-bound 隐式继承。

公共退出码：

| 退出码 | 含义 |
|---:|---|
| 0 | 命令完成；显式 `capability_gap` 或声明式 `not_run` 不等同于执行通过 |
| 1 | 未预期内部错误 |
| 2 | 输入、schema、版本、YAML/JSON/XML/ZIP 格式或契约错误 |
| 3 | 被测对象、动作、成功判据、ID 或语义输入阻断 |
| 4 | 仓库证据不足、能力/资源不可用、路由歧义或 requested 验证级别不可达 |
| 5 | 路径穿越、ZIP/XML/HTML 安全、命令注入或敏感数据保护失败 |
| 6 | 需要烧录、正式 CI、设备租约、破坏性操作或其他外部授权 |
| 7 | 验证已实际完成，但存在 `product_failed`、`test_failed`、`infrastructure_failed`、`blocked` 或不允许的 `not_run` |

多个错误同时存在时：schema/安全错误优先阻止产物写入；否则优先退出 3，再 4，再 6，再 7。命令的具体允许集合在 ICD 中固定。

所有 CLI（包括 `autotest_workflow.py record-stage`、安装和安装检查命令）均提供 `--help/-h`。帮助文本与 ICD 参数一致；help 不带 JSON envelope 或输出文件副作用。

## 12. 日志脱敏、ZIP/路径/命令安全

### 12.1 信任边界

不可信输入包括 YAML、JSON、XMind ZIP、XML、仓库文件名、命令输出、设备日志、外部描述文本和 URL。不可信输入不得进入 shell、HTML raw sink、文件系统路径拼接或动态 import。

### 12.2 路径安全

- 所有读取先 `resolve(strict=True)` 或捕获明确的不可读错误。
- 读取必须显式指定允许根；证据引用保存相对路径。
- 写入根为命令的 `--output-dir` 或 `--output` 父目录；不跟随指向根外的符号链接。
- 拒绝绝对 ZIP 成员、盘符、UNC、`..`、反斜杠归一化后的逃逸、NUL 和大小写冲突重名。
- 不在测试仓库内创建临时文件、缓存、日志或 lock；每次执行的输出目录必须由调用方指定。
- 删除不属于本流程。恢复只把旧产物标为 superseded，不删除证据。

### 12.3 ZIP/XML 安全

- 只读取内存中的成员，不先解压到磁盘。
- 拒绝加密、符号链接、异常设备、重复成员、超出上限的成员数和总解压大小。
- XML 拒绝 DOCTYPE、实体声明、外部实体和超深树；只允许 ElementTree 的普通元素与属性。
- 解析失败、编码错误和被截断归档均为 `contract_error`，不得尝试猜测内容。

### 12.4 命令安全

- 验证执行计划以 `argv: list[str]` 为唯一可执行输入。
- `subprocess` 使用 `shell=False`、显式 `cwd`、环境白名单、超时和 stdout/stderr 字节上限。
- 不接受拼接后的展示字符串作为命令。
- Python 语法验证使用 `py_compile.compile(source, cfile=<run-dir>/pyc/<name>.pyc, doraise=True)`，并设置 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPYCACHEPREFIX=<run-dir>/pycache`；执行前后检查源树无新增 pyc/`__pycache__`。
- 需要设备、烧录、正式 CI 或远端写的 argv 在执行前要求 `authorization 1.0`；授权记录用户、动作、目标、有效期和引用，不保存秘密。
- 退出码不得被重试覆盖；基础设施重试次数最多 2 次且必须记录每次结果。

### 12.5 脱敏

按字段名优先、模式兜底：

- 精确秘密字段名 `password`、`passwd`、`token`、`secret`、`psk`、`api_key`、`cookie`、`private_key`、`access_key`、HTTP header `authorization` 整体替换；大小写归一化后精确匹配。
- `authorization_id`、`authorization_ref`、`review_id`、`granted_by` 是追踪标识，不因包含 `authorization` 子串被脱敏；仍按普通标识长度和字符规则校验。
- 高置信模式覆盖 `Bearer`、常见密钥前缀、连接串用户名密码和 URL basic auth。
- IMEI/SN/设备标识只保留最后 4 位；IP、串口和设备 ID 按项目规则保留可区分部分。
- 原始 stdout/stderr 在落盘前流式脱敏；若无法证明脱敏，则不写入附件，只保留哈希和错误说明。
- 日志禁止记录完整环境变量、凭据文件内容、完整配置和远端带凭据 URL。
- 错误消息和 CLI JSON 同样经过脱敏，不以 stderr 作为绕过通道。
- 结构化 diff 在语义比较完成后单独脱敏：每个展示值最多 2,048 个字符，超出时保留前 1,024 和后 1,024 字符、`truncated=true`，并记录完整值的 SHA-256；命中秘密字段时只保留不可逆指纹。

### 12.6 HTML 安全

- 数据只用 JSON 嵌入和 `textContent` 渲染。
- CSP 禁止网络、frame、object、form 和外部字体。
- 代码不使用第三方 CDN、远程图片或动态加载。
- 生成后静态扫描 `src=`、`href=`、`url(`、`fetch(`、`XMLHttpRequest`、`WebSocket` 和 `EventSource` 的外部引用；扫描不是浏览器行为验证的替代。

### 12.7 外部动作矩阵

| 动作 | 默认 | 所需授权 |
|---|---|---|
| 读取显式仓库、哈希、生成 run 产物 | 允许 | 无 |
| 编译、collect、Host 测试 | 由 `verify_implementation.py --execute` 控制 | 调用方明确执行 |
| 设备连接、上板执行 | 禁止 | 当次授权和环境证据 |
| 烧录、复位、租约变化 | 禁止 | 当次明确授权 |
| 正式 CI、远端推送、PR | 禁止 | 当次明确授权 |
| 破坏性异常测试 | 禁止 | 当次明确授权和恢复计划 |

## 13. 性能、资源上限和大用例集处理

### 13.1 默认上限

| 资源 | 默认上限 | 超限行为 |
|---|---:|---|
| YAML/JSON 输入 | 64 MiB | `contract_error` |
| `test_cases` 数量 | 20,000 | 拒绝全量生成并报告建议分片 |
| XMind 压缩包 | 100 MiB | 安全错误 |
| XMind 总解压大小 | 500 MiB | 安全错误 |
| 单个归档成员 | 128 MiB | 安全错误 |
| ZIP 成员数 | 2,000 | 安全错误 |
| ZIP 压缩比 | 100:1 | 安全错误，JSON/XML 本身可单独放宽需评审 |
| XML 深度 | 128 | 安全错误 |
| XML/JSON 节点或主题数 | 100,000 | `contract_error` |
| 单命令 stdout/stderr | 各 10 MiB | 截断并记录 head/tail 哈希 |
| 单命令超时 | 300 秒 | `infrastructure_failed` 或 `blocked` |
| 单 run 总执行时间 | 3,600 秒 | 停止新命令并报告 |
| 并发只读探测 | 4 | 串行降级 |

CLI 可降低上限；提高安全上限必须由架构或 SE 明确批准。达到用例集上限后不得静默丢弃用例，应输出分片建议。

### 13.2 算法复杂度

- schema 校验 O(n)。
- 分组排序 O(n log n)，内存与用例数线性相关。
- 单用例路由对适配器数执行，适配器数量固定且较小，总体 O(n·a)。
- 语义 diff 以 case ID 建索引 O(n)，字段比较按字段数固定。
- HTML 搜索索引一次构建；首屏仅渲染有限节点。
- 仓库探测使用有界并发和 allowlist，不递归扫描依赖缓存。

### 13.3 大输入策略

- 超过 5,000 条但不超过 20,000 条时，renderer 生成分组统计并要求显式 `--allow-large` 才生成全量 HTML；XMind 和 YAML 仍可生成。
- 超过 20,000 条时按 module/layer 分片，分片间使用同一 design interface 的稳定 case 顺序。
- 大 stdout 不完整塞进 JSON；只记录路径、哈希、截断位置和安全摘录。
- 不把整个 ZIP、完整日志或二进制嵌入 `workflow_run`。

## 14. 开发自测与集成验证

### 14.1 开发自测门禁

生产实现必须至少执行：

```powershell
python -m pytest tests/contracts -q
python -m pytest tests/mindmap -q
python -m pytest tests/routing -q
python -m pytest tests/integration -q
git diff --check
```

每组测试的覆盖点、负向用例、证据和反假通过要求见 `docs/architecture/development-test-plan.md`。

### 14.2 测试分层

- 契约测试：四种核心契约、workflow run、归一化、未知字段、版本和状态。
- 脑图测试：Zen/legacy 写入、回读、语义漂移、ZIP/XML 安全、HTML 转义和浏览器行为。
- 路由测试：矩阵每行正反例、能力状态、缺 runner、歧义、cross-contract 单侧未执行。
- 集成测试：design 到 report 的主链、resume、原子写、脱敏、安装检查、真实仓库试点。

### 14.3 真实仓库试点

| 试点 | 最低成功证据 |
|---|---|
| 轻智能真实仓 pytest | 实际仓库 HEAD、配置/样本证据、路由、L0-L2 collect 或明确的不可达原因 |
| 轻智能真实仓 GTest | 配置/CMake/工具链证据、Host L0-L2 构建或明确的工具链原因 |
| OpenHarmony Native Host | 实际 Host 命令、结果分类、L0-L2 证据 |
| OpenHarmony pure JS Wrapper Host | 实际 Node/Jest Host 命令与“不是 JSI/板端验证”的边界说明 |
| OpenHarmony JSI/NAPI Binding Host | 专用 Host、binding 入口、fake 依赖和实际命令证据 |
| JS/Native 一致性 | 两侧可比较结果才计算；一侧未执行时 `not_run` |
| UI/Hypium 缺口 | 探测证据、`capability_gap`、未生成虚假代码 |

未连接设备或未获得授权时，L3 必须是 `not_run`，最高报告 L2。Host 通过不等于目标板通过。

OpenHarmony 草稿试点默认被所有 draft 消费 CLI 拒绝，必须在每一步显式 `--allow-draft`。全链保留 `document_status=draft`、全部 assumptions/open_items 和 `validation_mode=draft`；即使结果 passed，也不能成为正式 acceptance 或 release gate 证据。

### 14.4 安装同步验证

- `install_skills.py` 默认 dry-run，显式 `--apply` 才写目标 Skill 目录。
- 同步前保存版本快照和哈希清单；不覆盖用户未知的本地改动，冲突时停止。
- `verify_installed_skills.py` 只读检查 Skill 可发现、frontmatter、版本、`SKILL.md` 和 handoff contract。
- 安装成功不等于上传、CI 或设备授权。

## 15. 与 SE 规格的逐条追踪矩阵

| SE 规格 | 本文章节 | ICD / 所有权 / 测试 |
|---|---|---|
| 4 总体架构 | 2、3、8 | ICD 总入口与各 CLI；ownership 依赖边界 |
| 5 状态与门禁 | 10、11 | `workflow_run`、`resume_workflow.py`；contracts + integration |
| 6 契约体系 | 1、4、5、11 | 全部 schema、validate/normalize；contracts |
| 7 用例设计与脑图 | 6、7、14 | render/read/compare；mindmap |
| 8 路由与适配器 | 4.5、8 | probe/route；routing |
| 9 仓库能力探测 | 9 | probe；routing + integration |
| 10 验证与证据 | 4.8、11、12、14 | verify；integration |
| 11 错误模型与恢复 | 4.6、10、11、12 | errors、resume；contracts + integration |
| 12 多 agent 工程治理 | 1、3、14 | file ownership、development test plan |
| 13 安全与外部动作 | 7、12 | security 模块、authorization schema；mindmap + integration |
| 14 测试架构 | 6-14 | development-test-plan 与测试命令 |
| 15 试点交付 | 9、14 | integration pilot 与证据要求 |
| 16 最终验收标准 | 全部 | acceptance 由测试 agent 映射；本设计提供可实现接口 |
| 17 版本与迁移 | 1.3、5、10 | contracts、resume；contracts |
| 18 工程目录基线 | 2、3 | file ownership |
| 19 开发详细设计要求 | 1-15 | 全文 |
| 20 SE 规格自审 | 15 | 文档自检与 test plan |

### 15.1 接口一致性自审

- 三种入口 `design`、`implement`、`resume` 与阶段状态机一致。
- 五个 Skill 的边界与现有三个 Skill 的职责不冲突。
- `solution_interface 1.0` 可读、1.1 可写，未知字段保留。
- `test_cases.yaml` 是唯一用例机器事实源；`design_interface.test_cases` 是带源哈希的冻结快照，XMind/HTML/Markdown 只是投影。
- 版本化 schema 固定为 23 行；六个主契约不变，`workflow_event 1.0`、`acceptance-matrix 1.0`、`review-evidence 1.0` 是 SE 批准的公开辅助契约。
- 所有 draft 消费 CLI 都显式支持 `--allow-draft`，不存在 render/read 或 run-bound 例外。
- repository probe 与 route 共享 registry version/adapter version/source hash；双侧结果按 contract/vector/side 配对。
- 已发布 strategy 1.1 / legacy solution 1.0 的 context 缺失可确定性派生，显式字段优先且不修改源文件。
- coverage 文件内部与 manifest artifact 保留同一完整 context。
- formal eligibility 只由 acceptance/release gate event 在完整证据闭合后计算。
- acceptance case_scopes 必须与当前 design case/requirement 精确闭合；automated items、manual items 和 accepted_exclusion 分别按其模式证据闭合，review evidence 必须绑定 run SE agent、当前 revision 和 previous-review 链。
- source evidence 与 run archive 双路径双哈希登记，gate 只读取 run archive。
- 路由、仓库探测和适配器均使用相同枚举与六方法签名。
- L0-L3、verdict、failure class 和 `not_run` 边界在所有文档一致。
- 外部动作默认禁止，所有写入使用允许根和原子操作。

### 15.2 可测试性自审

- 每个 CLI 都有精确参数、输出、退出码和副作用。
- 每个 Schema 都有正反例、版本和未知字段规则。
- XMind/HTML 有可观察的语义往返、结构、安全和浏览器检查。
- 路由矩阵每行可构造 fixture 正反例。
- resume 以哈希和状态记录证明失效传播，不依赖 Agent 自述。
- 真实仓库和设备验证不通过 fixture 代替，未执行必须保留 `not_run`。
