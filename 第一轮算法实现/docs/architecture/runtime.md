# A00 运行架构：状态归属、调用图与边界

- 版本：`A00-B1-R2`（第一批第二轮；contract `1.0.0` 已冻结）
- 日期：2026-12-20
- 状态：A00 运行控制面已使用 A01 正式 `validate_runtime_envelope`（contract
  `1.0.0`），冻结登记见 [freeze.md](../integration/freeze.md)。本文中的目标
  调用图来自任务书 v0.4，**不是第一轮已实现的真实算法链**。

## 1. 第一轮已存在的控制面

```text
build_pipeline(config, modules)
  ├─ ensure_runtime_config(config)
  │    ├─ None → configs/runtime/bootstrap.json（空 tasks）
  │    ├─ Mapping → RuntimeConfig.from_mapping（严格字段）
  │    └─ path → load_runtime_config（ConfigError on read/parse）
  └─ Registry(bindings)
       ├─ validate_module_spec + 实际 source_path 存在性 + evidence 规则
       ├─ 必需能力依赖闭包 → usable 固定点
       ├─ 确定顺序的拓扑排序；成环 → RegistryCycleError
       └─ Pipeline(config, registry)

process_stream(packet)
  ├─ _prepare_message(packet, T1)
  │    └─ A01 validate_runtime_envelope(expected_time_scale="T1")
  │       （envelope_version=1.0.0、set_revision、字段/ms/时间序均校验）
  ├─ dedupe (session_id, dedupe_key) 命中 → status="duplicate"（不切场）
  ├─ _activate_session：会话变化时只对声明 SESSION 的模块 reset
  ├─ 更新 A00 的 latest_available_at_ms = max(已见值)（不是 watermark）
  ├─ _selected_bindings(task, T1)：任务路由 + 依赖闭包，只留 T1 合格模块
  ├─ _dispatch：handler(message_copy, frozen InvocationContext)
  └─ 成功后登记去重键；返回 DispatchResult

analyze_session(session)                finalize_set(set_id)
  ├─ 补全合法 T4 envelope 元数据          ├─ 要求当前已有活跃会话
  ├─ A01 validate_runtime_envelope(T4)   ├─ 组代数取 A09 通知只读视图
  ├─ 以 session_id 激活会话              ├─ 合成合法 T4 envelope
  └─ _dispatch 只选 T4 模块              └─ _dispatch 只选 T4 模块

apply_revision(notice)
  └─ RevisionLedger.apply：
       notice_id 幂等 → set revision 严格 +1 → 旧 active 叶子 superseded
       → creates 新叶子 → 记录 earliest_affected_ms
       A09-B4 直接传 RecomputeNotice.to_dict()：接受 set_revision/affected_ids，
       creates 可为空（撤回或同 id 内容修订）；临时 affected 父 id 仅作失效目标
  └─ _invalidate_derived(affected_rep_ids, set_id)
       命中依赖 rep id 或 "set:<set_id>" 的派生缓存行立即失效

recompute_repetition(rep_id, revision)
  ├─ 组代数 < 当前 → status="stale"；> 当前 → RevisionOrderError
  ├─ 同一 (rep_id, revision) 已重放 → status="duplicate_recompute"
  ├─ descendants(rep_id) 对应派生行失效
  ├─ 只有声明 REVISION 的模块收到 reset
  ├─ 合成合法 T4 envelope（set_revision=组代数）并通过 A01 校验
  ├─ T4 复查消息携带当次 active_repetitions 的不可变快照
  └─ 返回 DispatchResult；不触碰 _prompt_log
```

当前没有真实 I/O、线程、网络、文件监听、子进程或自动发现。全部调用是
同步、内存内、确定性的 Python 函数调用；一个 handler 抛错会以
`ModuleExecutionError` 保留模块/尺度并附原异常，不会静默吞掉。超时字段
只登记，**第一轮不抢占/终止**。

## 2. 目标业务调用图（后续批次，不是本批已运行）

编号 Axx 是开发角色，不等于论文算法编号。任务书的顺序约束是：

