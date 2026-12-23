# A00 第一批注册约定与冻结后的模拟消息

- 起草：`A00-B1-R1`；**第二轮按 A01 contract `1.0.0` 复核/冻结**：`A00-B1-R2`
- 日期：2026-12-20
- 状态：**已冻结（contract `1.0.0`）**。本文保留第一批注册约定和 A01 对接
  语义；A01 的复核答复在 `contracts/v1/A00_REVIEW_RESPONSE.md`，权威字段与
  冻结证据见 `contracts/v1/INTERFACES.md`、正式 Schema 与
  `docs/integration/freeze.md`。若本文与冻结契约有歧义，以冻结契约为准。
- 工程根 E：`/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`

本文记录 A00 的包结构、模块注册规则、状态所有权、公开入口和一条模拟消息。
A01 已复核并冻结正式类型、JSON Schema 与字段命名；A00 运行 envelope 已按
contract 1.0.0 适配（`envelope_version="1.0.0"`、`set_revision`、时间序校验）。

## 1. 最小包结构与保留边界

```text
E/
  pyproject.toml
  README.md
  smartmuscle/
    __init__.py                 # A00：版本与 build_pipeline 再导出
    pipeline/                   # A00 独占：运行时控制面骨架
      __init__.py
      config.py                 # runtime.v1 任务/路由配置
      diagnostics.py            # 启动诊断报告
      errors.py                 # 运行时错误类型
      models.py                 # ModuleSpec、InvocationContext 等 A00 控制面模型
      pipeline.py               # Pipeline 与四个公开入口
      registry.py               # 显式注册、依赖闭包、环检查
      revisions.py              # A09 修订通知的 A00 只读视图
      snapshots.py              # 递归冻结 as-of 快照的小工具
    core/                       # A01 独占（A00 不创建、不改）
  configs/
    runtime/bootstrap.json      # A00 运行组合，空任务、空注册表
    A01/                        # A01 独占，A00 只读
  contracts/v1/                 # A01 独占：INTERFACES.md、Schema、样例
  docs/integration/bootstrap.md # 本文
  docs/integration/freeze.md    # A01 返回并复核后才创建
  docs/architecture/runtime.md  # 状态归属、调用图、时间与重置边界
  docs/modules/A00.md
  tests/pipeline/               # 本批替身与合成测试
  tests/unit/A01/               # A01 独占
  experiments/A00/batch1/       # 本批日志、最小示例
  reports/handoff/A00_交接报告.md
```

A01 的专属写入范围为 `contracts/v1/`、`smartmuscle/core/`、
`tests/fixtures/contracts/` 等其任务书授权路径。A00 不写这些路径，也不改
A01 的 `configs/A01/`。所有输入与输出路径均相对 E；原始 App、数据、固件、
复算脚本和任务书只读。

## 2. 注册规则

### 2.1 显式注册，无自动发现

`build_pipeline(config, modules)` 只接受调用方明确传入的 `ModuleBinding`；
不会扫描 `smartmuscle/`，不会自动把目录里有 `__init__.py` 的代码当模块。
默认 `modules=None` 是**空注册表**；`configs/runtime/bootstrap.json` 是空
任务配置。空配置可以构造并调用 `diagnostics()`，报告 `state="empty"`,
`ok=true`、零任务、零模块。

`ModuleBinding` 由三部分组成：

```python
ModuleBinding(
    spec=ModuleSpec(...),  # 版本、能力、时间尺度、超时、reset 等元数据
    handler=callable,      # handler(message, InvocationContext) -> Mapping | Iterable[Mapping] | None
    reset=callable | None, # reset(ResetEvent) -> None；有 reset_scopes 时必填
)
```

### 2.2 `ModuleSpec` 字段

这是第一轮注册描述符；A01 可以把它拆成正式类型，但必须保留以下语义。

