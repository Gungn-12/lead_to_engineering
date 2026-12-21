# SmartMuscle 第一轮 · 公共数据结构与接口 v1

> 交付版本：**A01-B1-R1 / contract 1.0.0 / 2026-12-20**
> 状态：**A01 可复测，已提交 A00 复核；A00 尚未写 `freeze.md`，尚不是集成冻结。**
> 工程根 E：`/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`

本文件是 `smartmuscle/core`、`contracts/v1/schema/contract.schema.json` 和样例的人工规范。
机器验证以 JSON Schema + Python 验证器为准；字段逐项字典见
[`OBJECT_DICTIONARY.md`](OBJECT_DICTIONARY.md)；版本规则见
[`VERSIONING.md`](VERSIONING.md)；MDF 目录见 [`mdf_profiles.json`](mdf_profiles.json)。
三者冲突时：Schema/验证器 > 本文件 > 对象字典的说明文字 > 示例。

A01 **只定义类型、校验、序列化和时间契约**。不实现信号算法、计次、分相、分类、
参考计算、秤算法或端侧模型；不导入业务模块；不写共享运行配置。

## 1. 文件与导入

```text
contracts/v1/
  INTERFACES.md                 本文件（入口、单位、时钟、所有者、重置、错误）
  OBJECT_DICTIONARY.md          30 个 record_type 的逐字段类型/必填/可空/单位
  VERSIONING.md                 版本、不兼容流程、JS 大整数安全表示
  mdf_profiles.json             history_bin256 / app_legacy / welch_v04 的固定定义
  schema/contract.schema.json   单记录 JSON Schema（Draft 2020-12，含 30 个 oneOf）
  schema/runtime_envelope.schema.json  A00 运行时传输信封（不是 record_type）
smartmuscle/core/
  __init__.py                   唯一建议导入面
  schema.py                     契约 Schema 构建/读取（生成文件由测试对拍）
  validation.py                 validate_record / validate_records
  serialization.py              to_json / from_json
  timing.py                     map_device_time_us / coverage_right_ms / 可见性
  watermarks.py                 WatermarkLedger（契约级状态机）
  runtime.py                    validate_runtime_envelope 等
  compatibility.py              check_model_compatibility
  enums.py, errors.py, types.py, py.typed
```

```python
from smartmuscle.core import (
    validate_record, validate_records, to_json, from_json,
    coverage_right_ms, map_device_time_us, is_visible, box_closed,
    WatermarkLedger, check_model_compatibility,
    validate_runtime_envelope, to_envelope_json, envelope_from_json,
)
```

入口运行依赖：Python ≥3.11、`jsonschema`（本机 4.25.0）。测试还使用 `pytest` 8.4.2。
`smartmuscle/core` 不导入 `smartmuscle.pipeline` 或任何算法模块。A00 的
`pyproject.toml` 目前未列 `jsonschema`；**请 A00 在冻结前将其加入运行依赖**
（本轮不改 A00 文件）。Node 只用于本地 JS 大整数交叉检查（本机 v24.15.0），不是
Python 运行依赖。

## 2. 最小调用（均从 E 执行、禁用字节码/缓存）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B - <<'PY'
import json
from pathlib import Path
from smartmuscle.core import validate_record, validate_records, to_json, from_json

records = json.loads(Path("tests/fixtures/contracts/valid/all_valid.json").read_text())
assert validate_records(records, require_sources=True).valid
metric = next(r for r in records if r["id"] == "metric-mdf-rep1")
text = to_json(metric)
assert from_json(text) == metric and '"value":null' in text
print("ok", len(records), metric["status"])
PY
```

预期输出 `ok 58 unavailable`。完整测试：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A01/ -q
```

## 3. 公共入口：参数、返回、单位、状态、重置、错误、最小调用

以下 `record_type` 是展开运行时信封之后的**记录**（见 §6）。所有函数的入参都是
JSON 原生 Mapping/值，不负责向磁盘写文件。若 `raise_on_error=False`（默认），
验证失败以返回值表示；若为 true，抛 `ContractViolation`。两个 `ValidationResult`
均为不可变 `dataclass`。

### 3.1 `validate_record`

```python
validate_record(record, *, record_type=None, raise_on_error=False) -> ValidationResult
```

- `record`：单条 JSON 记录 Mapping（**不接受 JSON 文本**；文本先走 `from_json`）。
  不修改输入。被验证的字段遵循 Schema 的类型、单位：
  `*_ms`=会话毫秒 number，`*_us`=设备微秒十进制字符串，`Hz`/`samples` 等在字段名中。
- `record_type`：可空、默认 `None`；非空时必须等于 `record.record_type`。它决定 Schema
  分支；缺省由 `record_type` 字段选择。未知类型给 `UNKNOWN_RECORD_TYPE`。
- `raise_on_error`：默认 `False`；`True` 时抛 `ContractViolation`。
- **返回**：`ValidationResult(valid, record_type, errors: tuple[Violation,...],
  checked_records=1)`；`bool(result)` 等于 `valid`。`to_dict()` 可用于日志；
  `raise_for_errors()` 抛错。错误含稳定 `code`、JSONPath-like `path`（根为 `$`）、
  `message`。
- **单位/坐标**：不换算；只检查 Schema 中声明的单位 token 与数值范围。`ms` 是会话
  时间轴，`us` 是设备时间，二者不混写。
