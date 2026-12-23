# A11 · batch7_11 并行补修 · 多版本历史内容重放

任务：`reports/repair11/a11.md`，验收
`reports/codex_review/batch7_11/双角色补修验收.md` Spec 第1项。
版本保持 **A11-B7-R1**；上游 A09-B7-R5 / A10-B5-R1 / A13-B5-R1 与 batch7_10 相同。
A11 源码 tree 最终 **c26f3cfb36836be5f07803ce3aa2e74d9005436cea969acb26f48c15200d790e**。

## 修前 → 修后

| 项目 | 修前 | 修后 |
|---|---|---|
| `batch7_11/verify.py` | exit1；`A11.old_content_new_id=false`, `A11.original_time=false`；latest/original_id true；另有 A17 未过 | exit0；A11 四项+control 全真，failed=[] |
| `batch7_10` / `batch7_09` verify | exit0 / exit0 | exit0 / exit0 |
| history old_content_new_id (8600) | accepted=true、session A、phase v3、epoch2、watermark8600、B消失 | accepted=false、changed=false、duplicate_content、保持 B/epoch1/watermark8500 |
| history original_time (8000) | accepted=true、A v3、epoch2、watermark8000 | accepted=false、duplicate_content、保持 B/epoch1/watermark8500 |
| history fresh | accepted切回A v2/epoch2/watermark8600 | 相同，保留 |
| A11 全组 | 123 passed | **130 passed**（123+7） |

## 修复

- `state.py` 为每个 `(有效 session, 当前 rep_id)` 保存所有已接受输入指纹集合
  `_content_fingerprints`，而不是只看最新 `_fingerprints`。成功提交点才追加，
  checkpoint/restore 和 snapshot 包含，reset 保留，按 session/action 隔离。
- 在自动修订（`revision is None`）路径、通过 next 关联/修订检查后，如果
  incoming fingerprint 命中任一历史指纹 → `duplicate_content`，accepted/
  changed/session_switched false，不改 active/history/所有索引/epoch/watermark/
  reset_log，不占新 message id。无 message_id 也以指纹识别。
- 显式 revision 保持原契约（stale/conflict/future revision 可接受）；旧 message id
  → duplicate_message，同 id 异内容 → duplicate_message_conflict。
- 新增 `tests/unit/A11/test_a11_batch7_11_history_replay.py`（7项），另覆盖
  无 ID、多修订、reset、异常回滚、跨会话同名 rep、同消息冲突、fresh 切回。

## 文件

- `before_history.json` / `after_history.json`（及 exit/stderr）：五组轨迹。
- `before_verify11.*` / `after_verify11.*`、`before/after_verify10.*`、`before/after_verify09.*`。
- `before_new_tests_clean.log`（旧源码 4 failed/3 passed）、`after_a11_group.log` /
  `pytest_results.xml`（130 passed）、`after_upstream_regression.log`（286 passed）、`ruff.log`。
- `before_a11_group.log`、`before_pytest_results.xml`（修前123）。
- `upstream_snapshot.json`、`result_for_a00.json`、`scope_audit.json`、`file_manifest.sha256`。

所有 Python 从 E 用 `/opt/anaconda3/bin/python3 -B`、`PYTHONDONTWRITEBYTECODE=1`、
`-p no:cacheprovider`；TMPDIR 在 `D/tmp`。全库留给 Codex 隔离复验。
本轮是当前模块+真实 A09 账本的合成输入，不是实采。
