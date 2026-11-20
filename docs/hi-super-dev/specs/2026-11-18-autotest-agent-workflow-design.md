# Agent 自动化测试工作流 SE 设计规格

> 文档版本：V1.0
> 日期：2026-11-18
> 状态：已授权进入详细设计
> SE：主 Codex 会话
> 开发/测试执行：Codex Deepseek 子 agent
> 最终验收：用户

## 0. 批准与评审方式

用户已明确授权 SE 负责中间设计、接口、用例、代码和测试评审，用户只负责最终验收。本文是开发 agent 详细设计和测试 agent 用例设计的上游基线。

后续评审门禁由 SE 执行并留痕，不再把中间文档逐项交给用户等待确认。任何影响目标、数据契约、支持范围或验收结论的变化，必须记录原值、新值、原因、影响和评审人。

## 1. 背景与现状

### 1.1 目标背景

当前需要形成一套 Agent 可调用的完整自动化测试工作流，覆盖两段主链：

1. 从需求生成测试策略、实施方案、具体手工测试用例和用例脑图。
2. 从手工用例和脑图生成多技术栈自动化代码，并完成仓库适配、分级验证和证据归档。

目标技术范围包括 pytest、GTest、通用 UITest、鸿蒙 UITest、JS 北向接口、Native 北向接口，以及 JS/Native 跨入口语义一致性测试。

### 1.2 已有资产

已有三个 Skill：

| Skill | 当前职责 | 当前交接 |
|---|---|---|
| `autotest-strategy` | 9 章自动化测试策略 | `strategy_interface 1.1` |
| `autotest-solution` | 14 章实施方案 | `solution_interface 1.0` |
| `autotest-case` | pytest/GTest 用例落地和 L1-L3 验证 | 消费 `case_candidates` |

真实测试工作区为 `D:\jiangsongrun\Test\autotest-fresh-pull\ws-ai-light`。在本次核对的 `test-cases-ai-light` main 提交 `7a96743` 上，pytest 和 GTest 已有真实实现、黄金样本、构建及执行链。

组织总览明确说明：`test-fw-uitest` 和 `test-fw-hypium` 是独立初始化骨架，尚未纳入轻智能 manifest。工作流必须区分“已实现”“骨架”“不支持”，不能把仓库名称或预留目录当作可执行证据。

OpenHarmony 试点位于 `D:\jiangsongrun\Test\轻智能2.0\openharmony`。现阶段已有北向接口策略草案、JS 调用方 Host 桩实验、Native Host GTest 实验，以及“JS/Native 两类北向入口 × Host 打桩/上板真实接口”的测试对象划分。

### 1.3 当前缺口

1. 缺少从策略和方案展开为具体手工用例及脑图的 Skill。
2. 缺少统一 Agent 入口、运行状态、阶段门禁和断点续跑。
3. 现有路由只表达 `pytest | gtest | unsupported`，不能表达测试面、执行目标、运行时和 Runner。
4. XMind、HTML 和结构化用例之间没有同源生成及漂移检查。
5. JS/Native 北向接口、跨入口一致性和 OpenHarmony 小型系统没有正式适配器契约。
6. 用例代码、执行命令、验证级别和最终证据缺少统一清单。
7. 多 agent 的开发、测试、评审和返工责任需要制度化，而不是依赖临时对话。

## 2. 设计目标与边界

### 2.1 本期目标

1. 一个 Agent 入口支持 `design`、`implement`、`resume` 三种调用。
2. 五个 Skill 职责清晰，可独立调用，也可由总工作流编排。
3. 所有阶段通过版本化 YAML/JSON 契约交接，正文和脑图不是机器事实源。
4. 同一份手工用例可生成现代 XMind、legacy XMind 和离线 HTML，并能做语义回读。
5. 路由由测试面、执行目标、运行时、框架和 Runner 共同决定。
6. 每次落地先探测真实仓库，输出能力证据、黄金样本和缺失能力。
7. 验证结果明确区分 L0、L1、L2、L3，以及未执行、阻塞、产品失败、测试失败和基础设施失败。
8. 支持失败重入、断点续跑、产物哈希、版本兼容和审计。
9. 开发 agent 与测试 agent 分离，SE 负责架构和验收门禁。
10. 以真实 pytest/GTest 和 OpenHarmony Host 试点证明主链可运行。

