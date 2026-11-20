# 自动化测试工作流分阶段实施计划

> 按每天约 4 小时的工作量排期。执行代码任务时使用 `subagent-driven-development` 或 `executing-plans`，在用户给定的范围内连续推进，按任务编号验收。

## 目标与边界

交付一套可以在 Codex 调用和迁移的工作流。第一条链路从产品需求生成策略、实施方案、详细用例和脑图。第二条链路消费已有用例或可回读的脑图，生成与目标测试仓匹配的自动化代码、执行计划和验证证据。先用一个需求和一条 pytest 用例跑通，再逐个扩展框架。

`test_cases.yaml` 是用例事实源。用例使用稳定 ID，`design_interface.test_cases` 是绑定了源文件哈希的冻结快照。XMind 与 HTML 根据该快照投影。导入已有脑图时，先回读成结构化用例并审查语义差异，再形成新的受控用例基线。自动化代码、执行命令及结果沿用同一用例 ID。

生产实现使用 Python 3.11 及以上版本、YAML、JSON Schema 2020-12 和 Git。验证使用 pytest、Playwright 与目标仓已有的测试 runner。保持已批准的六项主契约版本 `strategy_interface 1.1`、`solution_interface 1.1`、`design_interface 1.0`、`implementation_interface 1.0`、`verification_report 1.0`、`workflow_run 1.0`。CLI 参数、退出码和字段以接口控制文档为准。

## 执行规则

- 用户可以指定一个任务或一组当天任务。按前置依赖连续推进，每个任务留下交付物、验证命令、结果和未验证范围。当天结束时汇报可恢复的检查点。
- 按任务需要读取和验证。默认同时最多运行一名 Codex 子代理。委派时显式指定 `ccs-api/deepseek-v4.1-flash`、`reasoning_effort=max`，沿用用户指定的开头与 500k 上下文上限。子代理接收必要文件与验收条件。无法确认模型配置时，向用户报告委派阻塞。
- SE 负责拆分、评审和验收。开发改生产文件，测试维护测试和证据。先复用已有回归，遇到现有用例覆盖不到的具体缺陷，再补定向断言。
- 开始前记录基线提交和工作树状态。保持已有暂存证据和相邻阶段的本地改动。验证通过后才提交本轮范围。需要全量采集时，在锁定基线的独立副本执行一次，后续以定向复验为主。
- 真实测试仓默认只读。正式 CI、烧录、板端执行、真实 Skill 安装及新的对外发布沿用各自已批准的授权范围。缺环境或授权的验证保留 `not_run` 并登记原因。
- 核验等级分为 L0 输入与适配、L1 语法或构建检查、L2 框架发现或注册、L3 实际执行。Host、目标板和 Windows/本地环境分别留证据。显式允许的 draft 可以试跑，正式验收和发布门禁维持关闭。

## 2026-11-19 检查点

| 范围 | 已有产物与证据 | 恢复位置 |
|---|---|---|
| 架构与测试设计 | 已有总体规格、详细设计和接口控制文档。`docs/testing/interface-test-cases.yaml` 的 418 条是工作流自身的接口测试设计。 | 产品试点方案从 S01 建立具体需求基线。 |
| 契约代码 | `d50527e` 已实现两条生产入口 `validate_handoff.py`、`normalize_solution.py`，通过 145 项定向回归。`6c26a95` 修复 Windows 带空格路径的测试探针，独立复验通过。 | C01 复核完整契约套件剩余失败及采集证据。 |
| 脑图 | `18ebbb4` 已集成 23 项专门测试。XMind、语义比较、HTML 的第一版生产文件保存在开发工作树。 | 从 C02 起审查现有文件，逐项验收和提交。 |
| 路由与交付测试 | `3e42a1d` 集成 60 项路由测试。门禁、恢复和安装共 24 个测试节点已集成，其中门禁输入的 4 个定向校验通过。 | 对应生产功能按 C07 及后续任务实现，其余测试随各阶段转绿。 |
| GitHub | 上轮确认 `main` 为开发预览 `932314f`，Python 3.11 校验、转换、回读已验证。 | 后续按 C28 核定可公开的交付范围和版本。 |

