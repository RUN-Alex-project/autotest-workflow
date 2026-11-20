# Agent 自动化测试工作流验证策略

| 项目 | 值 |
|---|---|
| 文档版本 | 1.1 |
| 日期 | 2026-11-18 |
| 状态 | Task 3 测试设计，Needs fixes 针对性修订 |
| 适用用例 | `docs/testing/interface-test-cases.yaml` 中 418 条用例 |
| 核心原则 | 真实执行、静态检查、Playwright、真实仓、Host、设备和 not_run 必须分层记录 |

设计映射和执行证据是两种独立状态：

- `mapped` 只表示测试 ID、前置、输入、动作、期望和 evidence 已定义。
- `formal evidence` 只来自当前 run 的真实命令、域工件、人工 acceptance item 或 SE 外部证据。
- 没有 formal evidence 时，验收项只能是 `not_run` 或 `blocked`；`mapped` 永远不等于 `passed`。

## 1. 目标

本策略规定每类测试应该在哪一层证明、需要什么证据，以及哪些结论不能由该层外推。它防止以下假通过：

- 把 schema 合法当作产品行为 passed。
- 把 fixture 通过当作真实仓通过。
- 把 Host 通过当作目标板通过。
- 把一侧 JS/Native 通过当作双侧一致性通过。
- 把 Playwright 未运行时当作 HTML 交互通过。
- 把 `not_run`、skip、xfail 或脚手架存在计入 passed。
- 把安装目录存在当作 Skill 可发现、契约正确或已授权上传。

## 2. 验证层级

### V0 静态契约检查

适用：

- 23 个 schema 文件数量、`$id`、本地 `$ref`、分类和 meta-validation。
- 固定枚举、版本字符串、required fields、YAML/JSON 语法。
- HTML 静态 CSP、外部资源字符串和包结构。
- README/安装/限制文档章节索引。

典型测试 ID：`TEST-SCHEMA-001`、`TEST-SCHEMA-002`、`TEST-RENDER-015`、`TEST-RENDER-021`、`TEST-INSTALL-015`。`TEST-INSTALL-015` 仍必须抽取五个 Skill 的可独立阅读、主职责和边界冲突结果；静态检查不能证明真实安装。

证据：

- 文件清单和 SHA-256。
- schema `$ref` 图与断链清单。
- 静态扫描命中位置。
- 固定章节/命令索引。

边界：静态检查不证明命令行为、浏览器交互、真实仓、Host 或设备。

### V1 CLI 契约与 fixture 执行

适用：

- 参数、help、stdout JSON、退出码、错误类型。
- solution 归一化、design snapshot、workflow run/event、probe/route 模型。
- XMind/legacy 回读、语义 diff、resume plan。
- 安全 fixture、原子写、路径/哈希/脱敏。

典型测试 ID：`TEST-COMMON-*`、`TEST-VALIDATE-*`、`TEST-NORMALIZE-*`、`TEST-DRAFT-*`、`TEST-READ-*`、`TEST-COMPARE-*`、`TEST-PROBE-*`、`TEST-ROUTE-*`、`TEST-WORKFLOW-*`、`TEST-RESUME-*`、`TEST-ACCEPT-*`。

证据：

- 完整 argv/cwd/环境白名单。
- 原始 stdout/stderr、退出码。
- 输出文件 schema、SHA-256 和读回结果。
- 前后输入/用户文件哈希。

边界：fixture 通过只证明契约实现，不证明真实产品仓、Host 工具链或设备。公开 CLI 必须通过 subprocess argv 执行；内部 callable/单元/集成用例必须使用显式 `harness.kind`、`harness.callable` 和 `harness.argv`，不得把内部结果伪装成 CLI 退出码。测试需要失败注入时只允许 pytest monkeypatch 公开 callable，不要求生产 test hook。

### V2 Playwright Chromium

适用：

- HTML 转义后的页面可见文本。
- 树折叠/展开、搜索、优先级/状态/模块/层过滤、详情、URL hash。
- 键盘导航、焦点样式、可访问名称。
- 1440x900 桌面和 390x844 移动的横向溢出、文本重叠、抽屉行为。
- CSP 自交互可用、零外部请求、console error、download/upload/navigation。
- 大用例集首批渲染和详情按需加载。

典型测试 ID：`TEST-RENDER-014`、`TEST-RENDER-015`、`TEST-RENDER-016`、`TEST-RENDER-017`、`TEST-RENDER-018`、`TEST-RENDER-019`、`TEST-RENDER-020`。

证据：

- 桌面/移动截图。
- `page.evaluate` 得到的 scrollWidth、bounding boxes、可见节点数。
- console、request、websocket、download、popup、navigation 事件列表。
- hash 定位前后 URL 和选中详情。
- accessibility snapshot。

