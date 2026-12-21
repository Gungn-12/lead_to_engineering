# A15 配置说明（B6）

主配置：`coordination.v1.json`，`config_version=A15-CFG-B6-R1`，
`algorithm_version=A15-B6-R1`，`frozen=false`。

所有 `pairing.*` 数值均带 `value/unit/source/validation_status`，当前
`validation_status="example_not_frozen"`。它们是为了记录可复现接口检查而显式写下的提案，
**不是**在实测数据上训练、校准、独立验证过的阈值，也不是某项论文方法的完整复现。
未给真实标签/设备数据前不得在交接或提示中称为“已验证阈值”。

| 参数 | 提案值 | 单位 | 来源与含义 |
|---|---:|---|---|
| `max_time_diff_ms` | 600 | ms | 对齐起点（无 onset 时为重复边界 start）绝对差上限；必须小于测试周期一半时缺失第 5 次例才能无错位 |
| `min_overlap_iou` | 0.15 | 1 | 两侧重复区间的硬重叠下限，先由完整区间计算 IoU |
| `time_cost_weight` | 0.7 | 1 | 归一化绝对时间差项权重（除以 max_time_diff_ms） |
| `overlap_cost_weight` | 0.3 | 1 | `1 - interval_iou` 项权重 |
| `max_match_cost` | 0.9 | cost | 每格匹配的额外成本硬上限；高于此值不可配 |
| `skip_left_cost` | 1.0 | cost | 左侧空配罚值（首列/跳左转移累积） |
| `skip_right_cost` | 1.0 | cost | 右侧空配罚值（首行/跳右转移累积） |
| `ambiguity_margin` | 0.01 | cost | top-1/top-2 不同对齐成本差 `<= margin` 即拒绝全部匹配（0 也可拒完全并列） |
| `t3_wait_ms` | 3000 | ms | stateful `CoordinationLedger` 的事件 `end_ms + wait` 成熟/最终回执上限；不是已实测延迟界 |
| `alternating_max_overlap_ms` | 0 | ms | 交替时间线相邻轮的允许最大重叠；默认只允许首尾相接，不允许正重叠 |

`synergy.interval_convention=half_open_session_ms`，
`onset_difference_convention=shoulder_minus_arm`，
`bilateral_difference_convention=left_minus_right` 是单位/符号标签，不是统计阈值。
`minimum_common_valid_ms_for_metrics=0` 表示只接受严格正的共同有效交集长度；不用于外推缺失窗。

- `resolve_limits()` 读取本文件并返回不可变 `PairingLimits`。
- `pair_bilateral(..., limits={"max_time_diff_ms": ..., ...})` 可显式当次覆盖数值或断言
  `session_id/set_id/clock_group_id`；未知键/非法值抛 `CoordinationInputError`。
  结果中的 `limits` 是**实际使用的数值**；`config_version` 仍标记来源配置版本，
  因此报告覆盖实验时须同时写 `limits` 与覆盖原因，不能把它冒充基准版运行。
- `parameter_provenance()` 可复核 10 项参数的 unit/source/validation_status。
- 输入事件自带的 `mode` 必须与调用 mode 相同；同步/交替两套规则分别编码，交替不读取
  `max_time_diff_ms`/IoU/成本阈值。交替规则不产出实测质量/性能结论。

冻结建议（未完成）：用独立训练/校准协议逐动作、逐设备/佩戴条件测定 lag、重叠与空配成本，
在独立留出集报误配/漏配/拒判率后再把 `validation_status` 改为实测状态并冻结新 config_version；
在此之前保留 `example_not_frozen`，不得把本文件的数值宣称为训练所得。
