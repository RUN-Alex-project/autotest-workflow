# C09 pytest 适配器独立测试接口

## 范围与前置

本文件交给独立测试 Agent，生产实现遵循
`docs/architecture/2026-11-20-c09-pytest-adapter-design.md`。
C09 只覆盖单条 pytest 用例的适配规则、受控实施产物和 L0–L2 验证证据。
C16 跨入口、C17 通用执行器和 C25 真实设备试点不在本轮放行范围内。

开始实施测试前必须有验收后的 C08 输出。输入使用同一源的
`design_interface 1.0`、`repository_probe 1.0` 和 `route_decision 1.0`。
真实试点为 `SR008_AR003 -> TC_GUI_043`，目标仓锁定
`39d3555490698cf3c43e8dc67d54e31743d6036a`。

## 公共行为

1. `PytestAdapter` 是无参创建的无状态对象，满足既有六方法 Protocol，返回类型与
   `autotest_workflow/adapters/base.py` 一致，不增加另一套路由或结果 schema。
   不通过构造函数注入 design/probe/route。`verification_plan(case)` 按详细设计
   8.3 接收只读执行上下文：`case`、`route_kind`、`route`、`routes_by_side`、
   `comparison`、`capability`、`repository`；不要把这里的 `case` 误解为仅有
   原始用例。`normalize_result(raw)` 接收含执行上下文、argv/cwd、退出码、
   时间和证据路径的原始记录。
   本阶段六方法涉及的 `repository` 统一为完整的 `repository_probe 1.0`
   文档，不是其中的 `repository` 子段。`probe(repository)` 只从快照选择并
   深拷贝 pytest capability，不重跑 C07 内部扫描器；`match` 和验证上下文
   消费同一完整快照。
2. 只有 automatable、唯一 `routed/ready/pytest` 用例可以形成实施计划。
   manual、blocked、capability_gap、歧义和错误 adapter 保留原因，不生成
   空断言或伪 pytest 通过项。
3. `implementation_rules` 给出允许目录、后缀、fixture、marker、配置和
   黄金样本来源。真实仓证据不支持的 fixture 或 runner 不得凭空声明。
4. `verification_plan` 只产生 argv/cwd/env/timeout/artifact 计划，不在
   adapter 内隐式执行命令、连接设备或安装依赖。
5. `normalize_result` 必须区分 passed、product_failed、test_failed、
   infrastructure_failed、blocked 和 not_run。没有原始执行证据时只能为
   not_run，并保留 reason code；不得仅凭进程退出码推断业务通过。
6. 源 design/test/probe/route 哈希、registry/adapter 版本、目标 revision
   或被选用样本变化时，旧实施输入必须失效。

## 独立用例组

| 组 | 必须验证的行为 |
|---|---|
| 六方法边界 | match/probe/required_inputs/implementation_rules/verification_plan/normalize_result 的输入输出类型及只读性 |
| 入口门禁 | 非 automatable、非 routed、非 ready、非 pytest、重复或缺失 case 均被明确阻断 |
| 节点复用 | `TC_GUI_043` 只定位既有唯一节点，不生成第二个同 ID 测试函数 |
| 真实来源 | fixture/marker/config 与目标仓证据逐项对应，不引用虚构 helper |
| 清理前置 | 旧 `out_043.yuv` 清理和不存在检查是独立成功条件，清理失败禁止进入解码 |
| 当次产物 | 非空 YUV 必须和同次执行关联；历史文件、仅有 `test -s` 或仅有进程 0 不足证 |
| 哈希失效 | 源输入、route/probe、目标文件或配置变化不能被旧快照放行 |
| L1 | 对最终受控副本字节执行语法检查并记录哈希；失败不能升级 |
| L2 | 真实 pytest 收集唯一节点，日志/report/cache/bytecode 均定向到 run 输出 |
| 结果分类 | raw 证据缺失、环境缺包、收集失败、断言失败和产品失败不混淆 |

## 真实试点与隔离

