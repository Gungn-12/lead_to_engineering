# A15 → A09 配对快照消费端调用序列（batch7_13 验证后建议）

> 证据等级：合成上下文/合成事件的真实内存调用。以下顺序是**本轮验证后提出的消费约定**；
> A00 runtime 接线、真实 binding/校准/clock 适配尚未实现。计数、`event_units`、组历史永远以
> A09 `active_reps()`/返回 `LedgerResult` 为准，不把 A15 的 `matches` 或 `receipts` 当成已计次。
> 本轮没有修改任何生产源码或测试。

## 1. 前置条件

1. **只消费一个明确 session/set/clock_group**：本轮上下文为合成
   `session_id=sess-a15-integration`、`set_id=set-a15-integration`、
   `clock_group_id=clock-a15-integration`、`t3_wait_ms=500.0`。真实接入必须来自
   A02/A04/binding 证据；不能默认填充或把两个节点共用同一校准/参考（A15 会 `blocked`）。
2. 每个侧事件在 A15 的 `id` 必须与 A09 最终叶 id 相同（如 `rep-L1`），且用真实的
   `revision`（如 L1 rev2）与边界。独立校准/参考/clock 元数据通过**只读副本包装**传入
   A15，字段为 `body_site="upper_arm"`、`calibration_id`、`calibration_version`、
   `reference_id`、`clock_group_id`。**A15-B6-GAP-02 仍未关闭**：A09 `RepetitionEvent.to_dict()`
   不带这些字段，本轮用合成包装层，没有生产适配器；缺失应保持 `blocked`，不能默认真。
3. 调用 A09 的 leaf 更新时须带同 id 的更新 `revision`（A09 `candidate` 入口的 `revision=2`，
   边界为修订后的 `[3020,4220)`）。不要用旧 rev1 叶来给 rev2 receipt 建组。
4. **只消费 finalized，不消费 draft**：A15 `snapshot().pairing` 是所有已接收事件的草稿；
   `snapshot().finalized_pairing` / `snapshot().finalized_receipts` 才是当前已到水位、已过
   T3 等待的最终集合。未设水位时 `finalized_pairing is None`，即使 `pairing.matches` 已有
   L1–R1 候选也不能交 A09。空 `finalized_receipts` 不等于“撤配”；在 `finalized_pairing is None`
   或 `reset_stream` 后的未重结算窗口，不要调用 `replan([])`（空快照在 A09 是有效全量撤配）。
5. `pending_event_ids` 非空表示水位仍只覆盖部分事件；此时 finalized 版本可能只针对成熟子集，
   与 `snapshot.pairing.pairing_version`（全事件草稿）不同。此时不要提交草稿版本，也不要拿
   `new_receipt_ids` 当作完整快照。

## 2. 正常修订/T4 顺序：先同步修订叶，再提交完整 finalized 快照

共同向量实际流程（`experiments/A15/batch7_13/pairing_trace.json` 的 `leaf_then_snapshot`）：

```text
A09 先有当前叶：rep-L1@1 [1020,2220), rep-R1@1 [1000,2200), rep-R2@1 [3000,4200)
A15: ingest r1 → ingest r2 → ingest l1 → advance_watermark(5000)
     → 完整 finalized = [paired(rep-L1@1,rep-R1@1), unpaired(rep-R2@1)]
A09: ingest_pairing_receipts(完整初始 finalized)  // 旧组 L1@1+R1@1，units=2

T4：A15 ingest(rep-L1 rev2 [3020,4220), message_id=l1-rev2, seq=10)
     → revision_updated；新 finalized = [paired(rep-L1@2,rep-R2@1), unpaired(rep-R1@1)]
     → pairing_version=A15-B6-R1:8ef0558f55f2bbe43851e9cb（全部当前收据一致）

调用顺序（已由真实 A09-B7-R5 验证）：
  (a) A09.ingest_candidates(main=[L1 rev2, 3020..4220])
      → 旧组自动 superseded（revision2，status=superseded）；可计完整叶仍3；
        event_units 暂时=3、bilateral_groups=0；新组尚未提交
  (b) snapshot = A15.snapshot()
      condition: snapshot.finalized_pairing is not None and pending_event_ids == ()
      snapshot_receipts = list(snapshot.finalized_receipts)    // 必须全量原样
  (c) A09.replan_pairing_receipts(snapshot_receipts)
      ≡ A09.ingest_pairing_receipts(snapshot_receipts, replace_existing=True)
      → 旧 receipt ids（old paired + old R2 unpaired）进 superseded_pairing_receipt_ids；
        新组 (rep-L1@2, rep-R2@1) 生效；rep-R1 只有 unpaired receipt；
        completed_roundtrip=3、event_units=2、bilateral_groups=1；
        新 pairing_version 与 A15 finalized 完全相同；旧组只在 superseded 历史；
        恰一条 pairing_replan notice，覆盖新组成员、earliest=3000 ms。
```

