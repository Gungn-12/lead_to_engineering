# A05 第 3 批实验证据（给定段 + T1）

所有路径相对 E=`第一轮算法实现/`。本目录只属于 A05；输入波形和 A03 标签只读，未改标签、未删 57 个污染标记对应的任何一次动作。

## 先看哪里

- `baseline_result.json`：本轮 3173 次给定段从原始波形重算、特征对照、2/6/9 维 AP、逐折计数、按人/动作分组。
- `loso_metrics.json`：每折 `test_positive/test_negative/tp/fp/fn/tn`、训练正负、fold AP、分组分母；不含自动段指标。
- `loso_predictions.csv`：9519 行 = 3 个前缀 × 3173 次 OOF 概率；`feature_set,fold_id,row_id,y_true,...`。
- `given_features_audit.csv`：3173 行 × 9 列数值 + 峰窗索引/样本长度/来源元数据（审计表包含已保存标签，**不可传给推理器**）。
- `feature_parity.json`：本轮 9 列与历史保存 `伪迹逐次.csv` 的独立逐行对照；最终 3173/3173 在 rtol 1e-6 内。
- `input_grid_audit.json`：100 场 EMG/IMU/FLEX 原生 2/10/20 ms 网格全通过。
- `loso_fold_audit.json`：A03 20 折 persons、行号/场次、每折正例、训练/测试样本数，subject intersection 全空。
- `minimal_example.py` / `minimal_example_output.json` / `minimal_example.log`：固定输入、预期全 True、实际输出（给定特征/评估、A09 入口拒绝、T1 合成回放）。
- `pytest_a05.log`、`test_results_a05.xml`：最终 A05 25 passed；`full_pytest.log`、`test_results_full.xml`：全库 363 passed（同一源码快照）。
- `pytest_a05_first.log`：开发中间失败记录，保留用于缺陷可复查；最终结果以 `pytest_a05.log` 为准。
- `first_floor_ceil_difference.json`：已修复跨模态整除取窗 bug 的首条最小输入与偏差。`defects.md` 汇总两个已修缺陷和未修缺口。
- `scope_check.txt`、`file_manifest.sha256`：仅授权路径的 A05 文件和摘要（清单不含自身）。

## 复现

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A05/batch3/reproduce_baseline.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A05/batch3/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A05/ -q
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q
```

`reproduce_baseline.py` 读取 A03 `build_manifest/load_rep_labels/loso_splits`、D 的 300 个原生 CSV 和只读历史 `伪迹逐次.csv`（仅作 parity），输出本目录与 `models/A05/given_segment/1.0.0/`。本轮运行约 10 秒（CPU 本机、离线）；`RandomForest` 是真实重训，不是保存预测重放，未把历史 AP 硬编码进预测逻辑。证据等级：原始波形 + 保存给定边界 + 重训；T1 是合成因果测试；不是端侧、自动段或独立实测。

## 证据边界

- `baseline_result.json` 的 `source_summary.n_artifact_flags=57`；所有 `excluded_rows=0`；没有通过污染标记删次。
- 自动段本轮 **未运行**；`assess_auto_rep` 仅保留入口并测试了 given/auto 边界来源隔离。下一批 A09 返回自动边界后另建折/另报覆盖率/误报。
- `causal.v1.json` 是明确未验证的启发式，`screen_stream` 不声称 AP 或概率校准，不污染给定段指标。

## 中间缺陷

1. 首版跨模态取窗用 `ceil` 而非历史 Python `//`：只有 `t` 整除 10/20 ms 时一致；首轮 407/3173 行在 1e-6 容差，首条差异为 `sess-19dfe165fd5508e1:set1:rep2`, t=41038 ms（历史 FLEX 4508/26317，错误 ceil 为 4604/26413）。修为 `_floor_grid_index` 后 3173/3173 通过。
2. 首版状态机在若干成功/命中路径只写 `state.last_result` 没记 message_id，导致清理后的重复消息被当 out-of-order；已统一 `_remember`，`tests/unit/A05/test_causal.py::test_duplicate_out_of_order_and_message_conflict_are_state_noops` 通过。
