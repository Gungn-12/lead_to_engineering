# SmartMuscle 契约 v1.0.0 · 对象字典

本文件由 `experiments/A01/build_docs.py` 从已提交的 `contracts/v1/schema/contract.schema.json` 生成；
JSON Schema 是机器可读规范，`contracts/v1/INTERFACES.md` 是入口与语义规范。

## 读法

- 所有记录都含 `schema_version`, `record_type`, `id`, `revision`；`revision` 从 1 起，是记录粒度。
- `_ms` 是会话时间轴上的半开区间/时刻，类型为 JSON number，范围 `[0, 2^53-1]`。
- 所有 `*_us` 字段均为十进制字符串（如 `"9007199254740993"`），不可用 JS `Number` 存储；
  用 BigInt 或 Python `int` 解析。它们是设备时间，不是会话时间。
- `可空=是` 表示 JSON 值可以是 `null`；`必填=否` 表示键可省略。可空和可省略是两件事。
- “事件记录”含 `source_ids`, `event_time_ms`, `available_at_ms`, `revision_time_ms` 四项；
  三个时间相同时仍须分别写出（分别表示发生、可见、提交）。
- 本表“约定所有者/失效边界”是 A01 冻结的对象语义；实际运行时可变状态的持有者见 INTERFACES.md。
- 所有记录禁止未知字段（`additionalProperties:false`）；帮助类型不单独落盘，作为嵌套对象出现。

## 记录类型、约定所有者与失效边界

| record_type | 约定所有者 | 重置 / 失效 / 不重用边界 |
|---|---|---|
| `bilateral_group` | A15；A09 负责汇总不双计 | 一个 group 绑定两个成员；成员边界保留，确认组只算 1 个事件单位。 |
| `binding_segment` | A02 绑定登记；A04 提供 calibration 引用 | 换人、换位、换朝向必须开新段；同设备活动区间不重叠。 |
| `calibration` | A04 | 新标定版本使用新 id/新 revision；binding 变更后旧 cal 不可沿用。 |
| `candidate` | 检测路径 A08/A13/A09 产生者 | 被 supersede 的候选 countable=false；确认不等于 A09 的最终计数。 |
| `capability` | A00 能力路由投影；证据由相应模块 | 设备/绑定的能力状态变化用新 revision；不可把 SUPPORTED 当已验证算法结果。 |
| `clock_segment` | A02 时钟与同步 | 校时回退/重置必须新 clock_segment；旧段有效区间半开，不得重开。 |
| `coverage_boundary` | A02 | 新 clock 或 continuity 重建水位；同一连续段右界只增不减。 |
| `device` | A02 设备目录 | 换设备/换型号用新 id；历史记录保留。 |
| `evidence` | 产生该证据的模块 | 只追加；重新计算产生新 revision；缺席要 status+reason。 |
| `exercise` | 业务计划/目录输入 | 动作定义变更时新增修订；不影响历史观测。 |
| `feedback` | A16 | 历史提示只追加；修订通过新事件；不得就地改写旧提示。 |
| `gap` | A02 | 确认缺口后切 new continuity；缺口不可被窗口填平。 |
| `measurement` | A19 或独立测量模块 | 独立测量无 rep_id；新测量新 id，不反推重复。 |
| `metric` | 由 metric_key 对应的产生模块负责 | 重算/模型版本变化产生新 revision；缺测保留 null+reason。 |
| `model_manifest` | A17 模型导出；A07/A10 定义特征 | 权重/特征/作用域/配置变化用新 manifest id 或新版本；不兼容路径拒绝。 |
| `phase` | A11 | 换向/边界重算产生 pending 或新 revision；被替代段失效。 |
| `prediction` | 产生预测的模型角色（A10/A14/A16 等） | 新模型/特征重建新事件；不写回观测。 |
| `quality_flag` | A05 及相应质量证据模块 | 新质量问题或清除用新事件/revision；不修改历史质量结论。 |
| `reference_snapshot` | A16 | 每个 as-of/revision 冻结；后续参考更新不得回写旧快照。 |
| `repetition` | A09 独占重复与计数 | 父段被替代后 countable=false；新 revision 或拆分叶子用新 id。 |
| `rest_interval` | A09/A11 边界协同 | 下一次启动前保持 pending；不得把间歇当 phase。 |
| `revision_event` | 产生修订的角色 + A00 审计登记 | 只追加审计；同一目标 revision 单调。 |
| `session` | 场次控制面登记（A00 只存引用） | 新场次用新 id；结束不得改写历史区间。 |
| `set` | 组控制面登记；计划来自输入 | 新组用新 id；计划字段不代表观测结果。 |
| `signal_slice` | 引用方/证据产生者（A02 原始流只读） | 跨 clock/continuity 的拼接拒绝；新片段用新 id。 |
| `signal_stream` | A02 | 新时钟段/新 binding/新通道另建流；stream 与其 clock/binding 一致。 |
| `support_window` | A19 | 只读支撑窗；无秤时 unavailable+reason，不得填零。 |
| `user_goal` | 用户目标输入 | 新目标用新 id 或新 revision；不覆盖观测/预测。 |
| `variant` | 业务计划/目录输入 | 变式定义变更时新增修订；不影响历史观测。 |
| `watermark` | A08 路径级选择（A02 提供分量） | session/path 分键；同一签名不可倒退，新签名关闭旧签名。 |

