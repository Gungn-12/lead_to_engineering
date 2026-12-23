# A00 · batch7_07 定向返修 · 无秤离线装配的边界与证据（A00-B7-07-REPAIR-1）

| 项 | 值 |
|---|---|
| 记录 | **`A00-B7-07-REPAIR-1`**；依据 `reports/repair07/a00.md` 与 `reports/repair07/resumea00.md`；并行验收 `reports/codex_review/batch7_07/五角色并行验收.md` |
| 日期 | 2026-12-22 · Asia/Shanghai |
| 范围 | 沿用 `A00-B7-06-OFFLINE-1` 的显式独立离线入口；只按 **A02→A08→A09→A10→A11 部分链** 测量，没有完整反馈/无秤链/生产 dispatch/A18/A19/冻结 |
| 结论 | **4 项 A00 Spec 已最小修复**：跳时入口拒绝、A03 来源/业务 ID 绑定校验、统一配置校验、磁证据路由、A10/A11 可见时间 unknown 与来源；独立 `R/verify.py` 最终 13/13 true、exit 0（A00 5 项与 4 个 control 均 true）。仍只是部分离线链，未宣称整体通过。 |
| 证据 | `experiments/A00/batch7_07/`；本文 |
| 旧报告 | `docs/integration/batch7_06_a00_offline_assembly.md`（历史保留） |

## 1. 修前/修后反例（原任务 Spec 1–4）

本会话在已经读过审核捕获后修改代码；**没有本地修前 rerun**。修前源是审核方保存的
`reports/codex_review/batch7_07/extended.json`（`A00.gap/grid/session/mag/config` 全
false，审核 `verify.py` exit1），保留到 `before_verify_reviewer_capture.json`；
不在当前代码上伪造“修前结果”。修后重跑签名见 §4。

| Spec | 修前 reviewer 捕获 | 本轮修复 | 修后本地实测 |
|---|---|---|---|
| 1. 正跳被压平 / 短步长 | `A00.gap`: 声明 1002/1010/1020 后仍 29 events；`A00.grid`: `[0,10,110,111]` 被接受为 verified | `validate_offline_clock` **逐 step** 检查；短步长拒绝。真实入口在 A02 校验后、A08/A09 之前，对任何 `verified_positive_jump` 抛 `OfflineInputError("positive jump validated but segmented replay is not supported…")`；offline/chunks 共用 A02 因此同拒。没有分段回放，不跨缺口凑窗 | `after_edge.json`: `A00.gap` 为 `OfflineInputError` 该原因；`A00.grid` 为 `OfflineInputError("imu: irregular grid step 1.0 ms at index 3; short step rejected")`；连续 normal 仍 29/29，`control.undeclared` true（正常拒绝） |
| 2. 业务 ID/来源与配置绑定 | `A00.swap`: 把 SIM02 源换 SIM01 `session_id` 后仍有 29 个事件归错；`A00.config`: `pairing_mode=mixed,single_session_only=false` 仍产出 29 | 新增 `validate_manifest_entry(entry)`：从 `datasets.build_manifest()` 可信清单按 `session_id` 反查，逐项核对 `subject/exercise/emg_file/imu_file/flex_file/raw_emg/raw_imu/raw_flex/device_reencoded/replay`，核查三个源文件存在，再 A02 load；loaded 别名必须等于清单映射 `subject:exercise`，不靠格式猜。`build_offline_assembly(mapping)` 与文件加载共用 `_validate_offline_config`，拒绝 `single_session_only=false`、`pairing_mode=mixed` 及所有越界 true 开关 | `A00.swap` 在 A02 前 `OfflineInputError(A03 manifest binding mismatch: subject, emg_file, imu_file, flex_file, raw_emg, raw_imu, raw_flex, device_reencoded, replay…)`；`A00.config` `OfflineAssemblyError(single_session_only=true)`。测试用 BombLedger 断言换 ID 不会构造 A09 ledger；合法 normal 仍用 `SIM02:curl` 真实别名、A09 业务 ID `sess-0bde…` |
| 3. 磁场有效性 | `A00_zero_mag`: 三轴全零仍 29/29 `imu9_bp` | 新 `assess_magnetic_validity(imu_stream)`：须有带 `mx_uT/my_uT/mz_uT` 轴标签、9 列、有 stream_id、全有限且至少一个非零范数样本；记录 axis_names、stream id、行数、finite、nonzero 数、norm median/max、mag_sha256、reason。`mag_valid` 由证据决定，A10 不变/不重训；证据无效回退可用 `SP` 六轴路径（`imu6_sp`），不足则 A10 正常 unavailable | `after_edge.json`: `A00_zero_mag` classes=`{"imu6_sp": 29}`、不再 `imu9_bp`；normal `A00_normal` 仍 `{"imu9_bp": 29}`；单测 normal 证据 valid true，零场证据 `valid=false, reason=magnetic_axis_all_zero, nonzero_norm_samples=0` |
| 4. A10/A11 可见时间/来源 | 旧轨迹无逐事件分类，A10 只有 shape 路由、A11 继承 A09 时刻被当后续可见时间 | 分类逐项加 `rep_id,source_ids,visible_time={status:"unknown",available_at_ms:null,reason:…}`；相汇总项加 `source_ids` 与 same unknown；call_trace 的 A10/A11 改为 `input_event_time_range_ms`（明确只是输入）+ `output_visible_at_ms: null` + reason，绝不把 A09 event available 时间抄作 A10/A11 实测。A10/A11 上游纯函数没有独立 clock 字段，因此显式 unknown，未造时间 | `single_session_result.json`: classification.items 29 均 `visible_time.status=unknown`、source_ids `a08:causal_streaming:emg_imu`；phase.summary 同样 unknown 并带 source_ids；`call_trace[3].output_visible_at_ms=null`、`[4].output_visible_at_ms=null` |

