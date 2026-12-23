# A16 · 第七批返修第四轮（batch7_04 phase 1 追加补修）

来源（只读）：`reports/repair04/a16.md`、`reports/codex_review/batch7_04/补修独立核验.md`、
`verify.py`、`new_checks.json`、`business.py` / `mixed_business.json` 的 A16 段。
只处理报告 Spec 2、3（A16）；只改本角色授权路径，未改其它角色、原 App、共享契约、
历史验收基线；未提交 Git、未联网/安装、未启动其它 Agent/后续阶段/生产接管/A19。

## 复现与验证（从 E，/opt/anaconda3/bin/python3 -B）

```bash
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  reports/codex_review/batch7_04/business.py \
  > experiments/A16/batch7_04/business_after.json
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  -m pytest -p no:cacheprovider tests/unit/A16/ -q
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  reports/codex_review/batch7_03/verify.py
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  reports/codex_review/batch7_04/verify.py
```

## 修复前后（business_before.json → business_after.json）

| case | before | after |
|---|---|---|
| valid_False_prompted_True（Spec 2） | **next_set_maintenance_observed / true** | **not_eligible_next_set_prompted / null** |
| valid_False_prompted_False | maintenance / true | **保留** |
| valid_True_prompted_False | maintenance / true | **保留** |
| valid_True_prompted_True | not_eligible | **保留** |
| mdc_broken（conditions="broken"，Spec 3） | **short_term_improvement_observed / true / mdc_valid=true** | **observed_change_only / null / mdc_valid=false**，`mdc_conditions_invalid`，Δ6 保留 |
| mdc_match | true | **保留** |
| mdc_mismatch | observed_change_only / invalid | **保留** |

- A16：**176 passed / 0 failed / 0 skipped**（0.53 s；新增 16 条
  `tests/unit/A16/test_a16_batch7_04_review_repair.py`）。
- 上游 A14/A13/A15：**207 passed**；`ruff --no-cache` 通过。
- `batch7_04/verify.py` 的 `A16.prompted=true`、`A16.mdc_type=true`，A16 对照全
  true；仍失败 4 个 A09 冲突项（其它角色并行，未代改）。
- `batch7_03/verify.py` 本轮 exit 0；旧 batch7_01 probes、batch7_02 edge、
  batch7_03 business 复跑结果保持。
- 证据见同目录 `business_before.json`、`business_after.json`、
  `business_diff_summary.json`、`verify_batch7_03_after.json`、
  `verify_batch7_04_after.json`、`pytest.log`、`pytest_junit.xml`、
  `upstream_regression.log`、`ruff.log`、`environment.txt`、`review_snapshot.sha256`、
  `file_manifest.sha256`、`scope_audit.json`。

## 限制

合成固定向量 + 真实本地模块离线；无真实设备/视频/EMG/MDC、无 A00 runtime、
无 A18 独立复验、无 A19。组级提示事实限 dedupe 后最新 revision 且同 prompt
session + 目标 set；显式非法 MDC conditions 拒绝改善，不推断/修复输入。
