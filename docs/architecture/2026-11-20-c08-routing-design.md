# C08 设计到框架的路由实现设计

本设计消费 C07 的 `repository_probe 1.0` 与已冻结的 `design_interface 1.0`。公开行为依据接口控制文档第 9 节和详细设计第 8 节。C08 第一轮验收单入口路由、证据失效与真实 pytest 试点，跨入口一致性在 C16 独立验收。

## 模块边界

| 文件 | 职责 |
|---|---|
| `scripts/route_cases.py` | 可从仓库外运行的薄入口 |
| `autotest_workflow/cli/route_cases.py` | 参数、输入和输出预检，公共结果与退出码 |
| `autotest_workflow/routing/engine.py` | 输入关联校验、候选决策、逐用例结果与汇总 |
| `autotest_workflow/routing/rules.py` | 固定支持矩阵、确定性匹配分与 reason code |
| `autotest_workflow/adapters/base.py` | 详细设计第 8.3 节的六方法 Protocol 与输入/输出类型 |
| `autotest_workflow/adapters/registry.py` | 复用 C07 的唯一 ID/version 表，关联真实的匹配规则 |

本轮输出供适配器消费的路由，不生成代码、安装依赖或启动 runner。C09–C16 的实现与执行能力按各自里程碑取证。禁止为了通过总文件清单而添加空适配器文件。

## 关联校验与失效

1. 解析单值参数及 `--allow-draft`、`--force`，检查输出父目录、输入输出冲突和符号链接。
2. 复用契约校验验证设计，核对 `test_cases.yaml` 的既有源哈希约定和冻结快照语义，拒绝空用例集合。
3. 验证 probe schema、document context、非空 source design/test 路径及哈希。probe 与本次设计必须是同一源和 validation mode。
4. 验证 registry version 与实际参与适配器版本，拒绝重复 ID、未知 ID、缺失版本或能力版本冲突。输入变化时重新计算，不复用历史 ready 决策。
5. 对 probe 可定位的文件快照证据复核哈希。C07 采集的真实 Git 仓需核对当前 HEAD/status 与选中样本，删除、修改或证据不可读均阻断为退出 2。归档或外部提供的 probe 只能证明其快照，必须保留来源边界，不可伪造实时检查结果。
6. 任何上述失败均不写出成功路由。错误诊断精确指出 version/hash/evidence 路径和所需重新探测动作。

C07 的 `repository.git_available=true` 是本工具完成实时 Git 采集的标记。该标记存在时，C08 必须重新核对真实根、HEAD/status 和全部被选用的文件证据，根或文件消失也属于失效。历史/外部输入可能仅提供 schema 的最小字段，C08 将其记为 `supplied_snapshot`，不得声称已实时核验。输出补充 `repository_validation` 记录实时核验或提供快照的模式、检查范围和文件数。两种情况都不产生 L2/L3 或正式门禁通过证据。

`source_test_cases_sha256` 继续采用 `contracts.validation` 已有的 UTF-8/BOM 与换行处理约定，必须先通过冻结设计校验，再沿用 artifact 的源哈希。工作树中的 CRLF fixture 与冻结 LF 哈希可以等价，不能自行引入另一套规则。design/probe 文件哈希以及仓库源码证据仍按实际字节计算；需要原始用例文件的字节指纹时另行记录，不能覆盖契约源哈希。C07 输出的相对 source-test 路径按绑定的 source design 所在目录解析，不能按 probe 输出目录误解。

## 单入口匹配与决策

先按用例的 `test_surface`、`execution_target`、`runtime` 和被测对象形成候选。pytest 覆盖串口/Shell 场景，GTest 覆盖 Host 或设备 Native，CppTestLite 覆盖小型系统 Native，Node 与 binding Host 分开，jsunit_lite 与 ArkTS API 分开，通用 UI 与 Hypium UI 分开。支持范围由固定矩阵声明，不能凭框架提示扩展。

每个候选记录 adapter ID、confidence、reason codes、所需 probe section 和 evidence refs。低于 0.60 的候选退出。先比较 support status，再比较 confidence。最高分领先第二名至少 0.10 时可唯一选定。近分同级候选只能由唯一精确 framework hint 消歧，否则为 blocked。hint 不得把 skeleton/unsupported/unknown 提升成 ready。

| 输入事实 | decision / status | CLI |
|---|---|---|
| 唯一证据齐全候选 | routed / ready，填写单侧 route | 0 |
| skeleton 或明确 unsupported | capability_gap / 对应状态，route 为 null | 0 |
| 无证据、unknown、歧义或缺少相关 probe | blocked / unknown，列 required_inputs | 4 |
| 手工或上游 blocked 用例 | capability_gap / unsupported，保留上游原因 | 0 |
| 业务必填缺失 | blocked / unknown，指出缺失字段 | 3 |
| schema、哈希、版本或上下文冲突 | contract_error，无输出文件 | 2 |

每条 ready route 填写 `test_surface`、`execution_target`、`runtime`、`framework`、`runner`、`dependency_mode` 和 `support_status=ready`。框架和 runner 按实际 probe 与固定矩阵联合确定，不能把一个任意字符串当成已安装或已执行事实。单侧的 `routes_by_side`、`comparison` 为 null。

`summary` 从逐条 decision 重算。存在 blocked 时整体退出 4，有业务输入阻塞时按既定优先级退出 3。只含 capability_gap 可以退出 0，生成器仍不得为这些用例生成代码。formal/draft eligibility 均由后续门禁阶段计算，本轮保持 false。

## 跨入口与后续阶段

C16 消费共享 contract/vector 与 JS、Native 两侧独立的 route。C08 为尚不具备所需输入的 cross_contract 明确返回缺口，并保留 C16 任务归属。跨入口测试、结果配对和组合 verdict 不计入本轮单入口通过率。

`adapters/base.py` 定义 `match`、`probe`、`required_inputs`、`implementation_rules`、`verification_plan`、`normalize_result` 的准确签名。它是类型边界，不以空返回值冒充实现。具体生成规则、L1–L3 命令和结果归一化分别由 C09–C17 提供。

## 验收

- 现有 `test_route_matrix.py` 的十种单入口矩阵分别验证 ready、missing runner 与 unknown。
- `test_repository_probe.py` 的四态映射使用真实临时 probe 串接 route。
- `test_registry_invalidation.py` 覆盖 registry、adapter version、design/source hash、null source、probe 内容变化及 golden sample 修改。
- 独立补 manual/blocked、候选歧义、hint 不能提升状态、低分、source path、重复 ID、draft 标记和输出无副作用断言。
- 对 `TC_GUI_043` 消费本轮 C07 真实 probe，固定需求、用例、源哈希、adapter 和证据引用，记录生成与执行阶段仍需满足的条件。
- 全 Task 6 文件清单和 C16 双入口断言保持各自阶段归属，不修改既有测试去掩盖尚未交付的功能。
