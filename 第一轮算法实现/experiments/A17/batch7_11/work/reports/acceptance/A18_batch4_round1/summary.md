# A18 第 4 批独立验收结果 · A18-B4-R1

- rule_version: `A18-RULES-B4-R1` · contract: `1.0.0`
- upstream: A09 `A09-B4-R1` · A10 `A10-B4-R1` · A11 `A11-B4-R1` · A05 `A05-B4-R1` · A00 `A00-B4-I1`
- root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`
- generated_at_utc: 2026-12-21T01:11:03+00:00

**清单编号 13 项：11 通过 / 0 失败 / 2 阻塞 / 0 未运行 / 0 不适用。**
**H01–H07：7 项，7 通过 / 0 失败 / 0 阻塞。**

## 按清单编号

| 编号 | 状态 | 结论 | 子项 | 证据 |
|---|---|---|---|---|
| A09-01 | 通过 `pass` | A09-01 [0,3000) 两空隙得三段；左右恰 500ms 允许、499ms 不切 | 1/1 | 3 paths in results_by_id.json |
| A09-02 | 通过 `pass` | A09-02 同一间隙 top_hold / bottom_release+往返 / FLEX未标定 三决策；重复不累计 | 4/4 | 3 paths in results_by_id.json |
| A09-03 | 通过 `pass` | A09-03 两相机+臂环同事件只计一次；左臂掉线保留右臂；3079→3139、3106 双边界 | 3/3 | 3 paths in results_by_id.json |
| A09-04 | 阻塞 `blocked` | A09-04 第五批真实 A13 候选重测去重、第六批 A15 回执两次、同步训练计一个汇总事件 | 0/1 | 3 paths in results_by_id.json |
| A10-01 | 通过 `pass` | A10-01 非四整倍长度余数分配；交换前后段 B 不变/P 变；<4 点不能产 P | 1/1 | 6 paths in results_by_id.json |
| A10-02 | 通过 `pass` | A10-02 9轴→6轴→无IMU路由、无IMU不回退历史LR、类别词典顺序 | 2/2 | 6 paths in results_by_id.json |
| A10-03 | 通过 `pass` | A10-03 自动段 BP 联合 3052/3106；联合 F1 6104/6312；14 维 73.34% 备用对照 | 1/1 | 6 paths in results_by_id.json |
| A10-04 | 阻塞 `blocked` | A10-04 历史 14 维 LR 拒绝新版 welch_v04；第五批 A07 重训未运行 | 1/2 | 6 paths in results_by_id.json |
| A11-01 | 通过 `pass` | A11-01 1s上举+5s下放：历史固定窗 1200ms，extended target 1020ms；顶端保持只一 phase | 2/2 | 5 paths in results_by_id.json |
| A11-02 | 通过 `pass` | A11-02 缺 FLEX/主轴退化/视觉遮挡/底部未闭合不虚构阶段，半开无重叠 | 2/2 | 5 paths in results_by_id.json |
| A11-03 | 通过 `pass` | A11-03 双边界匹配 3106 段换向 MAE 7.38/37.42/13.46 ms；四阶段未验证 | 1/1 | 5 paths in results_by_id.json |
| A11-04 | 通过 `pass` | A11-04 a=37000,b=37452 → t末37450、phase 450/452、FLEX锚37440、37460不影响插值 | 1/1 | 5 paths in results_by_id.json |
| A05-03 | 通过 `pass` | A05-03 给定段 AP .923/.939；自动边界 A05-B4 覆盖率/误报；T1 前缀不变（复测 pass） | 3/3 | 4 paths in results_by_id.json |

## H01–H07 历史结果

| 编号 | 状态 | 证据等级 | 关键实测 |
|---|---|---|---|
| H01 | 通过 | data_inventory_plus_existing_A02_full_audit_not_rerun | {"blocks": 450000, "emg_samples": 18000000, "flags": 57, "flex_samples": 1800000, "full_audit_all_ok": true, "full_audit_sessions": 100, "gaps": 0, "imu_samples": 3600000, "reps": 3173, "sessions": 100, "sets": 300, "subjects": 20} |
| H02 | 通过 | saved_prediction_replay_no_retraining | {"double_boundary_tp": 2995, "n_pred": 3079, "n_ref": 3173, "start_tp": 3079} |
| H03 | 通过 | saved_prediction_replay_no_retraining | {"double_boundary_fn": 67, "double_boundary_fp": 33, "double_boundary_tp": 3106, "n_pred": 3139, "n_ref": 3173, "start_fn": 34, "start_fp": 0, "start_tp": 3139, "tail": 33} |
| H04 | 通过 | raw_waveform_retrained_loso_classifier_plus_saved_prediction_boundaries | {"BP_joint_correct": 3052, "BP_joint_f1": 0.9670468948035488, "BP_joint_f1_denominator": 6312, "BP_joint_f1_numerator": 6104, "B_joint_correct": 3041, "SP_joint_correct": 3036, "all_a10_rows": 9310, "boundary_correct": 3106, "class_sequence_mismatches": {"B": 0, "BP": 0, "SP": 0}, "class_sequence_r… |
| H05 | 通过 | saved_prediction_selected_plus_raw_waveform_offline_recomputation | {"curl_mae_ms": 37.42356687898089, "curl_n": 628, "n": 3106, "noncurl_mae_ms": 7.3841807909604515, "noncurl_n": 2478, "over_100ms": 24, "over_100ms_all_curl": true, "overall_mae_ms": 13.457823567289118} |
| H06 | 通过 | raw_waveform_retrained_given_reference_boundary_loso | {"average_precision": {"2": 0.47849542492273095, "6": 0.9233640297276305, "9": 0.9387397842076101}, "detected": {"2": 24, "6": 52, "9": 52}, "false_positives": {"2": 12, "6": 4, "9": 3}, "missed": {"2": 33, "6": 5, "9": 5}, "n": 3173, "n_positive": 57} |
| H07 | 通过 | historical_given_segment_ablation_retraining_not_deployable | {"LR_accuracy": 0.7333753545540498, "LR_correct": 2327, "LR_dimension": 14, "LR_wrong": 846, "L_accuracy": 0.6671919319256224, "L_correct": 2117, "L_dimension": 6, "L_wrong": 1056, "feature_scope": "rep", "mdf_profile": "history_bin256", "n": 3173} |

## 单场原始数据贯通（独立选场 SIM06:curl）

```json
{
 "subject": "SIM06",
 "exercise": "curl",
 "session_id": "sess-dced394359f733c1",
 "raw": {
  "emg": 180000,
  "imu": 36000,
  "flex": 18000
 },
 "labels": {
  "n": 32,
  "flags": 0
 },
 "candidates": {
  "main": 31,
  "flex": 32
 },
 "ledger": {
  "completed_roundtrip": 32,
  "event_units": 32,
  "pending": 0,
  "events": 32
 },
 "split": {
  "n_children": 2,
  "children_intervals": [
   [
    37400.0,
    40200.0
   ],
   [
    40400.0,
    43400.0
   ]
  ],
  "gap_ms": [
   40200.0,
   40400.0
  ],
  "parent_interval": [
   37400.0,
   43400.0
  ],
  "parent_status": "superseded",
  "parent_countable": false,
  "same_as_materialized": true
 },
 "classification": {
  "n": 32,
  "available": 32,
  "predicted_curl": 32,
  "path_imu9_bp": 32,
  "saved_mismatch": 0
 },
 "phase": {
  "n": 32,
  "candidate_available": 32,
  "preferred_axis_plus_flex": 32,
  "status_pending": 32,
  "reason_vision_unavailable": 32,
  "four_stage_complete_false": 32,
  "saved_turn_mismatch": 0
 },
 "quality": {
  "n": 32,
  "clean": 32,
  "contaminated": 0,
  "saved_probability_mismatch": 0,
  "boundary_source": "a09_auto",
  "feature_set": 9,
  "max_probability": 0.01239538855678907
 }
}
```

单场链 all_match = **True**。 证据等级 = saved A08 预测 + 原始波形已交 LOSO 模型；不是在线因果/端侧/独立实测。

## A05-B4 自动段回测（与 H06/H07 给定段分开）

status=pass；n_auto=3139，match_status={'tp': 3106, 'tail': 33}；primary AP 6D/9D = 0.8688773540092015 / 0.8783966287217114；given_segment_ap_reused=False；reference_without_any_auto=34。

## 模型清单

A10 {'model_count': 105, 'auto_count': 63, 'auto_loso': 60, 'auto_full': 3, 'given_count': 42, 'given_loso': 40, 'given_full': 2, 'deployment_backup_available': False, 'weights_bad_count': 0}；A05 auto {'model_count': 63, 'loso': 60, 'research_full': 3, 'boundary_source': 'a09_auto', 'streaming_eligible': False, 'production_deployed': False, 'bad_hash_count': 0}。

## 阻塞项 / 限制

| 编号 | 子项 | 状态 | 原因 | 缺口上游 |
|---|---|---|---|---|
| A09-04 | real_A13_A15_retest | 阻塞 | A13、A15 尚未交付；本轮只有合成双测回执/视觉样例，不能冒充真实 A13/A15 重测 | A13 视觉运动学与行程达标真实 ElbowTrajectory; A15 双侧配对真实回执 |
| A10-04 | batch5_A07_whole_session_retrain_and_backup_coverage | 阻塞 | A07 整次 welch_v04 特征尚未交付，第五批重训/同折对照/备用覆盖率未运行 | A07 分阶段肌电频谱与包络整次 welch_v04 特征与向量; A10 EMG_FLEX_WS 部署模型 |
- **A09-04-real-A13-A15**：A13/A15 真实输出未交付；只用合成样例覆盖预留入口（A13/A15/A09）
- **A10-04-A07-retrain**：A07 整次 welch_v04 特征未交付；EMG_FLEX_WS 部署备用重训/同折对照/覆盖率未运行（A07/A10）
- **A11-four-stage-accuracy**：完整四阶段没有独立参考标签，未运行精度/覆盖率；仅合成/门控通过（A11/A13）
- **A09-online-causal**：A09 本轮是 historical 分支，未接入在线流/真实 A13/A15、A00 runtime ModuleBinding（A09/A00）
- **A05-T1-population**：A05 T1 群体 AP/校准/真实到达时延仍未验证；A05-B4 auto AP 不能当 T1（A05）
- **real-device-and-endpoint**：无真实设备、端侧 JS、独立实测或真实到达日志；所有数字是离线/合成（A00/A17/全组）
- **A01-contract-pending**：A05/A10 私有 model manifest 与 contract model_manifest 枚举仍待 A01/A17 决策；A01 rate 文档仍待勘误（A01/A17）

## 最小失败样例 / 缺陷


- **A18-B4-D01 已关闭** (closed in A09-B5-R1, owner A09): RecomputeNotice.to_a00_notice() affected_ids 缺口已由 A09-B5-R1 关闭
  - 复测: {"active_rep_ids": ["rep-m"], "direct_apply_statuses": ["applied", "applied"], "notice_affected_ids": ["rep-m"], "notice_creates": 0, "notice_replaces": [], "notice_set_revision": 1, "pipeline_apply_statuses": ["applied", "applied"], "to_a00_notice_has_affected_ids": true, "to_a00_notice_has_reason": true, "to_a00_notice_has_revision_time_ms": true, "to_a00_notice_keys": ["affected_ids", "creates", "earliest_affected_ms", "notice_id", "reason", "replaces", "revision", "revision_time_ms", "sessi…
  - 原失败记录保留: A09-B4 to_a00_notice() omitted affected_ids; A00 RevisionLedger.apply raised revision notice has no creates, replaces or affected_ids for same-id content revision with empty creates.
完整对象在 `minimal_failure_examples.json` 与 `batch4_result.json` 的 `closed_defects`。

## 证据与重跑

- 逐项 expected/actual/tolerance/first_deviation/证据 sha：`results_by_id.json`；完整：`batch4_result.json`。
- H01–H07：`historical_h01_h07.json`；A05 自动回测：`a05_auto_backtest.json`；单场链：`single_session_chain.json`。
- 重跑命令：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch4/run_batch4_acceptance.py`
- 上游重跑：A09 80 / A10 61 / A11 57 / A05 29 / 全库 634 passed；A18 第4批新增 9 passed。