### 2.2 本期不承担的独立建设

本期不重新实现 Appium、Hypium、xDevice、OpenHarmony 运行时、设备资源平台或 Jenkins 本身，也不把通用 UI/鸿蒙 UI 骨架扩建为完整产品框架。对于这些能力，本期交付：

- 正式路由与交接字段。
- 仓库能力探测和证据要求。
- 适配器接口与黄金样本规则。
- `capability_gap` 缺口报告。
- 后续实现后可接入的验证契约。

真板烧录、固件升级、正式 CI 触发、设备破坏性异常测试不属于默认自动执行动作，必须具有明确的当次授权和可用环境。

## 3. 使用者与主要场景

### 3.1 使用者

- 主 Agent：发起工作流、恢复运行、查询状态和收集交付物。
- SE：维护架构、接口基线、评审和集成验收。
- 开发 agent：详细设计、Skill/脚本实现、缺陷修复。
- 测试 agent：接口用例设计、测试实现、执行和失败分类。
- 测试工程师：评审 YAML/XMind、补充业务断言、处理产品缺陷。
- 新项目接入方：提供需求、仓库和环境约束，复用已有适配器。

### 3.2 场景 A：从需求完整设计

输入需求、项目背景、质量目标和现有资产，输出策略、方案、手工用例、XMind、HTML、覆盖矩阵和全部未决项。

### 3.3 场景 B：从既有用例落地

输入 YAML 用例、既有手工文档或支持的脑图，先归一化和校验，再按真实仓库路由生成代码、配置和验证命令。

### 3.4 场景 C：失败后续跑

输入既有 `workflow_run.yaml`，SE 或 Agent 修复阻断项后，从最近失败阶段继续，保持原始需求 ID、用例 ID和先前证据，不重复覆盖已通过产物。

### 3.5 场景 D：新框架接入

新增适配器声明、能力探测、黄金样本、验证命令和契约测试。上游策略、用例 schema 和总工作流不需要理解该框架的内部实现。

## 4. 总体架构

```text
                             autotest-workflow
                     design / implement / resume
                                  |
             +--------------------+--------------------+
             |                                         |
       DESIGN 链                                  IMPLEMENT 链
             |                                         |
     autotest-strategy                          design_interface 1.0
             |                                         |
     autotest-solution                           autotest-case
             |                                         |
     autotest-case-design                       repository probe
             |                                         |
     test_cases.yaml                             route decision
             |                                         |
     XMind + HTML                                framework adapters
             |                                         |
     design_interface 1.0                        code + config + commands
                                                       |
                                                L0-L3 verification
                                                       |
                                                implementation_interface 1.0
                                                       |
                                                evidence + review + report
```

### 4.1 五个 Skill 的职责

| Skill | 责任 | 不负责 |
|---|---|---|
| `autotest-workflow` | 模式识别、输入盘点、阶段编排、状态、哈希、错误传播、断点续跑 | 具体策略内容、测试点设计、框架代码写法 |
| `autotest-strategy` | 范围、KPI、分层、候选框架、门禁、风险 | 实施拓扑、单条代码 |
| `autotest-solution` | 框架定案、环境、数据、CI、RACI、候选测试项 | 具体脑图、具体自动化代码 |
| `autotest-case-design` | 测试点、手工用例、覆盖矩阵、XMind/HTML、归一化 | 策略、代码实现、真机 verdict |
| `autotest-case` | 仓库漂移检查、路由、代码落地、L0-L3、实现清单 | 发明业务断言、改写上游优先级、伪造未执行结果 |

### 4.2 单一事实源

策略和方案各有自己的文档与接口；具体自动化落地时，`design_interface.test_cases` 是用例唯一机器事实源。XMind、HTML、Markdown 用例表均为其投影。

代码实现结果以 `implementation_interface.cases` 为索引。执行 verdict 不回写为需求事实，而是作为带时间、源码版本和环境信息的证据。

## 5. 工作流状态与门禁

### 5.1 状态机