边界：浏览器缺失、Chromium 启动失败或页面无法打开时，结果是 `blocked` 加 `infrastructure_failed/toolchain_missing` 或 `infrastructure_failed/service_unavailable`，不能以静态字符串扫描代替。

### V3 临时集成链

适用：

- design -> render/read/compare -> DESIGN_REVIEW。
- implement -> probe/route -> implementation/verification。
- draft 13 入口全链。
- record-stage、resume、formal acceptance/release。
- source/run archive 双路径双 hash 和 two-run isolation。
- py_compile/cache/build 输出隔离。
- install 到临时 target + verify。

典型测试 ID：`TEST-E2E-001` 至 `TEST-E2E-010`，以及 integration 组中所有非外部 marker 用例。

证据：

- 完整 `workflow_run`、stage history、summary 和 artifact registry。
- domain artifacts、schema、语义 hash、source/run hash。
- output-dir 文件树。
- 临时 target/run 的文件前后 hash。
- `variant_evidence` 中每个 `variant_id` 的独立 argv、退出码、错误类型和断言结果。

边界：临时集成链可以真实执行生产 CLI，但所有仓库、Skill 和设备均为 fixture/临时副本，不证明真实环境。

### V4 真实仓库只读探测

适用：

- 真实 pytest/GTest/OpenHarmony 仓库 HEAD、branch、dirty、status digest。
- 配置、CMake、工具链、runner、样本和黄金文件证据。
- probe 四态和 route 决定。
- UI/Hypium 缺口。
- 仓库前后文件/Git status 不变。

典型测试 ID：`TEST-PROBE-002`、`TEST-PROBE-013`、`TEST-PROBE-014`、`TEST-PROBE-016`、`TEST-PILOT-009`、`TEST-PILOT-010`。

证据：

- `git rev-parse HEAD`、`branch --show-current`、`status --porcelain=v1`。
- 探测到的相对文件路径、SHA-256、脱敏摘录。
- probe JSON 和 route JSON。
- 探测前后 Git status 和文件哈希集合。

边界：只读探测不执行构建或测试，不产生 L2/L3。

### V5 真实仓 test execution 和 Host 执行

适用：

- 真实 pytest collect（L2）。
- 真实 GTest out-of-tree build/test registration（L1/L2）。
- OpenHarmony Native Host、pure JS Wrapper Host、JSI/NAPI Binding Host。
- Host JS/Native shared-vector comparison。

典型测试 ID：`TEST-PILOT-001`、`TEST-PILOT-002`、`TEST-PILOT-003`、`TEST-PILOT-004`、`TEST-PILOT-005`、`TEST-PILOT-006`、`TEST-PILOT-007`、`TEST-VERIFY-006`、`TEST-VERIFY-007`、`TEST-VERIFY-017`、`TEST-VERIFY-018`。

证据：

- 真实仓库 HEAD/status 和输出目录。
- 命令 argv、cwd、环境白名单、退出码、起止时间。
- pytest JUnit/collect、GTest build/test list、JS Host stdout/stderr。
- environment fingerprint 和 artifact paths。
- 源树前后哈希。

边界：

- Host pytest/GTest 最高 L2。
- JSI/NAPI Host fake 不等于真实 JSI 运行时。
- pure JS Wrapper Host 不等于 JSI Binding。
- Host 结果不能标记为目标板 L3。

### V6 目标设备 L3

适用：

- 目标板命令、板端 XML/日志/截图/完成标记。
- 真实设备 JS/Native 入口和共享向量。
- 设备镜像、连接、清理和环境指纹。

典型测试 ID：`TEST-VERIFY-010`、`TEST-VERIFY-011`、`TEST-PILOT-008`。

证据：

- 当次 `authorization 1.0`，action/target/期限匹配。
- 设备脱敏 ID、镜像/固件、连接方式、命令 argv、退出码。
- 板端 XML、日志、截图和清洗后的证据路径。
- `source_revision`、`environment_fingerprint`、`timeout` 和重试记录。

边界：无授权、无设备、无镜像、无证据目录、XML 缺失或连接失败时，L3 为 `not_run` 或 `infrastructure_failed`，不得以 Host 结果替代。

### V7 安装同步

适用：

- `install_skills.py` dry-run/apply。
- 临时 target 上五个 Skill 的版本、frontmatter、handoff contract、hash。
- `verify_installed_skills.py` 发现和一致性检查。

典型测试 ID：`TEST-INSTALL-001` 至 `TEST-INSTALL-015`、`TEST-E2E-009`。

证据：

