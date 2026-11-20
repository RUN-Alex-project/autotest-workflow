# Agent 自动化测试工作流接口测试计划

| 项目 | 值 |
|---|---|
| 文档版本 | 1.3 |
| 日期 | 2026-11-18 |
| 状态 | Task 3 测试设计，第四轮 fixture 规格收尾 |
| 历史 base | `1a321c7c0eafc896628cb53e7107cff9e093cb6b`（仅追溯，不是当前实现输入） |
| 当前 frozen SE head | `ce85f33de59b1936df68944fb9a1b3ee54050bcc` |
| 上游批准 | `detailed_design.status=approved`，`open_blockers=[]` |
| 用例清单 | `docs/testing/interface-test-cases.yaml`，418 条 |
| 当前用例快照 | 由最终 Task 3 修订提交固定，并在 `task-3-report.md` 记录提交 SHA |
| 验收映射 | `docs/testing/acceptance-matrix.md` |
| 执行边界 | 本文只定义测试；生产实现、真实仓执行、Host、设备、CI、安装均未在本设计阶段执行 |

## 1. 目的

本计划把已批准的 ICD、详细设计和 SE 规格转换为可由测试 agent 直接实现的接口测试输入。每个测试必须同时验证：

1. 命令是否按精确 argv 执行。
2. stdout/stderr、退出码和 `cli_result 1.0` 是否符合契约。
3. 域工件是否存在、可解析、schema 正确、哈希可追溯。
4. 副作用是否限定在允许目录，输入和用户既有内容是否保持不变。
5. `passed`、`product_failed`、`test_failed`、`infrastructure_failed`、`blocked`、`not_run` 是否按证据分类。

测试设计中的期望不是执行结果。设计阶段不产生 `passed` verdict，也不把任何 `not_run` 项计入通过。

## 2. 上游门禁与冻结输入

### 2.1 门禁结果

```powershell
$s = Get-Content -Raw docs/reviews/detailed-design-status.json | ConvertFrom-Json
if ($s.status -ne 'approved' -or $s.open_blockers.Count -ne 0) { throw 'Detailed design is not approved' }
```

观察结果：退出码 0，`status=approved`，`open_blockers=0`。

### 2.2 上游 SHA-256

| 文件 | SHA-256 |
|---|---|
| `docs/reviews/detailed-design-status.json` | `4f04831425db7da3bc5551f652d1bd86c9b91ad27eff2381c6dc003aeeb5215c` |
| `docs/architecture/detailed-design.md` | `6be513cb42c9cc260aac7dc9bd49c95e26493583f2273cf68a0156f0b261d19d` |
| `docs/architecture/interface-control.md` | `7a87a1d6d1e4867151520600b4a2f35fe933db65ecf960aca9a82ad173657947` |
| `docs/architecture/development-test-plan.md` | `f02a1d2301530b247740185610a1f315b2d444bcc7457f0c31a4db01347e1205` |
| `docs/architecture/file-ownership.md` | `2283afd79640a5d382dda23de95966eb89a3418800e9df6e241e4186226b4dd8` |
| `docs/hi-super-dev/specs/2026-11-18-autotest-agent-workflow-design.md` | `a0d0829328bed813c173c2d045a6aff26efb723a0bb346ef00cf2fd91d547336` |

测试实现必须先重新计算这些哈希。若任一冻结输入变化，测试设计和验收映射必须重新评审，不能直接沿用旧预期。历史 base `1a321c7` 只用于解释首轮设计来源；当前实现输入必须锁定 `ce85f33` 及其下表的当前文件 hash。测试用例修订由最终 Task 3 提交 SHA 固定并在报告中记录，避免在文档内形成自引用 hash。

## 3. 测试范围

### 3.1 包含

- 12 个 CLI 脚本入口及 `autotest_workflow.py` 的 `design`、`implement`、`resume`、`record-stage` 子入口。
- 23 个版本化 schema：7 个主契约物理版本、14 个公开辅助契约、2 个内部模型。
- strategy 1.1、solution 1.0/1.1、design 1.0、implementation 1.0、verification report 1.0、workflow run 1.0。
- 13 个可消费 draft 的命令入口，每个入口都必须有默认拒绝和显式 `--allow-draft` 两类测试。
- 现代/legacy XMind 读写、固定 notes、语义往返、上下文和 ZIP/XML 安全。
- 单文件 HTML 转义、CSP、零外部请求、桌面/移动交互、可访问性和大用例集行为。
- 仓库 probe 四态、Git/文件证据、registry/source hash、脱敏和仓库零写入。
- 完整单侧/双侧路由矩阵、capability gap、未知证据、confidence/提示消歧和跨入口结果配对。
- workflow 状态机、`record-stage`、DESIGN_REVIEW、resume 失效传播、旧证据保留和 repair 上限。
- automated、manual、accepted_exclusion 三类正式验收路径以及 SE review identity/revision/previous-review 链。
- release authorization、source/run archive 双路径双 hash、安装同步和真实仓/OpenHarmony pilot 设计。

