# A04 接口样例（A04-B3-R1）

全部为 **合成** 输入 + 由真实 A04 实现生成的期望输出（evidence=substitute），
可用于 A08/A09 联调与契约对拍。**不是实测数据，不代表真机/真人性能。**

优先交付（用户指定的五类）：

| 顺序 | 文件 | 覆盖 |
|---|---|---|
| 1 | `01_rest_reference.json` | 静息参考 `summarize_rest(rest) -> RestReference` |
| 2 | `02_three_trials.json` | 三次标准试做 `calibrate(...) -> Calibration`（contract 记录） |
| 3–4 | `03_flex_polarity_positive.json`、`04_flex_polarity_negative.json` | FLEX 两种极性，ΔF 都 = 40 ADC |
| 5 | `05_flex_uncalibrated.json` | 三次极性冲突 → 未标定：`flex_gate.use_flex=false`，证据 features 全 null |
| 6 | `06_reposition_reset.json` | 换位（binding 改变）→ 旧标定作废、旧峰谷清空、重新 calibrate 再 attach |

释放判断三分（交给 A09/A11）：

| 文件 | decision | split_allowed | handoff |
|---|---|---:|---|
| `07_flex_bottom_release.json` | `bottom_release` | true | A09 |
| `08_flex_top_hold.json` | `top_hold` | false | A11 |
| `09_flex_pending_release.json` | `pending_release` | false | —（等 T3） |
| `10_flex_low_snr.json` | `unavailable`（flex_low_snr，relative_drop=null） | false | — |

每个 JSON 的顶层字段：`sample_id/title/contract_version/algorithm_version/
config_version/entry/input/expected`。`expected` 是完整输出（`to_dict()` 或
`to_record()` 的子集）；`06` 的 `expected.steps` 是逐 chunk 的结果，需按
`input.attach_before_chunk_index` 在步骤之间 `attach_calibration(...)`。

验证（从 E）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A04/verify_interface_samples.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A04/minimal_example.py
```

重新生成（会覆盖 `samples/*.json`，仅 A04 授权目录）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A04/build_interface_samples.py
```
