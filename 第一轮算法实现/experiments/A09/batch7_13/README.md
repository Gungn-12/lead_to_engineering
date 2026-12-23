# A09 · batch7_13 同一计次账本的修订与撤回验证

**角色**：A09（连做拆分与统一计次） · **批次**：batch7_13 · **核验日期**：2026-12-23
**模块版本**：A09-B7-R5（只读验证；未改源码/测试/配置） · **状态**：本轮独立探针与断言完成，43/43 预期检查通过、定向 pytest 51/51 通过。

> 本轮是**只读验证**：不修复代码、不改输入/断言/黄金文件，不跑全库或正式验收。
> 唯一写入范围为 `experiments/A09/batch7_13/` 及 `reports/handoff/A09_交接报告.md` 追加一节。
> 所有输入均为**合成记录 + 真实 A15/A09 离线代码**，不是生产接线、真机或独立实测。

## 1. 输入、共同向量与合成上下文

- 根：`/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`（E）
- 读取：`reports/codex_review/batch7_13/A00集成复核验收.md`、`history_probe.py/json`、
  `experiments/A00/batch7_12/historical_failures.json`、原 `A09` 任务书、
  `docs`/`tests` 中 `test_pairing_revision.py`、`test_a15_pairing_integration.py`、
  `test_bilateral_receipt.py`、`tests/integration/a18_acceptance/batch6.py` 的
  `_probe_known_defects`、`experiments/A15/reproduce_a09_integration.py` 与
  `smartmuscle/repetitions/ledger.py`。
- 共同向量（旧探针）：R1 [1000,2200]、R2 [3000,4200]、L1 v1 [1020,2220]；
  A15 `CoordinationLedger.ingest` 顺序 **r1、r2、l1**，`advance_watermark(5000)`；
  随后 L1 v2 [3020,4220]：`message_id="l1-rev2"`、`seq=10`。
- `session_id="sess-a15-integration"`、`set_id="set-a15-integration"`、
  `clock_group_id="clock-a15-integration"`（来自 `experiments/A15/reproduce_a09_integration.py`）。
- **合成补充只用于 A15 配对**：A15 `event()` 给它自己的 `SideEvent` 填了
  `body_site="upper_arm"`、`calibration_id="cal-<side>-upper-arm"`、
  `calibration_version="synthetic-v1"`、`reference_id="ref-<side>-upper-arm"`、
  `clock_group_id`；**A09 leaf 不带这些字段（GAP-02）**，不是生产 enrichment/装配。
- 事件来源：A15 SideEvent 由 `a15.event()` 合成（`source_ids=()`）；
  A09 leaves 来自 `a15.make_a09` 与旧探针的 R2 合成候选
  （`source_path="arm-ring"`, `source_ids=["stream-left-arm"]`/`["stream-right-arm"]`）。
- 全量输入 sha256 在 `readonly_input_sha_before.json` / `..._after.json`；
  `readonly_input_sha_compare.json` 显示 **20/20 文件前后相同**（源代码/测试/报告均未改）。

## 2. 执行命令（cwd 均为 E，环境 `PYTHONDONTWRITEBYTECODE=1`、`TMPDIR=D/tmp`）

完整 argv、exit_code、started_at/finished_at、stdout/stderr 路径见
`command_records.json`。高层命令：

```sh
/opt/anaconda3/bin/python3 -B experiments/A09/batch7_13/build_pairing_trace.py
/opt/anaconda3/bin/python3 -B experiments/A09/batch7_13/verify_expectations.py
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q \
  tests/unit/A09/test_pairing_revision.py \
  tests/unit/A09/test_a15_pairing_integration.py \
  tests/unit/A09/test_bilateral_receipt.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_13/history_probe.py
```

- 退出码：build 0；verify_expectations 0；targeted pytest 0（**51 passed in 0.33s**）；
  history_probe 只读重放 0（与 `reports/codex_review/batch7_13/history_probe.json`
  解析结果完全相等）；hash-after 0。
- 所有原始 stdout/stderr 在 `*.stdout.txt` / `*.stderr.txt`，退出码在 `*.exitcode`。
- 未运行全库、`run.sh`、`mirror.py`、正式验收/冻结/D2/A18/A19/生产接管/其他 agent。
- `pairing_trace.json`：**12 scenarios / 86 step records**；
  `expectation_checks.json`：**43 checks，43 passed，0 failed**（first_failure=null）。

