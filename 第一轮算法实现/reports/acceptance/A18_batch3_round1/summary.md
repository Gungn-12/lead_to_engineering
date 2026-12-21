# A18 第 3 批独立验收结果 · A18-B3-R1

- rule_version: `A18-RULES-B3-R1` · contract: `1.0.0`
- upstream: A04 `A04-B3-R1` · A05 `A05-B3-R1` · A08 `A08-B3-R1` · A00 `A00-B3-I1`
- root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`
- generated_at_utc: 2026-12-20T08:05:56+00:00

**12 项清单编号：11 通过 / 0 失败 / 1 阻塞 / 0 未运行 / 0 不适用。**

## 清单编号结果

| 编号 | 状态 | 子项 | 结论（通过子项数/总数） | 证据路径 |
|---|---|---|---|---|
| A04-01 | 通过 `pass` | 4/4 | A04-01 极性 ±1 增量同 40；未知极性不输出方向特征 | 11 个，见 results_by_id.json |
| A04-02 | 通过 `pass` | 2/2 | A04-02 相对回落 0.8；峰谷幅度近噪声给 flex_low_snr 不除零 | 11 个，见 results_by_id.json |
| A04-03 | 通过 `pass` | 3/3 | A04-03 高位保持不许拆、pending 不许拆；缺口重戴不沿用旧谷底 | 11 个，见 results_by_id.json |
| A05-01 | 通过 `pass` | 1/1 | A05-01 10 Hz vs 100 Hz 低频比（同幅） | 7 个，见 results_by_id.json |
| A05-02 | 通过 `pass` | 3/3 | A05-02 99/全零/饱和/断流不泄 NaN；缺 FLEX 只停联合模型 | 7 个，见 results_by_id.json |
| A05-03 | 阻塞 `blocked` | 2/3 | A05-03 给定段 57 标记 AP；自动边界覆盖率/误报（阻塞）；T1 因果前缀不变 | 7 个，见 results_by_id.json |
| A05-04 | 通过 `pass` | 1/1 | A05-04 去均值负峰、accel 20 点/FLEX 10 点、右端不含 | 7 个，见 results_by_id.json |
| A08-01 | 通过 `pass` | 1/1 | A08-01 同一前缀接不同后缀：截止前 T1 消息不变 | 12 个，见 results_by_id.json |
| A08-02 | 通过 `pass` | 3/3 | A08-02 80 ms 包/100 ms 分箱，覆盖 380 先三箱、400 补证再第四箱，逐样本/随机切块一致 | 12 个，见 results_by_id.json |
| A08-03 | 通过 `pass` | 2/2 | A08-03 单箱空洞桥接、两箱不桥接、首尾负箱不补正、未知 FLEX 极性无 FLEX 路径 | 12 个，见 results_by_id.json |
| A08-04 | 通过 `pass` | 4/4 | A08-04 按路径候选/泄漏/清单/延迟 P50/P95/覆盖率；历史 3079 仅离线对照 | 12 个，见 results_by_id.json |
| A08-05 | 通过 `pass` | 2/2 | A08-05 55 维逐列规范、角速度反抵消、FLEX 原始点中位、单折/全折抽样一致 | 12 个，见 results_by_id.json |

## 五个必查项

| 必查项 | 状态 | 关键实测 |
|---|---|---|
| uncalibrated_degradation | 通过 | unknown polarity gate={'use_flex': False, 'reason': 'flex_polarity_conflict'}, directional_features_available=False |
| raw_emg_09_branch | 通过 | SIM01:curl raw filtered=False, fs=500.0, 1222 点; p=0.012124305782424044 == saved OOF 0.012124305782424044; T1 hit=suspected, 只限制 ['emg.cross_modal.*', 'emg.local.*'] |
| packet_80ms_to_bins_100ms | 通过 | {'emg': 40, 'imu': 8, 'flex': 4} -> {'emg': 80.0, 'imu': 80.0, 'flex': 80.0} ms; last {'emg': 398.0, 'imu': 390.0, 'flex': 380.0}; boxes/packet=[0, 1, 1, 1, 1]; first available=160.0 ms; watermark=400.0 ms |
| causal_prefix_invariance | 通过 | A05 14 snapshots unchanged=True; A08 480 prefix messages sha=98725a8d493c65cb…, prob maxdiff=0.0, offline reject=offline_model_not_streamable |
| model_manifests | 通过 | A05 63 models / 63 cards, bad_hashes=0, streaming=false; A08 294 cards / 294 joblib, causal flags=[True,False], offline flags=[False,True] |

## 阻塞项

| 编号 | 子项 | 状态 | 原因 | 缺口上游 |
|---|---|---|---|---|
| A05-03 | auto_boundary_coverage_false_positive | 阻塞 | A09 自动段/自动边界未交付；A05 没有 a09_auto 模型，自动段覆盖率/误报未运行 | A09 连做拆分与统一计次 自动段; A05 a09_auto 折内模型 |

## 未完成 / 不外推（限制）

- **A05-03-auto-boundary**：A09 自动段未交付；自动段覆盖率/误报未运行（A05-03 子项 blocked）（A05/A09）
- **A08-04-real-arrival-latency**：无真实到包/到达日志；P50/P95 只按 coverage_right 假设计算（A08/A00）
- **A04-real-rewear-thresholds**：A04 真实重戴/顶端停顿标注/阈值泛化未验证（本批仅合成样例）（A04）
- **A05-T1-population-validity**：A05 T1 是未验证启发式；无窗口级真值/群体 AP/校准（A05）
- **A08-real-count-integration**：A09 真实计次/自动段联调、A10 非目标门控、端侧 JS 未运行（A08/A09/A10/A17）

## 最小失败样例

本轮已执行探针 **0 fail**；没有上游最小失败样例。阻塞项单独列在上方，不伪装成失败或通过。

## 证据与重跑

- 完整逐项（expected/actual/tolerance/first_deviation）见 `results_by_id.json`；
  完整结构（含 `required_checks`）见 `batch3_result.json`。
- 期望值 fixture：`tests/fixtures/acceptance/batch3/expected.v1.json`。
- 上游单测已独立重跑：A04 74、A05 25、A08 51、全库 420 passed；A18 第3批新增测试 6 passed；日志在 `experiments/A18/batch3/`。
- 复现命令：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch3/run_batch3_acceptance.py`
- 验收器负控（不是上游缺陷）：`experiments/A18/batch3/negative_control.json`（内存篡改期望 0.8→0.9，得到 fail + first_deviation）。

