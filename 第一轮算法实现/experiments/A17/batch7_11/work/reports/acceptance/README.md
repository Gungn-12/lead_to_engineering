# reports/acceptance · A18 独立验收证据索引

| 批次 | 验收版本 | 结论 | 证据 |
|---|---|---|---|
| 第 7 批 7A（2026-12-21） | `A18-B7A-R1`, rule `A18-RULES-B7A-R1`, contract `1.0.0`, A17 `A17-B7A-R1` | A18 7A 细分 **10/10 通过**；8 真 bundle+2 fixture、A05 不导出；列序/MDF/阈值等号/平票/86项 Python↔JS parity全部过；7B/7C not_run；全库 **1272 tests=1271 pass/1 fail**（A11 stale pin 前批未修） | [A18_batch7_7a_round1/summary.md](A18_batch7_7a_round1/summary.md) · [results_by_id.json](A18_batch7_7a_round1/results_by_id.json) · [a17_checklist.json](A18_batch7_7a_round1/a17_checklist.json) |
| 第 7 批 7B（2026-12-21） | `A18-B7B-R1`, rule `A18-RULES-B7B-R1`, 被验 A17-B7B-R1 | **shadow candidate 主链通过**：7B-01…10 pass；独立重跑 29/29、无最早差异、零重复计数/发声；**7B-11 not_run**（JS A09/A11 仅 Python local injection，7C 未做）；全库（排除A17目录）1273=1272/1已知A11 | [summary.md](A18_batch7_7b_round1/summary.md) · [results_by_id.json](A18_batch7_7b_round1/results_by_id.json) · [difference_audit.json](A18_batch7_7b_round1/difference_audit.json) |
| 第 7 批 7C（2026-12-21） | `A18-B7C-R1`, rule `A18-RULES-B7C-R1`, 被验 A17-B7C-R1 | **7C prompt 层通过**：8 pass /0 fail /1 blocked /2 not_run；14 decision deep-equal、23/23 parity、30/30 mode；生产 takeover qualifiedPaths=[] fail-closed，仅 testOnly 回退状态机；JS A09/A11/A16 未移植 | [summary.md](A18_batch7_7c_round1/summary.md) · [results_by_id.json](A18_batch7_7c_round1/results_by_id.json) |
| 第 7 批整体（2026-12-21） | `A18-B7-ALL-R1`, rule `A18-RULES-B7-ALL-R1` | 官方 A17-01…04 **2 pass /2 blocked**：A17-01、A17-03 blocked；整体 `blocked_not_all_passed`；18/18 算法入口，无秤 1316 tests=1315 pass/1 fail（A11旧pin）；A00 baseline 21 refs 校验全过 | [summary.md](A18_batch7_overall_round1/summary.md) · [batch7_overall_result.json](A18_batch7_overall_round1/batch7_overall_result.json) · [batch8_baseline_reference.v1.json](A18_batch7_overall_round1/batch8_baseline_reference.v1.json) |
| 第 7 批返修后复验（2026-12-21） | `A18-B7-RETRY1-R1`, rule `A18-RULES-B7-RETRY1-R1` | **动态复验**：14 编号=11 pass/0 fail/3 blocked；S1–S4/P2/P3 旧树全失败→当前全修复；官方 A17-01 blocked、A17-02 pass、A17-03 blocked、A17-04 pass；A00-04 blocked、A16-02/A11-P6/A09-P4 pass。R1 保留只读；全库隔离1362 pass/10 stale failures | [summary.md](A18_batch7_retry1_round1/summary.md) · [results_by_id.json](A18_batch7_retry1_round1/results_by_id.json) · [counterexamples.json](A18_batch7_retry1_round1/counterexamples.json) |
| 第 6 批（2026-12-21） | `A18-B6-R1`, rule `A18-RULES-B6-R1`, contract `1.0.0`, A00 `A00-B6-I1` | 清单 10 项 **10 通过 /0 失败**；写入顺序 pass；场景 A/B **not_run**；算法01–18清单18/18；**全库1245 tests=1244 pass/1 fail**（A11 stale pin A18-B6-D01）；GAP-01/02 open | [A18_batch6_round1/summary.md](A18_batch6_round1/summary.md) · [results_by_id.json](A18_batch6_round1/results_by_id.json) · [algorithm_inventory.json](A18_batch6_round1/algorithm_inventory.json) · [scenario_audit.json](A18_batch6_round1/scenario_audit.json) · [write_order.json](A18_batch6_round1/write_order.json) |
| 第 5 批（2026-12-21） | `A18-B5-R1`, rule `A18-RULES-B5-R1`, contract `1.0.0`, A00 `A00-B5-I1` | 第5批新编号 A06/A07/A12/A13 **13/13 通过**；加 A09-04/A10-04/A11-B5/A11-03 回接 **17项=16通过/0失败/1阻塞**（A09-04 A15 回执）；三种 MDF、时间轴隔离、ROM 统计通过；全库 **971 passed**；A18-B4-D01 已关闭 | [A18_batch5_round1/summary.md](A18_batch5_round1/summary.md) · [results_by_id.json](A18_batch5_round1/results_by_id.json) · [special_checks.json](A18_batch5_round1/special_checks.json) · [blockers.json](A18_batch5_round1/blockers.json) |
| 第 4 批（2026-12-21） | `A18-B4-R1`, contract `1.0.0`, A00 `A00-B4-I1` | 13 项：**11 通过 / 0 失败 / 2 阻塞**（A09-04 真实 A13/A15、A10-04 A07 重训）；H01–H07 **7/7 通过**；SIM06:curl 单场链通过；确认 1 个 A09 接口缺陷 A18-B4-D01 | [A18_batch4_round1/summary.md](A18_batch4_round1/summary.md) · [results_by_id.json](A18_batch4_round1/results_by_id.json) · [blockers.json](A18_batch4_round1/blockers.json) · [minimal_failure_examples.json](A18_batch4_round1/minimal_failure_examples.json) |
| 第 3 批（2026-12-20） | `A18-B3-R1`, contract `1.0.0`, A00 `A00-B3-I1` | 按清单 A04-01…A08-05 共 12 项：**11 通过 / 0 失败 / 1 阻塞（A05-03 自动边界缺 A09）**；五个必查项全通过；上游重跑 A04 74 / A05 25 / A08 51 / 全库 420 passed | [A18_batch3_round1/summary.md](A18_batch3_round1/summary.md) · [results_by_id.json](A18_batch3_round1/results_by_id.json) · [blockers.json](A18_batch3_round1/blockers.json) |
| 第 2 批第 1 轮（2026-12-20） | `A18-B2-R1`, rule `A18-RULES-B2-R1`, contract `1.0.0` | contracts **通过 10/10**；baseline **通过 12/12**；causal 11 / integration 14 / parity 7 / support 12 均**未运行** | [A18_batch2_round1/acceptance_summary.md](A18_batch2_round1/acceptance_summary.md) · [acceptance_result.json](A18_batch2_round1/acceptance_result.json) · [defects.json](A18_batch2_round1/defects.json) |

