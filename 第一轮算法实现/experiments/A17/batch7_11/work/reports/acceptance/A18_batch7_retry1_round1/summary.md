# A18 第七批返修后动态复验 · A18-B7-RETRY1-R1

- rule `A18-RULES-B7-RETRY1-R1` · contract `1.0.0`
- generated_at_utc: 2026-12-21T12:52:30+00:00
- R1 历史报告保留只读；本文件是依据本轮实际 probe/测试/文件重新生成的新判定，不复用 R1 失败代替实测。

**本轮 14 编号：11 通过 / 0 失败 / 3 阻塞 / 0 未运行。**
**官方 A17 四项 = A17-01 blocked、A17-02 pass、A17-03 blocked、A17-04 pass；整体 `overall_pass=false`。**

## 按编号（本轮动态条件）

| 编号 | 状态 | 核心条件 |
|---|---|---|
| S1 | pass | S1 接管资格校验不能由外部 Set/公开集合绕过 |
| S2 | pass | S2 重复接管后一次回退必须停止出口输出 |
| S3 | pass | S3 FLEX 标定门控、负极性与可用模型选择作用于实际流入口 |
| S4 | pass | S4 缺口/时钟跳变后覆盖网格与 boxClosure 必须正确 |
| P2 | pass | P2 前后窗负重/时间/版本错误不能产生假改善 |
| P3 | pass | P3 后仰/ROM 角度单位混用不得确认改善 |
| A17-01 | blocked | round_subsets_pass=True, narrow_ports_present=True, single_full_chain=False |
| A17-02 | pass | s1_fixed=True, s2_fixed=True, node82_pass=True, prompt_parity_23=True, rollback_probe_pass=True |
| A17-03 | blocked | synthetic_boundary_reachable=True, w_files_unchanged=True, full_chain=False, real_video=False |
| A17-04 | pass | three_round_parity=True, node_82_pass=True, mode_30_pass=True, qualified_paths_empty=True, mdf_expect_reject_7a=True |
| A00-04 | blocked | candidate_not_ready=True, candidate_only=True, no_process_stream=True |
| A16-02 | pass | a16_tests_139_pass=True, control_positive=True, p2_load_not_comparable=True, p2_time_not_comparable=True, p3_unit_not_improved=True |
| A11-P6 | pass | a11_tests_69_pass=True, a11_specific_p6_pass=True, functional_pin_removed=True, a09_is_b7=True, snapshot_is_stale=True |
| A09-P4 | pass | status_pass=True, counts_restored_event_units2=True, bilateral_groups1=True, history_superseded=True, replay_changed_false=True, fresh_rebuild_equal=True |

## 先证旧版失败，再看当前修复

旧版：`git archive HEAD`（HEAD `70ed4398...`）解到 /tmp 的 **隔离旧树**，非当前源代码。A18 自编 probes 与复核 probes 均在旧树运行；结果与 `reports/codex_review/batch7_01/probes_node.json` / `probes_py.json` 全等。当前树同 probe 重跑均修复。

- **S1** 旧：nonEmptySet/mutatedSet 进 takeover；当前：`A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN`、公开集合冻结无 .add、输出0。
- **S2** 旧：重复 takeover 后 previousMode 覆盖，一次 rollback 仍 takeover，出口 rep/feedback 各1；当前：`A17_TAKEOVER_ALREADY_ACTIVE`，previousMode 保留 shadow，一次 rollback→shadow，emit 均 false、calls0。
- **S3** 旧：无标定仍 emg_imu_flex、负极性被当+1；当前：route/actual emg_imu（sibling 自动）、盒子75/candidate1；negative 极性 -1、candidate0。
- **S4** 旧：缺口后 [100,200) 仍 closed=true，时钟跳变 right=200；当前：residual_box false，恢复[200,300) closed，三通道 first1100/right1200。
- **P2** 旧：load 99kg/time 早于 prompt 仍 improved=true；当前 not_comparable、improved=null（condition mismatch / post_available_before_*）。
- **P3** 旧：0.4 rad vs 8° 仍 improved=true；当前 pending/compensation_metric_unit_mismatch、improved=null；正例 control 仍 true。

## A17 官方四项本轮重判

- **A17-01 blocked**：7A 86/86、7B 29/29、7C 23/23、round2 33/33 全过；JS 现在有窄 A09/A11/A16 端口（exports 104）；但 `parity_round2_result.comparison_mode` 是 contract-field projection，不是同一输入贯穿全链；A00 candidate ready=false/dispatch=false。
- **A17-02 pass**：S1/S2 已修，Node 82/82、7C prompt parity23/23；阈值等号/平票/错列序/截断延续，prompt 重复/audio speak-once/testOnly rollback 通过。
- **A17-03 blocked**：第二轮 synthetic A13-Python helper 三条（short400ms=400、low15=15°、peak130=130°）均 `reachable=true`，W 5 hash未变；但仅合成模块边界，不是 JS A13/视频/W 完整链，故完整项阻塞。
- **A17-04 pass**：三轮 Node v24.15.0 命令输出；错配 MDF 仍拒（7A）；production qualified_paths=[]、testOnly 夹具不是资格。

