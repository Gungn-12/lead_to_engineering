# A09 冻结事件样例（第四批，供 A10/A11，留 A13/A15 入口）

全部为**合成接口样例**（`evidence_level="synthetic_interface_sample"`），
不是真实传感器/模型实测。JSON 含真实输入、期望（`expected`）、实得
（`actual`）与离散断言（`discrete_assertions`，`tolerance_ms=0.0`）；所有
`expected == actual`（`expected_equals_actual=true`），且样例内
`repetition_records` / `bilateral_group_records` 已过 A01 `validate_record`。

| 文件 | 用途 |
|---|---|
| `01_single_event.json` | 单次事件：1 个主候选 → `rep-main-1`, confirmed/countable, A01 repetition record |
| `02_merged_split_historical.json` | 历史离线规则：[0,3000) 两间隙 → [0,600),[800,1500),[1700,3000)；父 superseded；仅复算 |
| `03_merged_split_deployment.json` | 部署保护拆分：底部释放+方向往返 → [0,600),[800,3000) 两子段，旧父 superseded |
| `04_duplicate_message.json` | 同 candidate 重放 → 幂等，不累计 |
| `05_parent_child_replacement.json` | 先 pending，T3 证据到达后原子 revision；旧父 superseded；notice/replacement record |
| `06_top_hold_route_a11.json` | top_hold 不拆，1 个 completed event + `HandoffRecord(target=A11)` |
| `07_flex_uncalibrated.json` | FLEX 未标定 → 拒拆，保留 1 个 completed event；pending=0 |
| `08_conflict_pending.json` | bottom_release 与 top_hold 冲突 → pending + T2 冻结 flags |
| `09_bilateral_sync_one_event.json` | A15 回执同步配对：2 成员 → `event_units=1`，成员边界保留 |
| `10_alternating_per_side.json` | 无回执交替：按侧 left=2/right=1，不自行配对 |
| `11_left_dropout_right_event.json` | 左臂掉线：右臂独立事件保留；断流重置拒判 pending |
| `12_vision_optional_candidate.json` | **第五批预留**：两相机视觉候选 + 臂环 → 同一事件去重 |
| `13_vision_occluded.json` | 遮挡证据 `unavailable/visual_occluded` → 0 事件，不编候选 |
| `14_pairing_receipt_replay.json` | **第六批预留**：配对回执重放两次 → 仍 1 个汇总事件 |
| `15_single_side_empty_pair.json` | 单侧空配 → 不建组，独立右臂仍计 1 |
| `16_one_long_two_short_review.json` | 一长对两短 → pending 审核叶，不把视角数累加 |
| `17_count_classes.json` | 四类计次 completed/attempt/non_target/pending 互斥 |
| `18_pending_timeout_and_set_end.json` | 水位超时/组末拒判 → retracted 不计次 |
| `19_a13_vision_multisource_dedupe.json` | **第五批**：真实 A13 `visual_candidates` 两相机候选 + 臂环 → 1 事件 |
| `20_a13_occlusion_main_independent.json` | **第五批**：A13 全遮挡 unavailable 证据 → 0 新事件，主路仍 1 |
| `21_a13_no_vision_and_vision_only.json` | **第五批**：无视觉 main 独立 1；A13 可见循环视觉独立加 1 |
| `22_a15_sync_pairs.json` | **第六批**：真实 A15 同步回执 2 pairs → 2 汇总 group，event_units 4→2；重放不重计 |
| `23_a15_alternating_side_counts.json` | **第六批**：A15 alternating 回执 → 不折成汇总；event_units=4、alternating_relations=2、by_side 2/2 |
| `24_a15_unpaired_empty_side.json` | **第六批**：A15 单侧空配 → unpaired 留痕、无 group、独立叶仍 1 |

- 索引：`index.json`（24 份，`module_version=A09-B7-R5`、`contract_version=1.0.0`；18 份 B4 + 3 份 B5 A13 回接 + 3 份 B6 A15 回接）。
- 复建（从 E）：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/build_samples.py`。
- 回归：`tests/unit/A09/test_samples.py` 对拍文件与当前代码重建结果、断言与 A01 校验。

给 A10/A11 的消费方式：读 `steps[-1].actual.repetition_records` 作为 A01
`repetition` 记录（只用 `status=="confirmed" and countable==true` 的叶；
`refused` / `pending` / `superseded` 父段不要当有效叶）；需要新 revision/
通知时读 `recompute_notices`。`history_events` 里有旧 revision（历史不重写）。
