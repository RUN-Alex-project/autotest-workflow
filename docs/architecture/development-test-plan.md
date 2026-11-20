# Agent 自动化测试工作流开发自测计划

| 项目 | 值 |
|---|---|
| 文档版本 | 1.0 |
| 日期 | 2026-11-18 |
| 状态 | Needs fixes 修复完成，待 SE 复审 |
| 适用阶段 | 详细设计自检、生产实现开发自测、测试 agent 独立验证前的开发门禁 |

## 1. 目标与边界

本计划回答“开发 agent 如何证明实现满足接口”，而不是替代测试 agent 的接口测试设计或 SE 的验收。开发 agent 必须运行测试 agent 已批准并拥有的测试，不修改测试断言、fixture、marker 或期望来换取通过。

核心目标：

1. 契约版本、schema、归一化和错误语义正确。
2. XMind 与 HTML 投影同源、可回读、无安全绕过。
3. 仓库探测和路由只依据真实证据，不把骨架当 ready。
4. workflow 状态、哈希、resume 和证据保留可复现。
5. L0-L3、verdict 和 failure class 不混淆。
6. 所有写入在所有权允许范围内，测试仓无副作用。

本计划不声称任何真实产品、板端、设备或 CI 已通过。真实仓库/设备结果必须在对应环境中单独取得。

## 2. 测试环境和依赖

### 2.1 基线

- 操作系统：Windows，PowerShell。
- Python：项目 `requirements.txt` 固定的 Python 3 环境；实现阶段记录实际 `python --version`。
- YAML：PyYAML safe loader。
- Schema：JSON Schema Draft 2020-12 校验器。
- XML/ZIP/JSON/HTML：Python 标准库为首选；任何新增依赖必须在 `requirements.txt` 中由开发 agent登记并说明用途。
- 浏览器测试：Playwright Chromium；缺失浏览器属于环境阻断，不能以 skip 或文件存在检查替代。
- Git：`git diff --check` 和文件清单检查。

### 2.2 环境隔离

- 所有测试临时输出使用 pytest `tmp_path` 或显式 run 输出目录。
- 不把 `.pytest_cache`、`__pycache__`、JUnit XML、截图或日志写入真实测试仓。
- 设置 `PYTHONDONTWRITEBYTECODE=1` 和 `PYTHONPYCACHEPREFIX=<run-dir>/pycache`，pytest 使用 `-p no:cacheprovider` 等价设置；显式 `py_compile` 必须把 `cfile` 指向 run 输出目录。
- 真实仓库试点必须通过显式环境变量或 fixture 参数提供仓库路径；不得硬编码历史绝对路径。
- 设备/L3 测试不使用默认 fixture 自动连接设备。

### 2.3 测试证据目录

后续执行时由调用方指定 run 输出目录。建议结构：

```text
<run-dir>/
├── commands/
│   ├── contracts.stdout.log
│   ├── contracts.stderr.log
│   ├── mindmap.stdout.log
│   ├── routing.stdout.log
│   └── integration.stdout.log
├── junit/
│   ├── contracts.xml
│   ├── mindmap.xml
│   ├── routing.xml
│   └── integration.xml
├── artifacts/
├── environment.json
└── development-test-report.md
```

基础命令可按简报要求直接运行。保留 JUnit/完整日志时，可加等价参数，但不得改变测试选择、断言或禁用项。

## 3. 强制命令

生产实现完成后，开发 agent 必须从项目根目录依次运行：

```powershell
python -m pytest tests/contracts -q
python -m pytest tests/mindmap -q
python -m pytest tests/routing -q
python -m pytest tests/integration -q
git diff --check
```

通过条件：

- 每个 pytest 命令退出码 0。
- 每个目录至少收集到测试 agent 批准清单中的全部测试；实际收集数必须与测试 manifest 或测试报告一致。
- 0 failed、0 error、0 unexpected skip、0 xfail 被当作通过。
- 外部真实仓库/设备 pilot 的 `not_run` 不得出现在“已通过”统计中。
- `git diff --check` 退出码 0 且无空白错误输出。
- 任何命令失败均保留原始 stdout/stderr，不得只报告摘要。

若测试组没有实际执行，只运行 `--collect-only`、只检查文件存在或只运行一个代表用例，开发自测状态为 `BLOCKED`，不能声称通过。

## 4. 契约测试：`tests/contracts`

### 4.1 命令

```powershell
python -m pytest tests/contracts -q
```

### 4.2 覆盖点