- 全选 `66 checks = 22 pass / 0 fail / 0 blocked / 44 not_run / 0 not_applicable`，`defects=[]`，`exit_code=0`
  （0 仅表示已执行 scope 无 fail/blocked；**44 条 not_run 没有通过**）。
- `acceptance_result.json` 是逐项 expected/actual/tolerance/evidence/owner/reason 的机器可读证据；
  `acceptance_summary.md` 是一行一检查的中文摘要；`defects.json` 为空表示本轮按规则未发现上游缺陷。
- 自验负控（故意把期望改错→产生结构化缺陷单）保存在
  `experiments/A18/batch2_round1/negative_control_defect.json`，**不是上游缺陷**。
- 复现命令（从 E）：
  `PYTHONDONTWRITEBYTECODE=1 python3 -B -m tests.integration.a18_acceptance --scope all --out reports/acceptance/A18_batch2_round1`
- 证据等级：**合成契约样例 + 只读保存预测离线独立复核**。不是重训、因果回放、端侧、独立实测；
  历史 3173/3106/3052 等是本次按独立 matcher 重新计算的结果，不是新实测性能。


## 第 3 批（A18-B3-R1）说明

- 逐项结果 `A18_batch3_round1/results_by_id.json`；完整 `batch3_result.json`；`evidence_index.json`；
  `blockers.json`（阻塞项 + unresolved limitations）；`minimal_failure_examples.json`（本轮 0 fail → `[]`）。
- 五个必查项：未标定降级、09 原始肌电分支、80ms 包→100ms 分箱、因果前缀不变性、模型清单，全部通过。
- A05-03 子项"自动边界覆盖率与误报"阻塞（A09 未交付）；A08-04 的 P50/P95 基于 coverage_right 假设，
  不是真实到达时延（未运行）。无上游失败/最小失败样例；负控见 `experiments/A18/batch3/negative_control.json`。
- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch3/run_batch3_acceptance.py`
  → `reports/acceptance/A18_batch3_round1/`。


## 第 4 批（A18-B4-R1）说明

- `A18_batch4_round1/results_by_id.json`：A09/A10/A11/A05-03 逐编号；`historical_h01_h07.json`：H01–H07；
  `a05_auto_backtest.json`：A05-B4 自动段回测（与 H06/H07 分开）；`single_session_chain.json`：SIM06:curl
  原始数据贯通；`blockers.json`；`minimal_failure_examples.json`（含已确认 A09 to_a00_notice 缺陷）；
  `evidence_index.json`。
- 上游重跑：A09 80 / A10 61 / A11 57 / A05 29 / 全库 634 passed；A18 第 4 批新增 9 测试。
- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch4/run_batch4_acceptance.py`
  → `reports/acceptance/A18_batch4_round1/`。

