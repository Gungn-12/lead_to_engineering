# A15 实验与复现证据（B6 / A15-B6-R1）

**证据等级**：确定性构造的合成肩/臂活动区间、左右事件、边界与误差半宽 +
真实 E 内 `smartmuscle.coordination`/`smartmuscle.core`/`smartmuscle.repetitions` 代码的实际调用。
没有真实设备、独立受试者、视频关键点、端侧、在线因果回放或预测性能实测。
所有数字只用于接口、符号、门控和幂等检查，不是临床/训练成绩。

## 可复跑命令（从 E 执行）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A15/ -q
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A15/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A15/reproduce_required_checks.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A15/reproduce_a09_integration.py
```

当前实际结果（详见交接报告/日志）：A15 单测 **50 passed**；必交逐条 JSON checks
**15/15 passed**；真实 A09 回写 9 组、未配对 1、`event_units=10`/`completed_roundtrip=19`，
原回执重放 `changed=False`；重复回执交真实 A09 不另加计数。

## 文件

| 文件 | 作用 |
|---|---|
| `minimal_example.py` / `minimal_example_output.json` | 从 E 可直接运行的最小三入口 + 真实 A09 写入例；输出数值是合成输入实际算得 |
| `required_checks.json` | 必交三条 + 状态/T3/T4/交替的可复查输入、预期、实际、数值容差/离散断言，15 条 |
| `reproduce_required_checks.py` | 重建 `required_checks.json` 的确定性脚本；任何 check 失败返回非 0 |
| `a09_integration_evidence.json` | 真实 A09-B5-R1 `ingest_pairing_receipts` 写入、重复回执、歧义拒绝的真实输出证据 |
| `reproduce_a09_integration.py` | 重建上项和 T4 接口缺口复现 |
| `unresolved_interface_gap.json` | **A15-B6-GAP-01**：A09 当前没有 receipt revision/retract API 的合成最小复现 |
| `validation_iteration_history.json` | 首轮 44/6、二轮 49/1、三轮 50/0 的首个偏差、原因、处理（未删测试/未挑样本） |
| `minimal_failures.json` | 最终单元/check 未解失败空列表；指向 T4 上游接口缺口，不冒充已解 |
| `logs/` | 实际 pytest 原始日志与 JUnit，三轮迭代、A09 回归、ruff、reproduce 日志；没有用历史指标代替本次运行 |
| `logs/retest_20261221T1142/` | 同日再次下发第六批后的复测：A15 50 passed、必交 15/15、A09 回归 90 passed、全库 1223 passed、最小输出字节相同；见 `recheck_summary.json` |

## 关键判定（只合成）

- 右 10 次、左缺 #5、2000 ms 周期、默认 600 ms 提案容差：9 配，仅 `R5` 右空；
  `L6-R6` 起不按序号串位；真实 A09 写入 9 groups，`event_units` 从 19 到 10，
  `completed_roundtrip` 仍 19，重复 receipts 不重计。
- 两个等成本对齐（初始 `L1/R9` 对 vs `L2/R9`，gap=0）：status ambiguous，0 accepted match，
  3 张 pending 单成员 receipt，真实 A09 groups 仍 0、event_units 仍 3。
- 左-右启动差 +120±40、up 时长差 +30±60：`onset=[80,160]` 不含 0 →
  唯一 `left_started_later`；`up=[-30,90]` 跨 0 → uncertain，无 slow claim；
  交换后 onset=-120、up=-30（区间分别反号）且唯一 `right_started_later`。
- 同侧 shoulder [0,100)/arm [50,150)：IoU=1/3；两个空活动+显式 valid → iou null,
  empty_union True；两个非空不相交 → iou 0.0, empty_union False；两个上臂返回
  unavailable/not_shoulder_arm_pair，不触发双侧比较。
- 独立标定/参考、clock_group、site、countable 任一缺失/冲突：blocked，不硬配；
  可解释的 unpaired/阻断回执是单成员，不会误建 group。
- `CoordinationLedger` 重复 message id 同内容幂等、异内容冲突；同 event revision 更新重算，
  旧 revision 忽略；换 session/set 清空且旧消息拒绝；断流保留完整史/去重、清 watermark
  并重新全史判断；乱序 seq/start 接受且标记；T3 wait 到期前无最终 receipt；
  `t3_wait_ms=500` 到期 R1 单一 unpaired，重复 watermark 不重发；T4 revision 改配发新
  pairing_version 并标 `requires_replay`。
- 交替模式不共用同步 lag/IoU；缺失对应事件不按序号硬配，strict adjacency 破碎 → ambiguous。

## 缺口与不冒充

- A09 当前 receipt API 不能 retract 旧 group；T4 改配同一 A09 ledger 会留旧组并拒绝新
  `member_already_grouped`。完整复现与建议见 `unresolved_interface_gap.json`/交接报告 §5。
- 没有真实视频/轨迹，`shoulder_arm_metrics` 恒 `trajectory_status=unavailable`。
- 未运行独立实测、在线 T1/T3 因果、端侧、A00 runtime 集成、A04/A11/A12/A13/A16 真消费者；
  A09 集成是真实代码离线调用，不是实时系统验收。
- 所有阈值是 `configs/A15/coordination.v1.json` 的 `example_not_frozen` 提案；
  非法/修改配置不会自动训练或冻结模型。