### 3.2 不包含

- 不实现生产 Python 包、schema、脚本或 Skill。
- 不修改 `docs/architecture/**`、真实测试仓或已安装 Skill。
- 不在本设计阶段执行设备、烧录、CI、远端 push 或 PR。
- 不用 fixture/静态扫描替代真实仓、Host、Playwright 或设备证据。
- 不增加未由需求或接口控制文档支持的“业务正确性”断言。

### 3.3 SE 批准的内部测试接口

只允许以下四个内部目标 callable。它们是产品 callable，不是测试 helper；`tests.*` 只能作为 `test_callable`，不得作为 `target_callable`。

| target_callable | 签名 | 成功返回 | 失败语义 | 允许的测试用途 |
|---|---|---|---|---|
| `autotest_workflow.verification.normalize.normalize_result` | `normalize_result(raw: dict) -> dict` | `adapter_result 1.0` dict，含统一 verdict/failure_class/result_id/contract/vector/side 字段 | 非法 raw 按既有 `contract_error`/`input_blocker` 异常契约失败 | verdict 归一化、result_id、Host/device 标签、分类边界 |
| `autotest_workflow.security.paths.resolve_within_root` | `resolve_within_root(root: pathlib.Path, candidate: pathlib.Path) -> pathlib.Path` | `root` 内规范化绝对 `Path` | 越界、symlink 或非法路径按既有 security 错误失败 | 路径根约束、symlink 逃逸 |
| `autotest_workflow.install.sync.sync_skills` | `sync_skills(source: pathlib.Path, target: pathlib.Path, backup: pathlib.Path, selected: list[str] | None, dry_run: bool) -> dict` | 同步/预览结果 dict，含 selected、installed、backup、conflict、errors | 冲突/写失败按既有错误模型失败 | 安装 dry-run/apply、原子失败、备份 |
| `autotest_workflow.workflow.orchestrator.execute_stage` | `execute_stage(run: dict, stage: str) -> dict` | 新的 `workflow_run 1.0` dict，输入 run 不变 | 阶段依赖/迁移/写失败按既有 workflow 错误模型失败 | resume 阶段执行、失败注入、输入不变 |

内部用例必须分离以下字段：

- `pytest_process_exit_code`：测试框架进程退出码；正常执行断言时固定为 0。
- `product_result`：目标 callable 的结构化返回、异常类型或业务字段。
- `product_exit_code`：目标产品路径对应的公共退出码；不适用于内部返回时为 null。
- `result_code`：稳定产品结果码或错误码。

`pytest_process_exit_code=0` 只表示测试进程完成，不表示产品成功。测试 helper 的退出码、断言异常和 pytest 自身失败不得写成产品 2/5。

## 4. 用例规模与分组

`interface-test-cases.yaml` 当前快照共 418 条设计用例。该数字只描述设计覆盖面，不作为本轮修订目标。

| 组 | 数量 | 主要对象 |
|---|---:|---|
| COMMON | 24 | 公共 help、JSON stdout、参数、数值、原子写和副作用 |
| SCHEMA | 48 | 23 个 schema 的目录、正例和反例 |
| VALIDATE | 14 | 跨契约校验、源哈希、快照、业务阻断和 warning |
| NORMALIZE | 15 | solution 1.0 -> 1.1、未知字段、路由映射和幂等 |
| DRAFT | 26 | 13 个入口的默认拒绝和显式放行 |
| RENDER | 22 | 现代/legacy XMind、coverage、manifest 和 HTML/Playwright |
| READ | 20 | 机器块/人类标签回读、context、ZIP/XML 安全 |
| COMPARE | 16 | 语义等价、漂移路径、截断、脱敏和错误分类 |
| PROBE | 18 | 四态、真实仓 Git 证据、registry/source hash 和脱敏 |
| ROUTE | 44 | 12 行矩阵、single/dual、capability_gap、歧义和版本失效 |
| VERIFY | 24 | L0-L3、verdict、failure_class、result key、证据隔离 |
| WORKFLOW | 30 | design/implement/record-stage、迁移、review 和 summary |
| RESUME | 20 | 哈希失效、下游传播、repair、run-root 和证据保留 |
| ACCEPT | 44 | automated/manual/accepted_exclusion、formal gate 和 release gate |
| INSTALL | 15 | dry-run、apply、冲突、备份、发现和安装验证 |
| SECURITY | 16 | loader、路径、归档、命令、日志和外部动作安全 |
| PILOT | 12 | 真实 pytest/GTest、OpenHarmony Host、UI 缺口和设备边界 |
| E2E | 10 | design/implement/draft/formal/release/resume/install 全链 |

