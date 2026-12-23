# A09 · batch7_15 · 拒绝完整配对快照中的矛盾声明

**角色** A09 · **批次** batch7_15 · **日期** 2026-12-23
**模块版本** 仍 `A09-B7-R5`（本轮未 bump） · **状态** 修复完成、`verify_after` exit0/19 全 true。
**工作根 / cwd** `E=/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`；
`TMPDIR=E/experiments/A09/batch7_15/tmp`（绝对路径，空）、
`PYTHONDONTWRITEBYTECODE=1`、`/opt/anaconda3/bin/python3 -B`、
pytest `-m pytest -p no:cacheprovider -q`。开工 UTC
`2026-12-23T08:04:03.917911+00:00`（`started_at_utc.txt`）。
只写 `smartmuscle/repetitions/ledger.py`、`tests/unit/A09/test_pairing_revision.py`、
`docs/modules/A09.md`、`experiments/A09/batch7_15/` 和交接追加；未改 A15/其他模块、
公共契约、旧测试断言/期望、旧证据或配置；未跑 run.sh/mirror.py/全库；未提交 Git、
未联网/安装/登录/外发/VM/启动其他代理，未做 D2、A18 正式验收、冻结、生产接管、真机或 A19。

## 0. 复现命令（全部从 E 执行）

```sh
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$PWD/experiments/A09/batch7_15/tmp"
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_15/extra.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_15/verify.py
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q \
  --tb=short tests/unit/A09 tests/unit/A15/test_a09_receipts.py
```

- 修前原始 stdout/stderr/exit 在 `extra_before.*`、`verify_before.*`、
  `new_regression_before_fix.*`，副本在 `before/`；修后在 `*_after.*`、`pytest_after.*`
  与 `after/`（涉及 pytest 的文件按原名带 `pytest_...`）。`commands.json` 有逐条
  argv/cwd/exit/stdout/stderr。
- 修前：`extra.py` exit0，`verify.py` exit **1**（19 checks 中 `failed` 3 项：
  `A09.clear_member_ids`、`A09.clear_member_ids_fresh_id`、`A09.paired_plus_unpaired`）；
  修后：两者 exit **0**，`verify_after` **19/19 true、failed=[]**（prior_15、A15.chain、
  A15.reset 均 true）。
- 修前：`extra` 16 个 A09 case ×4 行（2 API×正反序）=64 行；三组各 0/4 ok。
  修后：三组各 4/4 ok、共 64 行全 ok。逐行前后对照在 `before_after_contrast.json`。

## 1. 修前复现（A09-B7-R5 + batch7_14 已有修复）

1. **clear_member_ids**：A15 用 X7 左 v1 [3000,4200]、Y8 右 v1 [1000,2200]
   在 `advance_watermark(9000)` 出两张 **unpaired**（旧快照，保留不投递）。
   Y8 v2 [3020,4220]：A15 `ingest(...,message_id='Y2')`、A09 `ingest_candidates`
   同步右叶，再交 `fresh` 完整快照 → units=1、group X7/Y8。旧右回执仅把
   `payload.member_ids=[]`，但 `member_roles={'rep-Y8':'right'}`、`side='right'`、
   `side_revision=1`、source_ids 仍指 rep-Y8。旧实现 `_invalid_unpaired_snapshot_reason`
   的 `if not member_ids: return None` 放行；连同旧左递送时把有效组撤掉：
   `changed=True、units 1→2、unchanged=False、accepted 非空`（4 例）。
2. **clear_member_ids_fresh_id**：同上矛盾右回执换新 evidence id 单独提交，
   仍被放行（4 例 units1→2）。旧逻辑不依赖历史摘要/特定 ID/字段序/固定侧别，
   因为它根本不检查空成员分支的其余字段。
3. **paired_plus_unpaired**：`fresh` 的真实同步 paired 回执 + 旧左 unpaired 回执
   （X7 rev1 与当前叶修订相同）混合。旧实现保留 group、units=1，但
   `receipt_results` 同现 `grouped` 与 `unpaired`，`unchanged=False` 且 accepted 新
   evidence 非空；4 例 `ok=False`。

新增回归（先加在 `test_pairing_revision.py`、修前运行）：
**24 failed / 0 passed**（`new_regression_before_fix.stdout.txt` exit1；24 = 8
clear_member_ids×two-revision-variants + 12 fresh-id/换侧/改名 + 4 paired_plus_unpaired）。

## 2. 最小修复（仅 `smartmuscle/repetitions/ledger.py`）

