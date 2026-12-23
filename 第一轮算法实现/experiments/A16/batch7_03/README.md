# A16 · 第七批返修第三轮（batch7_03 phase 1）· A16.1–A16.4

只读来源：`reports/codex_review/batch7_03/第一阶段独立核验.md`、`verify.py`、
`business.py` / `business.json`。只改 A16 授权路径；复核目录只读，未改原 App，
未提交 Git，未开放生产接管，未启动其他 Agent / A19 / 后续阶段。

## 从 E 复现

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B reports/codex_review/batch7_03/business.py \
  > experiments/A16/batch7_03/business_after.json
PYTHONDONTWRITEBYTECODE=1 python3 -B reports/codex_review/batch7_03/verify.py \
  > experiments/A16/batch7_03/verify_after.json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q \
  tests/unit/A14/ tests/unit/A13/ tests/unit/A15/
```

## 实际结果（before = 复核方只读 business.json；after = business_after.json）

| case | before | after |
|---|---|---|
| positive_flat_False/True | true / true | **true / true（保留）** |
| copy_flat_False | not_comparable | not_comparable（保留） |
| copy_flat_True | **true（假改善）** | **not_comparable / duplicate_evidence_id_in_post_window** |
| new_first_revision_False | **true / Δ6** | **not_comparable / ambiguous_rep_version_order** |
| new_last_revision_False | false / Δ−2.5 | **not_comparable / ambiguous_rep_version_order** |
| new_first_revision_True / new_last_revision_True | false / Δ−2.5 | **false / Δ−2.5（两序一致，保留）** |
| mdc_load_8 | true / mdc_valid true | true / mdc_valid true（保留） |
| mdc_load_99 | **true / mdc_valid true** | observed_change_only / null / mdc_valid false |
| next_set_yes | not_eligible_next_set_prompted | 同左（保留） |
| next_set_no | next_set_maintenance_observed / true | 同左（保留） |
| next_set_text | **next_set_maintenance_observed / true** | **pending / null（非布尔）** |
| next_set_missing | pending | pending（保留） |

- 测试：**160 passed / 0 failed / 0 skipped**（0.53 s；新增 11 条
  `tests/unit/A16/test_a16_batch7_03_review_repair.py`）。上游 A14/A13/A15：
  **207 passed**。`ruff --no-cache` All checks passed。
- `verify.py` 读取时 A16.1–A16.4 所有 checks=true，`failed=[]`（含其它角色并行
  修复的全局结果，不是 A16 独立验收）。
- 旧 batch7_01 probes / batch7_02 edge 复跑结果保持：`probes_batch7_01_after.json`、
  `edge_batch7_02_after.json`。
- 证据：`business_after.json`、`business_diff_summary.json`、`verify_after.json`、
  `pytest.log`、`pytest_junit.xml`、`upstream_regression.log`、`ruff.log`、
  `environment.txt`、`review_snapshot.sha256`、`file_manifest.sha256`、`scope_audit.json`。

## 限制

合成固定向量 + 本地真实模块离线结果；无真实设备/视频/EMG/MDC、无 A00 runtime、
无 A18 独立复验、无 A19。A16.2 不解析 event_version 字符串排序，多版本须显式
唯一 revision；A16.3 不自动换算旧 MDC；A16.4 非布尔 prompted 不能作为无提示证明。
