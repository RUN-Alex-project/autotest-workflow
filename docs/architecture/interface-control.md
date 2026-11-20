# Agent 自动化测试工作流接口控制文档

| 项目 | 值 |
|---|---|
| 文档版本 | 1.0 |
| 日期 | 2026-11-18 |
| 状态 | Needs fixes 修复完成，待 SE 复审 |
| 对应架构 | `docs/architecture/detailed-design.md` |
| 用途 | 冻结 CLI、JSON/YAML 输出、错误和退出码，供测试 agent 直接设计接口用例 |

## 1. 范围与规范用语

本文定义以下命令的对外契约：

- `autotest_workflow.py`
- `validate_handoff.py`
- `normalize_solution.py`
- `render_mindmap.py`
- `read_mindmap.py`
- `compare_case_semantics.py`
- `probe_repository.py`
- `route_cases.py`
- `resume_workflow.py`
- `verify_implementation.py`
- `install_skills.py`
- `verify_installed_skills.py`

本文中的“不得修改测试仓”是指除调用方显式交给实现的测试代码文件外，工具不得创建、格式化、清理或删除仓库内容。Python 缓存、collect 缓存、构建目录和命令日志必须重定向到 run 输出目录。

规范词：

- **必须**：不可违反。
- **不得**：绝对禁止。
- **应**：默认采用，偏离时必须写入结果和评审。
- **可选**：未出现时采用本文默认值。

## 2. 公共调用约定

### 2.1 Python 入口

所有命令按以下形式运行：

```text
python scripts/<command>.py <arguments>
```

当前工作目录为项目根目录。相对输入/输出路径以调用时工作目录解析成绝对路径后再执行。脚本不接受从其他目录运行时猜测项目根。

### 2.2 stdout

stdout 只写一个 UTF-8 JSON 对象，随后一个换行。不得输出进度条、警告或调试文本污染 JSON。人类可读诊断写 stderr；stderr 同样必须脱敏。

统一例外：任一命令出现 `--help` 或 `-h` 时，stdout 输出纯文本帮助，stderr 为空，退出码 0；不要求其它必选参数，也不输出 `cli_result`。除此之外，包括参数错误在内的所有普通调用都必须在 stdout 输出一个 `cli_result 1.0` JSON。

公共 `cli_result 1.0`：

```yaml
schema_version: "1.0"
command: "validate_handoff.py"
invoked_argv_masked: []
status: ok | partial | error
exit_code: 0
outputs:
  - kind: "design_validation"
    path: "C:/run/handoff-validation.json"
    sha256: "<64 hex>"
details: {}
errors: []
started_at: "2026-11-18T00:00:00Z"
finished_at: "2026-11-18T00:00:01Z"
```

`status` 定义：

| status | 含义 |
|---|---|
| `ok` | 命令完成，无阻断；不等于所有被测行为 passed |
| `partial` | 命令完成并写出结果，但存在显式 gap、`not_run` 或需要后续动作 |
| `error` | 命令未完成所需输出，或存在阻断错误 |

### 2.3 stderr

stderr 只允许：

- 脱敏后的简短异常摘要。
- 用户可操作的诊断。
- 未预期异常的 `error_id`，不输出未脱敏 traceback。

测试不得以 stderr 包含某个单词作为主要成功判据；应检查退出码、stdout JSON、输出文件和哈希。

### 2.4 公共错误结构

`errors[]` 使用：

```yaml
- error_id: "ERR-<stage>-<case-or-global>-<sha8>"
  type: input_blocker | contract_error | capability_gap |
        implementation_error | verification_error | execution_failure |
        review_rejected | external_action_required
  stage: "<stage>"
  case_id: "<ID或null>"
  message: "<脱敏、可操作描述>"
  evidence: []
  required_action: "<下一步>"
  retryable: false
  owner: user | se | developer | tester | infrastructure
  disposition: open | resolved | accepted
```

`error_id` 必须稳定：同阶段、同 case、同错误类型和同证据集合产生相同值，不使用随机数。`retryable=true` 只允许 `infrastructure_failed` 或已证明的环境抖动。

### 2.5 公共退出码

| 退出码 | 名称 | 说明 |
|---:|---|---|
| 0 | `success` | 命令完成并写出要求的工件；显式 `capability_gap`/`not_run` 不等同于 passed |
| 1 | `internal_error` | 未预期程序错误 |
| 2 | `contract_error` | 参数、schema、版本、JSON/YAML/XML/ZIP、哈希或输出冲突 |
| 3 | `input_blocker` | 被测对象、操作、成功判据、必需 ID 或有效业务语义缺失 |
| 4 | `evidence_insufficient` | 仓库证据不足、能力/资源不可用、路由歧义或 requested 级别不可达 |
| 5 | `security_violation` | 路径穿越、ZIP/XML/HTML 安全、命令注入或脱敏失败 |
| 6 | `external_action_required` | 需要当次授权的烧录、正式 CI、设备或破坏性操作 |
| 7 | `verification_not_passed` | 报告已生成，但 `--require-pass` 下存在未通过结果 |

若一条命令不使用某退出码，其命令条目会明确写出允许集合。多个错误的退出码优先级为：输入格式阻碍产物写出时 2/5；否则 3、4、6、7 依次归一。

### 2.6 文件写出和覆盖

- 所有 JSON/YAML 输出使用同目录临时文件，完成 schema 校验、读回和 fsync 后原子替换。
- 已存在输出默认退出 2；提供 `--force` 的命令才可替换。
- 覆盖前保留旧文件哈希到 `cli_result.details.previous_output`，但默认不复制旧内容。
- 失败时不得留下半个目标文件；临时文件清理失败只记录错误。
- 所有输出路径必须位于显式 `--output` 父目录或 `--output-dir` 内。

### 2.7 输入解析

- YAML 使用 safe loader，拒绝重复键、递归别名、未解析标签和节点超限。
- JSON 拒绝重复键、NaN/Infinity 和非法 UTF-8。
- 契约版本按字符串比较主次版本，不按浮点数。
- 1.1 消费方可读 1.0 solution；其他主版本不兼容。
- 既有 `strategy_interface` 和 `solution_interface` 保留顶层 envelope key；新契约直接使用 `schema_version` 根字段。任何写入都不得无故改变 envelope。
- unknown 字段保留并透传。
- 所有可能消费 draft 的 CLI 都必须提供 `--allow-draft`：validate、normalize、render、read、compare、probe、route、resume、verify、workflow design/implement/resume 和 record-stage。
- 默认发现任一输入、run、event 或引用 artifact 为 draft 时退出 3。一个 `--allow-draft` 覆盖该命令的全部输入，不采用 run-bound 隐式继承，也没有 render/read 预览例外。
- `--allow-draft` 不改变磁盘上的 `document_status`；所有领域工件和引用 artifact 必须固定 `validation_mode=draft`、`acceptance_eligible=false`、`release_gate_eligible=false`，并原样保留 assumptions/open_items；`cli_result` 在 details 中反映同样状态。

### 2.8 路径参数

`<path>` 在命令示例中是类型记号，不是固定值。测试必须替换为实际 fixture 路径。路径中包含空格时由 argv 直接传递，不经过 shell。

### 2.9 数值参数和冲突规则

| 命令 | 参数 | 闭区间/默认值 | 冲突或非法规则 |
|---|---|---|---|
| `render_mindmap.py` | `--max-cases` | `[1, 20000]`，默认 `20000` | 非十进制整数或越界退出 2；实际数 `>5000` 时必须 `--allow-large`；`--max-cases < 5000` 与 `--allow-large` 同时出现退出 2 |
| `compare_case_semantics.py` | `--max-cases` | `[1, 20000]`，默认 `20000` | 非十进制整数或越界退出 2 |
| `probe_repository.py` | `--max-files` | `[1, 50000]`，默认 `5000` | 非十进制整数或越界退出 2 |
| `probe_repository.py` | `--max-file-bytes` | `[1024, 16777216]`，默认 `2097152` | 非十进制整数或越界退出 2 |
| `probe_repository.py` | `--timeout-seconds` | `[1, 300]`，默认 `60` | 非十进制整数或越界退出 2 |
| `verify_implementation.py` | `--command-timeout` | `[1, 300]`，默认 `300` | 非十进制整数或越界退出 2 |
| `verify_implementation.py` | `--max-total-seconds` | `[1, 3600]`，默认 `3600` | 必须大于等于 `--command-timeout`，否则退出 2 |

通用解析规则：

- 整数字面量只接受十进制数字，不接受小数、正负号、空字符串、指数或单位后缀。
- 同一单值参数出现多次时退出 2；`--adapter`、`--format` 等显式可重复参数先合并再去重。
- 逗号分隔的 `--formats` 不得含空项或未知格式；未知值退出 2。
- `--dry-run` 与 `--apply` 互斥；`--run` 与 `--run-root` 互斥。
- 参数冲突在读取业务输入前完成，按退出码 2 返回，不写目标输出。

## 3. `validate_handoff.py`

### 3.1 命令

```yaml
command: "python scripts/validate_handoff.py --kind <kind> --input <path> [--output <report.json>] [--allow-draft] [--force]"
inputs:
  kind: "strategy | solution | design | implementation | verification | workflow | workflow-event | intake | probe | routes | adapter | contract-vector | repair | authorization | acceptance-matrix | review-evidence"
  input: "对应契约 YAML/JSON 文件路径"
  allow_draft: "默认 false；仅显式时允许 draft 并以草稿验证模式返回"
output: "可选 cli_result 1.0 JSON；未指定 --output 时仅写 stdout"
exit_codes:
  0: "schema 和业务校验通过，或仅有非阻断 warning"
  1: "未预期内部错误"
  2: "文件不可读、格式错误、schema/version 不兼容、输出已存在且无 --force"
  3: "业务阻断：重复 ID、空需求追溯、缺动作/成功判据、final design 为空、未授权的 draft"
  5: "输出路径越界或包含不安全符号链接"
side_effects: "只读 input；最多写 --output 指定文件，不修改测试仓"
```

### 3.2 行为