| 范围 | 正向覆盖 | 负向/边界覆盖 |
|---|---|---|
| Schema 文件 | 23 个版本化 schema 可加载、可 meta-validate、`$id`/`$ref` 可解析；workflow_event、acceptance_matrix、review_evidence 为公开辅助 | 缺失文件、计数不是 23、非法 `$schema`、断链 `$ref`、错误类型、公开层级错误 |
| 四核心契约 | strategy 1.1、solution 1.0/1.1、design 1.0、implementation 1.0 合法 fixture | 缺必填、顶层 envelope 缺失/错位、非法枚举、版本主次不兼容、未知主版本 |
| workflow_run | 合法阶段历史、状态迁移、artifact/hash/error | 非法迁移、时间倒退、重复 artifact ID、路径逃逸 |
| verification_report | 六种 verdict 和 failure_class 组合 | 把 FAIL/ERROR 直接当 verdict、not_run 无原因、L3 无设备证据 |
| JS/Native result pairing | `contract_id+vector_id+side` 唯一配对、`(case_id,contract_id,vector_id,side,level,attempt)` result ID、comparison 结果 | 同键重复、错配 vector、缺 side、result_id 碰撞、任一侧 not_run 未传播 |
| solution 归一化 | 1.0 -> 1.1、1.1 幂等、旧路由映射 | 同名扩展冲突、未知字段丢失、source 版本错误 |
| legacy context 派生 | strategy 1.1 / solution 1.0 缺 context：draft→draft/false/false，final→formal/false/false，显式字段优先，input SHA 不变 | document_status 与显式 context 冲突、draft eligibility=true、normalize 改写输入 |
| design test_cases | `test_cases.yaml` 单源、完整 ID、追溯、对象、动作、判据、维度、routing；可选 `required_verification_level` 与 plan 派生值一致；traceability-exclusion reason 与空 requirement_ids 可共存 | final 空集、重复 ID、缺对象、空动作、空成功判据、显式级别非法/与 plan 冲突、manual/blocked 缺原因、exclusion reason 与 acceptance scope 不一致 |
| draft policy | `document_status=draft` + `--allow-draft` 的 pilot 路径和 assumptions/open_items 保留 | 默认 draft 进入实现、标志丢失、draft 被标成 formal/release |
| route/probe | 结构、枚举、哈希引用 | ready 无 runner、unknown 冒充 ready、source hash 不一致 |
| probe registry | registry version、adapter ID/version、source design/test hash 完整 | registry 变更仍复用旧 probe、adapter 版本漂移、source hash 漂移 |
| adapter interface | 六方法返回结构、confidence `[0,1]`、implementation_rules、adapter_result | 未定义字段引用、confidence 越界、失败分类越权 |
| authorization/repair | action/target/有效期匹配，修复 error ID 对应 | 过期授权、跨目标复用、未关闭 repair、缺少确认证据 |
| workflow_event | transition/artifact/review 原子追加、summary 重算 | 非法迁移、跳过 DESIGN_REVIEW、跨 run repair、review hash 不匹配 |
| run context | workflow_run/artifact 保留 document status、validation mode、eligibility、assumptions/open_items | draft run/artifact context 丢失或沿用旧 context |
| formal eligibility | 全部正式条件关闭后 acceptance_gate=true；automated/manual/accepted_exclusion 三类 scope 分别闭合；再加 release authorization/approver 后 release_gate=true | 未关闭 blocker=false；缺 TEST_REVIEW/SE evidence=false；automated not_run、manual 证据缺失、blocked 无 exclusion approval 均 false；普通 stage event 置 true 退出 3 |
| acceptance-matrix 1.0 | case_scopes 精确覆盖全部 design case 且无重复；automated items 只覆盖 automated scope，manual items 一一覆盖 manual scope，blocked accepted_exclusion 有 SE approval；run/source hash、requirement/evidence 和 uncovered/open blockers 闭合 | run_id/hash 不匹配、unknown/重复/漏 scope、错误 mode、traceability reason 缺失/不一致、automated evidence 非 passed/case mismatch/level 不足、manual 证据无效、exclusion review 无效 |
| manual acceptance | manual scope 有独立 manual item，evidence_id 指向人工证据，status=passed，reviewer/run-relative evidence/hash/reviewed_at 有效，evidence 登记为 `manual_acceptance_evidence` run artifact，不产生伪造 verification result | manual 缺 evidence/evidence_id、路径逃逸、hash 不匹配、未登记 run artifact、reviewer 非注册 agent、status=not_run/failed、把 manual 伪装成 automated |
| accepted exclusion | blocked case 的 reason/owner 非空，exclusion_review_id 指向同 run SE approved review-evidence；无自动化 result 也可通过 | blocked 缺 review、review 非 SE/跨 run/未批准、用 not_run 或 passed result 冒充 exclusion |
| review-evidence 1.0 | reviewer_role=SE、session=SE agent_id、source_revision=run revision、previous chain 完整、artifact hash 当前 | 非 SE/stale session、revision 过期、previous review 断裂/跨 run、decision 非 approved、reviewed hash 过期 |
| initial eligibility_gate | pre-start 和 design 启动都含完整 `eligibility_gate`，两 flags=false，blocking reasons 引用未评估/缺授权 | early summary 省略 `eligibility_gate` 或 flags=true |
| implement eligibility | 四个合法 skipped 带 entry basis、源哈希和 DESIGN_REVIEW approval 时计入前置完成 | skipped 缺 basis/review 时 acceptance 保持 false |
| intake start count | design 启动 INTAKE 后 `pending=11,in_progress=1,status=in_progress` | 将 pre-start `pending=12,in_progress=0` 当作 design 返回值 |
| dry-run count | `design --dry-run` 返回 pre-start、不写 run | 把 dry-run pre-start 状态当实际启动状态 |
| CLI result/error | 成功/部分/错误 envelope、稳定 error_id | stdout 混入非 JSON、随机 error_id、敏感字段 |
| draft policy | final 默认、`--allow-draft` 的 OpenHarmony pilot | 默认消费 draft、允许标志丢失、draft 被标成 acceptance/publish |
| YAML/JSON loader | UTF-8、合法别名、未知字段保留 | 重复键、递归别名、未解析 tag、NaN/Infinity |

