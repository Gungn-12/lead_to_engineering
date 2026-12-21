# configs/A14 — A14 速度损失与外部重力矩参数

配置版本 **A14-CFG-B6-R1**（算法版本 A14-B6-R1，契约 1.0.0）。
`performance.v1.json` 由 `smartmuscle.performance.config.load_config()` 读取；
`PerformanceConfig()` 的默认值与 JSON `values` 完全一致（单测对拍）。

## 这些不是已冻结阈值

所有值的 `validation_status` 都是 `example_not_frozen`（除标准重力常数
`gravity_m_s2=9.80665`）。本轮没有真实编码器/视频/负重样本可调参，不能把
这些值宣称为部署阈值。阈值与版本的变化必须换 `config_version` 并在
`experiments/A14/` 留下复测记录。

| 参数 | 值 | 单位 | 用途 |
|---|---:|---|---|
| `gravity_m_s2` | 9.80665 | m/s² | 标准重力；`M_ext = m·g·d` |
| `velocity_epsilon_mps` | 0.02 | m/s | `|v_ref|` 低于此 → `invalid_ref_velocity`（分母退化保护） |
| `min_velocity_coverage` | 0.80 | 向心段比例 | 有效时间跨度 / 向心段时长下限；低覆盖不给 m/s |
| `max_velocity_gap_ms` | 250 | ms | 有效样本最大连续间隔，超过即 `gap_in_concentric_window` |
| `exclusion_start_fraction` | 0.15 | 向心段比例 | 中途减速搜索窗排除向心起动段 |
| `exclusion_end_fraction` | 0.15 | 向心段比例 | 排除顶端/收尾段 |
| `high_moment_fraction` | 0.80 | 向心段峰值比例 | `M_ext ≥ 阈值 × 向心段峰值` 记为高位区间 |
| `min_high_moment_duration_ms` | 60 | ms | 高位区间最短持续时间 |
| `deceleration_speed_drop_fraction` | 0.30 | 局部峰速度比例 | 持续减速的最小速度降幅 |
| `deceleration_min_duration_ms` | 80 | ms | 持续减速“峰→谷”最短时长 |
| `deceleration_smoothing_samples` | 3 | sample | 速度信号居中滑动平均宽度 |
| `emg_activity_fraction` | 0.50 | 向心段最大包络比例 | EMG 活跃区间阈值 |
| `emg_min_duration_ms` | 50 | ms | EMG 活跃区间最短时长 |
| `fatigue_candidate_min_velocity_loss_pct` | 5.0 | % | 有符号 VL 达到该值才算“速度损失上升”；只是候选门控 |
| `zero_duration_epsilon_ms` | 1e-9 | ms | 目标阶段时长为 0 时不给百分比偏差 (`zero_target_duration`) |

## 节奏四元组的次序（不靠字符串位置猜）

A16 的 tempo 条件中 `target_tempo` 示例是**带标签**的：

```
concentric=2000ms|eccentric=3000ms|top=0ms|bottom=0ms
```

标签与 A11 阶段对应：`concentric`→`concentric`，`eccentric`→`eccentric`，
`top`→`top_hold`，`bottom`→`bottom_hold`。带标签串的单位在值后缀（`ms`/`s`）。

裸四元组如 `2-1-3-0` 只有在调用方同时给出 `tempo_order`（4 个阶段标签的
显式次序）与 `unit`（`s` 或 `ms`）时才解析；缺任一 → `tempo_order_missing` /
`tempo_unit_missing`，**不默认第一个数代表某阶段**。

## 可比性

A16 的 `comparability.comparable` 是唯一可比性门控；A14 不重新估计条件。
A16 `tempo` profile 额外核验 `target_tempo, rom_band, measurement_method`
（10 键）。本轮 A16 给的 `reference_available.snapshot.json` 是 standard
profile（7 键）——A14 可使用它读取 `values`，但会在输出 `warnings` 标
`tempo_condition_profile_not_checked`，提示目标节奏/行程档/测量方式三项未
由该快照核验。生产接入应使用 tempo profile 快照。

未获 A00/A01 统一接入前，不在 `configs/runtime/` 写任何内容。