- `--kind solution` 自动识别 1.0/1.1；1.0 只做兼容校验，不写归一化文件。
- `strategy/solution` 文件必须包含各自的顶层 envelope key；缺失或 payload 类型错误退出 2。
- 已发布 strategy 1.1 和 legacy solution 1.0 缺少 `validation_mode`/两个 eligibility 字段时，在内存副本上按 `document_status` 派生：draft→draft/false/false，final→formal/false/false；显式字段优先，冲突退出 2，不修改输入字节。
- 对包含 `document_status` 的契约，默认要求 `final`；未给 `--allow-draft` 的 draft 退出 3。给 `--allow-draft` 时保留 `document_status=draft`，不得在输出中改成 final。
- schema 错误与业务阻断分开：schema 错误 2，结构合法但业务信息不足 3。`target_object`、`actions`、`success_criteria` 缺失或为空属于业务输入缺口，返回 3/`input_blocker`；这些字段存在但类型错误、其他 envelope/schema 字段缺失或非法属于 2/`contract_error`。两类问题同时存在时 schema 错误优先，设计 schema 对这三个业务字段只在存在时校验类型，业务校验再判断缺失和空值。
- 校验 `design_interface.test_cases` 的 ID 唯一性、空动作、空成功判据、对象结构和 routing 提示。
- `--kind design` 必须按 `artifacts` 定位 `test_cases.yaml`，验证源文件哈希并证明其语义与冻结快照 `design_interface.test_cases` 一致；路径越界退出 5。
- `document_status=final` 且 test case 数为 0 时退出 3；draft 空集只在 `--allow-draft` 下允许。
- 校验 `workflow_run` 状态迁移历史、阶段顺序、哈希格式和 artifacts 路径。
- 校验 `workflow_event` 的 event_type、stage transition、review scope、formal gate evidence 和 artifact 哈希；acceptance/release gate 的前置条件必须按第 10.1.1 节闭合。
- 校验 `implementation_interface` 对 design case 的引用和 result ID 引用。
- 校验 `verification_report` 的 verdict/failure_class 组合。
- 校验 `acceptance_matrix` 的 run_id、design/test hash、`case_scopes[]`、automated `items[]`、`manual_acceptance_items[]`、uncovered list 和 open blockers；case scope 必须精确覆盖全部 design case 且模式映射唯一，automated/manual/exclusion 分别按第 4.11 节闭合。
- 校验 `review_evidence` 的 run_id、全局唯一 review_id、唯一 SE agent_id 身份、source_revision、previous_review_id 紧邻链、decision、reviewed artifact hashes 和 open blockers。
- 校验 XMind/HTML 二进制不在本命令范围内；应使用 `read_mindmap.py` 或 `compare_case_semantics.py`。

### 3.3 输出结构

stdout 与可选输出文件使用同一内容：

```yaml
schema_version: "1.0"
command: "validate_handoff.py"
invoked_argv_masked: []
status: ok | partial | error
exit_code: 0
outputs: []
details:
  kind: "design"
  input_path: "<绝对路径>"
  input_sha256: "<64 hex>"
  detected_schema_version: "1.0"
  normalized_schema_version: "1.0"
  document_status: "final"
  validation_mode: "formal"
  acceptance_eligible: false
  release_gate_eligible: false
  assumptions: []
  open_items: []
  context_derivation:
    derived_fields: []
    input_immutable: true
  valid: true
  case_count: 12
  warning_count: 0
  error_count: 0
  warnings: []
  errors: []
errors: []
started_at: "<RFC3339>"
finished_at: "<RFC3339>"
```

### 3.4 验证点

- 合法 1.1 solution：退出 0。
- 合法 1.0 solution：退出 0，不改变输入。
- 非法主版本：退出 2，`error_type=contract_error`。
- design 重复 case ID：退出 3，错误含具体 ID。
- `success_criteria=[]`：退出 3，错误含 `case_id` 和字段名。
- final design 的 test_cases 为空：退出 3。
- draft design 无 `--allow-draft`：退出 3。
- draft design 带 `--allow-draft`：退出 0，`validation_mode=draft`、`acceptance_eligible=false`。
- 真实旧版 strategy 1.1 / solution 1.0 缺 context 的 draft 和 final fixture：分别派生 draft/formal，两个 eligibility 均为 false，input SHA 不变。
- legacy 显式 context 与 document_status 冲突：退出 2。
- 已存在输出无 `--force`：退出 2，原文件字节不变。
- design validation 只产生 context、结构和追溯证据，`acceptance_eligible`/`release_gate_eligible` 均为 false，不授予 formal acceptance。

## 4. `normalize_solution.py`

### 4.1 命令

```yaml
command: "python scripts/normalize_solution.py --input <solution.yaml> --output <solution-1.1.yaml> [--report <report.json>] [--allow-draft] [--force]"
inputs:
  input: "solution_interface 1.0 或 1.1 文件路径"
  output: "solution_interface 1.1 输出路径"
  report: "可选 cli_result 1.0 报告路径"
  allow_draft: "默认 false；solution_interface.document_status=draft 时必须显式提供"
output: "solution_interface 1.1 YAML"
exit_codes:
  0: "成功转换或 1.1 原样语义返回"
  1: "未预期内部错误"
  2: "输入格式、schema、主版本、缺少 source_strategy_schema 或输出冲突错误"
  3: "未授权的 draft 或存在无法安全归一化的业务冲突"
  5: "路径越界、符号链接或敏感字段透传保护失败"
side_effects: "只写 --output 和可选 --report；保留输入未知字段，不写测试仓"
```

### 4.2 行为

- 1.0：按详细设计第 5.2 节转换为 1.1。
- 1.1：完成 schema 和业务校验后语义原样返回；若缺少新增 context 字段，只在输出副本中确定性补齐。
- 输入和输出都保留 `solution_interface:` 顶层 envelope；只替换内部 payload 中必要字段。
- legacy 1.0 和缺少 context 的 1.1 先执行 `derive_legacy_context`：draft→draft/false/false，final→formal/false/false；显式字段优先，冲突退出 2。
- 输入文件不得被改写；派生字段只在内存和输出文件中出现。
- draft 输入默认退出 3；`--allow-draft` 时在输出 payload 保留 draft、draft flags、assumptions 和 open_items，不得提升为 formal。
- `source_strategy_schema` 是追溯必填字段；缺失统一视为 schema/contract 错误并退出 2。
- 保留所有未知字段、case candidate 顺序和业务数组顺序。
- 旧 `automation_route` 保留，并仅产生 hint-only routing。
- 不合成缺失的 `target_object`、`actions` 或 `success_criteria`。
- YAML 注释和格式不承诺保留。
- 输出读回后必须重新通过 `solution-interface-1.1.schema.json`。

### 4.3 输出结构

`--output` 文件为归一化契约；stdout/`--report` 为：

```yaml
schema_version: "1.0"
command: "normalize_solution.py"
status: ok
exit_code: 0
details:
  input_path: "<绝对路径>"
  input_sha256: "<64 hex>"
  source_schema_version: "1.0"
  target_schema_version: "1.1"
  document_status: draft | final
  validation_mode: draft | formal
  acceptance_eligible: false
  release_gate_eligible: false
  assumptions: []
  open_items: []
  derived_fields: []
  normalizer_version: "1.0"
  output_path: "<绝对路径>"
  output_sha256: "<64 hex>"
  normalized_framework_route_count: 4
  normalized_case_routing_count: 18
  preserved_unknown_field_count: 3
  conflict_count: 0
errors: []
```

### 4.4 验证点

- 1.0 unknown extension 在输出中原值保留。
- 真实旧版 solution 1.0 fixture（draft/final）输出补齐 context，input SHA 保持不变。
- 已发布 strategy 1.1 缺 context 只由 validate 在内存派生，不由 normalize 改写。
- 显式 `document_status=draft + validation_mode=formal`、`final + validation_mode=draft` 或 `release=true/acceptance=false` 退出 2。
- strategy/solution/design 是 standalone handoff，任何 eligibility=true 都退出 2；只有 workflow_run gate 可以计算 true。
- 1.0 旧 pytest/gtest 路由转换为 `support_status=unknown`，`requires_probe=true`。
- 新 routing 已存在时不覆盖。
- 旧路由与新 routing 冲突时保留两者并记录 conflict。
- 1.1 二次归一化语义哈希不变。
- draft 无 `--allow-draft` 退出 3；带 flag 时输出仍为 draft 且 eligibility 均为 false。
- 缺少 `source_strategy_schema` 退出 2，错误类型 `contract_error`。
- 主版本 2.x 退出 2。
- 输入输出相同路径退出 2，防止原地破坏。

## 5. `render_mindmap.py`

### 5.1 命令

```yaml
command: "python scripts/render_mindmap.py --input <design.yaml> --output-dir <dir> [--formats zen,legacy,html] [--manifest <path>] [--allow-draft] [--max-cases <count>] [--allow-large] [--force]"
inputs:
  input: "design_interface 1.0 YAML/JSON"
  output_dir: "新产物目录；必须显式提供"
  formats: "默认 zen,legacy,html；可重复或逗号分隔"
  allow_draft: "默认 false；draft design 必须显式提供"
  max_cases: "闭区间 [1, 20000]，默认 20000；--allow-large 只允许 5000 到 20000 的全量输出"
output: "test_cases.xmind、test_cases-legacy.xmind、test_cases.html、coverage-matrix.md、mindmap-render-manifest.json"
exit_codes:
  0: "请求的投影全部生成并通过读回语义校验"
  1: "未预期内部错误"
  2: "输入/schema/版本/输出冲突错误"
  3: "未授权 draft、缺用例动作、成功判据、唯一 ID、input_order 或树结构所需语义"
  4: "用例集超过限制但未给 --allow-large，或请求能力不可用"
  5: "ZIP/HTML/路径/符号链接安全失败"
side_effects: "只写 output_dir 和 manifest 指定文件；不修改测试仓或输入 design"
```

### 5.2 输出文件名

| 格式 | 默认文件 |
|---|---|
| zen | `<output-dir>/test_cases.xmind` |
| legacy | `<output-dir>/test_cases-legacy.xmind` |
| html | `<output-dir>/test_cases.html` |
| coverage | `<output-dir>/coverage-matrix.md` |
| manifest | `<output-dir>/mindmap-render-manifest.json`，可由 `--manifest` 覆盖 |

### 5.3 manifest