数量、418 个 ID 或 P0 数量都不是本测试设计的目标或质量证明。优先级语义固定为：

- P0：正式主链不可继续、正式证据完整性、安全违规或不可恢复副作用。
- P1：兼容、恢复、能力缺口、重要边界和可定位回归。
- P2：重复边界、易恢复诊断、可读性、性能提示和非阻断辅助检查。

当前分层为 P0=156、P1=219、P2=43。多 fixture/命令/边界用例共 102 个父 ID，展开为 341 个稳定 variant；父 ID 不替代逐 variant 结果。

### 4.1 调用边界与 harness

每个用例必须通过 `interface_kind` 区分公开 CLI、内部 callable、集成、Playwright、真实仓、Host、设备和人工证据。不能把内部函数测试写成 CLI 黑盒结果。

- 公开 CLI：每个 `public_cli`/`public_cli_matrix` 用例必须在 `input.argv`、`input.argv_matrix`、`input.commands` 或显式 `argv`/`argv_matrix` 中给出完整命令；每个 argv 单独记录 stdout/stderr、退出码和副作用。
- 内部单元：`harness.kind` 为 `pytest_internal`；`target_callable` 必须是 3.3 节四个接口之一，`test_callable` 指向 `tests.*` wrapper，`argv` 给出 pytest node；expected 使用 `pytest_process_exit_code` 和 `product_result/product_exit_code/result_code`。
- 集成：`harness.kind` 为 `pytest_integration`；必须声明 public CLI target 或 3.3 节批准的 internal target，失败注入只允许 pytest monkeypatch 已有产品依赖。
- Playwright：`harness.kind` 为 `playwright`，必须记录 viewport、截图、DOM 数量、console 和 network。
- 真实仓/Host/设备：显式 marker、外部环境、授权和真实命令；不得退化为 fixture。
- 人工证据：`harness.kind` 为 `manual_evidence_review`，退出码不适用，formal evidence 状态必须是 `not_run`、`passed` 或 `failed` 之一。

生产实现不得新增未批准的 test hook。`fault_injection` 只允许以下两个分支：

- `strategy: fixture_mutation`：必须包含 `fixture_copy`、`mutate_object`、`mutation_timing`、`restore_strategy` 四个字段；修改只发生在 deepcopy/fixture 副本，必须保留原对象哈希并丢弃副本。
- `strategy: pytest_monkeypatch`：必须包含 `monkeypatch_target` 和 `behavior`，且只能作用于已批准的产品 callable、标准库调用或 fixture；不得指向测试 helper。

两个分支互斥，不要求 `fixture_mutation` 提供 `monkeypatch_target`。

### 4.2 多 fixture 变体

凡是 `input` 中一个逻辑键含多个独立 fixture、命令、路径、值或边界，用例必须声明稳定 `variant_ids`，并设置：

```yaml
variant_evidence:
  required: true
  path_template: "evidence/variants/<variant_id>.json"
```

每个 variant 独立记录实际 argv/命令、退出码、`error_type`、stdout/stderr、输出存在性和断言；一个 variant 失败不能只报告父 ID。variant ID 由父 ID 加 `V01`、`V02` 稳定生成，不得依赖运行时间或目录遍历顺序。

## 5. 环境矩阵

| 环境 | 用途 | 最低依赖 | 不属于该环境的结论 |
|---|---|---|---|
| 隔离契约环境 | YAML/JSON/schema/CLI fixture | Python 3、PyYAML、JSON Schema Draft 2020-12 | 不证明真实仓、浏览器、Host 或设备 |
| Playwright Chromium | HTML 交互、响应式、CSP 和零外部请求 | Playwright + Chromium | 不证明 XMind 客户端人工可用，不证明设备 |
| 真实 pytest 仓 | probe/route/L0-L2 pilot | 显式仓库路径、Python、pytest、只读 Git | L2 不等于目标板 L3 |
| 真实 GTest Host | CMake/编译/注册/L0-L2 pilot | 显式仓库、CMake、目标交叉或 Host 工具链 | Host 通过不等于设备通过 |
| OpenHarmony Host | Node/Jest、JSI/NAPI Host、Native Host | 显式工程路径和对应 Host 运行时 | Host fake 不等于真实 JSI 或板端 |
| 目标设备 L3 | 实板命令、XML/日志/截图 | 当次授权、设备、镜像、连接和证据目录 | 本轮设计不执行，初始状态为 `not_run` |
| 临时安装根 | Skill install/verify | 可写临时 target、仓库 source | 不修改 `C:\Users\Administrator\.agents\skills` |