- **状态所有者**：无——纯函数，无状态；**重置**：不需要。
- **错误行为**：返回/抛出 `SCHEMA_*` 结构错误、`NON_FINITE_NUMBER`、
  `INVALID_INTERVAL`、`AVAILABLE_BEFORE_EVENT`、`REVISION_BEFORE_AVAILABLE`、
  `MISSING_REASON`、`COUNTABLE_RULE`、`PROFILE_PARAMETER_MISMATCH` 等本记录级错误。
  通过不表示跨记录引用/水位正确；那由 `validate_records` 检查。
- **最小调用**：`assert validate_record(metric).valid`；反例见
  `tests/fixtures/contracts/invalid/quality_out_of_range.json`。

### 3.2 `validate_records`

```python
validate_records(records, *, require_references=True, require_sources=False,
                 raise_on_error=False) -> ValidationResult
```

- `records`：可迭代单记录 Mapping；内部转 list。空列表是合法结构（无记录可检查）。
  不修改输入；重复调用必须结果一致。
- `require_references`：默认 `True`，所有类型化外键、`supersedes/replaced_by`、
  member 引用必须在给定集合存在；缺失 `REFERENCE_NOT_FOUND`，类型不符
  `REFERENCE_TYPE_MISMATCH`。只为不完整工作集可显式关闭。
- `require_sources`：默认 `False`；设为 `True` 时 `source_ids` 也必须能在集合内找到
  （便于归档全链验证）。默认允许原始 packet/chunk token 作为来源 token。
- 返回：集合级 `ValidationResult`，`checked_records=len(records)`，`record_type=None`。
  单条错误的路径为 `$[i]...`；跨记录聚合错误的路径可能为 `$` 或 `$.字段`。
- 检查：单条结构、稳定 id 类型冲突、修订号严格递增/重复修订冲突、引用存在与类型、
  `supersedes/replaced_by` 对称且无环、替代段不可计数、同设备 binding/时钟区间不重叠、
  Session→Set→Repetition→Phase 包含、跨时钟段拼接、覆盖右界公式、水位取最小值、
  双侧组两成员/角色/包络/无重复占用。
- 状态所有者：无；重置：无。
- 最小调用：
  ```python
  r = validate_records(records, require_sources=True)
  assert r.valid, r.to_dict()
  ```

### 3.3 `to_json` / `from_json`

```python
to_json(record, *, indent=None, sort_keys=False, validate=True) -> str
from_json(payload, *, expected_type=None, validate=True) -> dict[str, Any]
```

- `to_json.record`：单条记录 Mapping；`indent` 默认 `None`（紧凑分隔符），
  `sort_keys` 默认 `False`。`validate=True` 先跑 `validate_record`，失败抛
  `ContractViolation`。始终 `allow_nan=False`；输出 UTF-8 可读 JSON 字符串。
- `from_json.payload`：`str | bytes | bytearray`；`expected_type` 可空、默认 `None`；
  非空时同时断言 `record_type`。返回纯 JSON 原生 dict（不自动构造业务对象），
  与 Python 输入逐值相等。无法解析给 `ContractViolation(code="INVALID_JSON")`；
  `NaN/Infinity`、溢出到 inf、非对象根均拒绝；不会“修好”缺字段。
- 单位/时钟：只序列化，不转换时间/数值；大整数微秒保持字符串。`StrEnum` 输入写出
  其 wire 字符串，读回为普通 `str`（与 `StrEnum` 比较相等）。
- 状态所有者：无；重置：无。
- 最小调用：`assert from_json(to_json(record)) == record`；见
  `tests/unit/A01/test_serialization.py` 的 58 条往返。
- 严格解析 `NaN` 的样例是 `invalid/nonfinite_number.json`（故意含非标准 token，
  Python `json.loads` 能读它，`from_json` 必须拒绝）。

### 3.4 Schema 读取入口

```python
load_contract_schema() -> dict
schema_for(record_type=None) -> dict             # 返回深拷贝
build_contract_schema() -> dict                   # 构建器结果，用于防漂移对拍
```

- `schema_for(None)` 返回整包 30 个 `oneOf` 分支；`schema_for("metric")` 返回对应
  分支并在副本中带 `$defs`。未知 record_type 抛 `KeyError`。无状态、无重置。
- Schema `$id` 为 `urn:smartmuscle:contract:v1:record`；文件是 Draft 2020-12。
  `load_contract_schema` 只读本地文件；测试验证它与 builder 完全相等。
- 最小调用：`json_schema = schema_for("metric")`。

### 3.5 覆盖、时钟、可见时间辅助（纯函数，非算法）

```python
coverage_right_ms(stream, clock_segment, *, first_sample_index=0, sample_count) -> float
map_device_time_us(clock_segment, t_device_us, *, enforce_valid=True) -> float
is_visible(record, as_of_ms) -> bool
box_closed(watermark, box_end_ms, *, as_of_ms=None, components_complete=True) -> bool
```