- `_invalid_unpaired_snapshot_reason` 的空 `member_ids` 分支不再直接 None：
  - `member_roles` 非空 → `invalid_pairing_snapshot_unpaired_empty_member_declaration_conflict`；
    显式非 Mapping → `..._member_roles_type`；
  - 仍存在 `side`/`side_revision`/`left_id`/`left_revision`/`right_id`/
    `right_revision` 任一非 None 声明 → 同一
    `invalid_pairing_snapshot_unpaired_empty_member_declaration_conflict`；
  - `source_ids` 只是溯源，单独非空**不**拒绝；真正无成员（member_roles
    空/缺、无身份声明）的 empty trace 与 `[]` 主动撤配仍合法。
- `_invalid_snapshot_reason`：累计 `unpaired_members` 与 `seen_members`（所有 paired，
  含 sync/alternating）；循环结束后交集非空 → 
  `invalid_pairing_snapshot_member_paired_unpaired_conflict`。成员不能在同一完整
  快照同时 grouped 与 unpaired；循环后判定与遍历/evidence-id 顺序无关。
- 所有检查仍在 phase1（evidence 写入、receipt 退休、history、notices 之前）：
  失败返回 `changed=False`、`accepted_evidence_ids=()`，notes 为
  `stale_pairing_snapshot_rejected:<reason>`；active groups、leaves、counts、
  evidence digest/content、retired receipts、history、notices、clock/counter 不变。
- 保留：上轮 stale_revision / missing_side / bool / string / roles_conflict /
  no_side_revision / stale_plus_fresh / valid_unpaired / empty_withdraw /
  empty_memberless / legit_empty_trace / current_unpaired / replay / clear_roles_only
  全部原有用例；默认增量 append 路径未改；同步/交替既有约定保留。

## 3. 修后结果

- `extra_after.stdout.json`（`extra.py` exit0）：16 A09 case ×4 = 64 行全 ok；
  三组失败组均 ok（4/4），notes：
  - clear_member_ids 与 clear_member_ids_fresh_id：`stale_pairing_snapshot_rejected:invalid_pairing_snapshot_unpaired_empty_member_declaration_conflict`
  - paired_plus_unpaired：`stale_pairing_snapshot_rejected:invalid_pairing_snapshot_member_paired_unpaired_conflict`
  - 三组均 `changed=False, accepted=[], unchanged=True, units=1`。
- `verify_after.stdout.json`：**19/19 true，failed=[]，exit0**。`watermark_observation_only`
  仍保留 [2,3] unseen/[2,2] seen（本轮不修 ordering）。
- `new_regression_after_fix`：**24 passed**；`pytest_a09_after`：**184 passed**；
  组合命令 `pytest_after`（A09 + A15/test_a09_receipts）：**187 passed in 0.63s**；
  A15 receipts 3 passed；ruff All checks passed。
- 新回归覆盖：8 = `clear_member_ids`（api×reverse×side_revision 是否 coincidentally
  match；含仅清 member_ids 但仍 roles/side 指向旧成员）；12 = fresh-id 单独提交 +
  换左/换侧 + 改名 role；4 = paired_plus_unpaired（混合 valid paired+old unpaired，
  两 API、正反序）；全状态 equality 用 `_batch7_14_observable_state`（active_reps
  to_dict、evidence content、clock/counter）。
- 源摘要（`source_sha_before/after/compare.json`，23 文件）：
  - `smartmuscle/repetitions/ledger.py` 1ba1593289fa… → **1ab5e20b906699ace058fd1193832f60e60c832bdbcadb9bf60ee69741bf43244**
  - `tests/unit/A09/test_pairing_revision.py` 0f25abbaac63… → 00c43b1516f1…
  - `docs/modules/A09.md` 64fd34565c3f… → 1a2f0a587046…
  - 其余 20 项未变（包括 A15 state.py 本轮未变）。`MODULE_VERSION` 仍 A09-B7-R5；
    未改 config/公共契约/A15。

## 4. 未覆盖 / 限制

- `watermark_observation_only`：5000 ms 之后迟到的 2700 ms 成熟子集（成员 revision
  仍匹配）unseen 2→3、seen 2→2。不属本轮 revision 校验，未改排序/重置；留
  A00/A09/A15 集成决定。
- GAP-02 context 仍缺（body_site/calibration_id/calibration_version/reference_id/
  clock_group_id 由 A00/A04/A15 包装）；本轮不涉及。
- 历史 8 个失败（`reports/codex_review/batch7_15/pytest.log` 的 1641 pass/8 fail 背景）保留；
  本轮未跑全库，未开展 D2、A18 正式验收、冻结、生产接管、真机或 A19。
- D 交付全部文件由 `file_manifest.sha256`（相对 E，排除自身与 tmp）记录；
  `before/` `after/` 是修前后原始输出的分目录副本；
  `result_for_codex.json` 为机器可读结论。
