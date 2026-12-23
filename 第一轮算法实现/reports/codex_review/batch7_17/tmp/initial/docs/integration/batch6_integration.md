# A00 · 第 6 批集成记录（A14 / A15 / A16 + A09 回接）

| 项 | 值 |
|---|---|
| 集成标识 | `A00-B6-I1` |
| 日期 | 2026-12-21（Asia/Shanghai） |
| 状态 | **本轮新增范围检查通过；当前全库 1234 passed / 1 failed（1235 tests）**。唯一失败是 A11-B5 测试仍 pin 旧 `A09-B5-R1`（A09-B6 已正常升版），不是业务回归；排除该条后 **1234 passed / 1 deselected**。 |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`；未改 A01 冻结文件 |
| A14 | `A14-B6-R1` / 配置 `A14-CFG-B6-R1` |
| A15 | `A15-B6-R1` / 配置 `A15-CFG-B6-R1` |
| A16 | **`A16-B6-R2` / 配置 `A16-CFG-B6-R2`**（第2轮回接 A14/A13/A15；Round1 历史保留） |
| A09 回接 | **`A09-B6-R1`**（配置仍 `A09-CFG-B4-R1`，`ingest_pairing_receipts` 接真实 A15 回执） |
| A00 | 包 `0.2.0.dev0`；本轮仅改 A00 授权的新证据/文档，无其他角色业务代码修改 |
| 证据等级 | 合成固定向量/接口样例 + 真实 A14/A15/A16/A09/A13/A11 模块调用；**无真实设备/视频/在线因果/独立实测** |

A00 本轮证据目录：`experiments/A00/batch6_integration/`。
上轮记录 `docs/integration/batch5_integration.md` 保持历史不改写。

## 1. 结论摘要

- A00 第八次集成（`A00-B6-I1`）的 8 项范围 checks 全 true：依赖声明、
  算法 01–18 入口存在、场景/写入顺序复核、前序 H01–H07 仍通过、
  4 个本批角色单测、当前 manifest、测试分区、排除已知陈旧 A11 pin 后全库。
- 本批角色：A14 **94**、A15 **50**、A16 **116**、A09 **94**，合计
  **354 passed**；前序（排除那条陈旧 A11 断言）**880 passed**；
  354 + 880 = **1234 passed**。
- 全库原样：**1235 tests, 1234 passed, 1 failed, 32.99 s**。唯一失败
  `tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route`
  仍断言 `A09 MODULE_VERSION == "A09-B5-R1"`，实得 `A09-B6-R1`。
  **待返修 A11**（刷新版本 pin，或改按能力断言），见 §6。
- **场景 A/B 未被端到端执行**：场景 A 的 16 个算法（01–14、16、17）与
  场景 B 的 18 个算法（01–18）都已找到实际入口/模块单测；但当前没有把
  12 次右侧弯举（A）或 10 次双臂推肩（B）连成一次真实或端到端运行。
  现有是模块级合成/历史证据，不能填报“场景 A/B 通过”。A18 尚未交
  `A18_batch6*` 独立验收。详见 §3.3。
- **提示与参考的写入顺序**（A16 Round2，真实 A14/A16 代码重放 =
  保存 evidence）：先 `get_reference` 读冻结 as-of rev1（n_valid=3,
  value=0.5 m/s），再 `decide_feedback` 用它写 1 条 feedback，最后
  `update_reference` 使参考变 rev2（n_valid=4, value仍0.5）；旧 snapshot/
  feedback log 保持不变。`suspected_merge` 时顺序为
  `get_reference → decide_feedback → update_reference_skipped`，
  `frozen_suspected_merge`、0 feedback、0 observations。
- **A09-B6 回接 A15**：真实 A15 `pair_bilateral` 同步回执（10右 + 左缺第5
  =19叶）→A09 9 个 `BilateralGroup`、`completed_roundtrip=19`、
  **`event_units=10`**、成员边界/revision 全保留、unpaired rep-R5 留痕；
  重放（含逆序）幂等；`alternating` 4 叶→4 event_units、2 个
  `AlternatingRelation`（不折总计）。A15 required checks 15/15、A09 回接
  checks 26/26。
- **A16 Round2 的真实上游适配器**：真实 A14 `TempoAssessment`→
  `tempo_evidence`（eccentric 1500/3000 → ratio .5→`lowering_fast`）；
  真实 A13 `RomResult`→`rom_evidence`、`Trajectory`→
  `compensation_evidence`（髋遮挡→unavailable 不编值）；真实 A15
  `DelayDecomposition`→`bilateral_onset_evidence`；
  `run_coaching_cycle` 可复跑。A16 单测 108→**116**（新增 8 条）。
- **A14 实测要点**：速度损失 0.4 vs 0.5 → +20%，0.6 vs 0.5 → −20%，
  near-zero ref 0.001 → `invalid_ref_velocity` 且值 null；目标四相
  缺失/为0时比值 null 不除零；外部力矩 10kg×0.3m→29.41995 N·m，
  三峰（力矩高位300/减速500/EMG700 ms）并列、不强迫重合；
  未标定尺度只报 `relative_lever`。

## 2. 版本、配置、输入与依赖

### 2.1 版本/配置摘要（实际文件 SHA-256）

| 角色 | 版本 | 配置（file sha256） |
|---|---|---|
| A14 | `A14-B6-R1` | `configs/A14/performance.v1.json` `d6ad2f02a7a6c04189389246144cb22d09f6153abcc04a20e3801ac298ec7cc3` |
| A15 | `A15-B6-R1` | `configs/A15/coordination.v1.json` `b473bb039a3f7410e246b6e4f0d5aaa4ff886792c020146afc2bf145a0297d51` |
| A16 | `A16-B6-R2` | `configs/A16/coaching.v1.json` `a01aa629761d8fecb34d3b9541e4e1529cae78ed63954e91bb2686156c02773a` |
| A09 | `A09-B6-R1` | `configs/A09/repetition_config.v1.json` `ee314a6b306946528574b0a9ebd186407331ecadfdae1cd99c6b7a71397106eb`（未改） |
- A14/A15/A16 的阈值与 A15 limits、A16 MDC 均为 `example_not_frozen`
  （除 `g_m/s²` 等常量）；A15 limits 同为示例；A16 MDC/阈值未冻结。

- 输入 D 仍为 20 人 /100 场 /300 组 /3173 rep /57 flag，A03 manifest digest
  `9c440148919b1c6be2828168ab994ecccc079820ea64e13e83017a0e2cf98e61`。
- A16 R2 证据：`experiments/A16/round2/round2_integration_evidence.json`
  （合成固定向量 + 真实 A14/A13/A15/A16 模块；`versions.algorithm=A16-B6-R2`）。
  A15 证据：`experiments/A15/required_checks.json` 15/15；
  `experiments/A15/a09_integration_evidence.json`；
  `experiments/A15/unresolved_interface_gap.json`（GAP-01）。
  A09 证据：`experiments/A09/batch6_a15_integration_check.json` 26/26。
- A14 evidence：`experiments/A14/minimal_example_output.json`；A16 上游
  snapshot 是 `experiments/A16/round2/upstream_snapshot.sha256`。
- 依赖：**无新增直接依赖**，仍为 `jsonschema>=4.18`、`numpy>=2.0,<3`、
  `scikit-learn>=1.7,<1.8`、`joblib>=1.5,<1.6`；A14/A15/A16 运行代码使用
  Python 标准库 + 既有 numpy 输入；A14 不用第三方。A16 只用标准库+
  A01 validation；没有新模型/训练。
- 当前 manifest 全 OK：A14 **37**、A15 **71**、A16 round2 **52**、
  A09 **69**；A00 `upstream_snapshot_b6.sha256` **235** 文件 OK。
  A16 round1 manifest 是 R2 之前历史（几个文件已改，不再当前）；A10/A11
  B5 清单保持不变，A11 只是缺新 pin。 
- A14/A15/A16 当前均未注册 A00 runtime `ModuleBinding`；只到模块/离线证据。

## 3. 第 6 批接口与实测

### 3.1 A14 / A15 / A16 与 A09 接口

- **A14 `smartmuscle.performance`**：`assess_tempo(rep, goal, reference, ...)`、
  `estimate_velocity_loss(trajectory, reference, ...)`、
  `review_moment(load, geometry, phases, ...)`、
  `build_reference_observation(result, ..., available_at_ms=...)`、
  `PerformanceLedger`。它只读 A16 `ReferenceSnapshot`（as-of、revision、
  snapshot id、contributing_event_versions）；不写参考。A14 可解释
  `pending`/不补参考/`unavailable`，不把“只有角度”当 m/s。
- **A15 `smartmuscle.coordination`**：`shoulder_arm_metrics(pair)`（同侧）、
  `pair_bilateral(left,right,mode="synchronous",limits)`（双向匹配 DP，显式
  空配、top-2 近并列拒绝）、`decompose_delays(pair, uncertainty)`（左减右、
  跨界区间跨0→uncertain）、`CoordinationLedger`。结果只有 `evidence` 给
  A09，A09 才是唯一计次写者；同步组为一条 aggregate、成员边界保留；
  `alternating` 按侧不折成汇总。`A09-B6` 新增 `AlternatingRelation` 与
  `receipt_results` 留痕，`ingest_pairing_receipts(receipts)`。
- **A16 `smartmuscle.coaching`**（R2）：`get_reference(context, as_of, ...)`、
  `decide_feedback(...)`、`update_reference(...)`、`review_response(...)`、
  `run_coaching_cycle(...)`；新增 `tempo_evidence`、`rom_evidence`、
  `compensation_evidence`、`review_rep_from_vision`、
  `bilateral_onset_evidence`、`CoachingLedger`。反馈冻结文本、幂等、
  冷却、`suspected_merge` 冻结；不调用 LLM。A16 读真实 A14/A13/A15 产生的
  dataclass 或 dict（`ReferenceSnapshot`、`TempoAssessment`、`RomResult`、
  `Trajectory`、`DelayDecomposition`），语义为 adapter，不改上游。
- **A13→A15→A09→A16**：A15 需由调用方给 A09 侧叶附
  `body_site/calibration/reference/clock` 上下文（GAP-02 未修；A09 leaf 本身
  不带），然后 `pair_bilateral`→receipt→A09 groups；A16 可读 A15
  `DelayDecomposition` 仅经 `bilateral_onset_evidence` 才成为可消费证据。
  这一路径已由 A15/A09/A16 真实模块/合成输入测试，但无 A00 runtime。

### 3.2 提示与参考写入顺序（A16 Round2 独立重放）

A00 通过导入 `experiments/A16/round2/build_round2_evidence.py` 的
`build_cycle_evidence()` / `build_frozen_cycle_evidence()` **实际重跑**，
并与保存的 `round2_integration_evidence.json` 全对象相等（
`scenario_order_audit.json`, file all_checks_ok=true）。

| 步骤 | 实际证据 |
|---|---|
| 1. `get_reference` | 读冻结 as-of：snapshot id `a16ref-31b5ca1b721049320df7`, revision1, n_valid3, value 0.5 m/s；未把当前 rep 纳入 |
| 2. `decide_feedback` | 用上一步冻结 snapshot；selected=`rom_short`（eligible: rom_short, lowering_fast），写 1 条 feedback，decision.snapshot_id 等于冻结 snapshot |
| 3. `update_reference` | 才接受当前 observation：revision 1→2，n_valid 3→4，value仍0.5；old snapshot 的 `to_dict()` 不变，后续读/复核不改 feedback log |
| 冻结门 | `suspected_merge`：`get_reference→decide_feedback→update_reference_skipped`，`frozen_suspected_merge`，feedback_count 0，n_observations 0 |
| 顺序断言 | `calls` 与 `order` 均为 `['get_reference','decide_feedback','update_reference']`；真实 A14 velocity_loss_pct 为 20.0（来自 pre-update snapshot） |

结论：**先读 as-of 参考 → 用旧参考仲裁/写提示 → 再写本次 observation 更新
参考**；不可先更新参考再回算本提示；旧快照、历史提示不可变。该结论仅在
A16 R2 合成 cycle 证据层，不等同于在线 T2–T3 已接线。

### 3.3 场景 A/B 复核（不是端到端通过）

- 场景 A（`A18` 任务书 §10.1）：单臂环 + 固定标定侧拍、12 次右侧坐姿弯举；
  覆盖 **01–14、16、17 共16项**。16 个入口均存在并各自有合成/历史单测，
  但**没有单场 12 次的端到端运行**：缺真实校准/侧拍关键点/到达、A06 VQF、
  A12 真值、A11 四阶段真值、A16 真 MDC。A16 只有一个合成 cycle 与 A14/A13
  适配；不能算场景 A 已跑。
- 场景 B（§10.2）：右肩+左右上臂三节点、双侧相机、10次双臂推肩；补 **15、18**
  两项到18项。A15 `required_checks` **15/15**、A09 A15回接 **26/26**
  （10右+左缺第5→9组/event_units10，missing #5 不串位；alternating 不折）；
  A16 有真实 `DelayDecomposition`→bilateral onset adapter。但无三节点同步
  硬件/双侧相机/独立校准，A15 GAP-01/02 未修，无 runtime，**不是场景B
  端到端通过**。
- 当前没有 `reports/acceptance/A18_batch6*`；A18 尚未交第6批独立验收。
  `scenario_order_audit.json` 明确列出 A/B 状态为 `not_run_no_single_scenario_run`。

### 3.4 A15/A09 关键缺口（仍待返修）

- **A15-B6-GAP-01（A09/A00，中）**：A09 没有 receipt 改配/撤回的原子
  supersede API。A15 T4 改配后发新 `pairing_version` receipt，当前同一 A09
  ledger 保留旧 group，新 receipt 会被 `member_already_grouped` 拒绝。
  `experiments/A15/unresolved_interface_gap.json` 最小复现仍然复现；本轮
  只支持首次回执/重放/交替/空配，未声称修 GAP-01。
- **A15-B6-GAP-02（A00/A04/A09/A15，中）**：A09 leaf `to_dict()` 不带
  `body_site/calibration_id/reference_id/clock_group_id` 等上下文；调用 A15 前
  必须由调用方附 enrichment 包装层；无生产级 binding→A15 adapter。
- **A16/A14/A15 质量字段接口**：A14 `TempoAssessment` 无顶层 0–1 quality，
  A16 adapter 保守取分段 metrics 最小正值；A13/A15 的质量/覆盖需调用方
  传入，不能凭空生成。阈值与 MDC 均 `example_not_frozen`。
- A14/A15/A16 及 A13/A09/A10/A11 当前仍没有 A00 runtime `ModuleBinding`。

## 4. 算法 01–18 入口、测试、已验证范围与待补输入

完整机读表：`experiments/A00/batch6_integration/algorithm_inventory.json`
（18 条，全部入口点解析成功）。测试数按套件统计，多个算法共享同一套件，**不是
每项独立的测试条数**。

| # | 名称（owner） | 入口（真实导出） | 测试 | 已验证范围 | 待补输入/限制 |
|---|---|---|---|---|---|
| 01 | 分阶段频谱（A07） | `phase_features`, `welch_v04`, `trend_by_phase` | A07 73 | 三 MDF 固定向量、阶段谱/包络趋势、history3173 只读复现 | 真实 T1 流与阈值；真实 EMG 真值；无 runtime |
| 02 | 重力轨迹（A06） | `update_imu`, `describe_orientation`, `review_class` | A06 73 | 四元数几何/状态机/重力参考（1239 段可用），合成复判 | 官方 vqf 未装；真实安装参考/3D姿态/起止倾角；复判正增益0 |
| 03 | 佩戴校准（A04） | `calibrate`, `summarize_rest`, `update_calibration` | A04 74 | 合成静息/三次试做/极性/重戴样例；状态机与 FLEX gate | 真实重戴/安装旋转/跨日；真实阈值 |
| 04 | 运动分类（A10） | `extract_features`, `train_classifier`, `classify_rep`, `classify_for_a11` | A10 71 | H04 BP3052/3106；B5 无IMU EMG+FLEX 3125段 LOSO 66.816% | 端侧在线；A08 外层嵌套重训；A06 正增益复判；真机 |
| 05 | 回落特征（A04） | `analyze_flex`, `Calibration.flex_gate`, `FlexTracker` | A04 74 | bottom_release/top_hold/pending/low_snr；未标定 A08 降级 | 真实 FLEX 重戴/漂移；真实顶端保持/低SNR标签 |
| 06 | 肌电活动形状（A07） | `phase_features`, `envelope_metrics`, `trend_by_phase` | A07 73 | 25点RMS包络、21阶段指标、causal process_emg 固定向量 | 真实阶段EMG；短冲/持续对照实测；T1装配 |
| 07 | 电活动与动作起点（A12） | `estimate_onsets`, `time_difference` | A12 86 | 合成 observed/corrected/delta；区间跨零→uncertain；三通道分开 | 真实同步时差/采样定位；阈值未冻结；无在线T2 |
| 08 | 同进度比较（A12） | `fit_progress`, `project_features` | A12 86 | 2s/4s 同进度12.5%、逆映射；A07样例仅加progress、不改时间/值/MDF | 真实变速/时移独立验证；复杂08映射；真实进度参考 |
| 09 | 肌电质量（A05） | `screen_stream`, `assess_rep`, `assess_auto_rep` | A05 29 | H06 given AP .92336/.93874；A05-B4 auto .86888/.87840；T1合成命中 | 真实T1群体AP/误报、窗口真值、阈值；真机 |
| 10 | 连做拆分（A09） | `RepetitionLedger.ingest_candidates`, `resolve_pending`, `active_reps` | A09 94 | H03 3079→3139/双边界3106；真实 A15 回执、A13视觉回接；重放幂等 | 真实视频/到达流；A15 GAP-01/02；runtime注册 |
| 11 | 举起与下放分相（A11） | `turn_candidates`, `resolve_phases`, `PhaseLedger` | A11 68 | H05 3106段 MAE 13.4578/7.3842/37.4236ms；真实A13 vision 600ms | 四阶段独立标签；真视频/A04对象；A11 pin 待更新；T1 |
| 12 | 电活动与形变轮廓（A10） | `classify_historical_given`, `extract_features`, `whole_session_features` | A10 71 | H07 given L/LR 66.72%/73.34%；B5 no-IMU EMG_FLEX_WS 3125段66.816% | 真实无IMU部署/端侧；冻结阈值；外层边界嵌套；真实流 |
| 13 | 节奏变化与速度损失（A14） | `assess_tempo`, `estimate_velocity_loss` | A14 94 | VL ±20%、near-zero拒判、四阶段 tempo、主动慢放门控；A16回接 | 真实编码器/标尺视频/负重、真值/阈值；A14质量字段 |
| 14 | 减速位置与重力矩（A14） | `review_moment`, `build_reference_observation` | A14 94 | 10kg×0.3m→29.41995N·m；三峰300/500/700ms；未标定relative_lever | 真实质量/重心/尺度/固定机位；真EMG envelope；不报净力矩 |
| 15 | 肩肘协同（A15） | `shoulder_arm_metrics`, `decompose_delays` | A15 50 | 合成 IoU1/3、覆盖2/3、空并集、onset±40/跨零；独立校准/参考门控 | 真实肩/臂标定、同步时钟、活动区间；无runtime |
| 16 | 完成次数与达标分开（A13） | `extract_trajectory`, `visual_candidates`, `assess_rom`, `summarize_rom` | A13 63 | 12合成弯举 9/11、11/12、守恒、失败尝试不进分母；A09候选接口 | 真实视频/关键点、机位泛化、真目标、A11/A16实际消费者 |
| 17 | 提示后是否新代偿（A16） | `review_response`, `decide_feedback`, `run_coaching_cycle` | A16 116 | Δ6°>MDC4改善、lean增/ROM缩假改善拒绝、髋遮挡pending；真实A13/A14/A15适配 | 真实MDC/前后各2次、真视频代偿标签、阈值；无runtime/T1–T3 |
| 18 | 双侧不同步（A15+A09） | `pair_bilateral`, `decompose_delays`, `ingest_pairing_receipts` | A15 50 + A09 94（共享） | A15 15/15、A09→A15 26/26；缺#5→9组/event_units10；alternating按侧；near-tie拒 | 真实三节点/双侧相机；A09改配撤回 + leaf校准上下文；runtime |

## 5. 回归、命令与文件摘要

从 E 执行，均 `PYTHONDONTWRITEBYTECODE=1 python3 -B`，pytest 均
`-p no:cacheprovider`；证据 `experiments/A00/batch6_integration/`：

```bash
python3 -B -m pytest -p no:cacheprovider -q \
  --junitxml=experiments/A00/batch6_integration/test_results_all.xml
