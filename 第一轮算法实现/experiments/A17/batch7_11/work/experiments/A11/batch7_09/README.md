# A11 · batch7_09 并行补修 · 下一动作替代、迟到插入与会话校验

任务：`reports/repair09/a11.md`。版本保持 **A11-B7-R1**；上游
A09-B7-R5 / A10-B5-R1 / A13-B5-R1 与 batch7_08 未变。

## 修前 → 修后

| 项目 | 修前 | 修后 |
|---|---|---|
| `reports/codex_review/batch7_09/verify.py` | exit 1；A11.insert/replace/session/event_record/record_event false | exit 0；failed=[]；A11 五项全 true |
| insert（先 x 8000 后 y 4500） | next_revision_conflict，active next rep-x，休息段 8000 | reason null，active rep-y，ledger/direct rest end 4500 |
| replace（父 rep-x split 为 s1/s2） | next_revision_conflict，仍引用父 rep-x | reason null，引用首子 rep-x-s1，rest end 4500 |
| other-session | 误接纳，watermark 8000 | next_rep_session_mismatch，state_unchanged true |
| 同 session event↔record 双方向 | 第二项 next_revision_conflict | 第二项 duplicate_content，revision1，watermark8000 |
| 上轮 16 项 verify08 原样副本 | 16/16 true | 16/16 true |
| A11 全组 | 109 passed | **117 passed** |

## 核心修复

- `state.py`：下一动作 revision 水位按 `(session,next_rep_id)` 分 key，不跨 ID 比裸
  revision；关联变更层要求 `incoming.supersedes` 包含当前 next id（split 子叶）
  或 `incoming.start_ms < 当前 next.start`（迟到插入），否则
  `next_association_conflict`。后者不写 active/history/watermark。
- 账本/候选有效 session 补入正式 A01 缺失 session_id 的 context，统一用于
  validate、指纹、resolve、next_rep_ref、to_a01_records。other-session 被
  `next_rep_session_mismatch` 拒绝且 checkpoint 原样恢复。
- 新合法关联 phase revision 只 +1，保留 `supersedes_revision`；休息段来源、
  before_rep_id 与 available 更新。旧父/旧关联重放不复活；同 ID v1→v2
  7600→8600 继续通过。
- `nextrep.py`：`validate_next_rep` 增加可选 current_session；`snapshot()` 增加
  `next_rep_revisions`（按 next id 水位），旧 `next_source_revisions` 仅作标量
  高水位诊断。`resolver.py`/`types.py` 协同使用有效会话。

## 文件

- `before_verify*` / `after_verify*`：batch7_09 verify 修前/修后（stdout/stderr/exit）。
- `before_verify08*` / `after_verify08*`：上轮 verify08 原样副本结果；
  `review_copy_08/{verify08.py,boundaries.py,seq.mjs}` hash 与原文件一致。
- `before_insert.jsonl`/`after_insert.jsonl`、`before_replace.jsonl`/`after_replace.jsonl`、
  `before_session.json`/`after_session.json`、`before_spec_ledger`/`after_spec_ledger`：
  修前/修后最小真实 A09 复现。
- `before_a11_group.log` / `after_a11_group.log` / `pytest_results.xml`：
  修前 109、修后 117 passed。
- `after_upstream_regression.log`：A09/A10/A13 + A14 tempo，286 passed。
- `upstream_snapshot.json`：最终上游和 A11 文件摘要（A11 tree
  `e6b1627f...10594`）。
- `result_for_a00.json`：最终源码摘要、已验证范围、delivery_status 与 A00 复验提示。
- `scope_audit.json`, `file_manifest.sha256`, `ruff.log`。

所有 Python 从 E 用 `/opt/anaconda3/bin/python3 -B`、`PYTHONDONTWRITEBYTECODE=1`、
`-p no:cacheprovider`；TMPDIR 设在本目录 tmp。全库留给 Codex 隔离复验。
证据是真实当前模块与 A09 账本生成的合成事件，不是真实采集。