| 字段 | 类型（A00 注册描述符） | 必填 | 语义 |
|---|---|---:|---|
| `name` | str | 是 | 全局唯一模块名；第一轮替身用 `fake.*` 前缀 |
| `version` | str | 是 | 模块/适配器版本，不能为空 |
| `provides` | tuple[str, ...] | 是 | 输出的能力名；第一轮为角色限定字符串的占位约定 |
| `requires` | tuple[str, ...] | 否 | **必需**输入能力；决定依赖边与可用性 |
| `optional_requires` | tuple[str, ...] | 否 | **可选**能力；缺失只报告，不使模块/独立任务失效 |
| `reads` | tuple[str, ...] | 否 | 可读状态的逻辑名（如 `rep.active`）；A01 可正式化 |
| `emits` | tuple[str, ...] | 否 | 产生的消息/记录类型名，供审计；当前不做事件总线路由 |
| `time_scales` | tuple[`T1`,`T2`,`T3`,`T4`, ...] | 是 | 允许被调用的时间尺度；至少一个 |
| `timeout_ms` | float \| None | 是 | 正的毫秒超时声明；`None` 必须显式写。**首批仅登记，不抢占/强制超时** |
| `reset_scopes` | tuple[`session`,`stream`,`clock_segment`,`set`,`revision`, ...] | 是（可为空） | 本模块接受哪些 reset 事件；有值时必须有 `reset` 回调 |
| `state_owner` | str | 是 | 状态责任人（`A02`…`A19` 或 A00 运行时）；不能写空 |
| `depends_on_sources` | tuple[str, ...] | 否 | 站内原始来源 ID（如 `emg-1`）；只用于按来源定向 reset |
| `source_path` | str | 是 | 相对 E 的实际实现/适配文件；必须存在且位于 E 内 |
| `evidence` | `real` \| `substitute` | 是 | 真实模块或替身。`tests/` 下文件只能标 `substitute` |

构建时拒绝：重复模块名、缺必填描述、能力列表重复、必需/可选取交集、
非法超时、`reset_scopes` 非空却无 reset 回调、`source_path` 不存在或越出 E、
把测试文件标成 `real`、必需能力依赖成环。缺少某个必需能力不会阻止建
`Pipeline`，但会让依赖它的任务/模块在诊断中标 `blocked` 并列出缺项，
不阻塞其他独立任务。

第一轮的 `provides`/`requires` 是**不透明字符串占位**，例如
`candidate.activity@upper_arm.right` 或 `count.main`。正式
`Capability`、身体地点、侧别、时间有效性和质量门条件由 A01 冻结；在 A01
返回前不得把本名字当最终标准。

### 2.3 任务、路由与冗余来源

`configs/runtime` 的 `runtime.v1` 仅描述任务组合，A00 独占。当前
`configs/runtime/bootstrap.json`：

```json
{
  "schema_version": "runtime.v1",
  "profile": "bootstrap",
  "tasks": []
}
```

任务的 `routes` 是**可选路径的析取**；一条 `route` 的 `requires` 是必须
同时满足的**合取**，`optional` 缺失只是警告：

```json
{
  "schema_version": "runtime.v1",
  "profile": "unit-test",
  "tasks": [
    {
      "name": "count",
      "routes": [
        {
          "route_id": "act-optional-flex",
          "requires": ["candidate.activity"],
          "optional": ["candidate.flex"]
        },
        {
          "route_id": "fallback",
          "requires": ["count.fallback"]
        }
      ]
    }
  ]
}
```

- 诊断逐任务、逐路由列出 `missing_required` 与 `missing_optional`。
- 任一完整路由可用，任务即 `available`；否则明确列出所有候选路由的缺项。
- 独立任务互不连坐；空的 `tasks` 是合法 `state="empty"`。
- 同能力有多个提供者不会相加计票；第一轮选名字字典序最早的**可用**提供者，
  仅为确定性占位。正式的证据选择须按任务、测点、侧别、时间有效性、质量、
  覆盖率、时延和验证误差选主来源并保留备选；**第一轮尚未实现质量选择**。
- A15 的双侧配对回执只补关系，不应重新触发检测；A19 只能在第七批冻结后
  作为可选插件挂载。这些接线在后续批次完成。

### 2.4 时间尺度边界（第一批已执行的硬门）

- `process_stream(packet)` 只调用 `time_scales` 声明含 `T1` 的模块；不接受
  T4 处理器。
- `analyze_session` 与 `finalize_set` 只调用声明含 `T4` 的模块。
- `recompute_repetition` 只调用声明含 `T4` 的复查模块。T2/T3 的公开入口
  **尚未实现**，保留给后续 A09/A10/A11 冻结后的事件适配器，不伪称已运行。
- handler 返回项若声明了 `time_scale`，必须等于当前调用尺度；T1 调用返回
  `time_scale="T4"` 会抛 `TimeScaleViolationError`。不得用「先回填再算」跨越
  因果边界。
- `analyze_session` / `finalize_set` 不会调用 `process_stream`；`A14`
  风格复查只能通过 `InvocationContext.reference_snapshot` 拿到当次
  **冻结副本**，不会拿到可变的 A16 当前参考对象。

### 2.5 状态归属（摘要）