- `snapshot().finalized_receipts` 是**当前完整集合**，不是历史追加日志。rev1 的两张旧 receipt
  不在 rev2 快照里；rev2 快照恰为 paired(new)+unpaired(R1) 两张。传入 A09 时必须保留全部
  当前收据（包括合法 unpaired 留痕），不要只筛 paired 后冒充完整快照。
- **`new_receipts` 是变化量，不是全量替换集合**。rev2 的 `new_receipts` 在本例恰与新 finalized
  两张相同；但在多组/未变化收据下不能假设它含现有全部。全量替换应使用
  `snapshot().finalized_receipts`，不要用 `new_receipts` 调 replan。
- A15 的 `pairing_version` 是**整个 finalized 快照**的版本（含全量输入、计数和限制），不是
  单组永久版本。新增/成熟无关事件会改变它和收据 id（见 §4）；A09 成员身份核对必须含
  `left_revision/right_revision`，不能只看“组数仍1”。

## 3. 回执、幂等与旧状态拒绝（本轮真实 A09 观测）

| 操作/输入 | A09 实际结果（A09-B7-R5） | 消费端规则 |
|---|---|---|
| 旧叶尚为 rev1 时 `ingest_pairing_receipts(revised.new_receipts)`（默认追加） | `changed=False`；`accepted_evidence_ids` 仍有新两张；paired rev2 被拒 `member_revision_mismatch`（已不是旧的 `member_already_grouped`）；旧 L1@1+R1@1 组、units=2 保持；新 R1 unpaired receipt 是 unpaired 结果 | **旧叶下追加新收据不能当作配对成功**。这是叶顺序错误，不是 A09 丢失；先同步 rev2 叶。不要依赖 `changed=False` 推断“未收 evidence”（accepted_evidence_ids 非空） |
| 叶 rev2 已同步，再用完整快照 replan | 成功：units 3→3→2；旧组 superseded；新组 L1@2+R2@1；R1 不配；旧组历史保留 | 推荐唯一全量替换路径；调用成功后再看 `active_reps()` 确认成员 id+revision 和计数 |
| 重复同一完整快照（原序或逆序） | `changed=False`；没有新组/新 notice；当前组 id、pairing_version、counts、superseded 集合与 notice 集合不变；`duplicate_evidence_ids` 为当前证据 | 快照可安全重放；顺序无关；不能仅凭 `changed=False` 断定所有内部字段未变（见下条顺序观察） |
| replan 后再送旧 rev1 完整快照（`replan` 或 `replace_existing=True`） | 原子拒绝，`changed=False`，notes=`stale_pairing_snapshot_rejected:stale_pairing_snapshot_version`；旧关系不复活；新组/计数不变 | 陈旧快照不能撤新组；重新从 A15 取新 finalized，不要反复重放旧快照 |
| replan 后再默认追加旧 rev1 收据 | `changed=False`；不复活旧组；新组保持 | 旧收据不能解除新状态 |
| A15 重复同 `message_id`（同 payload） | `action=duplicate_message`, `changed=False`, `new_receipt_ids=[]`; snapshot 全量一致 | 幂等，不需要再向 A09 提交新 receipt；`new_receipt_ids==[]` 且 snapshot 未变则无变化 |
| A15 同内容换新 `message_id` | `action=duplicate_event`, `changed=False`, `new_receipt_ids=[]`; snapshot 一致 | 同为无操作，不是新修订 |
| A15 旧 rev1 晚到（新消息号） | `action=stale_revision`, `changed=False`, `out_of_order=True`, `new_receipt_ids=[]`; 叶仍 L1@2、version仍V2 | 旧修订不覆盖新修订；无需把 stale 更新发给 A09 |
| 重复调用 `snapshot()` | `to_dict()` 完全相同，finalized ids/versions 稳定；无副作用 | snapshot 可重复获取，不消耗/发放任何 receipt |

