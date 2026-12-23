# A11 · 第二轮接口兼容回归 · batch7_06

本轮只处理 `reports/parallel06/a11.md` 与 `reports/codex_review/batch7_06/第一阶段追加补修验收.md` 的 A11 接口兼容回归。评审/其他角色目录只读，无 Git 提交，无生产接管。

## 实测对象与结论

- 当前 A09 **A09-B7-R5**（相对 batch7_01 的 B6-R1，4 源文件已变：`smartmuscle/repetitions/{__init__,config,ledger,models}.py`）
- 当前 A10 **A10-B5-R1**、A13 **A13-B5-R1**（相对旧快照零变化）
- 当前 A11 修正后 **A11-B7-R1**，contract 1.0.0，config A11-CFG-B5-R1
- 开始/交付前快照的 A09/A10/A13 tree SHA 一致（见 `upstream_snapshot_start.json`、`upstream_snapshot.json`、`snapshot_diff_from_batch7_01.json`）
- A11 原 69 项在当前上游 **69 passed**；加入 6 项本轮回归后 **75 passed，0 failed，0 skipped，0.98 s**
- A09 A13 回接 + A13 integration/candidates + A14 tempo 相关集成 **42 passed in 0.35 s**
- Ruff 通过；本轮未跑全库（由 Codex 隔离副本统一验收）

## 本轮兼容修正（仅 A11）

- 对实时 A09 active leaf：同 id rev1→rev2 重放；A09 只暴露 rev2 于 `active_reps().events`，`history_events` 保留旧两版。
- A11 `PhaseResolution` 记录 `source_revision/source_status/source_countable/available_at_ms/source_ids/quality` 与模块/配置版本；A01 record 按实际 A09 availability/源 revision 写出并通过 `validate_record`。
- `PhaseInputError("inactive_rep_event")` 拒绝真实 A09 `superseded`/`retracted` 事件；`candidate_rep_revision_mismatch` 拒绝旧 candidates 配新 rep。
- `PhaseLedger` 记录已接受源 revision，对同 rep 的旧源快照返回 `stale_source_revision`，不覆盖 active；重复消息/内容仍幂等。
- 真实 A10-B5 `classify_for_a11` 不可用状态 `predicted_class=None` 不触发 A13；A10 curl 与 A13 合格合成侧拍 turn 600 ms/conf .95 得 pending 粗二分；遮挡/视觉缺席/无可靠信号不造 phases。

所有上游算法都是**真实当前本地代码**，输入轨迹/信号是 A09/A13 既有确定性合成 fixture，**不是真实视频或真实采集证据**，也不是在线/端侧/独立设备实测。

## 文件

- `upstream_snapshot_start.json`、`upstream_snapshot.json`、`snapshot_diff_from_batch7_01.json`：开始/交付前完整版本、源文件摘要。
- `compatibility_evidence.json`：真实 revision replay、A01 record、A10/A13/负控实测。
- `reproduce_upstream_compat.py`、`reproduce_upstream_compat.log`：可复跑证据生成。
- `before_fix_a11_group.log`：修正前原 69 pass；`pytest.log`、`pytest_results.xml`：最终 75 pass；`related_integration.log`：42 pass。
- `result_for_a00.json`：给 A00 的结构化结果与复跑条件。
- `scope_audit.json`、`file_manifest.sha256`、`manifest_check.log`、`ruff.log`。

复跑（从 E；本机 Anaconda Python）：

```bash
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B experiments/A11/batch7_06/reproduce_upstream_compat.py
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider tests/unit/A11/ -q
```

**复跑条件**：结果只对 `upstream_snapshot.json` 中的 A09/A10/A13/A11 tree SHA 成立。
若交付后 A09（或 A10/A13）源码/契约/能力变化，A00/Codex 必须重跑 A11 整组。
