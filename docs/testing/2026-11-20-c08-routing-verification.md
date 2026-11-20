# C08 单入口路由最终验收

**阶段结论 `PASS`，2026-11-20。** C08 消费 C07 的真实仓库证据，输出
`route_decision 1.0`。本阶段不生成业务代码、不执行目标测试、不连接设备，
也不打开 acceptance/release eligibility。

## SE 最终证据

| 范围 | 结果 | 证据 |
|---|---|---|
| C08 生产集合 | 71 通过，0 失败 | 路由矩阵 30、registry/哈希失效 11、probe 状态映射 4、独立边界 26。[JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c08/c08-production-se-final-71.xml) |
| 公共 draft 入口 | 2 通过 | 无 `--allow-draft` 拒绝；显式允许后保留 draft 与原始字节绑定。[JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c08/c08-public-draft-se-final.xml) |
| Registry/fixture | 2 通过 | 在 capture-in-progress 静态模式复核，未启动新全量采集。[JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c08/c08-fixture-registry-se-static-final.xml) |
| 补充安全边界 | 8 通过 | 输出符号链接、源用例覆盖、Git 根、仓内输出、盘符相对路径、ready 证据、重复证据和 Android UI。[结果](../../.hi-super-dev/sdd/evidence/2026-11-20/c08/route-guards-se-final.json) |
| 真实 `TC_GUI_043` | PASS | `scenario/device/embedded_linux -> pytest/pytest/real`，52 个文件证据、56 个证据 ID，目标仓前后不变。[SE 结果](../../.hi-super-dev/sdd/evidence/2026-11-20/c08/real-route-se-final/real-pytest-route-se-verification.json) |

真实试点路由已纳入交付物：
[route_decision.json](pilots/h264-baseline/route_decision.json)。
其 `source_design_sha256`、`source_test_cases_sha256`、probe 哈希和
registry version 均与当前输入绑定。`repository_validation.mode` 为
`live_verified`，但 `claim_level` 明确只是 routing，不是 L2/L3。

## 已闭合问题

1. 初版 draft 输出缺少共享 `document_status`。现同时保留公开 schema 的
   `source_document_status` 和共享上下文别名，值一致。
2. `TEST-DRAFT-014` 的预物化 probe 使用 LF 规范化设计哈希，生产正确拒绝。
   测试侧只更新目标 mutation、对应 registry 表示及派生聚合哈希，改为
   CRLF 原始字节哈希；生产哈希规则未改。
3. Windows 临时 Git 对象只读和 `WinError 32` 瞬态目录锁分别导致清理失败。
   测试 helper 保留路径 guard 和只读处理，只对 `winerror=32` 做 10 ms
   轮询、1 秒截止；其他异常和超时仍抛出。确定性故障注入、真实 live-root
   和最终 71 项均通过。
4. 输出符号链接、覆盖源 `test_cases.yaml`、Git 子目录冒充仓根、输出落入
   真实仓、重复 evidence ID、空 ready 证据及 Windows drive-relative 路径
   均在写入前阻断。

中间出现过的 69/70、1/2 等失败均保留在 JUnit 和两份测试报告中，没有
用最终重跑覆盖历史。完整开发与测试记录见
`.hi-super-dev/sdd/c08-resume-dev-report.md`、
`.hi-super-dev/sdd/c08-draft-fixture-test-report.md` 和
`.hi-super-dev/sdd/c08-windows-lock-test-report.md`。

## 边界与后续

C16 跨入口一致性、C09 及后续具体适配器实现不在 C08 通过率内，未用空
placeholder 文件冒充交付。C09 现在可以消费上述真实路由。

真实目标 L2/L3 仍分别为环境待准备和设备 `NOT_RUN`。本轮未修改真实
测试仓、未安装目标依赖、未执行业务 pytest，也未提交或推送工作流代码。
