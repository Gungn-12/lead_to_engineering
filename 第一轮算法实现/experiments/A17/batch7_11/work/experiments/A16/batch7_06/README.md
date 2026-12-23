# A16 · 第七批返修第六轮（batch7_06）· 撤销状态一致 + 提示事实会话隔离

只读来源：`reports/parallel06/a16.md`、`reports/codex_review/batch7_06/第一阶段追加补修验收.md`、
`extra.py` / `extra.json`、`verify.py`。只改 A16 授权路径；复核目录、其他角色、
原 App、共享契约、历史验收基线只读；未联网/安装、未提交 Git、未启动其它 Agent /
A18/D2 全链/冻结/A19/生产接管。版本 **A16-B7FIX-R5**。

## 从 E 复现/验证

```bash
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  reports/codex_review/batch7_06/extra.py \
  > experiments/A16/batch7_06/extra_after.json
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  -m pytest -p no:cacheprovider tests/unit/A16/ -q
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  reports/codex_review/batch7_03/verify.py
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  reports/codex_review/batch7_04/verify.py
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B \
  reports/codex_review/batch7_06/verify.py
```

## 实际结果（review extra.json 修复前 → extra_after.json 修复后）

| case | before | after |
|---|---|---|
| status_withdrawn / status_cancelled | **next_set_maintenance_observed / true** | pending/null `insufficient_followup_valid_reps` |
| status_retracted | pending | pending（保留） |
| status_confirmed | not_eligible_next_set_prompted | 保留 |
| session_other_False / True | **next_set_maintenance_observed / true** | not_eligible_next_set_prompted / null（两序） |
| session_same_False / True | maintenance / true | maintenance / true（合法同会话新 revision） |
| session_none_False / True | not_eligible | 保留 |
| missing_session_True | **next_set_maintenance_observed / true** | pending / `source_session_missing` |
| missing_session_False | not_eligible | 保留 |

- A16：**190 passed / 0 failed / 0 skipped**（0.56 s；新增 14 条
  `tests/unit/A16/test_a16_batch7_06_review_repair.py`）。
- 上游 A14/A13/A15：**207 passed**；`ruff --no-cache` 通过。
- batch7_03 / batch7_04 / batch7_06 verify 本轮均 exit 0，`batch7_06 failed=[]`。
- 旧 MDC、单位、条件、版本、重复证据保护保留；详情见 `docs/modules/A16.md` §16
  与 `reports/handoff/A16_交接报告.md`。
- 当前证据：`extra_before_reviewer.json`、`extra_after.json`、
  `extra_diff_summary.json`、`verify_batch7_03_after.json`、
  `verify_batch7_04_after.json`、`verify_batch7_06_after.json`、`pytest.log`、
  `pytest_junit.xml`、`upstream_regression.log`、`ruff.log`、`environment.txt`、
  `review_snapshot.sha256`、`file_manifest.sha256`、`scope_audit.json`。

## 限制

合成固定向量 + 真实本地模块离线；无真实设备/视频/EMG/MDC、无 A00 runtime、
无 A18 独立复验、无 A19。withdrawn/cancelled/canceled 与 retracted/superseded
一致排除测量；valid=False 仍保留组级提示事实；缺 session 目标组 record 保守
pending。全库 8 项旧基线失败属 A00/A18 范围，本轮未跑全库未代改。
