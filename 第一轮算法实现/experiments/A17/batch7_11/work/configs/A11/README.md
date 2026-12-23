# A11 参数版本

第五批当前配置是 `phase.v2.json`：`A11-CFG-B5-R1` / `A11-B5-R1`，默认配置在
`smartmuscle.phase.PhaseConfig` 中同值镜像。`phase.v1.json` 仅保留为
`A11-CFG-B4-R1` 第四批历史快照，不再是 `load_config()` 的默认版本。
`load_config()` 只读本地 JSON，版本字段不符会拒绝，不会静默取另一份配置。

- `historical_replication_fixed`：直接来自 `复算举起下放分界.py` 与
  `优先级评估/复算组合.py`，用于 3,106 段单换向复现，不应为成绩调参。
- `frozen_by_input_contract`：输入契约中的 100 Hz IMU / 50 Hz FLEX 原生网格。
- `example_not_frozen` / `design_example_not_independently_validated`：本批扩展
  路线的项目提案（扩展窗、方向持续、高位平台、门控、误差预算）。**没有独立实测
  或四阶段参考标签，不能称为冻结阈值或校准置信度。**
- `reserved_not_validated`：A13 肘角保持形态的预留设置，本批未作为确认依据。
- 第五批新增 `elbow_max_gap_ms=250.0`：来源 A13-CFG-B5-R1 `max_gap_ms`，
  用作 A11 肘角可见连续段的长间隙切分门限；仍为 `example_not_frozen`。

`boundary_error_ms=35.0` 是 70 ms 平滑核的一半支撑宽度的保守预算，
`vision_boundary_error_ms=20.0` 是合成视频帧步长的项目预算；二者都不是统计置信区间。
真实任务的误差分布、平台阈值和轴退化门限需独立数据复评。默认 A11 不修改任何
A00 `configs/runtime/` 组合。
