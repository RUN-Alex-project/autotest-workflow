# C09 pytest 适配器最终验收

**阶段结论 `PASS`，2026-11-20。** C09 已实现无参、无状态的
`PytestAdapter`，满足六方法 Protocol，并完成真实 `TC_GUI_043` 的 L0–L2
验证。L3 设备执行不在本轮，保持 `NOT_RUN`。

## 最终证据

| 范围 | 结果 | 证据 |
|---|---|---|
| C09 适配器契约 | 324 通过，0 失败/错误/跳过 | 首轮 110 项、评审扩展 231 项，最终证据语义矩阵 324 项。[SE JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c09/second-review/se-final-324.xml) |
| C08 正式回归 | 71 通过 | 路由矩阵、哈希失效、probe 状态与独立边界。[SE JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c09/second-review/se-final-c08-71.xml) |
| L1 语法 | 通过，退出 0 | 对最终生产字节生成独立 pyc。[artifact](../../.hi-super-dev/sdd/evidence/2026-11-20/c09/second-review/se-final-pytest_adapter.pyc) |
| L2 真实收集 | 收集 1 个唯一节点，退出 0 | `cases_pytest/test_h264_decode.py::TestH264DecodeSample1::test_01_baseline_decode_ok`。[完整日志](../../.hi-super-dev/sdd/evidence/2026-11-20/c09/l2/run/collect-only.log) |
| 原仓只读 | 通过 | 测试仓及三个工具包 HEAD 未变，`git status --porcelain=v1` 均为空 |

最终生产 SHA-256：

```text
3db2a2ebebd3a204a7f42af6523e3a6072f8fe75c7b63eaa5424e55f7b1b9ecb
```

最终 C09 测试 SHA-256：

```text
d178186ff3e201977855eb6c2a7ac2b5b1ea5b0ca68be350877de5305378070c
```

## 评审与修复闭环

首轮实现得到 110 项通过后，独立代码评审发现 1 Critical、4 Important、
2 Minor。评审扩展为 231 项后，二次定向评审继续发现证据语义残留，最终
形成 324 项矩阵并先取得 84 项 RED。修复覆盖：

- 完整 route/probe/current HEAD 和 status digest、C08 validation scope、
  counts、claim level 与 summary；
- design 原始哈希、test_cases UTF-8-sig/换行规范化哈希、probe/route 原始
  字节哈希，以及 design case 语义一致；
- run manifest、互异 stdout/stderr/JUnit、JUnit 成功内容、串口
  `SETUP_EXIT:0`、`T043_EXIT:0`、`T043_YUV:OK` 和 `TEARDOWN_OK`；
- build/input/sample/config/authorization/teardown、设备观察与本地归档的
  当次 run、路径、大小和 SHA-256 关联；
- run 内 cwd、run-relative 路径、秘密文件名拒绝、URI/userinfo 与所有结果
  surface 脱敏、RFC3339 时间、合法坐标和 single+single；
- `framework_hint` 只用于 C08 消歧，缺失或跨域 hint 不推翻已选 pytest
  route；不增加 YUV 魔数、逐帧或画质要求。

旧测试 helper 在生成 manifest 后替换 output 的矛盾由独立测试 Agent 修复，
生产 manifest/output 校验没有放宽。误启动的一次 `tests/contracts` 采集已
终止，未计入 C09 证据；三个冻结 fixture 的哈希与状态确认未变。

## L2 隔离执行

在 `.hi-super-dev` 证据目录中创建独立 venv，并将真实测试仓与所需工具包
复制到受控目录。安装 `pyserial`、`pytest-html` 及受控的 `fw_pytest`、
`base_utils`、`platform_api` 后，导入检查通过。

收集使用受控 `config.yaml`、`PYTHONDONTWRITEBYTECODE=1`、run 内
`PYTHONPYCACHEPREFIX`、`FW_PYTEST_REPORT_DIR`、`--log-dir`、
`-p no:cacheprovider` 和唯一节点 argv。没有执行测试函数、连接设备或写入
原始仓库。

`collect-only` 的 JUnit 按 pytest 行为记录 `tests=0`，因此不单独作为节点
证明；最终 L2 依据为退出码 0、控制台 `collected 1 item`、唯一
`<Function test_01_baseline_decode_ok>` 日志，以及原仓只读复核。

## 边界

- C09 dual route 未实现；C17 通用执行器与 acceptance/release gate 不在本轮。
- 合成 L3 记录仅用于 adapter fail-closed 验证，不代表真实产品通过。
- 未执行真实 L3 解码、串口、NFS、Build 或设备操作，均为 `NOT_RUN`。
- 未提交或推送本轮工作树改动。
