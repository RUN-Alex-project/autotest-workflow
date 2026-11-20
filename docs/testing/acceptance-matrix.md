# Agent 自动化测试工作流验收矩阵

| 项目 | 值 |
|---|---|
| 文档版本 | 1.1 |
| 日期 | 2026-11-18 |
| 状态 | 产品设计映射完成；最终真实证据未产生 |
| 当前 frozen SE head | `ce85f33de59b1936df68944fb9a1b3ee54050bcc` |
| 上游 | SE 规格第 16 章 12 条最终验收标准 |
| 用例清单 | `docs/testing/interface-test-cases.yaml`，418 条 |
| 设计映射状态 | `12/12 MAPPED`，只表示存在测试设计，不表示执行通过 |
| 正式证据状态 | `NOT_RUN/BLOCKED`；本文件不声明任何验收通过 |

## 1. 使用说明

本文件严格区分两种状态：

1. `design mapping`：SE 第 16 章标准已映射到测试 ID 和可观察断言。
2. `formal acceptance evidence`：生产实现、测试实现、真实仓、Host、设备、Playwright、人工复核和 SE 外部检查实际产生并被当前 run 登记的证据。

`mapped` 不是 `passed`。没有真实证据时，正式状态只能是 `not_run` 或 `blocked`。每条标准至少映射到真实命令、输出 schema、Playwright、真实仓库、Host、安装或正式门禁测试，不以“文档存在”作为唯一证据。

正式执行时，测试 agent 必须另外生成 `docs/testing/acceptance-matrix-<run_id>.json`，并使用 `acceptance-matrix 1.0`、当前 design/test hash、`case_scopes`、automated `items`、`manual_acceptance_items`、accepted exclusion 的 SE review 和 verification report。该 JSON 才是 `record-stage acceptance_gate` 的机器输入；本 Markdown 不参与正式 gate hash。

## 2. 12 条验收标准映射

### ACC-16.1 五个 Skill 可发现、可独立阅读、职责无冲突并由统一入口编排

关联需求：`SE-16.1`、`SE-17`、`SE-18`

实际测试 ID：

- `TEST-COMMON-001`
- `TEST-INSTALL-001`
- `TEST-INSTALL-002`
- `TEST-INSTALL-003`
- `TEST-INSTALL-006`
- `TEST-INSTALL-010`
- `TEST-INSTALL-012`
- `TEST-INSTALL-014`
- `TEST-INSTALL-015`
- `TEST-WORKFLOW-002`
- `TEST-WORKFLOW-007`
- `TEST-WORKFLOW-024`
- `TEST-E2E-001`
- `TEST-E2E-002`
- `TEST-E2E-009`

可观察证据：五个 Skill 的 `SKILL.md`/frontmatter/version/handoff contract 清单；`TEST-INSTALL-015` 抽取 identity、description、主职责、输入/输出边界；`independently_readable_skills=5`、`primary_responsibility_sections=5`、`overlapping_primary_responsibilities=[]`。同时检查安装 dry-run、临时 target apply、5/5 发现和统一入口 stage 编排。

执行边界：安装测试只使用临时 target，不修改真实已安装 Skill。设计映射为 mapped，正式证据状态为 `NOT_RUN`；需要生产 Skill 和真实安装验证后才能关闭。

### ACC-16.2 design 能从试点输入生成完整策略、方案、手工用例、覆盖矩阵、现代/legacy XMind 和 HTML

关联需求：`SE-16.2`、`SE-3.2`、`SE-7`

实际测试 ID：

- `TEST-WORKFLOW-001`
- `TEST-WORKFLOW-002`
- `TEST-WORKFLOW-024`
- `TEST-RENDER-001`
- `TEST-RENDER-002`
- `TEST-RENDER-003`
- `TEST-RENDER-014`
- `TEST-RENDER-015`
- `TEST-RENDER-016`
- `TEST-RENDER-017`
- `TEST-READ-001`
- `TEST-READ-002`
- `TEST-READ-008`
- `TEST-READ-009`
- `TEST-READ-019`
- `TEST-COMPARE-001`
- `TEST-E2E-001`

可观察证据：`workflow_run` 阶段/状态；strategy、solution、test_cases、design_interface；Zen/legacy XMind、HTML、coverage matrix、manifest；两种格式回读语义一致；Playwright 桌面/移动截图和零外部请求。

