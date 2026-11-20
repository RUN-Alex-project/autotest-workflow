# C02 XMind 安全读取复核

**阶段结论 `PASS`，2026-11-20。** 基线 HEAD 为 `f4a824cb766fcf2d020ef7c6058bc73cae12a0c5`。开发子 Agent 在同一实现工作树修复读取边界，SE 独立复验 **31 项通过**，退出 `0`。本次验收覆盖归档与 XML 安全读取及 Zen、Legacy 各一项回读兼容检查。

## 最终复验

```powershell
$acceptance = '.hi-super-dev/sdd/evidence/2026-11-20/c02'
& .venv/Scripts/python.exe -B -m pytest 'tests/mindmap/test_archive_security.py' "$acceptance/test_c02_acceptance.py" 'tests/mindmap/test_xmind_roundtrip.py::test_roundtrip_preserves_each_machine_field_for_zen_and_legacy' -q -p no:cacheprovider --tb=short "--junitxml=$acceptance/final-junit.xml"
```

结果为原定向测试 12 项、补充验收 17 项、回读兼容测试 2 项全部通过。[最终 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/final-junit.xml) · [独立验收用例](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/test_c02_acceptance.py)

## 修复前基线

在修复前，仓内 12 项定向检查通过。补充探针 10 项中有 6 项与设计预期不符。

```powershell
& .venv/Scripts/python.exe -B -m pytest tests/mindmap/test_archive_security.py -q -p no:cacheprovider --tb=short
```

退出 `0`。通过路径穿越、绝对路径、盘符、反斜杠逃逸、大小写冲突、符号链接、DTD/实体、压缩比超限、NUL、截断 ZIP，以及生成端的源哈希和输出路径反例。[定向测试 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/baseline-junit.xml)

补充探针经 `read_mindmap.py` 或底层 ZIP 读取器执行。CLI 探针均未产生语义 YAML 或额外文件。

| 入口与条件 | 预期 | 实测 |
|---|---|---|
| CLI，UTF-16 XML 含 DOCTYPE | XML 安全拒绝，退出 `5` | 继续到 Legacy 内容检查，退出 `2` |
| CLI，合法 XML 结构深度 129 | XML 安全拒绝，退出 `5` | 检出超深，退出 `2` |
| CLI，ZIP 成员标记为字符设备 | 归档安全拒绝，退出 `5` | 继续到 Zen 内容检查，退出 `2` |
| ZIP 读取器，257 个正常成员 | 成员数在 2,000 上限内 | 按 256 上限拒绝 |
| ZIP 读取器，容器 104,857,724 字节 | 超过 100 MiB 容器上限，安全拒绝 | 读出 `content.json` |
| ZIP 读取器，32 KiB 成员压缩比 668.73:1 | 超过 100:1，安全拒绝 | 读出该成员 |

对照探针中，畸形 XML 退出 `2`，同名 ZIP 退出 `5`，256 个成员可读，2,001 个成员被拒。[入口与成员数探针](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/boundary-baseline.json) · [容器大小及压缩比探针](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/size-and-ratio-baseline.json)

## 修复与评审

- XML 解析器拒绝 DTD、实体、外部实体与 128 层以上的树。UTF-16 DOCTYPE 和 129 层 XML 返回安全退出 `5`，合法的 128 层 XML 和注释保留正常解析。畸形 XML 与损坏 DEFLATE 均返回契约退出 `2`。[详细设计 §12.3](../architecture/detailed-design.md#123-zipxml-安全)
- ZIP 上限为 100 MiB 容器、2,000 个成员、128 MiB 单成员、500 MiB 总解压和 100:1 压缩比。验证了 Path 与 bytes 入口、成员数上限上下、单成员与总量的解压前拒绝，以及非法成员和过高压缩比。读取仍在内存中进行。[详细设计 §13.1](../architecture/detailed-design.md#131-默认上限)
- 第一次修复后，SE 复现了路径替换时的容器上限和源哈希失配。现版以同一个已打开的文件描述符校验大小并读取有界快照，成员校验、解析与源 SHA-256 均基于快照。两个回归用例通过。[首次评审 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/source-binding-first-fix-junit.xml)
- 同名 ZIP 成员保留退出 `5`，与已评审的 `TEST-READ-016` 一致。接口说明已同步这一口径。[读取接口](../architecture/interface-control.md#61-命令) · [测试设计](interface-test-cases.yaml)

本轮使用 1 个 Codex 开发子 Agent，三个回合的运行日志均记录 `ccs-api/deepseek-v4.1-flash`、`max`。[模型记录](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/developer-routing.json)

修复和独立验收证据保存在实现工作树。本次验收按源码哈希与实际 JUnit 绑定。[复核前源码](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/source-sha256.txt) · [验收源码](../../.hi-super-dev/sdd/evidence/2026-11-20/c02/source-final-sha256.txt)