补充（A09 顺序/统计语义，避免消费端误判）：

- **`changed=False` 不等于所有可观察字段逐字节不变**。先默认旧叶追加（被存为新证据但未成组），
  再同步 rev2 叶：A09 会自动重新评估已存新收据并得到新组（units=2/group=1），**没有调用 replan**；
  此时再调用一次 full replan 返回 `changed=False`、无新 notice，但此前为空的
  `superseded_pairing_receipt_ids` 会补成旧两张。计数/组身份稳定，状态字段并非全等；应按返回
  快照核对，不要只看 `changed`。
- 旧的默认追加到旧叶不丢输入：新证据仍进 A09 存储但 paired grouping 被拒。之后正确同步叶，
  A09 全量重算可自动收敛到新组；但这条路径不如先叶后快照原子清晰，**建议不依赖**
  “先追加、等叶到”的偶然收敛，统一用先叶后完整快照。
- 本轮 fresh leaf_then_snapshot 中，旧组由叶修订即 superseded（rev2），新组 fresh revision1；
  随后 replan 的 notice 只覆盖新组成员 L1/R2（旧成员已在叶修订 notice 中）。不要把 notice
  覆盖的 id 集合误当“旧关系没有历史”。

## 4. 水位、成熟度和版本变化：不要消费 draft

真实 `watermark_before_after`（A09 初始有 3 叶，不提交 receipt）观测：

| watermark ms | A15 finalized 配对/收据 | pending | 说明 |
|---:|---|---|---|
| 未设水位（已 ingest r1,r2,l1） | `finalized_pairing=None`, receipts `[]` | L1,R1,R2 | `snapshot.pairing.matches` 已有 L1–R1 草稿，**不可交 A09**；此时若 replan([]) 会被 A09 当有效撤配 |
| 2699 | none, `[]` | L1,R1,R2 | 尚未成熟 |
| 2700 | 单成员 R1 unpaired receipt（version `...f722a461...`） | L1,R2 | R1 的 `end+t3wait=2700` 先成熟；此时 finalized version 与全事件 draft version 不同 |
| 2719 | 同上，无新 receipt | L1,R2 | 未成熟 L1 不足以配对 |
| 2720 | paired L1@1+R1@1（receipt id `...1f60357c...`, version `...09ec513a...`） | R2 | 只有此二成熟；不是最终全快照 V1 |
| 4699 | 同上，无新 receipt | R2 | 离最后事件到期1ms |
| 4700 | paired L1@1+R1@1 + unpaired R2（id 回到 `...72d584b4...` / `...a4b3168c...`, version V1） | 无 | R2 成熟改变的是整个 finalized 快照；成员对仍是 L1@1+R1@1，但 receipt id/version 已变 |
| 5000 | 无新 receipt，仍 V1 | 无 | A09 若未调用收据入口，始终 units=3 groups=0（A15 建议不改计数） |

**关键消费规则**：

- 只从未为 None 的 `finalized_pairing`/`finalized_receipts` 取待提交集合；不要读
  `snapshot.pairing.receipts`/`snapshot.pairing.pairing_version` 当最终版。
- `new_receipt_ids` 是每个 update 新发的有限集合；可能为空而 finalized 非空（duplicate/同一
  watermark），也可能非空但不可用于全量替换。需要全量时始终重取 `snapshot()`。
- **全局 version/ID churn 已实测**：在 2720 与 4700，L1@1+R1@1 成员身份相同，但成熟无关 R2
  使全快照 version 由 `...09ec...` 变为 V1，receipt id 也随之变化。若每次水位都
  `replan(finalized_receipts)`，A09 会在 4700 把旧 2720 组（revision2/superseded）退役并用
  新 version 建同成员新组；completed=3、units=2、active group恰1不变，但 old group id/version
  变化且有 pairing_replan notice。**不允许仅凭 group id 相同判断同一版本，也不要把跨成熟
  阶段的“重述同成员”当重复计次**；A09 counts 是权威。
- 若消费端不愿在中间水位承受这种关系换版，可只在所有预期事件均已成熟（此例 watermark≥4700，
  pending空）后提交一次完整快照；但若必须提前提交，每次也只能提交该时刻完整
  finalized_receipts，且接受旧组成员被新版本取代这一事实。不要把“全局版本变了”当 A09 bug；
  也不能把全程 finalized.version == draft.version 当不变量（中间阶段不等）。

## 5. 失败恢复建议

