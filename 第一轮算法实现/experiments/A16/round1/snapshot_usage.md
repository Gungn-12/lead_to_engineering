# A16 第 6 批第 1 轮 · get_reference 只读快照使用说明（给 A14）

本目录所有输入均为**确定性合成样例**（固定向量），不是实测受试者数据。
全部样例由 `build_samples.py` 生成，并由 `sample_check.json` 对 A01
`reference_snapshot` 记录逐条做过 `validate_record` 校验。

## 1. 先看哪些文件

| 文件 | 内容 | 给 A14 的用途 |
|---|---|---|
| `condition_keys.v1.json` | 条件键、三个 profile（standard / tempo / support）、示例 conditions 与 context_key | 组装 `context.conditions`；缺任一必检键会暂停比较 |
| `reference_available.snapshot.json` | 4 个有效历史 rep 的冻结快照（含速度、肘角 ROM、EMG 三项），当前 rep 不在其中 | A14 主用样例：读 `values` / `metrics[metric_key]` / `contributing_event_versions` |
| `reference_insufficient.snapshot.json` | 只有 2 个有效 rep：速度参考 pending，ROM 无观测 unavailable | 演示参考不足时 value=null、原因与计数，不能补零 |
| `revision_invalidation.{before,after}.snapshot.json` | 同一 snapshot family 的 revision 1 与 revision 2 | 演示后到修订失效后，later snapshot 的贡献者变化，旧对象不回写 |
| `revision_invalidation.log.json` | 失效前后的 sequence、排除原因、旧快照 SHA256 对照 | 检查“修订失效但不改写旧快照”的离散证据 |
| `condition_gate.snapshots.json` | 条件缺键 / 条件不等两份快照 | 演示 comparable=false 时 value=null、visible_history 并排可看 |
| `sample_check.json` | 全部样例的 schema 校验 + 期望值摘要 | 复核样例可读性 |
| `minimal_example.py` / `.txt` | 纯 `get_reference` 最小调用与输出 | 从 E 直接运行 |

## 2. 最小读取方式（A14 当前动作之前的历史）

```python
from smartmuscle.coaching import get_reference

# context 由调用方按当前动作组装：subject/conditions/metric_queries/set_id/day_id
snap = get_reference(context, as_of_ms)          # 无状态：revision 恒为 1
ref = snap.metric("concentric_mean_velocity_mps")
if ref is not None and ref.status == "available" and snap.comparability["comparable"]:
    baseline = ref.value                           # m/s；前三次有效同阶段重复值的中位数
    basis = [c["event_version"] for c in ref.contributions]
else:
    baseline = None                                # pending/unavailable：不补参考、不算趋势
```

带状态（推荐 A00 集成路径）：

```python
from smartmuscle.coaching import CoachingLedger

ledger = CoachingLedger("session-id")             # 显式状态所有者，无模块级默认实例
# 每个确认有效的重复在“本次计算之后”才 update_reference；详见 docs/modules/A16.md
for rep in confirmed_history_reps:
    ledger.update_reference(rep)                  # 受 message_id / revision / watermark 门控

snap = ledger.get_reference(context, as_of_ms)    # 同一 as_of 重复调用返回同一个冻结对象
# A14 必须把 snap.snapshot_id / snap.revision / snap.as_of_ms 与本次计算结果一起引用。
# 不允许拿 snap 当“可变的当前参考”或事后再读取最新值。
```

`as_of_ms` 是会话毫秒（不是设备 μs、不是到达时间），可见性条件为
`available_at_ms <= as_of_ms`。`available_at_ms` 表示证据第一次可供因果消费者
使用的时间。要让 A14 只看“当前动作以前的历史”：把 `as_of_ms` 取在本次动作
证据的 `available_at_ms` 之前，并把当前 `rep_id` 放进 `context.exclude_rep_ids`
（或 `context.current_rep_id`）作双保险。示例里 `rep-current` 的
`available_at_ms=30500`，快照 `as_of_ms=30000`；同时 `exclude_rep_ids=["rep-current"]`。
快照没有包含 `rep-current`（可查 `visible_history` 和 `contributions`）。

## 3. 读到什么字段

`ReferenceSnapshot` 是冻结的 dataclass，所有嵌套 mapping/list 都是只读容器；
需要普通 dict 时用 `snap.to_dict()`（复制）或 `snap.to_a00_context()`（A00 上下文）。

| 字段 | 单位/含义 |
|---|---|
| `snapshot_id` | 稳定 family id，`a16ref-...`；同一 subject/context/query 的修订共用 |
| `revision` | 整数，>=1；新增 as_of 或内容变化产生新 revision，旧对象永不变 |
| `as_of_ms` | 会话毫秒；可见性上界（含） |
| `subject_id` / `context_key` / `conditions` / `condition_profile` | 可比性身份 |
| `comparability` | `comparable`、`status`（comparable / condition_missing / condition_mismatch / no_reference_history）、逐键 `checks`、`missing_keys`、`mismatched_keys`、`cross_day`、`current_day_id`、`reference_day_ids`、`visible_history_count` |
| `values` | metric_key → number 或 null（只有 `available` 才有数值；null 是缺失，不是 0） |
| `statuses` | metric_key → available / pending / unavailable |
| `reasons` | metric_key → 原因码或 null |
| `units` | metric_key → 契约单位枚举（例如 m/s、deg、uV） |
| `measurement_definitions` | metric_key → 测量定义版本，例如 `encoder_mean_velocity.v1` |
| `contributing_event_versions` | metric_key → 实际进入中位数的前三个 `event_version` 列表（按事件时间顺序） |
| `metrics[metric_key]` | 完整依据：`phase`、`value`、`quality`（贡献最小质量，保守）、`n_required`、`n_valid`、`aggregation="median"`、`measurement_definition`、`version`（含 `median3` 与 `A16-B6-R1`）、`contributions[]`（含 observation_id、rep_id、set_id、event_version、value、quality、event/available 时间、revision、day_id）、`eligible_observation_ids`、`excluded[]`、`superseded[]` |
| `visible_history` | 该 as_of 可见的每个 lineage 最新一条（不管是否 eligible）的条件/值/质量/排除前状态，条件不明时并排看它 |
| `record` | A01 `reference_snapshot` 记录（contract 1.0.0），可用于 `validate_record`；`to_record()` 返回普通 dict 副本 |
| `entries` | 同一记录的简表（契约字段）；reason 只在非 available 时出现 |

