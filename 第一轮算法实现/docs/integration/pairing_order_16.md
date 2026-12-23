# A15 → A00 → A09 配对快照顺序（repair16）

> 2026-12-23 · A00。范围：合成上下文、同一 Python 进程内的真实内存账本调用，**不是**
> 真机、持久化、生产接线或全链验收。业务归属不变：A15 只给配对建议；A09 是叶、组、证据、
> 历史与计数的唯一拥有者；A00 只装配与生命周期把关。公共契约与生产开关未改。

## 1. 问题与唯一推荐路径

原 `snapshot().finalized_receipts` 是某水位/修订时刻的 finalized 快照。先提交 5000 ms
的完整快照、再提交此前未见的 2700 ms 成熟子集（成员修订仍匹配），A09 曾从 units=2
误变为3。摘要大小、水位大小、是否已见都不能证明未见旧快照的顺序，也不能用“禁所有子集/
单侧”代替。

唯一推荐调用：

```python
from smartmuscle.pipeline.pairing_order_16 import submit_pairing_snapshot

snap = a15.snapshot()              # 只消费 finalized；先更新 A09 修订叶，再取此快照
submission = submit_pairing_snapshot(a09, snap, api="replan")
# api="replace" 等价走 ingest_pairing_receipts(..., replace_existing=True)
if submission.submitted:
    result = submission.ledger_result     # A09 LedgerResult；counts/notice 以它为准
elif submission.status == "waiting_unsettled":
    pass                                  # reset_stream 后等待新结算，绝不送 []
```

- 返回 `PairingSubmission.status` 为 `waiting_unsettled`、`blocked_precondition` 或
  `submitted`；只有 `submitted` 带 A09 `ledger_result`。跨 session/set 或缺顺序字段的
  snapshot 不会调用 ledger。
- `snapshot.finalized_pairing is None`（含 `reset_stream` 后）是未结算，**不是空撤配**：
  不要调用 A09，不要送 `[]`。等新的 `advance_watermark` / finalize 产生 finalized 快照。
- `pending_event_ids` 非空说明当前只覆盖成熟子集；它是当时有效的有序 finalized 整体，
  可以送，但下次更高 seq 的 snapshot 会替代它。不要送 `new_receipts`（增量）冒充满量。
- `api="replan"` 与 `api="replace"` 均为 A00 同样构造的有序 envelope 的完整替换；二者
  不混用。默认增量 `ingest_pairing_receipts(..., replace_existing=False)` 不属于本入口。
- 修订顺序仍是“先同步 A09 叶，再 replan 最新完整快照”；`replan` 失败或被拒绝后，读取
  `notes`/`receipt_results`，修好叶状态再重试同一新 snapshot。**旧快照永不在重试时回填**。
  A00 不代替 A09 决定计数或关系。

## 2. 顺序字段（与 `experiments/A00/batch7_16/contract.md` 一致）

A15 `CoordinationSnapshot` 新增 `snapshot_seq: int | None`；未结算为 None。每次产生新
finalized 快照时，由 ledger 唯一给出严格增大的序号（无变化 snapshot、重复、stale 不增）；
现有 `generation` 在 `reset_stream`/`start_session`/`start_set`/`reset` 增长。排序键是
`(generation, snapshot_seq)`，不使用墙钟、进程全局、哈希或列表顺序。同水位的新修订会有
更大 seq，能正常接受；更小 seq 或更低 generation 的旧快照会被原子拒绝。

`snapshot().finalized_receipts` 的每个 receipt 在 **`payload["pairing_order"]`** 带同一个
`a00.pairing_order.v1` 块：`schema_version, session_id, set_id, generation, snapshot_seq,
snapshot_version, watermark_ms, finalized_set, pending_count`。`snapshot_version` 等于该
snapshot 的 `finalized_pairing.pairing_version`，`pending_count=len(pending_event_ids)`。
该块不是证据 identity：`id` 与原证据摘要/冲突判断不因块改变（A09 按约定排除这个
metadata 后做摘要）。A15 `CoordinationUpdate.new_receipts` 仍是旧的增量形态，不加块。

空集合也必须能带顺序。`ordered_pairing_snapshot_envelope(snapshot)` 返回：

```json
{"schema_version": "a00.ordered_pairing_snapshot.v1",
 "pairing_order": {"schema_version": "a00.pairing_order.v1", "...": "..."},
 "receipts": []}
```

`receipts` 非空时就是 `list(snapshot.finalized_receipts)` 且每项带同块；A00 会核对块
一致。真正撤配用已结算的 envelope（可为空 receipts）；`finalized_pairing is None`
没有 envelope。旧的显式 `replan([])` 空列表撤配继续兼容（无顺序信息，不提供跨水位保护）。

## 3. 重置边界