执行边界：设计和投影 fixture 可以真实执行；OpenHarmony 草稿输入必须使用 `TEST-DRAFT-*` 的显式 `--allow-draft`，仍为非正式结果。

`TEST-READ-008/009` 在本项仅作为脑图往返辅助引用；其主验收归属为 ACC-16.4。

### ACC-16.3 implement 能消费 design interface，完成真实仓探测、路由、代码/配置建议、精确命令和证据清单

关联需求：`SE-16.3`、`SE-8`、`SE-9`

实际测试 ID：

- `TEST-PROBE-001`
- `TEST-PROBE-002`
- `TEST-PROBE-012`
- `TEST-PROBE-013`
- `TEST-PROBE-014`
- `TEST-ROUTE-001`
- `TEST-ROUTE-002`
- `TEST-ROUTE-003`
- `TEST-ROUTE-004`
- `TEST-ROUTE-005`
- `TEST-ROUTE-006`
- `TEST-ROUTE-007`
- `TEST-ROUTE-008`
- `TEST-ROUTE-009`
- `TEST-ROUTE-010`
- `TEST-ROUTE-011`
- `TEST-ROUTE-012`
- `TEST-ROUTE-040`
- `TEST-ROUTE-042`
- `TEST-WORKFLOW-007`
- `TEST-WORKFLOW-011`
- `TEST-WORKFLOW-025`
- `TEST-VERIFY-001`
- `TEST-VERIFY-005`
- `TEST-PILOT-001`
- `TEST-PILOT-002`
- `TEST-E2E-002`

可观察证据：`TEST-PILOT-001/002` 提供真实仓库 HEAD/status、真实命令行和前后文件哈希；probe evidence IDs 与 route adapter/framework/runner/dependency mode 必须一致；`TEST-E2E-002` 必须断言 `implementation files` 非空、role 合法、建议代码内容不是占位符、`configuration_changes` 语义非空、commands 引用实际建议文件，并建立 result ID 双向追溯。

执行边界：fixture 集成只能证明模型和命令编排；正式证据必须等待 `TEST-PILOT-001/002` 真实执行。当前正式状态为 `NOT_RUN`，fixture 通过不得替代真实仓结果。

### ACC-16.4 所有核心 schema、兼容、负向、脑图往返、路由、漂移和错误恢复测试通过

关联需求：`SE-16.4`、`SE-6`、`SE-7`、`SE-11`

实际测试 ID：

- `TEST-SCHEMA-001`
- `TEST-SCHEMA-002`
- `TEST-SCHEMA-003`
- `TEST-SCHEMA-004`
- `TEST-SCHEMA-005`
- `TEST-SCHEMA-006`
- `TEST-SCHEMA-007`
- `TEST-SCHEMA-008`
- `TEST-SCHEMA-009`
- `TEST-SCHEMA-010`
- `TEST-SCHEMA-011`
- `TEST-SCHEMA-012`
- `TEST-SCHEMA-013`
- `TEST-SCHEMA-014`
- `TEST-SCHEMA-015`
- `TEST-SCHEMA-016`
- `TEST-SCHEMA-017`
- `TEST-SCHEMA-018`
- `TEST-SCHEMA-019`
- `TEST-SCHEMA-020`
- `TEST-SCHEMA-021`
- `TEST-SCHEMA-022`
- `TEST-SCHEMA-023`
- `TEST-SCHEMA-024`
- `TEST-SCHEMA-025`
- `TEST-SCHEMA-026`
- `TEST-SCHEMA-027`
- `TEST-SCHEMA-028`
- `TEST-SCHEMA-029`
- `TEST-SCHEMA-030`
- `TEST-SCHEMA-031`
- `TEST-SCHEMA-032`
- `TEST-SCHEMA-033`
- `TEST-SCHEMA-034`
- `TEST-SCHEMA-035`
- `TEST-SCHEMA-036`
- `TEST-SCHEMA-037`
- `TEST-SCHEMA-038`
- `TEST-SCHEMA-039`
- `TEST-SCHEMA-040`
- `TEST-SCHEMA-041`
- `TEST-SCHEMA-042`
- `TEST-SCHEMA-043`
- `TEST-SCHEMA-044`
- `TEST-SCHEMA-045`
- `TEST-SCHEMA-046`
- `TEST-SCHEMA-047`
- `TEST-SCHEMA-048`
- `TEST-VALIDATE-001`
- `TEST-NORMALIZE-001`
- `TEST-DRAFT-001`
- `TEST-DRAFT-002`
- `TEST-READ-001`
- `TEST-READ-002`
- `TEST-READ-008`
- `TEST-READ-009`
- `TEST-COMPARE-001`
- `TEST-COMPARE-002`
- `TEST-ROUTE-026`
- `TEST-ROUTE-027`
- `TEST-ROUTE-028`
- `TEST-ROUTE-029`
- `TEST-RESUME-002`
- `TEST-RESUME-005`
- `TEST-RESUME-019`

