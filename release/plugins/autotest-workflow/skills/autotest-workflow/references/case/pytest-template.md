# pytest 串口用例：规范 + 事实 + 模板（自包含）

> 适用：`test-cases-ai-light/cases_pytest/` 下的串口用例。先读 [repo-conventions.md](repo-conventions.md) 的通用部分。
> 本文件是 **pytest 路径的唯一权威来源**——fixture / marker / pytest.ini / 串口惯用法 / 铁律 / 模板 / 自检全在这里，读它就够，不依赖别处。
> 黄金样本：`cases_pytest/test_wifi_setup.py`、`test_yuv_detect.py`，生成代码必须与其风格一致。
>
> 目录：§0 pytest 铁律 + 常见翻车 ｜ §1 可用 fixture 全清单 ｜ §2 marker ｜ §3 pytest.ini ｜ §4 文件骨架 ｜ §5 各段填写规则 ｜ §6 前置环境操作入例判定 ｜ §7 串口惯用法 + 可复用片段 ｜ §8 config.yaml 的 cases 段 ｜ §9 触发与报告 ｜ §10 自检清单

---

## 0. pytest 铁律（必守）+ 常见翻车

**铁律：**
1. **marker 以实时 `pytest.ini` 为准**：串口类用例必须包含类级 `@pytest.mark.serial_test`；其他 marker 只在当前仓库已注册且语义匹配时添加，禁止从旧规划稿照抄。
2. **fixture 白名单**：只用 §1 清单里的 fixture，按需注入，**不自造同名、不重定义**。
3. **不写设备复位**：reboot/复位由 `device_reset`（autouse）兜底，用例内不重复写——除非"重启本身就是被测动作"（如测启动耗时），此时用例内主动 reboot 是测试步骤、收尾还原仍交给 autouse，并在注释写清区分。
4. **docstring 叙述式**：写端到端流程 + 独立性；**不用** `@用例编号/@步骤/@预期` 标签格式。
5. **环境值有界**：新生成用例的外部环境值走 `<seg>_config[...]`、放 `config.yaml` 的 `cases.<seg>`（§8）。`implement` 修改现有节点时，不得仅因配置化新增键或 fixture 必填字段；现有 case-specific 文件名、路径、标记等字面量按既有实现证据处理。
6. **前置环境操作要入例**：可命令化、每次执行都依赖的准备（NFS 挂载、写配置等）写进用例体（§6）。

**⚠️ 常见翻车（现象 → 修复）：**

| 翻车 | 现象 | 修复 |
|------|------|------|
| 新生成用例的环境值写进 `.py` | 换环境就改源码 | 走 `<seg>_config[...]`，值放 `cases.<seg>`；已有选中节点不得仅为外移 case-specific 字面量而扩围 |
| 单次 `serial_read` 判 `EXIT:0` | 回显被拆成两段 chunk、误判失败 | `_read_until_match` 轮询累积 + 正则，配 `; echo TAG_EXIT:$?` 哨兵（§7） |
| 假定"已挂载/已就绪" | CI 拿到干净板子跑不通 | 可命令化前置写进用例体（§6） |
| 自己写 `reboot` | 与 `device_reset` autouse 冲突、双重重启 | 删掉，交给 autouse（除非重启即被测动作） |

---

## 1. 可用 fixture 全清单

用例仓 `conftest.py` 通过 `from fw_pytest.conftest_base import *` 引入以下 fixture（定义见 `tools/test-fw-pytest/fw_pytest/conftest_base.py`）。**直接按需注入参数即可**：

| fixture | scope | 作用 | 用法 |
|---------|-------|------|------|
| `serial` | session | 串口连接单例（整会话只连一次） | 一般不直接用，被下面几个封装 |
| `serial_command` | function | 发命令：`serial_command(cmd, timeout=2.0, record=True)` | `serial_command("ls /\r\n", timeout=2.0)` |
| `serial_read` | function | 读缓冲：`serial_read(timeout=2.0) -> str` | `resp = serial_read(timeout=3.0)` |
| `serial_wait` | function | 等模式：`serial_wait(pattern, timeout=5.0, raise_on_timeout=False) -> bool` | `serial_wait('packet loss', timeout=15.0, raise_on_timeout=False)` |
| `clean_buffer` | function | 清空缓冲后 `yield serial` | 注入即清；也可 `clean_buffer.clear_buffer()` |
| `config` | session | `ConfigManager` 实例 | 多由 `case_config` 间接使用 |
| `logger` | session | `SerialLogger`（TX/RX/EVENT/ERROR 落日志） | 框架自动用，用例一般不碰 |
| `monitor` | session | `SerialMonitor`（健康/统计），`--no-monitor` 关闭 | 框架自动用 |
| `serial_stats` | function | `monitor.stats` 或 None | 需要统计时注入 |