```yaml
schema_version: "1.0"
source_design_path: "<相对或绝对路径>"
source_design_sha256: "<64 hex>"
source_test_cases_path: "<test_cases.yaml路径>"
source_test_cases_sha256: "<64 hex>"
document_status: draft | final
source_document_status: draft | final
validation_mode: draft | formal
acceptance_eligible: false
release_gate_eligible: false
assumptions: []
open_items: []
renderer_version: "1.0"
semantic_case_count: 12
artifacts:
  - format: zen
    path: "test_cases.xmind"
    sha256: "<64 hex>"
    semantic_sha256: "<64 hex>"
    source_test_cases_path: "<test_cases.yaml路径>"
    source_test_cases_sha256: "<64 hex>"
    document_status: draft | final
    source_document_status: draft | final
    validation_mode: draft | formal
    acceptance_eligible: false
    release_gate_eligible: false
    assumptions: []
    open_items: []
  - format: legacy
    path: "test_cases-legacy.xmind"
    sha256: "<64 hex>"
    semantic_sha256: "<64 hex>"
    source_test_cases_path: "<test_cases.yaml路径>"
    source_test_cases_sha256: "<64 hex>"
    document_status: draft | final
    source_document_status: draft | final
    validation_mode: draft | formal
    acceptance_eligible: false
    release_gate_eligible: false
    assumptions: []
    open_items: []
  - format: html
    path: "test_cases.html"
    sha256: "<64 hex>"
    source_data_sha256: "<64 hex>"
    source_test_cases_path: "<test_cases.yaml路径>"
    source_test_cases_sha256: "<64 hex>"
    document_status: draft | final
    source_document_status: draft | final
    validation_mode: draft | formal
    acceptance_eligible: false
    release_gate_eligible: false
    assumptions: []
    open_items: []
  - format: coverage_markdown
    path: "coverage-matrix.md"
    sha256: "<64 hex>"
    source_test_cases_path: "<test_cases.yaml路径>"
    source_test_cases_sha256: "<64 hex>"
    document_status: draft | final
    source_document_status: draft | final
    validation_mode: draft | formal
    acceptance_eligible: false
    release_gate_eligible: false
    assumptions: []
    open_items: []
warnings: []
generated_at: "<RFC3339>"
```

### 5.4 行为

- 默认生成全部三种格式。
- design 为 draft 时默认退出 3；`--allow-draft` 才生成，且 root notes、HTML 数据块和 manifest/每个 artifact 全部保留 draft context。
- manifest 顶层及每个 XMind/HTML artifact 的 `source_document_status` 必须等于同一层 `document_status`；不一致退出 2。
- 始终生成 `coverage-matrix.md`；文件内部和 manifest artifact 都必须带与 XMind/HTML 相同的完整 document context、源 path/hash 和文件哈希。
- 生成前必须确认冻结快照 `design_interface.test_cases` 与其 `test_cases.yaml` 源文件语义一致；不一致退出 2。
- final design 的 case 数为 0 时退出 3；draft 空集带 `--allow-draft` 可生成空骨架，但仍标记 draft。
- XMind 使用 ZIP/JSON/XML 解析器，不拼接未转义 XML/HTML。
- 每个生成项必须读回并与源 design 的语义哈希一致；失败时命令退出 2，不报告成功。
- 大于 5,000 条但不超过 20,000 条时输出规模警告；未给 `--allow-large` 退出 4。
- 大于 20,000 条或大于调低后的 `--max-cases` 时拒绝整批输出，退出 4 并给出分片要求；`--allow-large` 不能突破 20,000 条硬上限。
- `--max-cases < 5000` 与 `--allow-large` 同时出现退出 2。
- 不存在无 flag 的 draft 预览；所有 draft 投影必须显式授权并保持非正式资格。
- HTML 必须通过静态外部资源扫描；实际浏览器行为由测试计划和 Playwright 验证。
- `--force` 只允许覆盖本命令产生的同名文件，不递归删除未知文件。

### 5.5 验证点

- Zen 和 legacy XMind 均存在且回读语义等于源 YAML。
- XMind root/叶节点、HTML 数据块、manifest 顶层及每个 artifact 的文档上下文一致。
- coverage matrix 的源哈希、文件哈希与 manifest 一致。
- 只请求 `html` 时不生成 XMind。
- 重复 case ID 退出 3。
- 叶节点缺成功判据退出 3。
- JSON/XML 语法正确但 case 缺 requirement_ids/module/layer/target_object/preconditions/actions/success_criteria/dimensions/routing/input_order 时退出 3。
- ZIP 路径穿越 fixture 不能借 render 输入执行。
- 已有未知文件且无 `--force` 时退出 2，未知文件不得删除。
- HTML 含 `<script` 业务文本时页面文本仍可读且脚本块不被提前闭合。

## 6. `read_mindmap.py`

### 6.1 命令

```yaml
command: "python scripts/read_mindmap.py --input <test_cases.xmind> --output <case-semantic.yaml> [--format auto|zen|legacy] [--report <report.json>] [--allow-draft] [--force]"
inputs:
  input: "XMind ZIP 文件路径"
  format: "默认 auto；按 content.json/content.xml 检测"
  allow_draft: "默认 false；XMind document context 为 draft 时必须显式提供"
output: "case_semantic_set 1.0 YAML"
exit_codes:
  0: "归档可安全读取并恢复全部必需语义"
  1: "未预期内部错误"
  2: "非 ZIP、非法 JSON/XML、重复用例 ID 或格式结构错误"
  3: "未授权 draft、root/leaf context 缺失或冲突、叶节点缺业务必填字段/input_order"
  5: "路径穿越、同名或大小写碰撞的 ZIP 成员、归档资源超限、非法成员类型或 XML 安全失败"
side_effects: "只读 input；只写 --output 和可选 --report"
```

### 6.2 输出结构

```yaml
schema_version: "1.0"
document_status: draft | final
validation_mode: draft | formal
acceptance_eligible: false
release_gate_eligible: false
assumptions: []
open_items: []
source_test_cases_path: "<test_cases.yaml路径>"
source_test_cases_sha256: "<64 hex>"
source:
  path: "<绝对路径>"
  sha256: "<64 hex>"
  format: zen | legacy
  detected_entries: ["content.json"]
root_title: "项目"
cases:
  - id: "TC-NT-ADP-001"
    requirement_ids: ["SR-NORTH-002"]
    title: "空输出指针返回参数错误"
    module: "north_api"
    layer: "interface"
    priority: "P0"
    target_object:
      type: "native_api"
      identifier: "Service_Get(...)"
    preconditions: ["Fake service 已注册"]
    actions: ["以空输出指针调用公开 API"]
    success_criteria: ["返回参数错误", "不进入业务服务"]
    test_data: {}
    cleanup: []
    dimensions: ["error"]
    routing:
      test_surface: "native_api"
      execution_target: "host"
      runtime: "embedded_linux"
      framework_hint: "gtest"
      support_status: "unknown"
      resolution_source: "declared"
    automation_status: "automatable"
    required_verification_level: "L2"
    automation_blockers: []
    assumptions: []
    input_order: 0
recovered_fields: []
warnings: []
errors: []
```

### 6.3 行为

- 优先读取 `AUTOTEST_CASE_JSON_BEGIN` 与 `AUTOTEST_CASE_JSON_END` 之间的机器 JSON。
- 必须读取 root `AUTOTEST_DOCUMENT_JSON_BEGIN/END` context，并证明其与每个叶节点信封的 `document` 完全相同。
- 机器块缺失时，从固定人类标签恢复，并将字段列入 `recovered_fields`。
- 机器块与人类文本冲突或 document context 缺失时退出 3/`input_blocker`，不采用任意一侧；root/leaf context 不一致退出 2/`contract_error`。
- XMind JSON/XML 语法正确但 case 缺任一业务必填字段或 `input_order` 时退出 3。
- draft context 无 `--allow-draft` 时退出 3；带 flag 时输出保留 draft context。
- 同一 case ID 多个叶节点退出 2。
- 只接受 attached children；外部 floating topic 不转换为用例，并产生 warning。
- 读取过程中不执行 XML/HTML 中的任何内容。

### 6.4 验证点

- Zen 与 legacy 生成物都恢复到同一 `case_semantic_set`。
- 缺少 root document context、叶节点缺 `input_order` 或业务必填字段：退出 3。
- draft XMind 无 `--allow-draft`：退出 3；带 flag 时输出 context 完全一致。
- 删除叶节点步骤导致退出 3。
- 修改叶节点预期导致 recovered case 字段变化，读取仍可成功。
- 重复 case ID 退出 2。
- `../evil.json` ZIP 成员退出 5。
- DOCTYPE/ENTITY XML 退出 5。
- 超压缩比 ZIP 退出 5。

## 7. `compare_case_semantics.py`

### 7.1 命令

```yaml
command: "python scripts/compare_case_semantics.py --source <source.yaml> --candidate <candidate> --output <diff.json> [--max-cases <count>] [--allow-draft] [--force]"
inputs:
  source: "design_interface 1.0 或 case_semantic_set 1.0"
  candidate: "design_interface 1.0、case_semantic_set 1.0 或 XMind ZIP"
  max_cases: "闭区间 [1, 20000]，默认 20000"
  allow_draft: "默认 false；source/candidate 任一为 draft 时必须显式提供"
output: "semantic_diff 1.0 JSON"
exit_codes:
  0: "语义一致"
  1: "未预期内部错误"
  2: "输入格式、schema、版本、重复 ID 或输出冲突错误"
  3: "未授权 draft、draft context 缺失/冲突、语义漂移或业务必填字段缺失"
  5: "XMind/ZIP/路径安全失败"
side_effects: "只写 --output；不修改源、候选或测试仓"
```

### 7.2 diff 输出

```yaml
schema_version: "1.0"
document_status: draft | final
validation_mode: draft | formal
acceptance_eligible: false
release_gate_eligible: false
assumptions: []
open_items: []
source:
  path: "<绝对路径>"
  sha256: "<64 hex>"
  semantic_sha256: "<64 hex>"
  document_status: draft | final
  validation_mode: draft | formal
  acceptance_eligible: false
  release_gate_eligible: false
  assumptions: []
  open_items: []
  source_test_cases_path: "<test_cases.yaml路径>"
  source_test_cases_sha256: "<64 hex>"
candidate:
  path: "<绝对路径>"
  sha256: "<64 hex>"
  semantic_sha256: "<64 hex>"
  document_status: draft | final
  validation_mode: draft | formal
  acceptance_eligible: false
  release_gate_eligible: false
  assumptions: []
  open_items: []
  source_test_cases_path: "<test_cases.yaml路径>"
  source_test_cases_sha256: "<64 hex>"
equal: false
summary:
  source_cases: 12
  candidate_cases: 12
  missing_in_source: 0
  missing_in_candidate: 1
  changed_cases: 1
  added_fields: 0
  removed_fields: 1
cases:
  - case_id: "TC-NT-ADP-001"
    status: changed
    changed_fields:
      - path: "success_criteria[0]"
        source_value:
          display: "返回参数错误"
          sha256: "<完整值SHA256>"
          truncated: false
          redacted: false
        candidate_value:
          display: "返回成功"
          sha256: "<完整值SHA256>"
          truncated: false
          redacted: false
    added_fields: []
    removed_fields: []
errors: []
```

