# 三套自动化测试 Skill 交接契约

本 Skill 可选读取 `solution_interface` 1.x。使用以下字段保留方案追溯：

- `project.repository`：仅作为候选路径，仍需检查实际存在性。
- `traceability`：继承需求 ID、模块、层级和优先级。
- `framework_routes`：作为路由建议，实时仓库证据优先。
- `environment`：提取设备、连接和配置来源，不把环境值硬编码进源码。
- `case_candidates`：提取标题、前置、动作和成功判据。
- `assumptions/conflicts/open_items`：在落地结果中继续披露。

最小候选结构：

```yaml
case_candidates:
  - id: "TC-001"
    requirement_ids: ["SR-001"]
    title: ""
    priority: P0
    automation_route: pytest | gtest | unsupported
    preconditions: []
    actions: []
    success_criteria: []
```

若被测对象、actions 或 success_criteria 不完整，必须先索要具体用例；不得根据候选标题自行发明业务断言。
