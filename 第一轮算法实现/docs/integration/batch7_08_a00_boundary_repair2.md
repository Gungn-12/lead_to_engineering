# A00 · batch7_08 并行补修 · 离线入口来源、局部磁场与物理时间（A00-B7-08-REPAIR-1）

| 项 | 值 |
|---|---|
| 记录 | **`A00-B7-08-REPAIR-1`**；依据 `reports/repair08/a00.md`、`reports/codex_review/batch7_08/三角色返修验收.md`；上一轮 `A00-B7-07-REPAIR-1` 保留 |
| 日期 | 2026-12-22 · Asia/Shanghai |
| 范围 | 沿用显式独立离线入口；**A02→A08→A09→A10→A11 部分链**。未做整体验收、D2、冻结、生产 dispatch/takeover、A18、A19、反馈 |
| 结论 | **3 项 A00 Spec 已最小修复**：实际解析来源绑定+可信源加载、按 A10 实际动作窗逐动作磁场证据、跨通道共同起点/覆盖对齐。修后 copied `R/verify.py` **16/16 true, exit0**（A00 6/6 true、control.normal true）；上一轮 `batch7_07/verify.py` 仍 exit0。仍是部分离线链。 |
| 证据 | `experiments/A00/batch7_08/`（详见 §6）；旧报告 `docs/integration/batch7_07_a00_boundary_repair.md` 保留 |

## 1. 修前与修后（同一份 reviewer 脚本的副本）

**先拷贝再运行**：`reports/codex_review/batch7_08/{verify.py,boundaries.py,seq.mjs}` 原样拷贝到
`experiments/A00/batch7_08/live_review_script/`，从 E 运行该副本，`TMPDIR=experiments/A00/batch7_08/tmp`，
样本均在 D 内。修改 A00 源码前运行并保存 `verify_before.json`（exit1）；修后
`verify_after.json`（exit0）。`R/verify.py --saved` 只读旧结果，另存
`verify_saved_pre.json`，`failed` 与 reviewer `extended.json` 一致（exit1）。旧
`reports/codex_review/batch7_07/verify.py` 修后另行运行：`verify7_after.json` exit0。

| 修前 live（exit1） | 修后 live（exit0） |
|---|---|
| `control.normal` true；A00 六项中 source.offline/mag.offline/origin.offline/source.chunks/mag.chunks 五 false（原 `origin.chunks` 只是旧脚本偶然达到“首事件不早于 40s”，不能证明对齐） | **A00 六项全部 true**，`control.normal` true；`failed=[]`；`matrix` control/emg/imu/wrap_emg/wrap_common 的 different 全 0；A11/A17 也在并行修复后通过（只要求其各自负责）。 |
| reviewer `boundaries.json`: rebound 两路 SIM02 都变成 35 events、input sha 与 SIM01 相同；local-zero 两路 29/29 `imu9_bp`；shift offline 29（首事件 36000ms）vs chunks 12（首事件 53200ms） | `boundaries_after.json`: rebound 两路均被拒；local-zero 两路均 29 events，`imu6_sp:2 / imu9_bp:27`（首个 36000–38800 动作 SP）；shift 两路均被拒，均早于 A08/A09。 |

**修前无本地自跑谎称**：修前直接取 reviewer 已完成捕获 `extended.json`/`boundaries.json`，同时本轮在改源码前**实际运行了 copied live verify**（`verify_before.json` exit1）。未从历史树重建旧源码；只把真实修前输出保留。

### 1.1 Spec 1 · 来源绑定