本计划编写时，开发工作树 HEAD 为 `f4a824c`，三份 `tests/fixtures/contracts/` 采集文件已暂存，脑图生产文件仍在工作区。首次续做 C01 时从这两个状态核对起。完整契约测试在 Windows 路径修复之前曾得到 152 通过和 106 失败，其中 100 项涉及后续生产命令或模块缺失，6 项涉及测试探针及连带证据问题。该结果保留为历史基线，修复后的完整结果以 C01 的复验为准。

## 2026-11-20 执行安排

用户已确认[框架流程图的 EdrawMax 源图](../../architecture/Codex自动化测试工作流框架流程图.eddx)和[高清预览](../../architecture/Codex自动化测试工作流框架流程图.png)作为后续目标架构的参考。

- [x] **C01｜契约层复验。** 锁定 `f4a824c`，39 项定向检查通过。完整采集 258 项，154 项通过、104 项为已登记的后续 CLI 或模块缺口，未分类失败为 0。登记表与冻结 fixture 复查 2 项均通过。[C01 复验记录](../../testing/2026-11-20-c01-contract-verification.md)
- [x] **C02｜脑图安全读取。** 已修复 ZIP/XML 边界、输入快照与源哈希绑定、损坏压缩数据的错误分类。SE 独立复验 31 项通过，下一代码检查点为 C03。[C02 复核记录](../../testing/2026-11-20-c02-xmind-safety-review.md)
- [x] **S01｜选定首个真实需求。** 已按 `SPC003B010 / 5.30 Beta` 规格和目标仓提交锁定 `SR008_AR003 → TC_GUI_043`。验收条件为 Baseline 软解样例成功退出并生成非空 YUV，板端试跑记为 `NOT_RUN`。[S01 试点需求基线](../../testing/pilots/2026-11-20-s01-pytest-baseline.md)

若 C01 发现本阶段缺陷，优先把 C02 的时间转给 C01 的修复和复验。S01 可独立推进。日末记录已通过的任务和需要续做的具体检查点。

### 11 月 20 日追加批次

- [x] **C03｜Zen 脑图。** 单格式生成与回读通过。字段、路由、源哈希和草稿状态均得到验证。[脑图验收记录](../../testing/2026-11-20-c03-c06-mindmap-verification.md)
- [x] **C04｜Legacy 脑图。** 同一试点单格式生成、回读和语义比对通过。[脑图验收记录](../../testing/2026-11-20-c03-c06-mindmap-verification.md)
- [x] **C05｜语义比对。** 已修复 `context_equal` 误报，新增 7 项独立回归，非浏览器脑图全组 28 项通过。[追加验收](../../testing/2026-11-20-c03-c06-mindmap-verification.md)
- [x] **C06｜离线 HTML。** 空可选详情章节导致的 DOM 异常已修复。独立复验完整脑图 30 项通过，桌面与移动深链接、搜索、折叠、转义和零外部请求均通过；使用签名有效的本机 Chrome 157，未重复下载或加白名单。[脑图验收记录](../../testing/2026-11-20-c03-c06-mindmap-verification.md)
- [x] **S02–S05｜pytest 试点设计。** 已交付策略、实施方案、覆盖矩阵和 `TC_GUI_043` 的用例 YAML。契约通过，设备执行状态为 `NOT_RUN`。[试点交付索引](../../testing/pilots/h264-baseline/README.md)
- [x] **S06｜设计快照与脑图。** 设计快照、两份 XMind 和修复后的离线 HTML 均已交付。C05 语义比较及 C06 完整浏览器复验通过，真实试点桌面和移动截图已核对；draft 与设备 `NOT_RUN` 边界保持不变。

### 11 月 20 日接续批次

