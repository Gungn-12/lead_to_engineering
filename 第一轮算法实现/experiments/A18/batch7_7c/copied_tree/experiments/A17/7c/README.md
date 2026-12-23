# A17 7C · 证据目录（experiments/A17/7c/）

交付版本 `A17-B7C-R1`，2026-12-21，Node v24.15.0 / Python 3.13.9。
主题：A16 提示抑制/去重/冷却 JS port、历史读取、发声去重、显式接管/回退状态机。
**生产 takeover 未开放（`qualified_takeover_paths=[]`，fail-closed）；无 JS A09/A16 端到端等价出口。**

## 一键复现（从 E）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/7c/build_7c_reference.py
node deployment/cli/run_7c_parity.mjs          # 23/23
node deployment/cli/run_7c_mode_check.mjs       # 30/30
node --test deployment/tests/*.test.mjs          # 65 tests / 65 pass
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A17/ -q   # 22 passed
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/7c/finalize_7c.py
```

## 文件

| 文件 | 内容 |
|---|---|
| `python_reference_7c.v1.json` | 真实 A16 `decide_feedback` / `CoachingLedger` 对 14 个固定合成 case + 5 步 ledger flow 的期望 |
| `node_7c_prompt_result.json` | JS 14 decisions、PromptLedger flow、history switch、audio_log/spoken_ids |
| `parity_7c_result.json` | **23/23** checks：14 decision deep-equal + ledger_flow + archive/history + 5 audio；`first_divergence=null` |
| `mode_controller_7c_result.json` | **30/30** checks：closed/shadow/takeover/rollback 状态机（**testOnly harness**；生产 qualifiedPaths=[]） |
| `build_7c_reference.py` / `.log` | Python 参考 builder（只写本目录） |
| `run_7c_parity.mjs` / `run_7c_mode_check.mjs` 的日志 | `run_7c_parity.log`、`run_7c_mode_check.log` |
| `finalize_7c.py` / `final_verification_7c.json` | 收尾（全部命令 exit code/耗时/日志；W 未改；patch dry-run） |
| `w_unchanged_7c.json` | W 5 文件 SHA 与 7A 相同；两个未应用 patch dry-run exit 0、applied=false |
| `node_test_7c.log` / `pytest_7c.log` / `pytest_7c.xml` | Node 65/65；pytest 22 passed |
| `regression_7b_parity_7c.log` / `regression_local_injection_7b_7c.log` / `regression_7a_parity_7c.log` / `regression_export_check_7c.log` | 回归 7B 29/29、local 18/18、7A 86/86、export check 16/16 |
| `file_manifest_7c.sha256` | 截至 7C 的 A17 授权路径全量 SHA 清单（历史 7a/7b 清单为历史快照） |

## 关键实测数字

- `decideFeedback`: **14/14** 与 Python A16 decision 全字段 deep-equal。
  `priority_select_rom` → `issued/rom_short`，`a16fb-8fc2b348bad8a07f7823`；
  duplicate_dedupe_key / duplicate_message_id → `duplicate`，同 feedback id，不多提示；
  cooldown only → `suppressed_cooldown`（elapsed 5000ms < window 8000ms，rep gap 1 触发）；
  cooldown fallback → `lowering_fast`；after cooldown → `issued`；
  declared suppressed: frozen_suspected_merge、pending_confirmation、not_eligible(invalid_rep)；
  no evidence → `no_actionable_candidate/amplitude_evidence_missing`。
- `PromptLedger` 5 步：issue logs 1/1 → duplicate 1/1 → suppressed 2/1 → fallback 3/2 → after 4/3；
  `startSession('s18')` / `resetStream` 保留 archive 4/3；旧 session 可 `readHistory`；深复制不可改。
- `AudioPromptScheduler`：same id 二次 `spoken:false, already_spoken`；不同 feedback_key 可发声；
  non-issued 不发声；spokenIds=2；无真实 audio API。
- `RuntimeModeController`：生产 `qualified_paths=[]` → takeover 被
  `A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH`；`explicit`/outlet/资格检查 fail closed；
  testOnly harness 进 takeover 后只走 `a09_equivalent` + `a16_equivalent` outlet，
  legacyWrites=0，旧会话可读（深拷贝）；rollback → shadow → closed；再次 takeover 需 explicit。
- 回归：Node **65/65**；pytest **22**；7B 29/29；local injection 18/18（LOCAL ONLY）；7A 86/86；export 16/16。
- W SHA 未变；两个 patch dry-run exit 0，**均未应用**。

## 未完成 / 边界

- **生产 takeover 未开放**：JS 没有 A09 RepetitionLedger / A16 feedback 端到端等价出口 →
  `qualifiedPaths=[]`；唯一成功的 takeover 是 `testOnly:true` 的 fixture 状态机验证，不是资格。
- 未移植：JS A09 ledger、A11 phase、A16 get_reference/update_reference/review_response、A02 ClockFit。
- 未做：真机/浏览器/真实音频输出/到达时钟/视频/传感器/A18 7C 独立验收/A19；无秤。
- 7C patch `deployment/patches/w_prompt_takeover_wiring.proposed.patch` 只改 advice.js 过滤钩子并新增
  默认禁用桥，不改 index（README 说明需另加 tag）；未应用。
