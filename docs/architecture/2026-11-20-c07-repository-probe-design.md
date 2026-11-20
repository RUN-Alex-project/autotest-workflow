# C07 仓库探测实现与验收设计

本轮依据接口控制文档第 8 节、详细设计的仓库探测章节和现有 routing 测试实施。基线为 `f4a824cb766fcf2d020ef7c6058bc73cae12a0c5`。目标是产生可交给 C08 的真实只读仓库快照，不运行目标仓的 Python、构建命令或设备操作。

## 数据流与文件职责

`probe_repository.py` 解析参数，读取可选设计并确定适配器交集，调用有界文件采集和静态识别，验证 `repository_probe 1.0` 后原子写出 JSON。标准输出沿用 `cli.common` 的 `cli_result 1.0`。

| 文件 | 职责 |
|---|---|
| `scripts/probe_repository.py` | 从仓库外自举到公开 CLI，沿用其他 scripts 的写法 |
| `autotest_workflow/cli/probe_repository.py` | 参数与输出路径预检、设计校验、上下文和源哈希绑定、结果封装 |
| `autotest_workflow/probe/repository.py` | Git 元数据、只读有界遍历、适配器证据识别、四态聚合 |
| `autotest_workflow/probe/evidence.py` | 单次读取的文件字节哈希、相对路径、脱敏摘录、稳定 evidence ID |
| `autotest_workflow/adapters/registry.py` | 内置 ID 与版本的唯一表。本轮仅提供真实元数据，C08 接入适配器行为 |

采集快照包含 repo root、Git HEAD/branch/dirty/status digest、文件证据和限制状态。每条能力的实现、样本、运行入口及缺口均关联 evidence ID。后续路由消费同一 registry 和 source hash。

## 公开接口

```text
python scripts/probe_repository.py --repository PATH --output FILE
  [--design FILE] [--allow-draft] [--adapter ID ...]
  [--max-files 5000] [--max-file-bytes 2097152]
  [--timeout-seconds 60] [--force]
```

数值严格接受十进制整数，范围分别为 `[1,50000]`、`[1024,16777216]`、`[1,300]`。重复单值参数、未知 adapter、冲突输出路径和不存在的输出父目录在业务读取前退出 2。重复 adapter 去重。输出不得位于被探测仓内部，也不得覆盖 design、用例源或符号链接。

内置 ID 固定为 `pytest`、`gtest`、`uitest`、`hypium_ui`、`node_js`、`js_binding_host`、`jsunit_lite`、`cpptestlite`、`arkts`、`cross_contract`，版本均为 `1.0`。无 design/adapter 限定时探测全部。design 涉及的 adapter 与显式 adapter 取交集，空交集退出 3。`framework_hint` 仅用于确定相关域，不能成为 ready 证据。

有 design 时复用契约校验和冻结用例的源哈希校验，全部 document context 原样传递。draft 必须显式 `--allow-draft`，两项 eligibility 均保持 false。无 design 时源路径和哈希为 null，使用 final/formal 和关闭的 eligibility。此类 probe 只能用于盘点，不能直接参与 C08 的设计路由。

## 文件与 Git 采集

只允许静态文本类配置、源码、测试、构建描述和相关 README。排除 `.git`、虚拟环境、依赖树、缓存、构建输出，以及凭据、私钥、`.env` 与无关文件。相关 `config.yaml` 可作为配置证据，但摘录必须使用已有脱敏工具。二进制不作为代码证据。遍历和读取均受全局 deadline、文件数和单文件字节上限控制，目录排序固定，不跟随 symlink/junction 进入仓外。

Git 使用 `subprocess` 的 argv 和 `shell=False`，设置只读锁策略及 deadline。只执行 `rev-parse`、`branch --show-current`、`status --porcelain=v1 -z`、`config --get remote.origin.url`。远端 URL 去除用户信息和敏感查询值后记录。Git 结果不可得时保留明确缺口，不得伪造 revision。探测前后核对 HEAD 和 status，运行中变化使结论降为 unknown。

截断、超限、不可读等可留证的采集不完整情形输出 unknown 和缺口，CLI 退出 0。根不存在或无法形成快照退出 4。路径逃逸和非法输出链接退出 5。只写显式 output，禁止在目标仓生成日志、缓存或配置。

## 静态能力判定

| 状态 | 必需事实 |
|---|---|
| ready | 可定位的实现、1 至 2 个可读测试样本、由配置与样本支持的 argv/cwd；运行时要求单独记录 |
| skeleton | 相关 README、目录或模板存在，但上述证据不齐全，必须列出 missing |
| unsupported | 有相关能力的明确不支持声明，并能定位声明证据 |
| unknown | 无相关证据、采集不完整、读取失败或证据冲突，必须列出 missing/conflicting/error |

pytest 通过 AST 读取测试函数、fixture 和标记，结合实际 `pytest.ini`、`pyproject.toml` 或 `setup.cfg` 确定入口，不能 import conftest。fixture 中生成的测试仓与真实 `cases_pytest` 布局都应识别。其余框架分别依赖实际源码、框架导入/宏、构建/runner 配置与样本，文件名或 README 单独不能给 ready。硬件地址或 SDK 声明只记为静态设备配置，不代表设备已在线，也不能提升为 L3。

## Schema 偏差处理

当前 `repository-probe-1.0.schema.json` 的 `implementation_evidence` 和 `execution_entries` 无条件 `minItems:1` 与第 8.4 节的 skeleton/unsupported/unknown 定义矛盾。SE 批准将 ready 的三类证据约束放入条件 schema：ready 必须有实现、黄金样本与执行入口，其他状态允许这些数组为空，仍要求完整字段和合法四态。先以独立 schema 回归复现，再调整。此变更不降低 ready 要求，也不改变主契约版本。

## 验收与交付

1. 运行现有 `test_repository_probe.py` 的纯 probe 用例，四态、Git 元数据、dirty、source hash、registry 和失败无输出均验证。带 route 的 4 项与全 Task 6 manifest 留到 C08，不改旧断言。
2. 验证公开 CLI 的 help、数值边界、draft 和重复参数协议。已有冻结采集 fixture 必须保持原字节。
3. 独立测试覆盖只有 README、缺样本或入口、读取限额、输出落入目标仓、未知 adapter、symlink、凭据脱敏、源码不执行及文件证据哈希。
4. 对固定真实仓 `39d3555490698cf3c43e8dc67d54e31743d6036a` 和 `TC_GUI_043` 执行只读 probe，结果写在工作流证据目录。独立核对源 design/YAML hash、HEAD/status、样本与 runner。
5. SE 评审生产改动和独立测试结果，记录 C07 结论。静态 ready 仅表示生成和路由所需仓库证据齐全，后续 L1/L2/L3 仍分别取证。

浏览器运行验收 C06 保留上次隔离告警和 NOT_RUN 状态。本轮 C05、C07 与真实仓盘点可独立完成。
