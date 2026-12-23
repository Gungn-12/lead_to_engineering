# configs/A08 · 参数版本（A08-B3-R1，示例默认未冻结）

`detector.v1.json` 是 A08-B3-R1 的版本化参数；状态 `example_default_unfrozen`，不是
经过真机/真人验证的冻结阈值。没有改 `configs/runtime/`（A00 独占）。

| 参数 | 值 | 含义/来源 |
|---|---|---|
| `bin_ms` | 100 | 100 ms 滑窗/分箱 |
| `fs_hz` / `samples_per_bin` | emg 500/50, imu 100/10, flex 50/5 | 与 D 数据/A02 原生网格一致 |
| `rest_bins` | 50 | 首 5 s 作为每段静息参考；因果版前 50 箱 warmup |
| `rest_flex_raw_points` | 250 | FLEX 静息 median 用前 250 原始点一起 |
| `baseline_offsets_bins` | -4,-2,0,2,4 | 历史 `复算.py` 前瞻窗口；离线专用 |
| `causal_offsets_bins` | -8,-6,-4,-2,0 | 因果尾部窗口，只看当前/已闭合过去箱 |
| `sampling_seed` | 20261130 | 全局 100×240 抽样；`default_rng` 按 sessions.csv 原序 |
| `samples_per_session` | 240 | 每场无放回样本数 |
| `model` | 36 棵/深度 11/最小叶 5/sqrt；random_state 20261130 | 复算.py 同超参 |
| `historical_postprocess` | 桥接内部 1 箱负洞→移除 <5 箱正段 | 只用于离线基线；因果不复用 |
| `causal_threshold_grid` | enter/exit/confirm | 每折训练侧 inner subject holdout 选择 |
| `causal_threshold_fallback` | 0.6/0.3/2 | 只在训练侧选择失败时使用，source 明确标记未验证 |
| `warmup_bins` | 50 | 因果前 50 箱只输出 warming，无概率/状态迁移 |

改参数必须同步更新 `config_version`/证据；公共接口变更提交 A01/A00。模型卡的
`training.sampling`/`thresholds` 会记录实际沿用值；阈值最终来自每折 model_card
（不是把 fallback 写死到预测逻辑）。
