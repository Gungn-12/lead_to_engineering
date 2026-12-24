# repair16 跨水位配对快照顺序 · A00 集成约定 v1

发布日期：2026-12-23。依据 `reports/repair16/common.md`、`reports/codex_review/batch7_16/A09补修独立验收.md`、
`reports/codex_review/batch7_14/pair.py` 的 delayed、`experiments/A15/batch7_13/caller_sequence.md`。
本文件是 A09/A15 可直接编码的接口定稿，**发布后不改写**。只增加本地 Python 字段/行为，
不改 contracts/v1、旧证据、旧默认语义或业务归属。A09 独占关系和计数，A15 只产生建议与顺序证明。

## 1. 为什么需要顺序（不允许猜）

原 `snapshot().finalized_receipts` 是当时的 finalization，A15 随后继续成熟/修订会使
同一旧快照失去“当前全量”的资格。单靠 `pairing_version` 摘要、水位大小、ID 大小或
是否曾经见过，不能证明一个**未见过的旧快照**比当前快照旧：原 pair.py 在 5000 ms 提交
足够后，再交 2700 ms 的成熟子集（成员修订仍相同）会把 A09 units 从2变3。不能以
“拒绝所有子集/单侧/未配对”替代（合法单侧未配对、成熟子集、撤配与恢复都要保留）。
需要来源端给每个 finalized snapshot 一个不可猜的**逻辑顺序**，消费端把它持久化并原子比较。

## 2. A15 来源端：最小新字段

A15 的 `CoordinationSnapshot` 新增一个字段（位置：dataclass `CoordinationSnapshot`，
放在现有字段末尾，默认 `None`）：

```
snapshot_seq: int | None       # 该 finalized snapshot 的逻辑序号；None=当前未结算
```

- `snapshot_seq` 必须为正整数（`bool` 不算 int），由 `CoordinationLedger` 自己管理，不使用
  wall clock、进程全局、随机数或哈希大小。它**只**在产生新的 finalized snapshot 时严格增大
  （同一次无变化的 `snapshot()`/重复消息/duplicate/stale/无变化 `advance_watermark` 不增）。
  第一次 finalized 为 1；后续提交新的成熟集合、水位推进导致的成熟集合变化、同水位合法修订
  （membership/revision/version 变化）、finalize_set 等均取一个**此前未用过的更大值**。
  重置/session/set 只使现有 `generation` 增长，`snapshot_seq` 不必归零；`(generation,snapshot_seq)`
  永远不能复用来表示另一个 finalized 内容。未 finalized 时 `snapshot_seq=None`，且不得有
  finalized receipts（A15 现有 `finalized_pairing is None` / `pending_event_ids` 语义不变）。
- A15 现有 `CoordinationSnapshot.generation` 就是**生命周期代次**：`reset_stream`、`start_session`、
  `start_set`、`reset` 均按现有规则使它增长；同一代内不改变。不要另造互相矛盾的 generation。

### 2.1 每个 receipt 的排序块（必须随 dict 走）

A15 在 `snapshot().finalized_receipts` 返回的**每个 receipt** 的 `payload` 内加入一个
**非身份**排序块（payload 是 A01 允许的 free-form JSON；不改 receipt 的 id/revision/所有
原字段）。位置和其他 payload 键并列：

```python
receipt["payload"]["pairing_order"] = {
    "schema_version": "a00.pairing_order.v1",  # str，固定值
    "session_id": session_id,                  # str，= snapshot.session_id = ledger.session_id
    "set_id": set_id,                          # str，= snapshot.set_id = ledger.set_id
    "generation": snapshot.generation,          # int >= 0
    "snapshot_seq": snapshot.snapshot_seq,      # int >= 1（同 snapshot 的所有 receipt 必须相同）
    "snapshot_version": snapshot.finalized_pairing.pairing_version,  # str，非空
    "watermark_ms": snapshot.watermark_ms,      # float 或 null，仅记录，不用于排序
    "finalized_set": snapshot.finalized_set,    # bool
    "pending_count": len(snapshot.pending_event_ids),  # int >=0
}
```

- 同一 finalized snapshot 的所有 receipts 必须有**完全相同**的 `pairing_order` 值；
  `snapshot_version` 必须等于该 finalized snapshot 的 `finalized_pairing.pairing_version`。