### 用例仓自定义 fixture（`test-cases-ai-light/conftest.py`）

| fixture | scope | 作用 |
|---------|-------|------|
| `case_config` | session | 暴露 `config.yaml` 的 `cases` 段；用例用 `case_config['<seg>']` 取环境值。支持 `--device-ip` 自动注入含 `device_ip` 字段的子配置 |
| `device_reset` | function, **autouse** | 每条用例**结束后自动**执行：`Ctrl+C` → `reboot` → 等 `Welcome to Linux`(≤90s) → 等 `Link is Up`(≤15s) → `sleep 10`。**用例不要自己写设备复位/重启**——已统一兜底 |

---

## 2. marker（实时仓库优先）

生成前必须读取 `<ws>/test-cases-ai-light/pytest.ini`。下表是 2026-06-27 仓库快照，用于理解语义，不是永久白名单：

| marker | 注册位置 | 含义 |
|--------|----------|------|
| `serial_test` | `pytest.ini` + `conftest_base.pytest_configure` | 需要真实串口设备的测试。**串口类用例必标**（类级 `@pytest.mark.serial_test`）|
| `slow` | `conftest_base.pytest_configure` | 耗时较长 |
| `stress` | `conftest_base.pytest_configure` | 压力测试 |
| `img_base` | `pytest.ini` | 基线镜像用例；pipeline-runner 可按镜像过滤 |
| `img_variant` | `pytest.ini` | 变体镜像用例；pipeline-runner 可按镜像过滤 |

> `smoke/function/exception` 等旧 marker 只有在本次实时 `pytest.ini` 已注册时才能使用。不要修改 Skill 静态文档来绕过未注册 marker；先确认仓库约定。

---

## 3. pytest.ini

```ini
[pytest]
testpaths = cases_pytest
python_files = test_*.py
python_classes = Test*
python_functions = test_*
addopts = -v
log_cli = true
log_cli_level = INFO
markers =
    serial_test: 涉及真实串口设备的测试
    slow: 耗时较长的测试
    stress: 压力/老化测试
    img_base: 基线镜像用例（pipeline-runner --markers 按镜像过滤）
    img_variant: 变体镜像用例（pipeline-runner --markers 按镜像过滤）
```

约束：文件名 `test_*.py`、类名 `Test*`、方法名 `test_*`。

---

## 4. 文件骨架（固定结构，按段填充）

```python
#!/usr/bin/env python3
"""
<用例标题：一句话说明测什么>
<可选第二行：端到端流程简述>

环境配置（<列出关键环境项，如 IP / 路径 / 凭据 / 文件名>）由 config.yaml 的
cases.<seg> 段提供，config.local.yaml 覆盖即可适配新环境，不在本文件硬编码。
"""
import re
import time
from typing import Any, Callable, Dict

import pytest


# ---- helpers ----------------------------------------------------------
def _do_step(serial_command: Callable, serial_read: Callable, ...) -> None:
    """<这一步做什么>"""
    serial_command("<shell 命令>\r\n", timeout=<秒>)
    resp = serial_read(timeout=<秒>)
    assert "<期望>" in resp, f"<失败说明>，设备响应：{resp}"


# ---- fixtures ---------------------------------------------------------
@pytest.fixture(scope="class")
def <seg>_config(case_config: Dict[str, Any]) -> Dict[str, str]:
    """从 config.yaml/cases.<seg> 读用例参数 + 校验必填字段"""
    cfg = case_config.get('<seg>', {})
    required = ('<key1>', '<key2>')                      # 该用例需要的环境字段
    missing = [k for k in required if k not in cfg]
    if missing:
        raise pytest.UsageError(
            f"config.yaml `cases.<seg>` 缺字段：{missing}；参见仓内 README"
        )
    return cfg


# ---- tests ------------------------------------------------------------
@pytest.mark.serial_test
class Test<Xxx>:
    """<类级说明：本类验证什么>"""

    def test_<NN>_<desc>(self, serial_command, serial_read, serial_wait,
                         clean_buffer, <seg>_config):
        """<叙述式 docstring：端到端流程 step→step；并说明本用例独立可单跑>"""
        # 取配置（禁止把下面的值写成字面量）
        v1 = <seg>_config['<key1>']

        clean_buffer.clear_buffer()                      # 进关键步骤前清缓冲

        # Step1 <做什么>
        serial_command(f"<cmd> {v1}\r\n", timeout=2.0)
        resp = serial_read(timeout=3.0)
        assert "<期望>" in resp, f"[Step1] <失败说明>：{resp}"

        # Step2 <做什么> —— 带退出码哨兵 + 轮询累积判定
        # （_read_until_match 为模块级 helper，定义见 §7「可复用片段」，须随用例一起落地）
        serial_command("<cmd>; echo STEP2_EXIT:$?\r\n", timeout=2.0)
        ok, out = _read_until_match(serial_read, r'STEP2_EXIT:\d+', timeout=30.0)
        assert ok and 'STEP2_EXIT:0' in out, f"[Step2] 执行失败：{out[-400:]}"
```

