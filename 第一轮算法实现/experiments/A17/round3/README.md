# A17 round-3 · 单一固定向量链（A17-B7-ROUND3-R1）

回应 A18-B7-RETRY1-R1：`A17-01 blocked (single_full_chain=false)`、`A17-03 blocked`。
本目录给出**同一 fixed 7B SMB1 stream** 的逐段 JS 链，与 Python 参考逐步对照。
**A00 仍是 A00-B7-RETRY1-PREP-1 候选（ready=false, dispatch_enabled=false）；本轮是
独立 A17 适配链，不是 A00 正式装配；未改 W、未开放 takeover、未做 A18 复验。**

## 单链（一个输入到底）

```
fixed_smb1_stream_7b.v1.json (75 lines)
  → decodeLine (75 blocks: emg3750 / imu750×9 / flex375)
  → ShadowSession (a08 emg_imu) → candidate a08:emg_imu:a17-7b-demo:c1 [5000,5700)
  → wholeSessionFeatures → 14 values (window [5000], n_windows 1)
  → classifyWholeSession (a10_emg_flex_ws_full) → lateral_raise p=0.5237688490303216
  → RepetitionLedger ingest candidate rev1 → rev2 end=5650 (same event id)
  → turnCandidates/resolvePhases (A11 historical) → preferred axis_plus_flex, turn=5520
  → decideFeedback (A16, synthetic ROM evidence fixture) → issued rom_short
  → PromptLedger (1 log entry) → AudioPromptScheduler (speak once, second already_spoken)
```

`python_reference_round3.v1.json` 由本地 Python A08/A10/A09/A11/A16 产生；
`chain_parity_round3_result.json`：**18/18，`first_divergence=null`**。
比较为分阶段 contract projection，A11 turn/resolution 为全量 `to_dict` deep-equal；
数值容差 rtol 1e-9 / atol 1e-12。`feedback_evidence` 是合成的 ROM 证据 fixture
（仅用于接线证明，非实测 ROM）。

## 本轮修掉的两个实际分歧

1. **A11 非零 rep 起点**：首次串链时 `a11.turn_candidates.grid.imu_first_index`
   expected 500 / actual 0（同时 flex anchor 错取 f[0:33] 而非 f[250:283]）。
   `phase_stage.mjs` 现以 `floor(start_ms/20)` 取 FLEX 锚点切片，IMU 索引用真实 t 网格：
   `imu_first_index=500`, `imu_last_index=564`, `flex_anchor_first_ms=5000`,
   `flex_anchor_last_ms=5640`, `flex_anchor_count=33`。round2 的最小例（start=0）仍 33/33。
2. **A16 input_digest canonical 浮点**：链的 feedback_rep `decision_time_ms` 用 int 5900
   （与 Python 参考同一输入）后 `a16.feedback_decision` 全量相等、feedback id
   `a16fb-522e4997e951e11caa77`。

## 文件

- `round3_inputs.v1.json` / `python_reference_round3.v1.json` / `chain_parity_round3_result.json`
- `build_round3_reference.py` / `run_round3_chain.mjs`（在 deployment/cli）/ `finalize_round3.py`
- `node_test_round3.log` (86/86), `pytest_round3.log` (29), `final_verification_round3.json`
- `regression/round2` 33/33、7a 86、7b 29、7c 23、mode 30、export16 全部 exit 0
- `file_manifest_round3.sha256`（本轮当前 292 项；旧 round2 / repair1 / 7a/b/c 保留）
- `w_unchanged_round3.json`

## 仍有限

A09 仅单叶修订（未聚类/双边/T4/水位）；A11 仅 historical（未 extended/vision/phase ledger）；
A16 仅 pure-mode ref/update/review；A13 JS/视频没有；W 未改；A00 未正式集成；
production takeover 关闭 (`qualified_takeover_paths=[]`)；未跑 A18/A19/真机/音频/视频。
**不把本 18/18 或 round2 33/33 的 JS 模块对照当生产资格。**
