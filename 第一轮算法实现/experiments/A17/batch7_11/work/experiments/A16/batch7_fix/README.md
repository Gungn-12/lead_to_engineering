# A16 · 第七批返修第一轮 · 纠正假改善

来源（只读）：`reports/codex_review/batch7_01/返修指令.md` 的「A16 · 纠正假改善」，
`reports/codex_review/batch7_01/第七批独立核验.md` P2/P3，及同目录
`probes.py`。本目录仅保存本人授权范围内的输出；复核目录未改。

## 复现（从 E）

```bash
# 1) 修复前：保留原 probe 输出（已由本轮未改代码时执行）
PYTHONDONTWRITEBYTECODE=1 python3 -B reports/codex_review/batch7_01/probes.py \
  > experiments/A16/batch7_fix/probe_before.json

# 2) 修复后：同一只读 probe
PYTHONDONTWRITEBYTECODE=1 python3 -B reports/codex_review/batch7_01/probes.py \
  > experiments/A16/batch7_fix/probe_after.json

# 3) 本轮测试（139 A16 + 207 上游）
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q \
  tests/unit/A14/ tests/unit/A13/ tests/unit/A15/
```

## 结果（实际）

| probe case | 修复前 | 修复后 |
|---|---|---|
| control（有效正例） | short_term_improvement_observed / true | 同左（保留） |
| load（pre 99 kg vs prompt 8 kg） | true（假改善） | not_comparable / null，`condition_mismatch`+`pre_window_condition_check_failed` |
| time（post available=8500/9500 < issued 10500） | true（假改善） | not_comparable / null，`post_available_before_event_time`+`post_available_before_prompt` |
| unit（后仰 0.4 rad vs 8°） | true（假改善），Δ−7.6 | pending / null，`compensation_evidence_unavailable`+`compensation:metric_unit_mismatch` |
| duplicate（同后续 rep） | pending / null | 同左（保留） |

文件：`probe_before.json`（修改前）、`probe_after.json`（修改后）、
`probe_diff_summary.json`（逐 case 对照）、`pytest.log`、`pytest_junit.xml`、
`upstream_regression.log`、`environment.txt`、`file_manifest.sha256`、
`scope_audit.json`。详细根因/修复与限制见 `docs/modules/A16.md` §12 与
`reports/handoff/A16_交接报告.md` 的「第七批返修第一轮」追加。