| 入口 | 参数/单位/默认 | 返回与状态 | 错误/重置 |
|---|---|---|---|
| `coverage_right_ms` | `stream`/`clock_segment` 是已校验记录 Mapping；`first_sample_index` 旧样本索引，默认 0；`sample_count` 本次连续样本数 N，必填；`fs` 取 stream 的 Hz，`grid_origin_device_us` 取 stream | 返回**会话毫秒 float**，公式先在设备时间算 `grid_origin_us + (first+N)*1_000_000/fs`，再由该 clock 映射。N=5@500 Hz 得 10.0 ms，不是末样本 8 ms。无状态 | 负索引/负 N、非正 fs、超出 clock `[valid_from_ms,valid_to_ms]` 抛 `ValueError`；右界等于有效区间右端允许。无重置 |
| `map_device_time_us` | `clock_segment`；`t_device_us` 是十进制字符串或 Python int（设备 µs）；`enforce_valid` 默认 True | 返回会话 ms float；仿射公式见 §4；无状态 | 非数字/负 µs/非正 rate/越出 `[valid_from,valid_to)` 抛 `ValueError`。无重置 |
| `is_visible` | `record` Mapping；`as_of_ms` 会话 ms number | 当 `record.available_at_ms <= as_of_ms` 返回 True；没有 `available_at_ms` 的定义/实体返回 True（不是事件证据）。无状态 | 不修改；无重置 |
| `box_closed` | `watermark` Mapping、`box_end_ms`、`as_of_ms` 可空、`components_complete` 由调用方根据该箱所需样本证明 | 仅当可见（若给 as_of）且 watermark≥箱右界且 components_complete 为真；纯谓词，不证明样本存在、不确认拆分。无状态 | 缺字段抛 KeyError/TypeError；无重置 |

- 单位/时钟：上述都只在会话 ms 与设备 µs 的已定义边界内工作；设备 µs 不进入 A00
  运行时信封（A00 信封只有 `*_ms`）。返回的覆盖右界是**覆盖约定**，不是 ADC 实际转换
  同时发生的推断、不是末样本时间或接收时间。
- 最小调用：`assert coverage_right_ms(emg_stream, clock, sample_count=5) == 10.0`。

### 3.6 `WatermarkLedger`（契约级状态机，非 A08 检测器）

```python
ledger = WatermarkLedger(records=())          # 可传已含 coverage_boundary 的记录
ledger.register_coverage(cov) -> ValidationResult
ledger.observe(watermark) -> LedgerResult
ledger.current(session_id, path_id) -> dict | None
ledger.snapshot() -> dict
```

- `register_coverage`：一条已校验 `coverage_boundary`；相同 id 高 revision 可更新 lookup
  目标。结构非法抛 `ContractViolation`。
- `observe`：一条 `watermark` Mapping。返回 `LedgerResult(status, accepted,
  state_changed, effective_watermark_ms, effective_signature, message, violations)`；
  `to_dict()` 可存日志。可能状态：`initial`, `advance`, `unchanged`, `duplicate`,
  `new_segment`, `rewound`, `stale_segment`, `stale_revision`, `stale_revision_time`,
  `stale_visibility`, `unknown_coverage`, `duplicate_conflict`, `invalid`。
  `accepted` 表示消息可接受，`state_changed` 才表示有效水位改变。
- **状态所有者与范围**：A08 是正式路径级水位所有者；此类实例只是本地/测试用契约
  状态账本，不替代 A08 状态。键为 `(session_id, path_id)`，切换场次不会串值；本类不
  主动删除其它场次状态。需要在场次结束时释放，丢弃该实例或调用方分隔实例。
- **重置**：签名为排序后的 `(stream_id, clock_segment_id, continuity_id)` 三元组集合。
  新 clock segment 或新 continuity 是 `new_segment`，允许低值起新段；旧签名永久
  `closed_signatures`，重放旧签名给 `stale_segment`。同一签名内 watermark 不得小于
  已接受值（`rewound`，状态不变）；重复同 id/同 revision/同内容为 `duplicate`（无
  副作用）；同 id/revision 改内容为 `duplicate_conflict`。`available_at_ms` 不得早于
  已接受状态（`stale_visibility`），用新可用时间才可推进。
- **错误行为**：非法 watermark 返回 `LedgerResult(status="invalid", violations=...)`，
  不抛异常；不合法 coverage 注册抛 `ContractViolation`；未知 coverage id 返回
  `unknown_coverage`。`observe` 不修改输入。
- **注意**：ledger 仅检查签名/最小值/状态不变量，不独立重建集合级引用/时钟覆盖公式；
  调用方必须同时对完整归档跑 `validate_records`。
- **最小调用**：`ledger = WatermarkLedger(base_bundle); r = ledger.observe(wm); assert r.accepted`。

### 3.7 模型清单兼容性

```python
check_model_compatibility(manifest, requirement=None) -> CompatibilityResult
COMPATIBILITY_FIELDS -> tuple[str, ...]
```

- `manifest`：`model_manifest` 记录 Mapping；`requirement` 可空，或 Mapping /
  `(字段, 期望值)` 序列，字段名见 `COMPATIBILITY_FIELDS`，包括 `model_id`,
  `model_version`, `feature_id`, `feature_version`, `feature_scope`,
  `mdf_profile`, `branch`, `sampling_rate_hz`, `window_type`, `window_samples`,
  `overlap_samples`, `band_hz`, `algorithm_version` 等。默认只检查清单自身及 profile
  一致性；给定 requirement 后每个字段必须存在且精确相等（`band_hz` 按值）。
- 返回 `CompatibilityResult(compatible: bool, issues: tuple[Violation,...])`；
  清单自身无效也返回 false。缺失 `MODEL_FIELD_MISSING`，不等 `MODEL_FIELD_MISMATCH`，
  参数不符 `PROFILE_PARAMETER_MISMATCH`。**无状态、无重置**；不 fallback、不取最新。
- 最小调用：见 §5.2。

### 3.8 运行时传输信封（与记录分开，不增加 record_type）

