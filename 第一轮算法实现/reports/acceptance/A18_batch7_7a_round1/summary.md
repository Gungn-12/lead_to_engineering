# A18 第七批 7A 独立验收 · A18-B7A-R1

- rule_version: `A18-RULES-B7A-R1` · contract: `1.0.0`; **仅 7A** (A17 `A17-B7A-R1`)
- root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`
- generated_at_utc: 2026-12-21T10:20:22+00:00
- 这里的 7A-01…7A-10 是 **A18 自己的 7A 验收细分编号**（A17 未定义单独的 7A 编号）；官方 A17-01…04 的 7A 对应子集另见 `a17_checklist`，**不是**全项通过。

**7A 验收：10 项 = 10 通过 / 0 失败 / 0 阻塞。**
**7B 流与事件、7C 提示与接管未运行；全量 A17 清单未完成。**
全库 Python 复跑 **1272 tests = 1271 passed / 1 failed**；唯一失败是既有 A11 pin（A18-B6-D01）未修；deselect 后 1271 passed/1 deselected。本轮 A18 7A 新 12 tests passed。

## 按 7A 细分编号

| 编号 | 状态 | 结论 | 证据 |
|---|---|---|---|
| 7A-01 | 通过 `pass` | 7A-01 模型清单：8 真（A10 full 1 + A08 7）/2 fixture，A05 不导出 | 6 paths |
| 7A-02 | 通过 `pass` | 7A-02 bundle 完整：manifest/forest/source/leaf 和/hash 全过 + export --check 16/16 | 5 paths |
| 7A-03 | 通过 `pass` | 7A-03 列序/单位/维度/类别顺序（A10 14维；A08 7 mode）与 Python spec 全等 | 5 paths |
| 7A-04 | 通过 `pass` | 7A-04 MDF: A10 welch_v04/whole_session；故意错配 MDF 拒绝加载 | 5 paths |
| 7A-05 | 通过 `pass` | 7A-05 阈值等号 <= 左支/相邻 float32；真实 A10/A08 阈值 9 数值对照 | 6 paths |
| 7A-06 | 通过 `pass` | 7A-06 类别平票：精确 [0.5,0.5]→class_order 首类 alpha/tie true；1e-12 边界 | 5 paths |
| 7A-07 | 通过 `pass` | 7A-07 Python↔JS 固定向量 86/86；离散全等，浮点最大 1.776e-15 | 6 paths |
| 7A-08 | 通过 `pass` | 7A-08 失败拒绝与 7B/7C guard：14 类错误码/缺通道/截断；processBlock 未实现 | 6 paths |
| 7A-09 | 通过 `pass` | 7A-09 Node 版本/命令/日志重跑：v24.15.0；copy test 31/31；A17 log 31/11 | 8 paths |
| 7A-10 | 通过 `pass` | 7A-10 W 源文件只读复核：5 个 hash 与 A17 source audit 相同 | 5 paths |

## 关键实测

- **模型清单**：8 真 bundle = A10 full 1 + A08 causal deployment_full 7；2 fixture 明确 `fixture=true,deployable=false,evidence_level=synthetic_fixture_not_a_source_model`；A05 明确不导出（no_deployable_frozen_model, 63 given +63 auto 离线研究）；A05 无 bundle。
- **完整性**：10 bundles manifest/forest SHA 与 index一致，source weights/card SHA 8/8 校验；forest counts n_nodes/n_leaves 与 manifest一致，叶分布和 1；`export_model.py --check` 16/16；A17 7A file_manifest 75/75；leaf sums ≤2.22e-16。
- **列序/维度**：A10 14 列 names+units 与 Python EMG_FLEX_WS spec 全等；A08 7 mode 特征名/单位/维度与 `feature_names_units('causal_streaming',mode)` 全等：10/35/10/45/20/45/55；offset 都是 [-8,-6,-4,-2,0]（无正 offset）；class_order: A10 5 类、A08 全 [0,1]。
- **MDF**：A10 `welch_v04` / `whole_session` / feature_version 2.0.0+welch-v04；A08 无非必要 MDF（profile None）。`loadModel(...expect.mdf_profile='history_bin256')` 拒 `model_compatibility_mismatch`，issue field=`feature_spec.mdf_profile`, expected history_bin256, actual welch_v04。
- **阈值等号**：node 固定树 x=1.0 -> class alpha（<= 左支），next float32 up→gamma，down→alpha；x=1.0000000000000002（round 到 float32 1.0）→alpha；y=-2→beta/up→gamma。真实 A10 tree0/feature5/218086 与 A08 emg_imu root node feat18/threshold 0.000512: 9 variants；equal/down 同支、up 换支；数字最大差 A10 1.11e-16、A08 0。
- **类别平票**：tie fixture [0.5,0.5]→alpha(class_order 首类,index0,tie=true,top_gap0)，x=2→[1,0]tie false；top gap 恰 1e-12 仍 tie，2e-12 不 tie；eps=1e-12。
- **Python↔JS**：`node ... run_parity_7a.mjs --out <A18 path>` 重跑 86/86 checks, first_divergence=null, max_abs_diff=1.7763568394002505e-15；69 discrete、16 float_array、1 float_scalar；A10 feature max 1.78e-15 / prob 1.11e-16；A08 float 0；Python 独立复算 A10 feature vs gold 0、prob ≤1.4e-17；node vs Python feature 1.78e-15/prob1.11e-16。
- **拒绝/guard**：dimension/order/missing channel/inconsistent MDF/truncated forest/digest/fixture-deployable 等 14 failure_input case；node test copy 31/31；processBlock/finalizeSet→A17_7B_NOT_IMPLEMENTED（7B/7C 未实现）。
- **Node/日志**：node v24.15.0 darwin-arm64；A17 node log 31 pass/0 fail；pytest A17 log 11 passed；final_verification 6 step 全 exit0；A18 自己 Node 测试 copy 31/31；A18 parity CLI exit0；A17 export --check 16/16。复制的是 A17 的 deployment/tests 到 `experiments/A18/batch7_7a/copied_tree` 并重定向路径常数到副本，避免写 A17；原 A17 日志只读核过。
- **W 未变**：source_audit 的 5 个 W hash 重新计算一致；filters 系数 band/notch50/notch60 与 A07 相同项 True；index.src.html hash match。未在 W 执行/写入。

## 官方 A17-01…04 的 7A 子集（不是全项）

- **A17-01**：full_status=`not_run`；7A_subset=`pass`；7A verified: A10/A08 特征、概率、类别 86/86 Python↔Node parity；**未覆盖（7B/7C）**：decode; event boundary; revision; prompt
- **A17-02**：full_status=`not_run`；7A_subset=`pass`；7A verified: threshold equal, float32 adjacent, class tie, missing channel, wrong feature order, truncated forest reject；**未覆盖（7B/7C）**：failure fallback; no duplicate prompt
- **A17-03**：full_status=`not_run`；7A_subset=`not_run`；7A verified: None；**未覆盖（7B/7C）**：short <800ms / <20deg candidate reaches new detection; 145deg gate removal; W before/after full behavioral
- **A17-04**：full_status=`not_run`；7A_subset=`pass`；7A verified: 7A Node v24.15.0 command/output; wrong MDF rejected; 7B/7C still not enabled；**未覆盖（7B/7C）**：7B and 7C Node commands/output

## 未完成 / 阻塞 / 限制

- **7B-7C-NOT-RUN** (A17, blocking-whole-A17): only 7A accepted; full A17-01..04 not complete; 7B stream/event and 7C prompt/override are not implemented.
- **A05-NO-MODEL** (A05/A17, medium): A05 has no deployable frozen streaming model; not exported (correctly reported).
- **A18-B6-D01** (A11, high): prior stale A09-B5-R1 pin remains from B6; not changed by A17 7A.
- **7B-7C-not-run**：7A only: processBlock/finalizeSet intentionally throw A17_7B_NOT_IMPLEMENTED; no stream/watermark/event/revision/phase nor prompt/override/rollback.（A17）
- **A05-no-deployable-model**：A05 has no frozen deployable streaming model; not exported. Given/auto models are offline research/backtest.（A05/A17）
- **no-real-device**：No real device/browser/WebView/video/sensor; 7A uses synthetic fixed vectors and frozen models; no independent measurement.（A17/all）
- **source-model-generalization**：A10 full and A08 deployment_full are not holdout-evaluated in source; this round is not performance evidence.（A10/A08）
- **prior-stale-A11-pin**：Previous A18-B6-D01 A11 old A09-B5-R1 pin remains open in earlier suite; not changed by 17.（A11）
- **prior-gaps**：A15-B6-GAP-01/02, A06 vqf, A11 four-stage, A10 nested A08, A16 real MDC and A00 runtime remain from earlier batches.（A09/A15/etc）

## 失败样例 / 证据

本轮 7A 无 fail；`minimal_failure_examples.json=[]`，`defects=[]`。既有 A18-B6-D01/A15-GAP 等前批问题不归 7A，见 blockers/prior refs。

- 逐项 expected/actual/evidence sha：`results_by_id.json`；完整：`batch7_7a_result.json`；`a17_checklist.json`。
- Node 原始独立输出：`experiments/A18/batch7_7a/node_parity_7a_result.json`、`node_facts_7a.json`；命令日志：`node_parity_7a_run.log`、`node_test_copied_tree.log`、`export_check_7a.log`、`probe_7a_run.log`。
- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7a/run_batch7_7a_acceptance.py`
- Node 特殊复跑：`node deployment/cli/run_parity_7a.mjs --out experiments/A18/batch7_7a/node_parity_7a_result.json --quiet`；`node experiments/A18/batch7_7a/probe_7a.mjs`；copy mirror `node --test deployment/tests/*.test.mjs`。