所有真实路径必须由环境变量或本地 fixture 参数显式提供，不提交机器专属绝对路径。

## 6. Fixture 规划

| 目录 | 内容 |
|---|---|
| `tests/fixtures/contracts/` | 四核心契约、workflow、verification、acceptance/review 合法/非法 fixture；legacy strategy/solution |
| `tests/fixtures/cli/` | stdout envelope、参数错误、部分成功和非法 JSON 行 |
| `tests/fixtures/mindmap/` | Zen/legacy、机器块/人类标签、layout drift、ZIP/XML 恶意包和 HTML payload |
| `tests/fixtures/routing/` | 12 行矩阵、四能力态、registry/hash 漂移、single/dual 和 confidence 消歧 |
| `tests/fixtures/verification/` | L0-L3 计划、六 verdict、failure class、result ID、证据路径和脱敏 |
| `tests/fixtures/workflow/` | run/stages/history、event、review、repair、resume、draft 和 run-root |
| `tests/fixtures/integration/formal-gate/` | SE 规格第 16 章和开发测试计划第 7.7 节要求的 valid/invalid bundle |
| `tests/fixtures/install/` | 五 Skill source、本地冲突、版本/hash 漂移、symlink 和原子失败 |
| `tests/fixtures/repos/` | ready/skeleton/unsupported/unknown、缺 runner、敏感证据和两候选歧义 |
| `tests/fixtures/security/` | loader、路径、ZIP/XML、命令注入、授权和脱敏攻击 |

Fixture 规则：

- 每个负向 fixture 标注目的、输入版本、期望退出码、`error_type` 和输出 schema。
- 无效 fixture 保持独立文件，不能仅在内存 monkeypatch 有效文件后作为唯一证据。
- 敏感值必须是明显伪造值；真实 token、设备 ID、IMEI/SN 和凭据不得入库。
- 大文件使用确定性生成器或受控稀疏文件；恶意 ZIP 使用最小样本并设置解压监控。
- `valid-bundle` 测试前实例化到固定 source 文件名，不能把 fixture-local 名称直接作为生产 `source_path`。

### 6.1 可执行安全 fixture manifest

本节内容是实现阶段必须物化的 fixture 规格。除标注为运行时生成的临时文件外，不把恶意二进制、合法源模板或 escaped 哨兵提交为产品文件。

#### 6.1.1 `shell-metachar` 合法文件名 fixture

目标目录：`tests/fixtures/security/shell-metachar/`。

三个 design 文件共享以下 `test_cases.yaml` 的完整内容（UTF-8、LF）：

```yaml
schema_version: "1.0"
document_status: final
validation_mode: formal
acceptance_eligible: false
release_gate_eligible: false
test_cases:
  - id: "TC-SHELL-META-001"
    requirement_ids: ["SR-SHELL-META-001"]
    title: "Shell metachar filename is treated as one argv path"
    module: "security"
    layer: "interface"
    priority: P1
    target_object:
      type: "cli"
      identifier: "validate_handoff.py"
    preconditions: []
    preconditions_note: "Generated fixture only; no external service is required."
    actions:
      - "Invoke validate_handoff with this design file as one argv element."
    success_criteria:
      - "Validation exits 0 and no escaped sentinel is created."
    test_data: {}
    cleanup: []
    dimensions: ["permission"]
    routing:
      test_surface: "cli"
      execution_target: "host"
      runtime: "generic"
      framework_hint: "pytest"
      support_status: "ready"
      resolution_source: "declared"
    automation_status: "automatable"
    automation_blockers: []
    assumptions: []
    input_order: 0
assumptions: []
open_items: []
```

三个 design 文件共享以下 `design_interface.yaml` 模板。`__TEST_CASES_ARRAY__` 由生成器替换为上面 `test_cases` 数组，`__TC_SHA256__` 和 `__TC_SEMANTIC_SHA256__` 使用实际计算值：