**连续/旧校验接口保留**：`validate_offline_clock` 直接 API 仍接受显式允许的 100ms
正跳（`mode=verified_positive_jump`）作为纯校验函数；真实 `run_session` 则一律
阻断（本入口未实现分段）。连续、未声明正跳、负步长/rollback/overlap 的原有测试
与 reviewer 的 `control.normal` / `control.undeclared` 均通过。没有声称支持正跳。

## 2. 修改文件与摘要（本轮 A00 自有范围）

| 文件 | SHA-256（最终） |
|---|---|
| `smartmuscle/pipeline/offline_assembly.py` | `5d3fe6d6bbe04f8ba7783d9cbbff3a728770bcc5bd233ca8a23bfaadf5b643c4` |
| `smartmuscle/pipeline/__init__.py` | `e30c2a75210e3c36c39a32a375b6114dacdead82767fb253daadcd07e2adaa15` |
| `tests/pipeline/test_offline_assembly.py` | `c6e50619e3872f5933ea25637f01f34fa90b66277ba099efe3513ee8f3d0d26c` |

新增测试 6→10。修改只在 A00 授权路径；未改 A10 模型/代码、A11 源码、A17 源码、
原数据、旧实验/基线/契约；旧 `candidate.ready=false`、默认 `build_pipeline().diagnostics().state=="empty"` 及所有
生产开关保留（测试断言）。`batch8_baseline_digest.v1.json` 仍
`1f96240e…168e`。证据/脚本全部写在本轮 D。

## 3. 复跑、逐事件与浮点/ID 首差

### 3.1 三次回放（本轮新代码）

