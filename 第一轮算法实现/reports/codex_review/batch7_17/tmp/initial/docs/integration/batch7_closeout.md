# A00 · 第 7 批收尾记录（A18 复验后，A00-B7-CLOSE-1）

| 项 | 值 |
|---|---|
| 收尾标识 | `A00-B7-CLOSE-1`；依据 **A18-B7-ALL-R1 / A18-RULES-B7-ALL-R1** 复验结论 |
| 日期 | 2026-12-21（Asia/Shanghai） |
| 结论 | **未通过整体验收（`overall_decision=blocked_not_all_passed`, `overall_pass=false`）**。A18 的正式四项 A17-01…04 = **2 pass / 0 fail / 2 blocked**；A00 不得把第7批整体标记通过。 |
| 契约/末版 | contract `1.0.0` / `A00-FREEZE-B1-R2`；A17 末版 `A17-B7C-R1`；A18 总验收 `A18-B7-ALL-R1` |
| 范围 | 无秤（no-scale）；`a19_included=false`、`scale_input_present=false`；未接 A19 |
| 复核方式 | 读取 A18 7C/整体结果及基线引用，当前全库 Python 再跑；不代改 A17/A11/A18 或其他角色业务代码 |

本记录**不覆盖** `batch7_integration.md`（它是 A18 复验前的时间点记录）；本文件是
A18 7C/整体复验后的收尾结论。A18 结果路径：
`reports/acceptance/A18_batch7_overall_round1/` 与 `reports/acceptance/A18_batch7_7c_round1/`。
`experiments/A00/batch7_integration/file_manifest.sha256` 是 19:16 的 pre-closeout
清单；收尾追加文档后它是历史快照（README/日志/交接等不再匹配），当前 A00 文件
清单以 `experiments/A00/batch7_closeout/file_manifest.sha256` 为准。此追加不改
A18 复验的 `batch8_baseline_digest.v1.json` 或其它 baseline 引用。

## 1. 返修人先行（不得标记通过）

| 优先级 | 返修人 | 未通过/禁用项 | 当前证据 |
|---|---|---|---|
| 1 | **A11** | `A18-B6-D01`：`tests/unit/A11/test_a11_batch5_integration.py:83-84` 仍 pin `A09-B5-R1`，实得 `A09-B6-R1`。是陈旧版本断言、非业务回归，但全库仍 **1 failed**。 | `reports/acceptance/A18_batch7_overall_round1/minimal_failure_examples.json`；A00 全库重跑见 §3 |
| 2 | **A17** | `OVERALL-B7-JS-FULL-CHAIN`（阻塞 A17-01）：JS A09 RepetitionLedger/修订、A11 phases、A16 reference/review/update 未移植；7A/7B/7C 是分层、影子、testOnly，不是同一固定向量的端到端链。 | A18 `official_checklist.A17-01.status=blocked`；7B-11、7C-10 `not_run` |
| 3 | **A17** | `OVERALL-B7-A17-03`（阻塞 A17-03）：短于 800ms、低于 20°候选及 145°视觉候选的过滤链无实现/测试证据（W 只读未改）。 | A18 `official_checklist.A17-03.status=blocked` |
| 4 | **A17** | `OVERALL-B7-PRODUCTION-TAKEOVER`：生产 takeover 未开放；`qualified_takeover_paths=[]`。**testOnly 接管不能作为生产资格**。 | A18 7C-09 blocked；7C mode 30/30 仅 testOnly harness |
| 5 | **A05/A06/A15/A16/A00 等** | `CARRYOVER-7`：A05 无 deployable streaming model；A06 vqf 缺失；A15-B6-GAP-01/02；A16 真 MDC；A00 runtime ModuleBinding；A19 未接。 | A18 blockers；非本轮新增 |

**没有发现新的确定数值/接口第一分歧**：A18 记录 round parities 全 `first_divergence=null`
（7A 86/86、7B 29/29、7C 23/23），`first_divergence=null`。但 **“无第一分歧”不等于通过**：
A17-01/A17-03 和 7B/7C 的 not_run 是未实现/未运行的阻塞，整体仍是
`blocked_not_all_passed`；另有 A11 的确定性 stale test fail。A00 判 **not passed**。

## 2. A18 复验通过的有限范围（只报已通过部分）

