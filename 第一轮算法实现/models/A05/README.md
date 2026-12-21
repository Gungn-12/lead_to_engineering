# A05 正式训练产物（给定段研究 + 第四批自动段回测，非流式）

本目录有第 3 批 `given_segment` 模型和第 4 批 `auto_segment` 回测模型。`models/A05/given_segment/1.0.0/manifest.json` 与 `models/A05/auto_segment/1.0.0/manifest.json` 分别是完整清单（模式、模型版本、折号、训练编号、数据版本/摘要、特征列序与单位、随机种子、阈值、依赖版本、适用路径、文件 SHA-256）。给定段模型卡是 `model_card.json`、权重是 `model.joblib`；自动段模型卡是 `auto_model_card.json`、权重是 `model.bin`。两者都是同一可信来源的 sklearn `RandomForestClassifier`，不要加载未知来源的 pickle/joblib。

## 布局

```text
models/A05/given_segment/1.0.0/
  manifest.json
  loso/fold-00/dim-02/{model.joblib,model_card.json} ... 20 折×3 前缀 = 60 个折内重训
  loso/fold-00/dim-06/...
  loso/fold-00/dim-09/...
  research_full/dim-02/{model.joblib,model_card.json}  # 全 3173 行研究拟合
  research_full/dim-06/...  research_full/dim-09/...
```

- `loso/*` 只用于复核留人 AP：每折由 A03 `loso_splits` 的 95 场训练、5 场留出；测试人不在训练折。绝不能拿这些折模型对训练数据附近做部署指标。
- `research_full/*` 是明确标记为 `research_full_fit_not_deploy` 的全数据研究模型（uses_all_rows=true），仅可在给定边界离线研究/复盘用；**不是生产部署模型、不是 T1、不是端侧**。
- 给定段均 `applicable_path.streaming_eligible=false`、`auto_segment_eligible_without_refit=false`。给定段模型使用全段去均值和全局峰窗，**禁止用于 T1**；A09 自动段必须用 `boundary_source="a09_auto"` 另训另验，经 `assess_auto_rep` 接入，第 3 批未生成 auto 模型；第 4 批自动段回测模型见下文。
- 模型卡片的 `status=ready` 表示可加载和可给出数值概率，不表示实测/临床验证；`status=unavailable`（本批 60 个 LOSO + 3 个全量均为 ready）会明确拒绝预测。

最小加载（从 E）：

```python
from pathlib import Path
from smartmuscle.emg_quality import load_quality_model, assess_rep, RawRecording, RepWindow
model = load_quality_model(Path("models/A05/given_segment/1.0.0/loso/fold-00/dim-09"))
res = assess_rep(raw, RepWindow(35000.0, 37444.0, rep_id="rep-1"), model)
```

加载器验证卡片 schema、固定列序/单位和特征版本；不做 A01 `model_manifest` 记录的自动登记。A01 现有 `mdf_profile` 枚举没有这个 100 点/step-10 给定段特征 profile，需 A01/A00 复核增加正式映射后再登记；不得把 `welch_v04`/`history_bin256` 错填进本模型。完整证据与接口见 `docs/modules/A05.md` 和 `reports/handoff/A05_交接报告.md`。

## 第 4 批：A09 真实自动段回测模型（与给定段严格分开）

- `models/A05/auto_segment/1.0.0/manifest.json` 是第 4 批清单：`mode=auto_segment_a09_actual`、`boundary_source=a09_auto`，共 60 个 LOSO（20 折 × 2/6/9）和 3 个 `research_full` 研究候选（不宣称生产部署）。每张自动段卡 `applicable_path.auto_segment_eligible_without_refit=true`，同时 `historical_saved_prediction_boundaries_only=true`、`streaming_eligible=false`、`production_deployed=false`。每个自动段目录是 `model.bin` + `auto_model_card.json`（不是 `model.joblib`/`model_card.json`），请显式指定：

```python
from pathlib import Path
from smartmuscle.emg_quality import load_quality_model
auto_model = load_quality_model(Path("models/A05/auto_segment/1.0.0/loso/fold-00/dim-09"),
                                model_filename="model.bin", card_filename="auto_model_card.json")
```

- 自动段模型只在 A09 实际自动段（`experiments/A10/a09_actual_prediction_segments.json`，3139 段）上拟合并评估；只用双边界匹配的 3106 段训练/主评估，33 个边界不合格段另列为无法进入主分母。自动段输入严格标 `boundary_source=a09_auto`。这批权重不是第三批给定段模型，不是 T1，不是端侧；任何给定段 AP 不得挪入自动段结果。
- 使用 `assess_auto_rep(raw, AutoSegment(...), model)`，或确认 `QualityModel.boundary_source == "a09_auto"` 后再走 `assess_rep`。给定段 `given_segment` 模型仍会被 `model_boundary_source_mismatch` 拒绝。模型卡没有 `delivery_version` 字段：实现版本仍是 `A05-B3-R1`，第 4 批证据交付标识 `A05-B4-R1` 在清单顶层。
- 证据：`experiments/A05/batch4/auto_backtest_result.json`、`auto_loso_metrics.json`、`auto_matching_summary.json`、`auto_unjudgeable_summary.json`、`auto_loso_predictions.csv`、`auto_features_audit.csv`、`auto_fold_audit.json`；最小真实调用见 `experiments/A05/batch4/minimal_example.py`。
