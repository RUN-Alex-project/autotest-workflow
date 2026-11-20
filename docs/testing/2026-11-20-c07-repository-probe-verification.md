# C07 仓库探测验收

当前结论：**PASS（C07 阶段范围）**。临时仓四态、公开边界及真实 pytest 仓已通过验证；真实仓的多配置判定偏差已经修复。静态能力结论不能替代依赖安装、用例收集或板端执行。

## 基线与范围

- 工作流基线：`f4a824cb766fcf2d020ef7c6058bc73cae12a0c5`，本轮改动在当前工作树验收。
- 开发、独立测试均使用 Codex 内置 `ccs-api/deepseek-v4.1-flash`，`reasoning_effort=max`，标准速度；SE 负责设计、集成评审和真实仓核验。
- [阶段设计](../architecture/2026-11-20-c07-repository-probe-design.md)定义有界静态读取、源哈希、证据脱敏、四态及只读约束。
- 本轮不导入目标仓模块，不运行目标仓 pytest、构建、浏览器、设备或 Jenkins。

## 契约偏差与回归

原 schema 对 `implementation_evidence` 和 `execution_entries` 无条件要求至少一项，导致合法的 skeleton、unsupported、unknown 快照无法表达。独立 schema 测试先得到 **7 失败、3 通过**，再修正条件约束：

1. ready 必须同时具备实现、黄金样本和执行入口。
2. 合法非 ready 可以没有这些核心证据，但三类证据都为空时必须有该能力自己的 missing 或 conflicting 说明。
3. 非法状态仍按旧契约提供严格的枚举与核心证据错误路径，不把它当作合法非 ready。

共享 schema 与契约定向组修正后 **37 项通过，78 项未选中**。旧测试和冻结 fixture 未修改。中间失败与最终结果分别保留于：

- `.hi-super-dev/sdd/evidence/2026-11-20/c07/schema-before.xml`
- `.hi-super-dev/sdd/evidence/2026-11-20/c07/shared-contracts.xml`
- `.hi-super-dev/sdd/evidence/2026-11-20/c07/shared-contracts-final.xml`

```powershell
.venv/Scripts/python.exe -B -m pytest tests/contracts/test_handoff_contracts.py -k 'schema_001 or schema_002 or schema_003 or schema_004 or schema_005_to_030' -q -p no:cacheprovider --tb=short --junitxml=.hi-super-dev/sdd/evidence/2026-11-20/c07/shared-contracts-final.xml
```

## 实现评审与真实试点

SE 评审发现并交开发处理了 ready 被额外添加缺口、注释或损坏配置被当作 runner、空或非法 Python 源码被当作实现、Host JS 候选被 hint 提前裁剪等问题。证据摘录另补长或未闭合私钥、多行配置凭据的脱敏回归。

第一轮现有纯 probe 组为 **8 通过、1 失败、5 未选中**。失败为 ready 结果被附加了不应存在的 missing，原结果保留在 `c07/se-probe-first.xml`。修复后由独立测试复验：

| 最终组 | 结果 | 证据（位于 `c07/`） |
|---|---|---|
| 既有纯 probe | 9 通过、5 未选中 | `existing-pure-probe-final.xml` |
| 新增公开边界与脱敏 | 25 通过 | `probe-boundaries-final.xml` |
| schema 四态及错误路径 | 15 通过 | `schema-final-v2.xml` |

以上三组为 49 项不同断言。共享 schema 契约的 37 项单独登记，不将重叠验证累加为新增覆盖。[独立测试报告](2026-11-20-c05-c07-independent-tests.md)记录命令、失败过程和环境边界。

真实试点固定为：

| 项目 | 值 |
|---|---|
| 需求 | `SPC003B010 / 5.30 Beta / SR008_AR003` |
| 用例 | `TC_GUI_043` |
| 目标仓提交 | `39d3555490698cf3c43e8dc67d54e31743d6036a` |
| 样本节点 | `cases_pytest/test_h264_decode.py::TestH264DecodeSample1::test_01_baseline_decode_ok` |
| 入口 | `pytest.ini` 声明的 pytest 入口，仅记录 argv/cwd，未执行 |

