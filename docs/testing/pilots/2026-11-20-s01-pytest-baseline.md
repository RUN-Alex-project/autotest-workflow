# S01 试点需求基线｜H.264 Baseline 软解码

**试点用例 `TC_GUI_043`（P0）**。板端轻量解码样例接收一份 Baseline profile 裸码流，成功退出并生成非空 YUV 文件。

## 需求与版本

| 层级 | 标识与范围 |
|---|---|
| IR | `IR20260323001595` |
| SR | `HiAIoT_SolutionV100R001C00_SR_008`，【屏显】H264 解码需求 |
| AR | `SR008_AR003`，提供将 H.264 文件解码为 YUV 的样例，轻量样例支持 Baseline profile 和单参考帧 |
| 规格基线 | `SPC003B010`、`5.30 Beta`，工作表「全视图」第 41 行（SR）和第 44 行（AR，详情见 N44） |

原始工作簿 SHA-256 为 `f0627a823c56acdfe953a9161b0122052a4f952410314c686acf3adf00995204`。[SPC003B010 需求一张表.xlsx](<D:/jiangsongrun/Test/AI轻智能/SPC003B010/SPC003B010 需求一张表.xlsx>)

## 用例与环境

- 测试对象为 CV610 评估板上的 `sample_tinyh264_dec`。板端需进入可用的串口 Shell，挂载可读的 NFS，具备待测二进制、输入素材及可写且空间充足的工作目录。
- 目标仓 `test-cases-ai-light` 锁定 `39d3555490698cf3c43e8dc67d54e31743d6036a`。入口为 `cases_pytest/test_h264_decode.py::TestH264DecodeSample1::test_01_baseline_decode_ok`，使用 pytest 的 `serial_test` 标记。[用例源码](D:/jiangsongrun/Test/autotest-fresh-pull/ws-ai-light/test-cases-ai-light/cases_pytest/test_h264_decode.py:114)
- 配置段 `cases.h264_dec` 的 `baseline_h264` 选用 `FourPeople_1280x720_60_320x240_30fps_baseline.h264`，`work_dir` 默认 `/tmp`。用例通过 NFS 准备二进制，清理上一轮的 YUV 文件，再运行样例。[输入与运行配置](D:/jiangsongrun/Test/autotest-fresh-pull/ws-ai-light/test-cases-ai-light/config.yaml:98)

## 可观察验收

1. 准备过程返回 `SETUP_EXIT:0`，样例使用所选码流生成当次的 `out_043.yuv`。
2. 串口在配置的 `decode_timeout` 内返回 `T043_EXIT:0` 和 `T043_YUV:OK`，后者来自板端对文件非空的检查。后续执行记录关联用例 ID、固件和二进制版本、素材标识、板卡及原始串口日志。[判定实现](D:/jiangsongrun/Test/autotest-fresh-pull/ws-ai-light/test-cases-ai-light/cases_pytest/test_h264_decode.py:49)

**现场结果 `NOT_RUN`。** 本基线依据规格与用例源码。板端制品、素材和环境须在试跑时确认。逐帧内容正确性、`SR008_AR001` 的 320×240 @ 15 fps 资源门槛及其余 profile 留在试点范围外。
