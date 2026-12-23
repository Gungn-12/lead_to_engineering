# A15 · batch7_14 · 修复无变化更新反复触发重放提示

## 结论

按 `reports/repair14/a15.md` 完成补修：**A15-B7-13-F01 已修**；没有修改公共入口/签名、
配置、A09 或其他角色文件。版本仍 `A15-B6-R1`（本次为 repair14 补丁）、配置
`A15-CFG-B6-R1`。状态：**`passed_with_scoped_limits`**。

- **`R/verify.py`**：修前 exit 1，`A15.no_repeat_alert.*` 4 项 false（其余 11 项 true，
  A09 六键/legacy/normal 当时也全 true）；修后 exit 0，**15/15 项 true，failed=[]**。
  其中 `A15.revision_alert` true，四个 `A15.unchanged.*` true，四个
  `A15.no_repeat_alert.*` 全 true。
- **新回归** `tests/unit/A15/test_stateful_replay_alert.py`：修前 **10 failed / 5 passed**，
  修后 **15 passed**。
- **修后** `tests/unit/A15` 全组：**65 passed（0.30s）**；A09
  `test_pairing_revision.py` 定向：**66 passed（0.31s）**；Ruff：All checks passed。
  未跑全库/正式 A18/D2/冻结/接管/A19。
- 未把 A09 写进 A15 计数所有权；所有输入为合成上下文 + 真实 A15/A09 内存代码调用，
  不是独立实测/真机/全链验收。

## 根因与最小修复（只改 A15 实现）

旧 `CoordinationLedger._update` 对 `_emitted_matches` 做并集累积，历史旧匹配永久保留。首次真实改配
`L1@1+R1@1 → L1@2+R2@1` 后，集合同时含新旧匹配；此后 `duplicate_message`、
同内容新消息编号 `duplicate_event`、重复水位 5000、旧 rev1 晚到 `stale_revision` 的 new
matches 都不含旧成员，旧条件 `old_set - new_set` 每次都再追加
`requires_replay: prior matched receipt membership changed`，虽然 `changed=False`、
`new_receipt_ids=[]`、快照未变。

**修复**（`smartmuscle/coordination/state.py`，仅此实现文件）：将 `_emitted_matches` 语义改为
“上次已结算 finalized 匹配集合”；每次 finalized `_update` 以 `previous_settled_matches` 与
new matches 比较，仅当 previous 非空且不是 new 的子集（旧有效匹配被替换/撤销）时提示，
并把基线**赋值**成 new_matches（不再 union）。不改 `_emitted_ids`、receipt/DP/计次/公开接口。

保留/区分的语义（由新测试逐条覆盖）：

| 情形 | requires_replay |
|---|---|
| 初始 finalized 有配对 | 不提示 |
| 首次真实改配 L1@1+R1@1→L1@2+R2@1 | **提示一次**（保留） |
| 上述后 4 类 no-op 各自或连续发生 | **不重复**、changed=False、无新回执、快照不变 |
| 再次真实改配（如 L1@3+R1@1） | 提示（按当前基线判定） |
| 真实撤销旧配对（L1 rev4 移到不可配） | 提示（previous 非空不再被覆盖） |
| 从空结算集新增有效关系 | 不提示（新增不是 replay） |
| 旧匹配保留、新增第二对有效匹配 | 不提示（旧子集仍在） |
| 仅 version/receipt-id 变，匹配成员不变 | 不提示 |
| 重复 finalize、水位推进 5000→5100（无新成熟） | 不提示；无新回执 |
| reset_stream 重结算同成员 | 不提示；不重复回执（已发 ID 保留） |
| reset_stream 后成员变再结算 | 提示（基线跨 reset 保留） |
| start_set/start_session/reset | 基线清空，新边界不继承 |

`reset_stream` 保留最后已结算匹配基线；session/set/reset 清空。该 `requires_replay` 仅是诊断
信号，不是回执/计数。A09 独占 `completed_roundtrip/event_units/bilateral_groups` 计数。

## 同步文档（已改）