修复：`validate_manifest_entry` 在 A02 `load_session` 前先按 `session_id` 找
`datasets.build_manifest()` 唯一 canonical 条目，核对 subject/exercise 与 11 个清单
字段，并**比较真正解析后的所有来源路径**（raw_emg/raw_imu/raw_flex、device_reencoded、
replay、sessions_dir、data_root 的 `resolve()` 结果）；源文件必须存在。
`run_session` 的 A02 **改为只用 canonical manifest 条目的 `session_source()` 加载**，
不采用调用方对象；loaded alias 还必须等于 canonical `subject:exercise`。因此更换
`sessions_dir` 到同名 SIM01 副本、同名副本文件、指向其他 session 的符号链接都在
A02 前抛 `OfflineInputError`，错误含 `A03 manifest binding mismatch:
resolved_source_paths(...)`。合法指向同一 canonical 的 symlink alias 仍可运行（加载
仍走 canonical），默认正常身份/合法 A02 alias 保持。

`guard_side_effect_audit.json` 对 named-copy / other-symlink 各 offline+chunks 4 组负例
在检测器和 RepetitionLedger 处埋 AssertionError：全部先抛 `OfflineInputError`，记录
`a08_or_a09_called=false`。测试还用 BombLedger 对换 ID、目录替换、symlink 证明未建账。
不是只比较相对文件名/来源别名；`R` 的 rebound 原例两次都被拒（`boundaries_after.json`）。

### 1.2 Spec 2 · 按动作窗口磁场证据（不改 A10）

旧 `assess_magnetic_validity` 只看整场是否有非零样本且分类循环复用整场结果；局部
[35000,40000) 三轴清零时首个 [36000,38800) 仍走 `imu9_bp`。修复：

- `assess_magnetic_validity(imu_stream, start_ms=…, end_ms=…)` 按 **A10 实际 IMU slice**
  `ceil(start_ms/10):ceil(end_ms/10)`（end exclusive）取窗口；同时用
  `t_session_ms` 做真实 `start<=t<end` 过滤器，要求两者 row 集合一致，保存
  `window.a10_row_range`、first/last sample ms、`time_grid_matches`。
- 该窗口三轴必须有限、标签 `mx_uT/my_uT/mz_uT`、有 stream id；**窗口内每一个样本**
  三轴非零（`nonzero_norm_samples == sample_rows`）才 valid。partial 零样本有
  `magnetic_axis_zero_samples`；全零有 `magnetic_axis_all_zero`；缺标签/流 ID/非有限
  分别给出原因。记录 `sample_rows`、zero/nonzero 数、norm median/max、`mag_sha256`、
  window provenance。**不把整场是否有非零用于该动作路由**。
- A10 路由参数逐动作由该证据决定，classify_for_a11 调用逻辑和 A10 源码/模型不变。
  每项 classification item 带 `magnetic_evidence`，顶层汇总为
  `mode=per_action_actual_window`, `valid`, `invalid_rep_ids`, `actions`。

修后 `boundaries_after.json`：两路都 29 events，`paths={"imu6_sp":2,"imu9_bp":27}`，
首个 36000–38800 为 `imu6_sp`（全零），第二个 39000–41500 因窗口前 100ms 与失效区间
重叠为 `imu6_sp`；其余 27 个有效窗口仍 `imu9_bp`（不是整场降级）。正常 SIM02 仍
29/29 `imu9_bp`；整场全零测试 29/29 `imu6_sp`；window 边界 `[39800,41600)` 为
`magnetic_axis_zero_samples`、`[40000,41600)` 为 valid；缺 axis 标签 reason 正确。

### 1.3 Spec 3 · 物理时间对齐（不支持时统一拒绝）

新 `validate_channel_alignment(loaded)` 在时钟连续校验后、A08/A09 前核对每个通道
实际 `t_session_ms` 的零起点、首/末样本、采样 nominal dt、coverage_right
(= last+dt)、`available_at_ms`、`coverage.sample_count`/`first_sample_index`；要求
所有通道同为零起点、同一 coverage right、capability `sample_count` 与真实长度相等、
覆盖范围与可见时间一致。结果写入 `input.alignment` 和 A02 输出；本入口**不支持**
单通道偏移后再对齐，未做数字重零/压平。