# 1235 tests: 1234 passed, 1 failed, 0 skipped, 32.99 s
# 唯一失败：A11-B5 测试 pin A09-B5-R1（实际 A09-B6-R1）

python3 -B -m pytest -p no:cacheprovider -q \
  --deselect tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route \
  --junitxml=experiments/A00/batch6_integration/test_results_all_excluding_a11_stale.xml
# 1234 passed, 1 deselected, 32.51 s, exit 0

# A14 94 / A15 50 / A16 116 / A09 94 = 354 passed
# 前序（A01/A02/A03/A04/A05/A06/A07/A08/A10/A11/A12/A13/A18/...，
#        去该 A11 陈旧测试）= 880 passed in 30.48 s；354+880=1234 passed
```

- 本批角色：A14 **94**（0.36s）、A15 **50**（0.20）、A16 **116**（0.42）、
  A09 **94**（0.43）。JUnit/日志：`test_results_a14/a15/a16/a09.xml`，
  `pytest_a14/a15/a16/a09.log`。
- `algorithm_inventory_audit.py` exit0：18/18 入口解析；`scenario_order_audit.py`
  exit0：A/B 状态/顺序 checks true；`integration_audit.py`
  `scope_checks_ok=true`、`full_suite_ok=false`、`all_ok=false`（显式保留 A11
  版本 pin 失败）。
- 上轮 H01–H07 重跑 `historical_h01_h07_audit.py` 仍 `all_ok=true`（7/7）。
- 当前 manifest 全 OK：A14 37、A15 71、A16 round2 52、A09 69；
  A00 `upstream_snapshot_b6.sha256` **235** 文件 OK。A16 round1 manifest 是
  R2 之前历史，A10/A11 B5 file_manifest 保持 B5 历史；不以旧 manifest 报当前。
- 本轮未联网、未安装、未启动服务；无新 `__pycache__`/`.pytest_cache`。
  A14/A15/A16/A09 的业务文件未被 A00 改动；A00 只写本批证据/文档。
- 前轮 A18-B4-D01 已由 A18 更新为 closure probe 并通过；本轮无 A18 B6
  独立验收。A18 最新独立验收仍是 `reports/acceptance/A18_batch5_round1`，
  不得把它当 B6 验收。

## 6. 首个分歧、待返修人和未完成

- **首个/唯一实际回归失败 = A11 的 A09 版本 pin 过期（owner A11，高）**：
  `tests/unit/A11/test_a11_batch5_integration.py:83`（及重复的 :84）断言
  `A09_VERSION == "A09-B5-R1"`；A09-B6-R1 为 A15 回执回接正常升版后实际为
  `A09-B6-R1`。该测试其余逻辑/真实链路未被证伪；是版本 pin 断言而不是业务
  回归。A11 需更新/去除对旧版本的硬断言（或断言接口能力），A00 不修改 A11。
  排除后 1234 passed/1 deselected；当前不得报全绿。
- **A15-B6-GAP-01（A09/A00，中，未修）**：A09 无 receipt 改配/撤回的
  原子 supersede API；T4 改配的新 `pairing_version` 新回执在同一 ledger 被
  `member_already_grouped` 拒绝。需 A09 下一版（或 A00 全历史重建）。
  证据 `experiments/A15/unresolved_interface_gap.json`。
- **A15-B6-GAP-02（A00/A04/A09/A15，中）**：A09 leaf 无 body_site/
  calibration/reference/clock 上下文；A15 调用前需调用方附包装层，无生产
  级 adapter。与上条一并阻塞场景 B 的 T4 改配对闭环。
- **A16/A14/A15 质量接口限制**：A14 tempo 没有顶层 0–1 quality，A16 adapter
  保守取分段质量最小正值；A13/A15 的 quality/coverage 需调用方提供；
  A16/A14/A15 所有阈值/MDC 是 `example_not_frozen`。A16 第2轮只用合成，
  `A16-A14` 真实消费者、A00 T2–T3 调度未接。
- **场景 A/B 未完成**：不是“失败”，是缺真实输入/端到端接线。A/B 的模块级
  合成/接口检查通过只能说明单件；不能报场景性能或独立验收。`A18_batch6`
  尚无输出；需主控安排下一轮独立验收。
- **仍未做/未验证**：真实设备、真实摄像头/关键点/视频、真实同步时钟、
  真实校准/参考/负重、A06 官方 vqf、A11 完整四阶段独立标签、A07 T1 实时、
  A10/A17 端侧、A14 真实编码器、A16 真实 MDC、A14/A15/A16/A09 的 A00
  runtime `ModuleBinding`；旧 A00 记录中的 A01 `rate` 文字及模型清单契约待决
  仍沿用，不因本轮新增而关闭。

## 7. 下一步

1. A11 修版本 pin，重跑全库应回到 1235/1235（当前只差这一条）；A18 做第6批
   独立验收并按本报告记录场景 A/B 仍 `not_run`。
2. A09 决定/实现 receipt revision/supersede 和 leaf context 包装（与 A15/A04
   协议）；A15 在真实三节点/双侧相机到位后重测场景 B。
3. A14/A15/A16 的真实验证（编码器/负重/视频/MDC/同步误差）与 A00 runtime
   注册按 A01/A17 的待决契约后续接入；不要将合成/固定向量当实机。
4. A00 后续输出保持三 MDF 时间轴、H01–H07、提示/参考先读后写的隔离；任何
   场景 A/B 端到端报告都要把未补输入单列，不能用本轮模块检查替代。