### 7.3 比较规则

- `requirement_ids`、`dimensions` 按集合排序后比较。
- `actions`、`success_criteria` 保持顺序。
- Unicode 使用 NFC，换行统一 LF，去除行尾空白。
- 忽略 XMind 节点 ID、布局、样式、主题、ZIP 时间戳和 metadata 时间。
- 未知字段参与比较，路径按 JSON Pointer 或点号加数组下标表示。
- `equal=true` 必须同时有相同 case ID 集合和相同规范化字段。
- source/candidate 任一 draft 时无 `--allow-draft` 退出 3；一个 flag 覆盖两侧。
- `document_status`、`validation_mode`、两个 eligibility 字段、assumptions、open_items 和 source test hash 必须语义一致；缺失或冲突退出 3。
- `equal=true` 还要求文档上下文一致；仅 case 内容相同但 draft/final 或 open_items 不同不得判等。
- 比较先使用完整规范值；生成 diff 时才脱敏和截断。每个展示值最多 2,048 字符，超长值保留前 1,024 与后 1,024 字符并置 `truncated=true`；秘密字段只输出不可逆 SHA-256，`display="<redacted>"`、`redacted=true`。

### 7.4 验证点

- 只改变 XMind 树布局：退出 0。
- 修改优先级：退出 3，定位到 `priority`。
- 删除一个用例：退出 3，定位到 case ID。
- 候选为损坏 ZIP：退出 2/5；不得被当作语义漂移。
- 源数据缺 success criteria 或其他业务必填字段：退出 3。
- JSON/XML 语法正确但文档上下文或 case 业务必填字段缺失：退出 3。
- 超长值不完整写入 diff，但哈希稳定；敏感值不出现在 stdout 或 diff。

## 8. `probe_repository.py`

### 8.1 命令

```yaml
command: "python scripts/probe_repository.py --repository <path> --output <probe.json> [--design <design.yaml>] [--allow-draft] [--adapter <id>] [--max-files <count>] [--max-file-bytes <bytes>] [--timeout-seconds <seconds>] [--force]"
inputs:
  repository: "显式仓库根路径"
  design: "可选 design_interface 1.0；用于确定相关 adapter"
  allow_draft: "默认 false；design 为 draft 时必须显式提供"
  adapter: "可选 adapter ID；可重复"
  max_files: "闭区间 [1, 50000]，默认 5000"
  max_file_bytes: "闭区间 [1024, 16777216] bytes，默认 2097152"
  timeout_seconds: "闭区间 [1, 300]，默认 60"
output: "repository_probe 1.0 JSON"
exit_codes:
  0: "探测完成并写出 probe；能力状态可为 ready/skeleton/unsupported/unknown"
  1: "未预期内部错误"
  2: "参数/schema/版本/输出冲突错误"
  3: "design 缺少确定探测范围的必需字段"
  4: "仓库根不存在、不是目录、权限不足或 probe 无法形成"
  5: "路径、symlink、文件数或读取安全检查失败"
side_effects: "只读 Git/文件；只写 --output；不安装依赖、不运行构建、不连接设备、不写测试仓"
```

### 8.2 输入解析

- 无 `--design` 时探测所有内置适配器，适配器数量由实现固定。
- 有 `--design` 时优先探测其 `routing`/`test_surface` 涉及的能力；仍保留可用适配器证据。
- probe 必须记录 `adapter_registry_version`、实际参与适配器的 `adapter_id/version`，以及源 design/test_cases 路径和 SHA。
- design 为 draft 时默认退出 3；`--allow-draft` 才允许探测，并在 probe 顶层写 `document_status=draft`、`validation_mode=draft`、`acceptance_eligible=false`。
- `--adapter` 与 `--design` 同时使用时，只探测交集；交集为空退出 3。
- 不读取凭据文件、`.env`、home 私有配置或无关目录。
- Git 命令只使用严格 argv 参数，远端 URL 脱敏。

### 8.3 输出结构

使用 `schemas/repository-probe-1.0.schema.json`，至少包含：

```yaml
schema_version: "1.0"
adapter_registry_version: "1.0"
adapter_versions:
  - adapter_id: "pytest"
    adapter_version: "1.0"
source_design_path: "<design_interface.yaml路径或null>"
source_design_sha256: "<64 hex或null>"
source_test_cases_path: "<test_cases.yaml路径或null>"
source_test_cases_sha256: "<64 hex或null>"
document_status: final | draft | null
validation_mode: formal | draft
acceptance_eligible: true | false
release_gate_eligible: false
assumptions: []
open_items: []
repository:
  requested_path: "<绝对路径>"
  resolved_path: "<绝对路径>"
  git_head: "<SHA或null>"
  branch: "main"
  dirty: false
  status_digest: "<SHA256>"
  remote_masked: "<脱敏URL或null>"
capabilities:
  - adapter_id: "pytest"
    adapter_version: "1.0"
    support_status: ready
    implementation_evidence: []
    golden_samples: []
    execution_entries: []
    runtime_evidence: []
    device_evidence: []
    missing: []
    conflicting: []
evidence: []
errors: []
generated_at: "<RFC3339>"
```

### 8.4 状态和证据

- `ready` 需要实现、样本、执行入口三类证据。
- 仅 README、目录或空模板为 `skeleton`。
- 明确不支持才为 `unsupported`，不能把“文件没找到”自动当成不支持。
- 不可读、证据冲突或超限为 `unknown`；如果仍能写出 probe，命令退出 0，由 route 返回 4。
- 每个结论必须有 `evidence_id` 和相对路径或明确的 `kind=error` 证据。
- `dirty=true` 不自动使状态 unknown，但必须记录 status digest。

### 8.5 验证点

- 真实仓库 HEAD/分支与 `git rev-parse` 独立结果一致。
- `adapter_registry_version`、`adapter_versions`、source design/test hash 与探测时输入完全一致。
- 只有 README 的 fixture 为 skeleton。
- 缺 runner 的 fixture 不为 ready。
- 不可读路径退出 4，不写出空 probe 冒充成功。
- draft design 无 `--allow-draft` 退出 3；带 flag 时 probe 保留 draft 标记。
- 仓库内 `config.yaml` 含 token 时，输出无原始 token。
- 探测前后测试仓 Git status 不变。

## 9. `route_cases.py`

### 9.1 命令

```yaml
command: "python scripts/route_cases.py --design <design.yaml> --probe <probe.json> --output <routes.json> [--allow-draft] [--force]"
inputs:
  design: "design_interface 1.0 文件路径"
  probe: "repository_probe 1.0 文件路径"
  allow_draft: "默认 false；draft design 的草稿 pilot 必须显式提供"
output: "route_decision 1.0 JSON"
exit_codes:
  0: "全部用例为 routed 或显式 capability_gap，结果已写出"
  1: "未预期内部错误"
  2: "输入/schema/版本/source hash、probe source hash 或 adapter registry 不一致，或输出冲突错误"
  3: "缺被测对象、操作或成功判据"
  4: "仓库证据不足、能力 unknown 或适配器歧义，结果已写出"
  5: "路径或安全校验失败"
side_effects: "只写 --output；不得修改测试仓、不生成代码"
```

### 9.2 输出结构

```yaml
schema_version: "1.0"
source_design_sha256: "<64 hex>"
source_test_cases_sha256: "<64 hex>"
source_test_cases_path: "<test_cases.yaml路径>"
source_probe_sha256: "<64 hex>"
adapter_registry_version: "1.0"
source_document_status: final | draft
validation_mode: formal | draft
acceptance_eligible: true | false
release_gate_eligible: true | false
assumptions: []
open_items: []
cases:
  - case_id: "TC-NT-ADP-001"
    decision: routed
    adapter_id: "gtest"
    route_kind: single
    route:
      test_surface: "native_api"
      execution_target: "host"
      runtime: "embedded_linux"
      framework: "gtest"
      runner: "fw_gtest_driver"
      dependency_mode: "gmock"
      support_status: "ready"
    routes_by_side: null
    comparison: null
    support_status: "ready"
    evidence_refs: ["EV-a1b2c3d4e5f6"]
    reason_codes: ["surface_match", "runner_evidence", "golden_sample"]
    required_inputs: []
    errors: []
summary:
  total: 1
  routed: 1
  capability_gap: 0
  blocked: 0
generated_at: "<RFC3339>"
```

双侧一致性输出：

```yaml
case_id: "TC-CROSS-001"
decision: routed
adapter_id: "cross_contract"
route_kind: dual
route: null
routes_by_side:
  js:
    side: js
    adapter_id: "js_binding_host"
    test_surface: "js_api"
    execution_target: "host"
    runtime: "generic"
    framework: "binding_host"
    runner: "binding_host_runner"
    dependency_mode: "fake"
    support_status: "ready"
    evidence_refs: ["EV-js001"]
  native:
    side: native
    adapter_id: "gtest"
    test_surface: "native_api"
    execution_target: "host"
    runtime: "embedded_linux"
    framework: "gtest"
    runner: "fw_gtest_driver"
    dependency_mode: "gmock"
    support_status: "ready"
    evidence_refs: ["EV-native01"]
comparison:
  mode: "shared_contract_vector"
  vectors:
    - contract_id: "CTR-NORTH-KV"
      vector_id: "VEC-SET-EMPTY-001"
      required_sides: ["js", "native"]
support_status: "ready"
```

### 9.3 决策语义

| 情况 | decision | support_status | 退出码 |
|---|---|---|---|
| 唯一 ready adapter | `routed` | `ready` | 0 |
| 仅 manual/blocked 用例 | `capability_gap` | `unsupported` | 0 |
| 唯一 skeleton adapter | `capability_gap` | `skeleton` | 0 |
| 唯一 unsupported adapter | `capability_gap` | `unsupported` | 0 |
| 支持域内无匹配 adapter/证据 | `blocked` | `unknown` | 4 |
| surface 不在声明支持表 | `capability_gap` | `unsupported` | 0 |
| adapter/证据 unknown | `blocked` | `unknown` | 4 |
| 多个同等匹配 | `blocked` | `unknown` | 4 |
| 缺 target/action/success | `blocked` | `unknown` | 3 |
| cross-contract 两侧 ready | `routed` + `route_kind=dual` | `ready` | 0 |
| cross-contract 一侧 skeleton/unsupported | `capability_gap` | 该侧状态中的显式缺口 | 0 |
| cross-contract 一侧 unknown/缺证据 | `blocked` | `unknown` | 4 |

