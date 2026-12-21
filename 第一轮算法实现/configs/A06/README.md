# configs/A06 — IMU 姿态与重力轨迹（第 5 批）

`orientation.v1.json` 是 `smartmuscle.orientation` 的**版本化示例配置**：
`config_version = A06-CFG-B5-R1`，`status = example_default_unfrozen`。每个数值带
`unit / source / validation_status`；没有任何一项在真机/独立实测上冻结。

- 载入：`from smartmuscle.orientation import load_config; cfg = load_config()`
- 测试与实验只通过 `config=mapping` 或 `merge_config(...)` 覆盖，不改预测代码里的数字。
- 时间单位 `ms` 为会话毫秒；`timing.sample_period_ms` 默认 10 ms（100 Hz，SMB1
  协议 v0.4 §2.2 标称）；`dt_s` 由相邻样本次会话时间差换算，不是写死。
- `geometry.body_upper_arm_axis = [0,0,1]` 是 **A06 假设**：A04 `body_frame`
  的 +Z 指向肩端（上臂长轴）。A04 的 `posture_constraints.body_frame` 由调用方
  命名；接入时请确认与 A04 的 body 坐标系一致，否则只使用传感器坐标系量。
- `vqf` 可选依赖**未安装**；本文件不改变这一点。`vqf_availability()` 会返回
  `available=False, reason='vqf_backend_unavailable'`，`update_imu` 仍给出加速度计
  重力参考（`mode='gravity_reference'`），不冒充 VQF 姿态。
- 复判默认策略在代码中（`policy=None` → 保留初始类别）；本目录**没有**冻结的
  复判规则/正增益报告。`experiments/A06/historical_gain_report.json` 记录了同折
  同段的负增益评估，因此不允许开启覆盖。

修改任何阈值请新建配置文件版本（例如 `orientation.v2.json`）并在交接单记录，
不要改共享运行配置 `configs/runtime/`（A00 独占）。
