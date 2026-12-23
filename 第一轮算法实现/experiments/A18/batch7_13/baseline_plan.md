# A18 第七批历史失败 · 版本化基线方案（batch7_13，只提案）

> **状态：只读审计后的建议稿，不是放行，不是正式 A18 复验，不生成/修改验收报告、预期或黄金。**
> 生成依据：`experiments/A18/batch7_13/historical_matrix.json` 与本目录独立探针。
> 本轮实际 8 个历史失败保持原红；不把“归因成功”写成“原测试通过”。

## 1. 结论先行

1. **H-1..H-8 八项全部复现；本轮无新增失败**（本轮与上轮失败集合逐 nodeid 相同）。
2. 七项属**旧版本/旧断言的基线漂移**；原测试断言保持不动，不能宣称已经修复：
   - H-1：A16 从 B6-R2 → B7FIX-R5 的 4 个 prepare 锚点字段；
   - H-3：旧 A18 fixture 还写 A09-B5-R1/B6-R1，当前 B7-R5；A11 当前版本系列测试已过；
   - H-4/H-5/H-7：7C-01 仅 A16 配置/anchor 三字段变，6 个阈值相等、接管清单为空，7C 汇总与 overall 传播到 7/1/1/2；
   - H-6：篡改注入仍检出，但旧 `fail==1` 计数假设被原 7C-01 基线失败破坏；失败集合差集为 `{7C-02}`、保留 `{7C-01}`；
   - H-8：独立重算 21 个引用，20 同 1 异，只 `configs/A16/coaching.v1.json` 哈希从 `a01aa629…` 到 `12821412…`；
3. **H-2 不能认定关闭**：旧 A18 探针没有把 A15 的修订叶 `rep-L1 revision 2` 投到 A09，才以 `member_revision_mismatch` 拒绝，并把状态变 `not_reproduced`。
   本轮独立把修订叶投给 A09 后：
   - `ingest_candidates`：`event_units=3 → bilateral_groups=0`，旧组 `bil-bg-a15-72d584b4…` 被 `superseded_group_ids` 撤销；
   - 增量 `ingest_pairing_receipts(revised.new_receipts)`：`event_units=2, bilateral_groups=1`，active group `rep-L1(rev2)+rep-R2(rev1)`；
   - 从 A15 完整 snapshot 的 2 张 receipts 做 `replan_pairing_receipts`：`event_units=2, groups=1` 同样成立；再投旧 receipt 不复活旧组，`changed=false`；
   - 这只能作为**提出修正探针**，需 A09、A15 独立确认同一账本/修订顺序和版本化决定；**不能自动刷新 GAP-01 的旧 expected**。

## 2. 旧版不可变基线（不得重写，不得自动更新）

下列原件继续只读，旧标识、旧值和旧哈希保留（快照见 `input_sha256_before.json`）：

| 基线 | SHA-256（本轮开工前） | 处置 |
|---|---|---|
| `experiments/A00/batch7_prepare/python_expected_outputs.v1.json` | `0bb338be…410a11` | 保留 v1 旧锚；新建版本必须是另名的新文件，禁止改 v1 |
| `tests/fixtures/acceptance/batch7_7c/expected.v1.json` | `8d83f094…0a8067` | 保留旧 7C 预期与旧 `a16_config_sha256` |
| `tests/fixtures/acceptance/batch6/expected.v1.json` | `a6a2898c…368389` | 保留历史 GAP-01/GAP-02 和旧实际版本语义 |
| `experiments/A00/batch7_integration/batch8_baseline_digest.v1.json` | `1f96240e…618e` | 不得原地刷新 21 引用摘要；另开 v2/批次号 |

- 旧的 failure/status、旧报告、Codex 留档、原 pytest 日志均不改；
- 任何历史 acceptance 的输入必须引用旧哈希/版本，不得用当前输出回填；
- **禁止**“跑一遍把实际值写入 expected”式自动刷新；禁止跑正式 A18 报告生成、不得签放行。

## 3. 拟议新版本输入出处与审批条件（本轮不创建新 expected）

### 3.1 H-1 / H-8：A16 版本化锚点

- 目标：为未来新 acceptance 生成独立版本号的新 prepare/anchor 和 batch8 digest（建议名如 `…batch7_13proposal`/新 v2，**尚未发布**）。
- 允许的输入出处（只可读，需 A16 确认）：
  - `experiments/A16/round2/round2_integration_evidence.json`：当前 sha `00f5df8b…c2c606`；
  - `configs/A16/coaching.v1.json`：当前 sha `12821412…534d18`，`config_version= A16-CFG-B7FIX-R5`，`algorithm_version=A16-B7FIX-R5`；
  - A16 对“从 B6-R2 到 B7FIX-R5”的版本说明；A00 的 prepare 锚点。
- 需先有：A16 正式确认当前版本/配置为权威；A00 以**新版本编号**签发新 anchor/baseline；A18 独立核验。
- 不可由 A18 根据当前输出自签；旧 expected 里 4 个旧值及其失败记录必须继续可追溯。
- 在新 approval 前，H-1/H-8 继续按旧红状态保留。

### 3.2 H-4/H-5/H-7：7C-01 版本字段与汇总