```python
validate_runtime_envelope(envelope, *, expected_time_scale=None,
                          raise_on_error=False) -> ValidationResult
to_envelope_json(envelope, *, indent=None, validate=True) -> str
envelope_from_json(payload, *, expected_time_scale=None, validate=True) -> dict
```

- 信封是 A00 调度传输对象，**不是**30 种存储记录之一；`ValidationResult.record_type`
  用伪值 `"runtime_envelope"`。字段：`envelope_version`（`"1.0.0"` 必填）、
  `message_id`（可空可选）、`kind`（非空）、`time_scale`（T1..T4）、`session_id`、
  `set_id`/`rep_id`（可空可选）、**`set_revision`**（≥0，组/重放代数，不是记录
  revision）、`event_time_ms`、`available_at_ms`、`source_ids`（可为空数组，唯一）、
  `dedupe_key`（非空）、`task`（可空可选）、`payload`（object，默认空对象）、
  `reference_snapshot`（可空可选 object）。
- `expected_time_scale`：可空；`process_stream` 用 `"T1"`，`analyze_session`/
  `finalize_set`/`recompute_repetition` 用 `"T4"`。不符
  `ENVELOPE_TIME_SCALE_MISMATCH`。`available_at_ms >= event_time_ms`。
- 状态所有者：A00（会话指针、去重、按尺度调度、reset 路由）。**无 A01 状态/重置**；
  本函数只验证。`to_envelope_json`/`envelope_from_json` 同样拒绝非有限数和非法 JSON。
- 最小调用：`assert validate_runtime_envelope(env, expected_time_scale="T1").valid`；
  正例在 `tests/fixtures/contracts/valid_envelopes.json`。

## 4. 时间、覆盖、水位与可见性

### 4.1 四种时刻必须分开

| 语义 | 代表字段 | 含义 / 约束 |
|---|---|---|
| 采样覆盖右界 | `coverage_right_ms` / `watermark_ms` | 连续覆盖的右开边界。只表示覆盖约定，不能当 ADC 同时刻、末样本时间或接收时刻 |
| 事件发生/应用 | `event_time_ms` | 事件在会话时间轴上的发生锚点。不是可见时间 |
| 实际可见 | `available_at_ms` | 该证据第一次可供因果消费者使用的时间。验证要求 `available_at_ms >= event_time_ms`；不可使用晚到但声称更早可见的记录 |
| 提交修订 | `revision` + `revision_time_ms` | `revision` 从 1 递增，`revision_time_ms >= available_at_ms`；历史修订不可回改；A00 信封 `set_revision` 另算 |

`CoverageBoundary` 与 `Watermark` 没有 `event_time_ms`，其覆盖右界是独立时间事实；在
样例 `cov-emg-1` 中同时存在 `coverage_right_ms=500`, `available_at_ms=510`,
`revision_time_ms=515`；在 `rep-split-a` 中三者分别为 `event_time_ms=12700`,
`available_at_ms=16400`, `revision_time_ms=16500`。不要合并这些字段。

`revision_time_ms` 是提交修订的**时间**，`revision` 是修订**编号**，两者不同。
验证器还要求同 id 多个修订的 `revision` 唯一/递增且 `revision_time_ms` 随号增加。

### 4.2 采样覆盖公式（A02 产生，A08 取最小值）

对已知采样网格 `t0_us`、采样率 `fs` 的**连续** N 个样本：

```text
device_boundary_us = t0_us + N × 1,000,000 / fs      # 先在设备时间算
coverage_right_ms  = map_time(device_boundary_us)    # 再映射到会话 ms
session_ms = session_time_origin_ms
           + (device_us - device_time_origin_us) × rate / 1000
```

`[start_ms, end_ms)` 左闭右开。N 是覆盖的样本数，右界不是第 N 个（末）样本的时刻，
也不是 `available_at_ms`/接收时间。`rate` 无量纲；设备微秒字段是字符串。
A02 为每个 source/clock_segment/channel 产生 `coverage_boundary`；A08 的
`watermark` 对当前检测路径所需 stream 的 `coverage_right_ms` 取最小值，且
`watermark_ms == min(coverage_ids.coverage_right_ms)`，`available_at_ms` 不早于任一
分量可用时刻；`required_stream_ids` 与 `coverage_ids` 必须一一对应。

### 4.3 100 ms 箱闭合与事件确认

对箱 `[s,e)`：只有当前路径水位 `watermark_ms >= e`、该箱所需样本完整且证据在
`as_of_ms` 已经可见时，`box_closed` 才为真。必须另记 `available_at_ms`。
- 重包不推进；乱序等待补齐；确认缺口时残箱不可用并切换连续性，不能越过缺口补正常箱。
- 重启、换路或校时回退后建立新的 `clock_segment`（及新的 continuity/stream）；旧段
  关闭；同一连续段只可单调推进，不得倒退。
- 普通 `flush` 不补样；确认缺口后残箱不可用。**箱闭合不等于拆分确认**：A09 仍需后续
  证据；T1 事件不能偷看未来；A00 的 `latest_available_at_ms` 不是水位。
- `WatermarkLedger` 负责同签名不倒退、旧签名不复活、重复幂等、场次隔离；
  完整集合验证另检查公式、引用和覆盖一致性。

### 4.4 时钟回退