- source/target before-after 文件树和 SHA。
- dry-run/apply stdout。
- backup 版本/hash 清单。
- 5/5 发现、missing/mismatch 清单。

边界：

- 临时 target 通过不等于真实用户 Skill 根已更新。
- 安装成功不等于上传、CI、设备或 release 授权。
- 本设计阶段禁止写真实 `.agents/skills`。

### V8 人工与 SE 外部证据

适用：

- `TEST-PILOT-012` 真实 pilot 分类报告的人工复核。
- `EXT-SE-FINAL-DIFF-REVIEW` 最终 diff、最终提交 SHA、开发/测试记录、SE 独立评审和返工记录。

证据：

- manual acceptance item 的 `evidence_id`、owner、reviewer、`evidence_path`、SHA-256 和 `reviewed_at`。
- 真实 pytest/GTest/OpenHarmony evidence bundle，不使用 `tests/fixtures/tmp` 合成报告。
- final diff、commit SHA、SE status、open blockers、返工链接和 owner=SE。

边界：本设计阶段 `TEST-PILOT-012` 和 `EXT-SE-FINAL-DIFF-REVIEW` 都是 `not_run`。人工证据必须登记到当前 run，不能由静态检查、workflow fixture 或 Agent 自述替代。

## 3. 环境与证据矩阵

| 层级 | 真实执行 | 允许证明 | 不允许外推 | 典型 verdict |
|---|---|---|---|---|
| V0 静态 | 文件读取/解析 | schema/结构/文档索引 | 命令行为、产品通过 | `passed` 仅静态结论 |
| V1 CLI fixture | 命令真实运行 | 接口契约、负向、工件 | 真实仓/设备 | passed/product_failed/test_failed/blocked |
| V2 Playwright | Chromium 真实运行 | HTML 行为和零请求 | XMind 客户端/设备 | passed 或 blocked |
| V3 临时集成 | CLI 真实运行 | 链式状态、证据、隔离 | 真实环境适配 | passed 以 fixture 范围 |
| V4 真实仓只读 | Git/文件真实读取 | probe/route/evidence | L2/L3 | ready/skeleton/unknown |
| V5 真实仓/Host | 命令真实运行 | L0-L2/Host 结果 | 目标板 L3 | passed 或明确 failure |
| V6 设备 L3 | 当次授权下真实运行 | 目标设备结果 | 其他设备/其他镜像 | passed/not_run/infra |
| V7 临时安装 | 临时目录真实写入 | 安装/发现/契约 | 真实 Skill 根已更新 | passed/blocked |
| V8 人工/SE 外部 | 当前 run 证据复核 | pilot 分类、final diff/review | 其它 run 或 fixture 报告 | not_run/passed/failed |

## 4. 证据命名与归档

每次执行使用独立 run 根；禁止把运行日志写入真实仓库、项目源码根或用户目录。

```text
<run-dir>/
├── commands/<test-group>.stdout.log
├── commands/<test-group>.stderr.log
├── junit/<test-group>.xml
├── playwright/desktop.png
├── playwright/mobile.png
├── playwright/requests.json
├── artifacts/
├── pilot/
│   ├── pytest/
│   ├── gtest-host/
│   └── openharmony/
├── environment.json
└── test-report.md
```

证据 ID 规则：

- 执行证据使用稳定测试 ID、case ID、contract ID、vector ID、side、level、attempt。
- 多 fixture 用例使用稳定 `variant_id`；每个 variant 写入 `evidence/variants/<variant_id>.json`。
- 文件证据同时记录原始 SHA-256 和规范化语义 SHA-256。
- 机器事件记录 source path/hash 与 run path/hash，二者不可互换。
- 日志、设备 ID、URL 和敏感字段在落盘前脱敏；脱敏失败则只保留哈希和错误说明。

## 5. verdict 与 failure_class

| 情况 | verdict | failure_class | 说明 |
|---|---|---|---|
| 成功判据被当前层级真实观察 | `passed` | `null` | 只对当前环境成立 |
| 被测产品不符合已确认判据 | `product_failed` | `null` | 保留期望/观察 |
| 测试断言/fixture/数据/测试代码错误 | `test_failed` | `assertion_error`/`fixture_error`/`test_data_error`/`test_code_error` | 不归因产品 |
| 工具链/设备/网络/权限/服务/超时 | `infrastructure_failed` | 允许的基础设施类 | 可有限重试 |
| 缺业务/能力输入 | `blocked` | `null` | 必须有 reason_code |
| 计划已生成但未执行 | `not_run` | `null` | reason_code 如 execution_not_requested |

失败分类优先级：