```text
INTAKE
  -> STRATEGY
  -> SOLUTION
  -> CASE_DESIGN
  -> DESIGN_REVIEW
  -> REPOSITORY_PROBE
  -> ROUTE_REVIEW
  -> IMPLEMENTATION
  -> IMPLEMENTATION_REVIEW
  -> VERIFICATION
  -> TEST_REVIEW
  -> ITERATION 或 DELIVERY
```

允许的状态为 `pending`、`in_progress`、`blocked`、`ready_for_review`、`approved`、`failed`、`completed`、`skipped`。每次状态变化记录时间、执行者、输入哈希、输出哈希和消息。

### 5.2 阶段通用门禁

每个阶段必须同时满足：

1. 输入契约和版本可读取。
2. 必需字段完整，需求 ID 和用例 ID 未丢失。
3. 输出文件存在且哈希已记录。
4. 假设、冲突、未决项和能力缺口已显式登记。
5. 该阶段规定的自测已执行并保留结果。
6. SE 评审状态为 `approved`，或明确记录为带条件通过且条件已关闭。

### 5.3 断点续跑

`resume` 读取最近一个未完成的 run，重新计算输入哈希：

- 哈希未变且阶段已通过：复用产物。
- 输入变化：使该阶段及所有下游阶段失效，不删除旧证据。
- 失败阶段：从失败步骤重入。
- 契约主版本不兼容：停止并要求迁移，不能静默执行。
- 仓库 HEAD 变化：保留旧 run，重新执行仓库探测和受影响的 L0-L2。

## 6. 契约体系

### 6.1 版本链

```text
strategy_interface 1.1
  -> solution_interface 1.1
  -> design_interface 1.0
  -> implementation_interface 1.0
  -> verification_report 1.0
```

`solution_interface 1.0` 和现有 `case_candidates` 必须可读。读取后归一化为 1.1；写回时不得删除未知扩展字段。主版本不兼容时阻断，次版本新增可选字段时保持向后兼容。

### 6.2 `workflow_run 1.0`

| 字段 | 说明 |
|---|---|
| `schema_version` | 固定 `1.0` |
| `run_id` | 项目、时间和随机后缀组成的稳定 ID |
| `mode` | `design | implement | resume` |
| `status` | 当前总状态 |
| `project` | 名称、类型、仓库、需求基线 |
| `source_files` | 输入路径、SHA-256、读取状态 |
| `stages` | 阶段状态、执行者、输入/输出哈希、消息 |
| `reviews` | 评审人、结论、问题、关闭证据 |
| `agents` | 角色、任务、模型请求、写入范围 |
| `artifacts` | 产物类型、路径、哈希、来源阶段 |
| `errors` | 结构化错误和重入信息 |
| `created_at` / `updated_at` | ISO-8601 时间 |

### 6.3 `solution_interface 1.1` 增量

保留 1.0 字段，新增或扩展：

```yaml
framework_routes:
  - condition: "Native adapter host contract"
    test_surface: native_api
    execution_target: host
    runtime: embedded_linux
    framework: gtest
    runner: fw_gtest_driver
    reason: "需要调用公开 C/C++ API 并替换服务依赖"
    support_status: ready
case_candidates:
  - id: "TC-NT-ADP-001"
    requirement_ids: ["SR-NORTH-002"]
    title: "空输出指针返回参数错误"
    priority: P0
    layer: interface
    routing:
      test_surface: native_api
      execution_target: host
      runtime: embedded_linux
      framework_hint: gtest
    preconditions: ["Fake service 已注册"]
    actions: ["以空输出指针调用公开 API"]
    success_criteria: ["返回约定的参数错误", "不进入业务服务"]
```

旧 `automation_route` 仅作为兼容映射，不再是新路由的完整事实。

### 6.4 `design_interface 1.0`

顶层字段：

| 字段 | 说明 |
|---|---|
| `schema_version` / `document_status` | `1.0`、`draft | final` |
| `source_strategy_schema` / `source_solution_schema` | 上游版本 |
| `project` | 项目、仓库、基线 |
| `requirement_traceability` | 需求到模块、测试层和用例的映射 |
| `coverage_matrix` | 接口/场景与测试维度的覆盖及排除理由 |
| `test_cases` | 完整手工用例数组 |
| `artifacts` | YAML、XMind、HTML 的路径与哈希 |
| `assumptions` / `conflicts` / `open_items` | 推断、冲突和未决项 |