完整表、调用图和 reset 规则见 `docs/architecture/runtime.md`。

| 状态/决定 | 所有者 | A00 的角色 |
|---|---|---|
| 公共类型、字段/单位/空值/枚举、Schema、序列化 | A01 | 使用；不替 A01 定义正式契约 |
| 设备原始流、时钟段、缺口、原始覆盖右界、校时映射 | A02 | 只保留传入时间；不推算校准或覆盖 |
| 标定、形变证据 | A04 | 只按注册的源依赖重置/调用 |
| 肌电质量/污染标记 | A05 | 只调用与记录；不得从事件删次或回写检测器 |
| IMU 姿态/轨迹 | A06 | 只按能力查询 |
| 提取路径 `watermark_ms`、检测器因果状态 | A08 | 只消费冻结输入；分箱水位第一轮未实现 |
| 重复树、拆分/计数、`active_reps`、待确认 | A09 | `RevisionLedger` 的组代数是 A09 控制面通知的只读副本；不自行判拆 |
| 动作类别 | A10 | 只透传能力；不判类 |
| 换向与四阶段 | A11 | 只在冻结后调度；不修改阶段 |
| 启动时差/同进度对齐 | A12 | 后批接入 |
| 视觉轨迹/行程达标 | A13 | 后批接入；候选独立交 A09 |
| 速度损失/外部重力矩 | A14 | 只用调用的 `as_of` 快照；不看当前更新后的参考 |
| 同侧协同/双侧关系 | A15 | 回执只补关系，A00 不重复触发检测 |
| 个人参考、提示仲裁与提示内容 | A16 | 只在 `Pipeline._prompt_log` 提供只追加保存；不能改写历史 |
| 模型包、端侧适配 | A17 | 后批只读加载与登记 |
| 独立验收/消融 | A18 | 独立于 A00，不参与调度决定 |
| 体重秤/支撑 | A19 | 第八批可选插件，不得反向触发动作 |
| 注册表、任务路由、去重、会话指针、reset 路由、派生缓存索引 | A00 | 只做控制面；不拥有业务决定 |

`Pipeline._prompt_log` 是 A16 提示内容的只追加存储机制，不赋予 A00 生成或
修改提示的权限：没有删除、覆盖或清空提示的 API；修订和重算不改写旧提示。

## 3. 公开入口（A01 已复核名称与职责）

任务书第 1 节的四个 `Pipeline` 方法名与返回形态已由 A01 复核接受；正式
envelope 字段按 contract 1.0.0 使用。详细参数、单位、异常和重置时机见
`docs/modules/A00.md` 与 `docs/integration/freeze.md`。

| 入口（`Pipeline` 方法） | 参数 | 返回 | 最小调用 |
|---|---|---|---|
| `build_pipeline(config=None, modules=None)` | config 可为 None/`RuntimeConfig`/映射/路径；modules 为 `ModuleBinding` 可迭代 | `Pipeline` | `p = build_pipeline()` |
| `process_stream(packet)` | 正式 contract 1.0.0 T1 runtime envelope；只用 T1 | `DispatchResult` | `p.process_stream(packet)` |
| `analyze_session(session)` | 完成的场次快照映射，必须含 `session_id`；只用 T4 | `DispatchResult` | `p.analyze_session({"session_id": "s"})` |
| `finalize_set(set_id)` | 当前活跃会话的组 ID；只用 T4 | `DispatchResult` | `p.finalize_set("set-1")` |
| `recompute_repetition(rep_id, revision)` | 已接收的 rep ID，当前组/重放代数 `set_revision`（非负 int） | `DispatchResult` | `p.recompute_repetition("merged", 1)` |

第一轮还提供控制面辅助入口（不是任务书四项主入口）：

- `p.diagnostics()`：返回 `DiagnosticsReport`；诊断不会改状态。
- `p.reset_stream(source_id, reason="gap")` / `p.reset_for_clock_rollback(source_id, new_clock_segment)`：
  只对声明对应 scope 且依赖该来源的模块发 reset。
- `p.apply_revision(notice)`：接收 A09 替身风格的修订通知；随后由调用方
  调 `p.recompute_repetition(...)`。这是第一位“通知→失效→重放”的显式
  适配口，A01 冻结 RevisionEvent 后仍由 A00 适配。
- `p.append_prompt(entry)` / `p.prompt_log()`：只追加存储与防御性读取。
- 诊断型缓存助手 `p.cache_derived(key, depends_on, value)` /
  `p.cached_derived(key)` / `p.has_derived(key)`：只供 A00 记录待失效的
  下游派生行，不是业务指标所有者。

