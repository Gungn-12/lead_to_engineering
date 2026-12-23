# experiments/A09/batch7_02 — 第 7 批复核 02 · phase 1（P4a）

- `reproduce_p4a.py` → `p4a_before_fix.json`：在 A09-B7-R1 上复现 P4a
  （与 `reports/codex_review/batch7_02/edge.py` 的 A09 四步相同）：`current` 后
  L1-R2 units=2；`repeat` changed=False；`old_after_new`（旧完整快照） changed=True
  units=3 groups=[] history 1→2 notice 4→5；`restore` 再 +1。
- 修复：`replan_pairing_receipts` / `ingest_pairing_receipts(..., replace_existing=True)`
  在撤配前做快照新旧与成员 revision/有效性守卫；失败原子返回
  `changed=False`，`notes` 含 `stale_pairing_snapshot_rejected:<reason>`，
  不清 active 组、不写 superseded history、不发 notice。
- `run_p4a_after_fix.py` → `p4a_after_fix.json`（10/10 checks，status=pass）：
  old_after_new / restore `changed=False, units=2, group=(rep-L1,rep-R2)`，
  history=1、notice=4 与 repeat 一致。`edge_py_a09_after_fix.json` 是官方
  `edge.py` A09 部分的修复后输出。
- 新增测试（`tests/unit/A09/test_pairing_revision.py`）：
  `test_p4a_stale_full_snapshot_rejected_atomically_preserves_new_pair_history_notices`,
  `test_p4a_both_replacement_apis_reject_stale_snapshot_atomically`,
  `test_p4a_reordered_repeated_snapshot_ok_mixed_invalid_snapshot_rejected_atomically`,
  `test_p4a_valid_withdrawal_snapshot_equals_fresh_rebuild`.
- 运行（从 E，仅 A09 授权路径）：见交接报告 §20。
- 全部为合成记录 + 真实 A15/A09 离线代码；`reports/codex_review/` 只读未改；
  未改 A15/A00/A04/A18、原 App，未提交 Git。