## 记录字段

### `bilateral_group`

One bilateral parent linking exactly two side members. Member records keep their own boundaries; the parent is one aggregate event, never two counts.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'bilateral_group' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `group_event_id` | string | 是 | 否 | — | Stable group key shared by downstream projections. |
| `role` | const 'bilateral_parent' | 是 | 否 | — | — |
| `member_ids` | array<RecordId> | 是 | 否 | — | — |
| `member_roles` | map<string,enum[left, right]> | 是 | 否 | — | Mapping member_id -> left\|right; covers exactly member_ids. |
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `status` | enum[pending, confirmed, superseded] | 是 | 否 | — | — |
| `counts_as_single_event` | boolean | 是 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |

### `binding_segment`

A placement, person and orientation binding. Any change requires a new segment.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'binding_segment' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `device_id` | RecordId | 是 | 否 | — | — |
| `session_id` | RecordId | 是 | 否 | — | — |
| `subject_id` | string | 是 | 否 | — | — |
| `body_site` | string | 是 | 否 | — | Body/placement site; canonical examples document in INTERFACES.md. |
| `side` | enum[left, right, midline, unknown, not_applicable] | 是 | 否 | — | — |
| `placement_orientation` | string | 是 | 否 | — | Device orientation/placement label. |
| `started_at_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `ended_at_ms` | number \| null | 否 | 是 | 会话时间 ms | — |
| `calibration_id` | string \| null | 否 | 是 | — | — |

### `calibration`

A versioned calibration for a binding; parameters remain opaque to the contract layer.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'calibration' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `device_id` | RecordId | 是 | 否 | — | — |
| `binding_segment_id` | RecordId | 是 | 否 | — | — |
| `session_id` | RecordId | 是 | 否 | — | — |
| `calibration_version` | string | 是 | 否 | — | Version label for this calibration definition. |
| `method` | string | 是 | 否 | — | — |
| `parameters` | object (自由扩展) | 是 | 否 | — | Method-specific JSON parameters. |
| `uncertainty` | Uncertainty | 否 | 否 | — | — |
| `valid_from_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `valid_to_ms` | number \| null | 否 | 是 | 会话时间 ms | — |
| `status` | enum[valid, invalid, pending] | 是 | 否 | — | — |

### `candidate`

