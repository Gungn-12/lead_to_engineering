# A00 · 第 7 批集成记录（7C + 整体验收复核，无秤）

| 项 | 值 |
|---|---|
| 集成标识 | `A00-B7-I1`（第 7 批无秤最终集成复核；不是 A18 独立验收） |
| 日期 | 2026-12-21（Asia/Shanghai） |
| 状态 | **7C 的 Node 提示/回退可复测；整体验收未完成**。Python 全库 **1295 tests / 1294 passed / 1 failed**，唯一失败仍是 A11-B5 测试 pin `A09-B5-R1`（实得 `A09-B6-R1`，A18-B6-D01，owner A11）；排除后 **1294 passed / 1 deselected**。A18 尚无 7C 验收；JS 全链仍缺 A09/A11/A16 reference 等。 |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`；未改 `contracts/v1/` |
| A17 三轮 | `A17-B7A-R1` / `A17-B7B-R1` / **`A17-B7C-R1`**（当前） |
| 上游 | A16 `A16-B6-R2` / `A16-CFG-B6-R2`（7C 阈值来源）；A09 `A09-B6-R1`；A10 `A10-B5-R1`；A08 `A08-B3-R1`；A07 `A07-B5-R1`；A05 无端侧冻结模型 |
| 环境 | Python 3.13.9、numpy 2.3.5、scikit-learn 1.7.2、joblib 1.5.2、jsonschema 4.25.0、pytest 8.4.2；Node **v24.15.0**（darwin-arm64，无 npm 依赖）；**无新增依赖**；`vqf` 仍不可用；未联网/未安装/未服务 |
| 范围 | **无秤、未接 A19**；没有 `smartmuscle` 秤模块、没有 scale/support/weight 输入；不改原 App、不改其他角色业务代码 |
| 证据 | `experiments/A00/batch7_integration/`；合成固定输入/固定模型 + 真实本地 Python/Node 对照；无真机/真实浏览器/真实视频/独立实测 |

**核心判断：7A 模型/推理与 7B 影子候选闭包可复测，7B 完整链（JS A09/A11）和 7C
生产接管未开放；7C 提示层、音频去重、显式 testOnly 接管/回退自测通过；A18 7C
及 A17 整体独立验收未交付。因此不能宣布“第 7 批整体验收通过”。**

## 1. 版本、输入与交付

### 1.1 A17 三轮 / 配置（真实文件 SHA-256）

| 轮次/版本 | 内容 | 配置 & SHA |
|---|---|---|
| `A17-B7A-R1` | 8 个真实 bundle（A10 full 1 + A08 causal deployment_full 7）、2 个 fixture（fixture=true，deployable=false）；Node 推理/Python↔JS 7A；A05 不导出 | `configs/A17/7a.config.json` `269ab242…e110` |
| `A17-B7B-R1` | SMB1 decode/ingest 水位/50 箱 warmup/A08 causal streaming/ShadowSession/routePaths；缺 JS A09/A11 | `configs/A17/7b.config.json` `fac7275d…9903` |
| `A17-B7C-R1` | A16 `decide_feedback` JS port、`PromptLedger`、`AudioPromptScheduler`、`RuntimeModeController` closed/shadow/takeover/rollback；**production takeover remain closed** | `configs/A17/7c.config.json` `57f05cf3…b7cc` |
| 阈值上游 | A16 `coaching.v1.json` | `a01aa629…773a` |

当前 `experiments/A17/7c/file_manifest_7c.sha256` **137/137 OK**（A17 当前清单）。
7A/7B 的旧清单是当时快照：后轮修改共享的 `deployment/src/index.mjs`、
`docs/modules/A17.md` 等后再验证，分别有 8/7 条不再匹配；这是预期历史差异，
不是篡改。**当前以 7C 清单为准**。

### 1.2 输入/模型/输出版本摘要（供第八批对比）

完整机读：`experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`。
它只保存摘要、不代替源文件；没有新性能结论。

| 类别 | 摘要 |
|---|---|
| 契约 | `1.0.0`；INTERFACES `cb114e0f…4246`，OBJECT_DICTIONARY `70e7e2c0…55f0`，VERSIONING `6eebacf1…1e9a`，mdf_profiles `9299ade2…7f71`，contract.schema `7b1a0193…d9cc`，runtime_envelope `57e818e3…0166`；`contracts/v1` 7 文件树摘要 `6e89f8ca…e2c3` |
| 固定输入 | `fixed_replay_input.v1.json` `2de1a327…89d1`（A02 block/A08 55箱/A07+A10 样本引用）；`python_expected_outputs.v1.json` `0bb338be…0a11`；`frozen_source_models.v1.json` `1e040131…4575` |
| 源模型 | 7 族 **546 权重+546 卡**全 SHA 匹配；21 真实部署备用 +147 真实因果流 +147 离线前瞻 +231 离线研究；测试夹具单列 |
| A17 bundle | `models/bundles/bundle_index.json` `eda6dac6…c736`；bundle_count **8**、fixture_count **2**；A05 不导出（无冻结端侧模型）；每 bundle 的 manifest/forest SHA 在 baseline 的 `models.exported_bundles`、`models.bundle_index` 中 |
| 输出摘要 | 7A parity `2116790f…ab6a`；7B parity `9a0df138…9336`；7C parity `1475ae58…aa0`；7C mode `77356b62…c742`；Python all `fc55e829…aab`；Python 去 stale `94f9f4e5…0947` |
| 当前 A17 清单 | `file_manifest_7c.sha256` `9b36d1a3…04fc`；`w_unchanged_7c` `dee641fe…582a` |
| no-scale | `a19_included=false` / `scale_input_present=false`；无 A19 输入/模块/依赖 |

## 2. 实际测试与逐项核对

命令均从 E 执行、Python 均 `PYTHONDONTWRITEBYTECODE=1 python3 -B`、pytest 均
`-p no:cacheprovider`。产物在 `experiments/A00/batch7_integration/`。

| 执行 | 实测结果 | 证据 |
|---|---|---|
| 全库 Python 原样 | **1295 tests, 1294 passed, 1 failed**, 36.93 s；唯一 fail 为 A11 旧 pin | `pytest_all.log`, `test_results_all.xml` |
| 排除该条 | **1294 passed, 1 deselected**, 37.11 s exit0 | `pytest_all_excluding_a11_stale.log/xml` |
| A17 Python | **22 passed** | `pytest_a17.log`, `test_results_a17.xml` |
| Node 全测 | **65 tests / 65 pass / 0 fail**（v24.15.0） | `node_tests.log` |
| 7A Python↔JS | **86/86**，最大浮点差 `1.7763568394002505e-15`，first_divergence null | `rerun_7a_parity.json/.log` |
| 7B 原始 SMB1→影子候选 | **29/29**，max_abs_diff 0.0，first_divergence null | `rerun_7b_parity.json/.log` |
| 7C `decide_feedback`/账本/音频 | **23/23**，14 个 A16 fixed decision 全字段对照，first_divergence null | `rerun_7c_parity.json/.log` |
| 7C 模式状态机 | **30/30**，first_failure null | `rerun_7c_mode.json/.log` |
| A17 导出/清单 | `deployment/export_model.py --check` **16/16**；7C manifest 137/137 | `export_check.log`, `A17_7c_manifest_check.log` |
| A00 审计 | `integration_audit.json`: `scope_checks_ok=true`, `full_suite_ok=false`, `all_ok=false`；18 个范围 checks 全 true | `integration_audit.log/.json` |
| 第7批准备复核 | `verify_batch7_prepare.py` 13/13；预处理 manifest 未改 | 上轮 `experiments/A00/batch7_prepare/verification_result.v1.json` |
| 无秤链复核 | `no_scale_chain_audit.json`: `full_no_scale_chain_complete=false`；18 入口全在 | `no_scale_chain_audit.json` |
| 重跑保护 | 7B/7C parity CLI 在临时副本中重跑，输出写回 A00 目录，未改 A17 既有结果 | 命令行见 §5；临时副本已删 |

### 2.1 7B 影子实测（Python/JS 对照）

`rerun_7b_node.json`: raw SMB1 **75 行** → 75 步 accepted、75 boxes、
**1 candidate**；`ledgerWrites=0`, `countWrites=0`, `promptWrites=0`,
`audioCalls=0`；`read_only=true`、`runtime_mode=shadow`；final `finalized`,
`coverage_complete=true`, `watermark_ms=7500`。29/29 的维度含 decode、ingest、
boxes、candidate、final snapshot；`first_divergence=null`、max_abs_diff 0。
**JS 只到 A08 candidate**；A09 RepetitionLedger/revision 与 A11 phase 是
Python-only（`rerun_7b_parity.json.not_in_js_scope`）；不是完整事件/计次链。

### 2.2 7C：提示抑制、音频去重、历史和回退

- `rerun_7c_parity.json` 23/23：14 个固定 A16 decision（priority select、
  duplicate、cool-down suppressed、cooldown fallback、冻结 suspected_merge、
  pending、invalid、quality 阈值、message_id）全字段 deep-equal；另 5 个
  ledger/history 检查、4 个 audio speak-once 检查全通过。
- `rerun_7c_mode.json` 30/30，`production_qualified_paths=[]`，生产
  `requestTakeover` 被 `A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH` 拒绝；无 qualification
  覆盖绕过。`testOnlyHarness=true` 下显式接管能进，旧会话只读、legacy writer
  不调用；**rollback 返回原 shadow、回退后 outlet 不再调用、旧会话仍可读、
  shadow→closed、closed 时 rollback 抛错、再接管仍需 explicit** 全部检查 true。
- 结论：**7C 提示/抑制/回退层测试通过；只有 testOnly 状态机验证了接管，生产
  接管仍关闭**。未移植 JS A09/A11/A16 reference/review/update，没有真实 audio、
  真机、浏览器/WebView。

### 2.3 原 App（W）未改

A00 复核 A17 的只读 5 文件：`filters.js`, `engine.js`, `camera.js`,
`index.src.html`, `smartmuscle-protocol.js` 的当前 SHA-256 全部等于 7A 审计
`w_unchanged_7c.json.sha256_7a`；`all_unchanged=true`。两个提案 patch
（shadow wiring / prompt takeover wiring）仍 `applied=false`，dry-run exit0。
原 App 没有应用补丁或写入。未做全 W 126 文件的逐文件基线对比；只能确认
A17 审计的 5 个 studio 核心文件及 git status 未显示该目录改动。

### 2.4 全部无秤模块与 A18 验收状态

- 第 6 批 `algorithm_inventory.json` 的 **18/18** 算法入口仍解析（01–18），
  无 `smartmuscle` 秤模块，无 A19 输入；全部 Python 模块可由现有 1295 测试
  回归（排除已知 A11 pin）。
- A18：**7A 10/10 pass**；**7B 10 pass / 0 fail / 0 blocked / 1 not_run**，
  `full_7b_complete=false`（JS A09/A11 未移植，7C 尚未运行）；
  `reports/acceptance/A18_batch7_7c_round1` **不存在**，A18 7C/整体验收未交付。
  A18 7A/7B 均把 A11-B6-D01 记为 prior known issue。
- 全链分界：Python 侧18个算法有实现/测试；JS 侧 7A 推理、7B 到候选、
  7C 单点提示/模式可测；**无 JS A09/A11、无 JS A16 reference/review/update、
  无 W 接线、无 production takeover**，因此 `full_no_scale_chain_complete=false`。

## 3. 首个分歧与待返修人

- **首个/唯一可执行回归分歧 = A11 旧版本 pin（owner A11，高，仍开）**：
  `tests/unit/A11/test_a11_batch5_integration.py:83-84` 仍要求
  `A09_VERSION == "A09-B5-R1"`，实得 `A09-B6-R1`。这是 A09-B6 对 A15
  回执正常升版后的陈旧断言，不是功能回归；排除后 1294 passed。**A11 需刷新
  pin 或断言能力**，A00 不改 A11。证据：`pytest_all.log`、A18-B6-D01。
- **整体验收的第一阻塞 = JS 全链缺口（owner A17，高）**：7B 已明确
  `7B-11 not_run`，JS A09 RepetitionLedger/修订、A11 phase、A16
  reference/review/update 未移植；7A/7B/7C 只有 shadow/testOnly 的模块链，
  没有可信 production takeover。`qualified_takeover_paths=[]` 必须保持。
- **A18 7C/整体独立验收未交（owner A18）**：不是代码失败，是验收尚未被执行；
  没有 `reports/acceptance/A18_batch7_7c_round1`。不能写成通过。
- **既有未完成（不由本轮关闭）**：A15-B6-GAP-01/02（A09/A15）、A05 无冻结
  端侧模型（A05/A17）、A06 官方 vqf 未装、A11 完整四阶段无独立标签、A16 真实
  MDC、A10/A17 真机/端侧、A00 runtime `ModuleBinding` 无接线。A17 的真实
  audio/浏览器/设备、WebView、延迟/内存/热也未验证。
- **A17 7A/7B 历史 manifest 与当前不同**：只作为历史记录；当前用 7C 137/137
  清单，不将旧清单失配误报篡改（后轮共享文件有意更新）。

## 4. 已保留给第八批的基线

`batch8_baseline_digest.v1.json` 记录：

- 契约 6 关键文件 SHA + `contracts/v1` 树摘要；
- 固定回放输入、Python 期望、源模型清单、依赖状态四份输入及 SHA；
- A17 7a/7b/7c + A16 阈值来源四份配置及 SHA，A17 configs 树摘要；
- 8 真 bundle + 2 fixture 索引、每 bundle manifest/forest SHA、源模型 546
  的统计与验证摘要、A05 unavailable；
- 当前 7A/7B/7C/模式输出、Node/Python 日志、A17 7C manifest 与 W 哈希 / no-scale
  audit / integration audit 的 SHA。

基线性质：**无秤第7批快照**；不是 A19 接入，不是新验收。第八批若挂载 A19，
应关闭 A19 插件后对这些摘要得到相同主结果。`a19_included=false`、
`scale_input_present=false`。

## 5. 复现命令（从 E）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q \
  --junitxml=experiments/A00/batch7_integration/test_results_all.xml
# 1295 tests / 1294 passed / 1 failed；唯一 fail 是 A11 旧 pin

PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q \
  --deselect tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route \
  --junitxml=experiments/A00/batch7_integration/test_results_all_excluding_a11_stale.xml
# 1294 passed / 1 deselected exit0

PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider \
  tests/unit/A17/ -q --junitxml=experiments/A00/batch7_integration/test_results_a17.xml
# 22 passed

node --test deployment/tests/*.test.mjs
# 65/65 pass

node deployment/cli/run_parity_7a.mjs --out experiments/A00/batch7_integration/rerun_7a_parity.json
# 86/86

# 7B/7C CLI 默认会写 experiments/A17；A00 在临时副本中把 --out/OUT_REL 改到
# experiments/A00/batch7_integration/ 后重跑，原 A17 文件不覆盖：
#   7B 29/29、7C 23/23、7C mode 30/30
# 结果文件：rerun_7b_parity.json, rerun_7b_node.json,
#           rerun_7c_parity.json, rerun_7c_node.json, rerun_7c_mode.json

PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --check
# 16/16 ok

shasum -a 256 -c experiments/A17/7c/file_manifest_7c.sha256
# 137/137 OK

PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_integration/integration_audit.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_integration/no_scale_chain_audit.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_integration/build_batch8_baseline.py
```

注：`integration_audit.py` 为记录实测而始终 exit0；**须读 JSON 的
`all_ok=false` / `full_suite_ok=false`**，不能把 exit0 当绿灯。脚本写入本 A00
目录，未写 A17/A11/A18 等角色文件。所有临时 Node 副本在 /tmp 后删除；无
`__pycache__`/`.pytest_cache`。

## 6. 待办

1. A11 修旧 `A09-B5-R1` pin；全库恢复 1295/1295 后，才可报告 Python 全绿。
2. A17 后续（若不是本轮范围则显式保留缺口）：JS A09 修订、A11 phase、
   A16 reference/review/update 及端到端 outlet → 才能申请 production
   takeover；当前 `qualified_takeover_paths=[]` 不可放宽。
3. A18 执行 7C/整体独立验收，并把 `7B-11 not_run` 与 JS 缺口按同编号闭环。
4. A05 无冻结端侧模型、A06 vqf、A15 GAP-01/02、真实设备/视频/MDC/A00 runtime
   仍未完成，不能在本报告里当已通过。
5. 第八批只在基线摘要上追加 A19 插件，不改 A00 无秤主结果；关闭插件应恢复
   同一摘要。