### 4.3 预期证据

- pytest 退出码和完整 stdout/stderr。
- 每个失败 fixture 的固定 ID、期望错误码和实际错误码。
- 1.0/1.1 归一化前后的语义哈希和未知字段计数；缺少 `source_strategy_schema` 必须退出 2。
- 输入/输出文件哈希；验证失败后输出不存在或保持原字节。

### 4.4 禁止的假通过

- 因为 fixture 被跳过、xfail 或未收集而显示绿色。
- 只断言“未抛异常”，不检查 schema、字段和错误类型。
- 用实现自己的 loader 生成 validator 断言，缺少独立 fixture。
- 把未知字段忽略后仍声称兼容。
- 只测试 happy path，不测重复键、主版本和 `not_run`。

## 5. 脑图测试：`tests/mindmap`

### 5.1 命令

```powershell
python -m pytest tests/mindmap -q
```

### 5.2 覆盖点

| 范围 | 正向覆盖 | 负向/边界覆盖 |
|---|---|---|
| Zen XMind | 生成 ZIP、content/metadata/manifest、叶节点 notes、回读、语义等价 | notes 错挂在 module、非 ZIP、缺 content.json、重复成员、大小写重名、路径穿越 |
| legacy XMind | 固定 content/meta/manifest namespace、完整 XML、叶节点 notes、回读 | 错误 namespace、DTD/ENTITY、非法 XML、超深树、重复节点 |
| 叶节点 metadata | JSON 块和固定人类标签/序号/转义恢复 | 块重复、块与文本冲突、换行/反斜杠转义错误、缺 ID/动作/判据 |
| XMind 业务必填 | JSON/XML 语法正确且含 SE 规格的完整 case/document context/input_order；可选验证级别保持一致 | 语法正确但缺 requirement_ids/module/layer/target_object/preconditions/actions/success_criteria/dimensions/routing/input_order：退出 3 |
| 验证级别解析 | 显式可选 level 优先；缺失时取 route/verification plan 的最大必需 level；不改写 design | 无 plan、显式值与 plan 冲突、result level 低于解析结果：退出 3 |
| XMind document context | root/leaf context、validation flags、assumptions/open_items、源 test hash 一致 | context 缺失、root/leaf 冲突、缺 `--allow-draft` 仍把 draft 当 final：退出 3 |
| 语义比较 | 字段变化、数组顺序、集合排序、未知字段 | 只改变布局误报、损坏输入误报为漂移、重复 ID |
| 上下文比较 | source/candidate 的 document status、validation mode、eligibility、assumptions/open_items、源 hashes 一致 | 上下文缺失/冲突、任一 draft 无 `--allow-draft` |
| semantic diff 安全 | 值截断、全文哈希、秘密字段不可逆指纹 | 超长值全文写入、token/authorization header 泄露 |
| HTML 转义 | `<script`、`&`、引号、U+2028/U+2029 可见 | 脚本提前闭合、`innerHTML` 注入、URL 注入 |
| HTML 资源 | 单文件、CSS/JS 内嵌、CSP | 外部脚本、字体、图片、fetch、WebSocket、iframe |
| coverage context | coverage 文件内和 manifest artifact 均含 source path/hash、document status、validation flags、assumptions/open_items | draft/final context 丢失、两处 status 不一致、仅检查哈希 |
| 浏览器交互 | 折叠/展开、搜索、过滤、详情、hash、键盘 | 桌面/移动视口溢出、文字重叠、按钮无可访问名称 |
| 大用例集 | 分组、分批渲染、搜索索引 | 超过上限静默丢 case、内存爆炸、超时 |

### 5.3 浏览器验证

Playwright 至少检查：

1. 以 `file://` 打开生成 HTML，无外部 network request。
2. 搜索 ID 得到唯一用例，过滤 P0 后数量正确。
3. 折叠/展开不改变数据，刷新后 hash 定位仍可用。
4. 1440×900 和 390×844 两种视口无横向溢出、文字重叠或被遮挡。
5. 页面无 console error；CSP 不阻断自身交互脚本。
6. 交互后不产生下载、上传、写文件或导航。