- [x] **C05 修复验收。** 开发与测试分别使用 DeepSeek Flash Max 子 Agent，SE 独立复验通过。
- [x] **C07 详细设计。** 已写明模块、参数、证据、四态和只读约束。[设计](../../architecture/2026-11-20-c07-repository-probe-design.md)
- [x] **C07 schema 偏差。** 独立回归先得到 7 失败、3 通过。修正为仅 ready 要求实现、样本和执行入口齐全，非 ready 要有缺口说明，首轮复验通过。
- [x] **C07 实现与验收。** 有界只读探测已实现，既有纯 probe 9 项、新边界 25 项及 schema 15 项通过。SE 在固定真实 pytest 仓复核 52 项文件证据和 55 个受管理或非忽略文件清单，前后无改动；Windows 目录 junction 被跳过。[验收](../../testing/2026-11-20-c07-repository-probe-verification.md)
- [x] **S03 仓库交接补充。** 已走读真实 runner、fixture 与依赖来源，形成 L0–L3 执行交接，原冻结设计保持原版本。[交接](../../testing/pilots/h264-baseline/repository-evidence.md)
- [x] **C08 第一轮设计。** 已细化单入口候选、哈希失效、缺口与路由验收。[设计](../../architecture/2026-11-20-c08-routing-design.md)
- [x] **C08 实现与验收。** SE 最终复验生产集合 71 项、公共 draft 2 项、registry 2 项及补充安全边界 8 项全部通过；真实 `TC_GUI_043` 路由已交付且目标仓未改。[C08 最终验收](../../testing/2026-11-20-c08-routing-verification.md)
- [x] **C09 开发交接设计。** 已给出唯一节点复用、实际 fixture、旧输出清理、本次 YUV 关联及 L0–L3 的实施条件。[设计](../../architecture/2026-11-20-c09-pytest-adapter-design.md) 独立[测试接口](../../testing/2026-11-20-c09-independent-test-plan.md)已就绪；此项只表示设计就绪，C09 生产实现未完成，真实 L2 依赖环境仍待准备。
- [x] **C09 实现与评审加固。** 最终 C09 324 项、C08 71 项及 L1 全部通过；隔离 venv 和受控副本中真实收集到唯一 `TC_GUI_043` 节点，原仓未改。完整 route/run/L3 证据绑定、脱敏、坐标与 match/plan 一致性已闭合，真实 L3 保持 `NOT_RUN`。[C09 最终验收](../../testing/2026-11-20-c09-pytest-adapter-verification.md)

本接续批次按用户指定的开发/独立测试分工运行两名 DeepSeek Flash Max 子 Agent。C07 收尾与 C08 开发交接时短暂为三名，C07 开发交付后已关闭。每个开发任务接收必要设计和接口文件，不继承主会话全文；SE 负责真实试点和最后验收。

中断后的恢复检查发现：本次 `resume_agent` 将旧 Agent 的模型改为 `gpt-6.1-sol`，没有保留原 DeepSeek 覆写。SE 已停止这两名恢复 Agent，重新创建并显式指定 `ccs-api/deepseek-v4.1-flash/max` 的 C08 开发和测试 Agent；新会话元数据已核对。模型记录见 `.hi-super-dev/sdd/evidence/2026-11-20/c08/model-routing-audit.json`。后续本项目在中断后重新显式指定模型，不直接假定恢复接口保留配置。

## 第一部分　代码实现

每行是一个可点名的交付物。表中的测试文件给出定向入口，附带其他阶段依赖的集成断言在对应依赖具备后复验。先完成 C01，再按脑图、路由与适配、编排与交付小步推进。

### 契约和脑图