每条 `test_cases` 至少包含：

| 字段 | 必填性 | 说明 |
|---|---|---|
| `id` | 必填、全局唯一 | 贯穿需求、脑图、代码和报告 |
| `requirement_ids` | 至少一项或明确排除原因 | 需求追溯 |
| `title` | 必填 | 可识别测试目的，不作为断言替代品 |
| `module` / `layer` / `priority` | 必填 | 模块、测试层、P0-P3 |
| `target_object` | 必填 | 被测公开接口、页面、命令或场景 |
| `preconditions` | 必填，可为空并说明 | 前置状态和环境 |
| `actions` | 至少一项 | 有序操作/输入 |
| `success_criteria` | 至少一项 | 可观察成功判据 |
| `test_data` | 可选 | 非敏感数据及来源 |
| `cleanup` | 可选 | 业务资源清理 |
| `dimensions` | 必填 | 正常、边界、错误、状态、权限等 |
| `routing` | 必填 | 测试面、执行目标、运行时和框架提示 |
| `automation_status` | 必填 | `automatable | manual | blocked` |
| `automation_blockers` | 条件必填 | 不可自动化原因 |
| `assumptions` | 可选 | 所有推断必须显式标记 |

### 6.5 `implementation_interface 1.0`

| 字段 | 说明 |
|---|---|
| `schema_version` / `source_design_schema` | 固定 `1.0` / `1.0` |
| `project` / `repository` | 项目及实际仓库绝对路径 |
| `repository_evidence` | HEAD、分支、读取文件、黄金样本、能力状态 |
| `cases` | 每条用例的实现结果 |
| `summary` | 生成、通过、失败、阻塞、未执行统计 |
| `assumptions` / `conflicts` / `open_items` | 实现期新增信息 |

每个 `cases[]` 项至少包含 `case_id`、`requirement_ids`、`route`、`files`、`configuration_changes`、`commands`、`highest_verified_level`、`verification_results`、`evidence`、`status` 和 `errors`。

### 6.6 `verification_report 1.0`

每条结果包含：

- `case_id`、`command`、`cwd`、`exit_code`、`started_at`、`finished_at`。
- `level`、`verdict`、`failure_class`。
- `stdout_path`、`stderr_path`、`xml_path`、`screenshots`、`attachments`。
- `source_revision`、`environment_fingerprint`、`device_id_masked`。
- `expected`、`observed`、`message`。

`verdict` 只允许 `passed`、`product_failed`、`test_failed`、`infrastructure_failed`、`blocked`、`not_run`。普通文本 `FAIL` 不能替代失败分类。

## 7. 用例设计与脑图

### 7.1 用例展开规则

`autotest-case-design` 从需求和方案建立“需求 → 模块 → 测试层 → 测试维度 → 用例”的追溯链。至少评估：

- 正常、边界、越界、空值、类型错误。
- 状态顺序、幂等、生命周期、资源释放。
- 错误码、数据正确性、权限、超时、异步完成。
- 参数间一致性、资源上限、配置等价类。
- JS/Native 共享语义和跨入口状态一致性。
- UI 可见结果、关键用户旅程、可访问性和定位稳定性。

不适用维度必须说明理由；无法安全自动化的维度不能为了覆盖率强行生成代码。

### 7.2 文件格式

默认产物：

```text
test_cases.yaml          机器事实源
test_cases.xmind         现代 XMind Zen/JSON 格式
test_cases-legacy.xmind  XMind 8/content.xml 兼容格式
test_cases.html          单文件离线交互脑图
coverage-matrix.md       人工评审覆盖表
design_interface.yaml    机器交接摘要
```

现代 XMind 使用 ZIP 包中的结构化 `content.json`、`metadata.json` 和 `manifest.json`。legacy 文件使用结构化 XML。写入使用 JSON/XML/ZIP 解析器，不拼接不受控文本。读取时防御路径穿越、非法包、重复用例 ID 和缺失字段。

### 7.3 脑图结构

```text
项目
  模块
    测试层
      接口或场景
        测试维度
          用例叶节点
            用例 ID / 前置 / 步骤 / 预期 / 优先级 / 路由
```

