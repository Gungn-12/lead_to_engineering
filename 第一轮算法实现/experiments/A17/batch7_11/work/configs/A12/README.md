# configs/A12 — A12 启动时差与同进度对齐参数

配置版本 **A12-CFG-B5-R1**（算法 A12-B5-R1，契约 1.0.0）。
`alignment.v1.json` 由 `smartmuscle.alignment.load_config()` 读取；`AlignmentConfig()`
默认值与 JSON `values` 完全一致（单测对拍）。所有参数都带 `unit / source /
validation_status`。

## 这些不是已冻结阈值

`validation_status="unfrozen_proposal"` 的 19 个参数均为工程提案：参数值都未在独立
标注数据上校准/冻结，结果一律带 `parameters_frozen=False` 与 `unfrozen_parameters`
列表。唯一 `design_defined` 的是 `template_rep_count=3`（任务书 5.3 “前三个合格重复”）。
未获 A00/A01 统一接入前，不在 `configs/runtime/` 写任何内容。

| 参数 | 值 | 单位 | 来源 / 状态 |
|---|---:|---|---|
| `emg_envelope_window_ms` | 50 | ms | 尾部 RMS 窗，500 Hz 下 25 样本；提案 |
| `emg_threshold_uv` | 20 | µV | RMS 绝对幅度下限；提案 |
| `emg_baseline_k_sigma` | 3.0 | 1 | 静息 median + k·1.4826·MAD；提案 |
| `emg_sustain_ms` | 30 | ms | 连续越阈时长（500 Hz → 15 样本）；提案 |
| `imu_threshold_rad_s` | 0.2 | rad/s | ‖gyro‖ 绝对下限；提案 |
| `imu_baseline_k_sigma` | 3.0 | 1 | 静息 median + k·MAD；提案 |
| `imu_sustain_ms` | 30 | ms | 连续越阈（100 Hz → 3 样本）；提案 |
| `flex_slope_threshold_adc_per_s` | 50 | ADC/s | 极性校正 FLEX 后向差分斜率下限；提案 |
| `flex_baseline_k_sigma` | 3.0 | 1 | 静息 median + k·MAD；提案 |
| `flex_sustain_ms` | 40 | ms | 连续越阈（50 Hz → 2 样本）；提案 |
| `rest_context_ms` | 200 | ms | 动作边界前首选的静息窗；提案 |
| `min_rest_context_ms` | 50 | ms | 少于该静息上下文则拒绝；提案 |
| `garch_omega_uv2` | 1.0 | µV² | GARCH(1,1) 示例常数（仅实验路径）；提案 |
| `garch_alpha` | 0.02 | 1 | GARCH ARCH 系数；提案（原 0.05 会让持续超越不可能，见 minimal_failures） |
| `garch_beta` | 0.90 | 1 | GARCH GARCH 系数；提案 |
| `garch_variance_floor_uv2` | 1e-6 | µV² | 条件方差下限；提案 |
| `garch_warmup_samples` | 100 | count | 递推预热样本数；提案 |
| `garch_lch_threshold` | 3.0 | 1 | 标准化残差平方阈值；提案 |
| `garch_sustain_samples` | 15 | count | 连续越阈长度；提案 |
| `template_rep_count` | 3 | count | 任务书 5.3 前三个合格重复；**design_defined** |

## GARCH 实验路径不是论文复现

任务书没有给出 Wang 等 (IEEE TBME 2024) 的完整 LCH 公式。本模块只实现任务书给出的
GARCH(1,1) 方差递推，并把**显式写出的高斯条件负对数似然代理**
`ℓ_t = 0.5(log σ_t² + x_t²/σ_t²)`、阈值统计量 `z_t = x_t²/σ_t²` 单列实验路径：
`paper_reproduction=False`、`paper_consistency="pending: the task book does not define LCH"`。
默认交付（`estimate_onsets`）是持续越阈对照，不调用 GARCH。
