# A00 · 第 7 批返修第一轮 · 有限冻结记录（A00-B7-RETRY1-FREEZE-1）

| 项 | 值 |
|---|---|
| 冻结记录 | **`A00-B7-RETRY1-FREEZE-1`**（**有限冻结**，不是整体验收通过） |
| 日期 | 2026-12-21（Asia/Shanghai） |
| 依据 | **A18-B7-RETRY1-R1 / A18-RULES-B7-RETRY1-R1**（`reports/acceptance/A18_batch7_retry1_round1/`）与 Codex `reports/codex_review/batch7_01/第七批独立核验.md`、`返修指令.md`（只读） |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`；不新增契约权力 |
| 总体判定 | A18 本轮 14 编号：**11 pass / 0 fail / 3 blocked**；`overall_pass=false`, `overall_decision=not_passed_full_chain_still_blocked`。**不能整体冻结/不能报通过。** |
| A19 联合基线 | **不批准**：`a19_joint_baseline_approved=false`。当前结果不作为已通过的 A19 联合基线；A19 未接、不参与本冻结 |
| 生产接管 | **仍禁用**：`qualified_takeover_paths=[]`，testOnly harness 不是资格；`production_takeover_allowed=false` |
| 旧快照 | 保留未改（见 §4）；本记录只追加新冻结目录/文档 |

## 1. 判定与冻结范围

最新独立复验证明：Codex 第七批反例 **S1–S4、P2–P3 已修复**，关联项
**A17-02、A17-04、A16-02、A11-P6、A09-P4** 通过。只把这 **11 个当前通过项**
按下列版本/配置/输入/输出的限定范围冻结为“**有独立证据的能力/回归修复**”。
冻结不等于其它能力通过，不是整体验收，不是生产许可，也不是 A19 联合基线。

**仍未关闭的三个核心项（不冻结）**：

- **A17-01 blocked（A17/A00）**：JS 仅有窄 A09/A11/A16 端口（`parity_round2` 33/33
  contract-field projection）；不是同一输入贯穿 decode→特征→概率→类别→事件→
  修订→提示的**单条完整链**；A00 `ready=false/dispatch_enabled=false`。
- **A17-03 blocked（A17）**：A13-Python synthetic helper 的 short 400ms、low 15°、
  peak 130°(<145) 三条候选可达 JS A09；但无 JS A13/真实视频/W 完整链，不能算完整项。
- **A00-04 blocked（A00）**：`A00-B7-RETRY1-PREP-1` 只有候选声明/诊断（16节点/
  25 handoff/8降级），**未注册真实 ModuleBinding，未跑单场/百场/按块真实链。**

另有 blockers，仍不冻结：`B7-RT1-PRODUCTION-TAKEOVER`（A17）、
`B7-RT1-GAP02`（A00/A04/A15，A09 leaf 缺上下文包装）、`A11-SNAPSHOT-REFRESH`
（A11 的 `upstream_snapshot` 还记 A09-B6，实际 A09-B7）、
`CURRENT-FULL-SUITE-STALE-SNAPSHOTS`（A00/A18 旧 anchor/旧快照）、
`REAL-DEVICE-A19`（not_run）。**不能据“最新 14 项 fail=0”宣称整体通过。**

A18 在隔离副本当前全库是 **1362 passed / 10 failed**：10 个 known fail
= A00旧anchor 1（`tests/pipeline/test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine`）
+ A18 R1 旧快照断言 9；不是本轮新功能回归，但**全库不是全绿**，不作为回归证明。
本轮无独立实测；真实设备/相机/视频/audio/MDC/延迟/热仍未测。

## 2. 版本、配置、输入、输出与 SHA-256

主证据 hash（完整列表见 `experiments/A00/batch7_retry1_freeze/freeze_manifest.json`）：

| 证据 | SHA-256 |
|---|---|
| A18 `.../A18_batch7_retry1_round1/summary.md` | `6a3ac5ca8f3a6a9e05190926f60ea6cb40bc8d93958a53be094fe917ae8424cb` |
| A18 `.../batch7_retry1_result.json` | `da727791cbdc92f6369aa558093af9b9872c03736106762cb6e74095ea8e1df4` |
| Codex `第七批独立核验.md` | `a702530fa6f91ab93f506e8cabc67708816c619aa880b2880f69a297749bec7a` |
| Codex `返修指令.md` | `e760e46ecc140be708f7c7c750ba78300ae48a7d48b6eee3e0349efbe2ac6f6b` |
| A18 probe input `experiments/A18/batch7_retry1/probes_retry1.mjs` | `b6161cc163ccd53849af5c0d518327374905b883632444a83b17ebd520f3d78d` |
| A18 `probes_retry1_current.json`（S1–S4 输出） | `1c4adadffee780d4a64eb42205b0542552c3f1ee168274ae8d8f026f166bb3cb` |
| A18 `probes_retry1_old.json`（修复前复现） | `4c51e7e877c6edb0c62b20a3139d37449fb02cda9ef95fce119b6fff252f2d83` |
| Codex `probes.py`（P2/P3 输入） | `a1b40cf94e3a849c5321cb2d38d87a27860b4f847e422bf7a41aa9af121b3034` |
| A18 `codex_probe_py_current.json`（P2/P3 输出） | `b0f143ad7e2b46948bcbe409a8068e923016b41b5b76af33d25c2f40512125b1` |
| A18 `codex_probe_py_old.json`（修复前复现） | `92cc1fea0e3ad0fbbc865023af8cac10978adacb4d9066079dd417dd620610ee` |
| A18 `test_summary.json` | `dbda3b8a866591e768a4074228d8f7fa7b45b35c18595b4fd9c717febd28ea0b` |
| 本轮冻结 manifest `experiments/A00/batch7_retry1_freeze/freeze_manifest.json` | `774d9e1705bf992d36c8cfde7ef5a6d688aa264a1d5bf315d9e6d019d1839e33` |
| 旧无秤快照 `experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`（未改） | `1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e` |

| 版本组 | 当前版本 | 配置（SHA-256） |
|---|---|---|
| A17（S1–S4, A17-02/04） | `A17-B7-ROUND2-R1` | `configs/A17/round2.config.json` `dd394bd801497d9431e7370d780e5745f0d6fdf92e805a910f4f5927d29c1765` |
| A16（P2/P3, A16-02） | `A16-B7FIX-R1` / `A16-CFG-B7FIX-R1` | `configs/A16/coaching.v1.json` `1869492b9ffbca023c616803c41266b25f43ea1a53da7a8227b8606591990d9b` |
| A11（P6） | `A11-B5-R1` / `A11-CFG-B5-R1` | `configs/A11/phase.v2.json` `543ab4fa5128c40ef6edda22220c2d48dcf50046e6dd7e65477713d80c567fe1` |
| A09（P4） | `A09-B7-R1` / `A09-CFG-B4-R1` | `configs/A09/repetition_config.v1.json` `ee314a6b306946528574b0a9ebd186407331ecadfdae1cd99c6b7a71397106eb` |
| A00（A00-04，blocked，不冻结） | `A00-B7-RETRY1-PREP-1` | `configs/runtime/no_scale_candidate.v1.json` `c3066775503a6b233822dfdae86b6db6748fdcbb9c0d381e5acb9b1f0334782b` |

**冻结条目（只限以下 11 项）**。每项全部 evidence 路径和 SHA 均在
`freeze_manifest.json.frozen_capabilities[].evidence`；已独立重算 48 个引用，
missing=0、mismatched=0（`evidence_hash_check.all_match=true`）。

| id | owner | version / 范围 | 输入→输出（主证据） | 主证据 SHA-256 |
|---|---|---|---|---|
| S1 | A17 | `A17-B7-ROUND2-R1` | 资格 Set/公开集合绕过→不再可进 takeover，输出0 | 同 `probes_retry1_current.json` `1c4adad…3cb`；old `4c51e7e…d83` |
| S2 | A17 | 同上 | 重复 takeover→`TAKEOVER_ALREADY_ACTIVE`；rollback→shadow，emit false/calls0 | 同上 |
| S3 | A17 | 同上 | 无标定→`emg_imu` sibling模式 boxes75/candidate1；负极性→-1 candidate0 | 同上；`deployment/tests/09_repair1_regression.test.mjs` `de92d31…` |
| S4 | A17 | 同上 | 缺口 `closed=false residual_box`；时钟跳变三通道 first1100/right1200；恢复[200,300) closed | 同上 |
| P2 | A16 | `A16-B7FIX-R1` | 99kg load/time早于prompt→`not_comparable`, improved null；control仍为真 | `codex_probe_py_current.json` `b0f143a…25b1`；old `92cc1fe…10ee` |
| P3 | A16 | 同上 | 0.4rad vs 8°→pending `compensation:metric_unit_mismatch`, improved null | 同上 |
| A17-02 | A17 | `A17-B7-ROUND2-R1` | S1/S2 + 阈值/平票/拒绝 + prompt parity/rollback→pass | `experiments/A17/round2/parity_round2_result.json` `6ffbbf18…3cf` |
| A17-04 | A17 | 同上 | 三轮Node命令/错配MDF拒/资格空→pass | `experiments/A17/7a/node_parity_7a_result.json` `2116790f…b6a`、7B `21bb7d30…`、7C `1475ae58…`、mode `77356b62…` |
| A16-02 | A16 | `A16-B7FIX-R1` | A16 tests139 pass；control positive；P2/P3不产生假改善 | `experiments/A16/batch7_fix/probe_after.json` `b0f143a…25b1`；old `92cc1fe…10ee` |
| A11-P6 | A11 | `A11-B5-R1` | 旧 pin 移除；A11 69 pass，P6 specific 1 pass | `experiments/A18/batch7_retry1/logs/pytest_A11.log` `fdb5302b…`、`pytest_A11_p6_specific.log` `a33286c6…` |
| A09-P4 | A09 | `A09-B7-R1` | L1/R1→L1/R2：event_units2/groups1、旧组 superseded、新回放 changed=false、fresh rebuild equal | `experiments/A09/batch7_01/p4_after_fix.json` `9f48664a…`；旧复现 `f82df741…` |

`A17-02`/`A17-04` 仅冻结其已独立通过的条件；不包含 A17-01/A17-03、真实/JS
完整链或生产接管。`A11-P6` 只冻结回归测试修复；A11 `upstream_snapshot` 还
记 A09-B6（实际 B7，4 文件 hash 已变），仍要 A11 刷新快照。`A09-P4` 只冻结
A09 侧改配；GAP-02（leaf 上下文）未修。

## 3. 修复前后表（Codex 反例 → A18 复验）

| 编号 | 修复前（Codex / 旧 snapshot 实测） | 修复后（A18-B7-RETRY1-R1 实测） | 判 |
|---|---|---|---|
| S1 | nonEmpty Set / mutated Set 可进 takeover（旧 observed both= takeover） | default 拒；nonEmptySet→`A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN`；mutatedSet→`TypeError`；all_outputs_zero | pass |
| S2 | 连续两次 takeover 后 rollback 仍 takeover；feedback1/rep1 | second `A17_TAKEOVER_ALREADY_ACTIVE`；rollback→shadow；emit_rep/feedback false；calls0 | pass |
| S3 | 无标定 route=emg_imu 但 actual=`emg_imu_flex`；负极性=+1 | 无标定 actual=`emg_imu` sibling，boxes75/cand1；负极性=-1，cand0 | pass |
| S4 | 缺口[100,200) closed=true；clock jump first1100/right200 | 缺口 closed=false residual_box；恢复[200,300) closed；first1100/right1200（三通道） | pass |
| P2 | 99kg load 与时间早于 prompt 均 improved=true | `not_comparable`, improved=null, condition_mismatch/post_available_before_prompt；control仍 true | pass |
| P3 | 0.4 rad vs 8° → improved=true, delta−7.6° | pending, improved=null, `compensation:metric_unit_mismatch` | pass |
| P6 | A11 旧`A09-B5-R1` pin 失败（A18-B6-D01） | 69 pass，P6 specific 1 pass，旧 pin 移除；A11 snapshot 仍要刷新 | pass(带前提) |
| P4 | A09-B6：旧组保留，新 receipt `member_already_grouped`；fallback counts old | A09-B7：replan后 event_units2/groups1、旧组 superseded、重复/旧 receipt 不复活、fresh rebuild等高 | pass(GAP02仍开) |

**A17-01、A17-03、A00-04** 没有“修复后通过”：分别仍 blocked（见 §1）。
**没有发现新的确定数值/接口 first_divergence**（latest A18 的 by_id 都无 first_deviation，
`round2 parity 33/33`，7A/7B/7C first null）；但核心链**未完整构造**，整体不能
通过；这不是用“无首差”换整体通过。

## 4. 旧快照保留（不修改）

| 旧快照 | SHA-256（保持） |
|---|---|
| `experiments/A00/batch7_integration/batch8_baseline_digest.v1.json` | `1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e` |
| `experiments/A00/batch7_closeout/closeout_audit.json` | `5099ce414f06ce1309c8cefcb68df6d1dfacad9ff64cd9f008a86622528ef72f` |
| `experiments/A00/batch7_retry1_prepare/preparation_evidence.json` | `63c688bb37b0f8e0a5137dfde4cd7fb02e3d05e971d1ebfbb789600174fccc7c` |
| A18 R1 `reports/acceptance/A18_batch7_overall_round1/summary.md` | `98b267dba33acdec23b26b4e7c498acf601c956448968a3589a5e4a318d065d5` |
| A18 R1 `.../batch7_overall_result.json` | `b9633124a7ca9102481e9393ee94e9c1ea6ca4955d1e57169093499718920f5f` |

新 A18 retry 报告、旧 R1、旧 A00 基线/候选诊断均保留，不覆盖。新冻结
manifest 只新增引用，不改旧 snapshot 的字节。

## 5. 下一轮需检查的文件（按优先级）

1. **A00 真实装配（A00-04）**：`smartmuscle/pipeline/candidate_assembly.py`、
   `configs/runtime/no_scale_candidate.v1.json`、`tests/pipeline/test_candidate_assembly.py`、
   `experiments/A00/batch7_retry1_prepare/candidate_assembly_diagnostics.json`。
   下一步只能按明确指令注册真实 `ModuleBinding`、写真实数据交接/修订重放/日志，
   跑按块/单场/百场；当前 `ready=false/dispatch_enabled=false`，不能再报更高。
2. **A17-01/A17-03**：`deployment/src/{repetition_ledger,phase_stage,coaching_reference,
   runtime_mode,shadow_session,ingest_state,detector_stream}.mjs` 与
   `deployment/cli/run_round2_parity.mjs`。窄端口/33项contract投影不是完整同输入链；
   A13 仍只有 Python synthetic helper，无 JS视频/W全链；生产 takeover 保持关闭。
3. **A16 anchor 过期**：`experiments/A00/batch7_prepare/python_expected_outputs.v1.json`、
   `tests/pipeline/test_batch7_prepare.py`（A16-B7FIX-R1 更新 round2 evidence；旧 anchor
   仍指 B6-R2 / sha `8c98f55b…`，实际 `3a70a297…`）；未改旧 base，不得硬改通过。
4. **A18 stale snapshots**：`tests/unit/A18/test_batch6_acceptance.py`、
   `test_batch7_7c_acceptance.py`、`test_batch7_overall_acceptance.py`、
   `tests/regression/test_a18_acceptance_regression.py`；当前隔离全库
   1362 passed/10 failed，逐条见 `experiments/A18/batch7_retry1/test_summary.json`。
   下一轮须按最新真实结果动态重建快照（不加写死通过）。
5. **A09/GAP-02 + A11 snapshot**：`smartmuscle/repetitions/ledger.py`（A09-B7 P4已过，
   leaf 缺 context wrapper 仍需 A00/A04/A15 包装）、`tests/unit/A11/test_a11_batch5_integration.py`
   （P6已过）、`experiments/A11/batch7_01/upstream_snapshot.json`（仍记 A09-B6，待 A11刷新）。
6. **其他**：`reports/acceptance/A18_batch7_retry1_round1/{blockers.json,level_matrix.json}`
   与 `experiments/A18/batch7_retry1/test_summary.json` 是本冻结的判定输入；
   `reports/codex_review/batch7_01/` 只读保留。A19 联合基线未批准；A19、秤、
   真实设备/视频/audio、A00 runtime 不在本冻结范围。

## 6. 本轮执行与边界

- 读取 A18 retry result/summary、official_checklist、level_matrix、blockers、counterexamples、
  test_summary 和 Codex review/probes；逐条复制 A18 的 pass/blocked，未自改判定。
- 运行 `experiments/A00/batch7_retry1_freeze/build_freeze_manifest.py`：48 条
  evidence 哈希重算，0 missing / 0 mismatch；输出 `freeze_manifest.json`（SHA 见 §2）。
- **没有改**旧快照、旧 manifest、A17/A16/A11/A09 业务、A18 验收、Codex 评审、
  原 App、contract；未联网/安装/服务，未提交 Git，未接 A19，未开生产接管。
- 本轮输出是**记录/冻结清单**，没有新训练/真实链运行；不把历史证据升级成实机。

**最终口径**：仅冻结 §2 的 11 个 A18 独立通过限定项；**整体验收未通过，
A17-01/A17-03/A00-04 与生产接管、GAP-02、旧快照刷新未关闭；不是 A19 已通过联合基线。**

## 7. 22:24 源更新复核（不改变冻结集）

再次核对本地源文件：最新独立复验仍是 `A18-B7-RETRY1-R1`
（`summary.md` SHA 未变 `6a3ac5ca…24cb`），Codex 第七批反例亦未变
（`第七批独立核验.md` SHA `a702530f…c7a`）。**本轮没有新的 A18 复验可以
把新上游升级为冻结能力。**

唯一新增上游：**A17 自报 `A17-B7-ROUND3-R1`**（父 round2；config
`configs/A17/round3.config.json` SHA
`807081cb87e6577b8a412b2ea9f042a26f0e2652c26bc24f71ae831299995396`）。
A17 自报新增单一 fixed 7B 流 JS 单链，`experiments/A17/round3/
chain_parity_round3_result.json`（SHA
`01bbb0aead49cba06822b174a4e7e6b309ecadd162fbc4ad883aafa85d4ef5b2`）
18/18 first_divergence=null；Node 86/86、pytest 29、7A/7B/7C/mode/export
回归 86/29/23/30/16；`qualified_takeover_paths=[]`、production takeover
false。以上是 **A17 自报**，A18 尚未对 round3 另出复验；A00 不把自述
当独立通过，**不改冻结集**。

- 冻结项仍为 §2 的 11 项（未变）；A17-01/A17-03/A00-04 仍不冻结/不通过。
- 新增待查文件（下一轮 A18 复验优先）：`deployment/cli/run_round3_chain.mjs`、
  `deployment/src/phase_stage.mjs`、`deployment/tests/11_round3_chain.test.mjs`、
  `configs/A17/round3.config.json`、`experiments/A17/round3/{round3_inputs.v1.json,
  python_reference_round3.v1.json,chain_parity_round3_result.json,final_verification_round3.json,
  file_manifest_round3.sha256}`。A17 自报曾先发现并修 A11 非零起点 grid
  （imu_first_index 0→500、FLEX anchor从f[250]）与 A16 decision_time int 5900；
  必须由 A18 按同输入独立重跑后才能考虑调整 A17-01。
- 该次检查只写 `experiments/A00/batch7_retry1_freeze/round3_pending.json`
  与本节，旧快照、旧 manifest、A18/Codex 证据、其他角色代码均未改。
  **原有冻结 manifest 的 SHA 保持
  `774d9e1705bf992d36c8cfde7ef5a6d688aa264a1d5bf315d9e6d019d1839e33`**；
  本轮附加说明不是新的冻结版本。