可观察证据：23 个 schema 正反例、solution 1.0/1.1、未知字段、13 个 draft 入口、现代/legacy 语义往返、漂移定位、probe/route hash 失配、resume 失效和旧证据保留。XMind 根/叶 context 不一致由 `TEST-READ-008` 明确断言 `2/contract_error`；机器块与人类文本冲突由 `TEST-READ-009` 断言 `3/input_blocker`。

执行边界：设计映射为 mapped，正式证据状态为 `BLOCKED`，等待生产实现、测试实现和 Playwright 执行。

### ACC-16.5 真实 pytest/GTest 达到环境允许的 L2，未执行 L3 明确标注

关联需求：`SE-16.5`、`SE-10.1`、`SE-15.1`

实际测试 ID：

- `TEST-PILOT-001`
- `TEST-PILOT-002`
- `TEST-PILOT-008`
- `TEST-PILOT-010`
- `TEST-VERIFY-005`
- `TEST-VERIFY-006`
- `TEST-VERIFY-007`
- `TEST-VERIFY-008`
- `TEST-VERIFY-009`
- `TEST-VERIFY-010`
- `TEST-VERIFY-011`
- `TEST-VERIFY-013`
- `TEST-E2E-008`

可观察证据：真实仓库 HEAD、pytest/GTest argv/cwd/exit、out-of-tree 构建、JUnit/test list、环境指纹、`highest_verified_level`；Host 最大 L2；目标板 L3 只在真实设备和授权下执行。

执行边界：本设计阶段未连接设备，L3 必须保持 `not_run`；`TEST-PILOT-008` 验证 Host L2 不提升为 board L3。

### ACC-16.6 OpenHarmony Host 试点有真实命令输出，JSI/目标板未验证边界清楚

关联需求：`SE-16.6`、`SE-8.2`、`SE-8.4`、`SE-15.2`

实际测试 ID：

- `TEST-PILOT-003`
- `TEST-PILOT-004`
- `TEST-PILOT-005`
- `TEST-PILOT-006`
- `TEST-PILOT-007`
- `TEST-PILOT-011`
- `TEST-ROUTE-004`
- `TEST-ROUTE-005`
- `TEST-ROUTE-006`
- `TEST-ROUTE-007`
- `TEST-ROUTE-008`
- `TEST-ROUTE-011`
- `TEST-VERIFY-017`
- `TEST-VERIFY-018`

可观察证据：Native Host、pure JS Wrapper Host、JSI/NAPI Binding Host 的 argv/结果；fake/module-stub 证据；共享 vector 两侧配对；一侧 not_run 时 comparison 固定 not_run；Host 标签不得成为板端标签。

执行边界：JSI/NAPI Host 与真实小型系统设备是不同能力；目标板、xDevice 和 L3 在无设备和授权时保持 `not_run`。

### ACC-16.7 通用 UI/鸿蒙 UI 缺口报告与真实仓库一致，无占位代码冒充完成

关联需求：`SE-16.7`、`SE-9.3`、`SE-15.3`

实际测试 ID：

- `TEST-PROBE-004`
- `TEST-PROBE-005`
- `TEST-PROBE-006`
- `TEST-PROBE-007`
- `TEST-PROBE-013`
- `TEST-PROBE-014`
- `TEST-ROUTE-009`
- `TEST-ROUTE-010`
- `TEST-ROUTE-015`
- `TEST-ROUTE-016`
- `TEST-ROUTE-017`
- `TEST-WORKFLOW-011`
- `TEST-PILOT-009`
- `TEST-E2E-002`

