# A11 证据索引

所有内容均是本地、离线证据，只写到本目录/测试/模块/文档。原始数据只读。

| 文件 | 证据等级 | 内容 |
|---|---|---|
| `historical_single_turn_metrics.json` | 保存预测选择 + 原始波形只读复算 | 3,106 双边界匹配；整体/非弯举/弯举与五动作 MAE |
| `historical_single_turn_predictions.csv` | 同上 | 3,106 行逐段参考分界、候选换向、绝对误差 |
| `synthetic_checks.json` | 确定合成 | 1 s+5 s 自适应、600 ms 顶端保持、分母/末锚点 |
| `minimal_failures.json` | 负控 + 已知偏差 | 固定窗口偏晚、缺 FLEX/轴退化/遮挡/未闭合的拒判 |
| `minimal_example.py/.log/.json` | 确定合成 | 两个公开入口的最小调用和 A01 `validate_record` 结果 |
| `reproduce_historical.py` | 可复跑 | 从 E 读取上游数据、重放 3,106 段，写指标/CSV |
| `reproduce_synthetic.py` | 可复跑 | 重造扩展/负控/锚点证据 |
| `acceptance_map.json` | 映射 | 任务 A11-01..04 与测试/证据对应 |
| `scope_audit.json` | 自审 | 本批改动是否仅在授权路径 |

从工程根执行（禁用字节码与 pytest 缓存）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/reproduce_historical.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/reproduce_synthetic.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A11/ -q
```

历史固定窗在 1 s 上举+5 s 下放合成例上必然最早只能返回约 1200 ms；extended 在
明确 target 或宽窗可用时约 1020 ms（仍在目标约 16.7% 的容差内），并把底部未闭合
保持 pending。**不要**把合成例或历史单换向 MAE 当作完整四阶段、设备、在线或
端侧性能。

## 第五批证据（`batch5/`，当前 A11-B5-R1）

第 4 批根目录文件保留为历史快照。第五批用子目录避免覆盖旧证据：

- `batch5/historical_single_turn_{metrics.json,predictions.csv}`：3,106 段只读复核，
  `actual` 与 B4 全等、预测 CSV SHA 相同；非弯举 2,478 段 **7.384180791 ms**。
- `batch5/batch5_integration_checks.json`：**38/38**，真实 A13-B5
  `extract_trajectory`/`visual_candidates` → 真实 A09-B5 `RepetitionLedger` →
  实际保存 A10-B5 `predicted_class` → 真实 A11-B5。关键点帧是 A13 helper 的确定性
  合成几何，不是实际摄像头/受试者。
- `batch5/minimal_example_output.json`：A13 600 ms/conf .95 → 零轴 A11
  `axis_degenerate` 但 vision 替代 pending、来源 `arm-ring`+`video-cam-1`、
  quality .95、two phases、A01 valid。
- `batch5/acceptance_map.json`、`pytest_results.xml/pytest.log`、`ruff.log`、
  `scope_audit.json`、`file_manifest.sha256`：第五批映射与复测证据。

复跑：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/batch5/reproduce_historical_b5.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/batch5/reproduce_integration_b5.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A11/ -q
```

注意：A13 的 `visual_candidates.a11_elbow` 便利 mapping 不带 `break_before`。
有位置/标定/镜像切换时传完整 A13 `Trajectory`/`to_dict()`，或在 mapping 补
`break_before`；否则 A11 标 `vision_break_metadata_absent`，不能声称已做切段门控。
