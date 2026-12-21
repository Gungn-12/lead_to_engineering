# experiments/A10 — 第四批证据（A10-B4-R1）

> 证据混合：**保存预测/原始波形重训的离线历史复核 + 合成接口单测**。
> 没有在线因果、端侧、真实设备独立实测；`full/` 模型为 in-sample 接口候选，不能充当泛化成绩。

## 复现（从 E 执行；均禁用字节码和 pytest cache）

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"

PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/reproduce_auto.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/reproduce_given.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/compute_auto_breakdown.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/build_delivery_artifacts.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A10/ -q \
  --junitxml=experiments/A10/pytest_results.xml

# 全库回归
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q
ruff check --no-cache smartmuscle/classification experiments/A10/*.py tests/unit/A10
```

本轮实际结果：A10 单元测试 **61 passed**（0 failed/0 skipped，0.56 s），全库 **561 passed in 23.98 s**（原 500 + 本轮 61），ruff 全通过（`ruff.log`）。`reproduce_auto.py` exit 0，63 个 B/BP/SP 模型、耗时 417.182 s；`reproduce_given.py` exit 0，42 个 L/LR 模型、耗时 101.080 s。重跑脚本会覆盖同 version 的模型/证据（固定 seed）。

## 文件导航

| 文件 | 内容 / 证据等级 |
|---|---|
| `a09_actual_prediction_segments.json` | **A09 实际预测段的物化**：A09 第四批只保存了聚合计数，没有逐段 JSON；这里实际调用其 `flex_gaps_from_intervals`/`historical_split_interval`，从相同 `事件匹配明细.csv` 的 saved A08 预测得到 3,079 主段、3,092 FLEX 段、3,139 A09 拆分预测段。无 A09 重训、不改 A09 文件；`saved_prediction_replay_through_A09_historical_rule_no_retraining`。 |
| `reproduce_auto.py` / `.log` | 读原始 IMU + 计划段重训 20 折 B/BP/SP；在三个检测路径的 9,310 个实际预测段上推理，并与 `自动分段逐次预测.csv` 逐格核对；也训练 `full` 接口候选。 |
| `historical_auto_metrics.json` | 每检测器×分类器 n_pred/双边界/联合正确/F1、分项分母、与原始预测一致数、`label_drift_diagnostics`、拒判计数、特征顺序、源 SHA、class sequence 对拍。 |
| `historical_auto_predictions.csv` | 9,310 行：段 key、boundary_ok、B/BP/SP 预测、top confidence、全部五类概率列、rejected。 |
| `historical_auto_class_sequences.json` | 每场每检测器有序预测类别序列（与 CSV 一致）。 |
| `historical_auto_breakdown.json` / `compute_auto_breakdown.py` | 自动段按 20 人/五动作分解（joint F1 分子分母、混淆、误差）；A09 拆分 BP 的 per-person F1 0.8497–1.0，最弱动作 shoulder_press joint F1 0.91245。 |
| `reproduce_given.py` / `.log` | 20 折 L(6)/LR(14) 历史给定段重训；读取原始 EMG/FLEX 做 RMS 序列和去首 250 点中位数的形变；表 RMS/MDF（history_bin256）；同时生成峰时序/加载释放诊断。 |
| `historical_given_features_14d.csv` | 3,173 行 × 14 canonical features（含 L 的 6 维、R 的 8 维）；**没有 X 全局相关列**。 |
| `historical_given_predictions.csv` | 3,173 行：L/LR 预测、confidence、五类概率、正确标记、artifact_flag（原始 57 个保留在历史消融）。 |
| `historical_given_metrics.json` | L 错 1,056/准确率 66.7192%；LR 错 846/准确率 73.3375%（73.34%）；Macro-F1/混淆矩阵/按动作/按人、源 SHA、与原始逐次 L/LR 对拍、诊断摘要。 |
| `historical_given_electromechanical.csv` | 3,173 行每段 20 ms 峰序、峰时差、匹配 FLEX 水平的 loading−release 差值（诊断，不进 14 维）。 |
| `feature_orders.json` / `minimal_failures.json` / `acceptance_map.json` | canonical feature 顺序/单位、预期负例及稳定码、任务清单→测试/证据映射。 |
| `minimal_example.py` / `minimal_example_output.json` / `.log` | 固定真实输入 + full BP 接口候选 → `classify_for_a11` 输出；明确标注 in-sample/非性能。 |
| `pytest.log` / `pytest_results.xml` / `full_repo_pytest.log` / `ruff.log` | 本轮实际测试/回归/静态检查证据。 |
| `file_manifest.sha256` | 本轮全部交付文件的 SHA-256；校验用 `shasum -a 256 -c experiments/A10/file_manifest.sha256`。 |
| `build_delivery_artifacts.py` | 生成配置、根/子清单摘要引用、feature_orders、最小负例、验收映射；不改上游。 |

## 关键数字（实际重训，不是抄历史表）

- 自动段：B/BP/SP 与原 `自动分段逐次预测.csv` 分别 **9310/9310** 预测一致、0 不一致。
- A09 拆分 BP：**3052/3106** 双边界匹配类别正确；联合 F1 = 2×3052/(3173+3139=**6312**) = **0.9670468948**；同表 B=3041，SP=3036。
- 自动段 9,310 次历史推理 `rejected=0`（无特征缺失/无置信度阈值）；无 IMU 生产接口的拒判不等于此历史 0。
- 给定段 LR 14 维 LOSO：错 **846**，准确率 **73.3375% → 73.34%**；L 6 维错 **1056**（66.7192%）；与原 `特征消融逐次预测.csv` 逐次一致。
- `LR` 的 14 维严格为 L6+R8；“峰时序/加载释放差值”在 diagnostics，不塞进向量。
- 历史给定段 57 个 artifact-flag 重复保留（与原脚本一致）；部署无 IMU 路由会拒判未标定/伪迹。

## 证据边界

A10 未联网、未安装、未启动服务、未读凭证，未运行原研究脚本（只读其逻辑/CSV），未改上游/任务书/共享配置。自动段是离线重训并沿用**已保存预测边界**；给定段是离线给定边界消融。不存在第五批 A07 整次 `welch_v04` 特征或部署 `EMG_FLEX_WS` 模型。A06 复判仅可选注入；A11 现在可使用 `classify_for_a11`，但无 IMU 时必须保留 `None` unavailable，不得回落历史 LR。

---

## 第五批增量（2026-12-21，A10-B5-R1）

第五批证据在 [`batch5/README.md`](batch5/README.md)（`experiments/A10/batch5/`）：A07-B5-R1 `whole_session_features` 接入并重训冻结 `EMG_FLEX_WS` 模型 2.0.0（20 LOSO + 1 full，21 新权重）；A06-B5-R1 `PoseReview` 接入（负增益、只冲突标记不改主判）；当前根清单 `models/A10/manifest.v2.json`、冻结记录 `models/A10/FREEZE-B5-R1.json`、端侧输入约定 `models/A10/end_side_input_contract.v1.json`、配置 `configs/A10/classification.v2.json`。本文件上文与 `file_manifest.sha256` 保留第4批历史；当前测试/摘要从 `batch5/` 取。
