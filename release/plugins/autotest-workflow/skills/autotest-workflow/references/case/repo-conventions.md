# ws-ai-light 真实仓库约定（通用事实地基）

> 本文件是 autotest-case skill 的**通用**事实地基，**每次必读**。生成任何用例代码前先读本文件确定路由。
> **框架专属约定**（pytest 的 fixture/marker/惯用法、gtest 的基类/交叉编译/上板）**不在此重复**，按选定框架去读对应 template。
> 所有约定提炼自真实仓库 `ws-ai-light`，但仓库会持续演进。**每次调用都要重新定位并读取实时文件；与本参考或旧规划稿冲突时，一律以本次真实仓库为准**。
> 路径基准：`<ws>` 表示本次实际发现的工作区根。查找顺序为“用户给定路径 → 当前工作区内发现 → 存在性已验证的候选路径”，禁止把某个绝对路径写成永久事实。
>
> 目录：§1 仓库结构与职责 ｜ §2 禁硬编码原则（通用） ｜ §3 框架路由与对应 template ｜ §4 黄金样本索引

---

## 1. 仓库结构与职责

```
<ws>/
├── tools/                          # 测试框架（基础设施，绝不在此写用例）
│   ├── test-base-utils/            # base_utils：serial / config 等底层库
│   ├── test-fw-pytest/             # fw_pytest：pytest 公共 fixture / 插件 / HTML 报告
│   ├── test-fw-gtest/              # fw_gtest：EmbeddedTest 基类(cpp) + fw_gtest_driver(python，含 ontarget 上板)
│   └── test-platform-api/          # 测试平台 API
└── test-cases-ai-light/            # ★用例仓——所有用例写在这里
    ├── cases_pytest/               # pytest 用例（活，有样本）→ 见 pytest-template.md
    ├── cases_gtest/                # gtest C++ 用例 + CMakeLists（活，有样本）→ 见 gtest-template.md
    ├── [cases_uitest/]             # 可选；可能不存在或为空，使用前实时检查框架和样本
    ├── [cases_hypium/]             # 可选；可能不存在或为空，使用前实时检查框架和样本
    ├── conftest.py                 # from fw_pytest.conftest_base import * + case_config / device_reset
    ├── config.yaml                 # 串口/日志/用例环境配置；本地用 config.local.yaml 覆盖
    ├── pytest.ini
    ├── CMakeLists.txt              # 顶层 CMake（已 add_subdirectory ../tools/test-fw-gtest/cpp 与 cases_gtest）
    └── scripts/{bootstrap.sh,build-gtest.sh}
```

**用例只写进 `test-cases-ai-light/cases_<framework>/`，绝不改 `tools/` 下的框架仓。**

---

## 2. 禁硬编码原则（通用，所有框架共守）

环境相关值（串口、IP、路径、凭据、文件名、分辨率等）**一律不写进源码字面量**。各框架的承载方式不同：

- **pytest**：放 `config.yaml` 的 `cases.<seg>` 段，用例经 `case_config['<seg>']` 读；`config.local.yaml` 覆盖（不提交 Git）。机制与字段校验详见 **pytest-template.md**。
- **gtest**：用例逻辑是 C++，环境值多由 `fw_gtest_driver.ontarget` 的现场默认参数 + CMake `LIBS` 承载，一般不入 `config.yaml`。详见 **gtest-template.md**。

缺具体值用占位或标 `[待补充]`；**凭据绝不写真实值**。

---

## 3. 框架路由与对应 template（判定后按需读其一）

**框架判定规则（唯一权威）见 [`case-intake.md §0`](case-intake.md)**；本表只给"判定后读哪个 template"的路由落点，不重述判定规则：

| 路径 | 必读 template |
|------|--------------|
| **pytest 串口（主线）** | **`pytest-template.md`**（fixture 清单 / marker / pytest.ini / config.yaml cases段 / 串口惯用法 / 骨架 / 铁律 / 自检） |
| **gtest 上板** | **`gtest-template.md`**（EmbeddedTest / CMake 登记 / 交叉编译 / ontarget 上板 / 成熟度提示 / 铁律 / 自检） |
| 纯 UI / 视觉 | 先检查实时仓库；若无框架和黄金样本，诚实说明无法落地，不硬造（见 `case-intake.md §0`） |

> **硬规则**：选定框架后**必须先读对应 template 再生成代码**——该框架的专属铁律与自检清单都在 template 里，不读不写。

---

## 4. 黄金样本索引（生成代码时对照风格）

- **pytest**：优先在目标模块旁选择最近更新且能收集的 1-2 个用例；`cases_pytest/test_wifi_setup.py`、`test_yuv_detect.py` 仅作历史索引。
- **gtest**：优先读取实时 `cases_gtest/CMakeLists.txt` 和同组件用例；`audio_interface_test.cpp` + `media_fixture.h` 仅作已验证风格参考。上板编排读取实时 `fw_gtest_driver/ontarget.py` 与 README。
- **uitest / hypium**：目录、框架和样本存在性必须实时确认；没有证据时不生成 UI 自动化代码。