`capability_gap` 是显式缺口，不得被下游实现器解释成可生成代码。`blocked` 必须包含可操作 `required_inputs`。

### 9.4 路由规则

- 用例事实源只有 `test_cases.yaml`；路由只消费经校验的冻结快照 `design_interface.test_cases`，不读取 HTML/XMind。
- 必须验证冻结快照与 `test_cases.yaml` 的源哈希和语义一致，防止消费陈旧嵌入数据。
- `document_status` 默认必须为 `final`；draft 无 `--allow-draft` 退出 3。
- 无论 formal/draft，route 输入 test case 数必须至少为 1；空 draft 只能在每一步显式 `--allow-draft` 时 validate/render，不能形成路由或实现。
- draft 带 `--allow-draft` 时输出 `validation_mode=draft`、`acceptance_eligible=false`、`release_gate_eligible=false`，并复制全部 assumptions/open_items；该 route 只能用于草稿 pilot。
- design 与 probe 的 `validation_mode` 必须一致且 draft 输入只能配 draft probe；不一致退出 2。
- route 必须要求 probe 的 `adapter_registry_version` 等于当前 registry 版本，且 probe `adapter_versions` 中每个参与 adapter 的 ID/version 与当前 registry 完全一致；任何差异退出 2，并将 `REPOSITORY_PROBE` 及下游标为失效。
- route 必须要求 `source_design_sha256`、`source_test_cases_sha256` 与 probe 记录的源哈希一致；不一致退出 2。
- probe 的 source design/test path/hash 任一为 null 时不得用于 route，退出 2。
- 设计 `routing.framework_hint` 只在同分时使用。
- support status 等级高于 confidence；0.60 以下的匹配不进入候选。同等级 confidence 差小于 0.10 时，只有唯一精确 framework_hint 才能消歧，否则 blocked/4。
- 旧 solution routing 若被输入到 design 中，标记 `resolution_source=legacy_mapping`，仍不能覆盖 probe。
- `probe` 必须包含 design 所涉及 adapter 的证据；缺失时 blocked/4。
- 输出中的 `source_design_sha256` 必须等于实际 design 文件哈希；不一致退出 2。
- `route_cases.py` 不写代码、不创建目录、不读取环境变量作为隐藏路由。

### 9.5 验证点

- 固定矩阵每行 ready：route 字段完整。
- pure JS Wrapper Host、JSI/NAPI Host、jsunit_lite、ArkTS、CppTestLite 和 OH UI 各自至少一个正例、schema 负例和缺 runner 负例。
- cross-contract ready 必须同时含 `routes_by_side.js` 和 `.native`；任一缺失退出 2，不形成 routed。
- cross-contract 的每个 `(contract_id, vector_id)` 必须唯一，比较项只允许引用同键两侧结果；重复 vector key 或跨 vector 配对退出 2。
- 同类 skeleton：capability_gap 且退出 0。
- unknown：退出 4 并写出 blocked。
- 缺 success criteria：退出 3，即使 probe 存在。
- JS/Native 一侧未执行：路由可 routed，但一致性结果必须走 `not_run`，不能标记 passed。
- draft 无 `--allow-draft` 退出 3；带 flag 的输出仍为 draft 且 formal flags 为 false。
- probe registry version/adapter version/source hash 任一过期：退出 2，且不得复用旧 ready 证据。
- 路由前后测试仓文件哈希集合不变。

## 10. `resume_workflow.py`

### 10.1 命令

```yaml
command: "python scripts/resume_workflow.py --run <run.yaml> --output <resume-result> [--repair-manifest <repair.yaml>] [--allow-draft] [--expected-run-sha256 <sha>] [--dry-run] [--force]"
inputs:
  run: "workflow_run 1.0 YAML"
  repair_manifest: "可选 repair_manifest 1.0，记录已处理的 blocker、授权和期望动作"
  allow_draft: "默认 false；仅显式允许 validation_mode=draft 的 run 恢复"
  output: "dry-run 时为 resume_plan 1.0；非 dry-run 时为新的 workflow_run 1.0"
exit_codes:
  0: "恢复计划或新 run 已写出；输入 run 未改变"
  1: "未预期内部错误"
  2: "run/schema/版本/哈希/输出冲突错误"
  3: "未授权的 draft run、repair manifest 绑定/计数无效、修复条件未关闭或存在业务 blocker"
  4: "仓库证据不足以重算受影响阶段"
  5: "路径/符号链接/安全错误"
  6: "修复需要未授权外部动作"
side_effects: "只写 --output；不删除、覆盖或移动旧证据，不修改 run 输入"
```

### 10.2 repair manifest 最小结构

```yaml
schema_version: "1.0"
run_id: "RUN-20261118-120000-demo-a1b2c3d4"
expected_run_sha256: "<64 hex>"
repairs:
  - repair_id: "REPAIR-REPOSITORY-PROBE-01"
    stage: "REPOSITORY_PROBE"
    error_ids: ["ERR-REPOSITORY_PROBE-global-1234abcd"]
    retry_count: 0
    max_retries: 2
    resolved: true
    evidence_paths: ["evidence/probe.json"]
    required_action: "已完成"
    authorization_ref: null
external_actions: []
```

`repair_manifest` 规则：

- `run_id` 必须与输入 run 完全一致；`error_ids` 非空且每个 ID 存在于该 run 的 errors。
- 同一 error ID 只能由一个 active repair 绑定，不得跨 run 或跨 stage 复用。
- `retry_count` 是已执行 retry 次数，闭区间 `[0, 2]`；`max_retries` 固定为 `2`。
- `resolved=true` 必须有当前 run 输出目录内的 evidence path 和关闭说明；原 error 保留并追加 resolution。
- repair manifest 本身可选。无 manifest 时只允许输入哈希失效传播或 no-op；不能清除 failed/blocked。

### 10.3 resume plan

```yaml
schema_version: "1.0"
run_id: "<run id>"
source_run_sha256: "<64 hex>"
target_run_sha256: "<64 hex或null>"
document_status: draft | final
validation_mode: formal | draft
acceptance_eligible: true | false
release_gate_eligible: false
assumptions: []
open_items: []
resume_from: "REPOSITORY_PROBE"
reused_stages: ["INTAKE", "STRATEGY", "SOLUTION", "CASE_DESIGN", "DESIGN_REVIEW"]
invalidated_stages:
  - stage: "REPOSITORY_PROBE"
    reason: "repository_head_changed"
    prior_status: "completed"
    new_status: "pending"
downstream_stages: ["ROUTE_REVIEW", "IMPLEMENTATION", "IMPLEMENTATION_REVIEW", "VERIFICATION", "TEST_REVIEW"]
preserved_artifacts: []
superseded_artifacts: []
blocking_errors: []
external_action_required: []
generated_at: "<RFC3339>"
```

### 10.4 行为

- 默认不原地覆盖：`output` 必须与 `run` 不同。
- run 或任一被重算/登记的 artifact 为 draft 时默认退出 3；`--allow-draft` 才可恢复，一个 flag 覆盖全部输入，输出 plan/run 继续固定 draft、`acceptance_eligible=false`、`release_gate_eligible=false`。
- `--expected-run-sha256` 与输入实际哈希不一致时退出 2，防止并发误用。
- `--dry-run` 只生成 plan，不生成新 run。
- 输入变化使最早阶段及全部下游阶段 `pending`；旧状态和产物加入 history/superseded，不删除。
- 仓库 HEAD 变化使 `REPOSITORY_PROBE` 及其后失效；只改 XMind 布局不使设计语义失效。
- 同一失败阶段的 transient infrastructure error 只允许通过精确绑定 error ID 的 repair manifest 重试，`retry_count` 必须小于 `max_retries=2`。
- 任何需要设备、烧录、正式 CI 或远端的动作，只生成 `external_action_required`，不执行。

### 10.5 验证点

- strategy 输入修改使 `STRATEGY` 及后续 pending，INTAKE 保持。
- 仅 HTML 字节变化、语义未变时不失效。
- case action 变化使 CASE_DESIGN 及后续失效。
- 仓库 HEAD 改变使 probe 及后续失效，旧产物仍存在。
- 输入 run 和输出 run 相同路径退出 2。
- repair manifest 无对应 error ID 退出 3。
- repair manifest 跨 run、重复绑定、`retry_count=2` 或 `max_retries!=2` 退出 3。
- 无 repair manifest 且只有 failed/blocked 时生成保留 blocker 的 plan，不得自动清错。
- draft run 无 `--allow-draft` 退出 3；显式允许后 flags 保持 false。
- 旧证据文件删除数必须为 0。

## 11. `verify_implementation.py`

### 11.1 命令

```yaml
command: "python scripts/verify_implementation.py --implementation <implementation.yaml> --repository <path> --output-dir <dir> [--execute] [--allow-draft] [--max-level L0|L1|L2|L3] [--require-pass] [--authorization <authorization.json>] [--command-timeout <seconds>] [--max-total-seconds <seconds>] [--force]"
inputs:
  implementation: "implementation_interface 1.0"
  repository: "已确认的真实仓库路径"
  execute: "缺省为计划校验；显式时运行命令"
  allow_draft: "默认 false；implementation 或引用 route/probe/report 任一为 draft 时必须显式提供"
  max_level: "默认 L2；L3 需设备和当次授权"
  command_timeout: "闭区间 [1, 300] 秒，默认 300"
  max_total_seconds: "闭区间 [1, 3600] 秒，默认 3600，且必须 >= command_timeout"
  authorization: "设备/外部动作需要的 authorization 1.0"
output: "verification_report 1.0 JSON 及 output-dir/evidence 下的证据"
exit_codes:
  0: "校验/执行流程完成并写出报告；报告 verdict 由内容决定"
  1: "未预期内部错误"
  2: "输入/schema/版本/命令计划/输出冲突错误"
  3: "未授权 draft、实现接口缺 case 映射、业务必填字段或证据结构"
  4: "请求级别不可达或仓库证据不支持计划"
  5: "命令、路径、ZIP/XML、脱敏或输出安全失败"
  6: "L3、设备或外部动作无有效授权"
  7: "给出 --require-pass 且存在非 passed 结果"
side_effects: "只写 output-dir；命令必须使用 out-of-tree 构建、无缓存/字节码写入测试仓；不推送、不烧录、不租设备"
```