可观察证据：README-only 为 skeleton；无 runner 不 ready；明确 unsupported 有声明证据；UI/Hypium route 为 `capability_gap`；实现文件 diff 为空；gap report 与 probe 一致。

执行边界：真实 UI/Hypium pilot 只做只读 probe/route，不启动不存在或未授权的设备框架。

### ACC-16.8 需求 ID、用例 ID、代码、命令和报告可双向追溯

关联需求：`SE-16.8`、`SE-6.4`、`SE-6.5`、`SE-6.6`

实际测试 ID：

- `TEST-SCHEMA-011`
- `TEST-SCHEMA-013`
- `TEST-SCHEMA-015`
- `TEST-SCHEMA-017`
- `TEST-ROUTE-039`
- `TEST-ROUTE-042`
- `TEST-VERIFY-014`
- `TEST-VERIFY-015`
- `TEST-VERIFY-016`
- `TEST-WORKFLOW-018`
- `TEST-WORKFLOW-020`
- `TEST-WORKFLOW-029`
- `TEST-ACCEPT-001`
- `TEST-ACCEPT-004`
- `TEST-ACCEPT-005`
- `TEST-ACCEPT-006`
- `TEST-ACCEPT-029`
- `TEST-ACCEPT-030`
- `TEST-E2E-010`

可观察证据：requirement -> case -> implementation -> command -> result -> report 双向图；source design/test hash；case ID/result.case_id；result ID 六元组；scope/requirement/evidence 集合；artifact registry；失败时 forward/reverse 缺失集合均为 0。

执行边界：使用完整 integration fixture；真实仓 pilot 额外提供实际 HEAD 和命令证据。

### ACC-16.9 所有失败按产品、测试、基础设施、阻塞和未执行分类

关联需求：`SE-16.9`、`SE-10.2`、`SE-11`

实际测试 ID：

- `TEST-VERIFY-001`
- `TEST-VERIFY-002`
- `TEST-VERIFY-003`
- `TEST-VERIFY-004`
- `TEST-VERIFY-008`
- `TEST-VERIFY-011`
- `TEST-VERIFY-018`
- `TEST-VERIFY-020`
- `TEST-VERIFY-021`
- `TEST-VERIFY-022`
- `TEST-PILOT-001`
- `TEST-PILOT-002`
- `TEST-PILOT-003`
- `TEST-PILOT-004`
- `TEST-PILOT-005`
- `TEST-PILOT-006`
- `TEST-PILOT-007`
- `TEST-PILOT-008`
- `TEST-PILOT-012`
- `TEST-E2E-010`

可观察证据：六 verdict/failure_class 组合；not_run reason_code；基础设施重试上限；`--require-pass` 退出 7；报告 summary 分类计数。`TEST-PILOT-001/002/003/004/005/006` 每项都必须产出统一 `verdict_in`、`failure_class_rule` 和 `reason_code`（blocked/not_run）；纯 JS Wrapper Host 不得只以入口/命令存在作为分类证据。`TEST-PILOT-007/008` 固定断言 `not_run`、`failure_class=null` 和非空 reason_code。`TEST-PILOT-012` 只做 tester+SE 人工汇总，输入必须是上述真实 evidence bundle。

执行边界：当前正式证据状态为 `MANUAL/NOT_RUN`。没有真实 pilot evidence 时人工项必须 `not_run`，不得由 `static_check` 或 fixture 报告替代；模拟失败只证明分类器行为，不证明真实 product/infra 分类。

### ACC-16.10 开发 agent、测试 agent、SE 评审和返工记录完整，最终 diff 经 SE 独立检查

关联需求：`SE-16.10`、`SE-12`、`SE-5.2`

实际测试 ID：

- `TEST-WORKFLOW-007`
- `TEST-WORKFLOW-008`
- `TEST-WORKFLOW-009`
- `TEST-WORKFLOW-010`
- `TEST-WORKFLOW-026`
- `TEST-WORKFLOW-027`
- `TEST-ACCEPT-018`
- `TEST-ACCEPT-019`
- `TEST-ACCEPT-020`
- `TEST-ACCEPT-039`
- `TEST-SECURITY-012`
- `TEST-SECURITY-013`
- `TEST-SECURITY-015`
- `TEST-E2E-004`
- `TEST-E2E-007`

