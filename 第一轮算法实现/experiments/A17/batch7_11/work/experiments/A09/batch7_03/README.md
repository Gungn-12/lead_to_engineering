# experiments/A09/batch7_03 — 第 7 批第一阶段 followup（A09.1a/1b）

- `reproduce_a09_1.py` → `a09_1_before_fix.json`：在 A09-B7-R2 上复现
  `reports/codex_review/batch7_03/business.py` 的 A09 case：paired receipt
  换新 id 并删 `group_event_id`；或声明 paired 但 `member_ids` 只剩一个成员。
  两种替换入口（replan / replace_existing）均把有效 L1-R2 组撤掉：
  units 2→3、history 1→2、notice 4→5，changed=True。
- 修复：`_invalid_snapshot_reason`（只在 `smartmuscle/repetitions/ledger.py`）
  在任何状态变更前补齐 paired 成员数、`group_event_id`、`role` 校验，
  与原有 revision/active/countable/side/member 复用校验一起整份原子拒绝。
  返回 changed=False，notes 含 `stale_pairing_snapshot_rejected:<reason>`；
  evidence/active receipts/history/notices 全不变。
- `run_a09_1_after_fix.py` → `a09_1_after_fix.json`（12/12 checks，status=pass）：
  missing_group_id / one_member × replan / replace 的 before==after（units=2、
  group=(rep-L1,rep-R2)、history=1、notice=4、receipt_results/evidence ids 不变）；
  空快照撤配/恢复 2→3→2 保留。
- 官方 `business.py` 的 A09 子集修复后输出：`business_a09_after_fix.json`
  （stale/bad_revision 仍保持 2；missing_group_id/one_member 已为 2）。
- 新增 3 条测试（`tests/unit/A09/test_pairing_revision.py`，共 12 条）：
  `test_a09_1a_missing_group_event_id_snapshot_rejected_atomically_both_apis`、
  `test_a09_1b_paired_receipt_with_one_member_snapshot_rejected_atomically_both_apis`、
  `test_a09_1_valid_unpaired_snapshot_withdraws_and_current_snapshot_restores`。
- 只写 A09 授权路径；`reports/codex_review/` 只读未改；未改 A15/A00/A04/A18/
  原 App，未提交 Git，未启动其他角色/A19/后续 phase。
