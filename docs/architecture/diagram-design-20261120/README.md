# Codex 自动化测试工作流架构图

2026-12-04 按 `autotest-workflow 0.3.0` 发布版重新绘制，对应提交 `3afa121`。本图是部署与组件视图，描述固定版本的发布来源、Codex 宿主、插件内部组成、项目工作区、目标仓及已验证的交付边界。

- `workflow-architecture.html`：自包含主源文件，内嵌 SVG 与样式，离线可用。
- `workflow-architecture.svg`：保留文本和矢量结构的 SVG 图。
- `workflow-architecture.png`：5760 × 4080 高清预览，A3 横版比例。

画面分为调用与发布来源、Codex 宿主与插件运行时、项目工作区与目标仓三个域。当前插件只暴露一个 `autotest-workflow` Skill，由它提供 `design` 和 `implement` 两个独立动作。`test_cases.yaml` 是可编辑主档，`test_cases.xmind` 是 Zen 派生文件，交接时需要进行回读和语义对齐。

底部单独记录试点证据和未执行边界。H.264 试点的 L2 仅完成唯一节点收集，JUnit `tests=0`；`unified-ci` 主机试点实际执行 `1 passed`。板端、真实 CI 和 L3 保持 `NOT_RUN`，不能由静态检查或收集结果替代。

发布前核对源文件与仓内文件的 SHA-256、SVG XML 结构、PNG 尺寸和 README 相对链接。旧路径继续保留，仓库根目录的架构图入口不变。