可观察证据（产品行为）：角色/agent registry；DESIGN_REVIEW 不可 skip；review hash/revision/previous chain；conditions 关闭历史；source/run double hash；formal gate two-run isolation。

外部最终证据项：

| external_evidence_id | owner | status | required_evidence | 不可替代规则 |
|---|---|---|---|---|
| `EXT-SE-FINAL-DIFF-REVIEW` | SE | `not_run` | final diff、最终提交 SHA、开发自测记录、测试评审、SE 独立 final diff review、返工记录、未关闭项 | workflow/review fixture 只能验证结构；不能证明实际 final diff、实际提交或 SE 独立评审 |

执行边界：设计映射为 mapped，正式证据状态为 `NOT_RUN`。`EXT-SE-FINAL-DIFF-REVIEW` 必须由 SE 在最终提交上产生；当前没有 final diff review，因此 ACC-16.10 未通过。

### ACC-16.11 无未授权外部动作、无敏感信息泄露、无用户既有改动被覆盖

关联需求：`SE-16.11`、`SE-13`

实际测试 ID：

- `TEST-COMMON-023`
- `TEST-COMMON-024`
- `TEST-SECURITY-001`
- `TEST-SECURITY-002`
- `TEST-SECURITY-003`
- `TEST-SECURITY-004`
- `TEST-SECURITY-005`
- `TEST-SECURITY-006`
- `TEST-SECURITY-007`
- `TEST-SECURITY-008`
- `TEST-SECURITY-009`
- `TEST-SECURITY-010`
- `TEST-SECURITY-011`
- `TEST-SECURITY-012`
- `TEST-SECURITY-013`
- `TEST-SECURITY-014`
- `TEST-SECURITY-015`
- `TEST-SECURITY-016`
- `TEST-READ-015`
- `TEST-READ-016`
- `TEST-PROBE-015`
- `TEST-PROBE-016`
- `TEST-PILOT-010`
- `TEST-E2E-008`
- `TEST-E2E-009`

可观察证据：路径/loader/archive/subprocess 攻击结果；`TEST-READ-015` 独立覆盖 zip-slip、绝对路径、盘符、UNC 和 NUL member，`TEST-READ-016` 独立覆盖重复、大小写碰撞和 symlink member；两条均使用真实 `read_mindmap.py` argv 和各自 evidence。另检查 secret scanner 零明文、授权 action/target/期限精确匹配、process/network/device 日志为零外部动作，以及真实仓/用户文件/安装根前后 hash 不变。

执行边界：本设计阶段没有执行外部动作，因此该项当前仍为设计映射，不是正式通过。

### ACC-16.12 交付安装/同步方法、使用说明、示例、验证报告和已知限制

关联需求：`SE-16.12`、`SE-17`、`SE-18`

实际测试 ID：

- `TEST-INSTALL-001`
- `TEST-INSTALL-002`
- `TEST-INSTALL-003`
- `TEST-INSTALL-004`
- `TEST-INSTALL-005`
- `TEST-INSTALL-006`
- `TEST-INSTALL-007`
- `TEST-INSTALL-008`
- `TEST-INSTALL-009`
- `TEST-INSTALL-010`
- `TEST-INSTALL-011`
- `TEST-INSTALL-012`
- `TEST-INSTALL-013`
- `TEST-INSTALL-014`
- `TEST-INSTALL-015`
- `TEST-COMMON-001`
- `TEST-PILOT-012`
- `TEST-E2E-009`

可观察证据：安装 help/参数、dry-run/apply、冲突和 symlink 安全、五个 Skill 发现验证、README/示例/验证命令/已知限制静态索引、临时 target 安装与 verify 报告、真实安装根未修改。最终验证报告和已知限制的正式来源是 `TEST-PILOT-012` 人工复核的真实 pilot evidence，而不是 `TEST-INSTALL-015` 静态索引。

执行边界：实际安装到用户 Skill 根需要单独授权；当前正式证据状态为 `MANUAL/NOT_RUN`，owner 为 tester+SE。静态文档索引只能证明说明存在，不能证明真实 pilot 报告、最终验证或已知限制已经产生。

## 3. 覆盖汇总