真实仓首轮 probe 已成功写出符合 schema 的快照，目标文件和 Git 状态前后相同，但 pytest 被误判为 skeleton：已有有效 `pytest.ini` 时，普通 `pyproject.toml` 缺少 pytest 专属 table 被误加为缺口。开发修复后，新增独立回归和真实仓复核均通过。

最终真实仓验收：**PASS**。55 个受 Git 管理及非忽略文件的清单、内容与 Git 状态前后相同，目标仍为 clean；52 项实际文件证据逐一复核 SHA-256，正确选中上述 H.264 节点，pytest 为静态 ready。历史 `reports` 等运行产物已排除，不参与能力证明。

最终快照和 SE 记录分别为 `c07/pilot-final/real-pytest-probe.json`、`c07/pilot-final/real-pytest-se-verification.json`。后者同时登记本轮八个生产/schema 文件的字节哈希，便于区分基线提交与未提交实现。首轮误判快照保留在 `c07/pilot/real-pytest-probe-first.json`。

真实仓验收脚本为 `.hi-super-dev/sdd/evidence/2026-11-20/c07/verify_real_pilot.py`。它从仓外调用公开 CLI，并独立核对目标 HEAD、branch、status digest、全部受 Git 管理及非忽略文件的字节清单、probe 中每项文件证据的 SHA-256、源 design/test_cases 哈希和完整文档上下文。

```powershell
.venv/Scripts/python.exe -B .hi-super-dev/sdd/evidence/2026-11-20/c07/verify_real_pilot.py --repository D:/jiangsongrun/Test/autotest-fresh-pull/ws-ai-light/test-cases-ai-light --project-root C:/Users/Administrator/.codex/worktrees/contract-implementation/autotest-agent-workflow --output-dir C:/Users/Administrator/.codex/worktrees/contract-implementation/autotest-agent-workflow/.hi-super-dev/sdd/evidence/2026-11-20/c07/pilot-final
```

SE 另创建并实际探测一个 Windows 目录 junction，指向临时目标仓外、当前工作流证据目录内的测试文件。结果为 exit 0、unknown、`skipped_links=1`、`collection_complete=false`，仅 README 进入文件扫描，仓外文件和 sentinel 未进入证据。记录见 `c07/windows-junction/se-verification.json`。普通文件 symlink 的独立运行覆盖仍未取得，不能将 junction 结果扩称为所有链接类型均已实测。

本机用户级 Git 配置启用了 Git AI trace/hook，会在临时仓 `.git/ai/` 创建日志；独立测试对整个目录做字节比较时观察到这一环境副作用。最终临时仓测试仅在该进程设置空 `GIT_CONFIG_GLOBAL` 和 `GIT_CONFIG_NOSYSTEM=1`，没有修改用户配置。真实仓验收分别核对工作文件和 Git 业务状态，不把 Git 内部日志当作产品源码改动。

冻结用例源的哈希继续由现有契约验证器按 UTF-8/BOM 与换行规则核验并从 artifact 传递。CRLF fixture 的原始字节指纹与冻结源哈希不同的事实已在独立报告记录；design/probe 和仓库源码证据仍使用实际字节哈希，未修改冻结 fixture。

## 验收边界

静态 ready 表示实现、样本及配置入口证据齐全。Python 依赖可导入、runner 可收集、目标板在线、样例解码成功和新 YUV 输出均须后续分级取证。当前这些结果均为 **NOT_RUN**，设计保持 draft，两项正式资格标志均为 false。

十种 adapter 的 ID 与版本已统一登记。本轮真实仓验收只覆盖 pytest；其余框架的构建、生成与运行在 C10–C16 分别验收。C08 消费本轮 probe，负责设计关联、版本和证据失效及单入口路由。

C06 保持已有安全软件隔离告警和两项浏览器用例 NOT_RUN。本轮未恢复隔离文件、修改安全软件或重新安装浏览器。