### 11.2 执行模式

- 无 `--execute`：只做实现与命令计划校验，所有可执行步骤标 `not_run`，原因 `execution_not_requested`。
- 有 `--execute`：按 adapter `verification_plan` 与实际命令执行到 `max_level`。
- L3 只有在仓库、设备、镜像、连接、超时、授权和证据目录全部可证明时才可执行。
- 不使用 shell 拼接；只执行 `argv` 数组。
- 失败重试最多 2 次，且仅限已分类 `infrastructure_failed`。
- 退出码 0 只表示报告生成正常，不代表验证通过；`verdict` 必须读取报告。
- verification report 的 eligibility 字段只是冻结快照；run 的 acceptance/release eligibility 只能由 workflow gate event 计算。

### 11.3 verification report

```yaml
schema_version: "1.0"
run_id: "<run id>"
implementation_sha256: "<64 hex>"
document_status: draft | final
validation_mode: formal | draft
acceptance_eligible: true | false
release_gate_eligible: false
assumptions: []
open_items: []
source_design_sha256: "<64 hex>"
source_test_cases_sha256: "<64 hex>"
repository:
  path: "<绝对路径>"
  git_head: "<SHA或null>"
  status_digest: "<SHA256>"
generated_at: "<RFC3339>"
requested_max_level: L2
results:
  - result_id: "VR-<sha24(case_id,contract_id,vector_id,side,level,attempt)>"
    case_id: "TC-NT-ADP-001"
    contract_id: "CTR-NT-ADP"
    vector_id: "VEC-NULL-OUTPUT"
    side: single
    attempt: 1
    command: ["python", "-c", "import py_compile,sys; py_compile.compile(sys.argv[1], cfile=sys.argv[2], doraise=True)", "tests/example.py", "<run-dir>/pyc/example.pyc"]
    cwd: "<repository-root>"
    env:
      PYTHONDONTWRITEBYTECODE: "1"
      PYTHONPYCACHEPREFIX: "<run-dir>/pycache"
    exit_code: 0
    started_at: "<RFC3339>"
    finished_at: "<RFC3339>"
    level: L1
    verdict: passed
    failure_class: null
    reason_code: null
    stdout_path: "evidence/VR-.../stdout.log"
    stderr_path: "evidence/VR-.../stderr.log"
    xml_path: null
    screenshots: []
    attachments: []
    source_revision: "<SHA>"
    environment_fingerprint: "<SHA256>"
    device_id_masked: null
    expected: "语法检查通过"
    observed: "exit_code=0"
    message: "passed"
    retry_count: 0
comparisons:
  - comparison_id: "CMP-TC-CROSS-001-CTR-NORTH-KV-VEC-EMPTY-001"
    case_id: "TC-CROSS-001"
    contract_id: "CTR-NORTH-KV"
    vector_id: "VEC-EMPTY-001"
    result_ids_by_side:
      js: "VR-<sha24(case_id,contract_id,vector_id,js,L3,1)>"
      native: "VR-<sha24(case_id,contract_id,vector_id,native,L3,1)>"
    verdict: passed
    compared_fields: ["business_outcome", "error_category", "key_data"]
    reason_code: null
summary:
  cases: 1
  attempted: 1
  passed: 1
  product_failed: 0
  test_failed: 0
  infrastructure_failed: 0
  blocked: 0
  not_run: 0
  comparisons_total: 1
  comparisons_not_run: 0
highest_verified_level: L1
assumptions: []
conflicts: []
open_items: []
```

### 11.4 verdict 规则

| 情况 | verdict | failure_class | reason_code |
|---|---|---|---|
| 明确观测符合成功判据 | `passed` | null | null |
| 已执行且产品行为不符合已确认判据 | `product_failed` | null | null |
| 测试断言/fixture/数据/代码错误 | `test_failed` | `assertion_error` 等允许值 | null |
| 工具链/设备/网络/权限/服务不可用 | `infrastructure_failed` | `toolchain_missing` 等允许值 | null |
| 缺输入或能力，无法执行 | `blocked` | null | 非空 |
| 已生成计划但未执行 | `not_run` | null | `execution_not_requested` 或具体原因 |

普通文本 `FAIL`、`ERROR` 或非零退出码不能直接决定分类；错误分类必须由 adapter `normalize_result` 和证据共同给出。

`failure_class` 只允许：

- `test_failed`：`assertion_error`、`fixture_error`、`test_data_error`、`test_code_error`。
- `infrastructure_failed`：`toolchain_missing`、`device_unavailable`、`network_unavailable`、`permission_denied`、`service_unavailable`、`timeout`、`unknown`。
- 其他 verdict 为 `null`；`blocked` 与 `not_run` 必须另给非空 `reason_code`。

### 11.5 验证点

- 无 `--execute` 时报告仍有完整计划，所有执行结果 `not_run`，不能是 passed。
- draft implementation/route/probe/report 无 `--allow-draft` 时退出 3；一个 flag 覆盖全部输入，报告保留 draft context 和非正式资格。
- `result_id` 唯一键必须是 `(case_id, contract_id, vector_id, side, level, attempt)`；重复键、重复 result_id 或 side 与 route 不匹配退出 2。
- cross-contract 的 `comparisons[]` 按 `(case_id, contract_id, vector_id)` 配对 JS/Native result IDs；任一侧 not_run 时 comparison 必须 not_run。
- py_compile 必须显式 `cfile` 指向 run 输出目录，并设置 `PYTHONDONTWRITEBYTECODE=1`/`PYTHONPYCACHEPREFIX`；执行前后源树不得新增 `__pycache__` 或 pyc。
- L2 可达时 highest level 为 L2；L3 未执行不得抬升。
- 只有 L1 结果时 `highest_verified_level=L1`，不能示例或汇总成 L2。
- Host pytest/GTest 通过后 `highest_verified_level` 最多 L2。
- 设备 XML/日志缺失时不得标 L3 passed。
- 无授权 L3 退出 6，不连接设备。
- 命令超时被标为 infrastructure_failed 或 blocked，不改成 passed。
- `--require-pass` 且报告有 not_run 或失败时退出 7。
- `--command-timeout > --max-total-seconds`、零值、负值或越界值退出 2。

## 12. `autotest_workflow.py`

### 12.1 命令

```yaml
command: "python scripts/autotest_workflow.py design --intake <intake.yaml> --output-dir <run-dir> [--allow-draft] [--dry-run]"
inputs:
  intake: "workflow_intake 1.0"
  output_dir: "本次 run 的空目录；不得是测试仓"
  allow_draft: "默认 false；显式允许设计草稿 pilot"
output: "workflow_run 1.0 + 阶段目录/状态；首次调用创建全部待执行阶段，并只把 INTAKE 置为 in_progress"
exit_codes:
  0: "run 或 dry-run plan 已创建"
  1: "未预期内部错误"
  2: "输入/schema/版本/输出冲突"
  3: "未授权 draft、需求/项目/质量目标等业务输入缺失"
  4: "指定构件不可读"
  5: "输出路径/符号链接不安全"
  6: "intake 声明需要未授权外部动作"
side_effects: "只创建 run-dir 内文件；不改测试仓、不安装 Skill"
```

```yaml
command: "python scripts/autotest_workflow.py implement --design <design.yaml> --design-review <review.yaml> --repository <repo> --output-dir <run-dir> [--allow-draft] [--execute] [--authorization <json>]"
inputs:
  design: "design_interface 1.0；默认 final"
  design_review: "SE 签发的 workflow_event 1.0，stage=DESIGN_REVIEW 且 review 非空；必须绑定 design 和 test_cases.yaml 哈希"
  repository: "真实仓库路径"
  output_dir: "本次 run 产物目录"
  allow_draft: "默认 false；显式允许 draft pilot"
output: "workflow_run 1.0、probe/route 及后续阶段状态；summary 记录 validation_mode/acceptance flags"
exit_codes:
  0: "可执行阶段完成并写出产物；未执行阶段明确 waiting/not_run"
  1: "未预期内部错误"
  2: "契约/schema/版本/输出冲突"
  3: "未授权 draft、design 缺可实施用例语义或 DESIGN_REVIEW evidence 无效"
  4: "仓库能力不足或路由不确定"
  5: "安全错误"
  6: "需要外部动作但无授权"
side_effects: "默认不执行设备或外部动作；只写 output-dir，除非后续明确的测试代码落地阶段"
```

```yaml
command: "python scripts/autotest_workflow.py resume (--run <run.yaml> | --run-root <runs-dir>) --output <run.yaml> [--repair-manifest <repair.yaml>] [--allow-draft] [--dry-run]"
inputs:
  run: "可选的明确 workflow_run 1.0；提供时优先于 run-root"
  run_root: "可选目录；扫描其下 workflow_run 1.0，按 updated_at 选择最近未完成 run"
  repair_manifest: "可选 repair_manifest 1.0；与 resume_workflow.py 完全相同"
  allow_draft: "默认 false；run 或待重算 artifact 为 draft 时必须显式提供"
  output: "新的 run 或 resume plan 路径，不能与输入相同"
output: "workflow_run 1.0 或 resume_plan 1.0"
exit_codes:
  0: "恢复计划/新 run 已写出"
  1: "未预期内部错误"
  2: "契约/哈希/输出冲突"
  3: "未授权 draft 或修复条件未关闭"
  4: "仓库证据不足"
  5: "安全错误"
  6: "仍需要外部授权"
side_effects: "不原地修改旧 run，不删除旧证据"
```

```yaml
command: "python scripts/autotest_workflow.py record-stage --run <run.yaml> --event <event.yaml> --output <new-run.yaml> [--allow-draft] [--expected-run-sha256 <sha>] [--force]"
inputs:
  run: "workflow_run 1.0"
  event: "workflow_event 1.0"
  allow_draft: "默认 false；run、event 或其引用 artifact 任一为 draft 时必须显式提供"
  expected_run_sha256: "可选并发保护值"
output: "新的 workflow_run 1.0；输入 run 不变"
exit_codes:
  0: "事件合法，transition/review/artifact/summary 已原子写入新 run"
  1: "未预期内部错误"
  2: "run/event/schema/哈希/输出冲突"
  3: "未授权 draft、非法迁移、review gate 不满足或事件业务字段不完整"
  4: "引用 artifact/evidence 不可读或无法计算哈希"
  5: "路径/符号链接安全错误"
side_effects: "只写 output；追加 transition/history，不删除旧证据"
```

