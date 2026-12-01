# 三套自动化测试 Skill 交接契约

以 `autotest-strategy/references/handoff-contract.md` 中的 schema 为准。本 Skill 必须兼容 `strategy_interface` 1.1，并输出 `solution_interface` 1.0。

`traceability[].requirement_ids` 按需求条目记录其明确给出的 IR -> SR -> AR
父链，不得交叉拼接或推断缺失层级。未知或不完整父链保留已知 ID，并在
`open_items` 中记录原文位置和待澄清项。`case_candidates[].requirement_ids`
对由 AR 派生的候选保留该 AR 及同一父链中的已知父级 ID。

## 必须保留的 strategy_interface 字段

- `document_status`、`project`、`scope`
- `quality_targets`、`layers`、`framework_candidates`
- `gates`、`resources`、`risks`
- `assumptions`、`conflicts`、`open_items`

## solution_interface 1.0

```yaml
solution_interface:
  schema_version: "1.0"
  source_strategy_schema: "1.1"
  document_status: final | draft
  project: {name: "", type: "", repository: ""}
  traceability: [{requirement_ids: [], module: "", layer: "", priority: P0}]
  framework_routes: [{condition: "", route: pytest | gtest | unsupported, reason: ""}]
  environment: {devices: [], connections: [], ci_nodes: [], configuration_sources: []}
  ci_pipeline: {platform: "", stages: [], report_artifacts: [], locks: []}
  case_candidates:
    - id: "TC-001"
      requirement_ids: ["SR-001"]
      title: ""
      priority: P0
      layer: ""
      automation_route: pytest | gtest | unsupported
      preconditions: []
      actions: []
      success_criteria: []
  assumptions: []
  conflicts: []
  open_items: []
```

未知的向后兼容字段可忽略；不支持的主版本必须提示。`case_candidates` 不完整时仍可交接，但应把缺口写入 `open_items`，不得让下游猜业务断言。