`ClockSegment` 的 `valid_from_ms/valid_to_ms` 是会话时间半开区间，同一设备/场次的
有效区间不能重叠；`sequence` 递增。校时回退后不能改旧段，必须新增 `id` 与新的
`sequence`（可带 `supersedes_clock_segment_id`），旧段保留历史；新段有效起点从回退
边界开始。`map_device_time_us` 严格要求 `[valid_from, valid_to)`；覆盖右界可以等于
区间右端（[start,end) 的边界）。样例 `clock-emg-1` 有效到 30000，`clock-emg-2` 从
30000 开始；旧段在边界点拒绝，新段从 boundary 映射为 30000 ms。

## 5. 数据模型语义、所有者与重置

### 5.1 业务轨与采集轨

业务轨：`Session → Set → Repetition → Phase`；`Exercise`/`Variant` 是计划定义，
`RestInterval` 是运动终点到下次启动的间歇，**不是 Phase**。采集轨：
`Device → BindingSegment → SignalStream → SignalSlice/Gap`，加 `ClockSegment`、
`Calibration`、`CoverageBoundary`、`Watermark`。绑定决定测点/身体位置/侧别；
换人、换位、换朝向必须新建 `BindingSegment`，同设备活动区间不可重叠；同一来源的多个
转发副本只算一份证据（`source_ids` 的来源 token 不得把副本冒充独立证据）。

大数组永不内嵌：`SignalStream` 给网格元数据，`SignalSlice` 只引用 stream + 半开样本
索引 + 半开时间范围 + continuity/clock；`Gap` 切窗，不能跨缺口。`gap` 使后续使用新
continuity；`SignalSlice`/`Gap` 的 clock 必须等于其 stream 的 clock，否则
`CROSS_CLOCK_STITCH`。`signal_stream` 的 device/session 必须与 binding、clock 一致。

### 5.2 计划、目标、观测、预测各自独立

- `Set.plan_label/plan`、`Repetition.ordinal` 等是计划/业务标签；`user_goal` 是用户
  目标（`comparator`, `metric_key`, `target_value/low/high`），都不因观测而写回。
- 观测/派生证据在 `Evidence`、`Metric`、`Candidate` 等记录；预测在独立的
  `prediction` 记录（带 `model_manifest_id`, `confidence`, `status`）；两者不能互相
  覆盖。无值时 `value:null`，且 `status ∈ {unavailable,pending}` 必须给非空
  `reason`（如 `window_too_short`）；`quality=0`，不可填 0 当观测值。真实零值（如
  样例 `metric-zero-rep1` 的 `value=0`）是 `available` 的正常零，不是缺失。
- **计次状态与幅度分类分开**：`repetition.status/countable` 只表达计数资格/有效性；
  幅度是否达标是独立证据层（样例 `ev-rom-short-1`，`kind="rom_assessment"`,
  `payload.rom_class="below_target"`, `classification_scope="amplitude_only"`）。
  “完成但偏短”“幅度不明”等分类不能私自改 `repetition.status` 或 `countable`；可判/
  达标/未达标/幅度不明的分母与守恒须由 A13/A16 的评估口径及 A09 的计数拥有者处理，
  A01 不定义达标阈值。
- `Metric.scope` 至少包含 `session_id/set_id/rep_id/phase_id/window/measurement_id/
  support_window_id` 中一项；可组合同一对象的层级。无 rep 的独立测量用
  `measurement_id`（或预留 `support_window_id`），无 `rep_id` 合法，如样例
  `metric-weight-1`。A01 不计算秤/支撑指标；`measurement`/`support_window` 只是
  预留结构和不可用占位。
- `Capability` 是带有效期的能力声明：`capability` 是稳定能力 token，
  `target_type ∈ {device,binding_segment,measurement}` + `target_id` 指向实际对象，
  `status ∈ {supported,degraded,unsupported,unverified}`；可选 `task`,
  `modalities`, `body_sites`, `sides`, `valid_from_ms/valid_to_ms`, `min_quality`,
  `evidence_ids`, `requirements`。A00 的 `ModuleSpec.provides/requires/
  optional_requires` 可继续用该 token 作为路由键，但**可用性选择必须读取实际
  Capability/证据的有效时间、质量与目标**：`supported` 仅是声明，不冒充已验证效果；
  `degraded`/`unsupported`/`unverified` 要有 reason；`valid_to_ms` 半开；过期或
  target 不匹配的来源不进入该任务路径。`requirements` 是 A00 调度投影，不是另一个
  算法实现。

### 5.3 状态所有者与重置摘要

| 可变状态/决定 | 所有者 | 重置/失效边界 |
|---|---|---|
| 契约/Schema/枚举/对象字典 | A01 | 不持有运行时状态；变更按 VERSIONING |
| 会话指针、路由、去重、reset 回调、提示追加日志 | A00 | 新 session 重置 session 作用域；重复 dedupe_key 不重调；校时只重置依赖来源 |
| 原始流、clock map、gap、continuity、coverage right | A02 | 新场次/新 clock/新连续性重新建立；旧段不得复活；水位同段只单调 |
| 校准、形变证据 | A04 | binding 或位置/朝向变更开新 binding/calibration；旧标定不沿用 |
| 质量/接触伪迹 | A05 | 新质量事件/新 revision；不得改写旧标记，不自行删次 |
| 重复树、拆分/计数、active reps | **A09 独占** | 父段 replaced_by 后 countable=false；新 revision 不重置历史；active 只取有效叶 |
| 阶段边界 | A11 | pending/边界误差保留；重算新 revision，旧段失效 |
| 个人参考、反馈仲裁 | A16 | 参考每个 as-of 快照冻结；反馈只追加，不改历史提示 |
| 秤/支撑 | A19 | 无秤时 unavailable+reason；不得反向触发动作；只在最后批接入 |
| `WatermarkLedger` 实例 | 调用方（契约测试/A08 可复用） | 丢弃实例即清空；新签名关旧签名；session/path 分键 |