```text
T1 即时流式（100 ms 步进，纯因果）
  A02 解包/校时/连续有效流
    ├─ A04 佩戴校准/柔性形变
    ├─ A05 实时肌电质量/回落
    ├─ A06 IMU 姿态/重力
    └─ A08 多路径因果活动候选（含路径 watermark_ms）
  A13 独立视觉候选 ────────────────→ A09（仅候选，不能先改计数）

T2 单次初判（确认非合并闭环后 300–500 ms 目标）
  A09 初步事件/计数（仅在非疑似合并闭合后）
    ├─ A10 提类别候选 → A11 先提阶段候选；A10 确认类别后 A11 定稿
    └─ A05 整次复核后：A07 阶段肌电频谱/包络、A12 对齐等按已验证路径
  A16 提供 as_of 参考快照 → A14 计算 → A16 仲裁/更新（不得倒序）

T3 延迟确认（下一事件或后续证据）
  A09 拆分确认 → 旧叶子 superseded → A10 重判类 → A11 重分相
    → 影响的子段特征/参考/汇总按修订重放（历史提示不改写）
  A15 双侧配对回执 → 交 A09 只补关系/归属，不重复触发检测
  A16 提示后的短期变化复核（待提示后 2 次或下一组）；确认前 pending
  A05 污染只暂停关联肌电解释，不删次，不回写检测器

T4 组后复盘（finalize_set 后）
  A08 模板时间对齐/同进度肌电投影（只读原生时间轴上的特征再投影）
  A14 外部重力矩/速度损失复盘（读取已确认阶段与 A16 as_of 快照）
  A01/A07 跨次斜率、A16 无提示保持、覆盖率/达标率汇总
  A19 仅在第七批无秤版本冻结后作为可选只读支撑插件
```

关键禁止关系：

- 01/07/13 读原生物理秒；08 的进度映射只能在独立副本上，可逆回查。
- 04 的四等分只服务分类特征，不能替代 11 的生理阶段；11 的最终分相在
  10 确认类别后定稿。
- 10/16/17 必须保留短行程/半程候选，计次与达标分开，`往返=达标+未达标+不明`。
- 09 污染只暂停关联肌电解释，不能删次或回写检测器。
- A15 关系回执不触发新的检测；A19 支撑/秤不能反向触发动作或修改提示。
- 同源转发副本、单台设备多输出与多台独立设备不能按「数量」投票。
- 复盘重切分必须失效并重算受影响下游，但**不能重写过去已发出的 T2 提示与
  当时依据**。

上述顺序尚未由 A00 接入真实模块；第一轮只用替身验证了调用时间尺度边界、
依赖顺序、去重、reset、修订失效与快照隔离这些控制面不变量。

## 3. 状态归属

「所有者」是业务决定的唯一责任人；A00 只保留调度所需的只读视图或机制。

| 状态/决定域 | 唯一所有者 | A00 第一轮怎么接触 |
|---|---|---|
| 契约字段/单位/可空/枚举、JSON Schema、序列化、校验 | A01 | contract 1.0.0 已由 A00 复核冻结；A00 入口调用 `validate_runtime_envelope`，不改 A01 文件 |
| 设备记录、BindingSegment、原生率/µs 时钟、ClockSegment、缺口、覆盖右界、校时映射 | A02 | `event_time_ms` 等由上游给；不自行推算或改原生数据 |
| 标定/柔性形变状态与 Calibration/FlexEvidence | A04 | 按注册测试替身 reset；后批只读调用 |
| 肌电质量/接触伪迹风险与整次复核 | A05 | 只调用/记录；污染不删次 |
| IMU 姿态/重力轨迹与复判证据 | A06 | 按能力读取；后批接 A10 |
| 检测器状态、候选、路径必需通道最小 `watermark_ms` | A08 | 第一轮不产生/不推进；后续只消费冻结字段 |
| 重复/动作候选统一归属、替换树、`active_reps`、计次 | A09 | `RevisionLedger` 是 A09 通知的只读副本；`repetition_view` 不对外当计数权威 |
| 动作类别及置信度 | A10 | 不判类；后续只路由 |
| 换向点/四阶段与边界误差 | A11 | 不产阶段；后续只调度 |
| 启动时差/同进度映射 | A12 | 后批接入；不在 A00 变换原生特征 |
| 视觉轨迹/ROM/达标状态 | A13 | 后批接入；候选独立交 A09 |
| 速度损失/外部重力矩/三峰复盘 | A14 | 只接收当次冻结 `as_of` 快照；不回看更新后的当前参考 |
| 同侧协同/双侧关系与空配/歧义 | A15 | 关系回执只补归属，不当作新检测触发 |
| 个人参考快照、提示选择与内容、复核 | A16 | 只提供 `_prompt_log` 只追加存储和冻结快照；不决定提示 |
| 模型清单/训练产物/端侧 bundle | A05/A08/A10/A17 | 第一轮无模型加载；不读权重文件 |
| 独立验收/消融报告 | A18 | 独立，不在 Pipeline 内部替它下结论 |
| 体重秤测量、支撑窗、关联 | A19 | 第八批前不接；不得反向触发动作 |
| 注册表、运行任务/路由、去重键、当前会话指针、reset 路由、修订失效索引 | A00 | 本文件与 `Pipeline` 对象持有；不转成业务结论 |

