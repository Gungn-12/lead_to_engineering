# A18 · batch7_13 历史失败独立审计（八项 · 版本化基线方案）

任务源：`reports/parallel13/a18.md`。角色 A18；本目录为唯一新证据目录；另仅追加本角色交接报告末节。
**不是正式 A18 复验、不是验收放行、没有改源码/预期/黄金/配置、没有 git 写、没有全库重跑。**
原 8 个失败保持原红，只区分“已独立归因的历史基线漂移”与“未关闭的 H-2”。

## 已读材料

- 必读：`reports/codex_review/batch7_13/{A00集成复核验收.md,pytest.log,compare.json,checks.json,anchor.log,audit.json,history_probe.py,history_probe.json}`；
  `experiments/A00/batch7_12/historical_failures.json`；`00_任务管理/DeepSeek任务书/A18_独立验收与消融实验.md`；
  `reports/handoff/A18_交接报告.md` 末节。
- 上轮同名：`reports/codex_review/batch7_12/{pytest.log,双角色补修验收.md,...}`；
- 当前相关代码/测试/固定夹具和实现：`tests/pipeline/test_batch7_prepare.py`、`tests/unit/A18/test_batch{6,7_7c,7_overall}_acceptance.py`、
  `tests/integration/a18_acceptance/batch{6,7_7c,7_overall}.py`、`experiments/A00/batch7_prepare/{verify_batch7_prepare.py,build_batch7_prepare.py,python_expected_outputs.v1.json}`、
  `experiments/A16/round2/round2_integration_evidence.json`、`configs/A16/coaching.v1.json`、
  `experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`、`experiments/A15/reproduce_a09_integration.py`、
  `smartmuscle/repetitions/ledger.py`、`tests/unit/A11/test_a11_batch5_integration.py`。

## 结论（八项）

| H | 原失败测试 | 本轮独立实际 | 根因/结论 | 原测试仍失败？ | 新增/连带 |
|---|---|---|---|---|---|
| H-1 | `test_batch7_prepare` | `verify_all` 仅 `downstream_anchors_still_match=false`；4 leaf diff | A16 B6-R2→B7FIX-R5 版本漂移 | 是 | 否（A16 anchor） |
| H-2 | `test_batch6_summary...` | GAP-01 `not_reproduced`，rejected=`member_revision_mismatch` | **旧探针没投修订叶**；修正后 2 units/1 group；仍待 A09/A15 | 是 | 否 |
| H-3 | `test_batch6_known_defects...` | 缺陷 actual B7-R5；旧 pin 源行 0；A11 版本系列测试 exit0 | 历史版本 pin/A18 metadata | 是 | 否 |
| H-4 | `test_batch7c_summary...` | 7C 总11，pass7 fail1 blocked1 not_run2 | 同 H-5 7C-01 | 是 | H-5→H-4→H-7 |
| H-5 | `test_batch7c_versions...` | 7C-01 只差 3 个 A16 版本字段；6 阈值同；takeover=[] | 旧 A16 配置/anchor | 是 | 根 H-5 |
| H-6 | `test_batch7c_tampered...` | 基线 fail={7C-01}，注入后={7C-01,7C-02}；added={7C-02} | 旧 count==1 假设遇基线 fail | 是 | 由 H-5 连带 |
| H-7 | `test_batch7_overall_round_summaries` | overall 7C 传播 = 直接 7C = 7/1/1/2 | 同 H-4/H-5 | 是 | 由 H-4/H-5 传播 |
| H-8 | `test_batch7_overall_baseline...` | 自行遍历 21 refs：20 同 1 异（只 A16 config） | 旧 baseline 摘要 | 是 | 否 |

**本轮新失败 = 0**。独立解析 R13 `pytest.log`（8 failed/1600 passed）与本轮前日志 R12（8 failed/1578 passed）的失败 nodeid 集合完全相等，new/gone 均空。
没有重跑全库，当前 1600/8 是 R 的现成日志读数；不冒充本轮重跑。

## H-2 要点（最容易误读）

- 复跑历史探针 `_probe_known_defects`：`A15-B6-GAP-01` → `not_reproduced`，`rejected_reasons=["member_revision_mismatch"]`；代码只看 `"member_already_grouped" in rejected`。
- 原因：A15 修订后，旧 A18 探针**没有把 `rep-L1 revision=2` 投到 A09**；A09 当前有效叶仍是 `rep-L1 rev1`，所以正确拒绝。`not_reproduced` 是原因词变化，不是证明修好。
- 本轮独立修正流程（不改源）：
  1. 先投修订叶（A09 `ingest_candidates`）→ `event_units=3, bilateral_groups=0`，旧组 `bil-bg-a15-72d584b4…` `superseded_group_ids` 记录被替换；
  2. 再投 A15 新 receipts（默认增量）→ `event_units=2, groups=1`，active group `rep-L1 rev2 + rep-R2 rev1`；
  3. 另一条全新账本：投叶后仅用 A15 snapshot 的完整 receipts（2 张）做 `replan_pairing_receipts` → 同样 `2/1`；
  4. 已正确后再投旧首轮 receipt → `changed=false`、state 仍 2/1，新增 `member_revision_mismatch` 拒绝，旧组不复活。