`state_owner`, `reset_scopes` 等模块注册字段归 A00 的 `ModuleSpec`，A01 不另造注册表。
A01 与 A00 的六点接口复核见 [`A00_REVIEW_RESPONSE.md`](A00_REVIEW_RESPONSE.md)。

### 5.4 替换树与双侧关系（两类规则不可混）

- **替换树**：`repetition`/`candidate`/`phase` 用 `supersedes`（新→旧）与
  `replaced_by`（旧→新）成对表达。集合验证要求对称、无环、方向/修订时间不倒退。
  父段 `status ∈ {superseded,retracted}` 时 `countable=false`。被替代的父段**不能计数**，
  子段才是有效叶。样例 `rep-long-1`（父，`countable=false`, `replaced_by=[split-a,split-b]`）
  与两个 `confirmed/countable=true` 子段（`supersedes=[rep-long-1]`）。
- **双侧**：`bilateral_group` 用 `group_event_id`, `role="bilateral_parent"`,
  `member_ids`（恰好 2 个唯一 id）, `member_roles`（一左一右）表达。成员记录自己的
  `start_ms/end_ms` 保持权威，父段 `start_ms/end_ms` 是 min/max 包络；父记录
  `counts_as_single_event=true` 时**只算一个聚合事件单位**，汇总不把两个成员再加一次。
  同一确认 group 不能复用成员，两个 group 不能共享 `group_event_id`。
- `countable` 是候选/重复记录的可计数资格；A09 是最终计数决定者。A01 验证规则
  （仅 confirmed、未 replaced 才能 true）但不输出计数值；集合级对拍样例的
  “事件级单位”是测试辅助视图，不是 A09 API。
- 样例 `bil-group-1`：两个 countable 成员（left 18000–19500；right 18050–19600），
  `group_event_id=bg-1`，`counts_as_single_event=true`；acceptance-3 的 4 个场景
  统计见 `tests/fixtures/contracts/README.md`。

### 5.5 证据最小样例（第四批前冻结，允许缺席）

固定 `evidence.kind` 与最小 payload 约定（可用 `evidence` schema + 各自样例）：
`visual_candidate`（遮挡时 `status="unavailable", reason="visual_occluded"`，不编候选）、
`pose_review`（初始/复判类别与理由）、`whole_session_emg_features`（必须带
`feature_spec`，`feature_scope="whole_session"`、完整 MDF 参数与
`feature_version`；不得当阶段特征）、`bilateral_relation_receipt`（引用
`group_event_id/role/member_ids/member_roles` 与 group 一致）。
`evidence_ids`/`payload`/`feature_spec` 在相应非必需场景可缺席；`unavailable/pending`
必须有 `reason`，不能把缺席伪装成 0 或负检测。位置见
`tests/fixtures/contracts/valid/03_visual_occlusion.json`、
`02_bilateral_one_two_members.json`、`05_frozen_evidence_minima.json`。

### 5.6 引用、隔离和版本约束

- 类型化外键必须存在且类型匹配；`source_ids` 默认允许 raw token，`require_sources=True`
  时也须在集合内（本包所有 58 条合法样例可通过 `require_sources=True`）。
- 同一 `id` 仅允许一种 `record_type`、同一修订的重复必须完全相同；`revision` 正整数，
  多修订按号递增且 `revision_time_ms` 严格增加。冲突/乱序给
  `REVISION_CONFLICT`/`REVISION_ORDER`。
- 同一设备 binding 区间不得重叠，新 binding 必须在旧段结束时刻或之后开始；
  clock segment 每个设备/场次序列唯一且区间不重叠；Set 的 interval 必须位于 Session，
  Repetition 必须位于 Set，Phase 必须位于 Repetition 内（半开边界，容差 1e-6 ms）。
- `validate_record` 只做本地规则；关系、水位、覆盖算术与区间跨记录约束在
  `validate_records`。严格集合验证失败时不会给出“最佳 effort”对象；调用方应记录
  `ValidationResult.to_dict()` 和首个偏差。

## 6. 与 A00 运行时的名称对照

A00 的**临时**运行时 envelope 已冻结为独立 schema（见 §3.8 与
[`A00_REVIEW_RESPONSE.md`](A00_REVIEW_RESPONSE.md)）；主要差异：

| A00 临时字段 | v1 正式字段 | 说明 |
|---|---|---|
| `revision`（0 起） | `set_revision`（0 起） | 记录 `revision` 从 1 起；二者类型相同、语义不同，不混用 |
| `available_at_ms` | `available_at_ms` | 最终名，仍是会话 ms；不是水位/到达时间 |
| `event_time_ms` | `event_time_ms` | 事件发生/应用；不得晚于 available |
| `payload` | `payload`（object） | A00 不解释；模块返回/消费的记录由 A01 Schema 校验，不能把 payload 的内部形状当调度依据 |
| `reference_snapshot` | `reference_snapshot` | 只作冻结的 as-of 上下文，不进普通消息 |
| `dedupe_key`, `time_scale`, `message_id`, `kind` | 保留 | `envelope_version="1.0.0"` 新要求；`source_ids` 可为空数组 |

