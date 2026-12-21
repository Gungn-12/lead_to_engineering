# A01 对 A00 第一批《交付前复核清单》的答复

日期：2026-12-20  
依据：A01-B1-R1 / contract 1.0.0  
读取：`docs/integration/bootstrap.md`、`docs/architecture/runtime.md`、`smartmuscle/pipeline/models.py`、`smartmuscle/pipeline/pipeline.py`、`smartmuscle/pipeline/config.py`、A00 第一批交接报告及其 35 条回归测试。

> 以下是 A01 的正式字段意见，供 A00 在 **第二批复核/冻结** 时适配。
> A01 未改任何 `smartmuscle/pipeline/`、`docs/integration/`、`docs/architecture/` 或 `configs/runtime/` 文件。

## 1. `Pipeline` 的四个公开入口是否接受？

**接受名称与职责**：`build_pipeline(config, modules) -> Pipeline` 归 A00；
`process_stream(packet)`, `analyze_session(session)`, `finalize_set(set_id)`,
`recompute_repetition(rep_id, revision)` 也是 A00 的四个主入口，返回形态由 A00 的
`DispatchResult` 定义，A01 不抢写这些入口。边界意见：

- `process_stream` 只允许 `time_scale="T1"`，`analyze_session`/`finalize_set`/
  `recompute_repetition` 只允许 `"T4"`；“handler 返回了不同 time_scale 即拒绝”的已有
  A00 测试规则继续有效。
- A00 的 `DispatchResult.status`（`processed/no_handlers/duplicate/stale/...`）是控制面
  结果，不是 A01 的计数/质量/分类结论；不能把 `processed` 当医疗或重复计数结果。
- A01 提供 `validate_runtime_envelope(envelope, expected_time_scale=...)` 用于入口前
  校验；由 A00 决定在何处调用，A01 不接管调度状态。
- A00 的 `apply_revision` 是控制面修订通知（set 代数的 `revision` 0 起），**不是**
  A01 的 `revision_event` 记录。A09 最终发出的规范记录由其适配器转换；二者不要共用
  `revision` 的语义。

## 2. `RuntimeEnvelope` 保留哪些字段，最终怎么命名？

已交付独立契约（不是 30 个 `record_type` 之一）：
`smartmuscle/core/runtime.py` + `contracts/v1/schema/runtime_envelope.schema.json`。正式必填：

| 正式字段 | 类型与单位 | 说明 |
|---|---|---|
| `envelope_version` | string，const `"1.0.0"` | 新增；每封必填 |
| `message_id` | string，可省略 | 仅投递 ID，不用于去重 |
| `kind` | 非空 string | 消息类型；可由 A00 命名空间化，真实模块要按 A01 记录类型输出 |
| `time_scale` | enum T1..T4 | 入口硬门，不用作可用时间 |
| `session_id` | string | 必填 |
| `set_id`, `rep_id` | string/null，可省略 | 无组/无重复可为 null/省略；`rep_id` 对应 `repetition.id` |
| **`set_revision`** | integer ≥0 | **把临时 `revision` 改名为 `set_revision`**；0 起，是组/重放代数，**不是记录 revision** |
| `event_time_ms` | 会话 ms number | 发生/应用锚点，非到达/水位 |
| `available_at_ms` | 会话 ms number | 实际可见时间；必须 ≥ `event_time_ms`；**最终名字不带 `_at` 之外的前缀** |
| `source_ids` | string array，可空 | 原始来源 token；可空但不可把重复副本相加成独立证据 |
| `dedupe_key` | 非空 string | 保留 A00 去重职责 |
| `task` | string/null，可省略 | 任务名 |
| `payload` | object | A00 不解释内部形状；业务模块应产生可由 A01 `validate_record` 验证的记录 |
| `reference_snapshot` | object/null，可省略 | 只作冻结的 as-of 上下文，不进普通消息/`payload` |

**A00 需要适配的最小点**（相对于当前临时 envelope）：

1. 加入 `envelope_version="1.0.0"`。
2. 把消息的 `revision` 改名 `set_revision`（`InvocationContext.revision` 可保留，赋
   `set_revision` 的值）；A01 记录 `revision` 从 1 起，不可与它混用。
3. 把 `payload` 与 `reference_snapshot` 的分离延续；保持 `dedupe_key` 行为。
4. `available_at_ms`/`event_time_ms` 保留，且入口校验 `available_at_ms >= event_time_ms`。
   A00 现有“`latest_available_at_ms` 是 max 已见值，不回退”作为诊断值可保留，但它
   **不是** A01 coverage 水位，更不能用于 100 ms 箱闭合。