| 运行 | 实测 | 产物 |
|---|---|---|
| SIM02 单场 offline | 29 candidates→29 events/29 event_units；29 条 分类 item 全 `curl`、`path=imu9_bp`、`status=available`；phase 29 pending (`vision_unavailable`)；prompt_snapshot=[] | `single_session_result.json`；input sha `9c853364…3a55`，event snapshot `72107de8…ff5e`（与上轮同源事件一致；新增 trace 字段使 classification/phase digest 有意变更） |
| 同场 chunks 3600×100ms | 29 candidates→29 events；numeric/time 对比与 offline 同（见下）；无跨 gap | `chunks_session_result.json` |
| 百场 offline | 100/100；3165 candidates→3165 events，3165 分类 item；labels `curl659/bench649/lateral_raise630/fly621/shoulder_press606`；paths **全部 imu9_bp 3165**，status 全 available；phase 2506 available/659 pending；prompt 0 | `hundred_sessions_summary.json`、`hundred_sessions_events_snapshot.json`、`hundred_sessions_classifications.json`、`hundred_sessions_prompts.json` |

**首个分歧（raw）**：`candidates.sha256` 首先不同；第一处字段
`events.snapshot[ordinal=1].id`: offline `rep-a08-causal-emg_imu-0000` vs chunks
`rep-a08:emg_imu:sess-0bde220270e5f598:c1`。29 个 event id 与 29 个 phase rep_id、
29 个 classification rep_id 都来自 A08 candidate_id 命名空间；**不静默改 ID**。
按 ordinal 归一身份后 events/phase/classification items **逐字段相同**；标签/
状态/路径精确相同，**offline-vs-chunks confidence 最大绝对差 0.0**（同一次运行）。
`chunk_comparison.json` 记录 raw flags、normalized flags 及 `max_abs_confidence_delta`。
`first_semantic_divergence=null` 仅指本次固定输入；不稳定为所有输入承诺 bitwise identity。

### 3.2 独立 reviewer 的 38 场差异与 probe（不承诺未证实的同一性）

`R/compare.json` 对 R 的交付副本与上一轮 A00 的 100 场摘要：
`n_changed=38`，`aggregate_equal=true`，`apart_from_classification_digest=true`；
分类数量、分相、事件和其他汇总相等，差异只在 `classification_sha256`。四个
`probe*.json` 对 24/27/30 号各做 4 个进程：labels/status 全等，只有 confidence
在小数末位抖动；`distinct_hashes`=4/2/4，最大极差 **2.220446049250313e-16**
（24、27 为 1.11e-16，30 为 2.22e-16）。旧交付没有存全 38 场 per-event 原值，
所以**不承诺这 38 场全部逐字节同一或已完全解释**；本结论来自 reviewer 的样本。
本轮已保存新的逐事件 classification 原值（3165 条），并核对新 100 场的逐场
label 计数与 reviewer 交付相等；**新 schema 增加 visible_time/source_ids，新
classification_sha 与旧 38 场的旧 digest 不可直接比较**（这 100 条都自然改变），
不拿新 hash 掩盖旧 38 场差异。见 `review38_probe_audit.json`。

**零提示原因**：A14 无权威目标/负重/as-of reference，A16 无权威 conditions/goal/
证据；A14/A16 等保持 blocked，没有调用反馈或写参考，所以 `prompt_snapshot=[]`
表示没跑完整反馈（不是“发过 0 条提示成功”）。

## 4. 验证命令与结果

从 E，`PYTHONDONTWRITEBYTECODE=1`，Python `/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider`：

- `tests/pipeline/test_offline_assembly.py`：**10 passed**（3.92 s）；
  `test_results_offline_assembly.xml`、`pytest_offline_assembly.log`。
- `tests/pipeline`：**73 passed / 1 failed**（4.54 s）；唯一 fail 是历史
  `test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine`。
  忽略该文件：**70 passed**（4.12 s）；`pytest_pipeline.log`、
  `pytest_pipeline_excluding_stale.log`。
