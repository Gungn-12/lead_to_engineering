# A11 · batch7_10 并行补修

任务：`reports/repair10/a11.md`。版本保持 **A11-B7-R1**；上游
A09-B7-R5 / A10-B5-R1 / A13-B5-R1 与 batch7_09 一致。

## 修前 → 修后

| 项目 | 修前 | 修后 |
|---|---|---|
| `batch7_10/verify.py` | exit1；`A11.parent_replay`、`A11.session_replay` false | exit0；两项及 control 全 true，`failed=[]` |
| `batch7_09/verify.py` | exit0 | exit0 |
| parent.py（旧父 start4200 在 split 后换新消息重放） | accepted=true、revision3、watermark8200、rest_end4200、active rep-x | accepted=false、reason `next_rep_superseded`、revision2、watermark8100、rest_end4500、active/before_rep_id rep-x-s1 |
| switch.py（A m1 → B m2 → 重放 A m1） | accepted=false，但 session=A、active=[]、epoch2、watermark null | duplicate_message，session=B、active B、epoch1、watermark8000，状态完全不变 |
| A11 全组 | 117 passed | **123 passed**（原 117 + 新 6） |

## 核心修复

- `state.py` 增加按 `(session,current_rep_id)` 隔离的已知 superseded next 集合。
  接受 `supersedes` 子叶后登记旧父；旧父 v1 即使 start 4200 更早、换消息 ID
  重放也只返回 `next_rep_superseded`，不推进 phase revision/水位。集合在后续
  accepted 更新和 reset 后保留，不同 session/current action 不泄漏。
- 会话切换从“开头先 mutate”改为“暂存 target_session，全部校验去重和
  resolve 都通过后在提交点一次完成”。重复消息/冲突/无效输入不改
  session/active/history/message index/revision 水位/epoch/reset_log；
  `duplicate_content` 不再写 message index。合法新内容仍可切回旧 session。
- 新增 `tests/unit/A11/test_a11_batch7_10_replay.py`（6项），并更新旧 batch7_09
  测试中旧父重放的 reason 为 `next_rep_superseded`（同一拒绝语义，未放宽）。

## 文件

- `before_parent.jsonl` / `after_parent.jsonl`：父动作重放修前/修后（含同起点
  4500 对照与移动起点4200）。
- `before_switch.jsonl` / `after_switch.jsonl`：会话 A→B→重放A。
- `before_verify10.*` / `after_verify10.*`、`before_verify09.*` / `after_verify09.*`。
- `before_new_tests.log`（旧源码 5 failed/1 passed） / `after_new_tests.log`（6 passed）。
- `before_a11_group.log`（117 passed） / `after_a11_group.log`（123 passed）、
  `pytest_results.xml`、`after_upstream_regression.log`（286 passed）、`ruff.log`。
- `upstream_snapshot.json`：最终上游和 A11 10 文件逐项 SHA-256、显式汇总算法。
- `result_for_a00.json`：最终源码摘要、已验证范围、delivery_status、
  A00 后续复核范围。
- `scope_audit.json`、`file_manifest.sha256`。

所有 Python 从 E 用 `/opt/anaconda3/bin/python3 -B`、`PYTHONDONTWRITEBYTECODE=1`、
`-p no:cacheprovider`；TMPDIR 设在 `D/tmp`。全库留给 Codex 隔离复验。
证据为当前模块 + 真实 A09 ledger 生成的合成事件，不是真实采集。