`Pipeline` 内存中的控制面字段：

| 字段 | 用途 | 何时清/重置 |
|---|---|---|
| `_config`, `_registry`, `_task_specs` | 运行组合与能力索引 | 创建时固定（当前不热更新） |
| `_seen_stream: set[(session_id,dedupe_key)]` | 阻止同场同源重复/转发副本 | 随对象寿命；按 session 键隔离，不清空 |
| `_current_session_id` | 当前场次 | 新场次切换时更新并触发 SESSION reset |
| `_latest_available_at_ms` | 已见可用时间的最大值，仅诊断 | 随 stream 包更新 max；**不是水位**、不回退 |
| `_clock_segments` | 每个来源当前显式推进到的时钟段（路由视图） | 仅 `reset_for_clock_rollback` 更新；真源在 A02 |
| `_revisions` | A09 通知的版本/叶子只读模型与后代关系 | 修订只追加；A00 不改写旧提示 |
| `_derived` | 待失效派生缓存行及其依赖键 | `apply_revision`/`recompute_repetition` 命中即删 |
| `_prompt_log` | A16 提示历史的只追加存储机制 | 永不因 session/reset/revision/recompute 清空；无删除 API |
| `_recomputed` | 已重放的 `(rep_id,revision)` 幂等键 | 随对象寿命 |

`InvocationContext` 是一次调用的只读上下文菜单，调用结束即丢弃，不是新所有者。
`repetition_view()` 的名字有意区别于 A09 的权威 `active_reps()`：它只在 A00
调度器内部用于找出需要重放的派生行，不对外宣称计次权。

## 4. 重置与去重规则（当前实际实现）

| 触发 | 入口 | 只 reset 哪些节点 | 实际行为/边界 |
|---|---|---|---|
| 场次切换 | 新 session 的首个 `process_stream`、或 `analyze_session` 换场 | `usable` 且 `reset_scopes` 含 `SESSION` 的模块 | 先 reset 旧场，再处理新包；事件 `session_id`=旧场；去重键按 `(session,key)` 隔离；**不清空提示日志**；被 A01 拒绝的 envelope 不改会话 |
| 断流/确认缺口后重建 | `p.reset_stream(source_id, reason)` | `usable`、含 `STREAM`、且 `source_id ∈ depends_on_sources` | 不 reset 无关来源；A00 不判断缺口本身，由 A02/A08 给触发 |
| 校时回退/新时钟段 | `p.reset_for_clock_rollback(source_id,new_clock_segment)` | `usable`、含 `CLOCK_SEGMENT`、且依赖该来源 | 仅这些节点 reset；记录新段；同段再调用抛 `PipelineStateError`；不同源不 reset |
| A09 修订后重放 | `p.recompute_repetition(rep_id,revision)` | 声明 `REVISION` 的模块先 reset，然后只调 T4 | 失效依赖该 rep 后代或 `set:<id>` 的派生行；传当前叶子的不可变快照；同一版本重放幂等 |
| 组结束 | `p.finalize_set(set_id)` | 只调用 T4 复查 | `SET` reset 词表已保留；第一轮没有自动 `SET` reset 路径 |

- `reset_scopes` 与 `depends_on_sources` 都由注册元数据声明；没有 `reset` 回调的
  有状态注册会被拒绝。reset 回调失败以 `ModuleExecutionError` 传播。
- 去重发生在 handler 前且先于 session 切换：旧场重复包不会把当前场切回去；
  `message_id` 不是去重依据，`(session_id,dedupe_key)` 才是。
- 同场重复/重包返回 `status="duplicate"`，不调用模块；同源不同 `dedupe_key`
  是新观测，由上游保证键没有碰撞。重包不推进水位。
- 跨场相同 `dedupe_key` 可以各自处理，因为幂等键包含 session。

## 5. 水位/可见时间/修订时刻是第一等区分

当前冻结契约严格区分四类不同语义：

1. **发生/有效时间** `event_time_ms`：会话物理时间轴的起点或事件时刻。
2. **实际可见时间** `available_at_ms`：当时证据实际可被使用的时间。它不等
   于接收时间，也不由 A00 另行推定；正式 runtime envelope 强制
   `event_time_ms <= available_at_ms`。
3. **运行时组/重放代数** `set_revision`：正式 runtime envelope 字段，0 起；
   不是记录修订，也不是时间。
4. **记录修订** `revision`（1 起）与提交时间 `revision_time_ms`：属于 A01
   规范记录/A09 等所有者，不直接写进 A00 runtime envelope。