`DispatchResult.status` 目前使用：`processed`、`no_handlers`、`duplicate`、
`stale`、`duplicate_recompute`。所有结果是纯数据 `dataclass`，可转为映射
证据；调用方不能据 `processed` 推断任何医学或性能结论。

## 4. A00 正式运行时 envelope（contract 1.0.0）与一条模拟消息

`process_stream` 的字段语义如下（与 A01
`contracts/v1/schema/runtime_envelope.schema.json` 一致）；A01 已定义正式
runtime envelope，A00 入口用 `validate_runtime_envelope` 校验，不解释
`payload` 的内部形状。

| 字段 | 类型/单位 | 必需 | 语义 |
|---|---|---:|---|
| `envelope_version` | str，const `"1.0.0"` | 是 | 正式 runtime envelope 版本；不是记录 `schema_version` |
| `message_id` | str | 否 | 一次投递的传输 ID；不参与 A00 去重 |
| `kind` | str | 是 | 消息类型；A01 正式定义 |
| `time_scale` | `"T1"`…`"T4"` | 是 | `process_stream` 必须 T1；其余三个入口必须 T4 |
| `session_id` | str | 是 | 场次 ID；会话切换复位会话作用域节点 |
| `set_id` | str \| null | 否 | 组 ID；无组可为 null |
| `rep_id` | str \| null | 否 | 重复 ID；A09 独占 |
| `set_revision` | int ≥ 0 | 是 | 0 起的组/重放代数；不是 1 起的记录 `revision`，不是可用时间 |
| `event_time_ms` | float，ms | 是 | 会话物理时间轴上的事件发生/起点；不从到达时刻推定 |
| `available_at_ms` | float，ms | 是 | 当时实际可见时间；与发生时间、提交修订时间分开记录 |
| `source_ids` | list[str]，唯一 | 是 | 可为空；原始来源 ID；多个转发副本保留同一 `dedupe_key` |
| `dedupe_key` | str | 是 | 同一逻辑观测的稳定幂等键；重复投递同键只处理一次 |
| `task` | str \| null | 否 | 明确请求的任务名，须在 runtime config 中；无则按尺度调用全部可用模块 |
| `payload` | mapping | 是 | 业务载荷（可为空对象）；A00 不校验其内部形状 |
| `reference_snapshot` | object \| null | 否 | 只作为冻结的 `InvocationContext.reference_snapshot` 传入，不进普通 message |

正式字段名最终就是 `event_time_ms`/`available_at_ms`；运行时时间字段全部用
**毫秒**（`*_ms`），设备原始微秒只留在 A02 的 raw 层；不在 A00 envelope 里
混用。正式校验要求 `available_at_ms >= event_time_ms`，且不允许未知字段。

**一条模拟消息（仅合成，用于 A01 对齐字段；默认空注册表会返回
`no_handlers`，不是真实算法结果）：**

```json
{
  "envelope_version": "1.0.0",
  "message_id": "demo-0002",
  "kind": "test.detection_candidate",
  "time_scale": "T1",
  "session_id": "sess-demo",
  "set_id": "set-demo",
  "rep_id": null,
  "set_revision": 0,
  "event_time_ms": 1000.0,
  "available_at_ms": 1260.0,
  "source_ids": ["stream-emg-1", "stream-imu-1"],
  "dedupe_key": "test:stream-emg-1:clock-1:seq-100",
  "payload": {
    "candidate": {"start_ms": 1000.0, "end_ms": 1200.0}
  }
}
```

该消息从 E 的最小运行（`experiments/A00/batch2/minimal_example.py`）可复现：
`build_pipeline().process_stream(...)` 返回
`status="no_handlers"`、`invoked_modules=()`、`outputs=()`，并推进临时
`latest_available_at_ms` 到 `1260.0`。同一包再送一次会返回
`status="duplicate"`，不重新调用任何模块。

### 分箱与可见时间（必须与 A01/A09/A17/A18 一致）

当前只保留 `event_time_ms`、`available_at_ms` 与 `set_revision` 的字段区分，
**尚未实现**真实分箱水位、桶闭合或事件确认。接入 A02/A08/A09 时必须按
任务书语义：

- 序号连续、网格已知的 N 个样本，覆盖右界先在设备时间算
  `t0_us + N*1_000_000/fs`，再 `map_time(...)` 到会话毫秒；不能用末样本
  时间或接收时刻替代覆盖右界。
