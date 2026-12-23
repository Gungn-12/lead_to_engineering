# configs/A16 · 个人参考与反馈仲裁参数（第 6 批第 1、2 轮 + 第七批返修）

- 配置文件：`coaching.v1.json`；第七批返修 batch7_06 `config_version = A16-CFG-B7FIX-R5`，
  `algorithm_version = A16-B7FIX-R5`，`contract_version = 1.0.0`（阈值值未改；
  返修改变的是 `review_response` 的校验逻辑）。
  （上一版为 `A16-CFG-B7FIX-R3` / `A16-B7FIX-R3`；更早依次为
  `A16-CFG-B7FIX-R2` / `A16-B7FIX-R2`、`A16-CFG-B7FIX-R1` / `A16-B7FIX-R1`；
  第 2 轮历史版为
  `A16-CFG-B6-R2` / `A16-B6-R2`；第 1 轮历史版为
  `A16-CFG-B6-R1` / `A16-B6-R1`，其样例保留 `experiments/A16/round1/`。）
- 全部参数状态为 **project proposal / example_not_frozen**。
  它们是可复算的示例阈值，不是临床试验、部署或独立实测标定值。
- 加载：`from smartmuscle.coaching import load_config`；`load_config()` 读取本文件，
  测试保证 `coaching.v1.json` 的值与 `CoachingConfig()` 默认值逐项相等。

## 参数（含单位与来源）

| 参数 | 值 | 单位 | 用途 / 来源 |
|---|---:|---|---|
| `reference_aggregate` | `median` | 统计量 | v0.4 7.1 首版口径；只实现中位数 |
| `reference_take_first_n` | 3 | rep | v0.4 7.1：同阶段前三次有效重复 |
| `reference_min_quality` | 0.5 | 质量 0..1 | 本轮提议的质量门；不是实测标定 |
| `feedback_min_evidence_quality` | 0.6 | 质量 0..1 | 仲裁前证据门；本轮提议 |
| `feedback_cooldown_ms` | 8000.0 | 会话 ms | 同一 feedback_key 的时间冷却；**无用户研究依据** |
| `feedback_cooldown_min_rep_gap` | 1 | rep ordinal | 冷却内不得在相邻重复再发同一提示 |
| `compensation_trunk_lean_deg` | 15.0 | deg | 明显后仰代偿候选阈值（仅阈值示例） |
| `compensation_arm_forward_deg` | 25.0 | deg | 明显前摆代偿候选阈值（仅阈值示例） |
| `fast_lowering_ratio_max` | 0.8 | 1 | 实测/目标下放用时比低于此值判“下放快” |
| `review_aggregation` | `mean` | 统计量 | 提示前后各两次的默认聚合；也可显式用 median |
| `review_min_metric_quality` | 0.5 | 质量 0..1 | 复核指标质量门 |
| `review_rom_shrink_tolerance_deg` | 3.0 | deg | “明显缩水”的示例容差，**不是 MDC** |
| `review_lean_increase_tolerance_deg` | 3.0 | deg | “明显新增后仰”的示例容差 |

`parameter_registry` 在 JSON 中逐项给出 `unit/source/validation_status`。
没有把任何阈值写死到预测逻辑；修改 JSON 并 `config_from_mapping` 即可改变行为
（测试 `test_custom_config_changes_thresholds_without_code_change`）。

## 条件 profile

- `standard`（7 键，v0.4 7.1 跨日/跨侧强制核对）：
  `action_variant, load_kg, camera_position, side, wear_orientation,
  strap_tightness, calibration_version`
- `tempo`（10 键 = standard + `target_tempo, rom_band, measurement_method`）：
  给 A14 的节奏/速度参考筛选。
- `support`（9 键）：平台标定、足位朝向、支撑条件、支撑任务、动作变式、
  持重侧、负重、时间窗、滤波版本；静态站立与动态推肩用 `support_task` 分开。
  支撑数据缺失不影响 EMG/ROM 参考（分开快照）。

## 提示候选目录（固定文案，不调在线 LLM）

| code | feedback_key | priority | 算法编号 | 文案 |
|---|---|---:|---|---|
| `rom_short` | `a16.rom_restore.v1` | 10 | 16 | 下一次动作恢复目标幅度，把动作做完整。 |
| `compensation_obvious` | `a16.arm_by_side.v1` | 20 | 17 | 下一次让上臂留在身侧，保持躯干稳定。 |
| `lowering_fast` | `a16.slower_lowering.v1` | 30 | 11 / 13 / 18 | 下一次下放放慢一些，保持动作受控。 |
| `bilateral_onset_lag` | `a16.start_together.v1` | 35 | 18 | 下一次左右两侧同时起动，保持两侧同步。 |
| `emg_local_clue` | `a16.emg_cue.v1` | 40 | 01 / 06 / 08 / 15 | 留意目标肌群的发力，保持动作条件一致。 |

优先级与 v0.4 7.2 一致：幅度 > 明显代偿 > 节奏/速度 > 局部肌电线索；
一次最多一条。文案是配置里的固定字符串，模型不参与数值/阈值/仲裁。

## 第 2 轮追加（A16-B6-R2）

- 新增第 5 个候选 `bilateral_onset_lag`（priority 35）：只由 A15 的真实
  `decompose_delays` 不确定性确认 claim 驱动；入参还需调用方显式给
  `view_qualified=True` 与 `amplitude_comparable=True`、并给 0..1 `quality`
  （A15 本身不产出 quality 字段；缺省会被证据质量门抑制）。
- `fast_lowering_ratio_max = 0.8` 同时用于 A14 `TempoAssessment` 适配器：
  `tempo_ratio = eccentric.observed_ms / eccentric.target_ms`，小于该值才可触发
  `lowering_fast`；0 目标不给比值，eccentric 相位不可用不算。
- 阈值语义未改变：全部仍 `example_not_frozen`，无实测标定。
- 第 2 轮把参数的单位/来源/验证状态保留在 `parameter_registry`，未新增
  无来源的魔法数字；`bilateral_onset_lag` 的固定文案/优先级进入 `candidates`。