修前 shift（仅 IMU t +40000）：offline 29 events（首事件 36000ms），chunks 12
（首 53200ms）；修后两路都 **`OfflineInputError("channel alignment unsupported:
imu: channel origin 40000.0 ms is not the common zero origin; imu: coverage_right
360000.0 != derived actual end 400000.0; ...; refusing before A08/A09 (no numeric-only
re-zeroing)")`**。`guard_side_effect_audit.json` 证明 detector/ledger 未调用。
连续同起点正常 SIM02 的 alignment valid=true, common_origin=0.0,
common_coverage_right=360000.0。保留跳时拒绝、短步长/回拨/重叠校验、mixed config
和越界开关拒绝、control.normal true。

## 2. 修改文件与摘要（本轮最终）

| 文件 | SHA-256 |
|---|---|
| `smartmuscle/pipeline/offline_assembly.py` | `85415325b78f685784b856315a4fd7e369c60cd15422757a05af23c008c22e02` |
| `smartmuscle/pipeline/__init__.py` | `76048222d774514658b43af1076c61d8e48ffef3a048655c7e7ca73523814d2c` |
| `tests/pipeline/test_offline_assembly.py` | `27c0a54e39338d5ec74768e7b7d02a3ce5be1d8ade81ab49e0fa33a5ec342dc2` |

测试 10→14。只改 A00 授权路径；未改 A10/A11/A17 源码、模型、原数据、默认启动、
旧候选、历史基线/快照/生产配置。旧 `batch8_baseline_digest.v1.json` 仍
`1f96240e…168e`。旧 candidate ready=false/dispatch=false、默认 empty bootstrap
由测试继续断言。

## 3. 验证命令/结果

从 E，`PYTHONDONTWRITEBYTECODE=1 TMPDIR=.../experiments/A00/batch7_08/tmp`，
`/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider`：

- `tests/pipeline/test_offline_assembly.py`：**14 passed**（17.80 s）；
  `test_results_offline_assembly.xml`、`pytest_offline_assembly.log`。
- `tests/pipeline`：**77 passed / 1 failed**（18.71 s）；唯一失败仍历史
  `test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine`
  （旧 A16 anchor；不改旧期望）。忽略该文件 **74 passed**（18.37 s）。
- copied `batch7_08` `verify.py` 修后：**exit 0, 16/16 true**，
  `verify_after.json/.exit`；修前 `verify_before.json` exit1；`--saved` 参考
  `verify_saved_pre.json` exit1；`batch7_07/verify.py` 修后 `verify7_after.json` exit0。
- 未跑共享全库/全链/D2/freeze/A18/A19；全库交 Codex 隔离复验。

## 4. 三次离线回放与与上一轮比较

- SIM02 offline：29 candidates→29 events；29 全 `curl`/`imu9_bp`/available；
  phase 29 pending `vision_unavailable`；prompt 0；alignment 0/360000 有效。
- chunks：同场 3600×100ms，29 candidates→29 events；与 offline 按 ordinal 归一后
  event/phase/classification items 逐字段相同；标签/状态/路径精等，
  **offline-vs-chunks confidence max diff 0.0**。raw 首差仍是
  `candidates.sha256`，第一字段 `events.snapshot[1].id`:
  `rep-a08-causal-emg_imu-0000` vs `rep-a08:emg_imu:sess-…:c1`；29 个 event id/
  classification rep_id/phase rep_id 均不同（`chunk_comparison.json.id_difference_counts`），
  不静默改 ID，first_semantic_divergence=null（仅固定本次输入归一后）。