- 100 ms 箱 `[s,e)` 仅在当前路径 `watermark_ms ≥ e` 且所需样本完整时正常
  闭合；`available_at_ms` 另记。重包不推进，乱序待补齐；确认缺口后残箱
  不可用并切段；重启/换路重建水位，同段只单调推进。
- 逐样本重放也按相同覆盖约定；孤立时间戳没有连续性证据时等待后续样本
  或可信结束标记。普通 `flush` 不补样；事件确认仍等 A09 的后续证据。
- A00 不使用到达时间或 `latest_available_at_ms` 充当证据水位；
  `latest_available_at_ms` 只是 A00 已见可用时间的最大记录，不触发任何
  T1 放行或闭合。

## 5. A00 修订通知与重放约定（控制面，非 A01 记录 RevisionEvent）

A00 不决定 `superseded`/`replaced_by` 的领域规则；它只接收 A09 替身的
完整通知并做控制面：

```json
{
  "notice_id": "rev-1",
  "session_id": "sess-demo",
  "set_id": "set-1",
  "revision": 1,
  "replaces": ["merged-rep"],
  "creates": [
    {"rep_id": "left-rep", "start_ms": 1000.0, "end_ms": 1500.0,
     "source_ids": ["emg-right-01"]},
    {"rep_id": "right-rep", "start_ms": 1800.0, "end_ms": 2500.0,
     "source_ids": ["emg-right-01"]}
  ]
}
```

- 同一 `notice_id` 同内容重复投递 = `duplicate`，不会重复替换；
  同 id 不同内容报 `RevisionError`。
- 对同一 set 的 `revision` 必须逐次 +1；小于等于已接受版本的通知 = `stale`
  no-op（先检查，不读坏新内容）；跳跃到更大版本报 `RevisionOrderError`。
- `replaces` 必须引用当前仍 active 的叶子；`creates` 的 ID 不得已存在。
  旧叶子的记录保留但 `active=false`、`replaced_by=新叶`。计数、类别、阶段
  的最终决定仍由各自所有者给出，A00 的 `repetition_view()` 只是 A09 通知
  的只读副本，不提供计数 API。
- `apply_revision` 对 `affected_rep_ids` 和 `set:<set_id>` 命中的 A00
  派生缓存行做失效，记录 `earliest_affected_ms`；`recompute_repetition`
  只接受当前版本，再按 A09 当前有效叶子触发 T4 复查。旧修订的重复请求
  返回 `stale`，重复重放返回 `duplicate_recompute`。
- 真实 A09 事件接入后，适配器应把 `apply_revision` 与
  `recompute_repetition` 串为一次链路；第一轮为显式两步，不冒充自动
  级联。依据 `earliest_affected_ms` 从干净前缀快照重放全部受影响依赖的
  细粒度快照还未实现，当前按依赖 ID / set 标签整体失效受影响派生行。
- 提示日志不因上述任何流程追加、缩短或重写；它只能通过 `append_prompt` 追加。

## 6. 给 A01 的复核清单（历史；A01 已逐项答复）

A01 已在 `contracts/v1/A00_REVIEW_RESPONSE.md` 逐项答复，A00 已按第 2–5 点
完成第二批适配并写 `docs/integration/freeze.md`。以下保留原复核清单：

1. 是否接受四个公开入口名为 `Pipeline` 上方法？逐项给出参数、返回、
   状态所有者、重置时机、错误行为、最小调用（任务书要求）。
2. `RuntimeEnvelope` 是否保留 `session_id/set_id/rep_id/revision/event_time_ms/
   available_at_ms/source_ids/dedupe_key/time_scale` 的区分？哪些改名为正式字段？
3. `available_at`、`revision`、`event_time`、`event_time_ms` 的最终单位与类型
   如何；设备 µs 只在 A02 保留的边界是否清晰？
4. 把临时字符串 capability 替换为正式 Capability（任务、部位、侧别、有效
   时间、质量条件）后，A00 的任务/路由与证据选择如何读取？
5. `RevisionEvent`、`repetition` 替换树、`Metric`、`Feedback` 等正式结构
   的字段名；A00 修订账本与派生失效应如何适配？
6. `state_owner`、`reset_scopes`、「提示只追加」与 T1/T4 边界有无冲突，
   哪些状态应归 A01/A09/A16 正式持有？

**第二轮结果：** 已运行 A01 契约、包导入与 A00 替身回归并冻结
contract 1.0.0。真实 A02 以后模块仍未接入，不启动其他 Agent；后续仍须
按各自批次逐项接入与独立验收。