| 编号 | 依赖 | 实现和文件范围 | 验收 |
|---|---|---|---|
| C01 | 当前检查点 | 复用 `tests/contracts/`。在独立副本锁定 `d50527e` 及 `6c26a95` 的修复，核对发布预览代码、fixture 和采集关系。 | 无 `PYTHONPATH`、从仓库外可运行两条 CLI。23 个 schema 可加载。完整复验按当前契约缺陷、测试基础设施问题、后续功能缺失分类。验收和评审证据不能被缺来源、坏哈希或错误审批放行。 |
| C02 | C01 | 审查 `autotest_workflow/security/archives.py`、`xml_safe.py` 和 `autotest_workflow/mindmap/` 的安全读取边界。 | `tests/mindmap/test_archive_security.py` 中已具备入口的断言通过。归档路径逃逸、重名、非法成员、体积或压缩比超限、危险 XML 均按契约被拒绝，读取过程不解包到用户目录。 |
| C03 | C02 | 审查 `autotest_workflow/mindmap/group_model.py`、`notes.py`、`xmind_zen.py` 及 `scripts/render_mindmap.py`、`scripts/read_mindmap.py` 的 Zen 分支。 | `--formats zen` 导出后可回读。ID、前置条件、步骤、预期、数据、清理、路由提示及源哈希保留。重复 ID 和人机注释冲突可定位。 |
| C04 | C03 | 审查 `autotest_workflow/mindmap/xmind_legacy.py` 和同一组 CLI 的 legacy 分支。 | `--formats legacy` 能独立导出并回读。与 C03 使用同一份设计输入执行逐字段对比。 |
| C05 | C03、C04 | 审查 `scripts/compare_case_semantics.py` 和同名 CLI 模块，复用 `autotest_workflow/contracts/semantics.py`。 | `test_semantic_drift.py`、`test_xmind_roundtrip.py` 通过。布局修改不影响语义，步骤、预期、上下文和缺失或新增用例都有精确差异路径。 |
| C06 | C03 | 审查 `autotest_workflow/mindmap/html_projection.py` 与 `templates/mindmap/`，接通 `--formats html`。 | `test_html_projection.py`、`test_browser_projection.py` 通过。桌面与移动视口验证搜索、展开收起、用例详情、草稿标识、转义和零外部请求。记录实际浏览器版本。 |

### 仓库探测和框架适配

| 编号 | 依赖 | 实现和文件范围 | 验收 |
|---|---|---|---|
| C07 | C01 | `autotest_workflow/probe/`、`scripts/probe_repository.py` 及同名 CLI 模块。记录仓库版本、文件证据、黄金样本、运行入口和运行时。 | `tests/routing/test_repository_probe.py` 中四态可区分。README 或空壳只得到 `skeleton`，证据不足得到 `unknown`。探测前后目标仓内容与 Git 状态一致。 |
| C08 | C07 | `autotest_workflow/routing/`、`autotest_workflow/adapters/base.py`、`scripts/route_cases.py` 及同名 CLI 模块。 | 路由判断能追到仓库证据及用例需求。手工、阻塞、能力缺口和冲突路径可诊断。`test_route_matrix.py` 及 `test_registry_invalidation.py` 的对应断言通过，输入或 registry 哈希改变时不复用旧结果。 |
| C09 | C08 | `autotest_workflow/adapters/pytest_adapter.py`。从仓中匹配样本选择 fixture、marker 和配置。 | 一条用例可定位到生成文件、用例 ID 和收集入口。执行 `pytest --collect-only` 得到对应节点，真实执行留到 C25。 |
| C10 | C08 | `autotest_workflow/adapters/gtest_adapter.py` 的 Host 分支。 | CMake 或仓库约定入口能识别生成用例。记录构建及 `--gtest_list_tests` 输出，Stub 边界清晰。 |
| C11 | C10 | GTest 设备分支及 `autotest_workflow/adapters/cpptestlite_adapter.py`，按 runner 分两轮验收。 | 交叉构建和目标注册证据能追到用例。实际设备未执行时板端保留 `not_run`。 |
| C12 | C08、S10 | `autotest_workflow/adapters/uitest_adapter.py`。 | 一个 UI 场景可定位 runner、控件和结果断言。框架只具备骨架时，输出 `capability_gap` 与缺少的入口。 |
| C13 | C08、S11 | `autotest_workflow/adapters/hypium_adapter.py`。 | 单独校验 OpenHarmony 模块、SDK、设备能力和 runner。明确区分可发现、可构建和可真机运行的证据。 |
| C14 | C08、S07 | `autotest_workflow/adapters/node_js_adapter.py`、`js_binding_host_adapter.py`、`jsunit_lite_adapter.py`。纯 JS、Host 绑定层和设备入口分别验收。 | 选用与当前 JS API 和运行时匹配的 runner。异步成功、错误返回与用例 ID 可追溯，有效区分 Host Mock 和真实调用。 |
| C15 | C10、S08 | Native 接口适配复用 GTest 或 CppTestLite 的匹配路径。 | 用例直接调用指定 C/C++ API，按公开契约断言返回码、输出和状态。Host 和目标设备各自给出运行条件与证据。 |
| C16 | C14、C15、S09 | `autotest_workflow/adapters/cross_contract_adapter.py` 与 `contract-vector` 相关校验。 | `test_dual_contract_routes.py` 对应断言通过。用 case、contract、vector、side、level、attempt 唯一配对。一侧未执行时组合结果为 `not_run`。 |