- `snapshot().finalized_receipts` 的每个 dict 必须带这个块；`snapshot().to_dict()["finalized_receipts"]`
  同样带。A15 `CoordinationUpdate.new_receipts`/`new_receipt_ids` 是增量 legacy载体，**不添加**
  本块、内容与旧语义不变；不要用它当全量。`_update` 返回的旧 receipt 对象/此前快照不可被
  后续修改（新块必须在 snapshot 投影处做独立拷贝，不能改 `finalized_pairing.receipts` 的原 dict）。
- 这个块是 transport metadata：**receipt 的 `id` 不变，证据摘要 identity 不因它改变**。
  A09 计算 `evidence_digest`、`_sha1(raw)`、重复/冲突比较时，须用去掉
  `(kind=="bilateral_relation_receipt")` 的 `payload["pairing_order"]` 后的等价 raw；旧 raw
  无块时摘要完全同旧实现。A01 evidence schema 仍通过（payload 允许附加对象）。

### 2.2 A00 使用的有序快照 envelope（空集合也必须能带顺序）

A15 不改旧 `snapshot().finalized_receipts` 的列表形态。另提供（或由 A00 在其上空构造同形）
一个**有序快照 envelope**，仅当 `snapshot.finalized_pairing is not None` 才可产生：

```python
{
  "schema_version": "a00.ordered_pairing_snapshot.v1",
  "pairing_order": { ...上面第2.1的同值块... },
  "receipts": list(snapshot.finalized_receipts),  # 可为 []；receipt 各自也带同块
}
```

正确构造：`pairing_order = snapshot.finalized_receipts[0]["payload"]["pairing_order"]`（非空时），
空集合时由 `snapshot.generation / snapshot.snapshot_seq / snapshot.finalized_pairing.pairing_version /
snapshot.watermark_ms / snapshot.finalized_set / len(snapshot.pending_event_ids) / session_id / set_id`
按第 2.1 同一公式构造。A00 `smartmuscle/pipeline/pairing_order_16.py` 的 helper 负责本构造。
**真正撤配/空集合** = 已结算(`finalized_pairing` 非空)且 receipts=[] 的 envelope（必须保留
order 块）；**未结算** = `finalized_pairing is None` ⇒ 没有 envelope，不要调用 A09（尤其不能
以 `[]` 冒充撤配）。旧 `replan([])` 显式空列表的 legacy 语义仍保留（见 §3.4）。
`finalized_receipts` 的纯 list（含经 `list()`/反序）仍带有每个 receipt 内的 `pairing_order`；
`snapshot_seq` 不是容器对象属性、必须不依赖 list 保留顺序。A00 推荐路径则总是送 envelope。

## 3. A09 消费端：完整替换入口的顺序守卫

### 3.1 入口、签名和顺序

只对**完整替换**入口启用顺序校验，二者必须等价：
`RepetitionLedger.replan_pairing_receipts(receipts)` 与
`ingest_pairing_receipts(receipts, replace_existing=True)`（现有签名不加必填参数）。
A00 的推荐调用是 envelope；旧 `list/tuple/finalized_receipts` 的每元素 `payload.pairing_order`
同样必须被识别（即使转 list、反序、`deepcopy`；pair.py 的未改名旧调用也在内）。
默认增量 `ingest_pairing_receipts(receipts, replace_existing=False)` 与
`ingest_candidates(evidence=...)` 保持旧语义，**不进入完整快照顺序状态机**、不消耗/推进顺序；
A15 `new_receipts` 仍走旧增量。

对完整替换输入先做**现有** evidence/schema/版本/成员/互斥检查（不写状态）；若原检查会拒绝，
保持原拒绝理由与原子性。其后、任何写入前做顺序检查：

1. envelope 的 `schema_version=="a00.ordered_pairing_snapshot.v1"` 时，对象必须是 mapping，
   `receipts` 是 list/tuple（允许空）；`pairing_order` 为块。envelope 的块必须与所有 receipt
   内块的**值相等**（非空时）；块校验失败/混合(一部分有、一部分无)/不一致都不写、不得猜顺序。
2. 非 envelope 的旧列表：若**所有** receipt 都无 `payload.pairing_order` → **legacy 无顺序模式**：
   完全保留旧行为（因为无法凭空补顺序）；若有任一个 → 必须**每个**都有且完全相等，否则整批
   拒绝。若 block 出现但结构/字段非法 → 拒绝。
3. 块结构（`pairing_order` Mapping，字段严格/类型如上）：`schema_version=a00.pairing_order.v1`；
   `session_id==ledger.session_id`，`set_id==ledger.set_id`；`generation` 为 int>=0（bool 不算）、
   `snapshot_seq` 为 int>=1（bool 不算）、`snapshot_version` 非空 str；`watermark_ms` 为有限
   非负 float/int 或 None；`finalized_set` 为 bool；`pending_count` 为 int>=0；
   `snapshot_version` 必须等于所有 receipt payload 的 `pairing_version`（如有）。
   缺少/错误类型不要 coerce，返回明确拒绝原因。不得按哈希/ID 大小或 watermark 大小排序。