## 3. 关键实测：A09 在同一账本的真实状态迁移

`case=leaf_then_snapshot`（replan 正常快照顺序）逐 step：

| step | changed | units | completed | active group | retired group | notices (latest reason, earliest) | evidence |
|---|---:|---:|---:|---|---|---|---:|
| initial_candidates_ready | None | 3 | 3 | — | — | 2（ingest 1000） | 0 |
| initial_receipts_applied | True | 2 | 3 | L1-R1 | — | 3（ingest 1000） | 2 |
| a15_revision_ingested | None | 2 | 3 | L1-R1 | — | 3 | 2 |
| leaf_revision_applied | True | 3 | 3 | — | **L1-R1 (rev2, superseded)** | 4（ingest 1000） | 2 |
| snapshot_replanned | True | 2 | 3 | **L1v2-R2** | L1-R1 | 5（**pairing_replan**, **3000**） | 4 |
| snapshot_replayed_same_api | False | 2 | 3 | L1v2-R2 | L1-R1 | 5 | 4 |

- **A15 revision 后 A09 仍是旧状态**：`a15_revision_ingested` 时 A09
  `leaf_ids_revisions={rep-L1:1,...}`、旧 L1-R1 组仍 active、units=2；
  `matches` 已经是 `[rep-L1 rev2, rep-R2 rev1]`（A15 新 pairing_version
  `A15-B6-R1:8ef0558f55f2bbe43851e9cb`）。
- **旧 L1-R1 何时失效**：不是 A15 ingest 时；在 A09 收到叶修订候选
  `ingest_candidates(main=[L1 rev2 3020..4220])` 的 `leaf_revision_applied`：
  `changed=True, units=3, groups=[], retired_groups=[L1-R1 rev2 superseded]`，
  receipt-result reason `member_revision_mismatch`，新增
  `RecomputeNotice(reason=ingest, earliest_affected_ms=1000,
  affected_ids=(rep-L1,rep-R1), set_revision=3)`；`evidence` 仍 2（该步不加回执）。
- **L1v2-R2 何时出现**：`state.judge` 的 matches 早已在 A15；A09 的 active
  bilateral group 只在 `snapshot_replanned` 出现：`units 3→2`，group 成员
  `rep-L1 rev2 + rep-R2 rev1`，`retired_groups` 仍保留旧 L1-R1 组（rev2,
  status superseded）；`history` 不是被清空而是保留；
  **notices latest = pairing_replan, earliest_affected_ms=3000,
  affected_ids=(rep-L1,rep-R2), set_revision=4**；evidence 2→4。
- **R1 释放**：replan 后 active group 只有 L1-R2，无任何 active group 含
  `rep-R1`；完成往返仍 3、by_side left=1 / right=2、units=2（R1 作为独立
  右叶仍计入 `completed_roundtrip`，但不再属于聚合组）。
- **活动/退休回执**：initial active `receipt_ids` = initial `new_receipts` 两 id；
  replan 后 active `receipt_ids` = 新 snapshot 两 id，旧两 id 进入
  `retired_receipt_ids`（2 个）且不再出现在 `receipt_results` 的 active 结果中；
  evidence 数为 4。
- **完整状态签名（all fields）**：`snapshot_replayed_same_api.changed=False` 且
  state_signature 与 `snapshot_replanned` 完全相等（counts/leaf/details/matches/
  pairing version/receipts/retired receipts/groups/retired groups/notices/
  receipt_results/evidence/content digests/alternating_relations）。
- **API/顺序矩阵**（fresh 同向量，各重做）：`leaf_then_snapshot`（replan normal）、
  `leaf_then_snapshot_replan_reverse`、`leaf_then_snapshot_replace`、
  `leaf_then_snapshot_replace_reverse` 的 `snapshot_replanned` 状态签名**完全相同**；
  每个同 API replay 都 changed=False。
- **duplicate**：成功后再调 replan normal/reverse、replace normal/reverse 四步
  都 `changed=False`，状态签名与首次成功后相等（notice 仍 5，evidence 4）。
- **stale**：成功后把 old `first.new_receipts` 再交两入口、正反序四步全部
  `changed=False`, `rejected_reasons=["stale_pairing_snapshot_version"]`，
  状态签名不变（units2、L1v2-R2、history1、notices5、evidence4）。
