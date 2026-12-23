# A11 · batch7_08 并行补修 · PhaseLedger 识别下一动作修订

任务：`reports/repair08/a11.md`，验收
`reports/codex_review/batch7_08/三角色返修验收.md` Standards 第 2 项。
版本保持 **A11-B7-R1**；上游 A09-B7-R5 / A10-B5-R1 / A13-B5-R1 与 batch7_07 相同。

## 结果

- 修前 `standards/ledger.py`：第 3 行 rev2 返回 `duplicate_content`，active next
  仍 revision1、休息段 available 仍 7600；直接解析为 8600。
- 修后同一脚本：第 3 行 `reason=null`，active next revision2，休息段
  `available_at_ms=8600`，`rest_valid=true`；合法第2版只递增一次 phase revision。
- `reports/codex_review/batch7_08` verify 的 D 内原样副本：
  修前 exit1（A11.revision false，另有 A00 未达标项）；修后 exit0，16/16 true。
- `reports/codex_review/batch7_07/verify.py`：修前/修后反复运行均 exit0。
- A11：修前 100 passed；修后 **109 passed，0 failed，0 skipped，1.19 s**。
- A09/A10/A13 + A14 tempo：**286 passed in 1.78 s**。Ruff 通过。

## 核心改动

- `smartmuscle/phase/state.py`：在 message/content 提前去重之前调用
  `validate_next_rep`，用验证后的规范 next 上下文构造稳定指纹；独立
  `next_source_revisions` 与 `next_source_fingerprints` 水位；同版不同上下文
  `next_revision_conflict`，旧版 `stale_next_revision`，不写 active/history/水位；
  checkpoint/restore/snapshot 包含下一动作水位；reset 保留。
- `smartmuscle/phase/nextrep.py`：规范上下文补入 ordinal、event/end 时间、
  start_uncertainty、supersedes、reason，及有效 session/set/side 归一。
- `smartmuscle/phase/types.py`：序列化 context 比对覆盖全部规范字段。
- 新增 `tests/unit/A11/test_a11_batch7_08_ledger_next.py`（9 项）。

## 文件

- `before_ledger.jsonl` / `after_ledger.jsonl`：修前/修后最小复现输出及 exit。
- `before_verify.json` / `after_verify.json`：D 内 `review_copy/verify.py` 实时
  结果与退出码（`verify.py/boundaries.py/seq.mjs` 原样复制，hash 相同）。
- `before_verify_b7_07.*` / `after_verify_b7_07.*`：上一轮 verify 对照。
- `before_a11_group.log` / `after_a11_group.log` / `pytest_results.xml`：
  修前 100、修后 109 passed。
- `after_upstream_regression.log`：A09/A10/A13/A14 tempo 286 passed。
- `upstream_snapshot.json`、`result_for_a00.json`、`scope_audit.json`、
  `file_manifest.sha256`、`ruff.log`。

本轮所有 Python 均从 E 用 `/opt/anaconda3/bin/python3 -B` 和
`PYTHONDONTWRITEBYTECODE=1`；`TMPDIR` 已设 D/tmp。全库留给 Codex 隔离复验。
本轮是真实 A09 账本/当前模块 + 合成事件，不是真实视频/设备采集证据。
