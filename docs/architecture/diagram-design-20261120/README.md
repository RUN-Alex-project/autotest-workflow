# Codex 自动化测试工作流架构图与流程图

## 部署与组件架构

2026-12-04 按 `autotest-workflow 0.3.0` 发布版重新绘制，对应提交 `3afa121`。本图是部署与组件视图，描述固定版本的发布来源、Codex 宿主、插件内部组成、项目工作区、目标仓及已验证的交付边界。

- `workflow-architecture.html`：自包含主源文件，内嵌 SVG 与样式，离线可用。
- `workflow-architecture.svg`：保留文本和矢量结构的 SVG 图。
- `workflow-architecture.png`：5760 × 4080 高清预览，A3 横版比例。

画面分为调用与发布来源、Codex 宿主与插件运行时、项目工作区与目标仓三个域。当前插件只暴露一个 `autotest-workflow` Skill，由它提供 `design` 和 `implement` 两个独立动作。`test_cases.yaml` 是可编辑主档，`test_cases.xmind` 是 Zen 派生文件，交接时需要进行回读和语义对齐。

底部单独记录试点证据和未执行边界。H.264 试点的 L2 仅完成唯一节点收集，JUnit `tests=0`；`unified-ci` 主机试点实际执行 `1 passed`。板端、真实 CI 和 L3 保持 `NOT_RUN`，不能由静态检查或收集结果替代。

## 执行流程与验收决策

流程图使用同一 `0.3.0` 发布基线，展示两个独立动作及其交接关系。

- `workflow-flow.html`：自包含主源文件，内嵌 SVG 与样式，离线可用。
- `workflow-flow.svg`：保留文本和矢量结构的 SVG 图。
- `workflow-flow.png`：5760 × 4080 高清预览，A3 横版比例。

`design` 从需求原文和项目上下文开始，依次完成原子条款拆解、策略与实施方案、详细用例和 YAML/Zen 交接校验。`implement` 接收已核准的 YAML/Zen，在编辑前区分缺项、已有实现满足和允许最小改动，再输出计划、补丁、日志和报告供独立验收。

底部将 L0 原文及交接、L1 语法或导入、L2 pytest 收集、主机实际执行和 L3 板端业务分开记录。`PASS` 只声明已有证据的用例与层级，`HOLD` 保留首个阻断和原始现场，`NOT_RUN` 标明未执行层级。

发布前核对两种图的源文件与仓内文件 SHA-256、SVG XML 结构、PNG 尺寸和 README 相对链接。仓库根目录分别提供架构图和流程图入口。
