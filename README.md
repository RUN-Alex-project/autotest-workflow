# Autotest Workflow

面向 Codex 的自动化测试工作流。设计阶段从需求生成测试策略、实施方案、可追溯用例、XMind 脑图和 HTML。实现阶段从已有用例或脑图出发，按目标测试仓的实际能力生成自动化代码和验证记录。

## 开发预览

当前可以在本地运行 YAML／JSON 契约校验，以及将旧版 `solution_interface 1.0` 归一化为 `1.1`。仓库自带一份独立的示例方案。正式验收和门禁校验仍在开发中。

Codex 的 `$autotest-workflow` 统一入口、五个 Skill 的安装、XMind 往返、仓库探测和框架适配将在后续版本交付。计划覆盖 pytest、GTest、通用 UITest、OpenHarmony UITest，以及 JS 和 Native 接口测试。具体运行能力由测试仓、SDK 和可用设备决定。

## 在 Windows 上试用

从仓库根目录运行以下 PowerShell 命令。需要 Python 3.11 或更高版本。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt

.\.venv\Scripts\python.exe scripts\validate_handoff.py --kind solution --input examples\solution-1.0.yaml
.\.venv\Scripts\python.exe scripts\normalize_solution.py --input examples\solution-1.0.yaml --output .venv\solution-1.1.yaml
.\.venv\Scripts\python.exe scripts\validate_handoff.py --kind solution --input .venv\solution-1.1.yaml
```

三个命令成功时都返回 JSON，`status` 为 `ok`，退出码为 `0`。最后一步的 `details.detected_schema_version` 为 `1.1`。归一化保留示例输入文件，输出写入 `.venv/solution-1.1.yaml`。