A detection candidate or split child. Lineage replaces counting, never merges it.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'candidate' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `kind` | string | 是 | 否 | — | Candidate kind, e.g. repetition, activity, visual_repetition. |
| `side` | enum[left, right, midline, unknown, not_applicable] | 是 | 否 | — | — |
| `source_path` | string | 是 | 否 | — | Detection/modality path that produced the candidate. |
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `score` | number | 是 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `status` | enum[tentative, pending, confirmed, rejected, superseded] | 是 | 否 | — | — |
| `countable` | boolean | 是 | 否 | — | — |
| `evidence_ids` | array<RecordId> | 否 | 否 | — | — |
| `supersedes` | array<RecordId> | 否 | 否 | — | — |
| `replaced_by` | array<RecordId> | 否 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |

### `capability`

A task-path capability declaration bound to one device, binding or measurement.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'capability' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `capability` | string | 是 | 否 | — | Capability/task-path id. |
| `task` | string | 否 | 否 | — | Optional task name this capability serves. |
| `target_type` | enum[device, binding_segment, measurement] | 是 | 否 | — | — |
| `target_id` | RecordId | 是 | 否 | — | — |
| `status` | enum[supported, degraded, unsupported, unverified] | 是 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |
| `evidence_ids` | array<RecordId> | 否 | 否 | — | — |
| `modalities` | array<enum[emg, imu, flex, video, encoder, scale, heart_rate, other]> | 否 | 否 | — | — |
| `body_sites` | array<string> | 否 | 否 | — | — |
| `sides` | array<enum[left, right, midline, unknown, not_applicable]> | 否 | 否 | — | — |
| `valid_from_ms` | number | 否 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `valid_to_ms` | number \| null | 否 | 是 | 会话时间 ms | — |
| `min_quality` | number | 否 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `requirements` | object (自由扩展) | 否 | 否 | — | Scheduler-owned requirement projection. |

### `clock_segment`

An affine device-to-session clock map valid on one session-time interval.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'clock_segment' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `session_id` | RecordId | 是 | 否 | — | — |
| `device_id` | RecordId | 是 | 否 | — | — |
| `sequence` | integer | 是 | 否 | 计数 | Monotone clock-segment sequence for this device and session. |
| `device_time_origin_us` | string | 是 | 否 | 设备 µs 字符串 | Device-clock microseconds encoded as a base-10 string, never as a JS Number. Convert with BigInt or Python int; values above 2^53-1 exceed the JS safe-integer range. |
| `session_time_origin_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `rate` | number | 是 | 否 | 无量纲（>0） | Device seconds per session second; dimensionless and > 0. |
| `residual_bound_ms` | number | 是 | 否 | 会话时间 ms | Fit residual bound in session ms. |
| `valid_from_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `valid_to_ms` | number \| null | 否 | 是 | 会话时间 ms | Exclusive end of this clock segment; null while open. |
| `supersedes_clock_segment_id` | string \| null | 否 | 是 | — | — |
| `method` | const 'affine' | 是 | 否 | — | — |
| `notes` | string | 否 | 否 | — | — |

### `coverage_boundary`