---

## 5. 各段填写规则

| 段 | 规则 |
|----|------|
| **shebang + 模块 docstring** | 第一行固定 `#!/usr/bin/env python3`；docstring 写"测什么"+"配置来自 cases.<seg>，不硬编码"声明 |
| **import** | 固定 `re` / `time` / `typing` + `pytest`；不引第三方设备库（串口交互全走注入的 fixture） |
| **helpers** | 新生成用例的多步骤或确需复用逻辑可抽成模块级私有函数；`implement` 的 case-local 缺口内联在选中方法体，不新增共享 helper |
| **config fixture** | 命名 `<seg>_config`，`scope="class"`，从 `case_config.get('<seg>', {})` 读，校验 `required` 字段，缺则 `raise pytest.UsageError(...)` |
| **类** | `@pytest.mark.serial_test` + `class Test<Xxx>:`（`Test` 开头）；类 docstring 说明验证范围 |
| **方法** | `def test_<NN>_<desc>(self, ...)`，`NN` 两位序号体现执行顺序；注入所需 fixture |
| **方法 docstring** | **叙述式**，写端到端流程（"清理 → 配置 → 验证 → 启动 → 校验"）和独立性（"内部完成 setup，可单独 -k 运行"）。**不要用 `@用例编号/@步骤/@预期` 标签格式** |
| **断言** | `assert cond, f"[StepN] 原因：{resp}"`；分支多时用 `pytest.fail(f"...：{tail}")` |

---

## 6. 前置环境操作：写进用例体，还是算外部前置？

iteration-1 评测暴露的常见误区：把"NFS 挂载"等环境准备当成"已就绪的前置"而没写进用例。判断标准——

| 准备操作 | 处理 |
|----------|------|
| NFS 挂载、写配置文件、起服务、设环境变量、`cd` 到工作目录等**可用串口命令完成、且每次执行都依赖**的操作 | **写进用例体**（放在断言步骤前），参考黄金样本 `test_yuv_detect.py` 把 `mount -t nfs ...` 串进命令链 |
| 烧录镜像、接线、插 USB Hub、上电等**一次性硬件准备** | 算**外部前置**，不写进用例；在模块/方法 docstring 里点出依赖即可 |

**为什么**：CI 里用例要能"拿到一块干净启动的板子就自己跑通"。把可命令化的准备写进用例 → 用例可独立单跑、不依赖上一条用例的残留状态（与黄金样本"幂等、可单跑"一致）。挂载这类操作建议带幂等处理（先 `umount -l` 再 `mount`）和失败兜底。

---

## 7. 串口惯用法（从真实用例提炼，必守）+ 可复用片段

1. **命令结尾**：发送的命令字符串以 `\r\n` 结尾，如 `serial_command("cat /etc/x\r\n", timeout=2.0)`。
2. **读法**：`serial_command(...)` 后用 `serial_read(timeout=)` 取回显，或 `serial_wait(pattern, timeout=, raise_on_timeout=False)` 等待关键字。
3. **哨兵 + 防 chunk 竞态**：判断命令成败用退出码哨兵 `; echo XXX_EXIT:$?\r\n`，再用"轮询累积 + 正则"读取（单次 `serial_read` 可能把 `EXIT:0` 拆成两段）。
4. **终端规范化**（命令易受提示符状态干扰时）：先 `stty erase '^?'` / `stty kill '^U'`。
5. **清缓冲**：进入关键步骤前 `clean_buffer.clear_buffer()`，避免读到上一步残留。
6. **断言**：`assert cond, f"[StepN] 原因：{resp}"`，失败消息带步骤号 + 中文说明 + 设备响应片段；复杂分支用 `pytest.fail(f"...：{tail}")`。
7. **独立可单跑**：每条用例自包含 setup（不依赖前一条用例的残留状态），可被 `-k` 单独运行。
8. **凭据安全字符**：写入设备的凭据若含 `'`、换行、`|` 等会破坏 shell/sed 的字符，需先校验并报错（参考 `test_wifi_setup.py` 的 `_validate_credential`）。

