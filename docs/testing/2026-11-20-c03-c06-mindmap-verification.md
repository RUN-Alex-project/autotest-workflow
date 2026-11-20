# 11 月 20 日脑图验收记录

实现工作树基线 HEAD 为 `f4a824cb766fcf2d020ef7c6058bc73cae12a0c5`，读取使用上一批已验收的 C02 实现。固定试点输入为 `SR008_AR003 → TC_GUI_043`。

| 阶段 | 本轮结论 | 证据 |
|---|---|---|
| C03 Zen | 通过 | 单格式生成和回读均退出 0。用例字段、路由、源用例 SHA-256 和 draft 上下文一致。 |
| C04 Legacy | 通过 | 用同一输入独立生成和回读，字段与冻结用例一致，语义比较退出 0。 |
| C05 语义比对 | 通过 | 已修复 `context_equal` 误报。新增 7 项独立回归验证用例差异、上下文差异、混合差异和规范化，脑图非浏览器全组 28 项通过。 |
| C06 离线 HTML | 通过 | 空可选详情章节已修复。SE 独立复验完整脑图 30 项通过，真实试点桌面和移动截图、深链接及零外部请求均已核对。 |

## 定向运行

```powershell
& .venv/Scripts/python.exe -B -m pytest tests/mindmap -m 'not playwright' -q -p no:cacheprovider --tb=short
```

退出 0，21 项通过，2 项浏览器用例未选中。覆盖归档防护、人机注释冲突、重复用例 ID、布局修改、语义差异及 HTML 转义和静态资源边界。[JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/mindmap-projections/static-baseline.xml)

同一份试点设计产物分开运行 `render_mindmap.py --formats zen`、`--formats legacy` 和 `--formats html`。两份 XMind 独立回读后，与原设计进行语义比较。两次正向比较均退出 0。导出和回读产物绑定同一 `test_cases.yaml` 的字节哈希，draft 门禁标志保持为 false。[投影清单与执行结果](../../.hi-super-dev/sdd/evidence/2026-11-20/h264-pilot/projections.json)

仅修改 `actions[0]` 或 `success_criteria[0]` 时，差异精确指向相应字段。增删用例分别定位新增与删除 ID。早先 C05 的诊断字段问题来自错误响应以整体相等结果计算 `context_equal`，因此用例差异本身就会把它置为 false。[原始探针结果](../../.hi-super-dev/sdd/evidence/2026-11-20/h264-pilot/semantic-drift-verification.json)

### C05 追加修复与独立验收

开发子 Agent 显式请求 `ccs-api/deepseek-v4.1-flash`、`reasoning_effort=max`，只改语义比较 CLI。错误响应现在使用已有 `normalize_context_for_compare` 比较两个文档上下文，与主体 diff 的规范化规则一致。[实现](../../autotest_workflow/cli/compare_case_semantics.py#L395)

独立测试新增 `test_context_diagnostics.py`，覆盖操作、预期、新增、删除、仅上下文、上下文加用例以及 NFC/换行/尾空白规范化。SE 复验 schema 与上下文小组 17 项通过，随后运行全部非浏览器脑图检查：

```powershell
& .venv/Scripts/python.exe -B -m pytest tests/mindmap -m 'not playwright' -q -p no:cacheprovider --tb=short --junitxml=.hi-super-dev/sdd/evidence/2026-11-20/c05/mindmap-final.xml
```

退出 0，28 项通过，2 项浏览器用例未选中。此次 C05 的差异字段、退出码和上下文诊断验收通过。C06 浏览器项仍为 `NOT_RUN`，不计入此结论。[追加 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c05/mindmap-final.xml) · [独立测试](../../tests/mindmap/test_context_diagnostics.py)

## 浏览器验证阻塞

为 C06 使用工作流虚拟环境执行 `python -m playwright install chromium`。仓库锁定 Playwright 1.65.2，安装器从 Playwright 下载地址获取了 Chrome for Testing 159.0.8154.6（构建 1255）。缓存指定在 `%LOCALAPPDATA%\autotest-workflow-playwright`。

安全软件提示隔离其中的 `chromium-1255\chrome-win64\chrome.dll`。核查时安装命令已经结束，DLL 在原路径已不存在，缓存相关进程为 0。本轮未启动该浏览器。当前记录仅证明检测和隔离，威胁名称及判定原因待防护日志确认。保留隔离状态和两项浏览器用例的未执行记录。

### C06 本机浏览器复验与失败定位

不重复下载被隔离的浏览器，也不修改杀毒配置。改用
`C:\Program Files\Google\Chrome\Application\chrome.exe`，文件版本
`157.0.8103.80`，Authenticode 状态为 `Valid`，签名者为 Google LLC。
测试通过 `AUTOTEST_BROWSER_EXECUTABLE` 显式选择该浏览器。

桌面 `1440x1000` 与移动 `390x844` 两项均真实启动浏览器并进入离线 HTML，
但在点击用例后失败，URL 未出现预期的 `#case=TC-MIND-001`。
[首次本机浏览器 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c06/system-chrome-junit.xml)

进一步诊断在点击时捕获：

```text
Failed to execute 'appendChild' on 'Node': parameter 1 is not of type 'Node'.
```

`listSection`/`textSection` 对缺少的可选内容返回 `null`，`renderDetail`
却直接把它传给 `appendChild`，导致点击处理器在 hash 更新前中止。
同一页面的独立 `history.replaceState` 与 `location.hash` 探针均可更新 URL，
因此不更改既有 hash 契约。生产修复和独立深链接复验尚未完成，C06 当前
为 **FAIL / 待修复**，不是 `NOT_RUN` 或通过。

本轮非浏览器脑图回归为 28 通过、2 项浏览器用例未选中。
[非浏览器 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c06/non-browser-pre-fix-junit.xml)

### C06 修复后 SE 验收

生产修复仅让 `renderDetail` 通过 `appendDetailSection` 插入非空章节，
没有改变 `history.replaceState` 或初始 hash 解析。独立测试同时验证点击后
无页面异常，以及 reload 后 hash、详情文本和 selected 状态保持一致。

```powershell
$env:AUTOTEST_BROWSER_EXECUTABLE = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
& .venv/Scripts/python.exe -B -m pytest tests/mindmap -q -p no:cacheprovider -o junit_family=legacy --tb=short
```

SE 最终结果为 **30 项通过，0 失败**。
[完整 JUnit](../../.hi-super-dev/sdd/evidence/2026-11-20/c06/mindmap-full-se-final.xml)

真实 `TC_GUI_043` 设计另行生成 HTML，并在桌面 `1440x1000`、移动
`390x844` 下点击和 reload。两种视口均恢复相同详情，URL 保留
`#case=TC_GUI_043`，无横向溢出、页面异常或外部请求。截图已逐张检查：
[桌面](../../.hi-super-dev/sdd/evidence/2026-11-20/c06/pilot-final/pilot-desktop.png) ·
[移动](../../.hi-super-dev/sdd/evidence/2026-11-20/c06/pilot-final/pilot-mobile.png)

最终试点 HTML 已用修复后的模板重新生成，SHA-256 为
`bde8e6bba8caea442dc45e2cc9ab8d11b8c8219034991e6ad53b4ced01fbe6c7`。
[交付 HTML](pilots/h264-baseline/projections/html/test_cases.html)

本轮使用本机 Chrome `157.0.8103.80`，Authenticode 为 `Valid`，签名者为
Google LLC。未重复下载 Chromium、未恢复隔离 DLL、未改变杀毒配置。
响应式 viewport 不等同于物理移动设备测试；draft 状态和业务设备
`NOT_RUN` 边界不变。
