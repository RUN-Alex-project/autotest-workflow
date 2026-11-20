# C01 契约层复验记录

**阶段结论 `PASS`，2026-11-20。** 基线为 `f4a824cb766fcf2d020ef7c6058bc73cae12a0c5`，包含契约加固 `d50527e` 和 Windows 路径修复 `6c26a95`。在含空格的独立克隆 `Autotest C01 2026-11-20 3afba7e0` 中，使用本地虚拟环境 Python 3.14.3 和锁定依赖完成复验。

| 检查 | 结果 |
|---|---|
| 定向复验 | 退出 `0`，39 项通过。覆盖无 `PYTHONPATH` 的仓外 CLI 启动、23 个 schema、Windows `os.spawnv` 和 draft、事件与验收门禁反例。 |
| 一次完整采集 | 258 项，154 项通过，104 项失败。pytest 退出 `1`，采集判定为 `expected_red`。未分类失败、采集错误、跳过均为 0。 |
| 后续功能缺口 | 98 项缺少公开 CLI，6 项缺少 Python 模块。缺口归属以采集分类和完整 JUnit 为准。 |
| 采集后复查 | 退出 `0`，登记表与冻结 fixture 两项均通过。登记表覆盖 127 个父用例、140 个变体与 258 个节点。 |

## 复验命令

定向检查使用采集内模式校验冻结绑定，避免该测试自动启动一次完整采集。

```powershell
$env:CONTRACT_CAPTURE_ACTIVE = '1'
$env:CONTRACT_CAPTURE_IN_PROGRESS = '1'
& .venv/Scripts/python.exe -B -m pytest tests/contracts/test_production_hardening.py tests/contracts/test_solution_normalization.py tests/contracts/test_handoff_contracts.py -k 'test_production_hardening or test_solution_normalization or test_test_dependency_environment_is_workspace_local or test_schema_001 or test_schema_002 or test_schema_003 or test_contract_fixture_manifest_and_frozen_bindings_are_statically_valid' -q -p no:cacheprovider --tb=short
```

在单独进程中调用 `tests.contracts.capture_observations.ensure_current_capture(project_root, fixture_dir)`。采集进程运行下列命令，其中 JUnit 路径由采集器分配。

```powershell
& .venv/Scripts/python.exe -B -m pytest tests/contracts -q -p no:cacheprovider --tb=no '--junitxml=<capture_junit.xml>'
```

采集父进程将临时 JUnit 与 stdout/stderr 保留到证据目录，随后在同一进程以正常模式运行 `test_contract_case_registry_tracks_every_parent_and_variant` 与 `test_contract_fixture_manifest_and_frozen_bindings_are_statically_valid`。

## 证据

- 采集记录绑定完整 HEAD、测试分类及登记表输入哈希。[采集元数据](../../.hi-super-dev/sdd/evidence/2026-11-20/c01/capture-metadata.json) · [完整 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c01/pytest-junit.xml)
- 登记表与冻结绑定通过正常模式复查。[用例登记表](../../.hi-super-dev/sdd/evidence/2026-11-20/c01/contract-case-registry.json) · [采集后复查 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c01/post-capture-junit.xml)