- 现况（当轮实测）：7C `total11/pass7/fail1/blocked1/not_run2`；失败 `7C-01`；整体 `round_summaries['7C']` 同值传播。
- 独立字段差：只 `a16_config_sha256`、`a16_config_version`、`a16_algorithm_version` 三字段；
  `thresholds_equal_a16=true`，6 阈值逐项相等（0.6、8000、1、15、25、0.8），`qualified_takeover_paths=[]`。
- 输入出处：A16 version ledger/config（上述 sha）、A17-B7C-R1 的 7C 交付版本、A18 本轮 `h45_7c_audit.json`。
- 审批：A16 先确认；A18 在新的**版本化** expected 中登记新版本；A00 知会。7C 汇总为新版本输入，不得用本轮改动旧 expected。
- 保留：7C-01 原红、7C-09 blocked、7C-10/11 not_run 不动；不把 7C-01 归因写成该测试已通过。

### 3.3 H-2：GAP-01 不是刷新旧 expected，而是重做证据

- 旧探针缺陷：未投递 revision 2 叶；判定只看 `"member_already_grouped" in rejected`，新原因 `member_revision_mismatch` 触发 `not_reproduced`。这是一条**探针盲点**。
- 方案：A18 另存一个**新场景版本**（例如 v2 探针），强制先投出修订叶，再比较：
  - 默认 + 增量 `ingest_pairing_receipts(new_receipts)`；或
  - 原子全量 `replan_pairing_receipts(snapshot.finalized_receipts)`；
  - 记录旧组 superseded、新组 active、旧 receipt 再投不改/被拒。
- **需 A09/A15 独立确认**“修订叶投递→旧组撤销→新组生效→修订顺序/旧版本拒绝”同一账本链；在此之前 GAP-01 仍 `blocked`，不得因 corrected probe 通过就改旧 expected 为 closed 或 not_reproduced。GAP-02 原 `open` 保留。

### 3.4 H-3：版本史分离

- 旧事实：`A18-B6-D01` `expected_by_test=A09-B5-R1`、历史 `actual=A09-B6-R1`、`source_lines=[]`；当前 A09=`A09-B7-R5`。
- A11 当前测试已用 `_assert_version_series`（正则系列）并非单 patch pin；本轮独立单测通过（exit0）。不得改写旧事实为当前版本。
- 新版本基线应存：历史事实、旧 fixture、当前版本系列匹配、A11 当前测试结果四条分栏；旧 `expected_by_test` 原值保留。

## 4. 反例与篡改检出要求（下一代验收门槛）

1. 原基线与注入**存在独立版本号/独立文件**；不得原地修改；输入文件前后 SHA-256 进入 manifest。
2. **集合差集检验**：注入 `7C-02.decision_deep_equal_count=0` 必须新增 `7C-02`，且**保留 7C-01 基线失败**；不得仅断言 `summary.fail==1`。
   本轮基线 failure set `{7C-01}` → 注入后 `{7C-01,7C-02}`，added `{7C-02}`, removed `[]`, retained `{7C-01}`。
3. 每个新版本至少有一次“未注入 vs 注入”的 in-memory 对照；期望/实际、首差路径、失败集差集都留档。注入只在内存 copy，不写源 expected。
4. **不得用当前输出自身作为通过标准**：新 expected 必须由批准的上游版本、独立人工算例/固定夹具或外部权威记录生成；结果不可反过来写 golden。
5. 新版本可检出的旧靶点：S1–S4/P2/P3（若仍适用）、H-1 四字段、H-4 汇总、H-6 集合差集、H-8 21 refs；旧版本身不得被覆盖。
6. 先审阅副作用；会产生旧目录写入的测试只在 D 内最小隔离副本跑，或改用只读探针。禁止全库/正式验收生成器。
7. 通过审批前：8 个旧失败继续失败；各条保留 `still_missing`；A18 不签“通过/放行”。

## 5. 不可自动更新项（总表）

- 旧 `expected.v1.json`（batch6、batch7_7c）与旧 A00 `python_expected_outputs.v1.json`；
- 旧 `batch8_baseline_digest.v1.json` 和它的 21 个哈希；
- 旧 test assertion、旧结果/报告/日志、旧版本字符串/B6-B5历史记录；
- source/config/契约/模型/黄金文件/taskbooks（本轮只读，没有改写）；
- `production_takeover`/qualified paths、A00 integration、A17 JS 边界、D2/正式复验/冻结/A19——均不在本次范围，不因审计而被放行。

## 6. 责任与下一步（需新指令才实施）

- **H-1/H-8**：A00/A16 提供新版本依据 → A00 另发 new version → A18 独立复核。在此之前 blocked。
- **H-2**：A09/A15 复核 corrected revised-leaf/同一账本证据 → A18 记录版本化决定；未决前 blocked。
- **H-3**：A18 按历史/当前分栏；A11 协助版本系列依据。
- **H-4/H-5/H-7**：A16 确认版本字段；A18 另建版本化 7C baseline。
- **H-6**：A18 下一代断言改为失败集合差集，保留原 7C-01。
- 以上皆仅为建议，需要明确的新任务/审批；本轮不写 expected，不出正式验收，不签署。