真实分箱与水位在 A02/A08/A09 接入时按以下共享语义执行，A00/A09/A17/A18
必须一致：

- 完整、连续、采样网格已知的 N 个样本，覆盖右界先在设备时间
  `t0_us + N*1_000_000/fs` 计算，再经 `map_time` 到会话毫秒；输出毫秒。
  采样周期只是覆盖约定，不声称 ADC 转换同时发生。
- `[s,e)` 的 100 ms 箱仅在当前路径 `watermark_ms ≥ e` 且所需样本完整时可
  正常闭合；另记真实可用时刻。重包不推进，乱序待补齐；超时或确认缺口
  后残箱不可用并切段，不能跨缺口补成正常箱。重启/换路重建水位；同段
  水位不倒退。
- 逐样本重放带可靠采样网格也按相同覆盖约定；只有孤立时间戳且无连续性
  证据时等到后续样本/可信覆盖结束标记。普通 flush 不补样；事件确认还要
  等 A09 的后续证据，不能用分箱闭合代替拆分确认。

**第一轮尚未实现**上述装箱/闭合/缺口切段/水位推进或事件确认。当前
`latest_available_at_ms` 只是 A00 已见数值的最大值，不用于放行或闭合；
`process_stream` 对流样本不排序、不拒绝较旧 `available_at_ms`（测试只确认
这个诊断值不回退）。真正的乱序补齐与残箱处理必须由 A02/A08 拥有。

## 6. `as_of` 参考与 T1/T4 不可越界

- `process_stream` 只选择声明 T1 的模块；即使某模块同时声明 T1/T4，模块
  返回的每条输出若带 `time_scale` 且不等于 T1，就抛
  `TimeScaleViolationError`。因此 T1 一个调用不能偷偷执行 T4 复查。
- `analyze_session`/`finalize_set`/`recompute_repetition` 只选择 T4；它们
  不调用 `process_stream`。
- `InvocationContext.reference_snapshot` 是 `reference_snapshot` 入参的递归
  冻结副本（映射→只读 MappingProxy，列表→tuple，集合→frozenset）；原字典
  在调用后的 A16 更新不会改到本次上下文。handler 不能给只读映射赋值。
  入参的 `reference_snapshot` 不放进普通 message，避免 A14 误取「当前」。
- 第一轮没有真实 A16 参考实现，也没有真实 A14 计算；测试仅证明该**数据
  隔离边界**和调用时间尺度约束。真实 A16 更新/仲裁须在第六批接入并复验。

## 7. 失败隔离与仍未验证

- 构造期错误：坏配置/重复模块/缺文件/环是快速失败；缺能力记录在
  `DiagnosticsReport`，不抛异常、不阻塞独立任务。
- 调用期错误：非法 envelope、错误尺度、handler 异常、错误 out-of-scale
  产物都显式抛出并带模块名；handler 失败之前不写入 `_seen_stream`，
  修复后可用同键重试。A01 `validate_runtime_envelope` 的失败包装为
  `InvalidEnvelopeError`，`.codes`/`.violations` 保留稳定错误码和 A01 对象；
  envelope 校验失败发生在会话切换/去重登记之前。
- 仍未验证：真实 A02 水位、A08 因果前缀、A09 实际拆分/计数、A10/A11 真实
  业务顺序、A14 as_of 算术、A16 提示仲裁、A17 端侧、A19 支撑；模型导入、
  100 场/按块、T2/T3 入口、真实超时强制、共享快照前缀重放。
- 本批只有合成/替身证据，不是独立实测、历史复算、重训或端侧证据。

## 8. contract 1.0.0 集成差异（第二批）

- 所有运行 envelope 必须带 `envelope_version="1.0.0"`；原临时消息的
  `revision` 改为 `set_revision`（0 起组/重放代数）。A01 的记录 `revision`
  仍从 1 起，两者不互换。
- A00 四个入口调用 A01 `validate_runtime_envelope`：`process_stream` 要求 T1，
  `analyze_session`/`finalize_set`/`recompute_repetition` 要求 T4；
  `available_at_ms >= event_time_ms`、未知字段拒绝、`source_ids` 唯一。
- `pyproject.toml` 增加运行依赖 `jsonschema>=4.18`；A00 常量/枚举与 A01
  `CONTRACT_VERSION`、`RUNTIME_ENVELOPE_VERSION`、`TIME_SCALES` 一致性由
  `tests/pipeline/test_contract_integration.py` 验证。
- A01 `Capability` 的完整质量/侧别/有效时间选主来源尚未接入；当前路由仍
  用 A00 `ModuleSpec.provides/requires` token 骨架。不得把契约冻结当作真实
  设备/算法验证。