> 2026-12-21 注：A18-B4-D01 已由 A09-B5-R1 修复，A18-B5-R1 复测关闭；`batch4_result.json` 现为 `defects=[]`、`closed_defects=[A18-B4-D01]`。


## 第 5 批（A18-B5-R1）说明

- `A18_batch5_round1/results_by_id.json`：A06-01…A06-03、A07-01…A07-04、A12-01…A12-03、
  A13-01…A13-03，及回接 A09-04/A10-04/A11-B5/A11-03；`special_checks.json`：三种 MDF、时间轴隔离、
  ROM 统计、真实上游；`blockers.json`；`minimal_failure_examples.json`（0 fail → `[]`）；
  `evidence_index.json`。
- `A18-B4-D01` 已由 A09-B5-R1 修复：第4批 `batch4_result.json`/summary 已刷新为 `closed_defects`，
  `defects=[]`；旧测试断言改为 closure；`batch4_regression` 在 `batch5_result.json`。
- 上游重跑：A06 73 / A07 73 / A12 86 / A13 63 / A09 90 / A10 71 / A11 68 / 全库 **971 passed**；
  A18 第 5 批新 11 测试。
- 唯一阻塞：A09-04 真实 A15 双侧配对回执未交付（第六批）；其余限制见 `blockers.json`：
  无真实视频/关键点、VQF 缺包、四阶段无独立标签、A10 外层 A08 边界未嵌套重训等。
- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch5/run_batch5_acceptance.py`
  → `reports/acceptance/A18_batch5_round1/`。


## 第 6 批（A18-B6-R1）说明

- 清单：A14-01…03 / A15-01…03 / A16-01…03 / A09-04 共 **10/10 通过**；但**不是全绿**：
  A11 版本 pin **A18-B6-D01** 仍使全库 **1245 tests =1244 pass/1 fail**，A15 GAP-01/02 open。
- `A18_batch6_round1/algorithm_inventory.json`：18条算法入口/测试/已验证/待补（51入口符号全callable）；
  `scenario_audit.json`：场景A（16项）/B（18项）入口全存在，但 end_to_end_status=not_run；
  `write_order.json`：get_reference→decide_feedback→update_reference，冻结时最后 skipped。
- 上游重跑：A14 94 / A15 50 / A16 116 / A09 94 / 全库 1245 tests（1244 pass,1 fail，详见日志）；
  A18 第6批新增 10 测试。`--deselect` A11 唯一失败后 1244 passed/1 deselected，只作诊断不报全绿。
- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch6/run_batch6_acceptance.py`
  → `reports/acceptance/A18_batch6_round1/`。


## 第 7 批 7A（A18-B7A-R1）说明

- `A18_batch7_7a_round1/results_by_id.json`：A18 自定 7A-01…7A-10 细分（不是 A17 官方编号），全部通过；
  `a17_checklist.json`：官方 A17-01..04 的 full_status 仍 not_run，仅分别标注 7A 子集（A17-01/02/04
  7A 子集 pass、A17-03 7A not_run）。7B 流/事件与 7C 提示/接管未运行。
- 关键：8 真 bundle（A10 full1 + A08 causal deployment_full7）与 2 fixture 明确区分；A05 不导出；
  列序/维度/MDF/阈值等号/平票/86项 Python↔JS 数值误差 1.776e-15；Node v24.15.0。
- Node 命令/日志：A18 重跑 parity CLI（写 A18 路径）、`probe_7a.mjs`、复制 deploy tests 到
  A18 路径的 Node test 31/31；`export_model.py --check` 16/16。未直接重跑 A17 pytest（会写 A17）。
- 全库 Python：1272 tests=1271 passed/1 failed，唯一仍是前批 A11 stale pin A18-B6-D01；deselect 后
  1271 passed。A18 第7批 7A 新增 12 tests。运行全库时 A17 测试重写 3 个内容完全相同的 A17 JSON
  与其 tmp 目录；tmp 已清理，A17 file_manifest 75/75 仍 OK（详见 summary 的范围说明）。
- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7a/run_batch7_7a_acceptance.py`
  → `reports/acceptance/A18_batch7_7a_round1/`。


## 第 7 批 7B（A18-B7B-R1）说明

- `A18_batch7_7b_round1/summary.md`：**7B-01…10 pass, 7B-11 not_run**。只证明 raw SMB1→decode→
  ingest 水位/箱→A08 candidate 的 shadow 主链；**完整 7B 未完成**（JS A09/A11 未移植，仅 Python
  injected-local 18/18，明确 not_end_to_end，不是端到端）；7C 未运行，无 takeover。
- 独立 probe：`experiments/A18/batch7_7b/independent_replay_7b.json`（75 decode summaries/hashes,
  225 accepted metadata, 75 boxes, 1 candidate, final snapshot）。`difference_audit.json`：
  first_any/time/feature/event 差异均 **null**，max_abs=0；candidate [5000,5700), available 5800,
  onset available 5100, score 0.6856902356902358，state change [50,57]。
- shadow stats `ledgerWrites=countWrites=promptWrites=audioCalls=0`；重复块 duplicate 不新增 boxes/
  candidates/计数；finalize 后状态护栏；未配置 processBlock 拒绝、配置后 read_only shadow，无 takeover 导出。
- A18 副本重跑：Node 51/51、A17 pytest 17、7B parity 29/29、local injection 18/18、7A parity 86/86。
  未在原目录重跑 A17（会写自己 evidence）。全库 **排除 tests/unit/A17**：1273 tests=1272 pass/1 fail
  （既有 A11 stale pin A18-B6-D01）。
- 7A 历史 manifest 追记：7B 合法改动 8 个原 7A manifest 文件；A18 7A 测试改用 7A 当时的
  75/75 成功 check log 保持 point-in-time，未改旧结论。


## 第 7 批 7C 与整体（A18-B7C-R1 / A18-B7-ALL-R1）说明

- `A18_batch7_7c_round1/summary.md`：7C-01…08 pass；**7C-09 blocked**（生产 takeover fail-closed），
  **7C-10 not_run**（JS A09/A11/A16 未移植），**7C-11 not_run**（真实设备/audio）。14 个 A16 decision
  Python↔JS 全字段 deep-equal、7C parity 23/23、mode 30/30（只有 testOnly 显式接管、rollback 到 shadow/
  closed；qualified_takeover_paths=[]；不把夹具当生产资格）。
- `A18_batch7_overall_round1/summary.md`：官方 A17-01 blocked、A17-02 pass（分层）、A17-03 blocked、A17-04 pass
  → **整体未通过** `overall_pass=false`。JS A09 修订/A11 分相/A16 reference-review-update 仍缺；
  短<800ms/低<20°/145°候选链未实现未测；production takeover 未开放。
- 回归：A18 7C 新 11 tests、A18 全部 126 tests 通过；非 A17 原目录 1294 tests=1293 pass/1 fail；
  A17 镜像 22 passed，合并覆盖 1316 tests=1315 pass/1 fail；唯一失败 A11旧pin A18-B6-D01。未在原目录
  重跑 A17（避免写其证据）。A00 integration记录/清单已被读取并复核。
- 第八批基线：`experiments/A00/batch7_integration/batch8_baseline_digest.v1.json` SHA
  `1f96240e…168e`；A18 21 个路径 SHA 重算 0 失配；在
  `A18_batch7_overall_round1/batch8_baseline_reference.v1.json` 保留完整摘要（输入/输出/模型/参数）。


## 第 7 批返修后动态复验（A18-B7-RETRY1-R1）

- R1 报告保留只读；本轮新建 `A18_batch7_retry1_round1/`。读取 Codex 第七批准核全文后，先以 `git archive HEAD`
  (70ed439) 隔离旧树运行 probes，确认 S1–S4/P2/P3 全部失败（与 reviewer probes 文件相同）；当前树同 probes 全修复。
- 本轮动态 `by_id`：S1–S4 pass、P2/P3 pass；A17-01 **blocked**（7A86/7B29/7C23/round2 33 局部全过，窄 JS A09/A11/A16 已有，
  但不是 single full chain，A00 candidate ready=false）；A17-02 **pass**；A17-03 **blocked**（400ms/15°/peak130<145
  三条合成边界候选 reachable true、W未变，但无 JS A13/video/完整链）；A17-04 **pass**。
- 关联：A16-02 **pass**（139 tests，P2/P3）；A11-P6 **pass**（69 tests、P6 specific1、旧 pin已删；A09 已 B7 但
  A11 snapshot 仍写 B6 → 4 文件 hash 不符、需 A11 刷新 snapshot）；A09-P4 **pass**（99 tests、pairing5、event_units2/groups1）；
  **A00-04 blocked**：candidate only ready=false/dispatch=false/no process_stream；GAP-02 仍开。
- 全库隔离复跑 **1362 passed /10 failed**：1 A00 old anchor +9 A18 R1 stale snapshot assertions（未改 R1 结果）。
  `test_summary.json` 详细列 nodeids；不报全绿。分级矩阵：synthetic / local-only / raw input replay / complete chain blocked / real device not_run。