4. **与账本持久顺序比较**：在 `RepetitionLedger` 持久化每个 current session/set 的最后已接受
   `pairing_order`（建议 tuple `(generation, snapshot_seq)` 及对应 snapshot signature/version）。
   `generation` 增长优先于全部旧代；同一代用 `snapshot_seq`：
   - 无已存顺序：可接受 first ordered 快照（若此前是 legacy 未加序，也允许在这里进入有序模式）。
   - incoming generation < stored generation：拒绝（旧代迟到），即使 seq 更大。
   - 同 generation 且 seq < stored seq：拒绝（旧序/跨水位迟到子集）。
   - 同 generation、seq == stored：只有与上次已接受快照的内容等价（忽略 `pairing_order` 块）
     才允许为幂等重复；内容不同（version/规范化 receipts 不同）要拒绝（冲突，不得猜）。
   - seq > stored（同 generation），或 generation > stored：通过顺序门槛；继续现有 snapshot
     验证后接受，并设/更新顺序状态（即使最终 `changed=False` 仅是等价的无操作，也可更新顺序）。
   - `reset_stream` 不清除顺序状态（generation 增长后可接受低水位新代；旧代永久拒绝）；
     `start_session/start_set/reset` 的 `_reset_state` 清除/隔离该会话集合的顺序状态。
     如果当前无组了仍须保留已存顺序，防“无组时回退”。
5. **只在实际全部通过并走到提交时才更新顺序状态**：任何 evidence/member/version/order 拒绝，
   以后同一正确 ordered snapshot 的 seq 仍可重试；不能因失败先消耗序号。失败/拒绝必须
   `changed=False`、`accepted_evidence_ids=()`（空），组、叶、evidence、history、superseded、
   notice、counts、序号状态全不改。接受的幂等重复同样不新增 notice/count。
6. 新拒绝全部是 `LedgerResult` 原子拒绝（不抛未捕获异常），notes 采用既有前缀风格：
   - `stale_pairing_snapshot_rejected:stale_pairing_snapshot_generation`
   - `stale_pairing_snapshot_rejected:stale_pairing_snapshot_order`
   - `stale_pairing_snapshot_rejected:pairing_order_conflict`
   - `stale_pairing_snapshot_rejected:pairing_order_mixed`
   - `stale_pairing_snapshot_rejected:pairing_order_invalid`
   现存的 `stale_pairing_snapshot_version` / `member_revision_mismatch` 等拒绝理由要保持。
   **若既有旧校验先拒绝，可保留旧理由**；只要 `changed=False, accepted_evidence_ids=[]` 且原子不变。

### 3.2 明确边界与不变量

- **成熟子集**：允许提交当时最新有序的 finalized 子集（`pending_count>0` 也可）——只要其
  `(generation,snapshot_seq)` 是当前最高。等更高序位的快照被接受后，旧子集必拒绝。不要把
  `pending_event_ids` 或 `new_receipt_ids` 当全量；完整替换只送全量 finalized_receipts，
  不用增量。不得以拒绝全部子集代替顺序保护。
- **真实撤配**：`finalized_pairing` 存在而 receipts 可为空（envelope 仍带合法顺序，可为空集合）；
  接受空 envelope 意味着 A09 按完整快照清活动 receipt（旧合法空 `replan([])` 语义保留）。
  **未结算** `finalized_pairing is None` 没有有序 envelope，绝不能调用/以空撤配；等待下一个水位。
  A15 `reset_stream` 后 `finalized_pairing=None`、`pending` 窗口均不交出旧块。
- **同水位合法修订/改配**：同一 watermark 内 A15 每次真实新 finalized 快照必须得到更大
  `snapshot_seq`（如 revision 造成 members/version 变）。A09 接受 seq 更高者并正常按修订重整
  /发一条 `pairing_replan` notice；不得用 watermark 相等就把新快照当 stale。
- **排序/反序/重复**：顺序只看 block，不看列表顺序；反序、list()、duplicate 同块同内容的结果
  与正序一致。同一快照重放不得新增 notice/计数；同 seq 不同内容为冲突拒绝。