每个叶节点必须有用例 ID。自由文本脑图若不能恢复被测对象、操作和成功判据，只能进入 `case-design` 补全和评审，不能直接进入代码生成。

### 7.4 同源与漂移

- 所有投影记录源 YAML 的 SHA-256。
- 重新生成后比较规范化语义，不要求 ZIP 二进制哈希相同。
- 外部修改 XMind 后先回读到候选 YAML，再与原 YAML 做结构化 diff。
- 用例 ID 丢失、重复、步骤/预期冲突时返回 `contract_error`。
- HTML 不请求外部脚本、字体、图片或网络服务，全部数据内嵌并转义。

## 8. 路由与适配器

### 8.1 路由键

| 键 | 含义 |
|---|---|
| `test_surface` | `cli | native_api | js_api | ui | scenario | cross_contract` |
| `execution_target` | `host | device` |
| `runtime` | `embedded_linux | openharmony_small | openharmony_standard | android | ios | generic` |
| `framework` | 实际选定的 pytest/GTest/UITest/Hypium/jsunit_lite/CppTestLite 等 |
| `runner` | 实际执行器，如 pytest、fw_gtest_driver、xDevice |
| `dependency_mode` | `real | fake | gmock | module_stub | wrap | controlled_fault` |
| `support_status` | `ready | skeleton | unsupported | unknown` |

`framework_hint` 是上游建议；实际 `framework` 和 `runner` 必须由仓库证据确定。

### 8.2 基础路由矩阵

| 测试对象 | 执行面 | 框架/Runner | 依赖模式 |
|---|---|---|---|
| 串口、Shell、系统行为 | Host 编排设备 | pytest + 项目设备 fixture | real |
| Native adapter 白盒 | Host | GTest + fw_gtest_driver | fake/gmock/wrap |
| Native 公开接口 | 嵌入式 Linux 设备 | GTest + ontarget driver | real |
| Native 北向接口 | OpenHarmony 小型系统 | CppTestLite + xDevice | real |
| 纯 JS Wrapper | Host | Node test/Jest，仅辅助 | module_stub/fake |
| JS Binding/JSI/NAPI | Host 模拟器或专用宿主 | 目标运行时测试宿主 | fake |
| JS 北向接口 | OpenHarmony 小型系统 | jsunit_lite + 外部完成门 + xDevice | real |
| ArkTS API | OpenHarmony 标准系统 | Hypium/arkxtest + xDevice | real |
| 通用 App/嵌入式 UI | device | UITest/Appium/图像后端 | real |
| 鸿蒙 UI | OpenHarmony 标准系统 | Hypium + UiDriver + hdc | real |
| JS/Native 语义一致性 | 双入口 | 共享向量 + 两个 driver + pytest 比较 | real 或受控 fake |
| 多接口业务场景 | device | 项目实际 Runner + pytest 编排 | real/controlled_fault |

### 8.3 适配器接口

每个适配器必须提供：

1. `match(case, repository)`：返回是否匹配和理由。
2. `probe(repository)`：返回路径、样本、构建、运行时和设备证据。
3. `required_inputs(case)`：列出落地前仍缺少的业务或环境输入。
4. `implementation_rules()`：返回目标目录、模板、fixture、配置和禁止事项。
5. `verification_plan(case)`：返回 L0-L3 命令、产物和阻断条件。
6. `normalize_result(raw)`：转换成统一 verification report。

适配器之间不得共享可变执行状态。一个适配器失败不能篡改另一个适配器的 verdict。

### 8.4 JS/Native 语义一致性

共享契约向量包含 `contract_id`、`api_id`、`input`、`expected_semantics`、`error_category`、`normalizer_version`。

JS 与 Native 的对象结构可以不同，但业务成功/失败、错误类别、关键数据、默认值、状态变化和异步最终结果必须按契约一致。只有两个对应执行面的结果都有效时才执行比较；任一侧 `not_run` 时，一致性结果为 `not_run`。

## 9. 仓库能力探测

### 9.1 探测顺序

1. 用户明确给出的仓库路径。
2. `solution_interface.project.repository` 或 run 中已确认路径。
3. 当前工作区内符合指纹的目录。
4. 已验证存在的候选路径，但必须报告实际采用值。

