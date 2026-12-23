# A17 batch7_03 phase 1 · A17.1–A17.4（A17-B7C-REPAIR3-R1）

只修本轮四类；**D2 chain integration 未做**。before = 复核 `stream.json` 全对象相等。

- `before/stream_node_before.json`（== review `stream.json`）、`before/verify_before.json`
- `before/regression_before_fix.log`：新增13测试 **6 fail / 1 pass**；
  `after/regression_after_fix.log`: **7/7 pass**。
- `after/stream_node_after.json`、`after/verify_after.json`（failed=[]）
- `after/node_test_after_fix.log` 99/99；`after/pytest_after_fix.log` 35；
  `after/replay100_after.json` 100/100；`after/{mode,round3,round2,7a,7b,7c,export_check}`。
- `after/final_verification_repair3.json`；`finalize_repair3.py`；`file_manifest_repair3.sha256` 365 项。

## after 关键值

- ordered/reordered 都 [5000,5100) interrupted，boxes52，wm6200，both complete true。
- flex50/flex72（EMG+IMU）都 boxes75、wm7500、候选 [5000,5700) closed = normal；无重复箱。
- 三路缺 FLEX 降级控制保留：omit50 boxes74/wm7500；omit72 boxes72/wm null。
- lost54: deliveredCandidates=1 [5000,5400) interrupted，stats.candidates=1。
- activeEnd: final complete false，repeat duplicate 也 false（同 coverage/wm/state，candidates[]）。
- falseString use_flex:"false" → mode emg_imu（=falseBoolean）；flexGate 非布尔保守关闭
  `reason:"flex_gate_non_boolean"`。
- S4b gap vs partial：finalize 返回 `has_gaps/gap_count/has_partial_bins/has_unresolved_pending`；
  gapAtEnd 0+2：has_gaps=true,gap_count3,has_partial_bins=false,coverage_complete=true,complete=true；
  3way omit72: has_gaps=true,has_partial_bins=true,coverage_complete=false；
  55包 active tail：has_gaps=false,has_partial_bins=false,coverage_complete=true,complete=false。

改动：`deployment/src/detector_stream.mjs`、`deployment/src/shadow_session.mjs`、`deployment/src/routing_7b.mjs`；
新测试 `deployment/tests/13_batch7_03_stream.test.mjs`、`tests/unit/A17/test_a17_batch7_03.py`；
7A Python 测试 Node 期望 92→99。旧 round3/round2/repair2/repair1 证据保留。
未改 App/A09/A16/A00；未开 takeover (`qualified_takeover_paths=[]`)；未做 A19/真机。
