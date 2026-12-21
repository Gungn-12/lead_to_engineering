# A18 第七批 7B 独立验收 · A18-B7B-R1

- rule `A18-RULES-B7B-R1` · contract `1.0.0` · 被验 **A17-B7B-R1**
- generated_at_utc: 2026-12-21T10:51:49+00:00 · root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`

**7B 结果：11 项 = 10 通过 / 0 失败 / 0 阻塞 / 1 未运行。**
**只读 shadow candidate 主链通过；完整 7B 未完成**：JS 的 A09 账本修订与 A11 分相没有移植，只有 Python 注入中间量 LOCAL ONLY（18/18），7C 提示/接管/回退未运行。**不能把 local injection 或 candidate 说成端到端；没有接管。**

## 按 7B 编号

| 编号 | 状态 | 结论 |
|---|---|---|
| 7B-01 | 通过 `pass` | 7B-01 固定 SMB1 流 identity：75 行/hash/session/mode/合成标注 |
| 7B-02 | 通过 `pass` | 7B-02 SMB1 decode 与 Python 摘要/6×75 hash 全等 |
| 7B-03 | 通过 `pass` | 7B-03 ingest 水位/coverage/available/accepted 元数据 75 步全等 |
| 7B-04 | 通过 `pass` | 7B-04 A08 streaming boxes/candidate 与 Python 全等（最早 active step50/exit step57） |
| 7B-05 | 通过 `pass` | 7B-05 finalize/flush 与 detector final snapshot 全等；不补样 |
| 7B-06 | 通过 `pass` | 7B-06 只读影子 stats=0 writes；重复块 duplicate=1 不加箱/候选/计数/发声 |
| 7B-07 | 通过 `pass` | 7B-07 未配置拒绝、配置后仅 shadow/read_only；导出无 takeover/A09/A11 符号 |
| 7B-08 | 通过 `pass` | 7B-08 A18 镜像重跑：Node 51/51，pytest 17，parity 29/29，7A 86/86；A17 manifest 108/108 |
| 7B-09 | 通过 `pass` | 7B-09 条件路由 6/6，A04-05 FLEX gate 关闭→emg_imu fallback（不填零） |
| 7B-10 | 通过 `pass` | 7B-10 local-injection 18/18 但仅 LOCAL ONLY、非端到端；JS 无 A09/A11 端口 |
| 7B-11 | 未运行 `not_run` | 7B-11 全链未完成：JS A09 修订/A11 分相未移植，7C 提示/接管/回退未运行 |

## 最早差异（独立重算）

- `first_any_difference = None` · `earliest_time_difference = None` · `earliest_feature_difference = None` · `earliest_event_difference = None` · `earliest_difference_time_ms = None`
- 检查 75 个 100ms 时点、75 boxes（25 个有概率值）、1 candidate；层：`{'decode.summaries': None, 'decode.channel_hashes': None, 'ingest.steps': None, 'detector.steps': None, 'detector.final_snapshot': None}`；max_abs_diff_any_float = **0.0**。
- **没有发现时间/特征/事件差异**，first_divergence=null。candidate `[5000,5700)`; available_at **5800**, onset_available_at **5100**, score **0.6856902356902358**, status closed/complete/reason hysteresis_exit_confirmed/n_bins 7。
- 状态：box49 prep/warmup rest_reference_ready；step50→active、enter_confirmed；step57→rest、exit_confirmed；finalized 完整。
- 比较器负控（非真实差异）：在 step57 boxes[0].probability 人为 +1e-6 时，`_first_difference` 返回 `detector.steps[57].boxes[0].probability`。

## Node / 实测

- **Node v24.15.0**；A18 独立 probe：`node experiments/A18/batch7_7b/probe_7b.mjs`；原 75 行 raw SMB1 → JS shadow replay。
- A17 原 7B parity CLI 在 **A18 副本** 重跑：**29/29 checks**（decode7/ingest9/detector7/routing6），first_divergence=null，max_abs=0；副本结果与 A17 原文件 JSON 全等。
- 副本 Node tests **51/51 pass**；副本 A17 pytest **17 passed**；7A parity 在 7B 后仍 **86/86**；A17 7B file_manifest **108/108 OK**。
- **A18 独立验证**：decode summaries 75/75、1500 个叶值 + 450 个 channel hash 字段全等；ingest 75 步 accepted, 225 个 accepted-channel 元数据（seq/sample/time/coverage/available/continuity）全等；detector steps/boxes/candidates/final snapshot 全等；time/watermark/available 全部 0 差。
- **无重复计数或发声**：main shadow stats `blocksDecoded75, acceptedSteps75, duplicateSteps0, boxes75, candidates1, ledgerWrites=countWrites=promptWrites=audioCalls=0`。重复块测试：first accepted boxes1 → second `ingest_status=duplicate`, boxes0, `duplicateSteps1`, acceptedSteps1；finalize twice 第二次 duplicate；final 后 processBlock 抛 shadow_set_finalized。
- **无 takeover**：未配置 processBlock 抛 `A17_SHADOW_NOT_CONFIGURED`；配置后 `runtime_mode=shadow, read_only=true`；顶层导出中无 takeover/audio/prompt/ledger 相关名字，也无 RepetitionLedger/phase resolver 导出。
- **路由**：6/6；A04-05 FLEX gate 关闭→primary emg_imu，disabled `flex_gate_closed:flex_polarity_conflict`，allowed `['imu','emg_imu']`，不填零 FLEX。

## 未完成 / 阻塞

- **JS-A09-A11** (A17): JS shadow reaches candidate only; no JS RepetitionLedger/revision and no JS A11 phase; Python local injection is 18/18 but explicitly not end-to-end.
- **7C-NOT-RUN** (A17): prompt suppression/audio dedupe/history/explicit takeover/rollback and 7C Node outputs not implemented.
- **real-device** (all): fixed synthetic SMB1 only: no real serial/WebSocket arrival clock, real browser/WebView, real sensor/video or device latency/memory/thermal.
- **A02-ClockFit** (A17/A02): JS shadow only identity clock; non-identity TimeFit not ported.
- **A05-no-model** (A05/A17): A05 has no deployable frozen streaming model; remains not exported.
- **prior-A11-pin** (A11): A18-B6-D01 remains open in prior suite (A09-B5-R1 stale pin); not changed by 7B.

## 测试与范围

- A18 7B 新 tests **12 passed**；A18 自己全部 tests **105 passed**；A17 副本 pytest 17、Node 51/51、parity 29/29、local 18/18。
- 全库（**排除 tests/unit/A17 原目录**，因它会写 A17 自身证据）：**1273 tests = 1272 passed / 1 failed**；唯一失败仍是前批 A11 pin A18-B6-D01；没有为 7B 在原目录重跑 A17。
- 原任务书 7B 的『逐级...修订和分相』：JS 端**没实现**，所以 **full_7b_complete=false**；官方 A17-01..04 full_status 都仍是 not_run，只有 7A/7B 的子集见 `a17_checklist.json`。
- 观察：运行全库时 7B 上游会把 7A file_manifest 的 8 个已合法修改文件（index/errors/tests/docs/handoff）变成历史基线；A18 7A 验收已改为使用在 7A 时记录的 75/75 成功日志保持 point-in-time 结果，未修改 7A 的旧失败/结论。明细在 summary 及 handoff。
- 无真机、浏览器/WebView、真实串口/WS 到达、真实传感器/视频、时延/内存/热；A02 ClockFit 未移植，identity clock；A05 无 deployable 模型；A19 未接。

## 复现与证据

`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7b/run_batch7_7b_acceptance.py`

- `reports/acceptance/A18_batch7_7b_round1/{results_by_id.json,difference_audit.json,a17_checklist.json,blockers.json,evidence_index.json}`
- `experiments/A18/batch7_7b/independent_replay_7b.json`（A18 独立 probe）、`probe_7b.mjs`、`probe_7b_run.log`
- `experiments/A18/batch7_7b/{node_test_7b_mirror.log,pytest_A17_7b_mirror.log,run_7b_parity_mirror.log,local_injection_7b_mirror.log,pytest_A18_all.log,pytest_all_excluding_A17.log,test_summary.json}`
- 副本 `experiments/A18/batch7_7b/copied_tree/` 为 A17 deployment/tests 的 A18 副本；原始 A17 文件只读。