浏览器缺失时，测试结果为 `blocked/infrastructure_failed`，不得以静态字符串扫描代替并宣称通过。

### 5.4 预期证据

- 生成的 Zen/legacy/HTML 文件、源 YAML 哈希和 manifest。
- manifest 顶层与 Zen/legacy/HTML/coverage 每个 artifact 均含 `source_test_cases_path`、`source_test_cases_sha256`、`document_status`、`source_document_status`、validation flags、assumptions/open_items，且两个 status 一致。
- `coverage-matrix.md` 顶部 `AUTOTEST_COVERAGE_CONTEXT_BEGIN/END` 含完整 document context；其源哈希、文件哈希与 manifest coverage artifact 一致。
- 两格式回读后的 `case_semantic_set` 和 diff 结果。
- 恶意 ZIP/XML fixture 的错误类型和安全退出码。
- Playwright 截图、console/network 日志、视口尺寸和请求列表。
- 文件前后哈希与输出目录清单。

### 5.5 禁止的假通过

- 只检查 `.xmind` 文件存在或 ZIP magic。
- 只比较 ZIP 二进制，不比较语义。
- 扩大比较忽略字段直到什么差异都没有。
- 用 `innerHTML` 测试渲染后看似正常。
- 浏览器测试 skip 后报告 HTML 验证通过。
- 只测桌面而声称移动端可用。

## 6. 路由测试：`tests/routing`

### 6.1 命令

```powershell
python -m pytest tests/routing -q
```

### 6.2 覆盖点

| 路由矩阵行 | 正向 fixture | 负向 fixture |
|---|---|---|
| pytest 串口/Shell | pytest.ini、conftest、golden sample、runner | 只有 README、缺 fixture、缺 runner |
| GTest Host/device | CMake、公开头、样本、driver、工具链 | 只有目录、缺样本、target 不注册 |
| CppTestLite/xDevice | runner、配置、样本、OpenHarmony 小型系统证据 | 缺运行时、缺 xDevice、缺完成门 |
| pure JS Wrapper Host | Node/Jest、wrapper 源码、module stub、样本 | 只有 JS 目录、缺宿主、把 wrapper 当 JSI |
| JSI/NAPI Binding Host | binding 入口、专用宿主、fake 依赖、错误语义 | 缺 binding 源码、把模拟宿主当真实运行时不说明 |
| jsunit_lite | 宿主、外部完成门、xDevice | 依赖 setTimeout、缺完成信号、无 runner |
| ArkTS API | 标准系统、arkts/Hypium/arkxtest、样本 | 只有 Hypium 名称、缺 API runner、无设备 |
| Hypium UI | 标准系统、UiDriver/hdc、样本 | 只有骨架、无设备运行时 |
| UITest/Appium | runner、驱动、样本、设备 | 只有 README、无可识别执行入口 |
| JS/Native cross-contract | `routes_by_side.js` + `routes_by_side.native`、共享向量、双 driver | 缺任一侧、单 route 冒充双侧、一侧 not_run、结构漂移 |
| 多接口 scenario | 组成能力 ready 或显式 controlled_fault | 任一能力 unknown、以名称猜 runner |

### 6.3 决策断言

- 唯一 ready：`decision=routed`，六路由字段完整。
- 单侧 route：`route_kind=single`；cross-contract：`route_kind=dual` 且 `routes_by_side` 两侧完整。
- 同一 case 多个 `(contract_id,vector_id)` 时每个向量独立配对；重复/缺失 vector key 或跨 vector 配对退出 2。
- confidence `<0.60` 不成为候选；同支持等级且 confidence 差 `<0.10` 时只有唯一 hint 可消歧，否则 blocked/4。
- skeleton/unsupported/manual：`capability_gap`，退出 0，且下游不得生成代码。
- unknown、缺证据、两个同等匹配：`blocked`，退出 4，并给 `required_inputs`。
- probe registry version/adapter version/source hash 与 route 当前输入不一致：退出 2，并标记 `REPOSITORY_PROBE` 及下游失效。
- 缺 target/action/success：退出 3。
- `framework_hint` 冲突但唯一 ready：hint 不覆盖仓库证据。
- `automation_route` 1.0 legacy 只作为 hint，不改写 probe。
- `cross_contract` 一侧未执行：路由可以建立，但比较 verdict 必须是 `not_run`。
- draft design 无 `--allow-draft` 退出 3；有 flag 时 route/output 均保留 draft flags。
- 空 draft 只有在对应命令显式 `--allow-draft` 时才能 validate/render；route 仍必须退出 3，不能形成空 routed 成功。

### 6.4 预期证据

- design/probe/routes 输入输出 SHA-256。
- 每个 case 的 adapter、support status、reason codes、evidence refs。
- 每个拒绝路径的退出码、error type、required input。
- 路由前后真实仓库 `status --porcelain` 哈希或文件清单一致。

