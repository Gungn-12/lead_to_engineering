# experiments/A09/batch7_04 — 第 7 批第一阶段补修 04（A09 Spec1）

- `reproduce_a09_conflict.py` → `a09_conflict_before_fix.json`：在 A09-B7-R3
  上复现 `reports/codex_review/batch7_04/business.py` 的 A09 反例：
  L1/R2 有效组 + 新 L2（units3）后，新增 L2/R1 回执（id=aaa）并沿用同一
  `group_event_id`。replan / replace × 正反顺序共 4 例 changed=True；
  units 仍 3 但组被换成 L2/R1，history 1→2、evidence 4→5、notice 5→6。
  另 2 例 control（不同组号）正常建立两组，units2。
- 修复（`smartmuscle/repetitions/ledger.py`）：
  - `_bilateral_group_key(group_event_id)` 与 `_rebuild_groups` 共用；
  - `_snapshot_group_conflict_reason(prepared)` 在写 evidence/撤 receipts/
    history/notice 前模拟 rebuild 规范组键冲突（含不同原始键规范化碰撞），
    同键不同成员 → `group_event_id_conflict`，成员复用 → `member_already_grouped`；
  - 冲突整份快照原子拒绝，changed=False，notes 含
    `stale_pairing_snapshot_rejected:group_event_id_conflict`，可观察状态不变。
- `run_a09_conflict_after_fix.py` → `a09_conflict_after_fix.json`（12/12 checks，
  status=pass）：conflict 4 例 changed=False、before==after；control 4 例
  两组成功且重复幂等。
- 官方 `verify.py`：`verify_batch7_04_after.json` exit0（A09 conflict/replan/
  replace 两顺序全 true），`verify_batch7_03_after.json` exit0（原 A09.1a/1b
  对照保留）；`pytest.log` 118 passed；`a13_a15_checks.log` 21/21、26/26、
  3 passed；`full_repo_pytest_b7_04.log` 1432 passed/8 failed（A16/A18 旧快照，
  非 A09 授权）。
- 全部为合成记录 + 真实 A09/A15 离线代码；`reports/codex_review/` 与
  `reports/repair04/` 只读未改；未改其他模块、App，未提交 Git，未启动其他
  代理/A19/后续阶段。
