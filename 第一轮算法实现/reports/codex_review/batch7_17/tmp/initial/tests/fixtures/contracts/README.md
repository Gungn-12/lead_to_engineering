# A01 契约样例说明（合成，非真实传感器数据）

所有文件都是 JSON；`valid/*.json` 是记录数组，`invalid/*.json` 是**故意不合法**的
单条记录/片段。真实测量、训练标签、模型权重均未使用。时间/来源/数值均为构造值。

## 合法样例（`valid/`）

`00_base_bundle.json` 是上下文底包，包含一个合成场次 `sess-demo`、动作/组、两台
EMG/IMU 及相机/秤设备、绑定、时钟（含 30 s 回退边界的新 `clock-emg-2`）、校准、
三个流、信号切片/缺口、覆盖/水位、两条重复/阶段/间歇、候选/证据/指标、质量标记、
参考快照、反馈、修订事件、预测/模型清单。后续场景引用其中 ID，必须**先加载 00**
再附加对应片段做集合校验。`valid/all_valid.json` 是六个 bundle 的顺序拼接（58 条）。

| 文件 | 用途 / 验收对应 |
|---|---|
| `00_base_bundle.json` | 完整业务+采集轨；`metric-mdf-rep1` 提供 `value:null` + reason，`clock-emg-1` 提供 2^53+1 的 `device_time_origin_us` 字符串，`metric-zero-rep1` 证明真实 0 可保存 |
| `01_split_long_into_two.json` | 验收 3：一个长父段 `rep-long-1` 被 `rep-split-a,b` 替代；父 `superseded/countable=false`，子 `confirmed/countable=true`，`supersedes/replaced_by` 对称；旧父不计 |
| `02_bilateral_one_two_members.json` | 验收 3：`bil-group-1` 的 `group_event_id=bg-1` 包住一左一右两个成员（保留各自边界），`counts_as_single_event=true`；`ev-bilateral-receipt-1` 是双侧关系回执最小样例 |
| `03_visual_occlusion.json` | 验收 3：视觉遮挡证据 `ev-visual-occluded-1` 为 `visual_candidate/unavailable/visual_occluded`，不伪造候选/计数；可选 payload 可缺席 |
| `04_independent_measurement.json` | 验收 3：无重复的独立体重测量 `meas-weight-1` 及其 `metric-weight-1`（scope 只有 measurement_id，无 rep_id）；另有无秤占位测量/支撑窗/指标（`unavailable+reason`，没有秤算法） |
| `05_frozen_evidence_minima.json` | 第四批前冻结：`pose_review`（姿态复判）与 `whole_session_emg_features`（带 full FeatureSpec，scope=whole_session 的 MDF 最小样例）；另含 `rom_assessment`（幅度偏短分类）与 rep-1 计数状态互不改写的示意 |

场景的计数口径可区分：`repetition` 行数 7；有效可计数叶 6；对双侧组做事件级去重后
5（2 个成员→1 个事件单位），独立 `measurement` 2 条均不改变重复数。此“事件级单位”
只是 A01 的验收示意计算，最终计数归 A09。

## 不合法样例（`invalid/`）

`invalid/index.json` 列出每个 case 的 `file`, `mode`, `expected_code`, `description`。
`mode=single` 用 `validate_record` 单条验证；`mode=append_base` 先把 `valid/00_base_bundle.json`
和该片段（数组或单对象）拼接，再用 `validate_records`。所有负例**不得**被修好来
通过；首个错误写入 `experiments/A01/failure_traces.json`。

| 文件 | 期望主错误码 | 说明 |
|---|---|---|
| `negative_duration.json` | `INVALID_INTERVAL` | 半开区间 `start_ms > end_ms` |
| `quality_out_of_range.json` | `SCHEMA_MAXIMUM` | quality=1.2 越界 |
| `nonfinite_number.json` | `NON_FINITE_NUMBER` | **故意**含非标准 JSON `NaN`；Python 宽松解析能读，`from_json` 严格拒绝；`validate_record` 在收到 NaN float 时也拒绝。不是合法 JSON |
| `illegal_unit.json` | `SCHEMA_ENUM` | 单位不在 v1 `Unit` 枚举 |
| `missing_reason.json` | `MISSING_REASON` | 缺测 null + unavailable 但无 reason |
| `reference_cycle.json` | `LINEAGE_CYCLE` | 两候选对称 supersede/replaced_by 成环（追加到底包） |
| `cross_clock_stitch.json` | `CROSS_CLOCK_STITCH` | 用旧 stream 配新 clock segment 的 slice；不能跨时钟段拼接 |
| `missing_reference.json` | `REFERENCE_NOT_FOUND` | metric 的 rep_id 不在集合 |
| `watermark_not_min.json` | `WATERMARK_VALUE_MISMATCH` | watermark 不是覆盖右界最小值 |
| `coverage_wrong_right.json` | `COVERAGE_RIGHT_MISMATCH` | 249 个 500 Hz 样本却写 500 ms 覆盖右界（应为 498 ms） |
| `binding_overlap.json` | `BINDING_INTERVAL_OVERLAP` | 同一设备的新 binding 与旧段重叠 |

## 运行信封样例

`valid_envelopes.json` 是 2 条**独立于记录数组**的 A00 运行时信封（T1/T4），用
`validate_runtime_envelope`/`envelope_from_json` 验证，不放进 `all_valid.json`。

## 复现样例生成

```bash
cd /Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现
python3 -B experiments/A01/build_fixtures.py
```

生成脚本只写 `tests/fixtures/contracts/`，不读写真实数据。不要直接改生成的 JSON
而忘记改生成脚本；测试对 `all_valid` 与各 bundle 对拍。