### 6.5 禁止的假通过

- 用手写 routes.json 代替实际 route_cases 执行。
- 只检查 case 数量，不检查 route 字段。
- 把 skeleton/unsupported 当 routed。
- 用 framework_hint 覆盖未知仓库证据。
- fixture 名称为 pytest/GTest 就直接判定 ready。
- 把两侧 `not_run` 相加成 passed。

## 7. 集成测试：`tests/integration`

### 7.1 命令

```powershell
python -m pytest tests/integration -q
```

### 7.2 覆盖点

| 流程 | 正向覆盖 | 负向覆盖 |
|---|---|---|
| design 主链 | intake -> strategy -> solution -> design -> XMind/HTML/coverage -> DESIGN_REVIEW -> validation | final 空集、缺成功判据、snapshot 与 test_cases.yaml 哈希不一致 |
| implement 主链 | review evidence -> probe -> route -> implementation -> verification | 跳过 DESIGN_REVIEW、review 哈希不匹配、skeleton 生成代码、unknown 路由、L3 未授权 |
| draft pilot | draft + `--allow-draft` 贯穿 workflow/probe/route/resume/report | draft 被默认消费、标志丢失或标成正式验收 |
| resume | 输入哈希不变复用、输入变化下游失效、repair error-ID 绑定/retry 上限 | 原地覆盖、旧证据删除、无 manifest 清错、跨 run retry |
| py_compile 隔离 | `cfile` 指向 run 目录、`PYTHONDONTWRITEBYTECODE=1` | 源树生成 `__pycache__`/pyc |
| 原子性 | 输出成功、fsync、读回、哈希登记 | 中途失败、已有目标、半写 JSON、临时文件残留 |
| 安全 | allowed root、sanitized logs、zip/XML 防护 | symlink 逃逸、路径穿越、敏感 token、shell 注入 |
| 外部动作 | 默认不执行，生成 authorization requirement | 未授权 CI/烧录/设备调用 |
| 安装 | dry-run、临时 target、精确 apply、verify | 覆盖未知本地改动、安装错 Skill、哈希不一致 |
| 证据归档 | source_path→run path 原子复制、双 hash 一致、review lineage 登记 | 路径逃逸、symlink、source/run hash 不一致、同名不同 hash、两个 run 覆盖 |
| 真实仓试点 | 显式仓库 L0-L2、证据归档 | 无设备写 L3 passed、Host 冒充目标板 |
| OpenHarmony 试点 | JS/Native Host、共享向量 | 缺少运行时却标 ready |
| 最终工件 | implementation interface + verification report + summary | not_run 计入 passed、verification 无 evidence path |

### 7.3 端到端最小链

集成 fixture 必须证明：

1. `design_interface` 通过 schema。
2. `render_mindmap.py` 生成 Zen/legacy/HTML。
3. `render_mindmap.py` 同时生成带源哈希的 `coverage-matrix.md`，manifest 登记文件哈希。
4. `read_mindmap.py` 回读固定 notes 和 legacy XML。
5. `compare_case_semantics.py` 返回 equal。
6. `probe_repository.py` 产生四态之一且有证据。
7. `route_cases.py` 对每条 case 给出 single/dual route、capability_gap 或 blocked。
8. `autotest_workflow.py record-stage` 原子推进 transition/review/artifact 并重算 summary。
9. 只有 DESIGN_REVIEW evidence 哈希匹配且 route ready 才允许 implementation。
10. `verify_implementation.py` 最多声明实际执行的 L0-L3；py_compile 不污染源树。
11. implementation 和 verification result ID 双向可追溯；run 的 artifacts/stages/errors/reviews 哈希完整。
12. acceptance gate 在条件未全满足时保持 false；全部关闭后 acceptance=true；无独立 release authorization 时 release=false。

### 7.4 真实仓库和 OpenHarmony 试点

以下试点不进入普通 fixture 结果，应使用显式 marker 或独立命令：

```powershell
python -m pytest tests/integration -m real_repo -q
python -m pytest tests/integration -m openharmony -q
python -m pytest tests/integration -m device -q
```

这些命令不是本次架构阶段的执行内容。实现阶段只有在路径、工具链、设备和授权均明确时才可执行：

- `real_repo`：轻智能 pytest/GTest L0-L2。
- `openharmony`：现有 JS Wrapper Host、JSI/NAPI Binding Host、Native Host 和共享向量；草稿输入用 `--allow-draft`，结果保持草稿验证。
- `device`：仅当次授权，最高级别按真实证据；未执行保持 `not_run`。

真实试点没有执行时，最终验收状态最多是 `not_run`，不能被普通 integration 测试的绿色替代。

### 7.5 预期证据

