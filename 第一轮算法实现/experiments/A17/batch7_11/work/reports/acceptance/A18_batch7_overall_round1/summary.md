# A18 第 7 批整体独立验收 · A18-B7-ALL-R1

- rule `A18-RULES-B7-ALL-R1` · contract `1.0.0` · A17 末版 `A17-B7C-R1`
- generated_at_utc: 2026-12-21T11:36:35+00:00 · root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`

**官方 A17-01…04：4 项 = 2 通过 / 0 失败 / 2 阻塞。**
**整体结论：`blocked_not_all_passed`（`overall_pass=false`）。** 7A/7B/7C 的模块级、影子候选、提示层/testOnly 回退证据可复测；但 JS A09/A11/A16 端到端、生产 takeover 与 A17-03 候选过滤链仍未闭环。**不能宣布第 7 批整体验收通过。**

## 官方 A17 四编号

| 编号 | 状态 | 说明 |
|---|---|---|
| A17-01 | blocked | 同一固定向量逐步 Python↔JS：解码/特征/概率/类别/事件边界/修订/提示 |
| A17-02 | pass | 阈值等号/相邻浮点/平票/缺通道/错列序/截断；失败回退、无重复提示 |
| A17-03 | blocked | 短于 800ms/低于20°候选抵达新链；145°视觉候选；W 前后不变 |
| A17-04 | pass | 7A/7B/7C 各附 Node 版本命令输出；错配 MDF 拒绝；局部注入不能启用完整接管 |

## 三轮结果

- **7A** `A18-B7A-R1`: 10 pass /0 fail；模型/W/A10-A08 特征概率 class、阈值平票、MDF。
- **7B** `A18-B7B-R1`: 10 pass /0 fail /1 not_run；raw SMB1→decode→ingest→A08 candidate 29/29；7B-11 未运行。
- **7C** `A18-B7C-R1`: 8 pass /0 fail /1 blocked /2 not_run；14 decision deep equal、23/23 parity、30/30 mode、W 未改；生产 takeover 关闭。
- 所有 round parity 的 `first_divergence` 为 null；7A 86/86、7B 29/29、7C 23/23，Node v24.15.0。

## 无秤模块回归

- 算法 01–18 全部存在；入口符号 **51/51** 可调用，18 个算法测试目录均存在。
- `smartmuscle` 16 个子包；无 scale/support 模块、无 scale/A19 命名文件；`a19_included=False`，`scale_input_present=False`，`full_no_scale_chain_complete=False`。
- Python 分区结果：非 A17 目录 **1294 tests=1293 passed/1 failed**（唯一 A11 旧 pin A18-B6-D01）；A17 镜像 **22 passed**；A18 全部 **126 passed**；Node **65/65**；7C mode 30/30。合并覆盖 1316 tests=1315 pass/1 fail（非单命令运行）。
- A11 唯一失败：`tests/unit/A11/test_a11_batch5_integration.py:83-84` 仍断言 A09-B5-R1，实得 A09-B6-R1；不是 7C 功能回归。

## 第八批基线（A00-B7-I1，摘要已验证）

- A00 digest: `experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`；当前 SHA `1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e`。
- 校验路径引用 **21** 个，missing=0、mismatched=0；bundle 8 真 +2 fixture；A00 `A17_final=A17-B7C-R1`。
- digest 含 contract 6 文件 + contracts 树、4 份输入、A17 7a/7b/7c 与 A16 阈值参数 SHA、bundle index+manifest/forest、7A/7B/7C 输出、A17 7C manifest、W unchanged、no-scale chain。完整对象已嵌入本结果 `batch8_baseline.digest`，并另存 `batch8_baseline_reference.v1.json`。

## 阻塞项 / 未完成

- **OVERALL-B7-JS-FULL-CHAIN** (A17, blocking-A17-01): JS A09 RepetitionLedger/revision + A11 phases + A16 reference/review/update missing; 7A/7B/7C are round-level/shadow/testOnly, not one end-to-end chain.
- **OVERALL-B7-A17-03** (A17, blocking-A17-03): Short <800ms / low <20deg / 145deg visual candidate gate has no implementation/test evidence; W only read-only.
- **OVERALL-B7-PRODUCTION-TAKEOVER** (A17, blocking-production): production qualified_takeover_paths=[]; only testOnly harness can enter takeover; cannot be production qualification.
- **A18-B6-D01** (A11, high): stale A09-B5-R1 pin: full Python suite still 1 failed; not a 7C/7A function defect.
- **OVERALL-B7-REAL-DEVICE** (all, medium): no real device/browser/real audio/video/arrival timing/latency memory thermal; synthetic fixed vectors only.
- **CARRYOVER-7** (A05/A06/A15/etc, medium): A05 no deployable streaming model; A06 vqf absent; A15-B6-GAP-01/02; A16 real MDC; A00 runtime ModuleBinding; A19 not included.

## 最小失败样例

```json
[
 {
  "id": "A18-B6-D01",
  "owner": "A11",
  "nodeid": "tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route",
  "location": "tests/unit/A11/test_a11_batch5_integration.py:83-84",
  "expected": "A09-B5-R1",
  "actual": "A09-B6-R1",
  "classification": "stale_version_pin_not_business_regression",
  "next_action": "A11 refreshes pin / capability assertion"
 }
]
```

## 复现

`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_overall/run_batch7_overall_acceptance.py`

- 三轮报告：`reports/acceptance/A18_batch7_{7a,7b,7c}_round1/`
- 本轮总：`reports/acceptance/A18_batch7_overall_round1/{summary.md,batch7_overall_result.json,official_checklist.json,blockers.json,minimal_failure_examples.json,evidence_index.json,batch8_baseline_reference.v1.json}`
- 测试日志：`experiments/A18/batch7_7c/pytest_all_excluding_A17*.log`, `pytest_A17_mirror.log`, `node_tests_7c_mirror.log`, `experiments/A18/batch7_overall/test_summary.json`。