Continuous sampling coverage right bound for one stream, clock segment and continuity.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'coverage_boundary' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | — |
| `stream_id` | RecordId | 是 | 否 | — | — |
| `clock_segment_id` | RecordId | 是 | 否 | — | — |
| `continuity_id` | string | 是 | 否 | — | — |
| `first_sample_index` | integer | 是 | 否 | — | — |
| `sample_count` | integer | 是 | 否 | samples | Number of consecutive samples covered from first_sample_index. |
| `coverage_right_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |

### `device`

A physical acquisition device; capability and binding are recorded separately.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'device' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `kind` | enum[emg_node, imu, flex, camera, encoder, scale, heart_rate, other] | 是 | 否 | — | — |
| `label` | string | 否 | 否 | — | — |
| `manufacturer` | string | 否 | 否 | — | — |
| `model` | string | 否 | 否 | — | — |
| `serial` | string | 否 | 否 | — | — |
| `notes` | string | 否 | 否 | — | — |

### `evidence`

Evidence for a candidate/metric/review. Optional evidence may be explicitly unavailable.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'evidence' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `kind` | string | 是 | 否 | — | Evidence family, e.g. visual_candidate, pose_review, whole_session_emg_features. |
| `subject_ids` | array<RecordId> | 否 | 否 | — | — |
| `interval` | Interval | 否 | 否 | — | — |
| `quality` | number | 否 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `status` | enum[available, unavailable, pending] | 是 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |
| `payload` | object (自由扩展) | 否 | 否 | — | Evidence-specific JSON, versioned by feature_spec when relevant. |
| `feature_spec` | FeatureSpec | 否 | 否 | — | — |

### `exercise`

A planned exercise family. This is a definition, not an observation.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'exercise' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `action_class` | enum[bench, curl, fly, lateral_raise, shoulder_press, other] | 是 | 否 | — | Canonical action class or other. |
| `label` | string | 是 | 否 | — | — |
| `description` | string | 否 | 否 | — | — |

### `feedback`

A user-visible prompt/unprompt event. Historical prompts are never rewritten in place.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'feedback' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `feedback_key` | string | 是 | 否 | — | — |
| `message` | string | 是 | 否 | — | — |
| `channel` | enum[app, audio, haptic, text] | 是 | 否 | — | — |
| `status` | enum[issued, superseded, withdrawn] | 是 | 否 | — | — |
| `priority` | integer | 是 | 否 | — | — |
| `rep_id` | string \| null | 否 | 是 | — | — |
| `reference_snapshot_id` | string \| null | 否 | 是 | — | — |
| `basis_evidence_ids` | array<RecordId> | 否 | 否 | — | — |
| `supersedes_feedback_id` | string \| null | 否 | 是 | — | — |
| `reason` | string | 否 | 否 | — | — |

### `gap`

A confirmed/declared discontinuity. A discontinuity cuts windows; it is not sampled over.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'gap' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `stream_id` | RecordId | 是 | 否 | — | — |
| `clock_segment_id` | RecordId | 是 | 否 | — | — |
| `continuity_id` | string | 是 | 否 | — | — |
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `start_sample_index` | integer | 是 | 否 | samples | — |
| `end_sample_index` | integer | 是 | 否 | samples | — |
| `reason` | enum[missing_device, packet_loss, clock_reset, quality_reject, stream_end, other] | 是 | 否 | — | — |
| `confirmed` | boolean | 是 | 否 | — | — |

### `measurement`

A standalone measurement (for example body weight or a balance window). It may have no repetition.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'measurement' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `measurement_type` | string | 是 | 否 | — | — |
| `subject_id` | string | 否 | 否 | — | — |
| `session_id` | string \| null | 否 | 是 | — | — |
| `device_id` | string \| null | 否 | 是 | — | — |
| `binding_segment_id` | string \| null | 否 | 是 | — | — |
| `support_window_id` | string \| null | 否 | 是 | — | — |
| `interval` | Interval | 否 | 否 | — | — |
| `value` | number \| null | 否 | 是 | — | — |
| `unit` | enum[1, %, ms, s, Hz, uV, mV, m/s^2, rad/s, uT, ADC, deg, deg/s, mm, cm, m, m/s, N, N*m, kg, px, frame, count, rep, dB, bpm, step] | 否 | 否 | Unit 枚举 | — |
| `quality` | number | 是 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `status` | enum[available, unavailable, pending] | 是 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |
| `version` | string | 是 | 否 | — | — |

### `metric`

A generic scoped measurement/derived metric. Missing values are null with a specific reason.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'metric' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `metric_key` | string | 是 | 否 | — | — |
| `value` | number \| null | 是 | 是 | — | — |
| `unit` | enum[1, %, ms, s, Hz, uV, mV, m/s^2, rad/s, uT, ADC, deg, deg/s, mm, cm, m, m/s, N, N*m, kg, px, frame, count, rep, dB, bpm, step] | 是 | 否 | Unit 枚举 | — |
| `quality` | number | 是 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `status` | enum[available, unavailable, pending] | 是 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |
| `scope` | MetricScope | 是 | 否 | — | — |
| `coverage` | number | 否 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `uncertainty` | Uncertainty | 否 | 否 | — | — |
| `version` | string | 是 | 否 | — | Metric definition/algorithm version. |

### `model_manifest`

Versioned model/feature manifest. A17 must reject a mismatched profile, scope or version path.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'model_manifest' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `model_id` | string | 是 | 否 | — | — |
| `model_version` | string | 是 | 否 | — | — |
| `model_kind` | enum[repetition_classifier, activity_detector, phase_segmenter, quality_model, other] | 是 | 否 | — | — |
| `runtime` | enum[python_reference, app_js, shared] | 是 | 否 | — | — |
| `feature_id` | string | 是 | 否 | — | — |
| `feature_version` | string | 是 | 否 | — | — |
| `feature_scope` | enum[whole_session, phase, rep, window, measurement] | 是 | 否 | — | — |
| `mdf_profile` | enum[history_bin256, app_legacy, welch_v04] | 是 | 否 | — | — |
| `branch` | enum[raw, filtered] | 是 | 否 | — | — |
| `sampling_rate_hz` | number | 是 | 否 | Hz | — |
| `window_type` | string | 是 | 否 | — | — |
| `window_samples` | integer | 是 | 否 | samples | — |
| `overlap_samples` | integer | 是 | 否 | samples | — |
| `band_hz` | array<number> | 是 | 否 | Hz | — |
| `algorithm_version` | string | 是 | 否 | — | — |
| `output_classes` | array<string> | 否 | 否 | — | — |
| `weights_sha256` | string | 否 | 否 | — | — |
| `notes` | string | 否 | 否 | — | — |

### `phase`

A repetition phase with explicit boundary errors. pending is a valid unavailable state.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'phase' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `rep_id` | RecordId | 是 | 否 | — | — |
| `phase_type` | string | 是 | 否 | — | Canonical phase label; e.g. concentric/eccentric or a project-defined label. |
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `start_error_ms` | number | 是 | 否 | 会话时间 ms | Half-width of the start-boundary uncertainty on the session timeline. |
| `end_error_ms` | number | 是 | 否 | 会话时间 ms | Half-width of the end-boundary uncertainty on the session timeline. |
| `status` | enum[pending, confirmed, superseded] | 是 | 否 | — | — |
| `supersedes` | array<RecordId> | 否 | 否 | — | — |
| `replaced_by` | array<RecordId> | 否 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |

### `prediction`

A model prediction kept separate from observations and user goals.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'prediction' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `target_type` | enum[session, set, rep, phase, window, measurement] | 是 | 否 | — | — |
| `target_id` | string \| null | 否 | 是 | — | — |
| `window` | Interval | 否 | 否 | — | — |
| `prediction_key` | string | 是 | 否 | — | — |
| `value` | number \| null | 是 | 是 | — | — |
| `unit` | enum[1, %, ms, s, Hz, uV, mV, m/s^2, rad/s, uT, ADC, deg, deg/s, mm, cm, m, m/s, N, N*m, kg, px, frame, count, rep, dB, bpm, step] | 是 | 否 | Unit 枚举 | — |
| `confidence` | number | 是 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `status` | enum[available, unavailable, pending] | 是 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |
| `model_manifest_id` | RecordId | 是 | 否 | — | — |
| `model_version` | string | 是 | 否 | — | — |
| `feature_version` | string | 是 | 否 | — | — |

### `quality_flag`

An event recording a quality/contact concern and its affected records.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'quality_flag' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `code` | string | 是 | 否 | — | Stable quality code, e.g. low_snr or contact_artifact. |
| `severity` | enum[info, warning, error] | 是 | 否 | — | — |
| `status` | enum[active, cleared] | 是 | 否 | — | — |
| `quality` | number | 否 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `reason` | string | 是 | 否 | — | — |
| `affected_ids` | array<RecordId> | 是 | 否 | — | — |
| `metric_keys` | array<string> | 否 | 否 | — | — |

### `reference_snapshot`

An immutable personal-reference snapshot as visible at as_of_ms.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'reference_snapshot' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `subject_id` | string | 是 | 否 | — | — |
| `context_key` | string | 是 | 否 | — | — |
| `as_of_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `snapshot_version` | string | 是 | 否 | — | — |
| `entries` | array<SnapshotEntry> | 是 | 否 | — | — |