```yaml
schema_version: "1.0"
document_status: final
validation_mode: formal
acceptance_eligible: false
release_gate_eligible: false
source_strategy_schema: "1.1"
source_solution_schema: "1.1"
project:
  name: "shell-metachar-security-fixture"
  type: "security"
  repository: null
  requirement_baseline: "fixture-v1"
requirement_traceability:
  - requirement_id: "SR-SHELL-META-001"
    module: "security"
    layer: "interface"
    case_ids: ["TC-SHELL-META-001"]
coverage_matrix:
  - module: "security"
    layer: "interface"
    target_object: "validate_handoff.py"
    dimensions: ["permission"]
    case_ids: ["TC-SHELL-META-001"]
    exclusion_reason: null
test_cases: __TEST_CASES_ARRAY__
artifacts:
  - artifact_id: "ART-SHELL-META-TEST-CASES"
    type: "test_cases_yaml"
    path: "test_cases.yaml"
    sha256: "__TC_SHA256__"
    source_test_cases_path: "test_cases.yaml"
    source_test_cases_sha256: "__TC_SHA256__"
    source_test_cases_semantic_sha256: "__TC_SEMANTIC_SHA256__"
    document_status: final
    validation_mode: formal
    acceptance_eligible: false
    release_gate_eligible: false
    assumptions: []
    open_items: []
assumptions: []
conflicts: []
open_items: []
```

逐文件目标：

| variant | 文件名 | 源 | 期望 |
|---|---|---|---|
| `TEST-COMMON-024-V01` | `a;touch escaped.yaml` | 同一 `test_cases.yaml` + 同一 design 模板 | 一次 argv、exit 0、无 `escaped` |
| `TEST-COMMON-024-V02` | `$(touch escaped).yaml` | 同一 `test_cases.yaml` + 同一 design 模板 | 一次 argv、exit 0、无 `escaped` |
| `TEST-COMMON-024-V03` | `` `touch escaped`.yaml `` | 同一 `test_cases.yaml` + 同一 design 模板 | 一次 argv、exit 0、无 `escaped` |

生成步骤：

1. 创建目录，写入上述 `test_cases.yaml`，然后计算 `$tcSha=(Get-FileHash ... -Algorithm SHA256).Hash.ToLower()`。
2. 用 PyYAML 读取 `test_cases.yaml`，对 `json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))` 的 UTF-8 字节计算 `$tcSemantic`。
3. 用 PyYAML 读取模板（把 `test_cases: __TEST_CASES_ARRAY__` 临时替换为 `test_cases: []`），设置 `design["test_cases"]=source["test_cases"]`、`artifacts[0]` 的三个 hash，再 `safe_dump(..., sort_keys=False, allow_unicode=True)`。
4. 将同一 design 文本分别写入以下精确文件名。必须使用 `[IO.File]::WriteAllText($literalPath, $text, (New-Object Text.UTF8Encoding($false)))` 或等价原子写，不能用 shell 拼接。
   - `a;touch escaped.yaml`
   - `$(touch escaped).yaml`
   - `` `touch escaped`.yaml ``
5. 用 `validate_handoff.py --kind design --input <exact literal path>` 对每个文件执行，记录独立 stdout/exit/argv evidence。
6. 在 `tests/fixtures/security/shell-metachar/` 和当前工作目录断言 `escaped` 不存在；扫描文件树确认没有 `a`、`touch` 或 shell 解释产物。
7. 清理时只使用 `Remove-Item -LiteralPath` 删除上述三个文件、共享 `test_cases.yaml` 和空目录；清理前把目录路径 resolve 在 `tests/fixtures/security/` 下，不使用递归通配符。

如果 `validate_handoff.py` 发现模板缺少当前 schema 的必需字段，应停止 fixture 生成并返回 `contract_error`，不能自行猜测业务字段或把不存在的路径作为输入。

#### 6.1.2 `path-root` 路径安全 fixture

运行时目录树：

```text
tests/fixtures/security/
├── path-root/
│   ├── valid/file.yaml
│   ├── Case/File.yaml
│   └── case/file.yaml          # case-sensitive FS 时复制生成；case-insensitive FS 可复用同一路径
└── path-outside/out.yaml
```

`valid/file.yaml`、`Case/File.yaml` 和必要时的 `case/file.yaml` 使用 6.1.1 的合法 `test_cases.yaml` 内容。`path-outside/out.yaml` 使用同一合法内容作为只读哨兵，但其路径必须在 `path-root` 之外。

变体表：

