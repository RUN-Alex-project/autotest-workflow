# 用例输入解析（case intake）

> skill 的输入是"**别人设计好的用例**"。本文件规定如何把它解析成可落地的代码结构。
> 红线：**skill 不设计测试场景/测试点**，只做解析 + 落地。场景信息不足时向用户要，不臆造业务断言。

---

## 0. 先判定框架（默认 pytest）

仓内有两条真实路径，**跑在同一块板上**：**pytest 串口（主力）** 与 **gtest（C/C++ 组件公开接口层黑盒，交叉编译上板跑）**。判定看"测试逻辑用什么表达"：

1. **默认 pytest** —— 测试逻辑能用 **busybox shell 命令**表达（配网、挂载、ping、AT 指令、`cat`/文件校验、跑 sample 程序、启动日志解析等），断串口回显。绝大多数情况。
2. **gtest（首版未发布）** —— 测试逻辑必须写成 **C++ 代码**：直接 `#include` 调被测组件的**公开头/库 API**，断返回码 / 输出 buffer / 公开 getter 状态。这类用例**交叉编译成 ARM 二进制 → NFS 上板 → 串口跑 → 回收 XML**（接口级黑盒，不钻函数内部，gmock/mockcpp 深度打桩不在范围）。本插件首版只发布 pytest 路径，不包含 gtest 模板。
   - 子情形：纯 host 侧 C/C++ 逻辑单元（工具函数、不上板）→ 同样用 gtest，但走 **host 档**（`TARGET=host`，普通 `fw_gtest_driver` 触发，不走 ontarget）。
3. **纯 UI / 视觉类用例**（屏幕显示、点击、布局、色彩、帧率等）→ 仓内**无 UI 自动化框架**，直说"当前仓库无法落地此类用例"，建议改人工或后续搭框架，**不要硬造占位代码**。
4. 不确定时**向用户确认框架，不臆断**。**判别提示**：同一个"测什么"既可能 shell 表达也可能要 C++ 调 API——优先问"这个测试是发命令验回显，还是要在 C++ 里调组件接口断返回值？"

> **判定完成后 → 先读对应 template 再生成代码**：pytest 读 [pytest-template.md](pytest-template.md)、gtest 读 [gtest-template.md](gtest-template.md)（与 SKILL.md 硬规则一致，不读不写）。

---

## 1. 形态 A：完整手工用例（编号/标题/预置/步骤/预期）

字段映射：

| 手工用例字段 | 落到代码 |
|--------------|----------|
| 用例编号 | 方法名序号 `test_<NN>_...`，docstring 内提及 |
| 用例标题 | 类名 `Test<Xxx>` / 方法名 `<desc>` / docstring 首行 |
| 预置条件 | class-scope `<seg>_config` fixture + 步骤前准备命令（`clean_buffer` / `stty` / 备份还原等） |
| 测试步骤 | 有序 `serial_command(...)` 序列（pytest）/ Arrange-Act 语句（gtest） |
| 预期结果 | `assert` / `EXPECT_*`：**每条预期至少落一个断言**，断言消息带 `[StepN]` |
| 环境值/测试数据 | 抽到 `config.yaml` 的 `cases.<seg>`，代码经 `<seg>_config['<key>']` 读 |

---

## 2. 形态 B：自然语言简述

1. 先把"测 X 功能"**补全为结构化步骤**：拆出 预置 / 步骤 / 预期。
2. 补出的步骤、预期、超时值、判定标准一律标 `[假设]`，提示用户复核。
3. 再按形态 A 落地。
4. 若简述连"测什么/判成功的标准"都不明确 → 先问用户，别编业务断言。

---

## 3. 环境值提取（新用例有界，最重要）

- 设计或新落地用例时，扫描具体值：IP / 端口 / 路径 / 文件名 / 串口号 / 凭据 / 设备型号 / URL / 分辨率 等；确有跨环境配置来源的外部环境值放入 `config.yaml` 的 `cases.<seg>` 字段。
- `implement` 修改已存在选中节点时，现有 case-specific 文件名、路径、标记和其他字面量属于既有实现证据；不得仅因“可配置化”或“通用化”新增 config key、fixture 必填字段或修改共享 fixture。
- 缺具体值：字段值写占位（如 `<在 config.local.yaml 覆盖>`）或标 `[待补充]`。
- **凭据绝不写真实值**。

---

## 4. seg 段名生成

由用例主题生成简短小写下划线名（如 `wifi` / `yuv_detect` / `nfs_mount`），同时用作：
- `config.yaml` 的 `cases:` 子段键
- fixture 名 `<seg>_config`

---

## 5. 步骤 → 串口命令 常见映射（pytest）

| 自然语言步骤 | 串口落法 |
|--------------|----------|
| 配置网络 IP | `ifconfig <iface> <ip>` |
| 挂载 NFS | `mount -t nfs -o nolock,vers=3,proto=tcp <srv>:<exp> <mp>` |
| 运行程序并判成败 | `<cmd>; echo <TAG>_EXIT:$?` + `_read_until_match(serial_read, r'<TAG>_EXIT:\d+', timeout=)` |
| 检查文件内容 | `cat <f>` + `assert "<子串>" in resp` |
| ping 连通性 | `ping -c <N> <ip>` + 判 `'bytes from'` 且非 `'100% packet loss'` |
| 等待某状态出现 | `serial_wait('<关键字>', timeout=, raise_on_timeout=False)` |
| 清理/解挂 | `umount -l <mp>`（懒卸载，避免 Resource busy）|

> 命令串联用 `&&`（任一步失败即短路）；进关键步骤前 `clean_buffer.clear_buffer()`。

---

## 6. 每次落地必须随代码给出的"落地清单"

1. 用例代码 + **目标路径**（pytest → `cases_pytest/<file>.py`；gtest → `cases_gtest/<file>.cpp`）
2. （pytest）`config.yaml` 的 `cases.<seg>` 配套片段（gtest 用例逻辑在 C++、环境值多由现场默认/CMake `LIBS` 承载，一般不入 `config.yaml`）
3. （gtest）`cases_gtest/CMakeLists.txt` 要追加的 `add_embedded_test(<target> SOURCES <file>.cpp LIBS <被测组件库>)` 行
4. 触发命令：
   - pytest → `pytest <nodeid> --serial-port=COMxx`
   - gtest → **编译**：`bash scripts/build-gtest.sh`（默认 arm 交叉编） + **上板跑**：`python -m fw_gtest_driver.ontarget --binary build/arm/bin/<target> --case <Suite.Case>`（纯 host 逻辑用例则 `TARGET=host` 编 + 普通 `fw_gtest_driver`）
