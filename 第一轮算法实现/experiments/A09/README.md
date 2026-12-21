# experiments/A09 — 证据与复现（A09-B6-R1；第 4 批基线 + 第 5 批 A13 回接 + 第 6 批 A15 回接）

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

## 文件

| 文件 | 内容 |
|---|---|
| `samples/` | 24 份冻结合成样例 JSON + `index.json` + README（18 份 B4 + 3 份 B5 A13 回接 + 3 份 B6 A15 回接） |
| `build_samples.py` | 样例生成器（带离散断言；可重建） |
| `historical_split_check.json` | 保存预测复算结果：before 3079 → after 3139；双边界 TP 3106（before 2995）；FN 34 / FP 0；双边界 FN 67 / FP 33；F1 0.994613 / 0.984157 |
| `run_historical_check.py` | 复算脚本（只读 `../05_训练数据…/评估/事件匹配明细.csv`、`../06_算法研究与复算/长段拆分对照.csv`） |
| `minimal_failures.json` | 失败列表为空 + 边界反例（预期拒判/边界通过，不是失败） |
| `pytest.log` / `pytest_results.xml` | 本轮 A09 命令输出（94 passed）与 JUnit |
| `full_repo_pytest.log` / `full_repo_pytest_excluding_stale_a18.log` | B5 全库回归历史日志 |
| `full_repo_pytest_b6.log` / `full_repo_pytest_b6_excluding_stale_a11.log` | B6 全库回归（含 A11 版本 pin 失败 / 排除后 1226 passed） |
| `batch5_a13_integration_check.json` / `run_a13_integration_check.py` | 第五批 A13→A09 回接 21/21 checks |
| `batch6_a15_integration_check.json` / `run_a15_integration_check.py` | 第六批 A15→A09 回接 26/26 checks |
| `make_manifest.py` / `file_manifest.sha256` | 本角色 69 个文件的 SHA-256 |
| `acceptance_map.json` | A09-01..04 + B5 A13 回接 → 测试/样例/状态的机器可读映射 |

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
  持久留痕；重放幂等。仍未关闭 A15-B6-GAP-01（receipt 改配/撤回）、GAP-02
  （A09 leaf 缺校准/参考/clock context）、A00 runtime 注册、未冻结阈值；无真实设备/视频。
  详见 `docs/modules/A09.md` §9–11 与交接报告。
