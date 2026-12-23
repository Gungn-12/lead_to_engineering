# experiments/A09/batch7_01 — 第七批返修第一轮（P4 / 双侧改配）

- `reproduce_p4.py` → `p4_reproduction_before_fix.json`：在 **A09-B6** 上复现
  `A15-B6-GAP-01`/P4：A15 `CoordinationLedger` T4 把 L1 rev1→rev2 后，A09 旧
  L1-R1 组仍在，新回执 `member_already_grouped` rejected、`changed=false`、
  `event_units=2/groups=1`。
- `run_p4_after_fix.py` → `p4_after_fix.json`：修复后回放（A09-B7-R1）：
  修订 leaf 使旧 receipt `member_revision_mismatch` → 旧组 superseded（历史）；
  `replan_pairing_receipts(snapshot().finalized_receipts)` 原子建立 L1-R2，新
  `event_units=2/completed=3/groups=1`，`pairing_replan` notice 覆盖成员；
  重复/逆序重放 changed=False；旧回执重放不复活；空快照清组留叶；fresh rebuild
  计数相等；乱序（新 receipt 先于 leaf 修订）自动换组。
- 运行（从 E，禁止字节码/缓存）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/batch7_01/reproduce_p4.py \
  > experiments/A09/batch7_01/p4_reproduction_before_fix.json
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/batch7_01/run_p4_after_fix.py \
  > experiments/A09/batch7_01/p4_after_fix.json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider \
  tests/unit/A09/test_pairing_revision.py -q
```

> 全部是合成记录 + 真实 A15/A09 代码离线调用；无真实设备/视频/独立校准。
> `reports/codex_review/` 只读未改；未改 A00/A04/A15/A18；未提交 Git。
