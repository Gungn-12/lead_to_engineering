# A00 repair16 · 跨水位配对快照顺序 · **阻塞待两端交付**

D=`experiments/A00/batch7_16`，E=`/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`。
本轮已发布 `contract.md`（2026-12-23 16:28:56，末行独立 `READY`），并完成 A00 自身的
约定、装配入口、回归与修前证据。**A09/A15 的 batch7_16 未交付，最终联合验证未运行。**

## 已完成（A00 自己）

- `contract.md`：A15 `CoordinationSnapshot.snapshot_seq` + 每 receipt 的
  `payload["pairing_order"]`（`a00.pairing_order.v1`）+ A00 envelope
  `a00.ordered_pairing_snapshot.v1`；A09 双完整替换入口的 `(generation,snapshot_seq)` 原子门槛、
  旧代/旧序、同水位新序、失败不消耗序号、空/未结算、旧无块兼容。**发布后未改约定**。
- `smartmuscle/pipeline/pairing_order_16.py` 与其在 `smartmuscle/pipeline/__init__.py` 的导出：
  `build_pairing_order`, `ordered_pairing_snapshot_envelope`, `submit_pairing_snapshot`；
  未改 A09/A15 实现、生产开关或公共契约。
- `tests/pipeline/test_pairing_order_16.py`（19 个 pytest 项）：真实 A15→A00→A09 合成场景，
  两入口、原 pair.py 探针、seen/unseen、正反序、同水位修订、失败重试、reset_stream 等待/
  低水位/旧代迟到、撤配/恢复、混合/篡改顺序拒绝原子性、重复静默、scope 隔离。
- `docs/integration/pairing_order_16.md`：唯一推荐调用、重置边界、可/不可保证范围。

## 修前证据（16:22/16:31/16:35，A09/A15 尚未改源码）

- `pair_before.json` 退出0（原 `reports/codex_review/batch7_14/pair.py`）：
  watermark 延迟向量 4 行 `seen=False` 从 units 2→3（replan/replace × 正/反序）；
  `seen=True` 行仍2→2。见 `before_summary.json`。
- `verify15_before.json` 退出0：旧回归 19/19 true；`watermark_observation_only` 已暴露上述
  2→3 向量（必须修后另判，不能把旧 19/19 当已修）。
- `targeted_before.log`：`tests/unit/A09 tests/unit/A15` 249 passed。
- `pytest_before.log`/`pytest_blocked.log`：新 A00 回归当前 19 failed，根因是
  A15 仍无 `snapshot_seq`/无 `pairing_order` 块、A09 仍未实现本约定；这是依赖未交付的阻塞，
  不是声称修后失败可接受。`pytest_before.exit`/`pytest_blocked.exit` 均为1。
- `source_before.sha256` 与 `source_after_wait.sha256` 相同（ledger、state、pair.py、verify.py
  在等待期无变化）。

## 阻塞事实与复跑入口

约定 READY 后，按任务每20秒检查、最多20分钟（约 16:31:40–16:51:40，60 次）；
`experiments/A09/batch7_16`、`experiments/A15/batch7_16` 及两份 `file_manifest.sha256`
始终不存在（`wait_for_deliveries.json`，含复查时间点）。**没有跑最终联合验证**，因此没有
`joint_validation.json`、`test_after.*`、`verify15_after.*`、`deliveries.json`，也不能写
“修后 19/19 通过 / 两端 manifest 匹配”。没有改任何其他角色文件、没有发送消息或启动代理。

一旦 A09/A15 两份交付及 manifest 出现，从 E 运行：

```bash
bash experiments/A00/batch7_16/rerun_joint_validation.sh
```

脚本先 `shasum -a 256 -c` 两份各自 manifest（不通过则退出），再执行
`tests/pipeline/test_pairing_order_16.py`、原 `pair.py`、原 `verify.py`、定向 A09/A15 测试、
`run_joint_validation.py` 并写 `*_after.*` / `joint_validation.json`。届时需要核对结果、
补 `deliveries.json`/`result_for_codex.json`/README，再追加 A00 交接与最终 manifest。

## 其余文件

`contract.md`、`run_joint_validation.py`（状态轨迹脚本）、`wait_for_deliveries.json`、
`command_records.json`、`source_*`、`result_for_codex.json`、`file_manifest.sha256`。
未做全库 pytest、D2、正式 A18、冻结、生产接管、A19、真机或 GAP-02 关闭；仅合成上下文。
