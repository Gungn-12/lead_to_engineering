# experiments/A09 — 证据与复现（A09-B7-R5；第 4 批基线 + 第 5 批 A13 + 第 6 批 A15 + 第 7 批返修/复核 02/03/04/06）

> 全部为合成接口样例 + 保存预测复核；没有真实传感器、重训、端侧或独立实测。

## 运行（从 E）

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"

# 建样例（只写 experiments/A09/samples/）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/build_samples.py

# 保存预测历史复算（只读上游 CSV，写 historical_split_check.json）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/run_historical_check.py

# 本任务测试（junit 写到 experiments/A09/pytest_results.xml）
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider \
  tests/unit/A09/ -q --junitxml=experiments/A09/pytest_results.xml

# 第五批：A13 真实候选 -> A09 的 21 项检查（合成 A13 关键点帧）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/run_a13_integration_check.py

# 第六批：A15 真实配对回执 -> A09 的 26 项检查
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/run_a15_integration_check.py

# 本角色 file_manifest
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/make_manifest.py
```

本轮（B5）结果：**90 passed, 0 failed, 0 skipped**（exit 0，0.41 s；Python 3.13.9，
pytest 8.4.2，jsonschema 4.25.0）。日志 `pytest.log`、JUnit `pytest_results.xml`。
A13 回接检查 **21/21 passed**，见 `batch5_a13_integration_check.json`。

全库回归（B5）：`938 passed, 1 failed`（29.78 s）——唯一失败是
`tests/unit/A18/test_batch4_acceptance.py::test_batch4_known_a09_notice_defect_minimal`，
该 A18 第 4 批验收用例**固定断言已修复的旧 A09 `to_a00_notice()` 缺陷仍存在**；
A09 已按 A00/A18 的 repair_request 修复 `to_a00_notice()`（补 `affected_ids/reason/
revision_time_ms`），该用例需 A18 下一轮刷新（A09 未越权改 A18）。
排除该陈旧用例：`938 passed, 1 deselected in 30.09s`
（`full_repo_pytest_excluding_stale_a18.log`）。`full_repo_pytest.log` 是含该
已知失败的全库日志。B4 的 500 passed 历史日志已被 B5 覆盖，B4 记录见 A00
`experiments/A00/batch4_integration/`。

本轮（B6）结果：**94 passed, 0 failed, 0 skipped**（exit 0，0.46 s），其中新增
`test_a15_pairing_integration.py` 4 条；A15 回接检查 **26/26 passed**
（`batch6_a15_integration_check.json`）；`tests/unit/A15` 回归 50 passed。
全库回归：**1226 passed, 1 failed**（32.11 s）——唯一失败是
`tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route`
固定断言 `A09 MODULE_VERSION == "A09-B5-R1"`；A09-B6-R1 正常升版后需 A11 更新
其 batch5 版本 pin（A09 未越权改 A11）。排除该条：**1226 passed, 1 deselected**
（32.26 s，exit 0）；日志 `full_repo_pytest_b6.log` /
`full_repo_pytest_b6_excluding_stale_a11.log`。上一轮 A18 旧缺陷用例已由 A18
自行刷新（closure probe），本轮不再失败。

**第七批返修第一轮（P4 · T4 双侧改配）**：先复现（`batch7_01/p4_reproduction_before_fix.json`，
B6：旧 L1-R1 组留、新 L1-R2 回执 `member_already_grouped`/changed=false）→
修复（成员 revision 校验 + `replan_pairing_receipts` 原子快照重配 + superseded
group 历史 + `pairing_replan` RecomputeNotice）→ 回放
（`batch7_01/p4_after_fix.json` status=pass）：旧组移除，新组 L1(rev2)-R2，
event_units 2 / completed 3 / groups 1，重放 changed=False，fresh rebuild 计数相等。
A09 单测 **99 passed**（0.45 s，新增 `test_pairing_revision.py` 5 条）；A13 回接
21/21、A15 回接 26/26 仍通过。全库回归 **1349 passed, 8 failed**（38.76 s）：
失败为并行 A11/A16/A17/A18 修复后的历史快照/期望未刷（含 A18 batch6 仍记
`A09-B6-R1`）；无 A09 单测失败，日志 `full_repo_pytest_b7_01.log`。

**第 7 批复核 02 · phase 1（P4a）**：先复现（`batch7_02/p4a_before_fix.json`：经
replan 得 L1-R2 units=2 后，把原始旧快照再 replan → units 3、groups=[]、history/notice
各增 1）→ 修复（`replan_pairing_receipts`/`replace_existing=True` 在任何撤配前
验证快照新旧/成员 revision，失败原子返回 `changed=False`, notes 含
`stale_pairing_snapshot_rejected:*`，不清 active 组、不写 history/notice）→
回放 `batch7_02/p4a_after_fix.json` 10/10 checks：old_after_new changed=False
units=2 group=L1-R2，history=1/notice=4 不变；官方 `edge.py` A09 四步结果同
（`edge_py_a09_after_fix.json`）。A09 单测 **103 passed**（0.45 s，新增 4 条 P4a
测试，test_pairing_revision.py 共 9 条）。全库 1383 passed / 9 failed（40.73 s，
并行 A17/A16/A18 快照过期，无 A09 失败；`full_repo_pytest_b7_02.log`）。

**第 7 批第一阶段 followup（A09.1a/1b）**：先复现（`batch7_03/a09_1_before_fix.json`：
给 paired 回执换新 id、删 group_event_id，或声明 paired 只剩一个成员，两 API
均把有效 L1-R2 组撤掉、units 2→3、history 1→2、notice 4→5）→ 修复
（`_invalid_snapshot_reason` 补齐 paired 成员数/group_event_id/role 校验，全部
在任何状态变更前整份拒绝）→ 回放 `batch7_03/a09_1_after_fix.json`
（12/12 checks，status=pass）：四 case×API 均 before==after（units2，组
L1-R2，history/notice/evidence/receipt_results 不变）；官方 business.py A09
子集 `business_a09_after_fix.json` 同。A09 单测 **106 passed**（0.47 s，新增 3
条，test_pairing_revision.py 共 12 条；官方 `business.py` 的 A16 反例不在本角色
范围）。全库 1387 passed / 8 failed（39.25 s，并行 A16/A18 快照过期，无 A09
失败；`full_repo_pytest_b7_03.log`）。官方 `verify.py`：A09.1a=true、A09.1b=true，
control.stale/withdraw_restore=true（`batch7_03/verify_after_a09_1.json`）。

**第 7 批第一阶段补修 04（A09 Spec1）**：先复现（`batch7_04/a09_conflict_before_fix.json`：
在 L1/R2 上补 L2，新 L2/R1 回执沿用同一 `group_event_id` → 两 API × 两顺序
均 changed=True，组变 L2/R1，units 3 不变但 history 1→2、evidence 4→5、
notice 5→6）→ 修复（抽出与重建共用的 canonical
`bil-{sanitize_id_token(group_event_id)}`；新增 `_snapshot_group_conflict_reason`
在写入前模拟 rebuild 的组键/成员冲突，含不同原始键规范化碰撞 → 整份 atomic
拒绝）→ 回放 `batch7_04/a09_conflict_after_fix.json`（12/12 checks，status=pass）：
conflict 4 例 changed=False、before==after、notes 含 group_event_id_conflict；
control 4 例两组可建且重复幂等。`batch7_04/verify.py` exit0，`batch7_03/verify.py`
仍 exit0。A09 单测 **118 passed**（0.49 s，新增 12 参数化用例）；A13 21/21、
A15 26/26、tests/unit/A15/test_a09_receipts 3 passed；全库 1432 passed/8 failed
（并行 A16/A18 旧快照；`full_repo_pytest_b7_04.log`）。

**第 7 批追加补修 06（A09 Spec3 混合模式同号）**：先复现
（`batch7_06/a09_mixed_before_fix.json`：同步 L1/R2 + L2 后，新 L2/R1 取同
group_event_id 改 alternating+keep_side_counts → 两 API 两顺序都 changed=True
并写入 alt 关系，evidence4→5 notice5→6）→ 修复（`_group_identity_aliases`
统一 raw / sanitize / bil- 实际存储键别名，跨 sync+alternating 统一身份冲突
前置校验）→ 回放 `batch7_06/a09_mixed_after_fix.json`（12/12 checks，status=pass）：
conflict 4 例 changed=False、before==after（units3、只同步组、无 alt、历史1、
证据4、通知5）；control 4 例不同组号仍合法，alt 关系建立、units3、重复幂等。
A09 单测 **134 passed**（0.53 s，16 新增参数化用例）；A13 21/21、A15 26/26、
test_a09_receipts 3 passed；官方 batch7_06 verify 的 A09 四项全 true
（`verify_batch7_06_after.json`；其余失败为并行 A17/A16），batch7_03/04 verify
仍 exit0。按指令未在共享目录跑全库。

## 文件

| 文件 | 内容 |
|---|---|
| `samples/` | 24 份冻结合成样例 JSON + `index.json` + README（18 份 B4 + 3 份 B5 A13 回接 + 3 份 B6 A15 回接） |
| `build_samples.py` | 样例生成器（带离散断言；可重建） |
| `historical_split_check.json` | 保存预测复算结果：before 3079 → after 3139；双边界 TP 3106（before 2995）；FN 34 / FP 0；双边界 FN 67 / FP 33；F1 0.994613 / 0.984157 |
| `run_historical_check.py` | 复算脚本（只读 `../05_训练数据…/评估/事件匹配明细.csv`、`../06_算法研究与复算/长段拆分对照.csv`） |
| `minimal_failures.json` | 失败列表为空 + 边界反例（预期拒判/边界通过，不是失败） |
| `pytest.log` / `pytest_results.xml` | 本轮 A09 命令输出（134 passed）与 JUnit |
| `full_repo_pytest.log` / `full_repo_pytest_excluding_stale_a18.log` | B5 全库回归历史日志 |
| `full_repo_pytest_b6.log` / `full_repo_pytest_b6_excluding_stale_a11.log` | B6 全库回归（含 A11 版本 pin 失败 / 排除后 1226 passed） |
| `batch5_a13_integration_check.json` / `run_a13_integration_check.py` | 第五批 A13→A09 回接 21/21 checks |
| `batch6_a15_integration_check.json` / `run_a15_integration_check.py` | 第六批 A15→A09 回接 26/26 checks |
| `make_manifest.py` / `file_manifest.sha256` | 本角色 116 个文件的 SHA-256 |
| `acceptance_map.json` | A09-01..04 + B5 A13 + B6 A15 + B7 P4 → 测试/样例/状态的机器可读映射 |
| `batch7_01/p4_reproduction_before_fix.json` / `p4_after_fix.json` / `reproduce_p4.py` / `run_p4_after_fix.py` | P4 先复现→修复回放证据 |
| `batch7_02/p4a_before_fix.json` / `p4a_after_fix.json` / `reproduce_p4a.py` / `run_p4a_after_fix.py` / `edge_py_a09_after_fix.json` | 复核 02 P4a 陈旧完整快照先复现→修复证据 |
| `full_repo_pytest_b7_02.log` | B7-R2 全库回归日志（9 并行快照失败） |
| `batch7_03/a09_1_before_fix.json` / `a09_1_after_fix.json` / `business_a09_after_fix.json` / `reproduce_a09_1.py` / `run_a09_1_after_fix.py` | 复核 03 A09.1a/1b 先复现→修复证据 |
| `full_repo_pytest_b7_03.log` | B7-R3 全库回归日志（8 并行快照失败） |
| `batch7_04/a09_conflict_before_fix.json` / `a09_conflict_after_fix.json` / `reproduce_a09_conflict.py` / `run_a09_conflict_after_fix.py` / `verify_batch7_04_after.json` / `verify_batch7_03_after.json` | 补修 04 Spec1 组号冲突先复现→修复证据 |
| `full_repo_pytest_b7_04.log` | B7-R4 全库回归日志（8 并行快照失败；历史） |
| `batch7_06/a09_mixed_before_fix.json` / `a09_mixed_after_fix.json` / `reproduce_mixed_conflict.py` / `run_a09_mixed_after_fix.py` / `verify_batch7_06_after.json` / `source_sha256.txt` | 补修 06 Spec3 混合模式同号先复现→修复证据与源码摘要 |

## 必交用例位置

| 任务书用例 | 测试位置 | 断言 |
|---|---|---|
| A09-01 主段 [0,3000)，间隙 [600,800)、[1500,1700) → 三段；恰 500 允许、499 不切 | `test_historical_split.py` 全文件；样例 `02_merged_split_historical.json` | 精确边界 0.0 ms 容差；随机差分对拍 `复算长段拆分.py::split` 200 例 |
| A09-02 同间隙 top_hold / bottom_release+往返 / FLEX 未标定；重复替换消息不累计 | `test_deployment_split.py` 全文件；样例 03/06/07/08 | top_hold→A11 不拆；bottom_release+trusted→2 子段；未标定→拒拆 1 次；重复提交 3 次 `changed=False`、count 2 |
| A09-03 两相机+一臂环只算一次；左臂掉线保留右臂独立事件；保存预测 3079→3139、3106 双边界 | `test_multisource_counting.py`；`test_historical_reproduction.py`；样例 11/12/16 | 3 源 1 事件；1 长 2 短 → pending review；3079/3139/3106 从保存 CSV 重算 |
| A09-04 第五批 A13、第六批 A15：同次去重、回执重放两次、同步一汇总、保留分侧边界 | `test_reserved_entries.py`、`test_bilateral_receipt.py`；样例 12/14/15 | 回执重放 changed False；event_units=1；成员边界 18000–19500 / 18050–19600；单侧空配仍是 1 |
| 有状态：重复消息 / 切场次 / 断流重置 / 乱序 | `test_revision_pending_and_state.py` | 幂等；`start_session` 清空后旧 session 消息拒绝；`reset_stream` 仅拒 pending；逆序候选与正序一致 |
| 200 ms 证据窗 50 ms 容差（示例值） | `test_deployment_split.py::test_evidence_interval_tolerance_is_configurable_and_not_wild` | 610–790 匹配 600–800；700–900 不匹配 → pending |
| **第五批 A13→A09**：两相机+臂环同一次、遮挡、无视觉独立、仅 A09 写计数 | `test_a13_vision_integration.py`（8 例）；`run_a13_integration_check.py`；样例 19/20/21 | 真实 A13 代码输出直入 A09；3 来源 1 事件；全遮挡 0 新事件且主路仍 1；部分遮挡主路+可见视觉=2；无 vision 主路=1；A13 不写 counts |
| A00-B4 反馈：to_a00_notice 完整字段 | `test_revision_pending_and_state.py::test_to_a00_notice_*`（2 例） | 含 affected_ids/reason/revision_time_ms/set_revision；A00 适配器接受拒判、同 id 修订、拆分 |
| **第六批 A15→A09**：真实配对回执；同步汇总、交替按侧、空配留痕、重放幂等 | `test_a15_pairing_integration.py`（4 例）；`run_a15_integration_check.py`；样例 22/23/24 | 19 叶→9 组 event_units 10；成员边界/revision 不变；交替 4 叶 event_units 4、alternating_relations 2；单侧 unpaired reason；重放 changed False |

## 证据等级与边界

* `synthetic_interface_sample`：合成候选/证据经真实 `RepetitionLedger` 代码。
* `saved_prediction_replay_no_retraining`：只读保存的 A08 离线预测/匹配明细，
  运行历史拆分规则，与 `长段拆分对照.csv` 逐项对照；**不是本轮重训、因果流式、
  端侧或真实设备成绩**。
* 第五批：已接 **A13-B5-R1 真实代码输出**（确定性合成关键点帧，不是真实视频）。
* 第六批：已接 **A15-B6-R1 真实 `pair_bilateral` 输出**（`bilateral_relation_receipt`）：
  同步 group 一览；交替关系 `AlternatingRelation` 不折成汇总；`receipt_results`
  持久留痕；重放幂等。
* 第七批返修 1：P4 T4 改配已修（`replan_pairing_receipts` + member revision
  校验 + 历史/通知）。
* 第 7 批复核 02 phase 1：P4a 陈旧完整快照已改为原子拒绝（保留新配对/计数，
  不写历史/通知）。仍剩 **A15-B6-GAP-02**（A09 leaf 缺校准/参考/clock
  context，交 A00/A04/A15）、A00 runtime 注册、未冻结阈值、无真实设备/视频。
  详见 `docs/modules/A09.md` §9–13 与交接报告。