- **旧输入兼容**：**未曾接收过 ordered snapshot** 时，无块旧列表的旧 replan/replace 行为保持
  原样（合法单侧未配对、旧成员错误理由/原子性、空 `[]` 显式撤配、默认 append 均保持）。
  **已进入 ordered 模式后**，无块的旧列表不再有可证明的顺序，完整替换应整批拒绝
  `pairing_order_mixed`/`pairing_order_invalid`（不冒充知道旧顺序）。unmarked legacy 只保旧
  行为、不提供跨水位保护；`snapshot().finalized_receipts`（含新块）不是 unmarked。
- `snapshot_seq` 由 A15 权威，A09 不相信 caller 自造的“比当前快”的数字——但只有 A15 是
  同进程可信源；没有签名/跨进程证明。**不可保证**：被伪造成合法字段的更旧数据、跨
  进程/重启后丢失的内存顺序、没有新 `snapshot_seq` 的旧数据、真机/持久 DB/并发传输。
  不要新增进程全局或墙钟。

## 4. A00 推荐唯一调用例（`smartmuscle/pipeline/pairing_order_16.py`）

```python
from smartmuscle.pipeline.pairing_order_16 import submit_pairing_snapshot

# snapshot 来自同一个 A15 CoordinationLedger；leaf 更新必须先于它。
# api="replan" 与 api="replace" 只是两个等价完整替换入口，推荐默认 "replan"。
out = submit_pairing_snapshot(ledger, snapshot, api="replan")
# out.status: "waiting_unsettled" | "blocked_precondition" | "submitted"
# 仅 status=="submitted" 时 out.ledger_result 是 A09 LedgerResult。
# out.order 是本次 pairing_order 块（waiting 时 None）；snapshot scope/missing order 不会调用 ledger。
```

1. `snapshot.finalized_pairing is None` → 返回 `waiting_unsettled`，**不调用** A09；
2. `snapshot.session_id/set_id` 必须与 ledger 当前相同，`snapshot.snapshot_seq` 必须为正 int；
   A00 以 §2.2 envelope + snapshot 字段组装；不匹配/缺块 → 返回 `blocked_precondition`（说明
   `scope_mismatch` / `pairing_snapshot_unordered`），不调用、不写。
3. 通过则调用 `ledger.replan_pairing_receipts(envelope)` 或
   `ledger.ingest_pairing_receipts(envelope, replace_existing=True)`；把 A09 的 LedgerResult 原样
   返回，**不在 A00 重算 counts/替代 A09 判定**。A00 gate 无进程全局、无 wall clock、无自有
   持久计数；顺序的最终所有权是 A09 ledger state。
4. 重置：换 A15/A09 session/set 时两边分别调用各自 `start_session`/`start_set`/`reset`（A09
   清顺序状态；A15 generation++）。流重置：两边 `reset_stream`（A15 generation++，
   finalized=None；A09 保留顺序和确认叶）。重置接缝期间只等待，不送空列表、不送旧代。
5. 不得绕过该函数用默认 append 送全量，也不得把 `pending_event_ids` 或 `new_receipts` 当全量；
   A00 只送 `snapshot.finalized_pairing is not None` 的当前完整 finalized 快照。

## 5. 验收对接（发布后固定）

- A15 必须新增回归：新 `snapshot_seq` 在真实新 finalized 时严格增；无变化 snapshot/重复不增；
  `snapshot().finalized_receipts` 每个 receipt 带块且同值；旧对象不被后续修改；空/撤配可
  通过 envelope；reset 后 generation 增/未结算无 ordered 输出；`new_receipts` 旧语义不变。
- A09 必须新增回归：以上 §3 的顺序状态机、两个替换入口、反序/重复/同水位新 seq、失败不消耗、
  旧代、重置后低水位、无组防回退、空/撤配/未结算、旧无块兼容及旧理由原子性；`verify15` 原
  19项（见注）及 A09/A15 旧定向回归保持；只在这一轮新增文件/必要旧模块扩展，不改旧断言。
- A00 将提交 `tests/pipeline/test_pairing_order_16.py` 以真实 A15→A00→A09 联合场景验证。最终
  **需等 A09/A15 的 `experiments/.../batch7_16/file_manifest.sha256` 都生成且匹配**才跑联合
  验收。若两端有差异，A00 记录阻塞，不改他人源码/证据。
- 注：旧 `pair.py` 的 `watermark_observation_only` 是 reviewer 的观察字段；修后需
  另行断言 seen=False 的 2700 旧子集不再改变 units。旧 `pair.py` watermark 向量 2→2 及其
  他合法修订必须保持；旧无块依赖修前保存，不把当前复跑当修前。

READY
