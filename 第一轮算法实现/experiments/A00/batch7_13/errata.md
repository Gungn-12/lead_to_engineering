# A00 batch7_13 · batch7_12 交接勘误（追补；不改旧证据）

日期：2026-12-23。依据 `reports/codex_review/batch7_13/A00集成复核验收.md` §4 与
`reports/codex_review/batch7_13/audit.json`。**本页只追加更正说明；batch7_12 的旧 JSON、
旧命令记录、旧代码与旧清单保持原样。** 机器可读版本：`errata_mapping.json`。

## E1 · `start_aggregate` 的来源与 07:59 开工测量：撤回“独立开工记录”说法

- 旧记录：`experiments/A00/batch7_12/a11_version_audit.py` 第 11–12 行先读
  `experiments/A11/batch7_11/result_for_a00.json`，把其 `a11_source_tree_sha256` 赋给
  `expected`；第 27 行把这个 `expected` 写成 `start_aggregate`。所以旧
  `a11_version_audit.json.start_aggregate = c26f3cfb…00790e` 的真实来源是 **A11 回执的
  期望值**，不是独立的开工现场哈希。
- 旧表述 `docs/integration/batch7_12_a00_recheck.md` 第19行/旧交接第1547行的
  “开工（07:59）…独立重算同值”**没有独立原始文件支撑**。受限历史目录
  `experiments/A00/batch7_12/` 下没有 `start*.json`；最高层文件最早 mtime 为
  `2026-12-23 08:00:04 +08:00`（guard_check_before.err），`a11_version_audit.py/json`
  的 mtime 为 `08:09:19`，07:50–08:00 无产物。详见 `0759_evidence_search.json`。
- **勘误**：07:59 开工实测值**未知，不能追溯**；不得用事后结果倒填。旧
  `start_aggregate` 只能当作 receipt 的 expected 值。`evidence_start_equals_receipt=true`
  也仅是 `expected == observed` 的算术结果，不代表两次时间采样。
- 本轮新补的真实开工现场采样是 `start.json` 的 **2026-12-23T09:17:14+08:00**
  现场读取 10 文件，aggregate=c26f3cfb…00790e（另有收尾 end.json，见 §2 与
  `start_end_comparison.json`）。这是新证据，不是旧 07:59 记录的补造。

## E2 · `tree_recomputed` 的算法：旧值是回执记录的聚合，不是读盘实算

- 旧 `a11_version_audit.py` 第18–24行的 `tree_recomputed` 是
  `tree([(h,p) for h,p,a in ents])`，其中 `h=f['sha256']` 来自
  `experiments/A11/batch7_11/upstream_snapshot.json` 的**已记录**逐文件 SHA（字段
  顺序沿用 snapshot 的 path-sorted `files`）。因此旧 `tree_recomputed` 只是对回执
  清单重新按 `<sha>  <path>` 聚合；不是对当前磁盘新读字节求的 tree。
- 旧脚本确有另一项活的核对 `all_current_file_sha_match`：它对每个
  `path=E/f['path']` 重新 `sha(path)` 并与记录的 `h` 比较（第20–23行，本次旧值
  为 true）。两者不能混为“tree_recomputed 是实读”。
- **勘误/采用**：旧 `tree_recomputed` 保留，但改按“recorded manifest re-aggregation
  (not fresh)”解释。本轮 `sample_sources.py` 从**实际文件字节** 算
  `actual_tree`（按 E 下相对 POSIX 路径升序，`<sha256>  <path>` LF 无末尾换行，
  UTF-8 SHA-256），并把旧 snapshot hash 只作比较。`start.json` / `end.json` 含
  实际树和逐文件结果；A09/A10/A11/A13 的 actual_tree 均与记录相符（9/7/10/9 文件）。

## E3 · 上游范围勘误：撤回 A03，正确范围是 A09、A10、A11、A13

- 旧 `experiments/A00/batch7_12/result_for_codex.json` 的 `passed[1]`（第39行）写了
  “A03/A09/A10/A13 upstream trees match recorded A11 receipt”。**A03 不在
  `experiments/A11/batch7_11/upstream_snapshot.json` 的 roles 中（键为
  A09,A10,A11,A13），也不在 A11 receipt；此 A03 引用作废。**
- 正确范围：A09-B7-R5（9 files，c135a7bd…cd15）、A10-B5-R1（7，5768ad55…3a29）、
  A11-B7-R1（10，c26f3cfb…00790e）、A13-B5-R1（9，db8a9520…8656）。本轮开工现场
  `start.json` 从实际文件重算四组 actual_tree，与 snapshot/record 一一等于；
  `A03` 未在这次上游树核验范围内，不应被宣称已验证。A11 phase 的 10 文件 aggregate
  按相同口径为 c26f3cfb…00790e；对上轮 A00 batch7_09 交付仅 `state.py` 变化
  （f9f60c…→1cbf9f…），无增删（`a11_delivery_delta.json`）。

## E4 · 六条 verify09/10/11 命令路径错误：正确路径必须含 `batch7_0N`

`experiments/A00/batch7_12/command_records.json` 中六条的 `command` 路径不存在：
`reports/codex_review/verify09/verify.py`、`verify10/verify.py`、`verify11/verify.py`
(before 与 after 各三次)。它们**不是**当前存在的验收脚本；正确路径是各自批次的
`reports/codex_review/batch7_09/verify.py`、`.../batch7_10/verify.py`、
`.../batch7_11/verify.py`。逐条原记录、正确路径、文件是否存在及历史可验证程度见
`invalid_command_paths.json`：

| names | 原记录路径（现存=false） | 正确现存路径 |
|---|---|---|
| verify09_before, verify09_after | reports/codex_review/verify09/verify.py | reports/codex_review/batch7_09/verify.py |
| verify10_before, verify10_after | reports/codex_review/verify10/verify.py | reports/codex_review/batch7_10/verify.py |
| verify11_before, verify11_after | reports/codex_review/verify11/verify.py | reports/codex_review/batch7_11/verify.py |

历史可验证程度：六条旧 stdout/stderr/exit 文件都存在并保留；**旧 before 只能作为
当时留档，不能用这些错路径重放，也不是本次重跑**。旧的四条 after JSON（09、10、
11、12）经正确路径本次从 E 现场重跑后**逐 JSON 完全相等**（09 15/15、10 17/17、
11 17/17、12 7/7，全 exit0），所以旧 after 内容可复现；`verify12` 原路径本来就正确，
不是错记录。本轮另行从 E 实跑 `batch7_13/verify.py` 得 7/7 exit0（与 reviewer
`new.json` 相等）。详见 `current_verify_summary.json` / `current_verify*.json`。
`reports/codex_review/batch7_13/audit.json` 的 invalid_command_paths 与该逐条一致。

## 追加适用的旧声明（替代，不改原文）

- “开工（07:59）独立重算同值” → **无独立原始记录，未知；以 batch7_13 09:17:14
  start.json 为新现场采样。**
- “`tree_recomputed` 为从当前文件计算” → **仅 recorded-hash 清单重聚合；实读为
  all_current_file_sha_match，新 sample actual_tree 才是实读树。**
- “A03/A09/A10/A13 upstream trees match…” → **仅 A09/A10/A11/A13；A03 撤回。**
- “verify09/10/11 命令路径 reports/codex_review/verifyNN/verify.py” → **错；正确
  路径含 batch7_09/10/11。**
- `batch7_12/historical_failures.json` 的 H1/H8 仍有效，A00 引用路径与 A16/A18
  版本归属见 `h1_h8_handoff.json`（只读确认；无源码改写）。