### 验证、编排和交付

| 编号 | 依赖 | 实现和文件范围 | 验收 |
|---|---|---|---|
| C17 | C01、C09 | `autotest_workflow/verification/`、`autotest_workflow/security/commands.py`、`scripts/verify_implementation.py`。 | 用一个已知用例校验 L0–L3 证据边界、argv、工作目录、超时及失败分类。无 `--execute` 时只形成验证计划。 |
| C18 | C01 | `autotest_workflow/workflow/state.py`、`transitions.py` 与 `scripts/autotest_workflow.py record-stage`。 | `test_workflow_resume.py` 对应状态用例通过。合法迁移与产物登记可读回，非法迁移、其他 run 证据及旧哈希被拒，源产物字节保持一致。 |
| C19 | C18 | `autotest_workflow/workflow/invalidation.py`、`scripts/resume_workflow.py`。 | 修改输入只使依赖它的阶段失效，旧证据标为 `superseded`。定向复验 `--dry-run`、draft、repair manifest 和重试预算。 |
| C20 | C03、C05、C06、C08、C17、C18、S12 | `autotest_workflow/workflow/orchestrator.py`。先验收 `autotest_workflow.py design`，再验收 `implement`。 | 同一试点需求经设计入口交付策略、方案、用例和脑图，经实现入口消费已评审设计和目标仓证据。阶段产物和阻塞原因记录到 run。 |
| C21 | C17、C18、C19 | 验证和登记正式验收与发布门禁，消费 `acceptance-matrix`、`review-evidence` 与授权。 | `test_formal_acceptance.py` 的正负链通过。自动、手工和批准排除的证据分别闭合。错误哈希、未执行、review 被拒、跨 run 和缺 release authorization 都不能打开正式门禁。 |
| C22 | C20 | 打包 `skills/autotest-strategy/`、`autotest-solution/`、`autotest-case/`。 | 保留三份 Skill 的专业内容、模板和独立用法。每份分别验收与版本化契约的交接。 |
| C23 | C22 | 新增 `skills/autotest-case-design/`、`autotest-workflow/`，编写根目录 `README.md`。 | 五份 Skill 可发现。README 给出完整设计、实现、恢复和试用例子，明确如何指定来源资料、目标仓与运行环境。 |
| C24 | C23 | `autotest_workflow/install/`、`scripts/install_skills.py`、`scripts/verify_installed_skills.py`。 | `test_install_skills.py` 通过。新目录带空格，安装位置可自定义。dry-run、显式安装、备份和校验哈希可重复。未知本地改动阻断覆盖。 |
| C25 | C09、C17、C20、C24、S12 | 用目标测试仓的一条 pytest 用例做迁移后的第一条闭环，证据写入 `docs/testing/pilot-evidence.md`。 | 同一 ID 可从需求查到策略、方案、详细用例、脑图、代码、精确命令和运行报告。只读核对真实仓，实际写入或运行沿用对应授权。 |
| C26 | C10、C11、C12、C17、C25 | 在目标测试仓验收 GTest 与通用 UITest 的代表用例。 | 每个框架及 Host/设备分轮验证，有实际构建、注册或运行记录。UI 入口不足时提供可复现的能力缺口。 |
| C27 | C13、C14、C15、C16、C17、C25 | 用 OpenHarmony 文档、代码和实际可用环境，分轮验收鸿蒙 UITest、JS Host、Native Host、JS／Native 板端及跨入口一致性。 | 每轮锁定 SDK、代码和所测入口。Host 和板端结果分别记录，证据不足的目标保持 `not_run`。 |
| C28 | C19、C21、C24、C25、C26、C27 | SE 汇总 `docs/reviews/final-acceptance.md`、`installation-record.json`、`final-verification.json`。 | 对锁定提交取得全量回归及真实运行证据，给出验收结论和已知限制。授权范围内发布可迁移内容，核对 GitHub 版本并从新副本验证安装和使用。 |

