# A00 · batch7_12 单独集成复核与缺失时标诊断补齐（A00-B7-12-RECHECK-1）

| 项 | 值 |
|---|---|
| 记录 | **`A00-B7-12-RECHECK-1`**；依据 `reports/repair12/a00.md`、`reports/codex_review/batch7_12/双角色补修验收.md`；沿用 `A00-B7-09-GUARD-1` |
| 日期 | 2026-12-23 · Asia/Shanghai |
| 范围 | A11/A17 上轮定向通过后的 A00 集成复核；只补低优先级缺失时标诊断和持久化回归。仍仅默认 CSV、原生网格、连续时钟的 **A02→A08→A09→A10→A11 离线部分链**；无生产/整体验收 |
| 结论 | A11 10 文件按约定口径 c26f3cfb… 与 batch7_11 收据一致，和上轮仅 state.py 变化；A00 时标错误已带真实通道名，58 条 offline 测试全过；四份 verify 均 exit0，`verify10.advisories.A00.channel_named=true`，`verify09.synthetic_A00_rejected` 六项 true；`R/revisions.py` 48/48、`R/clock_bounds.mjs` 240/240。8 项历史失败仍保留未改。 |

## 1. A11 版本核对

**算法口径**（A11 `result_for_a00.json` 明文）：收集 `smartmuscle/phase` 下全部普通文件
（排除任何 `__pycache__`），按 E 下 POSIX 相对路径升序；每行
`<file sha256> + 两个空格 + 相对路径`，LF 连接，末尾无换行，对 UTF-8 bytes 做 SHA-256。
独立重算 10 文件：**`c26f3cfb36836be5f07803ce3aa2e74d9005436cea969acb26f48c15200d790e`**，
与 `experiments/A11/batch7_11/result_for_a00.json` / `upstream_snapshot.json` 一致；
不是 A00 之前自报的不同格式 tree 值，不能互换。A11 仍 `A11-B7-R1` / `A11-CFG-B5-R1`。

开工（07:59，尚未改任何代码）与收尾独立重算结果相同；与 A00 上次交付
`experiments/A00/batch7_09/a11_source_snapshot_compare.json` 的逐文件对比：
**仅 `smartmuscle/phase/state.py` 改变**（`f9f60c948e6815bfd2ae7382b6595b4ac7cf74789e24d292fb4097b0f7ad730a`
→ `1cbf9f1e07f5b8937695e72c03527179d4425543d20a8e152f205c74c70e881e`；10/10 其余相同）。
A09/A10/A13 按同一 receipt 口径重算均与记录相同：A09-B7-R5 9 文件
`c135a7bd…cd15`，A10-B5-R1 7 文件 `5768ad55…3a29`，A13-B5-R1 9 文件
`db8a9520…8656`；未改 A09/A10/A13/A11 源。完整字段见 `a11_version_audit.json`。

### 1.1 真实 pipeline 调用点（A11 / A17 边界）

- 实际接入：`smartmuscle/pipeline/offline_assembly.py:861` `phase.turn_candidates(record,
  signals, strategy="historical")` → `:862` `phase.resolve_phases(record, candidates,
  cls["predicted_class"], None)`。这是**纯函数**，`vision=None`、无 `next_rep`；
  没有调用 `PhaseLedger`，没有 `message_id` 或显式 A11 `revision` 给 A11。
- 全 `smartmuscle/pipeline/**/*.py` 的 `PhaseLedger`=0 命中、`next_rep`=0 命中；
  `message_id` 仅 `offline_assembly.py:1152` 的 A08 chunk `push_samples` 发送 id
  `offline-chunk-{k}`，不是 A11。`revision` 命中是 A00 `RevisionLedger`/调度
  `recompute_repetition(revision:int)` 与 A09 records，不是 `PhaseLedger.observe(revision=...)`。