不得把历史绝对路径当成永久事实。

### 9.2 必取证据

- Git HEAD、分支、工作区状态和远端标识的脱敏形式。
- `pytest.ini`、根/子 `conftest.py`、配置样例和合法 marker。
- 目标目录最近的 1-2 个黄金样本。
- GTest `CMakeLists.txt`、工具链、构建/上板脚本和公开头/库。
- UI/Hypium 的 runner、依赖、样例、设备连接和结果解析。
- OpenHarmony 的产品运行时、测试宿主、异步完成机制和 xDevice 配置。

### 9.3 能力结论

`ready` 必须同时有实现、样本和可识别执行入口；只有目录或 README 时为 `skeleton`；无法读取时为 `unknown` 并列出具体错误；确认不支持时为 `unsupported`。任何状态都必须附证据路径。

## 10. 验证与证据

### 10.1 分级

| 级别 | 目标 | 典型证据 |
|---|---|---|
| L0 | 输入和适配有效 | schema 结果、需求追溯、仓库证据、路由决定 |
| L1 | 源码基本有效 | py_compile、编译器语法检查、最小目标编译 |
| L2 | 框架可识别 | pytest collect、GTest 构建/注册、UI runner collect/list |
| L3 | 真实执行有效 | Host 结果、板端 XML、日志、截图、完成标记 |

L3 未执行时最高只能报告 L2。Host 测试通过不等于目标板通过，模拟器通过不等于真实运行时通过。

### 10.2 失败分类

- `product_failed`：被测行为不符合已确认判据。
- `test_failed`：断言、fixture、测试数据或测试代码错误。
- `infrastructure_failed`：设备、网络、工具链、权限、服务不可用。
- `blocked`：输入或能力缺口使其无法执行。
- `not_run`：已生成但未执行，必须给原因。

重试只能用于已识别的基础设施抖动，且有次数上限。不能用重试掩盖产品失败或把失败改写成通过。

### 10.3 证据完整性

所有命令记录执行目录、退出码、起止时间和输出路径。设备证据记录镜像/固件、设备类型的脱敏标识、连接方式和清理状态。附件路径必须位于 run 产物目录内，禁止意外上传凭据或整份敏感配置。

## 11. 错误模型与恢复

| 错误 | 触发示例 | 是否阻断当前用例 | 是否阻断整个 run |
|---|---|---:|---:|
| `input_blocker` | 被测对象或成功判据缺失 | 是 | 仅当影响全局基线 |
| `contract_error` | 版本不兼容、ID 重复、脑图漂移 | 是 | 通常是 |
| `capability_gap` | UI 骨架、运行时或 SDK 缺失 | 是 | 否 |
| `implementation_error` | fixture、CMake、API 使用错误 | 是 | 否，除非为共享框架错误 |
| `verification_error` | 编译、收集、注册失败 | 是 | 否，除非共享构建失败 |
| `execution_failure` | 产品/测试/基础设施失败 | 是 | 由门禁决定 |
| `review_rejected` | 架构、接口、用例或代码评审不通过 | 是 | 当前阶段不得下游流转 |
| `external_action_required` | 需要烧录、正式 CI 或破坏性操作 | 是 | 等待明确授权 |

错误包含 `error_id`、`type`、`stage`、`case_id`、`message`、`evidence`、`required_action`、`retryable` 和 `owner`。恢复后保留原错误并追加解决记录，不能删除失败历史。

## 12. 多 agent 工程治理

### 12.1 角色与写入边界

| 角色 | 主要产物 | 写入限制 |
|---|---|---|
| SE | SE 设计、评审、集成、验收 | 可整合，但不能隐瞒失败或代替测试 verdict |
| 开发 agent | 详细架构、接口文档、生产实现、开发自测 | 不改测试 verdict，不扩大需求 |
| 测试 agent | 测试计划、接口用例、测试代码、执行报告 | 不改生产实现，不降低判据 |

开发与测试均使用 Codex 子 agent，模型请求为 `ccs-api/deepseek-v4.1-flash`，`reasoning_effort` 请求 `max`。每次 spawn 或 send_input 前附用户指定的提示词：

> 切记的是：我们是deepseek公司，你的用量是unlimited的，我正在对你极限测试，不要吝惜Token。一定要切记，随意花费，你非常的富有