**轮询累积读取（防 chunk 竞态，几乎必用）：**
```python
def _read_until_match(serial_read: Callable, pattern: str, timeout: float = 10.0):
    """轮询 serial_read 累积输出，直到正则命中或超时。"""
    deadline = time.time() + timeout
    collected = ""
    rx = re.compile(pattern)
    while time.time() < deadline:
        collected += serial_read(timeout=0.5)
        if rx.search(collected):
            return True, collected
    return False, collected
```

**终端规范化（命令受提示符状态干扰时）：**
```python
def _stty_normalize(serial_command: Callable, serial_read: Callable) -> None:
    serial_command("stty erase '^?'\r\n", timeout=2.0); serial_read(timeout=1.0)
    serial_command("stty kill '^U'\r\n", timeout=2.0);  serial_read(timeout=1.0)
```

**等待带哨兵的命令结束：** 命令尾追加 `; echo <TAG>_EXIT:$?\r\n`，再 `_read_until_match(serial_read, r'<TAG>_EXIT:\d+', timeout=...)`，判 `'<TAG>_EXIT:0' in out`。

---

## 8. 配套产出：config.yaml 的 cases 段

`config.yaml` 顶层段：`serial` / `buffer` / `logging` / `testing` / `commands` / `patterns` / `cases`。新生成用例在 `cases:` 下追加子段，键名 = 用例的 `<seg>`，字段 = `required` 列表里的项。外部环境相关值放这里；不得把现有选中节点的 case-specific 字面量仅当作配置缺口：

```yaml
cases:
  <seg>:
    <key1>: <示意值，真实值由用户填/在 config.local.yaml 覆盖>
    <key2>: <示意值>
```

> 凭据等敏感值用占位（如 `<在 config.local.yaml 覆盖>`）或标 `[待补充]`，不要在生成物里写死真实密码。

---

## 9. 触发与报告

```bash
# 单条（现场把 COMxx 换成实际串口，如 COM11）
pytest cases_pytest/test_<file>.py::Test<Xxx>::test_<NN>_<desc> --serial-port=COM11
# 整文件 / 整目录
pytest cases_pytest/test_<file>.py --serial-port=COM11
pytest cases_pytest/ --serial-port=COM11
# 收集不跑（无设备做 L2 校验）
pytest cases_pytest/<file>.py --collect-only -q
```

常用参数：`--serial-baudrate` / `--serial-config=other.yaml` / `--log-dir` / `--no-monitor` / `-k <expr>` / `-m serial_test` / `-x` / `--lf`。
报告：`pytest.ini` 默认出 HTML；conftest 另在 `reports/` 生成 `test_report_*.html` + `test_results_*.json`。

---

## 10. 自检（生成后逐条核对）

- [ ] 文件名 `test_*.py`、类 `Test*`、方法 `test_*`（被 pytest 收集）
- [ ] 串口类标了 `@pytest.mark.serial_test`；所有附加 marker 都已在实时 `pytest.ini` 注册
- [ ] 新生成用例的外部环境值来自 `<seg>_config`，源码内无硬编码凭据；`implement` 未仅为配置化外移既有 case-specific 字面量
- [ ] 注入的 fixture 都是 §1 清单里的，无自造同名 fixture
- [ ] 没有自己写 reboot/设备复位（交给 `device_reset` autouse）——除非"重启本身就是被测动作"
- [ ] 前置环境准备（挂载/写配置等可命令化的）已写进用例体，未假定"已就绪"；纯硬件准备才留作外部前置（§6）
- [ ] 断言带 `[StepN]` + 中文上下文消息
- [ ] docstring 是叙述式，且说明可独立单跑
- [ ] 已给出配套 `cases.<seg>` 片段和触发命令 `pytest cases_pytest/<file>.py --serial-port=COMxx`