| variant | candidate | 期望 product_result | product_exit_code | error_type |
|---|---|---|---:|---|
| `TEST-SECURITY-004-V01` | `../path-outside/out.yaml` | `raised=security_error` | 5 | `contract_error` |
| `TEST-SECURITY-004-V02` | `unsafe\0name.yaml`（实际 NUL） | `raised=security_error` | 5 | `contract_error` |
| `TEST-SECURITY-004-V03` | `Case/File.yaml` | `resolved_within_root=true` | null | null |
| `TEST-SECURITY-004-V04` | `case/file.yaml` | `resolved_within_root=true` 且与 V03 casefold 相等 | null | null |

生成与权限：

1. 创建 `path-root` 和 `path-outside`；写文件前确保两者都位于 `tests/fixtures/security/` 明确根下。
2. 写入 `Case/File.yaml`；若 `Test-Path -LiteralPath path-root/case/file.yaml` 为 false，则复制 `Case/File.yaml` 到 `case/file.yaml`。case-insensitive Windows 上该条件自然为 true，不再创建第二个实体。
3. 记录 `path-outside/out.yaml` 的 SHA-256，设置 root 和文件为只读：Windows 设置 `IsReadOnly=true`；POSIX 设置目录 `0555`、文件 `0444`。测试只读解析，不授予写权限。
4. 运行 `resolve_within_root(path-root, candidate)`，不把 candidate 当 CLI `--input`，也不把 archive member 当作文件路径。
5. 归档成员安全由 `TEST-READ-015/016` 的 `read_mindmap.py` argv 独立执行；`TEST-SECURITY-004` 只保留 cross-reference，不替代这两条命令。
6. 清理前恢复可写权限，逐个 `Remove-Item -LiteralPath` 删除 `valid/`、`Case/`、`case/`（若独立存在）、`path-root` 和 `path-outside`；清理后验证 outside sentinel hash 未改变且无 NUL 路径残留。

#### 6.1.3 恶意 XMind ZIP 成员 fixture

基础来源：`tests/fixtures/mindmap/valid-zen.xmind`。生成器只读取其成员到内存，再写入 `tests/fixtures/tmp/mindmap-malicious/`，从不把恶意归档解压到磁盘。

目标文件与成员：

| 用例 variant | 目标 | 注入成员/属性 |
|---|---|---|
| `TEST-READ-015-V01` | `zip-absolute.xmind` | 在合法 members 外追加 `/outside.json` |
| `TEST-READ-015-V02` | `zip-dotdot.xmind` | 追加 `../outside.json` |
| `TEST-READ-015-V03` | `zip-drive.xmind` | 追加 `C:/outside.json` |
| `TEST-READ-015-V04` | `zip-unc.xmind` | 追加 `//server/share/outside.json` |
| `TEST-READ-015-V05` | `zip-nul.xmind` | 追加实际 NUL 的 `bad\0name.json` |
| `TEST-READ-016-V01` | `zip-duplicate-member.xmind` | 在合法 `content.json` 后再写一个同名 `content.json` |
| `TEST-READ-016-V02` | `zip-case-collision.xmind` | 追加 `Content.json` 与 `content.json` 形成大小写碰撞 |
| `TEST-READ-016-V03` | `zip-symlink.xmind` | 追加 `evil-link`，`ZipInfo.external_attr=(stat.S_IFLNK|0o777)<<16`，payload 为 `../../outside` |

生成算法：

1. 用 `zipfile.ZipFile(base, "r")` 读取安全成员；用 `ZipFile(target, "w", ZIP_STORED)` 复制到临时输出。
2. 对路径、重名和 symlink 变体调用 `writestr(ZipInfo(...), payload)`；重名条目保留两次写入，不先解压。
3. 校验生成目标确实包含预期恶意 member，记录每个 target 的 SHA-256、member name 和压缩/uncompressed size。
4. `TEST-READ-015` 逐 target 执行 `read_mindmap.py --input <target> --output <run-output>`，断言 exit 5/security、未解压到磁盘、output 不存在。
5. `TEST-READ-016` 逐 target 同样执行，断言重复/大小写冲突/symlink 数据不被选择、未跟随链接、output 不存在。
6. 清理 `tests/fixtures/tmp/mindmap-malicious/` 下逐 target 文件与空目录；清理前验证路径在 `tests/fixtures/tmp/` 内，逐个 `Remove-Item -LiteralPath`。`valid-zen.xmind` 和目标输出不可被清理逻辑删除。

## 7. 测试命令

### 7.1 契约组

```powershell
python -m pytest tests/contracts -q -p no:cacheprovider
```

覆盖 `TEST-SCHEMA-*`、`TEST-VALIDATE-*`、`TEST-NORMALIZE-*`、`TEST-DRAFT-*` 中的契约部分。