- **混合旧+新无效快照**：把旧 paired receipt 混入 latest，两入口正反序四步
  都 changed=False、`stale_pairing_snapshot_version`、状态签名不变（原子拒绝）。
- **快照提前到（早于叶）**：`snapshot_early_retry_replan`/`..._replace` 的
  `early_snapshot_before_leaf` 被拒
  `stale_pairing_snapshot_member_revision_mismatch`（changed=False，旧组
  L1-R1 仍 active，units2，state 同 a15_revision_ingested），**不改 evidence**；
  随后 `leaf_revision_after_early_snapshot`（units3, retired L1-R1），
  **重试** snapshot 才成功（units2, L1v2-R2）。即快照必须等修订叶，不能假设一次成功。
- **提前 append 对照**：`snapshot_early_append_retry` 先
  `ingest_pairing_receipts(revised.new_receipts)`（旧叶未修订）→ changed False，
  但 **accepted 2 个新 evidence（evidence2→4）**、新 receipt rejected
  `member_revision_mismatch`、旧组仍在；之后 leaf revision 直接把已存的新
  receipts 生效（changed=True, units2, L1v2-R2, notice reason=ingest earliest1000），
  不需要配对 replan；再调 replan(snapshot) changed=False。**append 是增量**
  （提前接收证据，靠后来的 leaf rebuild 生效），与完整快照 replan 路径不同。
- **空快照撤回/恢复**：replan `[]` → changed=True、units3、active groups0、
  retired groups 2（old L1-R1 与新 L1-R2 的 superseded 版本）、notice count 6
  latest pairing_replan earliest3000；再 `[]` changed=False、状态不变；
  `replan(latest)` restore → units2、L1v2-R2 active、notice count7；
  `replace_existing` `[]`→units3、restore `[latest]`→units2（notice count9），
  两 API 均可。恢复后 active group revision 1 且 retired list 有同 id rev2
  superseded（历史保留）。
- **all-step invariants**：86 条 records 的 `completed_roundtrip` 恒为 3、
  by_side left=1 / right=2；`alternating_relations` 恒为 0（本向量只有同步模式）。

## 4. 旧探针是否违反前置条件 / 当前支持的调用顺序

**旧探针违反当前完整快照协议的前置条件**：
`tests/integration/a18_acceptance/batch6.py::_probe_known_defects` 在
`state.ingest(l1-rev2)` 后只把 `revised.new_receipts` 追加给 A09，**从未把
L1 rev2 叶投递给 A09，也从未用 `snapshot().finalized_receipts` 调
`replan_pairing_receipts` / `replace_existing=True`**。所以它看到
`rejected_reasons=["member_revision_mismatch"]`、前后 `bilateral_groups=1`
不是 GAP-01 已关闭的证据：before/after 的 1 组都是旧 L1-R1 组。
`history_probe.json`（以及我们的只读重放 `history_probe_replayed.json`，解析相等）
把 GAP-01 记成 `not_reproduced` 只是因为旧字符串 `member_already_grouped`
不再出现；不能据此认定改配成功。**不要仅按该 status 更新验收基线**。

当前支持/已验证的调用顺序（A09 消费端）：

1. A15 收到 L1 v2 `CoordinationLedger.ingest(..., message_id="l1-rev2", seq=10)`；
   `state.snapshot().pairing.matches` 变为 `rep-L1 rev2 + rep-R2 rev1`。
2. A09 先 `ingest_candidates(main=[L1 rev2 叶])`（同一 session/set/clock；
   leaf 的 id 必须与 receipt `left_id=rep-L1` 一致）：旧 L1-R1 组退为
   `superseded_bilateral_groups`，units 2→3，active groups0。
3. A09 再 `replan_pairing_receipts(state.snapshot().finalized_receipts)`，或
   `ingest_pairing_receipts(snapshot, replace_existing=True)`（**完整当前快照**，
   正常/反序都可）；进入 units2 / active L1v2-R2 / notice pairing_replan
   earliest3000。
4. 同一快照再传：changed=False。旧快照再传：changed=False
   (`stale_pairing_snapshot_version`)。无效新旧混合/缺 revision 快照：原子拒绝。