- **结论仍是 blocked（未关闭）**：修正探针结果需 A09/A15 独立确认同一个账本、修订顺序和版本决定；不可把 GAP-01 旧 expected 自动刷新为 closed/not_reproduced。GAP-02 仍 open 不在此列关闭。

## H-1 与 H-8 明细

- H-1 当前 4 个 leaf diff（expected←old / actual←now）：
  1. `.a16_prompt_reference_write_order.round2_versions.algorithm` → `A16-B7FIX-R5`（旧 `A16-B6-R2`）
  2. 同 `.config` → `A16-CFG-B7FIX-R5`（旧 A16-CFG-B6-R2）
  3. 同 `.module` → A16-B7FIX-R5（旧 B6-R2）
  4. `.source_round2_evidence_sha256` → `00f5df8b…c2c606`（旧 `8c98f55b…4a6fca`，sha指向文件已变化）
  `verify_all` 除 `downstream_anchors_still_match` 外其余 checks 全 true；所有 4 diff 仅版本/摘要，无新数值/算法结果差异。
- H-8 独立递归：21 path refs，20 match/1 mismatch；仅 `configs/A16/coaching.v1.json`：旧 `a01aa629761d…`，实际 `128214128601…`。基线 digest 自身 sha `1f96240e…618e`不充作当前通过标准。

## H-4/H-5/H-7 动态结果

- `run_batch7_7c_acceptance()` 现得 `total11/pass7/fail1/blocked1/not_run2`（7C-01 fail,7C-09 blocked,7C-10/11 not_run）。
- 7C-01 expected/actual 字段 diff 正好 3：`a16_config_sha256`,`a16_config_version`,`a16_algorithm_version`。
- 六阈值完全相等：`feedback_min_evidence_quality=0.6, feedback_cooldown_ms=8000.0, feedback_cooldown_min_rep_gap=1,
  compensation_trunk_lean_deg=15.0, compensation_arm_forward_deg=25.0, fast_lowering_ratio_max=0.8`。
  `qualified_takeover_paths=[]` 相等；`test_only_qualification_path` 是 `fixture:test-only-qualified`。7C 汇总由 by_id 独立计数亦为 7/1/1/2。
- overall 的 `round_summaries["7C"]` 与 direct 7C summary 完全相等（只是传播）。`overall summary`仍 2 pass/2 blocked（不是新放行）。

## H-6 集合差集（不只是 fail 数量）

- 原基线失败集：`["7C-01"]`。
- 仅在内存 copy 把 `7C-02.decision_deep_equal_count` 设 0（不再碰源 expected），tampered 失败集：`["7C-01","7C-02"]`。
- added=`["7C-02"]`, removed=`[]`, retained=`["7C-01"]`。summary fail 1→2。
  说明“篡改仍会检出”但旧断言 `fail==1` 错在假定基线0；下一代必须断言集合差集、保留原7C-01，不得只数 fail。

## 运行与证据

从 E 运行（本轮已执行：主脚本 exit0；两项子命令 exit 1是预期失败、exit 0是A11通过）：

```sh
export TMPDIR="$PWD/experiments/A18/batch7_13/tmp"
export PYTHONDONTWRITEBYTECODE=1
/opt/anaconda3/bin/python3 -B experiments/A18/batch7_13/audit_batch7_13.py \
  > experiments/A18/batch7_13/run_audit.log 2> experiments/A18/batch7_13/run_audit.err
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q \
  tests/pipeline/test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q \
  tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route
shasum -a 256 -c experiments/A18/batch7_13/file_manifest.sha256
```

- 精确命令、cwd、exit code、stdout/stderr：`commands.json`、`run_audit.{log,err}`、`h1_prepare_expected_nodes_test.log{,.err}`、`h3_a11_version_target_test.log{,.err}`。
- 主要产物：`historical_matrix.json`（H表）、`baseline_plan.md`（版本化基线与审批方案）、`h1..h8*.json`、`historical_regression_delta.json`、`evidence_index.json`、`result_for_codex.json`。
- 输入前后 SHA-256：`input_sha256_before.json`,`input_sha256_after.json`；文件清单 `file_manifest.sha256`（排除自身与 `tmp/`）。
- **未覆盖**：没有跑全库、没有正式 A18 复验/报告生成/D2/冻结/生产接管/真机/A19；没做 A09/A15 独立同账本验收。未改任何 source/config/test/fixture/contract/Codex/旧实验，只有本 D 与交接报告末尾新增节。