### `repetition`

A versioned business repetition. Superseded/retracted records must not be counted.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'repetition' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `set_id` | RecordId | 是 | 否 | — | — |
| `ordinal` | integer | 是 | 否 | 计数 | One-based order within the set at this revision. |
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `side` | enum[left, right, midline, unknown, not_applicable] | 是 | 否 | — | — |
| `status` | enum[provisional, confirmed, superseded, retracted] | 是 | 否 | — | — |
| `countable` | boolean | 是 | 否 | — | — |
| `supersedes` | array<RecordId> | 否 | 否 | — | — |
| `replaced_by` | array<RecordId> | 否 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |

### `rest_interval`

The interval after one motion ends and before the next one starts; it is not a phase.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'rest_interval' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `after_rep_id` | RecordId | 是 | 否 | — | — |
| `before_rep_id` | string \| null | 否 | 是 | — | — |
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number \| null | 否 | 是 | 会话时间 ms | — |
| `start_error_ms` | number | 否 | 否 | 会话时间 ms | — |
| `end_error_ms` | number | 否 | 否 | 会话时间 ms | — |
| `status` | enum[pending, confirmed] | 是 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |

### `revision_event`

An audit event for a commit/revision/supersession of another record.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'revision_event' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `target_id` | RecordId | 是 | 否 | — | — |
| `target_record_type` | string | 是 | 否 | — | record_type of the target. |
| `from_revision` | integer | 是 | 否 | 计数 | — |
| `to_revision` | integer | 是 | 否 | 计数 | — |
| `change_kind` | enum[created, revised, superseded, retracted, recomputed] | 是 | 否 | — | — |
| `reason` | string | 是 | 否 | — | — |