`docs/modules/A15.md` 第 2.4 节/第 3/4 节及新 §5，和 `state.py` 的 `_update`/
`advance_watermark`/`reset_stream` docstring：明确 **new_receipts 是本次增量，不能代替全量
完整快照**；T4 改配须**先同步 A09 修订叶，再对当前 `snapshot().finalized_receipts` 做
`replan_pairing_receipts` 或 `ingest_pairing_receipts(..., replace_existing=True)`**。
区分未结算（`finalized_pairing=None`，不是撤配）、部分成熟（`pending_event_ids` 非空，只覆
盖成熟子集）、主动撤配（已结算完整集中无 paired receipt/按契约的显式有效空快照）、
reset_stream 后等待下一次重结算（不可交空快照当撤配）。A09-B7-R5 的 replan 已存在；旧 B6
GAP-01/unresolved_interface_gap.json 是历史，不代表当前。生产 A00 runtime 仍未接线。

## 水位观察（只记录，未修不改接口）

`watermark_observation_only.json` 保存 R `verify.py` 的未处理观察（修前后相同）：2700ms 旧成熟
子集**从未提交**，在 5000ms 当前全量快照之后才到且成员 revision 仍匹配时，replan/replace
正反序均可使 A09 `event_units` 2→3；若 `seen=true`（旧版曾提交过）则保持2。它不是
`verify.failed` 的 A15 项。不得比较内容摘要字典序判新旧，不改公共接口/不扩到 A00 接线；
调用方应对同 session/set/continuity 的 finalized 快照按结算水位排序：迟到的旧成熟子集不得
覆盖/重规划已提交的新全量；reset/等待后须重新确认。详见
`watermark_observation_only.json`、`README` 和交接报告 §9。

## 实测命令与结果（全部从 E 运行）

环境：macOS；`/opt/anaconda3/bin/python3 -B`（Python 3.13.9，pytest 8.4.2），
`TMPDIR=$PWD/experiments/A15/batch7_14/tmp`、`PYTHONDONTWRITEBYTECODE=1`；pytest
`-m pytest -p no:cacheprovider -q`。**未用 --saved**。实际 argv/cwd/退出码/输出路径/完成
时间为 `commands.json`（9 条）；原始 stdout/stderr 与 `.exit.txt` 都在本目录。

| 阶段 | 命令（模块路径省略重复前缀） | 实际 stdout 摘要 | exit |
|---|---|---|---:|
| 修前 | `python -B reports/codex_review/batch7_14/pair.py` | 成功输出 JSON（delayed 观察含 2→3） | 0 |
| 修前 | `python -B reports/codex_review/batch7_14/verify.py` | 15 中 11 true；failed 4 全为 `A15.no_repeat_alert.*` | **1** |
| 修前 | `pytest ... tests/unit/A15/test_stateful_replay_alert.py` | 10 failed，5 passed | **1** |
| 修后 | 同一新回归 | **15 passed** | 0 |
| 修后 | `pytest ... tests/unit/A15` | **65 passed** | 0 |
| 修后 | `pytest ... tests/unit/A09/test_pairing_revision.py` | **66 passed** | 0 |
| 修后 | `python -B reports/codex_review/batch7_14/pair.py` | 成功输出 JSON | 0 |
| 修后 | `python -B reports/codex_review/batch7_14/verify.py` | **15/15 true，failed=[]** | 0 |
| 修后 | Ruff（仅 state.py + 新测试） | All checks passed! | 0 |

修前 `R/verify` 自己的 failed 列表（4 项）：
`A15.no_repeat_alert.duplicate_message / duplicate_event / same_watermark / stale_revision`。
`A15.revision_alert` 与四个 `A15.unchanged.*` 修前 true，`A09.*` 六键/`legacy.*`/`A09.normal`
修前/修后均 true（无其他角色失败单列）。修前新回归的 10 FAILED 名保留在
`before_new_regression.stdout.txt`；失败含独立四类、连续 no-op、水位推进、重复 finalize、
第二改配/撤销、仅 version、reset 同成员。

## 实际修改清单与并行依赖

| 路径 | 类别 | 摘要/说明 |
|---|---|---|
| `smartmuscle/coordination/state.py` | A15 授权修复 | 见上；`_update` baseline 及关联 docstring |
| `tests/unit/A15/test_stateful_replay_alert.py` | A15 新增回归 | 15 条；保留原50条测试未改断言 |
| `docs/modules/A15.md` | A15 授权文档 | §2.4/§3/§4 同步，新 §5 repair14 及水位边界 |
| `reports/handoff/A15_交接报告.md` | A15 授权追加 | 保留原文，新增 §9 |
| `experiments/A15/batch7_14/**` | 本轮 D 输出 | 本目录所有证据 |

