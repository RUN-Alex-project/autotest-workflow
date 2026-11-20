# C09 pytest 适配器与首条用例实施设计

本文件是下一阶段的开发交接，**不表示 C09 已实现或验收**。它消费 C07 的真实仓库证据与 C08 的单入口路由，沿用详细设计第 8.3 节六方法接口。首条试点仍为 `SR008_AR003 → TC_GUI_043`，其余框架在各自阶段实施。

## 输入与输出

必须同时具备同一源的 `design_interface 1.0`、`repository_probe 1.0` 和 `route_decision 1.0`，并重新检查源哈希、registry/adapter 版本、仓库版本及样本文件。单条用例必须为 `automatable`，决策为 `routed`、adapter 为 `pytest`、route 为 ready，才能进入实现。manual、blocked、歧义及 capability_gap 必须保留原因，不能生成一个跳过断言的“通过用例”。

生产写集首先限定为 `autotest_workflow/adapters/pytest_adapter.py`，复用 `adapters/base.py` 的 Protocol、C07 的静态探测与 C08 的固定规则。它提供项目规则、实施约束及验证计划，供 Agent 的 `autotest-case` 实施步骤消费。此阶段不另造一个未经接口控制文档定义的生成 CLI。

实施产物形成于工作流输出目录或受控副本，至少包含：

| 产物 | 必需内容 |
|---|---|
| 用例实施记录 | case ID、需求、源 design/test_cases/route/probe 的 SHA-256、目标仓 revision |
| 代码或补丁 | 目标相对路径、修改前哈希、最终字节哈希、所用 fixture/marker/config 来源 |
| 注册信息 | 唯一 pytest node ID、目标框架与配置，不把 AST 发现当作实际收集 |
| 验证计划 | 每个等级的 argv/cwd/env、前置、超时、产物和缺项处理 |
| `implementation_interface 1.0` | 使用既有 schema，引用实际产物；尚未执行的命令不填 passed |

代码产物的文件哈希和补丁前置哈希分别记录。目标代码已变化时停止应用补丁并重探测，不盲目覆盖。

## 六方法职责

| 方法 | 本阶段行为 |
|---|---|
| `match` | 消费原 design case 与仓库快照，复用 CLI/scenario 的确定性规则，记录置信度和证据 |
| `probe` | 复用 C07 pytest 证据分析，维持只读和限额，不 import conftest、不安装包 |
| `required_inputs` | 指出缺失配置、fixture、runner、批准的 Python 环境和运行等级所需输入 |
| `implementation_rules` | 限定允许目录/后缀、真实黄金样本模式、fixture/配置来源和禁止动作 |
| `verification_plan` | 只产生分级计划，按实际 route/capability 填 argv/cwd，执行由 C17 负责 |
| `normalize_result` | 对实际 raw 证据分类；没有 raw 执行记录为 not_run，保留原因，不能从退出码独断产品失败 |

所有命令使用 argv 数组。输出日志、JUnit 和附件必须落在当次 run 内。不得复制凭据、拼接 shell、修改无关文件或隐式连接设备。

## TC_GUI_043 的实施选择

真实仓已有唯一节点：

```text
cases_pytest/test_h264_decode.py::TestH264DecodeSample1::test_01_baseline_decode_ok
```

因此先复用并定向增强现有节点，在受控副本交付可审查补丁，不生成同 ID 的第二份测试。fixture 沿用 `serial_command`、`serial_read_until`、`nfs_mount`、`clean_buffer` 与 `h264_config`，marker 沿用 `serial_test`，运行参数仍来自批准的 serial config。

当前源码 `_setup` 的命令用分号连接，末尾 `SETUP_EXIT:0` 不能证明旧输出清理成功；`test -s` 也可能接受上次留下的 YUV。补丁必须落实三个独立观察点：

1. 准备阶段清除旧 `out_043.yuv` 后，单独检查目标文件不存在。检查失败即终止本次解码，保留 setup 证据。
2. 固定 Baseline H.264 输入、样例二进制与配置路径，在本次执行证据中记录输入和二进制哈希。按已批准超时观察真正的解码退出值。
3. 解码成功后检查本次输出非空，记录输出路径、大小和本次运行的关联信息。检查结果与起跑前不存在的证据一起判断，不能只看一个历史文件。

不在本次需求内增加逐帧图像质量、性能或长稳通过条件。teardown 失败必须保留，资源恢复确认后再释放设备与串口。

## 验证与门禁

| 等级 | 必须观察 | 未满足时 |
|---|---|---|
| L0 | 源哈希一致、唯一 ID 与 node、路由 ready、规则和产物 schema | blocked，列出具体路径或字段 |
| L1 | 在隔离输出目录对最终代码执行语法检查，报告对应字节哈希 | 保留语法失败；不进入更高等级 |
| L2 | 批准环境中真实 `pytest --collect-only` 收集到该唯一 node | 缺工具包或导入失败为环境阻塞，不伪造 fixture |
| L3 | 固定设备/Build ID/NFS/串口资源后真实执行并保存完整证据 | 未实际执行为 not_run，不用 L2 替代 |

真实框架 `fw_pytest/hooks.py` 在 configure 阶段也创建日志与报告，收集阶段同样需要约束输出：设置 `PYTHONDONTWRITEBYTECODE=1`、`FW_PYTEST_REPORT_DIR=<run-output>/reports`、`--log-dir <run-output>/logs`，关闭 cacheprovider，并在受控副本执行。仅加 `--collect-only` 不能保证原仓只读。

本阶段结束时至少提供一个通过的 L1 结果和可复现的 L2 收集结果或明确的环境 blocker。产品 L3 留到 C25 的正式试点批次。与需求、源码、route/probe 或配置不相符的结果不得打开 acceptance/release eligibility；draft 始终保持两个标志为 false。

## 开发与独立测试分工

开发先按本设计细化规则表，SE 评审后实现。独立测试覆盖相同 ID 的去重、已有节点复用、fixture 真实来源、缺口不能生成、源哈希失效、清理失败禁止执行、旧文件不能冒充本次输出、收集入口和 raw 结果分类。测试不修改生产代码、不放宽断言；SE 最后对固定 revision、最终代码哈希、独立结果和执行边界做验收。

当前真实仓证据和精确计划见[试点仓库交接](../testing/pilots/h264-baseline/repository-evidence.md)。实施和运行均使用该交接中确认的目标及资源，不从旧会话绝对路径推定当前环境已经就绪。