| 事件 | A15 | A09 | A00 应做 |
|---|---|---|---|
| `reset_stream`（同一会话集合的流重置） | generation++; watermark/finalized=None；保留已发/历史语义 | 保留顺序高水位；保留确认叶等既有语义 | 等下一个水位后把新代 finalized snapshot 交入。低水位也合法；旧代迟到因 generation 更低被拒。等待期间不送空。 |
| `start_session` / `start_set` / `reset` | generation++; 换范围/清状态 | `_reset_state` 清顺序与当前范围状态 | 两边同样切换；旧范围 snapshot 由 scope mismatch 挡住。 |
| 无变化 `advance_watermark(同值)` / 重复消息 | `snapshot_seq` 不增，不产生新块 | 重放同 seq 同内容幂等，无通知/计数变化 | 可重复提交同一 snapshot。 |
| 同水位修订 | 同 generation，新 `snapshot_seq` | 通过顺序门槛；仍由叶修订/成员检查决定具体结果 | 先同步叶再交新 snapshot；失败不消耗 seq。 |

**重置后低水位**：旧代 `(g,n)` 之后的新代 `(g+1,m)` 能通过，不比较 watermark 大小。**旧代
迟到**：任何 `generation < 已接受 generation` 的 snapshot（包括仍指向旧叶状态的）整体
拒绝；当前没有组时也保留该高水位，防回退。`reset_stream` 不清顺序状态，`start_*`/`reset`
明确建立新范围。A00 gate 无状态，只做 scope/finalized/metadata 组装，最终顺序状态归 A09。

## 4. 能保证与不能保证

**本轮代码/契约保证（内存合成输入）**

- 有序 snapshot 的未见过旧水位子集、低 seq、旧代、同 seq 不同内容都被两完整替换入口
  原子拒绝：`changed=False`、`accepted_evidence_ids=()`，叶/组/证据/历史/退休/通知/计数/
  顺序状态不变。拒绝原因为 `stale_pairing_snapshot_*` / `pairing_order_*` 明确 notes。
- 合法同水位修订被接受并产生一条正常的 `pairing_replan` 通知；重复同内容无新通知。
- 合法单侧未配对、真正空撤配/恢复、默认增量、旧证据 ID/摘要、旧拒绝原因仍保持；不把
  全部子集或单侧一律禁止。
- 任意 list 顺序/反转不影响结果（每 receipt 自带块）；A00 envelope 可用于空 receipts。
- 叶失败重试不提前写顺序状态；A09 顺序状态在 reset_stream 后保留并在 start_*/reset 清。

**不能保证 / 未覆盖**

- 不保证伪造合法顺序字段的错误输入；没有签名/跨进程证明，也不新增进程全局或墙钟。
- 不保证失去内存顺序后的重启恢复、持久 DB、真实并发、掉电重试、真实设备/摄像头/校准；
  GAP-02 仍为合成上下文、未关闭。没有 D2、正式 A18、冻结、生产接管、A19 或全库 pytest。
- **无块的裸 legacy 列表**没有顺序，只保留旧行为，不能跨水位防回退；已进入有序模式后
  把无块列表当完整替换会被拒绝（空 `[]` 显式 legacy 撤配例外仍保留）。不要把旧列表
  反序列化回无块形态后声称安全；A15 新 snapshot 的每个 receipt 都带块。
- A00 不验证或复写 A15 的配对算法，也不重算 A09 计数；只信任同一进程内 A15 snapshot
  的 source metadata 并交 A09 顺序状态机决定接受/拒绝。

## 5. 对应证据与当前状态（batch7_16）

- 约定：`experiments/A00/batch7_16/contract.md`（2026-12-23 16:28:56 发布，末行 READY，之后未改）。
- 本轮新增：`smartmuscle/pipeline/pairing_order_16.py`、`tests/pipeline/test_pairing_order_16.py`、
  本文件；A00 包导出见 `smartmuscle/pipeline/__init__.py`。未改 A09/A15 实现。
- 已保存修前证据：`experiments/A00/batch7_16/pair_before.json`（原 pair.py；watermark 4 个
  未见行 units 2→3）、`verify15_before.json`（19/19 通过，但
  `watermark_observation_only` 显示未见旧子集风险）、`before_summary.json`、
  `source_before.sha256`、`targeted_before.log`（249 passed）、`pytest_before.log`（新回归修前红）。
- **联合验证阻塞**：在约定 READY 后按任务等待两端交付，最多20分钟、每20秒检查；期间
  `experiments/A09/batch7_16`、`experiments/A15/batch7_16` 及其 file_manifest.sha256 均未出现
  （见 `wait_for_deliveries.json`）。因此**没有运行最终联合验证**，没有 `joint_validation.json`、
  `test_after.*`、`verify15_after.*`；不能声称修后 pair.py/verify15 通过或两端 manifest 匹配。
- 复跑入口：`experiments/A00/batch7_16/rerun_joint_validation.sh`。等两份 manifest 生成并通过
  `shasum -a 256 -c` 后，从 E 运行。只跑定向测试与只读探针，不运行全库 pytest。
- 旧回归 `reports/codex_review/batch7_15/verify.py` 与 `batch7_14/pair.py` 的修前实跑原样在 D；
  修后结果待两端交付后补测，不能用修前结果代替。
