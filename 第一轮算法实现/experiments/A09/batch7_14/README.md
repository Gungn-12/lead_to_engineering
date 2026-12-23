# A09 · batch7_14 · 拒绝迟到的过期未配对快照

**角色** A09 · **批次** batch7_14 · **日期** 2026-12-23
**模块版本** 仍 `A09-B7-R5`（本轮只修 `smartmuscle/repetitions/ledger.py` 与
`tests/unit/A09/test_pairing_revision.py`，没有 bump/改旧样本） · **状态** 修复完成、A09 自检全绿
（`verify_after.exitcode=0`、`failed=[]`；A09 160 passed）。

> 只写 A09 授权范围：`smartmuscle/repetitions/ledger.py`、
> `tests/unit/A09/test_pairing_revision.py`、`docs/modules/A09.md`、
> `experiments/A09/batch7_14/` 与本交接追加。未改 A15/A00/A18/其他模块，
> 未改旧证据、旧断言或期望；未跑全库、`run.sh`、`mirror.py`、正式验收、
> D2、A18、冻结、生产接管、真机、A19、外部网络或代理。

## 0. 开头时间 / 摘要 / 环境

- 开工 UTC：`2026-12-23T03:09:15.413650+00:00`（`started_at_utc.txt`）。
- `TMPDIR=<E>/experiments/A09/batch7_14/tmp`（绝对路径，空）、
  `PYTHONDONTWRITEBYTECODE=1`、`/opt/anaconda3/bin/python3 -B`；
  pytest 均 `-m pytest -p no:cacheprovider -q`。cwd 始终 E。
- `source_sha_before.json` / `source_sha_after.json` / `source_sha_compare.json`：
  22 个源码/测试/报告文件摘要在开工时与收尾时记录；变化 4 项：
  - `smartmuscle/repetitions/ledger.py`：`2a13e49b…` → `1ba15932…`（**A09 本轮**）
  - `tests/unit/A09/test_pairing_revision.py`：`29fa53eb…` → `0f25abb…`（**A09 本轮**）
  - `docs/modules/A09.md`：`7b2cce85…` → `64fd3456…`（**A09 本轮**）
  - `smartmuscle/coordination/state.py`：`884b2272…` → `818ba434…`
    （**并行 A15**，11:12:59+08 变化；A09 未修改。A15 常量仍
    `A15-B6-R1`/`A15-CFG-B6-R1`）。这是并行依赖变更，前后 verify 的 A15
    `no_repeat_alert` 由 false 变 true 与此有关，**不计入 A09 修复成绩**。
- `commands.json`：每条命令的 argv/cwd/exit/stdout/stderr 路径；原始 stdout/stderr
  与 `.exitcode` 均在 D。
- 旧 `reports/codex_review/batch7_14/pair.py`、`verify.py` **没有 --saved**，
  修复前后均从 E 实跑；R 目录只读，我们没有写入。

## 0.1 复现命令（工作目录 cwd=E）

```sh
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$PWD/experiments/A09/batch7_14/tmp"
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_14/pair.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_14/verify.py
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q tests/unit/A09
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q tests/unit/A15/test_a09_receipts.py
```

修复前的上述同命令输出保留为 `pair_before.stdout.json` / `verify_before.stdout.json`；
修复后为 `*_after.*`。完整逐条命令/退出码见 `commands.json`。
回退前代码不可重放时，以 `before_after_contrast.json` 记录的 before_fix 状态对照。

## 1. 复现（修复前 A09-B7-R5）

`pair_before.stdout.json`（exit 0）的 `delayed` revision 向量
（`single=True`, `vector=revision`）与 `verify_before`：

- unseen（旧快照第一次迟到）4 例：`api=replan/replace` × `reverse=false/true`
  - before（fresh snapshot 已生效）：`units=1, complete=2, groups=[['rep-L1','rep-R1']]`。
  - 送 old full snapshot（含两张 **unpaired** `side_revision=1`，
    `member_ids=['rep-L1']/['rep-R1']`）后：`late_changed=True`、accepted 2
    evidence、`units 1→2`、active group 被撤成 `groups=[]`、`retired` 多出
    新组、历史/通知各加一；`late_notes=[]`。
  - → 首次 unseen 的 4 例全部违反“过期快照原子拒绝”，是本次要修的根因。
- seen（旧快照在改为 v2 前曾交过 A09）4 例：已有
  `stale_pairing_snapshot_version` 拒绝，`units 1→1`、unchanged=True。