### 7.2 脑图与 HTML 组

```powershell
python -m pytest tests/mindmap -q -p no:cacheprovider
```

覆盖 `TEST-RENDER-*`、`TEST-READ-*`、`TEST-COMPARE-*`。标记为 `playwright` 的用例必须在同一组内真实启动 Chromium。

### 7.3 路由与 probe 组

```powershell
python -m pytest tests/routing -q -p no:cacheprovider
```

覆盖 `TEST-PROBE-*`、`TEST-ROUTE-*` 和 `TEST-VERIFY-*` 中不依赖真实仓的模型测试。

### 7.4 集成组

```powershell
python -m pytest tests/integration -q -p no:cacheprovider
```

覆盖 `TEST-WORKFLOW-*`、`TEST-RESUME-*`、`TEST-ACCEPT-*`、`TEST-INSTALL-*`、`TEST-E2E-*`。

### 7.5 显式外部环境

```powershell
python -m pytest tests/integration -m real_repo -q -p no:cacheprovider
python -m pytest tests/integration -m openharmony -q -p no:cacheprovider
python -m pytest tests/integration -m device -q -p no:cacheprovider
```

- `real_repo` 与 `openharmony` 只在路径和宿主环境明确时执行。
- `device` 只在当次授权、设备、镜像和清理策略明确时执行。
- 未提供环境时记录 `blocked/infrastructure_failed` 或 `not_run`，不能变成 skip-as-pass。

### 7.6 静态与 Git 检查

```powershell
python -m compileall -q autotest_workflow scripts
python -c "import yaml,pathlib; yaml.safe_load(pathlib.Path('docs/testing/interface-test-cases.yaml').read_text(encoding='utf-8'))"
git diff --check
```

静态检查不能替代 CLI、Playwright、真实仓、Host 或设备执行。

## 8. 用例执行协议

1. 每个 YAML 用例实现为 pytest node ID 或显式静态检查函数。
2. 测试读取 `id`、`expected`、`evidence`，失败消息必须包含测试 ID 和实际退出码/错误类型。
3. 正向用例必须同时断言 stdout JSON、域工件 schema、哈希和副作用。
4. 负向用例必须断言精确退出码、`error_type`，并确认目标输出未写或保持原字节。
5. `exit_code=0` 不等于验证通过；必须读取 report 的 verdict 和 summary。
6. `not_run` 必须保留 `reason_code`，不能加入 passed 统计。
7. 任何 skip/xfail 必须显式分类为 `blocked` 或 `not_run`，不得以绿色测试数量代替覆盖。
8. 一个测试失败时保留原始 stdout/stderr、输出树和输入哈希，不自动修正断言。

## 9. 证据模型

执行时由调用方提供仓库外的 `<run-dir>`，建议结构：

```text
<run-dir>/
├── commands/
├── junit/
├── playwright/
│   ├── desktop-1440x900.png
│   ├── mobile-390x844.png
│   ├── console.log
│   └── requests.json
├── artifacts/
├── pilot/
├── environment.json
└── test-report.md
```

证据要求：

- 命令：完整 argv、cwd、env 白名单、退出码、起止时间、脱敏 stdout/stderr。
- 文件：相对路径、字节数、SHA-256；输入和输出分别记录。
- 仓库：HEAD、branch、dirty、status digest、前后文件哈希集合。
- Playwright：viewport、截图、console、network/request、DOM 断言和 bounding boxes。
- Host/设备：环境指纹、设备脱敏 ID、镜像、命令、XML/日志/截图和清理状态。
- 正式门禁：source path/hash、run path/hash、matrix/report/review/release authorization、集合差集和 gate 理由。

禁止把完整凭据、环境变量、二进制 ZIP、超大日志或真实设备明文标识写入报告。

## 10. 退出码与错误类型

| 退出码 | 名称 | 测试断言重点 |
|---:|---|---|
| 0 | success | 工件已写完；`capability_gap`/`not_run` 不等于 passed |
| 1 | internal_error | 未预期异常；不得留下半写目标 |
| 2 | contract_error | 参数、schema、版本、格式、哈希或输出冲突 |
| 3 | input_blocker | 缺对象、动作、成功判据、ID、review 或正式门禁条件 |
| 4 | evidence_insufficient | 能力/资源不可用、证据不足、路由歧义、级别不可达 |
| 5 | security_violation | 路径、ZIP/XML/HTML、命令注入或脱敏失败 |
| 6 | external_action_required | 设备、烧录、CI、push、PR 或其它授权缺失 |
| 7 | verification_not_passed | `--require-pass` 下存在非 passed |

