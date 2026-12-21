# A05 第 4 批：A09 真实自动段回测

本目录只属于 A05。输入只读：A09 历史规则聚合 `experiments/A09/historical_split_check.json`；A10 用 A09 真实拆分函数在相同保存 A08 预测上物化的逐段 `experiments/A10/a09_actual_prediction_segments.json`（3139 段，A09-A10 sha `a09d8df3…bcc0`）；A03 的 3173 参照/20 折与 D 原始波形。**没有使用给定段 AP 或给定边界作为自动段模型输入。**

## 关键结果

- 匹配口径：A03 `match_events`，每场一对一、起止容差各 ±500 ms、不评类别。
- 3173 参照 / 3139 A09 自动段；**3139/3139** 自动段有开始唯一参照；**3106/3139=98.9487%** 双边界匹配（3106/3173=97.8884% 参照覆盖）；33 个自动段边界 `tail` 不进入 primary；34 个参照无自动段（33 负 + 1 正）；0 个自动段无参考标签。
- **无法判定单列**：primary 边界不合格 33；A05 特征不可用 0/3139；各 2/6/9 维模型拒判 0；无标签自动段 0。34 个未覆盖参照不是 34 个自动段拒判。
- primary strict 3106（56 正/3050 负），20 折按人留一、`boundary_source=a09_auto`、新训 RF（80树/min_samples_leaf=2/seed 20261219/threshold .5）。实际：

| 前缀 | 检出/56 | 误报/3050 | 漏检 | 真阴 | AP | 无法判定 |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 25 | 9 | 31 | 3041 | 0.507620869 | 0 |
| 6 | 44 | 10 | 12 | 3040 | 0.868877354 | 0 |
| 9 | 42 | 9 | 14 | 3041 | 0.878396629 | 0 |

- full start-matched sensitivity（3139，含 33 tail，另表，不当 primary）：2/6/9 检出 25/44/42、误报 9/12/12、AP 0.504242358/0.857777566/0.865614360。
- 每折/按 20 人/5 动作分母与 AP 范围在 `auto_loso_metrics.json`；逐段 3×3139 预测在 `auto_loso_predictions.csv`；特征/匹配审计在 `auto_features_audit.csv`（含保存标签，只作审计，绝不送推理器）。

## 文件

- `auto_backtest_result.json`、`auto_loso_metrics.json`、`auto_matching_summary.json`、`auto_unjudgeable_summary.json`、`auto_fold_audit.json`：结果/分母/折审计。
- `auto_loso_predictions.csv`、`auto_features_audit.csv`：逐段可复算源数据。
- `reproduce_auto.py`、`reproduce_auto.log`：真实回测重跑脚本/退出 0；`minimal_example.py`/`minimal_example_output.json`/`minimal_example.log`：真实 SIM01 首自动段过 `assess_auto_rep`，7/7 checks true，given 模型被拒。
- `pytest_a05.log`、`test_results_a05.xml`（29 passed）；`full_pytest.log`、`test_results_full.xml`（622 passed）；`ruff.log`（All checks passed）。
- `scope_check.txt`、`file_manifest.sha256`：第 4 批改动/最终证据的范围与摘要清单（清单不含自身）。

## 模型

`models/A05/auto_segment/1.0.0/manifest.json` + 60 个 20 折 LOSO（`model.bin`/`auto_model_card.json`，每折 2/6/9）+ 3 个 `research_full`（研究候选，不宣称部署）。自动模型是 `boundary_source=a09_auto`、仅 strict 3106 自动段训练；给定段 `models/A05/given_segment` 未改。加载：

```python
from pathlib import Path
from smartmuscle.emg_quality import load_quality_model, assess_auto_rep, AutoSegment
m = load_quality_model(Path("models/A05/auto_segment/1.0.0/loso/fold-00/dim-09"),
                       model_filename="model.bin", card_filename="auto_model_card.json")
```

自动模型文件故意不用 `.joblib`/`model_card.json`，以保持旧 A18 第 3 批给定段 63 个 joblib 的计数不被新增自动产物混淆；不修改 A18。`assess_auto_rep(raw, AutoSegment(...), m)` 使用 `raw` 的原生 EMG µV/IMU m/s²/FLEX ADC；命中只暂停 `emg.local.*`/`emg.cross_modal.*`，不删次、不改 count/速度。

## 复现/边界

从 E：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A05/batch4/reproduce_auto.py`（exit0，约14.2 s），随后最小调用与 pytest。证据等级为**原始波形重训 + A09 历史保存预测自动边界（A10 按 A09 函数物化）**，不是 A09 在线实时输出/端侧/独立实测。A09 无逐段原始持久化文件由 A10 真实函数物化，这是可核查上游缺口；34 个未覆盖参照（含1阳性）已单列；A05 未补造自动段。A01 `model_manifest` profile、A00 runtime、T1 群体 AP/校准、真实设备仍待其它批/任。
