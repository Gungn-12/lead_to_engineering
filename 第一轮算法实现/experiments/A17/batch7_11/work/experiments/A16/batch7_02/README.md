# A16 · 第七批返修第二轮（batch7_02 phase 1）· P2a/P2b/P2c

来源（只读）：`reports/codex_review/batch7_02/第七批返修独立核验.md` P2a/P2b/P2c
与 `edge.py` / `edge.json`。只修改 A16 授权路径；复核目录未改。

## 复现/验证命令（从 E）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B reports/codex_review/batch7_02/edge.py \
  > experiments/A16/batch7_02/edge_after.json
# before：复核方 edge.json；after：本轮修复后 edge_after.json；对照 edge_diff_summary.json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/
# 149 passed in 0.52s / 0 failed / 0 skipped；新增 10 条见 tests/unit/A16/test_a16_batch7_02_review_repair.py
# 上游 A14/A13/A15 回归 207 passed；ruff --no-cache All checks passed
```

## 三个 A16 案例（修复前 → 修复后）

| case | 复核方 edge.json（修复前） | 本轮 edge_after.json（修复后） |
|---|---|---|
| positive | short_term_improvement_observed / true | 同左（保留） |
| prompted_cross_set | not_eligible_next_set_prompted / null | 同左（保留） |
| prompted_cross_set_no_prompt_set_id (P2a) | **short_term_improvement_observed / true** | pending / null，`prompt_set_missing` |
| same_evidence_twice (P2b) | **short_term_improvement_observed / true** | not_comparable / null，`duplicate_evidence_id_in_post_window` |
| conflict_first (P2b) | **short_term_improvement_observed / true，Δ6** | not_comparable / null，`conflicting_same_version_records_in_post_window` |
| conflict_last (P2b) | not_confirmed / false，Δ−2.5，review_id 与 positive 同 | 同 conflict_first；两个冲突顺序 review_id 不同 |
| load99_key_and_mdc8 (P2c) | **short_term_improvement_observed / true，mdc_valid=true** | observed_change_only / null，mdc_valid=false，`mdc_condition_mismatch`,`prompt_condition_key_mismatch` |

文件：`edge_after.json`（本轮实际重跑）、`edge_diff_summary.json`（逐 case 前后）、
`pytest.log`, `pytest_junit.xml`, `upstream_regression.log`, `ruff.log`,
`environment.txt`, `file_manifest.sha256`, `scope_audit.json`。
详细修复说明见 `docs/modules/A16.md` §13 与 `reports/handoff/A16_交接报告.md`。
- 修复前的 `edge.json` 为复核目录只读历史证据，不重写；其 A16 子集副本为 `edge_before_reviewer.json`。