- 完整 `workflow_run 1.0`、阶段状态和迁移历史。
- 原子写前后文件哈希、输出存在性和读回 schema。
- resume plan、旧证据保留清单和 superseded 标记。
- 脱敏前后对比、真实测试仓 Git status 不变。
- dry-run/apply 文件树与哈希清单。
- 真实仓库 HEAD、命令、退出码、XML/日志/截图及环境指纹。

### 7.6 禁止的假通过

- 用静态 fixture 代替全部真实集成。
- 把 run 状态 `pending`/`ready_for_review` 当 completed。
- resume 后删除旧证据、重写历史或复用错误哈希。
- 验证命令失败但通过重试改为 passed。
- 无设备、无授权却记录 L3。
- 把 Host 结果升级为目标板结果。
- 用安装后“目录存在”代替 Skill 发现和契约检查。
- 把 `not_run` 纳入 passed 汇总。

### 7.7 Formal gate evidence fixtures

正式门禁 fixture 固定在 `tests/fixtures/integration/formal-gate/`：

| Fixture | 预期 |
|---|---|
| `valid-bundle/acceptance-matrix.json` + `valid-bundle/se-review-evidence.json` | run_id/hash 匹配；case_scopes 精确覆盖全部 case；automated/manual/accepted_exclusion 三类路径均合法；SE agent/revision/previous-review 链有效；acceptance gate 可打开 |
| `invalid-run-id/` | matrix 或 review evidence run_id 不匹配，acceptance=false，退出 3 |
| `stale-hash/` | source design hash 或 reviewed artifact hash 过期，acceptance=false |
| `non-se-reviewer/` | reviewer_role 非 SE 或 session 不对应 run agent，acceptance=false |
| `uncovered-item/` | item 非 covered 或 `uncovered_acceptance_items` 非空，acceptance=false |
| `open-blocker/` | acceptance matrix 或 review evidence open_blockers 非空，acceptance=false |
| `unknown-test-case/` | case_scope 或 automated item 含 design 中不存在的 ID，或 automated scope 覆盖集合不闭合，退出 3 |
| `unknown-requirement/` | requirement_id 缺失/重复，requirement_refs 含不存在 ID，或并集漏当前 case 引用，退出 3 |
| `evidence-case-mismatch/` | evidence_id 不存在、非 passed、result.case_id 不属于 item，或 level 低于 case 要求，退出 3 |
| `valid-manual/` | manual scope 对应独立 manual item；evidence_id 唯一，status=passed、reviewer/run-relative evidence/hash/reviewed_at 有效；不生成自动化 result，acceptance=true |
| `manual-missing-evidence/` | manual item 缺 evidence_path/sha256、文件不存在或 hash 不匹配；acceptance=false，退出 3 |
| `manual-not-run/` | manual item status=not_run 或 failed；acceptance=false，退出 3 |
| `blocked-no-exclusion-approval/` | blocked case 的 exclusion_review_id 缺失、不存在、跨 run 或非 SE approved；acceptance=false，退出 3 |
| `valid-accepted-exclusion/` | blocked case 的 reason/owner 完整，exclusion_review_id 指向同 run 有效 SE approval；无自动化 result 也可通过 |
| `traceability-exclusion-missing/` | design traceability_exclusion_reason 非空，但 case scope 未给出同值 reason；acceptance=false，退出 3 |
| `traceability-exclusion-mismatch/` | design 与 case scope 的 exclusion reason 不一致；acceptance=false，退出 3 |
| `valid-traceability-exclusion/` | design/scope reason 完全一致，requirement_refs=[] 合法，且 automated/manual/exclusion 证据路径仍闭合；acceptance=true |
| `automatable-not-run/` | automatable scope 的 result 为 not_run、失败或缺失；acceptance=false，退出 3 |
| `duplicate-scope-case/` | case_scopes.case_id 重复；acceptance=false，退出 3 |
| `missing-scope-case/` | case_scopes 并集漏一个 design case；acceptance=false，退出 3 |
| `stale-session/` | reviewer_session_id 不等于同 run role=SE 的 agent_id，或匹配到多个/零个 SE agent，acceptance=false |
| `bad-source-revision/` | review source_revision 与 run.source_control.revision 不一致，acceptance=false |
| `broken-previous-review/` | previous_review_id 不存在、跨 run、非紧邻、成环、重复或首份非 null，acceptance=false |
| `path-escape/` | source_path 或 run-relative path 含 `..`/绝对路径，或 source/run symlink 逃逸，退出 5 |
| `source-run-hash-mismatch/` | source 与 run archive hash 不一致，record-stage 退出 2 |
| `two-run-isolation/` | 两个 run 的 run_id/source filename 和 review_id 均唯一；对应 source/run archive 互不覆盖且分别校验双 hash |

表中的 `valid-bundle/...` 和负例文件名是 fixture-local 逻辑名，不能直接作为 `source_path` 传入。测试 harness 必须在临时 workspace 中实例化为 `docs/testing/acceptance-matrix-<run_id>.json` 和 `docs/reviews/se-review-evidence-<review_id>.json`，再验证 source→run archive 的双 hash 和隔离规则。