- 因此普通重试不会由本次调用方升级为 A11 显式新修订；显式 revision、消息 ID 去重、
  下一动作修订、历史指纹与 reset 都由 A11 独立契约/探针覆盖。
  `R/revisions.py` 48 组全过（`unchanged and reuse_fresh` 48/48）：同一历史内容换
  message_id/无 message_id/带/不带显式修订都按 A11 契约处理；显式 `v1 stale_revision`、
  `v2 revision_conflict`（状态保持 B）、`v5 session_switch` 接受见 `revisions_after.json`。
  这是**独立 PhaseLedger 探针**，不是 A00 调用路径。
- A17 独立适配层为 JS（`deployment/src/shadow_session.mjs` 等），pipeline 无 Node/
  `subprocess` 调用、无 ShadowSession/JS A17 接入口；A17 仍是独立适配/协议检查，
  未接入 A00。两者百场 3165 相同只作计数核对，**不推断逐事件跨端一致**。
  核查见 `integration_boundary_audit.json`。

## 2. 本轮修复：按通道命名缺失时标诊断

修前（独立 `C/batch7_10/spec/guard_check.py`，真实 SIM02 加载结果仅内存改
`imu.t_session_ms=None` / 含 `None` item，offline+chunks 共4例）：四例都正确抛
`OfflineInputError`，但 reason 为 `stream has no t_session_ms` 或
`t_session_ms contains a non-numeric/missing value`，`channel_named=false`。
`guard_check_before.out/.err/.exit` 已存（exit0；advisory 不决定 exit）。

最小修复仅两处：`_clock_array(stream, channel)` 在 `t_session_ms` 缺失/非数值
消息加 `<channel>:`；`validate_offline_clock` 以当前循环通道传参，没有硬编码 imu。
不改加载器/算法/阈值。修后 `guard_check_after.out` 四例
`reason="imu: stream has no t_session_ms"`（none）或
`"imu: t_session_ms contains a non-numeric/missing value"`（bad_item），
`channel_named=true` 4/4。测试进一步参数化 `channel∈{emg,imu,flex}` ×
`none/bad_item` × `offline/chunks`=12 条，确认诊断跟随实际通道，而非只满足 imu。

`tests/pipeline/test_offline_assembly.py` 36→58（新增22）：
- 上述 12 条通道名/缺失时标断言（`_guard_call` 同时断言 `_run_detection` 和
  `RepetitionLedger` 调用 0 次）；
- 现有非有限/缺失 `available_at_ms`、`coverage_right_ms`、`sample_count` 测试补全
  `via∈{offline,chunks}`（原只有 offline）；half 单路/三路×两入口仍全拒；
- 正常 native 两入口仍 29 events/`imu9_bp`；shift 错位、delay(available 360100)
  两入口仍拒；样本长度/空流/源绑定/局部磁场/时钟/配置回归保留。
修前在加入新回归测试后 `pytest_offline_assembly_before.log`：**12 failed / 46 passed**
（失败全为通道名缺失）；修后 `pytest_offline_assembly.log` **58 passed**。

## 3. 修前/修后验证（全部不带 --saved）

从 E，`PYTHONDONTWRITEBYTECODE=1`、`TMPDIR=E/experiments/A00/batch7_12/tmp`，
`/opt/anaconda3/bin/python3 -B`：

| 验证 | 修前 stdout / exit | 修后 stdout / exit |
|---|---|---|
| `C/batch7_09/verify.py` | `verify09_before.json` 15/15 true, exit0；synthetic_A00_rejected 六项全 true | `verify09_after.json` 15/15 true, exit0；六项仍全 true（six expected keys checked in `review_fields_assertions.json`） |
| `C/batch7_10/verify.py` | 17/17 true, exit0；**advisories.A00.channel_named=false** | 17/17 true, exit0；**advisories.A00.channel_named=true** |
| `C/batch7_11/verify.py` | 17/17 true, exit0 | 17/17 true, exit0 |
| `C/batch7_12/verify.py` | 7/7 true, exit0 | 7/7 true, exit0 |
| `C/batch7_10/spec/guard_check.py` | exit0；4 例 channel_named=false | exit0；4 例 channel_named=true |
| `R/revisions.py` | 48/48 + explicit cases pass（exit0） | 48/48 + same explicit（exit0） |
| `R/clock_bounds.mjs` | n240, interrupts192, failed0（exit0） | 同（exit0） |

