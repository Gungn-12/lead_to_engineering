# A18 第 6 批独立验收结果 · A18-B6-R1

- rule_version: `A18-RULES-B6-R1` · contract: `1.0.0`
- upstream: A14 `A14-B6-R1` · A15 `A15-B6-R1` · A16 `A16-B6-R2` · A09 `A09-B6-R1` · A00 `A00-B6-I1`
- root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`
- generated_at_utc: 2026-12-21T05:18:22+00:00

**清单编号 10 项：10 通过 / 0 失败 / 0 阻塞。**
**全库实测仍是 1245 tests: 1244 passed / 1 failed**；唯一失败是 A11 stale version pin A18-B6-D01；排除该 1 条后 1244 passed / 1 deselected。 **本条不能报全绿，但 10 个清单编号本身全部通过；缺陷列在 defects/minimal_failure_examples。**

## 按清单编号

| 编号 | 状态 | 结论 | 证据 |
|---|---|---|---|
| A14-01 | 通过 `pass` | A14-01 三次速度0.4/0.5/0.6→VL +20/−20%；近零参考 invalid_ref_velocity | 4 paths |
| A14-02 | 通过 `pass` | A14-02 10kg×0.3m→29.41995 N·m；未标定/仅腕点/无负重不输出绝对力矩 | 4 paths |
| A14-03 | 通过 `pass` | A14-03 主动慢放不凭周期判疲劳；伪迹保速度；三峰各自位置保留 | 4 paths |
| A15-01 | 通过 `pass` | A15-01 右10/左缺5→9对1空配，不串位；near-tie 歧义拒配 | 4 paths |
| A15-02 | 通过 `pass` | A15-02 启动差+120±40→仅左晚；到顶差+150不确定；举起差+30±60 跨零；交换反号 | 4 paths |
| A15-03 | 通过 `pass` | A15-03 同侧肩/上臂 IoU=1/3；空并集 null；不相交0；两个上臂不触发 | 4 paths |
| A16-01 | 通过 `pass` | A16-01 同时多证据只提示最高优先级幅度；缺幅度证据不判缩程 | 4 paths |
| A16-02 | 通过 `pass` | A16-02 前摆降6°>MDC4 无新增后仰/缩程→短期改善；后仰/缩程/等于MDC不通过 | 4 paths |
| A16-03 | 通过 `pass` | A16-03 提示后仅1有效重复 pending；髋遮挡不能排代偿；拆分/补传不改历史提示 | 4 paths |
| A09-04 | 通过 `pass` | A09-04 真实 A15 同步回执重放两次/分侧边界；同步只计一个汇总；交替按侧不折 | 5 paths |

## 关键实测

- A14-01：A16 真实 get_reference 3 贡献速度 0.4/0.5/0.6 → med 0.5；本次0.4→VL +20%、0.6→−20%、signed ±0.1；近零 0.001→unavailable invalid_ref_velocity、VL null。
- A14-02：10 kg×0.3 m×9.80665→29.41995 N·m；未标定→unavailable uncalibrated_scale/relative_lever、max null；仅腕点→com_unavailable_wrist_not_com；无负重→load_missing。
- A14-03：主动慢放 1500/8000 目标 1500/4000→total dev 4000ms、active_slowdown true、VL 0、fatigue candidate evidence_conflict/mdf_decline_without_velocity_loss；伪迹速度仍 available VL20%；三峰恒 300/500/700ms，峰间差 200/400/200ms。
- A15-01：右10/左缺5→partial 9 对（L6-R6 不串位）+ R5 unpaired；near-tie→ambiguous 0 match/3 unpaired/cost_gap 0，最佳/次优对齐 (L1,R9)/(L2,R9)。
- A15-02：onset 120±40→[80,160]、left_later/left_started_later；top_entry 150 无边→undetermined；up 30±60→[-30,90] uncertain；交换后 onset -120、up -30、right_started_later。
- A15-03：肩[0,100)/上臂[50,150)→IoU 1/3、交叠50/并集150、coverage 2/3；两空→iou null/no_active_overlap；不相交→0且active_disjoint；两个上臂→unavailable not_shoulder_arm_pair。
- A16-01：同刻幅度/前摆/下放/EMG 全 eligible→只选 rom_short 文案且 1 条；缺或 unknown 幅度→rom_short 不 eligible(amplitude_evidence_missing)，落到 compensation_obvious。
- A16-02：前摆 Δ6°>MDC4、leanΔ0、ROMΔ0→short_term_improvement_observed；lean增大→not_confirmed lean_back_increased；ROM缩→rom_shrunk；Δ恰=4→delta_not_above_mdc。
- A16-03：仅1后测→pending insufficient_followup_valid_reps；髋遮挡→pending 含 compensation_evidence_unavailable/hip_landmark_occluded；拆分/补传后 feedback_count/content/time/id 全不变，reupload duplicate。
- A09-04：A15 真实同步回执：19 叶→9 groups、completed 19、event_units 10；成员边界/revision 保留、无 replacement；两次 replay changed=false duplicate=10；alternating 4叶→event_units4/groups0/relations2/by_side2+2。
- **写入顺序**：真实 A16 R2 builder 重放 equal saved；calls/order=['get_reference','decide_feedback','update_reference']，selected rom_short，feedback_count1，decision snapshot=before snapshot id，old snapshot/feedback log 不变，before rev1 n_valid3→after rev2 n_valid4 value0.5；suspected_merge 冻结=order get→decide→update_reference_skipped/0 feedback/0 obs。
- **A18-B6-D01（A11, high, open）**：`tests/unit/A11/test_a11_batch5_integration.py:83-84` 仍 pin `A09_VERSION == 'A09-B5-R1'`，实得 A09-B6-R1；全库 1 条 fail 仅此，排除后 1244 pass。非功能回归。
- **A15-B6-GAP-01 复现**：T4 改配后新 A15 receipt 被 A09 拒 `member_already_grouped`，旧 group 未撤；event_units/groups 仍2/1。**GAP-02 复现**：A09 leaf `to_dict()` 无 body_site/calibration_id/calibration_version/reference_id/clock_group_id。

## 场景 A/B（复核，不是端到端通过）

- **场景 A**：单臂环 + 固定标定侧拍；12次右侧坐姿哑铃弯举；覆盖01–14、16、17；expected 16 项，入口全存在=True，end_to_end_status=`not_run_no_single_scenario_run`，independently_accepted=False。
  - 无真实侧拍关键点/视频/摄像头、真实校准与同步到达;
  - 无 A00 runtime ModuleBinding / T1–T4 调度接线;
  - A06 官方 vqf 未安装; A11 完整四阶段无独立标签;
  - A16 真 MDC 与 A14 真编码器/负重未到位; A15/A09 GAP-01/02 未修。
- **场景 B**：三同步节点（右肩+左右上臂）+ 双侧可见相机；10次双臂坐姿推肩；补全15、18；expected 18 项，入口全存在=True，end_to_end_status=`not_run_no_single_scenario_run`，independently_accepted=False。
  - 无三节点同步硬件/双侧相机/实测时钟误差/独立校准;
  - A09 receipt 改配/撤回 API 缺口 A15-B6-GAP-01 未修;
  - A09 leaf 不带 calibration/reference/clock 上下文（A15-B6-GAP-02），需调用方包装;
  - 无 A00 runtime 注册; 无真实双侧视频与目标 A16。
- 结论：模块级合成/固定向量/接口检查不能代替 12 次右弯举（A）或 10 次双臂推肩（B）的端到端运行；**场景 A/B 均未运行，不计通过**。

## 算法 01–18 清单

| # | 名称(owner) | 入口 | 测试 | 已验证范围 → 待补 |
|---|---|---|---|---|
| 01 | 分阶段频谱（A07） | emg_features.phase_features; emg_features.welch_v04; emg_features.trend_by_phase | tests/unit/A07（整套 73） | 三 MDF 固定向量、阶段谱/包络趋势、history_bin256 3173行只读复现 → 真实 T1 流/阈值标定；真实 EMG 阶段真值；未接 runtime |
| 02 | 重力轨迹（A06） | orientation.update_imu; orientation.describe_orientation; orientation.review_class | tests/unit/A06（整套 73） | 四元数几何、重力参考、状态机、复判接口；gravity_reference 历史 1239 段可用 → 官方 vqf 未安装；真实安装参考/三维姿态；真实起止倾角；复判正增益(0/20) |
| 03 | 佩戴校准（A04） | calibration.calibrate; calibration.summarize_rest; calibration.update_calibration | tests/unit/A04（整套 74） | 合成静息/三次试做/极性/重新佩戴样例；FLEX gate 与状态机 → 真实重戴/安装旋转/跨日复测；阈值与真实受试者 |
| 04 | 运动分类（A10） | classification.extract_features; classification.train_classifier; classification.classify_rep; classification.classify_for_a11 | tests/unit/A10（整套 71） | H04 B/BP/SP 保存边界重训（BP 3052/3106）；B5 无 IMU EMG+FLEX 3125 段 LOSO 66.816% → 真实端侧在线；A08 外层边界嵌套重训；A06 正增益复判；真实设备 |
| 05 | 回落特征（A04） | calibration.analyze_flex; calibration.Calibration.flex_gate; calibration.FlexTracker | tests/unit/A04（整套 74） | bottom_release/top_hold/pending/low_snr 样例；未标定 A08 只留无 FLEX 路径 → 真实 FLEX 重戴/漂移；真实顶端保持及低信噪比独立标签 |
| 06 | 肌电活动形状（A07） | emg_features.phase_features; emg_features.envelope_metrics; emg_features.trend_by_phase | tests/unit/A07（整套 73） | 25点 RMS 包络、21 阶段指标、causal process_emg 固定向量；合成 → 真实阶段 EMG、短冲/持续对照实测、T1 装配 |
| 07 | 电活动与动作起点（A12） | alignment.estimate_onsets; alignment.time_difference | tests/unit/A12（整套 86） | C1 合成 observed/corrected/delta、误差区间跨零→uncertain；三通道分开 → 真实同步时差/采样定位误差；阈值未冻结；无在线 T2 |
| 08 | 同进度比较（A12） | alignment.fit_progress; alignment.project_features | tests/unit/A12（整套 86） | 2s/4s 同进度 12.5%、逆映射；A07 样例仅附 progress、不改时间/数值/MDF → 真实变速/时移对齐独立验证；复杂 08 映射；真实进度参考 |
| 09 | 肌电质量（A05） | emg_quality.screen_stream; emg_quality.assess_rep; emg_quality.assess_auto_rep | tests/unit/A05（整套 29） | H06 given 6D/9D AP .92336/.93874；A05-B4 auto AP .86888/.87840；T1合成异常 → 真实 T1 群体 AP/误报、窗口真值、阈值校准；真实设备 |
| 10 | 连做拆分（A09） | repetitions.RepetitionLedger.ingest_candidates; repetitions.RepetitionLedger.resolve_pending; repetitions.RepetitionLedger.active_reps | tests/unit/A09（整套 94） | H03 3079→3139/双边界3106保存预测复核；真实 A15 同步/交替回执；A13视觉回接 → 真实视频/到达流；A15 T4 改配撤回 API（A15-B6-GAP-01）；A00 runtime 注册 |
| 11 | 举起与下放分相（A11） | phase.turn_candidates; phase.resolve_phases; phase.PhaseLedger | tests/unit/A11（整套 68） | H05 3106段 MAE 13.4578/7.3842/37.4236 ms；真实 A13 vision 600ms 路径；合成四阶段 → 完整四阶段独立标签；真实视频/A04对象联调；A11 的 A09 版本 pin 已过期需修；T1/runtime |
| 12 | 电活动与形变轮廓（A10） | classification.classify_historical_given; classification.extract_features; emg_features.whole_session_features | tests/unit/A10（整套 71） | H07给定 L/LR 66.72%/73.34% 消融；B5 no-IMU EMG_FLEX_WS 3125 段 66.816% → 真实无 IMU 部署/端侧；冻结阈值；外层边界嵌套重训；A07 provider 真实实时流 |
| 13 | 区分节奏变化和速度损失（A14） | performance.assess_tempo; performance.estimate_velocity_loss | tests/unit/A14（整套 94） | 合成 VL 20%/−20%、near-zero ref 拒判、四阶段 tempo、主动慢放门控；A16 回接 → 真实编码器/标尺视频/负重；独立真值与阈值；A14 无顶层 quality 供 A16 保守取 min |
| 14 | 减速位置与重力矩（A14） | performance.review_moment; performance.build_reference_observation | tests/unit/A14（整套 94） | 10kg×0.3m→29.41995 N·m；三峰 300/500/700ms；未标定→relative_lever → 真实负重质量/重心/尺度/固定机位；真实 EMG envelope；不报净关节力矩 |
| 15 | 肩肘协同（A15） | coordination.shoulder_arm_metrics; coordination.decompose_delays | tests/unit/A15（整套 50） | 合成 IoU 1/3、覆盖 2/3、空并集、onset ±40/跨零；来源独立标定/参考门控 → 真实肩/臂标定、真实同步时钟、真实活动区间；无 runtime |
| 16 | 完成次数与达标次数分开（A13） | vision.extract_trajectory; vision.visual_candidates; vision.assess_rom; vision.summarize_rom | tests/unit/A13（整套 63） | 12 合成弯举 9/11、11/12、守恒、失败尝试不进分母；真实 A09 候选接口 → 真实视频/关键点、机位泛化、真实目标/遮挡率、A11/A16 实际消费者 |
| 17 | 检查纠正后是否出现新的代偿（A16） | coaching.review_response; coaching.decide_feedback; coaching.run_coaching_cycle | tests/unit/A16（整套 116） | Δ6°>MDC4 改善、lean 增加/ROM 缩水不通过、髋遮挡 pending；真实 A13/A14/A15 适配 → 真实 MDC/前后各2次、真实视频代偿标签、阈值冻结；无 runtime/T1–T3 |
| 18 | 双侧不同步（A15+A09） | coordination.pair_bilateral; coordination.decompose_delays; repetitions.RepetitionLedger.ingest_pairing_receipts | tests/unit/A15; tests/unit/A09（整套 50） | 合成缺 #5→9 对/1空配、A09 9组/event_units10；alternating按侧不折；near-tie拒绝；A09 26/26 → 真实三节点/双侧相机；A09 改配撤回API与leaf校准上下文包装（A15-B6-GAP-01/02）；runtime |

入口解析：51 符号全 callable=True；测试目录全存在=True；18/18。完整 JSON：`algorithm_inventory.json`。

## 阻塞 / 限制

- **A18-B6-D01** (A11, high): A11-B5 tests hard-pin A09-B5-R1; A09-B6-R1 normal version bump → full suite currently 1245 tests: 1244 passed/1 failed (before A18-B6 10 new tests: 1235/1234/1); only this version pin fails.
- **A15-B6-GAP-01** (A09/A15, medium): A09 same-ledger receipt revision/supersede missing; T4 re-pairing requires fresh ledger rebuild.
- **A15-B6-GAP-02** (A00/A04/A09/A15, medium): A09 leaf lacks body_site/calibration/reference/clock context; caller must attach enrichment for A15.
- **SCENARIO-A** (A18, medium): not_run_no_single_scenario_run: all 16 expected entries resolve but no 12-rep right-curl end-to-end run; missing real video/keypoints, runtime, VQF, true MDC and calibrated encoder.
- **SCENARIO-B** (A18, medium): not_run_no_single_scenario_run: all 18 expected entries resolve; module-level A15 15/15 / A09 26/26, no 10-rep bilateral-press end-to-end hardware/clock run.
- **no-real-device-video**：E/R/D 无真实视频/关键点/摄像头、真实同步时钟、真实校准/负重/编码器；A14/A15/A16 是合成固定输入 + 真实模块接口证据，不是设备/受试者实测。（all）
- **runtime-missing**：A14/A15/A16 未注册 A00 runtime ModuleBinding；T1–T4 调度、在线因果、端侧/A17 未运行。（A00）
- **A16-MDC-thresholds**：A14/A15/A16 阈值与 A16 MDC 均 example_not_frozen；无真实同条件重测；A14 tempo 无顶层 quality，A16 取分段 metrics 最小值是保守约定。（A16/A14/A15）
- **A16-no-real-frame**：A16 round2 真实适配器使用合成 A13 Trajectory/A14 TempoAssessment/A15 DelayDecomposition；无真实视频/编码器/负重，所有条件/时长/目标由测试输入。（A16/A13/A14/A15）
- **A09-receipt-gaps**：A15-B6-GAP-01 receipt revoke/re-pairing 的原子 supersede API 未实现；GAP-02 leaves 的 context enrichment 无生产 adapter。（A09/A15/A00）
- **four-stage-and-aggregate**：A11 完整四阶段无独立标签；A16 review短期改善只在合成前后各2次/固定 MDC 下验证，不是临床/因果疗效。（A11/A13）
- **previous-stage-uncertainty**：A06 官方 vqf 未安装、A11 真实 A13 路径仅合成关键点、A10 外层 A08 边界非嵌套重训等前批限制仍未关闭。（A06/A07/A10/A11/A12/A13）

## 缺陷 / 最小失败样例

- **A18-B6-D01** (A11, high, open): assert 'A09-B6-R1' == 'A09-B5-R1'
  - 修复/复测：A11 refresh the version pin to A09-B6-R1 (or assert capability) and rerun the full suite; do not change A09 back.
- **A15-B6-GAP-01** (A09/A15, medium, open): old rep-L1(rev1)+rep-R1 group remains after the A15 T4 revision; new rep-L1(rev2)+rep-R2 receipt is rejected 'member_already_grouped'.
  - 修复/复测：A09 add receipt revision/supersede or atomic full-history rebuild API; A15/A00 agree protocol. Workaround: rebuild fresh ledger from all side candidates then ingest only new final receipt set.
- **A15-B6-GAP-02** (A00/A04/A09/A15, medium, open): A15 requires body_site/calibration_id/calibration_version/reference_id/clock_group_id; A09 leaf to_dict() does not carry these; caller must attach an enrichment copy.
  - 修复/复测：A00/A04/A09/A15 define a versioned enrichment adapter or carry context in A09 leaf; do not mutate A09 leaf.

`defects.json` 保存完整对象；`minimal_failure_examples.json` 含 3 条：A11 pin 真实 pytest 失败 + A15 GAP-01/GAP-02 最小合成复现。清单本身 0 fail 不掩盖这 3 个上游问题。

## 证据与重跑

- 逐项 expected/actual/evidence sha：`results_by_id.json`；完整：`batch6_result.json`；`write_order.json`、`scenario_audit.json`、`algorithm_inventory.json`、`blockers.json`、`evidence_index.json`。
- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch6/run_batch6_acceptance.py`
- 上游重跑：A14 94 pass/0 fail；A15 50 pass/0 fail；A16 116 pass/0 fail；A09 94 pass/0 fail；all 1245 pass/1 fail；all_excluding_a11_stale 1244 pass/0 fail；A18_batch6 10 pass/0 fail
- 第5批 supersession：A09-04 上批 blocked（无 A15），本批真实 A15 回执复测 pass。