允许读取真实仓，不得直接写入。代码或补丁只能形成在工作流输出目录或
受控副本，并记录修改前置哈希与最终哈希。应用前再次核对前置哈希。

L2 收集必须加载真实 conftest，因此除 `--collect-only` 外，还需：

```text
PYTHONDONTWRITEBYTECODE=1
FW_PYTEST_REPORT_DIR=<run-output>/reports
pytest -B -m pytest <unique-node> --collect-only
  --log-dir <run-output>/logs -p no:cacheprovider
```

argv 的准确拼接以实际 CLI/config 为准，不通过 shell。目标仓前后 Git
状态和受管理文件哈希集合必须不变。

2026-11-20 预检观察到目标 HEAD 与锁定提交一致；当前工作流 `.venv`
缺少 `pyserial`、`fw_pytest` 和 `base_utils`。这只是当前环境证据，不是
产品失败。未准备经批准的依赖环境前，真实 L2 保持 `NOT_RUN/BLOCKED`，
不得用 AST 或手工文本匹配替代。

## 交付证据

独立测试 Agent 提交测试文件、收集结果、定向 JUnit、测试报告和未执行项。
至少给出相同 ID 去重、清理失败禁止执行、旧输出不能冒充当次结果、
哈希失效和 raw 结果分类的 RED/GREEN 证据。生产文件由开发 Agent 独占；
测试不得通过放宽断言来适应实现。

## 评审加固补充

首轮 110 项通过后，独立代码评审发现证据链 fail-open 缺口。修复轮在既有
执行上下文中增加 `route_decision`、`route_decision_path`、`probe_path`、
`current_repository_head` 和 `run_root`。六方法与无参无状态构造不变，
planning 仍不得调用子进程；当前 HEAD 由调用方作为新鲜证据提供。

计划必须验证完整 route 的 decision、adapter、case ID、evidence refs、
source probe hash、live validation 和 single/dual 字段。`framework_hint`
不再是必需门禁。design 使用原始字节 SHA-256，test_cases 使用 UTF-8-sig
和换行规范化后的契约 SHA-256，合法 CRLF 输入不得被误拒。

`passed` 采用 fail-closed 证据矩阵：四个实际 source binding、合法结果
坐标、L3 等级、run 内 stdout/stderr/JUnit、正确的板端 `device_path` 与
run 内本地 `out_043.yuv` 归档、当次 run 关联，以及 build/input/sample/
config/teardown 证据缺一不可。输出结果使用 run-relative 路径。

非法 case/contract/vector/side/level/attempt 不得静默改写成正常坐标或
产生可碰撞的接受结果。argv、expected/observed、错误文本和附件分别复用
`mask_argv`、`redact_text`、`redact_data`。保留合法的附件、脱敏设备 ID
和 retry_count，非法输入明确失败。

## 二次评审证据语义补充

`passed` 还必须与 run manifest、原始日志和 JUnit 内容一致：stdout/stderr/
JUnit 路径互异，串口包含 `SETUP_EXIT:0`、`T043_EXIT:0`、`T043_YUV:OK`，
teardown 成功，JUnit tests>0 且 failures/errors 为 0 并指向唯一 testcase。
run manifest 绑定 run/case/argv/cwd/时间/revision/fingerprint/source binding
和成功事件。执行上下文 case 必须与绑定 design 中的 case 一致。

route/probe/current 的 status digest 必须一致，并校验 C08 validation 的
branch、checked/considered 计数、scope、claim level 和 summary。`cwd` 必须
存在且位于 run 内，结果两处 cwd 均为相同 run-relative 值。秘密文件名直接
拒绝，URI userinfo 和各结果 surface 脱敏，时间必须是有 timezone 的 RFC3339。

single route 只允许 `side=single`；C09 dual 未实现。`framework_hint` 仍只是
C08 消歧输入，缺失或跨域错误 hint 都不能推翻已选定的 pytest route，match
与 plan 必须一致。上述规则只建立证据链，不增加 YUV 魔数或逐帧画质要求。
