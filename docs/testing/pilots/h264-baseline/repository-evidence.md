# TC_GUI_043 仓库证据与执行交接

本记录补充 S03 的真实仓库核对。设计、策略和用例仍使用原冻结版本，路由以 C07 的独立 probe 产物为准。业务执行为 `NOT_RUN`。

## 锁定对象

| 项目 | 值 |
|---|---|
| 需求 | `SPC003B010 / 5.30 Beta / SR008_AR003` |
| 用例 | `TC_GUI_043` |
| 目标仓 | `D:/jiangsongrun/Test/autotest-fresh-pull/ws-ai-light/test-cases-ai-light` |
| 目标提交 | `39d3555490698cf3c43e8dc67d54e31743d6036a` |
| 固定节点 | `cases_pytest/test_h264_decode.py::TestH264DecodeSample1::test_01_baseline_decode_ok` |
| 对象 | 板端 `sample_tinyh264_dec` 对固定 Baseline H.264 输入生成本次非空 YUV |

## 已观察的静态链路

| 证据 | 观察与作用 |
|---|---|
| `pytest.ini` | `testpaths=cases_pytest`，登记 `serial_test`，可定位 pytest 收集入口 |
| `cases_pytest/test_h264_decode.py` | `TC_GUI_043` 所在方法有真实断言，调用 `_setup` 和 `_decode_ok`，检查 `T043_EXIT:0`、`T043_YUV:OK` |
| 同一文件的 `h264_config` | 从 `case_config.h264_dec` 读取并校验配置，支持 NFS、二进制、码流、工作目录和超时 |
| `conftest.py` | 从 `fw_pytest.conftest_base` 复用 fixture，项目补充 `case_config` 和自动 `device_reset` |
| `requirements.txt` | 声明 pytest、pytest-html、pyserial、PyYAML，实际安装版本另由执行环境取证 |
| `scripts/bootstrap.sh` | 声明同一 repo 工作区的四个工具包依赖及安装方式，本轮仅静态读取 |
| `README.md` 的“用例触发” | 声明 pytest 与 GTest 解耦，说明串口配置、日志输出和单节点调用参数 |
| `tools/test-fw-pytest/fw_pytest/conftest_base.py` | 位于相邻工具仓，静态重导出 options、fixtures 和 hooks，提供串口、NFS 和 target 入口 |

相邻 `test-fw-pytest` 读取时 HEAD 为 `904f2296681c0b88def9cf978e6323ec9a705c82`。它是单独的来源，不能用测试用例仓提交替代工具仓提交。`test-base-utils/base_utils/device/` 是包目录，后续执行需确认其中 `Target` 和 `reboot_and_wait` 的实际依赖。仓内声明不证明执行节点已安装工具包，也不证明设备在线。

## 交给 C09 的约束

- 沿用唯一 `TC_GUI_043`，先复用或有针对性地增强已有节点，避免生成同 ID 的第二份重复用例。
- 使用 `serial_command`、`serial_read_until`、`nfs_mount`、`clean_buffer`、`h264_config` 等实际 fixture，配置继续来自批准的 `--serial-config`。
- 原 `_setup` 清理命令和后续准备以分号分隔，`SETUP_EXIT:0` 不能证明旧 YUV 已清除。后续实现必须独立检查目标输出不存在，再开始解码，并将证据绑定本次运行。
- `T043_YUV:OK` 检查非空文件，不能单独证明内容正确或文件来自本次。首轮设计要求加入起跑前不存在与当次输出记录，不扩写为逐帧质量或性能验收。
- teardown 的设备复位异常必须保留失败证据，恢复状态确认后才释放板卡和串口。

## 验证等级与证据

| 等级 | 操作与验收 | 当前状态 |
|---|---|---|
| L0 | 设计及源用例契约、固定 ID、真实路径与静态 fixture/runner | 文档与契约已核验，C07 probe 结果独立登记 |
| L1 | 在受控输出目录对生成或修改代码做语法检查，记录字节哈希 | `NOT_RUN`，等待 C09 的实现产物 |
| L2 | 在具备已核定工具依赖的受控副本收集唯一 node ID，日志和缓存指向 run 目录 | `NOT_RUN`，等待依赖与收集环境 |
| L3 | 锁定 Build ID、板卡、串口、NFS、样例与码流哈希后实际执行 | `NOT_RUN`，等待正式设备批次 |

pytest 的 conftest 和 hooks 在收集阶段也会加载。C07 只解析源码和配置，L2 另按执行方案落实隔离输出与运行条件。不得用静态 AST 发现结果冒充 pytest 的实际收集结果。

已静态核对 `fw_pytest/hooks.py`：`pytest_configure` 会创建日志目录和报告目录。因此 L2、L3 还需显式设置 `--log-dir`、`FW_PYTEST_REPORT_DIR=<run-output>/reports` 和 `PYTHONDONTWRITEBYTECODE=1`，并关闭 pytest 缓存。仅加 `--collect-only` 不足以满足目标仓只读约束。

## 执行参数交接

后续执行器在批准的环境生成如下 argv，不通过 shell 字符串拼接。以下仅为计划，路径由当次执行配置补齐。

```json
[
  "<approved-python>", "-B", "-m", "pytest",
  "cases_pytest/test_h264_decode.py::TestH264DecodeSample1::test_01_baseline_decode_ok",
  "-m", "serial_test",
  "--serial-config", "<approved-config>",
  "--log-dir", "<run-output>/logs",
  "--junitxml", "<run-output>/TC_GUI_043.junit.xml",
  "-p", "no:cacheprovider"
]
```

运行证据至少保存 case ID、用例仓与四个工具仓版本、Build ID、环境指纹、样例和输入哈希、执行前输出状态、argv/cwd、起止时间、退出码、JUnit、setup/run/teardown 的串口片段以及产物大小。试跑结果不能仅从 pytest 进程退出 0 或文件存在推导。