### `session`

A training session on the business track; all session times use the session timeline in ms.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'session' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `subject_id` | string | 是 | 否 | — | Anonymised subject id; never a file path or label. |
| `label` | string | 否 | 否 | — | — |
| `started_at_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `ended_at_ms` | number \| null | 否 | 是 | 会话时间 ms | Exclusive end; null while active. |
| `status` | enum[planned, active, completed, aborted] | 是 | 否 | — | — |

### `set`

A set within one session. plan_* fields are never overwritten by observations.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'set' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `session_id` | RecordId | 是 | 否 | — | — |
| `exercise_id` | RecordId | 是 | 否 | — | — |
| `variant_id` | string \| null | 否 | 是 | — | — |
| `started_at_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `ended_at_ms` | number \| null | 否 | 是 | 会话时间 ms | — |
| `status` | enum[planned, active, completed, aborted] | 是 | 否 | — | — |
| `plan_label` | string \| null | 否 | 是 | — | — |
| `plan` | Plan | 否 | 否 | — | — |
| `goal_ids` | array<RecordId> | 否 | 否 | — | — |

### `signal_slice`

A half-open sample slice in one stream/clock/continuity. It never embeds large arrays.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'signal_slice' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `stream_id` | RecordId | 是 | 否 | — | — |
| `clock_segment_id` | RecordId | 是 | 否 | — | — |
| `continuity_id` | string | 是 | 否 | — | Id of one uninterrupted sampling run. |
| `start_sample_index` | integer | 是 | 否 | samples | — |
| `end_sample_index` | integer | 是 | 否 | samples | — |
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |

