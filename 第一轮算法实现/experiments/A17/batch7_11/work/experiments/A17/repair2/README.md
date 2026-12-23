# A17 batch7_02 phase 1 · S3a S3b S4a S4b S4c（A17-B7C-REPAIR2-R1）

仅本轮 5 项；D2 chain integration **未做**。before = 复核 `edge_node.json` 逐对象相等。

- `before/edge_node_before.json`：修改前复现；`before/regression_before_fix.log`：新回归 6 fail。
- `after/edge_node_after.json`：修改后 edge；`after/regression_after_fix.log`：6/6 pass。
- `after/gapAtEnd_detail.json`：S4b before pending {1,1,1} → resolved3 / remaining 0 / gaps3 / wm300。
- `after/final_verification_repair2.json`：all_exit_zero=true，计数与 before→after 表。
- `after/node_test_after_fix.log` 92/92、`pytest_after_fix.log` 32 passed、`replay100_after.json` 100/100、
  `after/mode` 30/30、`after/round3` 18/18、`after/round2` 33/33、7a/7b/7c 回归日志。
- `finalize_repair2.py`、`file_manifest_repair2.sha256`（328 项）。

## 五个修复的 after 值

| 项 | before | after |
|---|---|---|
| S3a switchNegative | boxes1, detector_ms null, out_of_order_buffered:emg:50>0 | boxes75, 7500ms, 无 out_of_order |
| S3a switchSame | boxes1 | boxes75, candidates1 |
| S3b missingPolarity | mode emg_imu_flex pol1 | `A17_FLEX_POLARITY_REQUIRED`，状态不变 |
| S4a ordered/reordered | false / true | false / false |
| S4b gapAtEnd | wm100, boxes1, acceptedSteps1, pending 忽略 | wm300, boxes2, acceptedSteps2, pending resolved 3, gaps3 |
| S4c offsetGap | [100,200) | [1100,1200) |

改动仅：`deployment/src/shadow_session.mjs`、`deployment/src/ingest_state.mjs`、新增两个测试/一个 pytest 文件、docs/handoff/config（本轮）。旧 round3/round2/repair1/7a/7b/7c 证据保留。
production takeover 仍关闭 (`qualified_takeover_paths=[]`)；无 App/ Git/ A19/ 其他角色。
