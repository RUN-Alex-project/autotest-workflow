# SPC003B010 H.264 Baseline requirement

## Requirement baseline

| Level | Identifier / scope |
|---|---|
| IR | `IR20260323001595` |
| SR | `HiAIoT_SolutionV100R001C00_SR_008` - H.264 decode |
| AR | `SR008_AR003` - provide a lightweight sample that decodes H.264 input to YUV; the lightweight sample supports Baseline profile and one reference frame |
| Product baseline | `SPC003B010`, `5.30 Beta` |

## Pilot context

- Device class: CV610 evaluation board.
- Target object: `sample_tinyh264_dec`.
- Target repository: `test-cases-ai-light`.
- Target revision: `39d3555490698cf3c43e8dc67d54e31743d6036a`.
- Existing pytest node: `cases_pytest/test_h264_decode.py::TestH264DecodeSample1::test_01_baseline_decode_ok`.
- Test case ID: `TC_GUI_043`, priority P0.
- Input: `FourPeople_1280x720_60_320x240_30fps_baseline.h264`.
- Output: `out_043.yuv` in the configured board-side work directory, `/tmp` by default.
- Decode timeout: 60 seconds by default.

## Observable acceptance

1. The board test environment includes a usable serial shell, readable NFS, the target binary, the fixed input, and a writable work directory with enough space.
2. Preparation completes with `SETUP_EXIT:0`, and evidence records the target board, sample, input, repository revision, and actual configuration.
3. Before decoding starts, the named `out_043.yuv` for this run must be proven absent. A cleanup command by itself, wildcard removal, command echo, or a later non-empty check does not prove this prerequisite.
4. The sample decodes the fixed Baseline input to `out_043.yuv`.
5. The configured timeout receives execution-derived markers `T043_EXIT:0` and `T043_YUV:OK`.
6. The output file is non-empty and the evidence is bound to the same run.

## Boundaries

- This pilot does not cover `SR008_AR001` CPU/RAM/Flash thresholds.
- It does not establish frame-by-frame pixel correctness.
- It does not cover other H.264 profiles or broader media combinations.
- Do not execute a real device, serial command, NFS mount, or H.264 decode while producing or installing this design. L3 remains `NOT_RUN`.