### `signal_stream`

Metadata for one native channel. Samples themselves are referenced by SignalSlice, not embedded.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'signal_stream' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `device_id` | RecordId | 是 | 否 | — | — |
| `binding_segment_id` | RecordId | 是 | 否 | — | — |
| `session_id` | RecordId | 是 | 否 | — | — |
| `clock_segment_id` | RecordId | 是 | 否 | — | — |
| `channel` | string | 是 | 否 | — | Native channel token, e.g. emg_raw, acc_x, gyro_z, flex_1, rgb. |
| `modality` | enum[emg, imu, flex, video, encoder, scale, heart_rate, other] | 是 | 否 | — | — |
| `unit` | enum[1, %, ms, s, Hz, uV, mV, m/s^2, rad/s, uT, ADC, deg, deg/s, mm, cm, m, m/s, N, N*m, kg, px, frame, count, rep, dB, bpm, step] | 是 | 否 | Unit 枚举 | — |
| `sample_rate_hz` | number | 是 | 否 | — | Native nominal sampling rate in Hz. |
| `grid_origin_device_us` | string | 是 | 否 | 设备 µs 字符串 | Device-clock microseconds encoded as a base-10 string, never as a JS Number. Convert with BigInt or Python int; values above 2^53-1 exceed the JS safe-integer range. |

### `support_window`

A read-only support/load window reference; no scale algorithm is implemented by A01.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'support_window' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | Stable ids of the records or raw-source tokens this record derives from. Never substitute a second forwarding link for the original source. |
| `event_time_ms` | number | 是 | 否 | 会话时间 ms | When the event/evidence applies on the session timeline. For an interval record this is the occurrence anchor; it is not the receipt time. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | First session-time at which a causal consumer could have used this record. It is the visibility boundary, not the event boundary and not receipt time. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-time at which this revision was committed. It may be later than available_at_ms and never changes for earlier revisions. |
| `session_id` | string \| null | 否 | 是 | — | — |
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `measurement_ids` | array<RecordId> | 是 | 否 | — | — |
| `status` | enum[available, pending, unavailable] | 是 | 否 | — | — |
| `quality` | number | 否 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `coverage` | number | 否 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `reason` | string | 否 | 否 | — | — |

### `user_goal`

A user-declared target, maintained separately from observations and predictions.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'user_goal' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `subject_id` | string | 是 | 否 | — | — |
| `metric_key` | string | 是 | 否 | — | — |
| `unit` | enum[1, %, ms, s, Hz, uV, mV, m/s^2, rad/s, uT, ADC, deg, deg/s, mm, cm, m, m/s, N, N*m, kg, px, frame, count, rep, dB, bpm, step] | 是 | 否 | Unit 枚举 | — |
| `comparator` | enum[gte, lte, eq, range] | 是 | 否 | — | — |
| `target_value` | number \| null | 否 | 是 | — | — |
| `target_low` | number \| null | 否 | 是 | — | — |
| `target_high` | number \| null | 否 | 是 | — | — |
| `started_at_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `ended_at_ms` | number \| null | 否 | 是 | 会话时间 ms | — |
| `status` | enum[active, achieved, cancelled] | 是 | 否 | — | — |
| `notes` | string | 否 | 否 | — | — |

### `variant`

A named variant of an exercise definition.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'variant' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `exercise_id` | RecordId | 是 | 否 | — | — |
| `label` | string | 是 | 否 | — | — |
| `description` | string | 否 | 否 | — | — |

### `watermark`

Path-level minimum of the required stream coverage right bounds; never a last-sample time.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `schema_version` | const '1.0.0' | 是 | 否 | — | Exact schema version; see contracts/v1/VERSIONING.md. |
| `record_type` | const 'watermark' | 是 | 否 | — | — |
| `id` | string | 是 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `revision` | integer | 是 | 否 | 计数 | Revision of this stable id, starting at 1 and increasing. |
| `source_ids` | array<RecordId> | 是 | 否 | — | — |
| `session_id` | RecordId | 是 | 否 | — | — |
| `path_id` | string | 是 | 否 | — | Detection path id owned by the scheduler. |
| `required_stream_ids` | array<RecordId> | 是 | 否 | — | — |
| `coverage_ids` | array<RecordId> | 是 | 否 | — | — |
| `watermark_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `available_at_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `revision_time_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `note` | string | 否 | 否 | — | — |

