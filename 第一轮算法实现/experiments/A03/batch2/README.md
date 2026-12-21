# A03 第二批证据目录（A03-B2-R1）

证据等级：**saved_prediction_offline_audit**（已有逐次保存预测的离线复核）。
**不是重训**、不是因果实时回放、不是端侧、不是独立实测。历史数字只作核对。

## 一键生成

从 E：`cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"`

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A03/batch2/run_a03_evidence.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A03/batch2/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A03/
```

`run_a03_evidence.py` 只写本目录；读 D/R 只读。它不运行原数据包内的脚本（原
脚本有顶层写 CSV 行为），也不训练任何模型。

## 文件

| 文件 | 内容 |
|---|---|
| `manifest_v1.json` | 100 场有标签 manifest：sessions.csv 原行序/行号、A02 opaque session_id、输入摘要、source sha256、manifest_digest |
| `loso_splits_v1.json` | 20 折按人留一：`train_rows`/`test_rows` 是 **sessions.csv 1 起物理行号**（表头=1），train 95/test 5，含 session_id 和 subject/exercise |
| `inference_manifest_v1.json` | **去标签**推理清单：仅 input_id + 通道名义参数；按 input_id 排序、无行号/身份/路径 |
| `label_summary_v1.json` | 独立标签表摘要：3173 reps / 9519 phases / 57 artifacts / 57 flagged |
| `saved_prediction_audit.json` | 35 条 check 的独立复核报告；`ok=true`；含 `required_numbers`、9 个 detector×code、7 个给定段模态、旧明细核对、bootstrap、retraining.performed=false |
| `historical_match_details.csv` | 28,557 行独立重新配对的逐事件明细：detector×code×reference；含匹配身份、起止/换向误差、tail、类别正确、拒判原因；每个 (detector,code) 块内按 sessions.csv 顺序 |
| `historical_auto_segment_metrics.csv` | 9 个 detector×code 的 start/double_boundary/joint F1 与 TP 计数 |
| `historical_given_segment_metrics.csv` | 7 个给定段模态 accuracy/macro F1/coverage；AP=null reason=`no_probability_scores`（保存文件无概率） |
| `historical_bootstrap_ci.csv` | 固定模型按人重抽的 3 个配对差值区间；同时记录 `numpy_pcg64`（逐位复现历史）与 `stdlib`（可复现纯标准库） |
| `historical_checks.csv` | 35 条核对逐条 pass/fail + detail JSON |
| `evidence_summary.json` | 机器可读摘要：ok、checks、required_f1、manifest_digest、variant_fold_check 等 |
| `minimal_example.py` / `minimal_example_output.json` / `minimal_example_stdout.log` | 固定输入→预期=实际的最小调用 |
| `run_a03_evidence.py` / `run_a03_evidence.log` | 证据生成脚本及 stdout |
| `pytest_a03.log` / `test_results_a03.xml` | 本轮 A03 pytest 日志/JUnit |
| `full_pytest.log` / `test_results_full.xml` | 全库回归日志/JUnit（确认未破坏 A00/A01/A02 既有测试） |
| `file_manifest.sha256` | 本轮 A03 交付文件 + 主要证据的 sha256 清单（生成时排除自身） |
| `scope_check.txt` | 范围外改动检查：只列本轮新增/修改路径，未触碰原数据/其它模块 |

## 关键数字（独立重算，来自保存预测）

`三路加FLEX拆分` + `BP`：Nref=3173、Npred=3139、双边界 TP=3106、联合 TP=3052、
tail=33；F1: start 0.994613 / double_boundary 0.984157 / joint 0.967047。
9,310 个保存 `boundary_ok` 与独立重新配对逐行一致（0 mismatch）。重训练: 未执行。