`valid-bundle/` 还用于 release 负例：在 acceptance=true 后删除/过期 `docs/reviews/release-authorization-<run_id>.json` 或其 run archive，release_gate_eligible 必须保持 false。

## 8. 文档自检

### 8.1 架构文档

从项目根运行简报规定的检查：

```powershell
$files = Get-ChildItem docs/architecture/*.md
foreach ($f in $files) {
  $text = Get-Content -Raw $f.FullName
  if ([regex]::IsMatch($text, '(?i)(\b[T]ODO\b|\b[T]BD\b)')) { throw "$($f.FullName) contains unfinished marker" }
  if (([regex]::Matches($text, '(?m)^```')).Count % 2) { throw "$($f.FullName) has unbalanced fences" }
}
```

通过条件：

- 四个架构文件和 task 报告存在。
- 无未完成标记。
- Markdown 代码围栏成对。
- 文档逐字保留固定契约版本、统一适配器签名和指定测试命令。
- 追踪矩阵覆盖 SE 第 4-20 章。
- 详细设计实际包含第 1-15 章。

### 8.2 Git 检查

```powershell
git diff --cached --check
git diff --check
$changed = @(
  git diff --name-only --cached
  git diff --name-only HEAD
  git ls-files --others --exclude-standard
) | Where-Object { $_ } | Sort-Object -Unique
$changed
```

通过条件：

- `git diff --check` 无输出、退出 0。
- `git diff --cached --check` 无输出、退出 0。
- `$changed` 同时覆盖 staged、未暂存 tracked 和 untracked non-ignored 文件；本阶段四个架构文档外无产品路径改动。
- `.hi-super-dev/sdd/task-1-report.md` 由忽略规则管理，单独用固定路径存在性和内容检查确认。
- 无空白错误、冲突标记或非允许路径改动。

### 8.3 禁止的假通过

- 用正则删除或改写未完成词后仍允许文档缺章。
- 只确认文件存在，不检查章节、接口和追踪矩阵。
- 自检脚本误读空集合，导致“未发现错误”但四个文件不存在。
- 用 `git diff --quiet` 代替 `git diff --check`，把行尾空白问题漏掉。

## 9. 接口覆盖清单

开发自测必须对以下命令逐项断言参数、输出、退出码和副作用：

| CLI | 最低开发覆盖 |
|---|---|
| `validate_handoff.py` | 合法/非法每种 schema、final 空集、draft 默认拒绝/`--allow-draft`、输出覆盖 |
| `normalize_solution.py` | 1.0/1.1、source_strategy_schema、未知字段、冲突、幂等、draft 默认拒绝/显式 allow |
| `render_mindmap.py` | 三格式、coverage matrix、完整 XMind notes、draft 默认拒绝/显式 allow、数值边界 |
| `read_mindmap.py` | Zen/legacy、完整业务必填、root/leaf context、draft 默认拒绝/显式 allow、安全 |
| `compare_case_semantics.py` | equal/drift/context、diff 截断、draft 默认拒绝/显式 allow、数值边界 |
| `probe_repository.py` | ready/skeleton/unsupported/unknown、registry/source hash、draft policy、数值边界 |
| `route_cases.py` | 矩阵、single/dual、confidence、registry 失效、draft policy、capability_gap |
| `resume_workflow.py` | 无变化、上游变化、仓库变化、repair/retry、draft 默认拒绝/显式 allow |
| `verify_implementation.py` | 计划-only、L0-L2、L3 授权、pairing、draft 默认拒绝/显式 allow、数值边界 |
| `autotest_workflow.py` | design/implement/resume/record-stage、DESIGN_REVIEW、--allow-draft 全输入覆盖 |
| `install_skills.py` | dry-run/apply/冲突/备份 |
| `verify_installed_skills.py` | 发现、版本、哈希、缺失 |

每个 CLI 至少有一个正例、一个 schema 负例、一个业务负例、一个退出码断言、一个副作用断言和一个 `--help` 纯文本/退出 0 断言。所有数值参数至少测试 min、min-1、max、max+1、重复或冲突。测试只用 `--help` 打印参数不算功能覆盖。

### 9.1 Draft CLI 覆盖矩阵

以下每个 CLI 都必须有两个用例：

1. 输入为 draft、未给 `--allow-draft`：退出 3，目标输出不写或保持原字节，stderr/stdout 含稳定 input blocker。
2. 输入为 draft、给定 `--allow-draft`：命令按自身语义完成；输出保留原 `document_status=draft`、`validation_mode=draft`、`acceptance_eligible=false`、`release_gate_eligible=false`、assumptions/open_items。

适用命令：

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
autotest_workflow.py design
autotest_workflow.py implement
autotest_workflow.py resume
autotest_workflow.py record-stage
```

审计必须断言每个命令都解析 `--allow-draft`；不存在只靠 validation_mode 继承、无 flag render/read、或只允许部分输入 draft 的例外。