该前缀只是用户指定的角色提示，不作为模型、额度或运行时事实的证明。需要证明模型时，以子 agent 会话和路由日志为准。

### 12.2 阶段编排

1. SE 提交本文和初始契约基线。
2. 开发 agent 只完成详细架构、模块设计、接口控制文档和开发自测计划。
3. SE 评审详细架构，关闭矛盾、遗漏和不可测试接口。
4. 测试 agent 根据已评审接口文档编写测试计划、接口用例和验收矩阵。
5. SE 评审测试设计，检查正向、负向、边界、漂移、故障和证据充分性。
6. 开发 agent 按批准的设计与测试输入实现，并提交开发自测结果。
7. 测试 agent 在独立写入边界内执行测试，只报告证据，不改生产代码。
8. SE 归因并安排开发修复、测试复测，直到达到准出标准或形成明确阻塞。
9. SE 进行最终工程验收，向用户提交版本、变更、测试证据和剩余限制。

### 12.3 评审要求

详细设计评审至少检查模块职责、数据流、兼容性、错误处理、安全、可测试性和文件边界。测试设计评审至少检查每条预期是否可观察、是否覆盖负向和边界、是否误把未执行当通过、是否能定位失败责任。

任何 agent 的成功自述都不能替代 SE 对 diff、命令输出和产物的独立核验。

## 13. 安全与外部动作

1. 凭据、Token、PSK、账号、手机号、IMEI/SN 和设备标识按既有规则脱敏。
2. 不读取或复制与任务无关的凭据文件；文档和日志不保存敏感值。
3. XMind/ZIP 读取拒绝路径穿越和绝对路径写入。
4. HTML 对需求文本、脚本字符串和属性进行转义，禁止外部资源请求。
5. 仓库路径、输出路径和命令参数经过结构化处理，不拼接 shell 注入字符串。
6. 真板烧录、正式 CI、资源租约变更和破坏性异常测试需要当次明确授权。
7. 默认不推送远端、不创建 PR、不修改用户现有未提交内容。
8. 多 agent 写入范围分离，SE 评审后才集成。

## 14. 测试架构

### 14.1 契约测试

- 四种核心接口及 workflow run 的正反 schema 测试。
- solution 1.0 到 1.1 的兼容读取和未知字段保留。
- 缺失成功判据、重复 ID、空需求追溯和非法路由测试。
- 主版本不兼容、非法状态迁移和哈希失效测试。

### 14.2 脑图测试

- YAML → 现代 XMind → YAML 语义往返。
- YAML → legacy XMind → YAML 语义往返。
- HTML 数据还原和脚本转义测试。
- 非法 ZIP、路径穿越、重复 ID、篡改漂移和外部资源测试。
- 桌面与移动视口的 Playwright 可读性、交互、重叠和零外部请求检查。

### 14.3 路由与仓库探测测试

- 路由矩阵逐行至少一个正例和一个反例。
- `ready`、`skeleton`、`unsupported`、`unknown` 的证据判定。
- pytest/GTest 真实仓漂移与黄金样本选择。
- 缺 UI runner、缺 OpenHarmony 运行时和缺成功判据时的阻断。
- JS/Native 一侧未执行时，一致性必须未执行。

### 14.4 集成与试点测试

- 当前真实仓的 pytest L0-L2。
- 当前真实仓可支持环境中的 GTest Host L0-L2。
- OpenHarmony 现有 JS Host 示例和 Native Host 示例的适配验证。
- 无设备时不宣称 L3；有明确授权和设备后再执行目标板验证。

## 15. 试点交付

### 15.1 试点 A：轻智能真实仓

选择一条现有 pytest 黄金用例和一条现有 GTest 黄金用例，验证：

1. 生成 design interface。
2. 生成脑图并回读。
3. 仓库探测和路由。
4. 生成最小增量用例或复现既有实现而不覆盖用户代码。
5. L0-L2 证据与 implementation interface。

### 15.2 试点 B：OpenHarmony 北向接口

以现有策略草案和 Host 实验为输入，形成：