`actual_changes.json` 列出 `input_sha256_before.json` 的 35 个基线文件 + 新测试的前后逐文件
摘要、分类：**仅上述实现/文档/报告/新测试由 A15 修改**，其余31基线相同。并行依赖：
`A15-B6-R1`/`A09-B7-R5` 版本标签未变，但 `smartmuscle/repetitions/ledger.py` 在本轮窗口内
由 `ea6acccf…30d0e` 变为 `1ba15932…25325`（**不是 A15 修改**），A09 修订测试文件同步由并行
工作更新；`versions_before.json`/`versions_after.json` 记录摘要。A09 verify 六键修前/修后
均 true。未改 A09，亦不将其并行变化归功/归责 A15。

## 边界、未完成项、历史失败（不混入本修复）

- **blocked（2 类）**：A15-B6-GAP-02 无真实 A04/A02/binding 的独立校准/参考/clock 生产
  adapter（仍合成包装，缺失必须 blocked）；A00 runtime/T1-T4 在线接线/持久重试未完成。
- **uncovered（4 类）**：真实设备/视频/实测；持久 DB/事务/崩溃重试/在线因果；正式 A18/D2/
  冻结/接管/A19（本轮未跑）；全库套件。**未跑全库，不报全库结果**。
- **历史失败 8 项**（H-1…H-8，`experiments/A00/batch7_12/historical_failures.json`）是
  A16/A18/B7FIX 历史期望/版本，不属本 A15 修复；未改未声称已清。`result_for_codex.json`
  `historical_failures` 单列 count=8/IDs/source。
- `requires_replay` 修复不改 count/正常配对；未独立实测、未全链验收。旧 GAP-01 的 B6 历史
  路径已由 A09-B7-R5 full-snapshot replan 解决（batch7_13 已测）；本修复不含 A00 接线。
- 本轮起止采样：开工 2026-12-23 11:11:25 +08，`input_sha256_before` 11:11:29；
  `input_sha256_after` 及 `actual_changes.json` 为完成后真实采样（见文件内 `sampled_at`）。
  所有命令退出码取自各自实际 `.exit.txt`；时间取自实际 stdout mtime，未回填虚构。

## 文件索引

| 文件 | 内容 |
|---|---|
| `result_for_codex.json` | 机读交付（role/batch/status/passed/failed/blocked/uncovered/evidence/commands/next_owner；前15为 R/verify修后 15/15；blocked=2/uncovered=4；含历史失败/水位单列） |
| `verification_comparison.json` | R/verify 修前/修后全部 15 键、required 键、failed、其他角色失败单列 |
| `test_comparison.json` | 新回归修前10失败/5通过、修后15、A15全组65、A09定向66、Ruff |
| `watermark_observation_only.json` | 2700旧子集迟到观察与调用方排序建议（未改） |
| `commands.json` | 9条实际 argv/cwd/env/输出/退出码/完成mtime；**不包含虚构开始时间** |
| `before_R_pair.*`, `before_R_verify.*`, `before_new_regression.*` | 修前原始 stdout/stderr/exit |
| `after_R_pair.*`, `after_R_verify.*`, `after_new_regression.*`, `after_pytest_A15.*`, `after_pytest_A09_revision.*`, `after_ruff.*` | 修后原始输出/退出码 |
| `input_sha256_before.json`, `input_sha256_after.json`, `versions_before.json`, `versions_after.json`, `actual_changes.json` | 源码前后摘要、并行变化、实际修改分类 |
| `file_manifest.sha256` | D 内所有最终文件 SHA-256（相对 E；排除清单自身与 tmp） |

**复跑**：从 E，设 `TMPDIR=$PWD/experiments/A15/batch7_14/tmp`、`PYTHONDONTWRITEBYTECODE=1`；
`/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_14/verify.py`（现应 exit0 全 true），
`... -B -m pytest -p no:cacheprovider -q tests/unit/A15`（65 passed），以及
`tests/unit/A15/test_stateful_replay_alert.py`（15 passed）。不得加 `--saved` 作为本轮实跑。