## 10. 测试数据与 fixture 规则

- fixture 明确标注目的、输入版本、预期退出码、错误类型和输出 schema。
- 必须提供真实旧版 handoff fixture：`tests/fixtures/contracts/legacy/strategy-1.1-legacy-draft.yaml`、`strategy-1.1-legacy-final.yaml`、`solution-1.0-legacy-draft.yaml`、`solution-1.0-legacy-final.yaml`，字段集合与当前已发布 Skill 契约一致。
- legacy fixture 必须断言 validate 只内存派生、normalize 输出补齐 context，且输入文件 SHA-256 前后相同。
- 无效 fixture 不得复用有效 fixture 后通过 monkeypatch 修改内存，至少保留一份可直接独立运行的文件。
- 敏感值使用明显伪造值；真实 token、IMEI、设备 ID 和凭据不得进入仓库。
- 真实仓库路径通过环境变量或 local config 提供，不提交机器专属路径。
- ZIP/XML/HTML 恶意 fixture 只包含安全的最小内容，不在执行时生成任意大文件导致机器失控；同时提供小比例超限测试。
- 大用例集 fixture 使用确定性生成器和固定 seed/顺序，不提交巨大静态文件。
- 时间、随机数和绝对临时路径使用可注入 clock/ID provider 或断言范围，不依赖机器当前时间。
- 固定 system fingerprint、固件、设备 ID 的测试必须标明是否来自真实环境；fixture 结果不得冒充真机证据。

## 11. 证据、分类和返工

### 11.1 开发自测报告

开发 agent 在后续实现任务的 task 报告或 SE 指定报告中记录：

```yaml
repository_head: "<SHA>"
worktree_dirty_at_start: true | false
python_version: "<实际版本>"
commands:
  - command: "python -m pytest tests/contracts -q"
    exit_code: 0
    collected: 0
    passed: 0
    failed: 0
    skipped: 0
    evidence_path: "<run-dir>/commands/contracts.stdout.log"
files_changed: []
failures: []
not_run: []
```

上面的 `0` 是字段示例，实际报告必须填写真实测试结果，不得把示例值当证据。

### 11.2 失败分类

| 分类 | 开发处理 |
|---|---|
| `contract_error` | 修 schema/版本/解析，不能放宽断言 |
| `input_blocker` | 补上游输入或返回 SE；不得编造业务断言 |
| `capability_gap` | 保留缺口，生成缺口报告，不生成占位代码 |
| `implementation_error` | 开发修复生产代码并重跑相关组 |
| `test_failed` | 先核对测试是否忠于已批准接口；由测试 agent 修改测试，不由开发直接改 |
| `infrastructure_failed` | 记录环境、命令和证据；可重试有上限，不能改写为 passed |
| `not_run` | 保留原因，不能计入 passed |

### 11.3 返工门禁

- 任一强制命令失败：不得提交“开发自测通过”。
- 只有核心 fixture 通过、真实试点未运行：报告分栏写 `passed` 和 `not_run`，不得合并。
- 生产代码改动后，所有受影响组及所有下游组重跑。
- 测试变更由测试 agent 提交后，开发重新锁定测试 SHA 再跑。
- 安全用例失败不得以降级限制或跳过用例解决。

## 12. 最终开发自测判定

只有同时满足以下条件才可报告开发自测通过：

1. 四个强制 pytest 命令和 `git diff --check` 均退出 0。
2. 测试收集数与非零覆盖清单一致，无 unexpected skip/xfail。
3. 12 个 CLI 的接口覆盖清单均有明确测试；`--help` 和全部数值边界符合 ICD。
4. Zen/legacy 固定 notes/namespace 回读、coverage matrix 和 HTML 浏览器检查完成。
5. 路由四态、single/dual route、纯 JS/JSI/ArkTS 与 cross-contract `not_run` 语义有证据。
6. resume 证明输入失效传播、repair error-ID 绑定/retry 上限和旧证据保留。
7. draft 默认拒绝、显式 `--allow-draft` pilot 以及 formal flags=false 有正负测试。
8. formal eligibility 未关闭=false、全部关闭=true、缺 release authorization=false、普通 event 无权置 true；automated scope 的 passed/level、manual 证据、accepted_exclusion approval、traceability exclusion reason、scope 集合无重复/遗漏和 SE review revision/previous chain 均有证据。
9. 安全测试证明路径、ZIP、XML、HTML、命令、diff 截断和脱敏边界。
10. `py_compile` 将 `cfile` 写到 run 输出目录，源树无 pyc/`__pycache__`。
11. 改动路径的 staged/untracked 边界符合 `file-ownership.md`，且未授权外部动作数量为 0。
12. 所有真实未执行项明确列在 `not_run`，最高验证级别没有被抬高。

该判定只放行 SE 对开发自测的复核，不替代测试 agent 的独立测试或 SE 的最终验收。