5. 规范消息被 A00 接收后可继续用 Mapping/不可变快照；不要将任意 payload 当作 A01
   的 `Candidate`/`Metric`。若要输出规范记录，请调用 `validate_record`/`validate_records`。

## 3. `available_at` / `revision` / `event_time` / `event_time_ms` 的最终单位与类型？

- **最终名就是 `event_time_ms`、`available_at_ms`、`revision_time_ms`**（记录级）；
  没有单独的 `available_at` 或 `event_time` 字段。全部会话 ms 为 number，0≤值≤2^53−1。
- `revision`：**记录**从 1 起的整数，和 `revision_time_ms`（提交该修订的会话 ms）一起
  出现在规范事件记录；A00 envelope 用 **`set_revision`**（0 起）表示组/重放代数。
- `available_at_ms`：实际可见边界，不是接收时间、不是 `latest_available_at_ms`、
  更不是 watermark；`event_time_ms <= available_at_ms <= revision_time_ms`。
- 设备 µs **只在 A02 原始层**：字段名以 `_us` 结尾的**十进制字符串**（例如
  `"9007199254740993"`）出现在 `ClockSegment`/`SignalStream`/`CoverageBoundary`
  （源于 stream）等；不得混进 A00 envelope。JS 必须用 `BigInt` 解析。A00 的
  `*_ms` 信封字段不得接收 µs number 或字符串。
- `CoverageBoundary`/`Watermark` 没有 `event_time_ms`；`coverage_right_ms` 是独立的
  覆盖右界，不能塞进 event 时间蒙混。样例 `cov-emg-1` 为 500/510/515（覆盖右界/
  可见/提交），`rep-split-a` 为 12700/16400/16500（发生/可见/提交）。

## 4. 正式 `Capability` 怎么替掉临时字符串，A00 路由/证据选择如何读取？

**路由 token 可以保留为字符串，但不是唯一内容。** `Capability` record 的字段：

- `capability`：稳定能力 token（可与 `ModuleSpec.provides/requires` 的字符串同值，
  例如 `activity_main`）；`task` 可选地指明服务任务（如 `activity_detection`）。
- `target_type ∈ {device,binding_segment,measurement}` + `target_id`：这个能力声明绑定
  到哪个物理设备/佩戴段/独立测量；换位/换侧/换前臂必须换 binding，不能拿旧能力继续。
- `status ∈ {supported,degraded,unsupported,unverified}`；`degraded/unsupported/
  unverified` 必须给 `reason`，不能把 `supported` 解释成已取得真实性能或结论。
- 可选 `modalities`, `body_sites`, `sides`, `valid_from_ms/valid_to_ms`,
  `min_quality`, `evidence_ids`, `requirements`（A00 调度投影）。
- 事件时间/可见时间/修订照常保留；能力过期或被新修订替代后，不得用于新的请求。

A00 第二阶段读取方式建议：

1. 先用现有 `ModuleSpec.provides/requires/optional_requires` 的 canonical token 做
   **路由骨架**（不必现在重写整个 registry）。
2. 对实际绑定/设备候选，查询对应 token 的 `Capability` 记录：
   `target_type/target_id` 与当前 binding/device/measurement 匹配、`status="supported"`
   或明确可接受的 `degraded`、在 `[valid_from_ms, valid_to_ms)` 有效、满足 task/侧别/
   部位/模态及 `min_quality` 条件，才把该来源作为可用主路径；否则保留候选并写缺项/
   原因。
3. `requirements` 与 `evidence_ids` 只提供证据引用；**不能从 Capability 字符串或
   路由名字推断阶段 MDF、标定、图片遮挡等结论**。A01 不实现选择算法；A00 后续按
   任务、质量、覆盖率、时延选择主来源的正式行为仍需实现与 A18 验收。
4. 旧 `ModuleSpec.provides` 等字段不需 A01 改写；A00 可保持它们为 token 声明，并
   在诊断/选择时连接 Capability record。`state_owner` 字符串和 reset 元数据仍是
   A00 的 `ModuleSpec` 字段，A01 不另造注册表。

## 5. `RevisionEvent`、repetition 替换树、`Metric`、`Feedback` 的字段与适配

- `revision_event` 是 **记录本身**，不是 A00 的 set 通知。字段含事件基座
  （`source_ids,event_time_ms,available_at_ms,revision_time_ms`）再加
  `target_id`, `target_record_type`, `from_revision`, `to_revision`,
  `change_kind ∈ {created,revised,superseded,retracted,recomputed}`, `reason`。
  `to_revision > from_revision`；created 的 from 为 0；目标必须存在且类型一致。
