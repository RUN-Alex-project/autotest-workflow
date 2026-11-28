# 三套自动化测试 Skill 交接契约

该契约用于减少 strategy → solution → case 之间的信息丢失。YAML 字段名稳定，新增字段采用向后兼容方式；消费方遇到未知字段应忽略，遇到不支持的主版本应提示用户。

## strategy_interface 1.1

```yaml
strategy_interface:
  schema_version: "1.1"
  document_status: final | draft
  project: {name: "", type: "", requirement_baseline: ""}
  scope:
    in: [{id: "SR-001", module: "", priority: P0, reason: ""}]
    out: [{id: "", reason: ""}]
  quality_targets: [{metric: "", target: "", source: ""}]
  layers: [{name: "", ratio: "", responsibility: ""}]
  framework_candidates: [{layer: "", candidates: [], decision_conditions: []}]
  gates: [{level: PR | iteration | release, criteria: [], action_on_failure: ""}]
  resources: {people: [], devices: [], schedule: []}
  risks: [{id: "R1", description: "", level: high | medium | low, mitigation: ""}]
  assumptions: []
  conflicts: []
  open_items: []
```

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

## 消费规则

- `autotest-solution` 可消费完整策略正文或 `strategy_interface`；缺少的强制字段按正式版/草稿版规则处理。
- `autotest-case` 可消费 `solution_interface.case_candidates`，但被测对象、操作和成功判据不完整时必须补问。
- 需求 ID、优先级、门禁和环境约束不得在下游静默改写。
- 下游调整上游决策时记录原值、新值、原因、影响和确认人。
