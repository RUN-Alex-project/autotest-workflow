# Codex 自动化测试工作流架构图

2026-11-20 使用 Diagram Design 2.6.168 重新绘制。只沿用工作流的组件和接口关系；未读取旧图的图像、布局或生成脚本。

- `workflow-architecture.html`：自包含主源文件，内嵌 SVG 与样式，离线可用。
- `workflow-architecture.svg`：可编辑矢量图，由插件导出工具从 HTML 提取。
- `workflow-architecture.png`：4752 × 3360 高清预览，A3 横版比例。

画面分为三个有明确边框的域：测试方案设计、自动化用例实现、验证与运行记录。主 Agent 编排位于顶部，恢复回路返回工作流入口。

架构保真说明：五个 Skill 和关键交接契约均保留；六类框架适配器合并为一张能力表，JS / Native 一致性保留为共享能力说明；文档与脑图输出合并为投影节点。`implementation_interface 1.0` 是验证输入，`verification_report 1.0` 是验证输出。图中所有能力表示目标架构，不表示已完成实现或实际测试。

视觉配置为本图独立定义：白色纸面、深蓝文字、蓝色交接节点、浅灰域背景，无阴影。系统字体为 Segoe UI / Microsoft YaHei、Consolas、Georgia / SimSun；不加载网络字体，也不修改插件全局样式或用户已有的风格配置。

验证方式：插件 `self_check.py --offline`、`verify_geometry.py`，以及浏览器实际文本边界、碰撞和窄屏局部滚动检查。预览在临时目录按 1 倍尺寸渲染并进行目视检查。