## 复验的关联项

- **A16-02 pass**：A16-B7FIX-R1，A16 tests 139 passed；control true；P2 load/time not_comparable、P3 pending，无假改善。
- **A11-P6 pass**：A11 69 passed、原 P6 特定用例1 passed；旧 `A09-B5-R1` pin 已移除，当前 A09-B7-R1。**但 A11 upstream_snapshot 仍记 A09-B6，4 文件 hash 已变，需刷新 snapshot**（测试仍过，不是功能失败）。
- **A09-P4 pass**：A09-B7-R1，99 passed、pairing 5/5；P4 after replan event_units2/groups1、旧组 superseded、重复/旧 receipt 不复活、fresh rebuild 等值。**GAP-02 仍开**（leaf 缺 context enrichment）。
- **A00-04 blocked**：A00-B7-RETRY1-PREP-1 仅有 candidate_assembly (16 nodes/25 handoff/8 degradations)，`ready=false`, `dispatch_enabled=false`, 无 process_stream；真实单场/百场/按块未接。

## 分级证据（不得混级）

- **synthetic_fixed_vector**: covered — S1–S4/P2/P3 + A16 fixed probe; fixed decision/detection vectors; not device.
- **local_injection**: covered_local_only — 7B local injection 18/18 LOCAL ONLY, not_end_to_end=true; 7C testOnly mode harness; A17 round2 contract projection.
- **raw_input_replay**: covered_js_candidate_only — 75-line SMB1 -> JS candidate 29/29; A17 repair1 100/100 sessions 450000 packets/360000 boxes/3165 candidates, zero writes; stops at candidate/A09 test-level, not full business chain.
- **complete_chain**: blocked — A00 candidate ready=false/dispatch=false; no single full Python/JS source→event→prompt chain; production takeover closed.
- **real_device**: not_run — No real camera/video/audio/sensor/arrival/latency/thermal; no A19.

## 测试与当前失败（隔离复跑）

- Node 82/82、A17 pytest26、A16 139、A11 69、A09 99、A15 50、A00 relevant25、A09 pairing5/5、A11 specific1；7A 86、7B 29、7C 23、mode30、round2 33；replay100: 100/100 场 450000 包 360000 箱 3165 候选 writes0。
- **全库在隔离副本（/tmp/a18_retry1_iso2）复跑：1362 passed /10 failed**。10 fail = A00 旧 anchor 1 (`test_batch7_prepare`) + A18 R1 stale snapshot 9。**不是本轮新功能失败**；R1 结果文件保留。详细 nodeids 见 `experiments/A18/batch7_retry1/test_summary.json`。
- 上一轮 R1 报告（A18-B7-ALL-R1）未改写；此新报告独立命名 `A18-B7-RETRY1-R1`。

## 待返修 / 阻塞

- **B7-RT1-A17-01** (A17/A00, blocked): JS narrow ports exist (33/33 contract projection) but no single complete chain; A00 candidate only.
- **B7-RT1-A17-03** (A17, blocked): Synthetic boundary candidates reach JS A09; full-chain/real video/W path not verified; A17-03 not closed as complete.
- **B7-RT1-A00-04** (A00, blocked): candidate assembly only: ready=false/dispatch_enabled=false; real single/100/chunk chain not integrated.
- **B7-RT1-PRODUCTION-TAKEOVER** (A17, blocked): qualified_takeover_paths remains empty; production takeover fail-closed; testOnly harness is not qualification.
- **B7-RT1-GAP02** (A00/A04/A15, blocked): A09 leaf still lacks context wrapper; bilateral GAP-02 remains open.
- **A11-SNAPSHOT-REFRESH** (A11, blocked): A11 upstream_snapshot still records A09-B6; actual A09-B7 changed 4 files; tests pass but snapshot must refresh.
- **CURRENT-FULL-SUITE-STALE-SNAPSHOTS** (A00/A18, blocked): Current isolated full suite has stale expected snapshots after repairs; see test_summary current_failures; not to be used as regressions proof.
- **REAL-DEVICE-A19** (all, not_run): real device/camera/video/audio/MDC not run; A19 not included.

## 证据路径

- `reports/acceptance/A18_batch7_retry1_round1/` 本报告
- `experiments/A18/batch7_retry1/`: `probes_retry1.mjs`, `probes_retry1_current.json`, `probes_retry1_old.json`, codex probes old/current, `logs/`, `test_summary.json`, `old_snapshot_meta.json`
- R1 历史：`reports/acceptance/A18_batch7_overall_round1/`、`A18_batch7_7c_round1/`（只读保留）

复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_retry1/run_batch7_retry1_acceptance.py`