修前/修后所有 stdout、stderr、exit 均落 D（`verify09_*` 等配对）。修前四份 verify
已 exit0——本轮的缺陷是 advisory，不是退出码；`review_fields_assertions.json` 断言：
`set(verify09_after.synthetic_A00_rejected) == {half_offline,half_chunks,nonfinite_offline,
nonfinite_chunks,right_nan_offline,right_nan_chunks}` 且全 true，并且
`verify10_after.advisories["A00.channel_named"] is True`；没有只看退出码。

**修后必跑 pytest**（同一命令，全部 target）：
`tests/pipeline/test_offline_assembly.py tests/pipeline/test_candidate_assembly.py
tests/unit/A11 tests/unit/A09 tests/unit/A10 tests/unit/A13
tests/unit/A14/test_a14_tempo.py` → **486 passed in 65.62s, exit0**
（offline 58、candidate 12、A11 130、A09 134、A10 71、A13 63、A14 tempo 18 合计）。
未跑共享全库或 A17 全套、不启动 A18 正式验收；`R/pytest.log` 的 1578 passed/8 failed
是 reviewer 全库记录。

## 4. 回放、与旧 A00 / R_a00 留档比较

从 D 原样复制 `batch7_09/run_offline_assembly.py`（`eb704824…0373`）到 D 并从 E
运行（输出只写 D，`run_offline_all.exit=0`）。结果：
- SIM02 offline 29 candidates→29 events，chunks 29 events；all `curl`/`imu9_bp`/
  available；phase 29 pending `vision_unavailable`；prompt0；alignment valid。
  两个 `*_session_result.json` 与上一轮 7_09 **byte/JSON 完全相同**；
  与 R/a00 留档按 reviewer 项目根路径归一后也完全相同（原字节差只来自镜像路径）。
- 百场 100/100、3165 candidates→3165 events，phase available2506/pending659，
  prompt 0；events snapshot、prompt snapshot 与 7_09 与 R/a00 逐字节相同。
  `current vs previous` 的 3165 classification labels/status/path/rep_id/source_ids/
  visible_time 差计数全 **0**；confidence 84 events（36 场）浮点末位不同，最大绝对差
  **2.220446049250313e-16**（首处 sess-05d… ordinal1）；class sha 36 场随该抖动改变，
  其余字段无差。对 R/a00 留档也是只差 confidence（本次101条，max 2.22e-16；
  reviewer 记录 97 条、36场/97，一致量级）；不承诺跨运行浮点完全相同。
  `classification_sha` 变化均来自 confidence 1 ULP，不改标签/状态/路径/来源。
- `chunks` vs `offline` 原始差异：candidate hash 不同；29 event id、29 classification
  rep_id、29 phase rep_id 不同（A08 offline `a08-causal-emg_imu-0000` 与 chunks
  `a08:emg_imu:sess-…:c1` identity namespace）。首个具体字段仍是
  `events.snapshot[1].id` (ordinal1)。按 ordinal 归一后 events/phase/classification
  items 全等，labels/status/path 精等，confidence max diff 0.0；引用一致性：两边
  phase rep_id、classification rep_id 都按序等于 events id，source_ids 均非空。
  证据 `chunk_comparison.json` / `reference_consistency.json`。
- 零提示仅因 A14/A16 未接，不能验证反馈策略；未接 next_rep，A11 状态修订不作用于
  本次离线输出；A15/GAP-02/反馈等 blocked 未改。

## 5. 8 项历史失败（本轮无新增，旧期望未改）

`R/compare.json failed_same=true`；8 个测试名与上一轮相同，全部**非本轮新增**。
逐项期望/实际/版本依据/范围/归属/待确认见 `historical_failures.json`；摘要：