- `verify_before`：exit **1**，failed 6 项 = `A09.replace.unseen_unpaired`,
  `A09.replan.unseen_unpaired` + 并行 A15 `no_repeat_alert.*` 4 项。
  A09 原有 `legacy.rejected`、`A09.normal`、known_unpaired 等均 true。
- 新回归 **修前**（`new_regression_before_fix.stdout.txt`，exit1）：
  **22 failed / 4 passed / 40 deselected**。其中 8 delayed 矩阵中的首晚 4 例
  失败，18 个 malformed unpaired 变体 × API 比较失败；4 个 seen 旧版经 stale 拒绝
  通过。修前已把新回归固化在 `test_pairing_revision.py`，未改旧断言。

## 2. 根因与最小修复

**根因**（`ledger.py::_invalid_snapshot_reason` 旧代码 399–471 附近）：

1. 对 `declared in ("unpaired","empty","empty_pair")` **直接 continue**，
   所有 member/unpaired 检查都没有执行；legacy 无 pairing_status 的单成员分支
   也直接 continue；
2. 过期检测的 `known_versions` 只覆盖 A09 曾见过的 pairing_version；本反例的旧
   pairing_version 是**首次**到达，`stale_pairing_snapshot_version` 不触发；
3. 因此旧 unpaired 回执的 `side_revision=1` 从未与当前 L1 rev2 比较，旧快照
   在写 evidence 后替换 active 回执，撤掉有效 L1v2-R1 组（units 1→2）。

**修复**（仅 `smartmuscle/repetitions/ledger.py`）：

- 新增 `_invalid_unpaired_snapshot_reason(payload, member_ids, active_leaves)`：
  - `member_ids` 为空 → 返回 None（**无成员合法空快照保留**）；
  - 长度 != 1 → `invalid_pairing_snapshot_unpaired_declaration_conflict`；
  - member 不在 active leaf → `invalid_pairing_snapshot_unpaired_member_not_active_leaf`；
    leaf 不可计数 → `..._member_not_countable_leaf`；
  - `side` 缺失 → `..._missing_side`；非 str → `..._side_type`；
    与 leaf.side 不符 → `..._member_side_mismatch`；
  - `member_roles` 缺/不是 mapping → `..._missing_member_roles`；
    keys≠member 或 role 与 side 不符 → `..._member_roles_mismatch`；
  - `side_revision` 缺失 → `..._missing_side_revision`；
    bool 或非 int → `..._side_revision_type`；不等于 leaf.revision →
    `stale_pairing_snapshot_unpaired_member_revision_mismatch`。
  - 拒绝原因通过 `stale_pairing_snapshot_rejected:<reason>` 放 `notes`。
- `_invalid_snapshot_reason`：
  - 声明 unpaired/empty/empty_pair 与 legacy 单成员形状都走上述校验（不再
    无条件 continue）；空成员/空快照仍合法；
  - paired 回执的 `left_id/left_revision`/`right_id/right_revision` 字段只要
    出现也要求 `left_id/right_id` 是 active leaf、revision 必须非 bool int；
    缺字段的 legacy 合成 paired 形状仍保留原 id-only 语义；
  - 所有校验仍在 phase 1，**在 evidence 写入、active receipt 退休、history/
    notice 之前**。失败 `changed=False`、`accepted_evidence_ids=()`，完整
    state（active groups/leaves/counts/evidence content/retired receipts/
    history/notices/clock/counter）不变。
- 未改 `_rebuild_groups` 的默认增量 append 路径；未改公共接口；未把
  “未知 ordering 的 watermark 子集”问题纳入 revision 校验（见 §4）。

**修复后** `pair_after.stdout.json`：revision 向量 8/8 例
`unchanged=True, accepted=[], late_changed=False`；unseen 的 notes 为
`stale_pairing_snapshot_rejected:stale_pairing_snapshot_unpaired_member_revision_mismatch`，
seen 的为 `stale_pairing_snapshot_rejected:stale_pairing_snapshot_version`。
`verify_after.stdout.json`：**all 15 checks true，failed=[]，exit 0**；
`before_after_contrast.json` 有逐例 before/after 状态差异（包括 state 改变前后）。
修复前 verify 仍失败之一可能是并行 A15；最终 0 包含 A15 并行修完，不能只归因 A09。

## 3. 新回归 / 定向验证