1. 输入/schema/路径/格式/安全错误先于业务执行。
2. 未授权外部动作是 `external_action_required`，不启动动作。
3. 已执行不符判据先判断 `product_failed`、`test_failed` 或 `infrastructure_failed`。
4. 缺输入或能力归 `blocked`。
5. 未请求执行归 `not_run`。

`FAIL`/`ERROR` 文本、非零退出码、日志中出现“passed”或目录存在都不是分类依据。

## 6. 失败重试

- 只有已证明的 `infrastructure_failed` 可重试。
- 每个错误最多 2 次重试；每次 attempt 有独立 result ID 和证据。
- `product_failed`、`test_failed`、`blocked`、`not_run` 不通过重试变成 passed。
- 失败后必须保留第一次原始证据；重试成功不能删除先前失败。
- 网络/工具链重试需记录环境变化，不能手工改断言或跳过测试。

## 7. 测试运行模式

### 7.1 默认模式

`pytest` 默认只运行 fixture、临时目录和静态检查；真实仓、OpenHarmony、设备、安装真实 target 均需显式 marker/环境。

### 7.2 `real_repo`

必须提供 `AUTOTEST_REAL_REPO` 等显式环境路径，测试前置：

- 路径存在且是 Git 仓。
- 输出目录不在仓库内。
- 记录 HEAD/status 和文件哈希。
- 只读 probe 不改仓库。

### 7.3 `openharmony`

必须显式提供 Native Host、JS Host、Binding Host 路径及各自 runner；不得使用历史绝对路径或不存在目录自动 skip-pass。

### 7.4 `device`

必须显式提供设备、镜像、连接配置、授权、清理策略和输出目录；没有时测试 `verification_report` 应生成 `not_run`，而不是执行假命令。

### 7.5 `install`

只使用临时 target；源为仓库 `skills/`。真实用户 Skill 根只读比较 hash，不写入。

## 8. 验收映射策略

`acceptance-matrix.md` 将 SE 第 16 章 12 条标准映射到具体测试 ID，但该映射不是通过证据。执行阶段还必须在 JSON matrix 中声明：

- `run_id`、project、requirement baseline。
- `source_design_sha256`、`source_test_cases_sha256`。
- 每个 case 的 `acceptance_mode`、reason、owner、requirement_refs、evidence_ids、exclusion_review_id。
- automated items、manual items、accepted exclusions、uncovered/open blockers。
- 每个 evidence ID 的 domain 归属，禁止自动/人工/exclusion 交叉复用。
- `TEST-PILOT-012` 的人工 item status 和真实 pilot source hashes。
- `EXT-SE-FINAL-DIFF-REVIEW` 的最终 diff、commit、SE reviewer、status 和返工记录；它属于外部 acceptance evidence，不是 workflow fixture。

文档矩阵只解释设计覆盖；机器 gate 只读 run-relative JSON 与 report。任一未闭合 scope 都必须产生 `acceptance_eligible=false`，不能人工手填 true。

## 9. not_run 规则

以下情况必须使用 `not_run`，并记录原因：

- 设计阶段没有生产实现或测试实现。
- Playwright/Chromium 不可用。
- 真实仓库路径未提供或不可读。
- 真实 Host 工具链未提供。
- 设备/镜像/授权/连接/证据目录缺失。
- 只生成 verification plan，未给 `--execute`。
- 用户未授权安装、CI、push、PR、烧录或破坏性测试。

`not_run` 不能出现在 passed 数字中，不能设置 `highest_verified_level` 更高，不能作为 acceptance matrix 的 automated evidence 或 manual passed evidence。

人工/外部证据在未产生时必须使用 `not_run`；`mapped`、`static_check` 和 fixture 只能保持 `blocked`/`not_run`，不能把 ACC-16.9、ACC-16.10 或 ACC-16.12 预填为通过。

## 10. 停止与安全边界

立即停止相关组：

- 冻结输入或 approval 变化。
- 任何允许根外写入、symlink 逃逸或源文件覆盖。
- secret scanner 命中明文凭据。
- 未授权设备、CI、push、PR、烧录或安装动作被执行。
- 测试仓/用户工作区出现意外 cache/build/log。

停止不等于通过；应记录 `blocked`、`infrastructure_failed` 或 `security_violation`，并把 owner/required_action 交给相应角色。

## 11. 设计阶段边界

本次 Task 3 只完成测试计划、接口用例、验收映射和验证策略。以下均未执行：

- 生产 CLI/pytest suite。
- Playwright。
- 真实 pytest/GTest 仓 pilot。
- OpenHarmony Host/JSI/NAPI pilot。
- 设备 L3、烧录、CI、push、PR。
- 真实 Skill 安装/同步。

任何“实现已通过”“真实仓已通过”“Host 已通过”“板端已通过”“安装已完成”的表述都超出本阶段证据范围。