C02–C06 使用已有脑图草稿。C11、C14、C20、C22、C23、C26、C27 涉及多个入口时，每轮只执行其中一个。例如 `C14 第 1 轮只做纯 JS`。相邻入口的通过状态独立记录。

## 第二部分　测试方案

这部分用真实产品需求形成可直接交给代码线的测试资料。已有的 418 条接口用例用于测试工作流自身，也可参考其结构。首轮选择用户已有测试仓中一个稳定、可复现的 pytest 场景和对应的真实需求。专项阶段核对当前可访问的仓库、规格、接口和设备能力。试点入口见[测试代码仓](codex://threads/01a1c8a6-68cd-7aa0-b393-d3f7369d310a)与[OpenHarmony 文档和代码](codex://threads/01a1d303-910c-71c1-9d0d-177eda54f85f)。

| 编号 | 依赖 | 交付物 | 验收 |
|---|---|---|---|
| S01 | 产品需求、规格和目标仓 | 单一试点的需求基线和验收清单。 | 来源、版本、需求 ID、测试对象、范围、环境和可观察验收条件写清。证据缺口标明来源与影响。 |
| S02 | S01 | 用现有 `autotest-strategy` 产出测试策略和 `strategy_interface 1.1`。 | 为测试范围、风险、分层、优先级、覆盖目标、回归频率和质量门槛给出可追溯依据。 |
| S03 | S02 | 用现有 `autotest-solution` 产出测试实施方案和 `solution_interface 1.1`。 | 定义实际工具候选、环境、数据、Mock、执行入口、报告、失败分类与责任。框架选择以 C07 的实测证据补核。 |
| S04 | S01、S03 | 需求、验收条目和测试点的追溯矩阵。 | 正常、边界、异常及必需的跨层场景可定位。每个验收条目有用例或明确的覆盖缺口。 |
| S05 | S04 | 详细手工用例与 `test_cases.yaml`。 | 每条用例有稳定 ID、需求引用、目标、前置、数据、步骤、预期、清理和优先级。至少走读一条以确保可照着执行。 |
| S06 | S05、C03、C05、C06 | XMind、HTML 和设计快照 `design_interface 1.0`。 | 从一份冻结 YAML 导出两种投影，XMind 回读和语义比较通过。评审者可从需求下钻到详细用例。 |
| S07 | S02、S04 | JS 北向接口专项。 | 区分纯 JS、绑定层和真实运行时。建立输入类型、同步或异步行为、异常、错误码、生命周期及执行条件。 |
| S08 | S02、S04 | Native 北向接口专项。 | 锁定 C/C++ 公开 API。覆盖参数、返回码、句柄或生命周期、边界与错误路径。Host 打桩和真实板端分别列证据。 |
| S09 | S07、S08 | JS／Native 跨入口一致性向量。 | 同组向量记录两个入口各自的调用与可比预期。明确两侧的结果配对和单侧未执行的判定。 |
| S10 | S03、S04 | 通用 UITest 专项。 | 用一个 UI 场景定义页面、控件定位、操作、断言、环境和清理。 |
| S11 | S03、S04 | OpenHarmony UITest 专项。 | 明确 SDK、设备、应用、系统权限、控件定位、runner 和失败证据。 |
| S12 | S04、S05、S06 | 第一条 pytest 试点的正式设计评审和自动化交接。 | 设计经评审且绑定源哈希。每条用例的自动化、手工或阻塞状态可查，附精确断言、所需运行等级、证据和负责方。专项适配分别消费 S07–S11。 |

## 第一条闭环如何安排

两个任务可以作为独立起点。`C01` 负责把现有代码的契约验证收口。`S01` 负责锁定一份小的产品需求。方案的策略、实施设计和详细用例可以独立形成。等脑图、pytest 路由、执行取证和迁移安装分别验收后，C25 用同一个需求与用例 ID 串接两条线。

可以指定 `执行今天的计划`，也可以点名 `执行 C01` 或 `执行 S01` 从单项开始。

### C01 首次恢复清单

- [ ] 核对工作树和分支。记录 `f4a824c` 的现有测试提交、`d50527e`、`6c26a95`、三份已暂存证据、脑图草稿。正式复验在锁定的独立副本执行。
- [ ] 复用既有契约测试，先跑最敏感的硬化小组。观察 CLI 自举、workflow event、acceptance matrix、review evidence 和状态历史断言。

```powershell
.venv/Scripts/python.exe -m pytest tests/contracts/test_production_hardening.py -k "test_c01 or test_c02 or test_c03 or test_c04 or test_i02" -q
```

- [ ] 在含空格路径的副本验证 `test_contract_fixture_manifest_and_frozen_bindings_are_statically_valid`。先确认采集上下文与独立克隆相符。若仍触发证据不一致，定位具体 fixture、内容哈希与基线提交后复验。
- [ ] 在独立副本生成一次锁定的契约采集证据。采集通过后定向复核登记表和冻结 fixture，记录通过数、当前缺陷、测试基础设施问题及尚未交付的功能。

```powershell
.venv/Scripts/python.exe -B -m tests.contracts.capture_observations --project-root . --fixture-dir tests/fixtures/contracts
.venv/Scripts/python.exe -m pytest tests/contracts/test_handoff_contracts.py -k "test_contract_case_registry_tracks_every_parent_and_variant or test_contract_fixture_manifest_and_frozen_bindings_are_statically_valid" -q
```
- [ ] 记录 C01 的验收证据。C01 通过且当天范围包含 C02 时，继续验收 XMind 归档和 XML 读取。

### 每轮验收清单

- [ ] 复述本轮任务编号、基线、输入和允许改动范围。
- [ ] 核对已有实现与断言，先定向重现缺口，再完成本轮交付。
- [ ] 运行表中对应验证。记录命令、退出码、结果、代码或文档路径及提交号。对于方案任务，记录需求版本、产物和评审结论。
- [ ] 登记下一任务编号。在当天执行范围内按依赖推进，到日末或遇到具体阻塞时汇报检查点。需要其他输入时，把缺少的文件、仓库版本或运行权限写清。

## 执行依据

- [总体设计规格](../specs/2026-11-18-autotest-agent-workflow-design.md)
- [原始工程实施计划和文件归属](2026-11-18-autotest-workflow-implementation.md)
- [详细设计](../../architecture/detailed-design.md)与[接口控制](../../architecture/interface-control.md)
- [测试设计与覆盖说明](../../testing/test-plan.md)及[接口测试用例](../../testing/interface-test-cases.yaml)
- [公开开发预览](https://github.com/RUN-Alex-project/autotest-workflow/tree/932314f3d27f0a77d6a78b6bd6d39d11ae0a3fd6)