### 12.2 workflow_intake 最小字段

```yaml
schema_version: "1.0"
mode: design | implement | resume
document_status: draft | final
validation_mode: formal | draft
acceptance_eligible: false
release_gate_eligible: false
project:
  name: "<项目名称>"
  type: "<项目类型>"
  repository_candidates: []
  requirement_baseline: "<需求版本或文件>"
requirement_inputs: []
strategy_inputs: []
solution_inputs: []
design_inputs: []
quality_targets: []
constraints: []
requested_actions: []
authorizations: []
assumptions: []
conflicts: []
open_items: []
```

### 12.3 `workflow_event 1.0`

`record-stage` 是唯一阶段推进接口；最小结构：

```yaml
schema_version: "1.0"
event_id: "EVT-STRATEGY-READY-01"
run_id: "<run id>"
stage: "STRATEGY"
event_type: stage_transition | acceptance_gate | release_gate
document_status: draft | final
validation_mode: formal | draft
acceptance_eligible: false
release_gate_eligible: false
assumptions: []
open_items: []
transition:
  from: "in_progress"
  to: "ready_for_review"
  actor: "<role或agent id>"
  message: "<脱敏消息>"
  input_hashes: []
artifacts:
  - artifact_id: "ART-STRATEGY-INTERFACE"
    type: "strategy_interface"
    source_path: "<source doc path或null>"
    source_sha256: "<64 hex或null>"
    path: "strategy_interface.yaml"
    sha256: "<64 hex或null>"
    semantic_sha256: "<64 hex或null>"
    source_test_cases_path: "<test_cases.yaml路径或null>"
    source_test_cases_sha256: "<64 hex或null>"
    document_status: draft | final
    validation_mode: draft | formal
    acceptance_eligible: false
    release_gate_eligible: false
    assumptions: []
    open_items: []
review: null
eligibility_request: null
gate_evidence: null
```

`source_path` 是允许 source root 内的项目相对路径，`source_sha256` 对应只读来源；`path` 必须相对目标 run 目录，`sha256` 对应 run archive。二者不能互换，source 文件存在不代表 run archive 已登记。

非空 `eligibility_request` 固定为：

```yaml
acceptance_eligible: true | false
release_gate_eligible: true | false
```

`review` 非空时结构：

```yaml
review_id: "REVIEW-DESIGN-<run>"
stage: "DESIGN_REVIEW"
reviewer: "SE"
status: approved | approved_with_conditions | approved_for_draft_validation | changes_requested
scope: formal | draft_validation
design_sha256: "<design SHA256>"
source_test_cases_sha256: "<test_cases.yaml SHA256>"
findings: []
conditions: []
evidence: []
reviewed_at: "<RFC3339>"
```

`acceptance_gate` / `release_gate` event non-null `gate_evidence`：

```yaml
acceptance_matrix_artifact_id: "ART-ACCEPTANCE-MATRIX"
acceptance_matrix_source_path: "docs/testing/acceptance-matrix-<run_id>.json"
acceptance_matrix_run_path: "evidence/acceptance-matrix.json"
acceptance_matrix_source_sha256: "<64 hex>"
acceptance_matrix_run_sha256: "<64 hex>"
verification_report_path: "verification-report.json"
verification_report_sha256: "<64 hex>"
test_review_id: "REVIEW-TEST-<run>"
se_review_evidence_artifact_id: "ART-SE-REVIEW-EVIDENCE"
se_review_evidence_source_path: "docs/reviews/se-review-evidence-<review_id>.json"
se_review_evidence_run_path: "evidence/reviews/<review_id>.json"
se_review_evidence_source_sha256: "<64 hex>"
se_review_evidence_run_sha256: "<64 hex>"
se_review_id: "SE-REVIEW-<project>-<sequence>"
release_authorization_artifact_id: "ART-RELEASE-AUTHORIZATION | null"
release_authorization_source_path: "docs/reviews/release-authorization-<run_id>.json | null"
release_authorization_run_path: "evidence/reviews/release-authorization.json | null"
release_authorization_source_sha256: "<64 hex或null>"
release_authorization_run_sha256: "<64 hex或null>"
release_approver: "<指定发布批准人或null>"
```

`gate_evidence` 只是 run archive 的引用；实体 acceptance matrix 必须同时提供 `case_scopes[]`、automated `items[]` 和 `manual_acceptance_items[]`。每个 scope 至少含 `case_id`、`acceptance_mode`、`reason`、`owner`、`requirement_refs`、`evidence_ids`、`exclusion_review_id`；manual item 必须含 `acceptance_id`、`evidence_id`、`test_case_ids`、`requirement_refs`、`status`、`reviewer`、`evidence_path`、`sha256`、`reviewed_at`，且 acceptance_id/evidence_id 各自全局唯一。具体集合算法以第 4.11 节为准。

`case_scopes[].evidence_ids` 的取值域按 mode 隔离：automated 只能引用 verification result ID，manual 只能引用 manual evidence ID，accepted_exclusion 必须为空；三种 mode 不得共用同一 evidence 引用。

规则：

- 事件中的 `run_id`、`stage`、`validation_mode` 必须与目标 run 一致。
- `event_type=stage_transition` 只能请求 eligibility=false；普通 stage event 请求 true 时退出 3。
- `case_scopes[]` 的 case_id 并集必须精确等于全部 design case ID 且不得重复；`acceptance_mode` 只允许按 `automatable/manual/blocked -> automated/manual/accepted_exclusion` 映射，reason/owner 非空，traceability-exclusion reason 必须与 design 完全一致并允许空 requirement_refs。
- automated scope 由 `items[]` 精确覆盖：test_case_ids 并集等于全部 automated case，item evidence_ids 等于对应 scope evidence 的并集且精确引用 passed verification result，case 匹配、level 达标，not_run 一律阻断。manual scope 由一一对应的 `manual_acceptance_items[]` 覆盖：evidence_id/status=passed、reviewer 为注册 run agent、`evidence/manual/` 下 run-relative evidence_path/hash/reviewed_at 有效，不要求也不得伪造自动化 result；路径逃逸退出 5。
- accepted_exclusion scope 仅供 blocked case 使用，且不得进入 automated items/manual items：evidence_ids=[]，reason/owner 非空，exclusion_review_id 必须精确等于同 run、SE approved、open_blockers=[] 的有效 review-evidence review_id，且 reviewed artifact/current hash/revision/previous-review 链闭合；未批准、跨 run 或不存在均阻断。
- `event_type=acceptance_gate` 的 stage 固定为 `TEST_REVIEW`，只有 run 在 final/formal、必需阶段完成（implement 的四个合法 skipped 必须带有效 entry basis 和 DESIGN_REVIEW approval）、automated scope 的 verification 无失败/未执行、case scope/automated item/manual item/exclusion evidence 全部闭合、TEST_REVIEW approved、SE review evidence 的 reviewer_role=SE、reviewer_session_id 是唯一 SE agent_id、source_revision=run.source_control.revision、previous_review_id 为同 run 紧邻链且 reviewed artifact hashes 与当前 active hash 一致时计算 acceptance=true；任一条件缺失保持 false 并退出 3。
- `event_type=release_gate` 的 stage 固定为 `DELIVERY`，还要求 acceptance_eligible=true、`ART-RELEASE-AUTHORIZATION`、目标 run 匹配、未过期、release_approver 一致；缺失时 release=false 并退出 3。
- event 或目标 run 为 draft 时 `record-stage --allow-draft` 必须显式提供；一个 flag 同时覆盖两者及 event 引用 artifact，不允许 run-bound 隐式放行。
- 唯一例外是 `implement --design-review` 导入先前 run 的 DESIGN_REVIEW event；此时保留源 run/event SHA，不能把该 event 当作新 run 的任意阶段 transition。
- CLI 计算实际 artifact 文件哈希并与事件声明比对；不接受 Agent 自报哈希。
- record-stage 读取当前 Git `rev-parse HEAD` 写入 `workflow_run.source_control.revision`；不得使用 event/agent 自报 revision，review_evidence.source_revision 不一致时退出 3。
- acceptance/review/release evidence 必须同时给出 source_path、source_sha256、run-relative path 和 run sha256；source_path 必须命中第 4.13 节固定 root，CLI 用临时文件、fsync、rename 原子复制；hash 不一致退出 2，路径或 symlink 逃逸退出 5。
- manual_acceptance_items 的 evidence_path/sha256 必须由 record-stage 登记为 `type=manual_acceptance_evidence` 的 run artifact；实际文件缺失、hash 不一致、路径逃逸或试图登记为自动化 result 时阻断。
- review_id 在 source root 内全局唯一；同一 run 的首份 previous_review_id=null，后续必须指向 append 顺序中上一份同 run review，链存在断点、环、跨 run 或重复时退出 3。
- run archive 已存在且 hash 不同、不同 run 复用同一 run_id/review_id source filename、或 source symlink 逃出允许根时阻断，禁止覆盖。
- formal gate 只读取 run archive；source 文件仅供审计。gate evidence 中的 source/run path 与 artifact registry 必须一致。
- 一次事件最多修改一个 stage；`DESIGN_REVIEW` 必须使用 `design_review_evidence` 并通过哈希绑定，不能被 `implement` skip。
- 只有 `INTAKE`、`STRATEGY`、`SOLUTION`、`CASE_DESIGN` 在 implement 入口可因已有 design 被标记 skipped；其它阶段出现 `to=skipped` 时退出 3。
- draft event 只能产生 `validation_mode=draft`、`acceptance_eligible=false`、`release_gate_eligible=false`；不能通过 event 把 draft 升级为 final。
- 写入后重算 `summary.stage_counts`、总体 status 和 `summary.eligibility_gate`；任何 eligibility=true 都必须有对应 gate evidence，不能由普通 event 自报。

### 12.4 行为

