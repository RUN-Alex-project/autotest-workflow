# H.264 Baseline 试点设计

链路为 **`SR008_AR003 → TC_GUI_043 → sample_tinyh264_dec`**。需求版本为 `SPC003B010 / 5.30 Beta`，目标仓固定提交为 `39d3555490698cf3c43e8dc67d54e31743d6036a`。交付物保持 draft，设备结果为 `NOT_RUN`。[需求基线](../2026-11-20-s01-pytest-baseline.md)

| 阶段 | 交付物 | 验证 |
|---|---|---|
| S02 策略 | [策略](strategy.md) · [strategy_interface 1.1](strategy_interface.yaml) | 契约校验通过 |
| S03 方案 | [实施方案](solution.md) · [solution_interface 1.1](solution_interface.yaml) | 契约校验通过，已绑定上游策略哈希 |
| S04–S05 用例 | [覆盖矩阵与详细用例](coverage-and-case.md) · [test_cases.yaml](test_cases.yaml) | 固定用例与目标仓源码走读，保持相同 ID、需求、路由与验收条件 |
| S06 设计投影 | [design_interface 1.0](design_interface.yaml) · [Zen](projections/zen/test_cases.xmind) · [Legacy](projections/legacy/test_cases-legacy.xmind) · [HTML](projections/html/test_cases.html) | 设计契约、XMind 回读和语义一致性通过。C06 完整脑图 30 项及真实试点桌面/移动浏览器验收通过，HTML 已用修复模板重新生成 |
| C07 仓库探测 | [真实仓验收](../../2026-11-20-c07-repository-probe-verification.md) | pytest 静态 ready，正确发现固定 H.264 节点；52 项文件证据哈希复核，目标工作文件和 Git 状态未改 |
| C08 单入口路由 | [route_decision.json](route_decision.json) · [最终验收](../../2026-11-20-c08-routing-verification.md) | 71 项生产测试及公共 draft、registry、安全边界通过；真实路由锁定 pytest，目标仓未改 |
| C09 pytest 适配 | [最终验收](../../2026-11-20-c09-pytest-adapter-verification.md) | 324 项契约测试、C08 71 项和 L1 通过；隔离环境真实收集唯一节点，L3 为 `NOT_RUN` |

正式运行条件见实施方案。验收用例包含固定码流、样例退出值和本次非空 YUV 三个可查证项，输入及设备状态保存到运行证据。C07 已核对静态 runner，实际工具依赖、收集和设备前置仍分别等待后续等级取证。

11 月 20 日追加了[真实仓库证据与执行交接](repository-evidence.md)，核对 pytest 配置、用例节点、fixture、工具包来源和 L0–L3 的取证条件。设计冻结 YAML 保持原版本，后续 C07 的 probe 和 C08 的路由结果作为独立下游产物登记。

C07 最终 probe 位于 `.hi-super-dev/sdd/evidence/2026-11-20/c07/pilot-final/real-pytest-probe.json`，SE 记录在相邻 `real-pytest-se-verification.json`。C08 接续消费此快照；C09 按[实施设计](../../../architecture/2026-11-20-c09-pytest-adapter-design.md)复用现有唯一节点，先在受控副本交付可审查改动。

生成记录绑定设计、用例源与三个投影的 SHA-256。[投影证据](../../../../.hi-super-dev/sdd/evidence/2026-11-20/h264-pilot/projections.json) · [脑图验收记录](../../2026-11-20-c03-c06-mindmap-verification.md)