- **7A（10/10 pass）**：8 个真实 bundle（A10 full 1 + A08 causal deployment_full 7）
  +2 个明确 fixture；特征列序/维度、MDF 兼容拒绝、阈值等号/相邻 float32、平票、
  缺通道/错列序/截断拒绝；Python↔JS 7A parity **86/86**，first_divergence=null。
  7A model/W/A10-A08 特征/概率/类别有独立 A18 证据。
- **7B（10 pass / 0 fail / 0 blocked / 1 not_run）**：固定 raw SMB1 → decode →
  ingest 水位 → A08 causal streaming boxes → candidate 的**只读影子**范围
  29/29；75 行/75 箱/1 candidate，ledger/count/prompt/audio writes 全0。
  **7B-11 未运行**：JS A09 ledger/修订与 A11 phase 未移植，所以不能称完整事件链。
- **7C（8 pass / 0 fail / 1 blocked / 2 not_run）**：14 个固定 A16 decision
  Python↔JS 全字段 deep-equal；PromptLedger 抑制/优先级/冷却/重复/历史、
  Audio speak-once；testOnly 显式接管/回退状态机 30/30。**7C-09 blocked
  （production takeover 关闭）、7C-10/11 not_run；不是生产完整链**。
- **A17 官方四项**：**A17-02 pass、A17-04 pass**；A17-01/A17-03 blocked。
  A17-02 = 阈值等号/相邻浮点/平票/缺通道/错列序/截断、失败回退/无重复提示；
  A17-04 = 三轮各附 Node 版本/命令/输出、错配 MDF 拒绝、局部注入不能启用接管。
- **W 未改**：A18 确认 5 个 W studio 核心文件 hash 同 7A；两份提案 patch
  dry-run exit0、未应用；W 仍只读。**未做真实 audio/设备/浏览器/视频/时延/
  内存/热**，这些仍然未验证。
- **无秤范围现状**：18 个算法条目、51/51 callable 入口在；16 个 smartmuscle
  子包；无 scale/support/A19 模块；A19 未接。**`full_no_scale_chain_complete=false`**，
  因为 JS A09/A11/A16 全链未闭合；Python 侧测得到不等于端到端完整。

## 3. A00 实测（收尾再跑）

命令从 E 执行，`PYTHONDONTWRITEBYTECODE=1 python3 -B`，pytest
`-p no:cacheprovider`。证据目录 `experiments/A00/batch7_closeout/`。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q \
  --junitxml=experiments/A00/batch7_closeout/test_results_all.xml
# 1316 tests / 1315 passed / 1 failed / 0 skipped, 42.06 s
# 唯一失败：A11 stale pin A18-B6-D01

PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q \
  --deselect tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route \
  --junitxml=experiments/A00/batch7_closeout/test_results_all_excluding_a11_stale.xml
# 1315 passed / 1 deselected, 40.21 s, exit0

PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_closeout/closeout_audit.py
# all_checks_ok=true（这是“收尾材料一致且A18判未通过”的记录，不是验收通过）
```

| 复核 | 实际 |
|---|---|
| A00 全库原样 | **1316 tests / 1315 passed / 1 failed**（42.06 s）；唯一失败 A11 旧 pin（节点 `tests.unit.A11.test_a11_batch5_integration::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route`） |
| 排除 A11 旧 pin | **1315 passed / 1 deselected**（40.21 s）exit0 |
| A18 汇总 | `overall_pass=false`; `overall_decision=blocked_not_all_passed`; official 4项=2 pass/0 fail/2 blocked；7A 10/10；7B 10 pass/0 fail/0 blocked/1 not_run；7C 8 pass/0 fail/1 blocked/2 not_run |
| A18 合并覆盖（A18 记录） | 1316 tests=1315 pass/1 fail（1293 passed 非A17 +22 A17 mirror；非单命令）；A18 全部 126 passed；Node65、7A86、7B29、7C23、mode30、local injection18 |
| A18 验收 manifest | `experiments/A18/batch7_overall/file_manifest.sha256` 161条 `shasum -c` rc0 |
| A00 收尾审计 | `closeout_audit.json`: `all_checks_ok=true`, `verdict.mark_pass=false`, `overall_pass=false` |

说明：A00 的 `all_checks_ok=true` 只表示“A18 判定已被正确读取、与快照/测试一致，
且没有把它错写成通过”；**不是** `overall_pass`。整体结论字段是
`verdict.overall_pass=false`。

## 4. 无秤快照：实际路径与摘要

**主快照（输入+输出+模型+参数+契约 SHA 的机读总索引）**：

- 相对路径 `experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`；
  绝对路径 `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现/experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`
- SHA-256 **`1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e`**
- A18 复验：`reports/acceptance/A18_batch7_overall_round1/batch8_baseline_reference.v1.json`
  `source_sha256` 同上；`validated_path_refs=21`，`missing=[]`，`mismatched=[]`，
  `all_refs_ok=true`。A18 `batch7_overall_result.json` 的
  `batch8_digest_digest_sha` 相同。
- A18 同时把完整 digest 嵌入
  `reports/acceptance/A18_batch7_overall_round1/batch7_overall_result.json` 的
  `batch8_baseline.digest`，并在 `batch8_baseline_reference.v1.json` 另存。

关键锚点（均已在该 baseline 中逐路径 SHA 验证）：

| 类别 | 实际路径 | SHA-256 |
|---|---|---|
| 固定回放输入 | `experiments/A00/batch7_prepare/fixed_replay_input.v1.json` | `2de1a327644a59836459bd6934f0e543a1f1c4e23e4a3f040cfa6370842589d1` |
| Python 期望 | `experiments/A00/batch7_prepare/python_expected_outputs.v1.json` | `0bb338be86c135896443c362e0d786538b386458c44a85913f78988add410a11` |
| 源模型清单 | `experiments/A00/batch7_prepare/frozen_source_models.v1.json` | `1e0401317d8758f8d996904e9de6d703cf1eab9072ac5d4080834de2d3ed4575` |
| A17 bundle 索引 | `models/bundles/bundle_index.json` | `eda6dac6e57774ef41b713cbb37bf03df925a08e29e4753995249cfa0b85c736` |
| A17 当前 manifest | `experiments/A17/7c/file_manifest_7c.sha256` | `9b36d1a321ce6f2dfee0f219de3f0815a198a68fa5053e79faf1819c25d504fc` |
| no-scale 审计 | `experiments/A00/batch7_integration/no_scale_chain_audit.json` | `804236e7d3925ccc119bd754417c1f705334f77d354b137c281dad2e400274ed` |
| 契约 | `contracts/v1/INTERFACES.md` | `cb114e0f801e0cdbc5b241fb6568e0f03cae5d51fb9e75dedf412103f3134246` |
| 契约 MDF | `contracts/v1/mdf_profiles.json` | `9299ade24c20f0b9581e20611191fe190412fd565b679a02de8c1c27342f7d71` |

快照内容：契约文件及树摘要；固定输入/Python 期望/源模型清单；A17 7a/7b/7c
与 A16 阈值配置 SHA；8 真 bundle +2 fixture 的 manifest/forest SHA；7A/7B/7C/
mode 输出与日志；A17 7C manifest；W 未改记录与 no-scale/integration 审计。
`a19_included=false`、`scale_input_present=false`。**完整整体验收仍不通过**；
该快照是后续第八批比较用的“无秤基线”，不是通过证书，也不应被改动以迎合验收。

## 5. 交付与边界

- 新证据：`experiments/A00/batch7_closeout/{closeout_audit.py,closeout_audit.json,closeout_audit.log,test_results_all.xml,test_results_all_excluding_a11_stale.xml,pytest_all.log,pytest_all_excluding_a11_stale.log}`。
- 读源：`reports/acceptance/A18_batch7_7c_round1/` 与
  `reports/acceptance/A18_batch7_overall_round1/`；A00 不改这些文件。
- A00 未改其他角色业务代码、未改 A17 三轮交付、未改 A19（不接），未联网/
  安装/服务。此收尾不消除 `A18-B6-D01`、A17 阻塞或任何 carryover；只将
  **通过范围、禁用能力与快照路径/摘要**记清，并明确 **not passed**。

## 6. 收尾剩余

1. A11 更新 stale `A09-B5-R1` pin；修后需重跑并重新申请 A18 终验确认。
2. A17 补 JS A09/A11/A16（A17-01）、候选过滤链（A17-03）、生产接管资格
   （在实现+端到端验收前继续 `qualified_takeover_paths=[]`）。
3. A18 已给 `blocked_not_all_passed`；未闭合前不得将 7A/7B/7C 的局部 pass、
   testOnly 接管或 local injection 宣称为第 7 批整体通过。
4. 真实音视频/设备/浏览器/时延等与 A05/A06/A15/A16 的 carryover 继续保留；
   A19 按指示未接，仅第八批另接。