- 统一入口只编排阶段并调用确定性 CLI，不替代 Skill 的推理正文。
- `design` 首次调用创建所有阶段为 pending，并把 `INTAKE` 置为 in_progress；后续通过 `record-stage` 推进 STRATEGY/SOLUTION/CASE_DESIGN/DESIGN_REVIEW。
- design 成功返回的 `stage_counts` 固定为 `pending=11, in_progress=1`；纯创建前 `pending=12, in_progress=0` 仅可用于独立 `pre-start` 示例，不能作为 design 成功输出。
- `design --dry-run` 可返回 `pre-start` 计划，但不得写 run，也不得把 `pending=12` 标成已启动。
- design 成功返回的总体 status 固定为 `in_progress`；`pre-start` 为 `pending`。
- `design` 的 intake `validation_mode=draft` 默认退出 3；`--allow-draft` 才创建 draft run，并保留 assumptions/open_items。
- `design --allow-draft` 同时覆盖 `requirement_inputs`、`strategy_inputs`、`solution_inputs` 和 `design_inputs` 中所有可识别 draft；任一遗漏即退出 3。
- design/implement 读取已发布 strategy 1.1 或 legacy solution 1.0 时，必须先调用同一 legacy context 派生；派生只作用于内存，不得回写源文件。
- `implement` 从已有 design 进入时只 skip INTAKE/STRATEGY/SOLUTION/CASE_DESIGN；DESIGN_REVIEW 必须保留且引用 approved/approved_for_draft_validation evidence。
- `--design-review` 可以来自先前 design run；其 `run_id` 不要求等于新 implement run，但 review 中的 design/source-test-cases 哈希必须匹配，原 event SHA 和 source run ID 必须登记到新 run 的 review evidence。
- `implement` 默认要求 design final；draft 只有 `--allow-draft` 才进入草稿 pilot，且 run 的 formal flags 永远 false。
- `resume` 只重算状态和产出恢复计划/新 run，不自行执行烧录、CI 或设备动作。
- `resume` 未给 `--run` 时必须给 `--run-root`；多个未完成 run 的 `updated_at` 相同或候选无效时退出 4，禁止按目录名猜测。
- `resume` 的 repair manifest 可选；无 manifest 时不得清除 failed/blocked，draft run 无 `--allow-draft` 退出 3。
- design/implement/resume 的一个 `--allow-draft` 必须覆盖 intake、design、review、run、event 和引用 artifact 的全部 draft 输入；任一遗漏即退出 3。
- `exit 0` 不等于所有阶段完成；必须读取 run 的 stage 状态。
- 未执行阶段标记 `pending` 或 `blocked`，不能伪造 approved。

### 12.5 验证点

- 初始创建可使总体为 `pending`；若同次调用启动 INTAKE，仅 INTAKE 从 pending 转 in_progress。
- design 成功输出必须断言 `stage_counts.pending=11, in_progress=1`。
- `implement` 的 skipped 集合精确等于 `INTAKE/STRATEGY/SOLUTION/CASE_DESIGN`；缺少 DESIGN_REVIEW 或 review hash 不匹配退出 3。
- review 的 design/source-test-cases 哈希匹配且 open blockers 为空才放行；条件通过但条件未关闭仍 blocked。
- draft design/intake 默认退出 3；显式 `--allow-draft` 后 workflow/probe/route/resume 全链保持 draft flags。
- record-stage 的非法迁移、跨 run event、重复 event、跳过 DESIGN_REVIEW 或尝试把 draft 升级 formal 均退出 3。
- record-stage 遇到 draft run/event 无 `--allow-draft` 退出 3；带 flag 后全部输出保持 draft context。
- formal eligibility：任一 blocker/review/verification/matrix/SE evidence 未关闭时 acceptance=false；全部关闭后 acceptance_gate 才能置 true。
- acceptance scopes：合法 manual 的 passed human evidence 可验收；manual 缺证据或 not_run 阻断；blocked 无 SE exclusion approval 阻断，有效 accepted_exclusion 可验收。
- scope 集合：case_scopes 重复/漏 case/未知 case、automated items 混入 manual/excluded case、或 traceability-exclusion reason 缺失/不一致均退出 3。
- release_gate_eligible 在缺独立、未过期、target/approver 匹配的 release authorization 时保持 false；普通 stage_transition event 无权置 true。
- 无 repair manifest 时不得清除 failed/blocked；有 manifest 时 error ID、run ID、retry_count 和 max_retries 必须匹配。

## 13. `install_skills.py`

### 13.1 命令

```yaml
command: "python scripts/install_skills.py --source <repo/skills> --target <skills-root> [--skill <name>] [--dry-run | --apply] [--backup-dir <dir>]"
inputs:
  source: "本仓 skills 目录"
  target: "目标 Skill 安装根，例如 .agents/skills"
  skill: "可选、可重复；默认五个 Skill"
  dry_run: "默认行为"
output: "stdout cli_result；apply 时写目标 Skill 快照和 backup"
exit_codes:
  0: "计划或同步完成；无未知改动覆盖"
  1: "未预期内部错误"
  2: "源/目标/schema/版本错误"
  3: "目标存在未声明的本地修改或版本冲突"
  5: "目标越界、符号链接或备份路径不安全"
side_effects: "dry-run 只读；--apply 只写 target 及 backup；不修改 source、不触发上传/CI"
```

### 13.2 行为

- 五个 Skill 名称固定为 `autotest-workflow`、`autotest-strategy`、`autotest-solution`、`autotest-case-design`、`autotest-case`。
- 复制前检查每个 Skill 的 `SKILL.md`、frontmatter、版本和 handoff contract。
- 目标已有未知本地改动时停止；不强制覆盖。
- `--apply` 必须显式给出；不存在默认安装。
- 备份包含旧文件哈希和版本，不包含用户凭据。
- 安装完成后调用/建议执行 `verify_installed_skills.py`，但不得自动执行外部上传。

## 14. `verify_installed_skills.py`

### 14.1 命令

```yaml
command: "python scripts/verify_installed_skills.py --root <skills-root> [--expected-source <repo/skills>] [--output <report.json>] [--force]"
inputs:
  root: "Skill 安装根"
  expected_source: "可选的仓库 skills 快照"
output: "cli_result 1.0；可选写出详细报告"
exit_codes:
  0: "所有预期 Skill 可发现且版本/契约/哈希一致"
  1: "未预期内部错误"
  2: "缺 SKILL.md、frontmatter/schema/版本/清单错误"
  3: "Skill 语义或契约字段与 expected source 不一致"
  5: "根路径/符号链接安全错误"
side_effects: "只读 root；只写可选 --output"
```

### 14.2 输出 details

```yaml
root: "<绝对路径>"
expected_skills: 5
discovered_skills: 5
skills:
  - name: "autotest-workflow"
    present: true
    skill_sha256: "<64 hex>"
    version: "1.0.0"
    handoff_contracts: ["workflow_run 1.0", "route_decision 1.0"]
    status: valid
missing: []
mismatches: []
errors: []
```

## 15. 接口测试设计直接输入

测试 agent 可直接按下列维度建立用例，不需要猜测内部实现：

| 维度 | 必测接口 |
|---|---|
| 参数完整性 | 每个命令的必选/可选参数、重复参数、未知参数；`--help/-h` 纯文本 stdout、退出 0 |
| 数值边界 | `[min,max]`、零/负值、越界、重复单值参数、冲突参数和优先级 |
| 输入格式 | YAML/JSON 重复键、版本、非法枚举、缺字段、final/draft 默认拒绝与显式 allow |
| 输出契约 | stdout `cli_result`、schema、文件存在、哈希、原子性 |
| 退出码 | 每命令允许集合及多错误优先级 |
| 负向业务 | 缺对象/动作/成功判据、重复 ID、未知能力、路由歧义 |
| 兼容性 | solution 1.0/1.1、未知字段保留、主版本阻断 |
| XMind | Zen/legacy 结构、注释元数据、重复 ID、路径穿越、XML 实体 |
| HTML | 转义、CSP、零外部请求、搜索/过滤/折叠、响应式 |
| 探测 | ready/skeleton/unsupported/unknown 四态、Git HEAD、dirty、脱敏 |
| 路由 | 单侧/双侧 route、纯 JS/JSI/ArkTS/CppTestLite、legacy hint、confidence 平局、capability_gap |
| 恢复 | 输入哈希、下游失效、旧证据保留、repair error-ID 绑定、retry 上限、draft run |
| 工作流 | 初始 pending、record-stage 原子推进、DESIGN_REVIEW 不可 skip、summary 重算 |
| 验证 | L0-L3、verdict、failure_class、not_run、授权和证据 |
| 安全 | ZIP 炸弹、路径穿越、命令注入、日志脱敏、外部动作 |
| 安装 | dry-run、冲突、备份、发现检查、未知本地改动 |

测试必须同时检查“命令返回什么”和“产生了什么可验证证据”。只检查退出码、文件存在或 Agent 自述不算通过。

## 16. 接口一致性自检

- 所有命令输出都以 `cli_result 1.0` 包裹，域工件另有明确 schema。
- validate/normalize/render/read/compare/probe/route/resume/verify/workflow/record-stage 都提供 `--allow-draft`；--help 仍为纯文本例外。
- 详细设计第 11 章的公共退出码与本文一致。
- 所有路径写入都有明确根和原子性要求。
- `route_cases.py` 的 0/2/3/4 与任务要求的语义一致。
- `not_run` 不映射为 passed，`capability_gap` 不自动阻断写报告但阻断代码生成。
- `--help/-h` 是唯一非 JSON stdout 例外；其他参数错误也必须返回 `cli_result`。
- legacy strategy/solution context 缺失时按确定规则派生，validate 不改输入，normalize 输出补齐。
- coverage 文件内部与 manifest coverage artifact 携带同一完整 document context。
- formal eligibility 只由 acceptance/release gate event 依据完整 evidence 计算；普通 stage event 无权置 true。
- acceptance matrix 的 case_scopes 必须与当前 design case/requirement 集合交叉校验；automated scope 验证 passed evidence/level，manual scope 验证人工证据，accepted_exclusion 验证 SE exclusion approval。
- SE review evidence 使用 role=SE 的 run.agent_id、当前 source_control.revision 和同 run previous_review_id 链。
- formal evidence 区分 source_path 与 run archive path，record-stage 双 hash 校验后 gate 只消费 run archive。
- draft 默认拒绝和 `--allow-draft` pilot 必须覆盖第 2.7 节列出的完整 13 个消费入口。
- XMind/HTML 的源哈希、语义哈希和回读证据均在各命令间可追踪。
- 23 个版本化 schema 中，六个主契约保持基线不变；`workflow_event 1.0`、`acceptance-matrix 1.0`、`review-evidence 1.0` 为 SE 批准的公开辅助契约。
- probe registry/source hash 与 route 必须同版本；JS/Native result 必须按 contract/vector/side 唯一配对。
- 测试 agent 可以用 fixture 构造每个分支，用 stdout JSON、输出文件、退出码和副作用断言验证。