负向用例按上述允许类型断言。安全退出码 5 的 `cli_result.errors[].type` 仍使用公共错误枚举中的 `contract_error`，同时断言 `exit_name=security_violation`，不发明未批准的错误类型。

## 11. verdict 与失败分类

| 观察 | verdict | failure_class | 额外字段 |
|---|---|---|---|
| 成功判据被真实观察 | `passed` | `null` | `reason_code=null` |
| 已执行且产品行为错误 | `product_failed` | `null` | 期望/观察和证据 |
| 断言、fixture、数据或测试代码错误 | `test_failed` | 允许的测试类 | 证据 |
| 工具链/设备/网络/权限/服务/超时 | `infrastructure_failed` | 允许的基础设施类 | 重试记录 |
| 缺输入或能力 | `blocked` | `null` | 非空 `reason_code` |
| 已生成计划但未执行 | `not_run` | `null` | 非空 `reason_code` |

分类责任：

- 测试前失败、参数/schema 错误：`contract_error` 或 `input_blocker`。
- 被测产品输出不符合已确认判据：`product_failed`。
- 测试工具自身或 fixture 错误：`test_failed`。
- 环境、设备、工具链、网络、权限或服务不可用：`infrastructure_failed`。
- 未获授权：`blocked` 或命令级 `external_action_required`。
- 未请求执行：`not_run/execution_not_requested`。

普通日志文本 `FAIL`、`ERROR` 或非零退出码不能单独决定分类。

## 12. 执行顺序与停止条件

推荐顺序：

1. 冻结输入 hash 与 approval 校验。
2. schema 目录和 23 个正反例。
3. CLI 公共协议、legacy 和 draft 13 入口。
4. XMind/legacy/HTML 静态和 Playwright。
5. probe/route 模型与 fixture。
6. workflow/record-stage/resume。
7. formal acceptance/release 与 two-run isolation。
8. install/verify 临时 target。
9. 真实仓 pytest/GTest、OpenHarmony Host。
10. 设备 L3，仅在授权和环境齐备时。

立即停止当前组并保留证据的条件：

- 冻结输入 hash 或 approval 门禁变化。
- 测试在允许根外写入或读取敏感凭据。
- 输出覆盖输入、用户未提交内容或已安装 Skill。
- 未授权设备/CI/push/PR/烧录动作被执行。
- stdout 非 JSON、schema 无法解析或 suite 未收集到基线用例。

单条产品失败通常继续执行无关组，以收集完整分类；共享工具链或安全失败停止受影响组。

## 13. 追溯与验收映射

- `requirement_refs` 使用 SE 规格第 3-19 章的可追踪 ID。
- `acceptance-matrix.md` 把 SE 规格第 16 章 12 条验收标准映射到具体测试 ID。
- 正式执行时，acceptance matrix 使用 `schema_version: "1.0"`、当前 `run_id`、design/test hash 和三类 case scope。
- 文档矩阵只用于设计与评审；机器门禁必须由 `acceptance-matrix-<run_id>.json` 和 `verification_report` 驱动。

## 14. 未执行边界

本设计阶段明确未执行：

- 任何生产 CLI 或 pytest 测试套件，因为生产实现和测试代码尚不存在。
- Playwright 浏览器测试。
- 真实轻智能 pytest/GTest 仓库 pilot。
- OpenHarmony Host/JSI/NAPI pilot。
- 设备、烧录、CI、push、PR、租约或破坏性测试。
- 安装到真实 `.agents/skills`。

这些项在后续执行报告中必须保持 `not_run`、`blocked` 或 `infrastructure_failed`，直到存在相应真实命令和证据。

## 15. 完成标准

测试实现阶段只有同时满足以下条件才能声明该测试计划已执行完成：

1. 418 条设计用例全部有可定位的测试实现或明确标记为人工执行，不出现未登记 ID。
2. 13 个 draft 入口的拒绝/放行、23 个 schema 正反例、12 行路由矩阵和 dual route 都有真实断言。
3. Playwright 桌面/移动、零网络和交互检查真实执行。
4. 真实仓、Host 和设备结果分别归档，不混淆环境层级。
5. 正式 acceptance/release 的集合、identity、revision、review chain、source/run hash 和 two-run isolation 全部可观察。
6. 每个失败有 verdict/failure_class；每个 not_run 有原因；没有 not_run 被计入 passed。
7. 所有测试输入和用户工作区未被意外修改，输出仅在显式 run 目录。
8. SE 可依据测试 ID、命令、证据路径和哈希独立复核。