- `reports/codex_review/batch7_07/verify.py` **修后**：exit **0**，13/13 true
  （A00.gap/grid/session/mag/config 全 true；`control.normal`, `control.undeclared`,
  `control.clock`, `control.interrupted` 全 true；`clock_equal=45/45`，
  `failed=[]`, `errors=[]`, `candidate_differences=[]`）。保存
  `after_verify_final.json`、`after_verify_final.exit`、`after_edge.json`。
  审核方修前 capture 在 `before_verify_reviewer_capture.json`：A00 5 项 false；
  `before_after_verify_summary.json` 明示其来源和“本会话未本地重跑修前”的限制。
- `old_anchor_bypass_comparison.json`：旧 `test_batch7_prepare` expected A16
  B6-R2 `8c98…` vs 当前 A16-B7FIX-R5 `00f5…`，仅 `round2_versions` 与
  `source_round2_evidence_sha256` 差，其他 anchor 全等；**旧期望未改**。历史失败
  不是本轮新增失败。未跑共享全库（按边界留 Codex 隔离副本复核）。
- `R/verify.py` 修后 13/13 还表明同树 A11/A17 也在其并行修复后通过；本报告只
  对 A00 子项负责，不宣布其他角色/整体验收。

## 5. 新入口实际覆盖 / 未覆盖

**覆盖**：单会话单边独立离线入口；连续时钟/未声明拒绝/回拨或重叠（校验）；
一次 `run_session` 内重复候选只 duplicate（`validate_detector_candidates` 单测）；
同一 session 两次 `run_session` 的 event/classification/phase items 完全一致
（每次新 ledger，确定性重算）；A09 独占计数；逐事件 class、phase、trace 与来源；
无提示；100 场无异常。原有 pipeline
`test_revision_replay.py`（merge/split 幂等、同 key 不重复 prompt）、
`test_dispatch.py`（reset/session/clock rollback 隔离）、`test_reference_snapshot.py`
仍通过；**这些是既有通用调度器测试，不能证明新离线入口跨 ledger 修订/重置/
已发提示保留。**

**未覆盖（仍阻断）**：新入口每个 `run_session` 新建 ledger，**没有**带入旧
revision / split recompute / reset API；没有 mid-stream clock rollback 后恢复；
没有已发提示保留（prompt 始终空）；A15 配对/顺序、GAP-02 调用方版本化只读
上下文、A14/A16 反馈修订/撤销、A04/A05/A06/A13/A17/A19 都未接入。解锁需：
A15 第二侧与 clock/校准版本化顺序、GAP-02 上下文 wrapper（缺失即 blocked）；
A16 权威 conditions/goal/as-of reference 和独立证据才可发提示且有留存；不能
把缺前置伪造入链。没有声称完整无秤链通过/整体验收/生产 dispatch/takeover/
A19/freeze。

## 6. A11 源码快照（开工基线 vs 交付）

开工时已知审核基线 `reports/codex_review/batch7_07/reviewed.sha256`：phase tree
`c622568b…4b64`。本轮进行中（约 09:23）A11 并行把
`smartmuscle/phase/resolver.py`（`76c39986…`→`eca8ad6e…`）、
`types.py`（`b9570728…`→`7fa13b32…`）改动并新增 `nextrep.py`
（`1fd40fed…`），当前版本仍 **A11-B7-R1**，交付 phase tree
`34c88c34…4fd6`。**发现变化后已重跑** single/chunks/100、A00 tests 与最终
`verify.py`；详见 `a11_source_snapshot_compare.json`。未改 A11 源码。

## 7. 待 A18/下一轮核对

- 版本化固定此次 A00 变更（`A00-B7-07-REPAIR-1`）；保留 reviewer 修前 capture，
  不要把它覆盖为当前。
- A08/A09 的 offline/chunks candidate_id 命名空间仍不同，需约定 stable identity；
  A16 旧 anchor 保留；A11 源已变，任何更晚源需重跑。
- 未做的外部/反馈/配对能力按 §5 明确为先决条件；不承诺 38 场旧浮点完全同一。