## 公共嵌入对象

### `Interval`

Half-open session-time interval [start_ms,end_ms).

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `start_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |
| `end_ms` | number | 是 | 否 | 会话时间 ms | Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing. |

### `Uncertainty`

Optional absolute value interval; never a confidence substituted for a missing value.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `lower` | number | 是 | 否 | — | — |
| `upper` | number | 是 | 否 | — | — |

### `MetricScope`

At least one applicable scope. Multiple scopes are allowed only when they describe the same object (for example session_id + set_id + rep_id). An independent measurement may have measurement_id/support_window_id and no rep_id.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `session_id` | string | 否 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `set_id` | string | 否 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `rep_id` | string | 否 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `phase_id` | string | 否 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `window` | Interval | 否 | 否 | — | — |
| `measurement_id` | string | 否 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |
| `support_window_id` | string | 否 | 否 | — | Stable record identifier; ASCII only so identifiers survive URL/log handling. |

### `FeatureSpec`

Identity and spectral/MDF settings of a feature family. Profiles are non-interchangeable; a missing or mismatched field rejects that model path.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `feature_id` | string | 是 | 否 | — | Stable feature-family id. |
| `feature_version` | string | 是 | 否 | — | Semantic version of the feature definition. |
| `feature_scope` | enum[whole_session, phase, rep, window, measurement] | 是 | 否 | — | — |
| `mdf_profile` | enum[history_bin256, app_legacy, welch_v04] | 是 | 否 | — | — |
| `branch` | enum[raw, filtered] | 是 | 否 | — | — |
| `sampling_rate_hz` | number | 是 | 否 | Hz | Native sampling rate in Hz. |
| `window_type` | string | 是 | 否 | — | Canonical window label, e.g. hann or hann_periodic. |
| `window_samples` | integer | 是 | 否 | samples | Window length in samples. |
| `overlap_samples` | integer | 是 | 否 | samples | Overlap in samples. |
| `band_hz` | array<number> | 是 | 否 | Hz | Two-element [low_hz, high_hz] band. |
| `algorithm_version` | string | 是 | 否 | — | Version of the feature algorithm. |

### `SnapshotEntry`



| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `metric_key` | string | 是 | 否 | — | — |
| `value` | number \| null | 是 | 是 | — | — |
| `unit` | enum[1, %, ms, s, Hz, uV, mV, m/s^2, rad/s, uT, ADC, deg, deg/s, mm, cm, m, m/s, N, N*m, kg, px, frame, count, rep, dB, bpm, step] | 是 | 否 | Unit 枚举 | — |
| `quality` | number | 是 | 否 | 无量纲 [0,1] | Quality score in [0,1]; 0 is unusable, 1 is best. |
| `status` | enum[available, unavailable, pending] | 是 | 否 | — | — |
| `reason` | string | 否 | 否 | — | — |
| `source_ids` | array<RecordId> | 是 | 否 | — | — |
| `version` | string | 是 | 否 | — | — |

### `Plan`

Planning data, separate from observed evidence and predictions.

| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |
|---|---|---:|---:|---|---|
| `label` | string | 否 | 否 | — | — |
| `planned_repetitions` | integer | 否 | 否 | — | — |
| `planned_load_kg` | number | 否 | 否 | — | — |
| `target_rom_deg` | number | 否 | 否 | — | — |
| `planned_rest_ms` | number | 否 | 否 | 会话时间 ms | — |
| `notes` | string | 否 | 否 | — | — |