> `metrics` / `values` 中的 `value` 是**前三次有效同阶段**重复值的**中位数**，
> 不是均值，不是“最近三次”；`n_valid` 是 eligible 总数，贡献只取按事件时间排序的前 3 个。
> 第 4 个及以后仍留在 `eligible_observation_ids` 里，但不进入中位数。

## 4. 条件可比性（决定能不能拿这个参考作趋势）

`standard` profile 的 7 个必检键（顺序固定）：
`action_variant, load_kg, camera_position, side, wear_orientation, strap_tightness, calibration_version`。
`tempo` profile 额外要求 `target_tempo, rom_band, measurement_method`（A14 用）。
`support` profile 使用平台标定、足位朝向、支撑条件、支撑任务、动作变式、持重侧、
负重、时间窗、滤波版本 9 键，仅作可选支撑参考；它的缺失不影响 EMG/ROM 参考。

- `comparability.comparable` 只有 **所有必检键存在且相等** 才为 true。
- 任一键缺失 → `status=condition_missing`；不等 → `condition_mismatch`；这些情况下
  所有 entry 为 `status="unavailable", value=null, reason="condition_key_missing"
  或 "condition_mismatch"`，但 `visible_history` 仍并排给出可读历史，**不得**
  据此下降趋势推断。
- `cross_day` 为 true 表示参考日与当前 `day_id` 不同（7 项逐项检查通过才可比）；
  同一天为 false；没有 day 信息为 null。
- 参考 pool 里若有条件不一致的观测，它们留在 `metrics[...].excluded` 里
  （reason `condition_mismatch`），不会掺进中位数。

## 5. 参考不足、EMG 污染与修订失效

- **参考不足**：visible 且 eligible 的重复数 < 3 → `status="pending"`、
  `value=null`、`quality=0.0`、`reason="insufficient_valid_repetitions"`；
  `n_valid` 给出实际数。完全没有可见观测 → `unavailable` +
  `no_observations_visible`。不能把 null 当 0，也不能补参考。
- **EMG 污染**：`domain` 含 `emg` 的观测若 `emg_clean is False` → 排除，
  reason `emg_contaminated`；`emg_clean` 缺失 → `emg_cleanliness_unknown`（不默认洁净）。
  同一 rep 的速度/ROM 观测是独立 lineage，不受 EMG 污染标记影响（样例分别用
  `make_emg_observation` 与速度观测演示）。
- **修订失效**：lineage 是 `(rep_id, metric_key, phase)`。可见修订里取 `revision`
  最大者；后到修订若把该观测标为 `emg_clean=False` / `valid=False` /
  `status unavailable`，从它 `available_at_ms` 起进入可见范围后，旧值不再进入参考，
  并在 `metrics[...].superseded` 里留记录。`revision_invalidation` 样例：
  rev1（as_of=4500）median=120.0、n_valid=4；rev2 在 `available_at_ms=5000`
  标 rep-2 污染，as_of=6000 的 rev2 快照 median=140.0、n_valid=3、贡献者
  `rep-1@1, rep-3@1, rep-4@1`、excluded=`emg_contaminated`。旧 snapshot 对象
  的 `to_dict()` 与 SHA256 不变，以 as_of=4500 重查仍返回同一对象。
  **A14 在输出里应写 `reference_snapshot_id` + `reference_revision` + `as_of_ms`；
  新版本到来要重新取该动作当次的快照，不得把旧数值贴上新 revision。**

## 6. A00 运行时上下文的取用

```python
frozen_view = snap.to_a00_context()        # 普通 JSON-like dict，可交给 A00 freeze_snapshot
# A00 把它放进 context.reference_snapshot；A14 从 handler 的 context 拿到冻结副本
values = frozen_view["values"]             # metric_key -> value|null
status = frozen_view["statuses"][metric_key]
revision = frozen_view["reference_revision"]
as_of = frozen_view["as_of_ms"]
if status == "available" and frozen_view["comparability"]["comparable"]:
    reference_value = values[metric_key]
```

已对 `to_a00_context()` 的键做过约定：`reference_snapshot_id`、`reference_revision`、
`snapshot_version`、`algorithm_version`、`as_of_ms`、`subject_id`、`context_key`、
`condition_profile`、`conditions`、`comparability`、`values`、`statuses`、`units`、
`reasons`、`measurement_definitions`、`contributing_event_versions`、`metrics`、
`entries`、`record`。A00 目前只有冻结复制边界（`pipeline.freeze_snapshot`），
还没有把 A16 注册进 runtime ModuleBinding；本目录给出可直接转交的 mapping 约定。

## 7. 复现

从 E（工程根）执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A16/round1/build_samples.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A16/round1/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/
```

样例里的数值只用于演示：速度 [0.50,0.48,0.52,0.60] → 前三次中位数 0.50 m/s；
ROM [96,100,98,104] → 98 deg；EMG [110,105,108,130] → 108 uV；均不是实测。