- `repetition`：`set_id`, `ordinal`, `start_ms`, `end_ms`, `side`, `status ∈
  {provisional,confirmed,superseded,retracted}`, `countable`, 可选
  `supersedes`, `replaced_by`, `reason`，及事件基座。`superseded/retracted` 必须
  `countable=false`；`replaced_by` 非空必须不可计数。A09 独占最终 active/计数。
- 替换对称：`child.supersedes=[parent]` ⇔ `parent.replaced_by` 含 child；环拒绝；子
  修订时间不得早于父。`rep-long-1` → `rep-split-a`,`rep-split-b` 是合法样例。
- `metric`：必填 `metric_key,value(nullable),unit,quality,status,scope,version` 及事件
  基座；`scope` 至少一个 session/set/rep/phase/window/measurement（可加
  support_window_id）。`value=null` 必须 unavailable/pending 且有 reason。A00
  不计算、不补零。
- `feedback`：`feedback_key,message,channel,status,priority`，可选 `rep_id`,
  `reference_snapshot_id`,`basis_evidence_ids`,`supersedes_feedback_id`,`reason` 及
  事件基座。**旧反馈只追加不改写**；修改用新事件引用旧 id。A00 `_prompt_log` 的
  只追加机制与它方向一致，内容/仲裁仍归 A16。
- A00 的 `apply_revision` 继续作为控制面通知；接入 A09 后，适配器把同一动作落成
  `repetition/supersedes/replaced_by/revision_event` 记录。A00 当前以 `notice_id`
  去重和以 set 代数的 `revision` 规则可保留；**不要把该整数直接写进规范
  `RevisionEvent` 的 `from_revision/to_revision`（那是记录链的 1 起修订号）**。
- A00 应使用的规范身份：`InvocationContext.session_id` → `session.id`；
  `set_id` → `set.id` / `repetition.set_id`；`rep_id` → `repetition.id`；`revision`
  （InvocationContext，运行时）→ `set_revision` 与记录 revision 分开。
  派生缓存失效键可以沿用现有 A00 内部命名，只需最终能映射到规范 id。

## 6. `state_owner`、`reset_scopes`、提示只追加、T1/T4 有无冲突？

- **无冲突**。`state_owner`/`reset_scopes` 是 A00 的 `ModuleSpec` 注册约定，A01 的
  类型不使用它们，也不替代注册表。A01 定义的状态归属见 INTERFACES.md §5.3：
  A02 原始流/时钟/覆盖；A04 标定；A05 质量；A06 姿态；A08 路径水位/检测；**A09
  重复与计数**；A10 类别；A11 阶段；A16 参考/反馈；A19 支撑（最后可选）。
- A00 的会话切换、按来源/clock/set/revision 定向 reset 与其控制面职责一致；A01
  只规定字段语义和一个可选的 `WatermarkLedger` 契约状态。reset 发生时，状态拥有者
  必须真正清掉/重建其状态；不能只靠信封字段“看起来重置”。新 session 不应复用旧
  场次的 canonical 状态；新 clock/continuity 关闭旧签名；历史反馈不改写。
- `_prompt_log` 的存储可归 A00，只追加的**内容与是否发提示的仲裁**归 A16；A00
  没有删除/覆盖接口，方向正确，不冲突。
- T1/T4 硬门无冲突：A00 负责调用约束与输出 `time_scale` 校验；A01 的
  `box_closed`/watermark 只提供纯谓词，不把箱闭合当 T2/T3 确认，不被 T1 用来偷看未来。
  A00 的 `latest_available_at_ms` 仅诊断，不是覆盖水位。

## 7. 请 A00 冻结前执行的最小复核

1. 将 `jsonschema` 加入运行依赖（A00 `pyproject.toml` 目前依赖列表为空，A01 core 导入它）。
2. 跑 `tests/unit/A01/` 与本批 `tests/pipeline/`；本轮实际结果见
   `reports/handoff/A01_交接报告.md`，A00 的 35 条旧回归仍通过。
3. 将 `docs/integration/freeze.md` 登记为 contract `1.0.0` + Schema/文件摘要 + 实际测试证据。
4. 按本答复第 2–5 点决定 A00 第二批适配的最小差异（至少 `set_revision` 命名与
   `envelope_version`），不将临时 envelope 当正式冻结。
5. 若 A00 发现具体字段不兼容，给 A01 最小失败输入/首个偏差；不要在 A00 内改
   `contracts/v1` 或 `smartmuscle/core`。