1. **旧叶/新 receipt 顺序错**：看到 paired receipt `member_revision_mismatch`，不要反复追加或改
   receipt 的 revision 伪装匹配；把 A09 叶按同 id 新 revision/边界同步后再 replan 当前 A15
   快照。若已经先追加，同步叶后 A09 可能自动收敛；仍需调用 full replan 并重新以 A09 实际
   view 确认计数/历史/notice。
2. **A09 `changed=False`/stale 拒绝**：读取 `notes`/`receipt_results` 区分是幂等重放还是
   `stale_pairing_snapshot_rejected:*`；stale 后取新快照，不重试旧版本。崩溃重试同一
   finalized 快照是幂等的。
3. **先只同步叶、尚未 replan**：旧组会暂时 retired、3 叶仍 countable，units暂=3/groups0；
   不要因此重建叶或误认为丢次。接着提交完整新快照即可。
4. **A15 重复/乱序/旧 revision**：`duplicate_message`、`duplicate_event`、`stale_revision`
   都是无新的 finalized receipt；**不要因为 notes 里的 `requires_replay` 重复把旧快照送 A09**。
   本轮发现 A15-B7-13-F01：修订后 `_emitted_matches` 保留旧成员导致后续无操作仍重复该 note。
   判定以 `new_receipt_ids==[]`、snapshot 相同、actual A09 状态为准；该 note 不改变计数/版本。
5. **reset_stream/会话切换**：A15 `reset_stream` 会清 watermark/finalized pairing；`snapshot()
   .finalized_receipts` 会变空，但 `finalized_pairing is None` 是“等待重结算”，不是有效空
   撤配。等待新水位并重新 finalize 后再向 A09 replan。此段是代码语义和 A15 单元测试覆盖的
   消费建议，本轮 **没有** 在 A09 同实例上重放 reset 后空快照的破坏性实验；不要据此声称已
   验证端到端恢复。
6. **传输/存储失败**：未验证真实持久 DB。内存重试应按 `evidence id + pairing_version +
   member revisions`幂等；A09 `replan` 原子性已由 A09 测试和本轮 stale 拒绝支持，但不可将
   本轮合成内存结果外推为掉电持久性保证。

## 6. 已由真实 API/本轮 probe 验证 vs 仍为建议/未覆盖

**本轮已实际验证（合成输入，真实代码）**

- `CoordinationLedger.ingest` 的修订/重复/旧 revision/stale/乱序 flags、`new_receipt_ids` 为空与
  snapshot 稳定性；`snapshot().finalized_receipts` 全量内容、与旧追加的差异。
- A09-B7-R5 的 `ingest_pairing_receipts` 默认追加：旧叶新 paired receipt 被
  `member_revision_mismatch` 拒绝，旧组保持；叶 rev2 自动 supersede 旧组。
- A09 `replan_pairing_receipts` 与 `ingest_pairing_receipts(..., replace_existing=True)` 的完整
  快照成功路径、成员 id/rev 与 pairing_version 核对、R1 unpaired、旧 receipt retired、旧组历史、
  notice、重复同序/逆序幂等、旧快照原子拒绝。
- A09 水位分支下 group 重版但 counts 稳定、最终 replan 后 counts 与组状态。
- 指定 A15 三测试与 A09 `test_pairing_revision.py` 定向执行；见 `command_records.json`。

**仍为建议或未覆盖（不得宣称已验证）**

- A15-B6-GAP-02：A04/A02→A15 的真实独立校准/参考/clock 包装适配器；本轮全为
  `synthetic-v1` 包装。
- A00 runtime ModuleBinding/T1–T4 调度、在线到达顺序/水位、数据库重试、最终用户界面接入。
- 真实设备/摄像头/视频/轨迹、真实时钟残差、真实质量/阶段；未运行 A18 正式验收、D2、冻结、
  takeover、A19 或全库。
- A15-B7-13-F01 只是本轮报告的低严重度 diagnostics 缺陷，未修源码；在修复前调用方不应把
  `requires_replay` note 当每次 dup/stale 都要重 replan 的依据。

**计数口径**：本文的 `completed_roundtrip=3`、`event_units=2`、`bilateral_groups=1` 等均是
A09 `active_reps().counts`/`LedgerResult.counts` 的返回值。A15 只提出关系建议和收据，
从未自行写 count；未提交 receipts 前 A09 stays `event_units=3, bilateral_groups=0`。