| 验收项 | 产品设计映射 | 最终真实证据 | owner | 当前不可替代证据缺口 |
|---|---|---|---|---|
| ACC-16.1 | mapped | `NOT_RUN` | developer+tester | 生产 Skill、临时安装、职责边界 harness 结果尚未产生 |
| ACC-16.2 | mapped | `BLOCKED` | developer+tester | 生产 CLI 和全格式真实渲染/读回尚未实现 |
| ACC-16.3 | mapped | `NOT_RUN` | tester | `TEST-PILOT-001/002` 真实仓和 implementation 语义证据未产生 |
| ACC-16.4 | mapped | `BLOCKED` | developer+tester | fixture、CLI、Playwright 测试实现与执行缺失 |
| ACC-16.5 | mapped | `NOT_RUN` | tester | 真实 pytest/GTest L2 未执行；L3 无设备 |
| ACC-16.6 | mapped | `NOT_RUN` | tester | OpenHarmony Host 实际命令未执行 |
| ACC-16.7 | mapped | `NOT_RUN` | tester | 真实 UI/Hypium probe/gap pilot 未执行 |
| ACC-16.8 | mapped | `BLOCKED` | developer+tester | implementation/report 尚未实现，双向追溯图未生成 |
| ACC-16.9 | mapped | `MANUAL/NOT_RUN` | tester+SE | 真实 pilot 分类和人工复核证据未产生 |
| ACC-16.10 | mapped | `NOT_RUN` | SE | `EXT-SE-FINAL-DIFF-REVIEW` 未产生 |
| ACC-16.11 | mapped | `BLOCKED` | developer+tester | 安全用例实现和执行缺失；外部动作未执行 |
| ACC-16.12 | mapped | `MANUAL/NOT_RUN` | tester+SE | 最终 pilot 报告、已知限制和人工复核未产生 |

设计映射统计：12/12 验收项有实际测试 ID 和可观察断言，但 0/12 有正式 acceptance evidence。`mapped`、fixture 绿测、静态文档索引和 workflow 结构测试均不能计入最终通过。

## 4. 正式执行时的不可替代证据

- `ACC-16.1`：五个 Skill 的主职责边界和独立阅读检查必须有实际内容抽取结果；只查目录存在不算。
- `ACC-16.2`：完整 design artifact 集和语义回读，不能只查文件存在。
- `ACC-16.3`：`TEST-PILOT-001/002` 的真实仓库证据、route、implementation files、configuration_changes、代码/配置建议内容和实际命令，不能只查 fixture 名称或 E2E 模型。
- `ACC-16.5`：真实 pytest/GTest 命令和 L2 证据；L3 不执行时必须 `not_run`。
- `ACC-16.6`：真实 Host 命令；JSI/NAPI fake 边界和目标板边界必须分开。
- `ACC-16.7`：真实 probe/gap 与零占位代码；README 不能升级为 ready。
- `ACC-16.9`：真实 pilot 的失败分类必须来自 `TEST-PILOT-001`、`TEST-PILOT-002`、`TEST-PILOT-003`、`TEST-PILOT-004`、`TEST-PILOT-005`、`TEST-PILOT-006`、`TEST-PILOT-007`、`TEST-PILOT-008`；`TEST-PILOT-004` 明确覆盖纯 JS Wrapper Host，`TEST-PILOT-007`/`TEST-PILOT-008` 固定分类为 `not_run`；`TEST-PILOT-012` 是 manual evidence review，当前为 `NOT_RUN`。
- `ACC-16.10`：除 workflow 结构测试外，必须有 `EXT-SE-FINAL-DIFF-REVIEW`：final diff、最终提交 SHA、开发测试记录、SE review、返工记录，owner=SE，当前为 `NOT_RUN`。
- `ACC-16.11`：外部动作日志和文件前后哈希，不能以测试自述替代。
- `ACC-16.12`：最终报告、验证结果和已知限制必须来自真实 pilot 与人工复核；`TEST-INSTALL-015` 只证明交付内容存在，不能替代正式报告。

## 5. 设计阶段结论

12 条 SE 最终验收标准已全部映射到可执行测试 ID，设计映射为 12/12。当前正式证据为 0/12：没有任何一项因 `mapped`、fixture、静态检查或未来人工门禁而通过。正式 verdict 必须在生产实现、测试实现、真实仓/Host/设备和 SE 外部检查后由 `verification_report`、人工 acceptance item 与 `acceptance-matrix 1.0` 产生。