5. `[]` 可撤配；再送当前完整快照可恢复（保留历史/通知）。
6. 若 snapshot 早于修订叶到达：被拒
   `stale_pairing_snapshot_member_revision_mismatch`，必须叶更新后**重试**。
   （若用 append 提前收新 receipts：证据会先落库、但 not changed/仍拒；
   此后叶更新会把已存 receipts 生效——与完整快照 replan 的通知 reason 不同。）
7. `ingest_candidates`（叶更新）与 `replan_pairing_receipts`/`replace_existing`
   （回执完整替换）是**两个各自原子**的操作，二者**不是同一事务**。调用方需
   保证按 2→3 顺序执行；中间状态（units3、无 active group、旧组 superseded）
   是可达状态，不能把它当原子失败。
8. 不能用 append 增量替代完整快照：它会把新 receipts 提前存入 evidence
   （changed=False），到 leaf 更新时才由 rebuild 自动生效，通知 reason=ingest；
   这不是 `pairing_replan` 完整快照语义。旧探针就是这样与前置条件不符。
9. 调用方必须保同一 `session_id/set_id/clock_group_id` 与匹配的 leaf id；
   需处理 `pairing_version`（A15-B6-R1 hash）变更与旧 snapshot stale；
   不得假设 A09 会猜“未见过且成员修订相同”的旧快照更旧（需 A15/A00 的
   ordering/supersedes 元数据）。GAP-02 的 `body_site/calibration/
   reference/clock_group_id` 字段仍不在 A09 leaf 上，生产装配需 A00/A04/A15
   wrapper；本探针的 context 是合成补充。
10. 定向 tests 确认：`tests/unit/A09/test_pairing_revision.py` 等 3 文件
    **51 passed in 0.33s**；测试通过不代表消除了旧探针的协议外调用，需按上面
    `leaf_then_snapshot` 的调用顺序独立验收。

## 5. 判定（建议，不直接修复）

- **实际结论**：A09-B7-R5 在实际 `leaf_then_snapshot` 流程下，旧 L1-R1 会在
  leaf 修订时被 superseded、L1 rev2/R2 在完整快照后生效、units=2、
  completed=3、历史/通知/evidence 均可复现；两 API 两序一致；重复/陈旧/
  混合无效/空快照撤回恢复均符合任务预期。
- **旧探针**：不满足上述完整快照前置条件，其 `not_reproduced` 不能作为
  GAP-01 closure 证据；需 A18 与 A09/A15 按该流程独立确认后，另立版本化
  基线（保留历史），不要直接改旧断言。
- **建议 A18**：H-2 用 `leaf_then_snapshot` 的逐步观测确认，不要以旧探针
  status 为准；历史断言保留，另建当前版本证据。
- **建议 A15/A00**：确认 oldest snapshot ordering/`previous_pairing_version`
  约定；确认快照仅在修订叶之后交（或由调用方重试）；保留 GAP-02 待办。
- **未覆盖**：真机/视频/实时音频/独立校准、A15/A00 生产 enrichment、全库
  回归（按指令由 Codex 隔离副本）、A18 正式验收、D2、冻结、生产接管、A19。

## 6. 文件与复跑

- 源证据：`pairing_trace.json`（12 case/86 step 全字段）、
  `expectation_checks.json`（43/43）、`command_records.json`、`*.stdout.txt`/
  `*.stderr.txt`/`*.exitcode`、`readonly_input_sha_{before,after,compare}.json`。
- 脚本：`build_pairing_trace.py`（A15 `CoordinationLedger` + A09
  `RepetitionLedger` 的真实 API）、`verify_expectations.py`、
  `run_probe_sequence.py`、`hash_readonly_inputs.py`。
- `result_for_codex.json` 为本轮机器可读结论；`file_manifest.sha256` 列出
  除自身及 `tmp/` 外的全部输出（sha256）。`tmp/` 为空（TMPDIR 已使用但探针
  均为内存对象）。
- 逐 step 关键字段可直接按 case/step 查 `pairing_trace.json["scenarios"]`；
  每条 record 含 `case, step, leaf_ids_revisions, matches, pairing_version,
  receipt_ids, accepted, rejected_reasons, active_groups, retired_groups,
  counts, notices, source`，并附带 `evidence` digest、`receipt_results`、
  `retired_receipt_ids`、`active_alternating_relations`、`null_reasons`
  （A15-only step 的 A09 result 字段为 null 并说明原因）。
