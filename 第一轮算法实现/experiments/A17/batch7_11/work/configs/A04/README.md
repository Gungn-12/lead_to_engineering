# configs/A04 · 佩戴校准与柔性形变参数

`calibration.json` 是 **A04-CFG-B3-R1** 的**示例默认、未冻结**参数。
来源：任务书 v0.4 第 3.1/3.4 节的定性公式与工程占位；
**没有**任何数字在真实重戴/标准试做/顶端停顿数据上验证过，也没有来自 A05/A08
训练侧的阈值。修改必须发新 `config_version`，不要写死到预测逻辑。

- 读取：`smartmuscle.calibration.load_config()`（从 E 读本文件）或
  `load_config(path)`；代码内嵌 `DEFAULT_CONFIG` 与文件一致（A04 测试有对拍）。
- 覆盖：`merge_config(default_config(), flex__release_depth_min=0.6)` 或
  `calibrate(..., config=...)` / `analyze_flex(..., config=...)`。
- `resolve_config(None)` 会读磁盘上的本文件；测试/回放建议显式传 config。

## calibration

| 键 | 值 | 单位/含义 | 来源与状态 |
|---|---:|---|---|
| `rest_min_duration_ms` | 3000 | 静息最短窗（任务书 3–5 s） | 任务书 §3.1，示例默认 |
| `rest_min_samples_per_channel` | 8 | 每通道最少样本 | 工程默认，未验证 |
| `gap_factor` | 3.0 | gap > factor × 通道中位采样间隔 → `rest_gap` | 工程默认 |
| `max_gap_fraction` | 0.0 | 允许覆盖缺失比例（0=完全不缺） | 工程默认 |
| `rest_gyro_motion_norm_rad_s` | 0.05 | 陀螺 norm 的 p95 阈值 | 工程默认，未实测 |
| `rest_emg_activity_ratio_max` | 4.0 | 200 ms 箱 RMS max/median 阈值 | 工程默认，未实测 |
| `rest_emg_activity_bin_ms` | 200 | EMG 活性箱宽 | 工程默认 |
| `rest_flex_drift_sigma_k` | 4.0 | 首/末四分位 FLEX 中位差阈值（×σ） | 工程默认 |
| `flatline_unique_max` | 1 | 唯一值 ≤ 1 → flatline | 工程默认 |
| `trials_min` | 3 | 标准试做最少次数 | 任务书 §3.1 |
| `trial_loading_min_samples` | 3 | loading 区间最少样本 | 工程默认 |
| `trial_loading_sign_consistency_min` | 0.6 | loading 内与主方向同号且幅度 ≥ 0.5ε 的比例 | 工程默认 |
| `trial_amplitude_sigma_k` | 3.0 | 试做变幅需 ≥ k×σ_FLEX | 任务书 3σ 思路 |
| `trial_amplitude_consistency_cv_max` | 0.5 | 三次试做变幅 CV 上限 | 工程默认 |
| `mount_axis_consistency_min` | 0.7 | 试做主轴平均一致性 | 工程默认 |
| `rotation_orthogonality_tol` | 1e-5 | R 正交/行列式容差 | 工程默认 |
| `emg_ref_percentiles` | [50,90] | 试做 loading 期 EMG 相对静息均值绝对偏差的分位 | 任务书 §3.1 的“如 P50,P90” |

## flex（算法 05）

| 键 | 值 | 含义 |
|---|---:|---|
| `nominal_fs_hz` | 50.0 | FLEX 标称采样率，仅用于 quality 的覆盖率 |
| `low_snr_sigma_k` | 3.0 | 噪声下限 `ε = max(k·σ_FLEX, min_delta)` |
| `low_snr_min_delta_adc` | 0.0 | 噪声下限的绝对底 |
| `release_depth_min` | 0.5 | `D_rel ≥ 0.5` 进入回落/释放分支 |
| `top_hold_depth_max` | 0.3 | `D_rel ≤ 0.3` 且平台够长 → top_hold |
| `plateau_ratio` | 0.85 | 高位平台判定：`ΔF ≥ 0.85·ΔF_peak` |
| `top_hold_min_dwell_ms` | 150.0 | 高位平台最短驻留 |
| `low_band_frac` | 0.15 | 谷底低位带宽度：`valley + 0.15·(peak−valley)` |
| `valley_dwell_min_ms` | 0.0 | 临时关闭；未验证前的占位 |
| `reload_min_rise_ratio` | 0.25 | 再加载上升 ≥ `0.25·ΔF_peak` |
| `reload_min_slope_ratio_per_s` | 0.15 | 再加载斜率 ≥ `0.15·ΔF_peak / s` |
| `reload_min_post_samples` | 2 | 区间之后至少 2 个样本才算“观察到” |
| `reload_window_ms` | 1500.0 | 只看 `interval.end` 后 1.5 s 内 |
| `min_interval_samples` | 3 | 区间内最少样本 |
| `min_samples` | 3 | 分析窗最少样本 |
| `gap_factor` | 3.0 | 窗内 gap 判定（>factor×中位 dt → `flex_gap`） |

## state（update_calibration）

| 键 | 值 | 含义 |
|---|---:|---|
| `rest_drift_min_flex_samples` | 25 | 最少累计静息块样本（50 Hz ≈0.5 s） |
| `rest_drift_sigma_k` | 4.0 | FLEX 静息中位数漂移阈值 ×σ |
| `rest_drift_min_flex_adc` | 5.0 | FLEX 漂移绝对底 (ADC) |
| `rest_drift_emg_sigma_k` | 4.0 | EMG 均值漂移阈值 ×σ |
| `rest_drift_gyro_sigma_k` | 4.0 | gyro 零偏漂移阈值 ×σ |
| `rest_drift_min_gyro_rad_s` | 0.02 | gyro 漂移绝对底 (rad/s) |
| `max_seen_messages` | 4096 | 去重窗口声明（当前实现只保留集合，未裁剪） |

## 未做 / 已知边界

- 无真实重戴/顶端停顿/快速半程实测数据：所有阈值仅合成测试通过。
- EMG 个人 P50/P90 只来自标准试做的 loading 段（不是全组参考）；未做归一化
  功率谱形状（缺已验证谱参数/质量门控，见 A04 交接单“未完成项”）。
- 跨日比较门控（7 项条件）归 A16；`gain.alpha` 仅描述性，默认 null。
- `R_mount` 只在调用方提供正交姿态约束基时求解；未提供时保留
  `main_axis_device`，不能凭空给旋转矩阵。
