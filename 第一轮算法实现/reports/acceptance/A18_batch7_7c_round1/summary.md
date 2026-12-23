# A18 第七批 7C 独立验收 · A18-B7C-R1

- rule `A18-RULES-B7C-R1` · contract `1.0.0` · 被验 **A17-B7C-R1**
- generated_at_utc: 2026-12-21T11:36:32+00:00 · root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`

**7C：11 项 = 8 通过 / 0 失败 / 1 阻塞 / 2 未运行。**
**7C prompt/抑制/去重/历史/testOnly 显式接管与回退层通过；生产 takeover 保持关闭，完整端到端未完成。**

## 按编号

| 编号 | 状态 | 结论 |
|---|---|---|
| 7C-01 | 通过 `pass` | 7C-01 版本/阈值/config SHA：A17-B7C-R1 + A16-CFG-B6-R2 阈值一致；qualification=[] |
| 7C-02 | 通过 `pass` | 7C-02 14 个固定 A16 decision Python↔JS 全字段 deep-equal；parity 23/23 first=null |
| 7C-03 | 通过 `pass` | 7C-03 抑制/优先级：cooldown only suppressed；fallback lowering_fast；frozen/pending/缺幅度无提示 |
| 7C-04 | 通过 `pass` | 7C-04 PromptLedger 5 步、重复幂等、切场 archive、旧 session 读取、深复制 |
| 7C-05 | 通过 `pass` | 7C-05 AudioPromptScheduler speak-once 5 checks；无真实 audio API/文件写调用 |
| 7C-06 | 通过 `pass` | 7C-06 mode 30/30：生产 takeover fail-closed；testOnly 显式接管→rollback→shadow→closed |
| 7C-07 | 通过 `pass` | 7C-07 回归：Node65/65、pytest22、7A86/86、7B29/29、local18/18、export16/16 |
| 7C-08 | 通过 `pass` | 7C-08 W 5 文件 hash 未变；两个提案 patch dry-run exit0，未应用 |
| 7C-09 | 阻塞 `blocked` | 7C-09 生产 takeover 未开放（有意 fail-closed）：qualifiedPaths=[] |
| 7C-10 | 未运行 `not_run` | 7C-10 完整端侧链仍缺 JS A09 修订 / A11 分相 / A16 reference/review/update |
| 7C-11 | 未运行 `not_run` | 7C-11 无真实 audio/设备/浏览器/视频实测；A19 未接 |

## 实测要点

- 14 个固定 A16 decision 与真实 Python A16 `decide_feedback` 全字段 deep-equal（含 candidates/cooldown/dedupe_key/feedback/input_digest）；parity **23/23**，first_divergence=null。
- 阈值来自 `configs/A16/coaching.v1.json`：quality 0.6、cooldown 8000ms、min_rep_gap 1、trunk15°、arm25°、fast_lowering .8；A17 7c config 与 A16 values 一致。
- 抑制：cooldown-only → suppressed_cooldown/cooldown_active, elapsed 5000/window8000, 无 feedback；fallback → lowering_fast；frozen/pending/invalid/missing amplitude/quality low 均无 feedback。
- `PromptLedger` 5 步 (decision/feedback log)：1/1 → 1/1 → 2/1 → 3/2 → 4/3；切场后 archive 4/3 + feedback IDs 不变；旧 session 可读、返回深复制可改但不污染 archive。
- AudioPromptScheduler：first spoken true；同 feedback 第二次 false `already_spoken`；different true；non-issued false `not_issued_feedback`；spokenIds 2 unique；只决策，无真实 audio API/文件写调用（静态 hits 0）。
- Mode：**30/30**；生产 requestTakeover `A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH`，`qualifiedPaths=[]`, testOnlyHarness=true；缺少 explicit→`A17_TAKEOVER_NOT_EXPLICIT`，缺 outlet→`A17_TAKEOVER_BLOCKED_OUTLET_MISSING`。testOnly explicit 接管只调用 A09/A16 equivalents（repetition1/feedback1/legacyWrites0，旧 session 可读）；rollback→shadow、outlet 再调用0；shadow→closed；closed rollback 报 `A17_ROLLBACK_NOT_ACTIVE`；再接管仍需 explicit。
- 回归：Node **65/65**、A17 pytest **22**、7A **86/86**、7B **29/29**、local injection **18/18 LOCAL ONLY**、export **16/16**；镜像结果与原 A17 JSON 全等；7C 参考重算与 A17 原文件同字节。
- W：5 文件当前 hash 与 7A audit 全同；两个未应用 patch dry-run exit0；W 未改。

## 未完成 / 阻塞

- **7C-09-PRODUCTION-ONLY-TESTONLY** (A17, blocking-production): production qualified_takeover_paths=[]; only testOnly harness can enter takeover; cannot use it as production qualification.
- **7C-10-JS-A09-A11-A16** (A17, blocking-end-to-end): JS A09 RepetitionLedger, A11 phases and A16 reference/review/update not ported; prompt parity is not full end-to-end.
- **7C-11-real-device** (all, medium): No real audio/device/browser/video measurement; A19 not included.
- **A18-B6-D01** (A11, high): stale A09-B5-R1 pin remains in prior full-suite; not a 7C failure.

## 范围说明

- 7C 只证明 prompt 决策/日志/音频去重/testOnly 状态机；**生产 takeover 未开放**，`qualified_takeover_paths=[]`，testOnly fixture 不能作为资格。
- JS A09 RepetitionLedger/修订、A11 分相、A16 reference/review/update 未移植；无真实 audio/设备/browser/视频；A05 无 deployable 模型；A19 未接。
- 全库不在此文件重跑；汇总见 `reports/acceptance/A18_batch7_overall_round1/summary.md`：分区覆盖 1316 tests=1315 pass/1 fail；唯一旧 A11 pin A18-B6-D01。

## 复现

`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7c/run_batch7_7c_acceptance.py`

- 证据：`experiments/A18/batch7_7c/independent_7c_probe.json`, `node_7c_prompt_result_from_A18_mirror.json`, `parity_7c_result_from_A18_mirror.json`, `mode_controller_7c_result_from_A18_mirror.json`, logs; A17 originals `experiments/A17/7c/`。