A00 的 `Pipeline.process_stream`, `analyze_session`, `finalize_set`,
`recompute_repetition` 四个公开入口名称和返回 `DispatchResult` 的形态 A01 **接受**；它们
仍归 A00 实现。`process_stream` 只 T1、其余入口 T4 的硬门由 A00 维持。

## 7. MDF 口径与模型清单兼容性

三个 profile **不可互换**（完整定义及证据在 `mdf_profiles.json`）：

| 标识 | 固定要点 | 使用边界 |
|---|---|---|
| `history_bin256` | 500 Hz；256 点 Hann；重叠 128；逐窗去均值；20–210 Hz 内累计功率首次过半的离散频点；表值有小数舍入 | 历史 H07 消融/原逐次表只读对照，不是部署谱 |
| `app_legacy` | 原 App `powerSpectrum`；n=最大 2 的幂 ≤输入长度，上限 512，<64 无结果；周期 Hann；半窗步长；逐窗去均值；20–min(450,0.45·fs) Hz 的首次过半离散频点；500 Hz 上限 225 | 仅原 App 对照 |
| `welch_v04` | 原生 500 Hz；256 点周期 Hann；步长 128；逐窗去均值；平均单边 PSD；20/60/120/210 Hz 线性插值+trapezoid；首个累计半量在相邻积分点线性插值；短窗/低功率拒判；三带共用谱 | 新部署 A07；整次与分阶段分别入口，整次特征不可替阶段 |

`feature_scope` 是必填枚举（`whole_session`, `phase`, `rep`, `window`,
`measurement`）。`branch ∈ {raw,filtered}`、`sampling_rate_hz`、`window_type`、
`window_samples`、`overlap_samples`、`band_hz`、`algorithm_version` 与 profile 一起
存于 `FeatureSpec`/`ModelManifest`。`validate_record` 对已知 profile 的固定参数做
`PROFILE_PARAMETER_MISMATCH` 检查；`check_model_compatibility` 还比较调用方要求的
标识、作用域、特征版本等。A17 在加载时必须精确匹配，不符/缺失就拒绝路径并记录
issues，绝不静默回退到另一 MDF/特征/权重。

```python
required = {
    "feature_id": "emg_stats_14d",
    "feature_version": "1.0.0",
    "feature_scope": "whole_session",
    "mdf_profile": "welch_v04",
    "branch": "raw",
    "sampling_rate_hz": 500.0,
    "window_type": "hann_periodic",
    "window_samples": 256,
    "overlap_samples": 128,
    "band_hz": [20, 210],
    "algorithm_version": "welch_v04",
}
assert check_model_compatibility(manifest, required).compatible
```

## 8. 版本、序列化与 JS 安全摘要

`schema_version` 当前必须精确为 `1.0.0`；未知字段/未知枚举拒绝。`SUPPORTED_SCHEMA_VERSIONS`
目前只含 `1.0.0`。兼容新增/不兼容大版本流程、变更责任、版本与模型/特征版本区别见
`VERSIONING.md`。设备微秒字段（`*_us`）一律十进制字符串，用 JS `BigInt`；会话 ms 为
受限安全 number。缺失/未知/不支持不等于 0：用 null + status + reason；不要编造值。

## 9. 主要错误码（稳定，消息可改）

| 类别 | 代码示例 |
|---|---|
| Schema 结构 | `SCHEMA_REQUIRED`, `SCHEMA_TYPE`, `SCHEMA_ENUM`, `SCHEMA_CONST`, `SCHEMA_MAXIMUM`, `SCHEMA_MINIMUM`, `SCHEMA_ADDITIONALPROPERTIES` |
| 数值/时间 | `NON_FINITE_NUMBER`, `INVALID_INTERVAL`, `AVAILABLE_BEFORE_EVENT`, `REVISION_BEFORE_AVAILABLE`, `INVALID_SAMPLE_SLICE`, `INVALID_GAP` |
| 缺失/零/质量 | `MISSING_REASON`, `AVAILABLE_WITHOUT_VALUE`, `VALUE_PRESENT_WHILE_UNAVAILABLE`, `INVALID_UNCERTAINTY`, `UNCERTAINTY_EXCLUDES_VALUE` |
| 引用/修订/替换 | `REFERENCE_NOT_FOUND`, `REFERENCE_TYPE_MISMATCH`, `STABLE_ID_TYPE_CONFLICT`, `REVISION_CONFLICT`, `REVISION_ORDER`, `LINEAGE_SYMMETRY`, `LINEAGE_CYCLE`, `LINEAGE_REVISION_ORDER`, `COUNTABLE_RULE`, `REPLACED_BY_RULE` |
| 时间间隔 | `BINDING_INTERVAL_OVERLAP`, `CLOCK_SEQUENCE_CONFLICT`, `CLOCK_INTERVAL_OVERLAP`, `INTERVAL_CONTAINMENT`, `CROSS_CLOCK_STITCH` |
| 水位/覆盖 | `COVERAGE_RIGHT_MISMATCH`, `WATERMARK_VALUE_MISMATCH`, `WATERMARK_COVERAGE_MISMATCH`, `WATERMARK_TIME_MISMATCH`, `WATERMARK_SESSION_MISMATCH`, `AVAILABLE_BEFORE_COVERAGE`; ledger 状态见 §3.6 |
| 双侧/模型 | `BILATERAL_ROLE_MISMATCH`, `BILATERAL_MEMBER_TYPE`, `BILATERAL_ENVELOPE_MISMATCH`, `BILATERAL_MEMBER_CONFLICT`, `BILATERAL_GROUP_KEY_CONFLICT`, `PROFILE_PARAMETER_MISMATCH`, `MODEL_FIELD_MISSING`, `MODEL_FIELD_MISMATCH` |
| 信封 | `ENVELOPE_TIME_SCALE_MISMATCH`, `INVALID_TIME_SCALE`, `ENVELOPE_NOT_OBJECT`, `INVALID_JSON` |