- 百场：100/100，3165 candidates→3165 events；3165 classification items 全 ready/
  available、全部 path `imu9_bp`（normal magnetic all windows valid）、alignment 全
  valid；labels curl659/bench649/lateral_raise630/fly621/shoulder_press606；phase
  2506 available/659 pending；prompt0。`run_summary.json`、`hundred_sessions_summary.json`、
  `hundred_sessions_events_snapshot.json`、`hundred_sessions_classifications.json`。
  单场/chunks 完整结果保留 events snapshot、prompt_snapshot、逐事件 classification
  items（含逐动作 magnetic_evidence）、`input.clock`/`input.alignment` 与五步
  `call_trace`；百场逐事件分类原值另存 3165 条，没有只留摘要。
- **对照上一轮原值**（`previous_round_comparison.json`，对上一轮 `batch7_07` 的 3165
  分类原始 item）：labels/status/path/rep_id/source_ids/visible_time 差计数 **全 0**；
  events snapshots、prompts 完全同；input sha、phase sha 全 100 同。confidence
  有 **92 个事件（39 场）** 末位差，最大绝对差 **2.220446049250313e-16**，第一处是
  `sess-05d12dc97cd62cdb` ordinal4（0.9498781869176418→0.9498781869176416）。唯一新增
  item 字段 `magnetic_evidence`；因为新增证据字段，classification_sha 与上一轮
  100/100 不同，**不能用新 hash 声称旧 38 场浮点同**，不承诺未证实同一性。
- 独立 `R/compare.json` 记录其 38 场摘要差、95 条 confidence 差 max 3.33e-16，标签/
  状态/路径相同；本轮未重写 reviewer 证据。旧数据缺全 38 场 per-event 原值，继续
  不宣称全解释。零提示原因仍是 A14/A16 未接/缺权威证据（A14/A16 blocked），不是
  提示策略已验。
- 新入口仍未接反馈/修订/重置/已发提示保留、A15 顺序、GAP-02 上下文；继续 blocked，
  不得把本离线结果报为完整无秤链。

## 5. A11 并行源码快照（开工 vs 交付）

开工基线 `reports/codex_review/batch7_08/reviewed.sha256` 的 phase tree
`34c88c342b2fa717094c912e6d5948e326eff0449ca3516bd068866cc2474fd6`。本轮进行中
A11 并行修改 `smartmuscle/phase/{nextrep.py,state.py,types.py}`；交付 current phase
tree `f5ff11ae777cbf04925dcce1244b51c4363a0ee63b5a9247482cf9b23f4e913f`。
观察到改动后已重跑 copied verify（14:05）、单场/chunks/百场（14:05–14:07）与
最终 tests（18:xx）和两个 verify（exit0）；`a11_source_snapshot_compare.json` 记录
全部前后源 hash。当前 A11 版本仍 `A11-B7-R1`/config `A11-CFG-B5-R1`，A00 未改 A11。
未把 A11 并行变化当成 A00 修复。

## 6. 证据索引（D = experiments/A00/batch7_08）

`verify_before.json`/`.exit`（1）、`verify_after.json`/`.exit`（0）、`verify7_after.json`/
`.exit`（0）、`verify_saved_pre.json`/`.exit`（1）、`boundaries_before_saved.json`、
`boundaries_after.json`、`negative_guard_audit.json`、`a11_source_snapshot_compare.json`、
`run_summary.json`、`single_session_result.json`、`chunks_session_result.json`、
`chunk_comparison.json`、`previous_round_comparison.json`、`hundred_sessions_summary.json`、
`hundred_sessions_events_snapshot.json`、`hundred_sessions_classifications.json`、
`hundred_sessions_prompts.json`、`pytest_offline_assembly.log`、`pytest_pipeline.log`、
`pytest_pipeline_excluding_stale.log`、`test_results_*.xml`、`file_manifest.sha256`。

**未覆盖/风险**：仅 A00 本角色三项；A04/A05/A06/A13/A14/A15/A16/A17 仍 blocked；未运行
反馈、修订、重置、已提示保留，无 A15/ GAP-02 上下文；未做整体验收、D2 全链、冻结、
A18/A19、生产 takeover。新入口对无法物理对齐只拒绝，不支持偏移校正或分段回放。
