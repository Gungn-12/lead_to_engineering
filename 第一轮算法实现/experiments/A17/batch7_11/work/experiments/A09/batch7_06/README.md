# experiments/A09/batch7_06 — 第 7 批追加补修 06（A09 Spec3）

- `reproduce_mixed_conflict.py` → `a09_mixed_before_fix.json`：复刻
  `reports/codex_review/batch7_06/extra.py` A09 case：同步 L1/R2 + 新 L2
  后，新 L2/R1 回执取同一 group_event_id、mode=alternating、
  summary_suggestion=keep_side_counts。B7-R4 两 API × 两顺序 changed=True，
  evidence 4→5、notices 5→6，alt 关系建立（units 仍3，原组保留）。
- 修复（`smartmuscle/repetitions/ledger.py` `_snapshot_group_conflict_reason`）：
  新增 `_group_identity_aliases(group_event_id) = {raw, sanitize_id_token(raw),
  "bil-"+sanitize}`；统一同步组与交替关系的 `identity`/`signature`，同模式同
  identity 同签名为幂等 duplicate，任何其它别名相交 → `group_event_id_conflict`，
  在写 evidence/退休 receipts/history/notice 前整份原子拒绝。
- `run_a09_mixed_after_fix.py` → `a09_mixed_after_fix.json`（12/12 checks，
  status=pass）：conflict 4 例 changed=False、before==after（units3、只有
  L1-R2、alt=0、history1、evidence4、notices5、notes 含 group_event_id_conflict）；
  control 4 例 different id `bg-independent` 仍接受（units3、alt1、evidence5、
  notice6），同快照 repeat changed=False。
- `pytest.log`：134 passed（新增 16 参数化用例：4 mixed same + 8 alias
  collisions + 4 control）；`pytest_results.xml`；`verify_batch7_06_after.json`
  A09 四项全 true（其余失败 A17/A16 并行）；`verify_batch7_03_after.json` /
  `verify_batch7_04_after.json` 仍 exit0；`a13_a15_checks.log` 21/21、26/26、
  3 passed；`ruff.log` All checks passed；`source_sha256.txt` 9 个模块文件摘要。
- 未在共享目录跑全库（按指令由 Codex 隔离副本统一验收）；未改其他模块、
  App/契约/历史证据；`reports/codex_review/`、`reports/parallel06/` 只读；
  未提交 Git、未启动其他代理/A19/后续阶段。