- `tests/unit/A09/test_pairing_revision.py` 追加 batch7_14 段落：
  - `_batch7_14_two_leaf_flow`：真实 `CoordinationLedger`（r1 3000、l1 1020、
    watermark 5000）→ 两张 unpaired；真实 `RepetitionLedger` L1/R1。
  - `test_batch7_14_delayed_unpaired_snapshot_rejected_atomically` 参数
    2 API × seen(False/True) × reverse(False/True)：unseen 首次迟到按
    unpaired revision 拒绝；seen 已见旧版仍 stale version 拒绝；after==before
    包括 `active_reps().to_dict()`、evidence digest/content、clock、counter。
  - `test_batch7_14_unpaired_snapshot_identity_side_revision_validation`
    9 变体 × 2 API：`renamed_member`（未知名）、`right_revision`（右侧改 2）、
    `bool_revision`、`string_revision`、`wrong_side`、`missing_side`、
    `missing_revision`、`declaration_conflict`（unpaired 带 2 成员）、
    `missing_member_roles`。从有效 unpaired 撤配基线上改单字段（用新 evidence
    id，避免先被 EvidenceConflictError 拦住），每种均 changed=False、accepted=[]、
    全状态不变、notes 明确 reason。
- 结果：**new regression before 22 failed/4 passed，after 26 passed**；
  **tests/unit/A09 全组 160 passed / 0 failed / 0 skipped（0.58s, exit 0）**
  （134+26）；**tests/unit/A15/test_a09_receipts.py 3 passed**；
  A13 integration 21/21、A15 integration 26/26；`ruff check --no-cache` All checks passed。
- 旧正例仍通过：`test_a09_1_valid_unpaired_snapshot_withdraws_and_current_snapshot_restores`
  （只含当前有效的 unpaired-only snapshot 可撤配，再送当前完整 snapshot 恢复），
  空快照撤配/恢复、幂等、先叶后 replan、合法同步/交替、混合冲突原子拒绝、
  legacy append 边界等既有测试全部保留。
- 命令与 exit 见 `commands.json`，原始 stdout/stderr/exit 均在 D 下：
  `pair_before.*`, `verify_before.*`, `new_regression_before_fix.*`,
  `pair_after.*`, `verify_after.*`, `pytest_a09_after.*`,
  `pytest_a15_a09_receipts.*`, `new_regression_after_fix.*`,
  `a13_integration_check.*`, `a15_integration_check.*`, `ruff_after.*`。

## 4. 观察项（未纳入此修补）

- **watermark_observation_only**：`pair.py` `single=False`（旧 2700 ms 成熟
  子集，L1/R1/R2 成员 revision 仍为当前）在 5000 ms 完整快照后再送时，
  unseen 仍 `units 2→3`；seen 为 `2→2`。这是**快照新旧 ordering**问题，不是
  member revision 过期；本轮校验不处理，未用字典序/摘要猜新旧，未改公共接口，
  留 A00/A15/A09 接线前的 ordering/reset 规则。`verify_after.json` 的
  `watermark_observation_only` 保留 [2,3]/[2,2] 原样。
- **GAP-02**：A09 leaf 无 `body_site/calibration_id/calibration_version/
  reference_id/clock_group_id`；本轮 A15 context 是合成补充，不是生产接线。
  A09 未改 A00/A04/A15，无生产级 enrichment adapter。
- **8 个历史失败**：`reports/codex_review/batch7_14/pytest.log` 是前轮已存在的
  1600通过/8失败；本轮按任务不跑全库、不声称全链通过。8 项不动。
- 其他未覆盖：真机/视频/音频/独立校准、A18 正式验收、D2、冻结、生产接管、
  A19、其他代理。

## 5. 文件

`README.md`、`pair_before.stdout.json`、`pair_before.stderr.txt`、
`pair_before.exitcode`、`verify_before.stdout.json`、`verify_before.stderr.txt`、
`verify_before.exitcode`、`new_regression_before_fix.*`、
`pair_after.stdout.json`、`pair_after.stderr.txt`、`pair_after.exitcode`、
`verify_after.stdout.json`、`verify_after.stderr.txt`、`verify_after.exitcode`、
`pytest_a09_after.*`、`pytest_a15_a09_receipts.*`、`new_regression_after_fix.*`、
`a13_integration_check.*`、`a15_integration_check.*`、`ruff_after.*`、
`started_at_utc.txt`、`source_sha_before.json`、`source_sha_after.json`、
`source_sha_compare.json`、`before_after_contrast.json`、`commands.json`、
`hash_sources.py`、`result_for_codex.json`、`file_manifest.sha256`。
`file_manifest.sha256` 使用相对 E 路径，已排除清单自身与 `tmp/`；校验命令：
`/opt/anaconda3/bin/python3 -B` 读 `file_manifest.sha256` 后 `shasum -a 256 -c`
（cwd=E；路径相对 E）。