| # | 测试 | 期望 → 实际 | 归属/下一步 |
|---|---|---|---|
| H1 | `tests/pipeline/test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine` | `all_checks_ok true`（A16-B6-R2 各 anchor）→ false；现行 A16-B7FIX-R5/CFG-B7FIX-R5，旧 evidence sha 8c98…→00f5…（仅4字段） | A00/A16；版本化新基线，保留旧期望 |
| H2 | `tests/unit/A18/test_batch6_acceptance.py::test_batch6_summary_10_pass_no_checklist_fail` | defects 全 open → `[open,not_reproduced,open]`；A15-B6-GAP-01 不复现（A09 replan/B7-R5） | A18 + A09/A15 确认 GAP-01 closure |
| H3 | `…test_batch6_known_defects_and_minimal_examples` | A18-B6-D01 actual A09-B6-R1 → A09-B7-R5（expected_by_test A09-B5-R1） | A18/A11 刷新版本 pin |
| H4 | `…test_batch7_7c_acceptance.py::test_batch7c_summary_scope_and_no_false_end_to_end` | 7C pass8/fail0 → pass7/fail1（7C-01） | A18/A16，H5 同根 |
| H5 | `…test_batch7c_versions_thresholds_and_config` | A16-CFG-B6-R2 / A16-B6-R2（a16_config sha a01aa6…）→ CFG-B7FIX-R5 / B7FIX-R5（128214…） | A18/A16；versioned 7C baseline |
| H6 | `…test_batch7c_tampered_expected_detected` | 篡改后 summary.fail==1 → 2（基线 7C-01 已有 fail 1） | A18；修版本基线后 |
| H7 | `…test_batch7_overall_acceptance.py::test_batch7_overall_round_summaries` | 7C pass8/fail0 → pass7/fail1，H4 同根 | A18/A16 |
| H8 | `…test_batch7_overall_baseline_digest_verified` | 21 refs all ok → validated 21, all_refs_ok false；唯一 mismatch `configs/A16/coaching.v1.json`；旧 A16_threshold_source B6-R2 | A18/A00/A16 版本化 digest |

未改黄金文件/旧断言，不把这些说成通过。受影响范围均为 A18/A00 历史基准测试，
不阻断本节默认离线子链或上述定向验证；H1 是 A16 准备向量（不是 A18 7C），
H2–H8 为 A18 历史断言。H2 的 `not_reproduced` 可能代表老缺陷被后续修好，需
A18/A09/A15 确认；其余主要是 A16 版本/配置 baseline 过期。

## 6. 变更与证据

| 文件 | SHA-256 |
|---|---|
| `smartmuscle/pipeline/offline_assembly.py` | `3fa4d613e84b933ccc4b84a88139adf16e730e609293d6ece3bf04bea5fee702` |
| `tests/pipeline/test_offline_assembly.py` | `65825b0d8770cec7ffb00fd6de3ee34a179c20d76e2591383489820bc77a5eb5` |

仅改这两个 A00 授权文件；未改根 README、integration_log、A11/A17、默认启动/旧候选/
旧实验/基线/模型/原数据。D=`experiments/A00/batch7_12/`：`verify{09,10,11,12}_{before,after}.{json,err,exit}`、
`guard_check_{before,after}.{out,err,exit}`、`pytest_offline_assembly{_before}.log`、
`pytest_required.log`、`test_results_offline_assembly*.xml`、`run_offline_assembly.py`、
`run_summary.json`、`single_session_result.json`、`chunks_session_result.json`、`hundred_*`、
`chunk_comparison.json`、`reference_consistency.json`、`previous_round_comparison.json`、
`archive_comparison.json`、`a11_version_audit.json`、`integration_boundary_audit.json`、
`historical_failures.json`、`review_fields_assertions.json`、`revisions_{before,after}.json`、
`clock_bounds_{before,after}.json`、`result_for_codex.json`、`file_manifest.sha256`。

**未覆盖/限制**：A04/A05/A06/A13/A14/A15/A16/A17 与反馈/GAP-02/A15 排序仍未接；无
生产 takeover、D2、A18 正式复验、无秤冻结、A19；A17 未接入 Python pipeline，不得用
百场总数推逐事件一致；Python 百场无 next_rep，A11 修订契约是独立 probes。
