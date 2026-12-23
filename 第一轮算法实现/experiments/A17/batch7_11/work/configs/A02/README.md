# configs/A02 — A02 数据接入与时钟同步的版本化参数

本目录只归 A02；不修改 `configs/runtime/`（A00 独占）或其它角色配置。

- [`acquisition.json`](acquisition.json)：`A02-B2-R1` 的 `IngestConfig` 示例默认值。
  其中 `warmup_ms=1000.0 ms`、`reorder_window_blocks=4`、`t0_tolerance_us=1000`
  都只是**示例、未验证**；`box_ms=100.0 ms` 来自冻结的任务书 / A01 §4.3 的
  100 ms 半开箱语义。SMB1 版本/CRC/采样率/换算常数是已冻结协议值，
  不随本文件调整。
- 代码里的 `IngestConfig()` 默认与 `acquisition.json` 的四个 `value` 一致；
  调用方若需要其它值，显式构造 `IngestConfig(...)` 传给
  `IngestState(...)` 或 `load_session(..., config=...)`。修改 JSON 不会隐式
  生效（没有全局可变配置）。
- `warmup_ms` 不是滤波器经标定的稳定时间；它只决定缺口/重启后样本的
  `warmup` 布尔掩码与 `ResetNotice.warmup_until_ms`。任何真实滤波器的
  稳定时长须由该滤波器负责人给出来源与验证状态。