## 10. 角色入口速查（A01 数据契约落点）

| 角色 | 公开入口（名字/状态仍由原角色负责） | 对 A01 的主要使用 |
|---|---|---|
| A00 主控与工程集成 | `build_pipeline`, `process_stream`, `analyze_session`, `finalize_set`, `recompute_repetition` | `validate_runtime_envelope`；`validate_records`；A00 调度不解析业务 payload；状态见 §5.3 |
| A02 数据接入与时钟同步 | `load_session`, `decode_block`, `push_block`, `fit_clock`, `map_time` | `ClockSegment`, `SignalStream`, `Gap`, `CoverageBoundary`, `SignalSlice`；覆盖公式 helper；A08 再按路径取最小水位 |
| A03 数据集与基线评估 | `iter_sessions`, `loso_splits`, `match_events`, `score_predictions` | 记录/事件/候选 canonical id 与 Metric/Feedback；A03 定评估口径，A01 不评分 |
| A04 佩戴校准与柔性形变 | `calibrate`, `analyze_flex`, `update_calibration` | `Calibration`, `BindingSegment`, `Evidence`/`Metric`；新 binding 必新标定引用 |
| A05 肌电质量与接触伪迹 | `screen_stream`, `assess_rep`, `fit_quality` | `QualityFlag`, `Evidence`；质量码/reason 不改 A09 计次 |
| A06 IMU 姿态与重力轨迹 | `update_imu`, `describe_orientation`, `review_class` | `Evidence(kind="pose_review")`, `SignalStream`, `Metric`；多模态证据可缺席 |
| A07 分阶段肌电频谱与包络 | `process_emg`, `phase_features`, `trend_by_phase` | `FeatureSpec`/`Metric` 带 MDF/scope/version；结果作 Evidence/Metric；A01 不算谱 |
| A08 多路径活动检测与因果状态机 | `fit_detector`, `predict_offline`, `push_samples`, `flush` | `Candidate`, `Evidence`, `CoverageBoundary`→`Watermark`；`WatermarkLedger` 可作契约门；不把 watermark 当确认拆分 |
| A09 连做拆分与统一计次 | `ingest_candidates`, `resolve_pending`, `active_reps` | `Candidate`→`Repetition`/`RevisionEvent`/替换树；独占 countable/active；父段失效不计数 |
| A10 五动作分类与备用识别 | `train_classifier`, `extract_features`, `classify_rep` | `ModelManifest`/`FeatureSpec`/`Evidence`/`Prediction`；整次特征带 `whole_session`；A01 不训练 |
| A11 换向点与四阶段分相 | `turn_candidates`, `resolve_phases` | `Phase` 的边界误差/pending；`RestInterval` 与阶段分离；状态变更新 revision |
| A12 启动时差与同进度对齐 | `estimate_onsets`, `fit_progress`, `project_features` | 事件/边界误差、`Metric`、`Evidence` 的 source/scope/version；A01 不估计 |
| A13 视觉运动学与行程达标 | `extract_trajectory`, `visual_candidates`, `assess_rom`, `summarize_rom` | `Evidence(kind="visual_candidate")`（遮挡缺席）、`Candidate`, 视频 `SignalStream`/`SignalSlice`, `Metric` |
| A14 速度损失与外部重力矩 | `assess_tempo`, `estimate_velocity_loss`, `review_moment` | `Metric`, `ReferenceSnapshot`, `Phase`/`Evidence`；只用 as-of 可见快照，不预测输出写观测 |
| A15 同侧协同与双侧配对 | `shoulder_arm_metrics`, `pair_bilateral`, `decompose_delays` | `BilateralGroup`（group_event_id/role/member_ids）、分侧边界保留、回执 Evidence；不双计 |
| A16 个人参考与反馈仲裁 | `get_reference`, `decide_feedback`, `update_reference`, `review_response` | `ReferenceSnapshot`（as_of 冻结）, `Feedback`（只追加）, `RevisionEvent`；提示不改写 |
| A17 模型导出与App独立适配 | `export_model`, `loadModel`, `processBlock`, `finalizeSet` | `ModelManifest`/`FeatureSpec` 精确兼容；`check_model_compatibility`；JS 用 BigInt 读 `*_us`；不声称端侧已实测 |
| A18 独立验收与消融实验 | 独立验收入口（contracts/baseline/causal/integration/parity/support） | 直接加载 v1 Schema/样例/无效例/覆盖与水位的独立验证；不采信 A01 自己的结论代替验收 |
| A19 体重秤与平衡支撑分析 | `register_capabilities`, `ingest_measurement`, `support_windows`, `compute_support`, `associate_support` | 独立 `Measurement`/`SupportWindow`；Metric 可无 rep；无秤 unavailable+reason；不得反向触发动作 |

**未实现/未验证（A01 第一轮边界）**：真实传感器/视频/标定/训练模型/端侧预测/秤算法
均未运行；本轮证据是合成契约样例与纯函数测试。所有历史指标/算法结果不得填入本
契约的“实测”栏。A01 不提速、不调参、不联网。