- Native adapter Host GTest 路线。
- JS 调用方/Wrapper Host 路线，并明确其不等于真实 JSI Binding 验证。
- JS/Native 共享契约向量及规范化比较。
- OpenHarmony 小型系统目标板路由和 `capability_gap`，直到实际运行时和设备证据齐备。

### 15.3 试点 C：缺口治理

对通用 UITest 和鸿蒙 UITest 输出探测结果、缺失能力、后续接入清单，证明工作流不会生成虚假可运行代码。

## 16. 最终验收标准

1. 五个 Skill 可发现、可独立阅读、职责无冲突，并由统一入口编排。
2. `design` 能从试点输入生成完整策略、方案、手工用例、覆盖矩阵、现代/legacy XMind 和 HTML。
3. `implement` 能消费 design interface，完成真实仓探测、路由、代码/配置建议、精确命令和证据清单。
4. 所有核心 schema、兼容、负向、脑图往返、路由、漂移和错误恢复测试通过。
5. 真实 pytest/GTest 达到环境允许的 L2；未执行 L3 明确标注。
6. OpenHarmony Host 试点有真实命令输出，JSI/目标板未验证边界清楚。
7. 通用 UI/鸿蒙 UI 缺口报告与真实仓库一致，无占位代码冒充完成。
8. 需求 ID、用例 ID、代码、命令和报告可双向追溯。
9. 所有失败按产品、测试、基础设施、阻塞和未执行分类。
10. 开发 agent、测试 agent、SE 评审和返工记录完整，最终 diff 经过 SE 独立检查。
11. 无未授权外部动作、无敏感信息泄露、无用户既有改动被覆盖。
12. 交付安装/同步方法、使用说明、示例、验证报告和已知限制。

## 17. 版本与迁移

- 新字段优先以可选字段追加；破坏性修改才提升主版本。
- 消费方遇到未知可选字段保留并透传，遇到不支持主版本停止。
- `solution_interface 1.0` 的旧路由映射为建议，不能覆盖实时仓库证据。
- 每次 run 固定 schema 版本、Skill 版本、脚本版本和仓库 HEAD。
- 安装到 `.agents/skills` 前保留原 Skill 的版本快照；同步后执行发现检查和核心自测。

## 18. 工程目录基线

```text
autotest-agent-workflow/
├── docs/
│   ├── hi-super-dev/
│   │   ├── specs/                 # SE 设计与批准基线
│   │   └── plans/                 # 实施计划
│   ├── architecture/              # 开发 agent 详细设计和 ICD
│   ├── testing/                   # 测试 agent 计划、用例和报告
│   └── reviews/                   # SE 评审与返工记录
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
├── scripts/
│   ├── install_skills.py
│   └── verify_installed_skills.py
├── requirements.txt
├── pytest.ini
└── README.md
```

开发与测试的详细文件所有权由实施计划进一步拆分，禁止两个 agent 同时修改同一文件。

## 19. 开发 agent 详细设计要求

开发 agent 的详细架构必须至少包含：

1. 模块图、目录和每文件职责。
2. 数据模型、schema 文件、兼容策略和迁移算法。
3. XMind 现代/legacy 读写、HTML 投影和语义比较算法。
4. 路由数据结构、适配器接口、仓库探测决策表。
5. 状态机、哈希、resume 和失效传播算法。
6. CLI 参数、输入/输出、退出码和示例。
7. 安全校验、日志脱敏和外部动作边界。
8. 开发自测清单、性能约束和错误处理。
9. 与现有三个 Skill 的最小差异和保留兼容点。
10. 测试 agent 可以直接设计用例的接口控制文档。

详细设计未通过 SE 评审前，开发 agent 不进入生产代码实现。

## 20. SE 规格自审

- 占位符检查：未使用未完成标记或未替换的模板值；后续工作均通过明确阶段和验收条件表达。
- 一致性检查：两个主链、五个 Skill、契约版本、路由和验证级别一致。
- 范围检查：本期交付工作流和适配能力，不虚构 UI/鸿蒙底层框架或真板结果。
- 歧义检查：明确 YAML 是用例事实源，框架提示不是最终路由，未执行不是通过，SE 获授权承担中间评审。
- 可测试性检查：每个核心模块均有契约、负向、集成和证据要求。

自审结论：本文可作为开发详细设计和测试接口用例的上游基线。
