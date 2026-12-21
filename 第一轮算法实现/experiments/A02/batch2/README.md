# experiments/A02/batch2 — A02 第 2 批证据索引

全部只读 D 数据；无网络、无安装、未改原数据/契约/其它模块。

| 文件 | 作用 | 关键实际结果 |
|---|---|---|
| `run_full_audit.py` → `full_audit.json`、`full_audit_sessions.csv`、`full_audit_run.log` | 100 场全量：replay↔log 逐字节、三路点数、450000 块、11 列半 LSB、时钟、缺口、索引清单 | `all_ok=true`；100 场/450000 块；0 gap/0 diagnostic；100/100 字节相同；全列 0 个超差；elapsed 104.79 s，退出码 0 |
| `sim01_three_path.py` → `sim01_three_path.json` | SIM01/curl 先对齐三条路径（CSV/log/replay） | `all_pass=true`；三路 180000/36000/18000；replay 4500 帧 == log 字节；0 gap；0 诊断 |
| `minimal_example.py` → `minimal_example_output.json` | 公开入口最小调用：decode/fit/map/load_session/gap | 单个全通道块 = 40/8/4 点，末偏移 78/70/60 ms；`rate=1.0001`、独立点 1264.62345 ms；SIM01 CSV=log=180000/36000/18000 |
| `a03_single_session_example.py` → `a03_single_session_example_output.txt` | 交给 A03 的单场调用样例 | `A03_SINGLE_SESSION_EXAMPLE_OK`；row=0；`sample_counts` 180000/36000/18000；去标签推理视图 `sess-19dfe165fd5508e1` |
| `pytest_a02.log` / `test_results_a02.xml` | 本轮 A02 pytest（`-p no:cacheprovider -q`） | 60 passed（0 failed / 0 skipped），约 7.7 s |
| `pytest_combined.log` / `test_results_combined.xml` | A01 + A00 pipeline + A02 回归 | 151 passed |
| `scope_check.txt` | 本轮写入路径核查（`find -newermt`） | 全部在 A02 授权路径内 |
| `file_manifest.sha256` | 本轮交付文件 SHA-256（不含本 manifest 与其校验日志） | 见 `manifest_check.log`（全部 OK） |
| `manifest_check.log` | `shasum -a 256 -c experiments/A02/batch2/file_manifest.sha256` | 退出码 0 |

## 从 E 复跑

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"

PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A02/ -q

PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/a03_single_session_example.py

# 约 105 s（只读 D）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/run_full_audit.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/sim01_three_path.py

shasum -a 256 -c experiments/A02/batch2/file_manifest.sha256
```

## 全量核对的关键数字（来自 `full_audit.json`）

- 100 场（20 subject × 5 动作）、300 组、3173 reps、57 flagged；100×5 输入路径全部存在。
- 450000 个 replay 块 / 450000 条 log 行 / 9000 个 replay 片段。
- 18000000 EMG、3600000 IMU、1800000 FLEX 样本。
- 100/100 场 replay 重组字节流 == device_reencoded.log 字节（共 225,900,000 字节）。
- 100/100 场解出的 `t_session_ms` 与 CSV `t_ms` 全量相等；100/100 场 `gaps=0`、`diagnostics=0`、
  1 个 clock segment、`rate=1.0`、`fit_residual_bound_ms=0.0`、`validation_error_bound_ms=0.0`。
- 11 列逐值比较 0 个超半 LSB 违例；`first_over_tolerance=null`。全量最大绝对差：
  EMG `0.0238418134262 µV`（SIM15:curl idx 134974）；
  accel `0.000299274902344 m/s²`；gyro `6.6615561057e-05 rad/s`；mag `0.07500000000000284 µT`；
  FLEX 逐点相等（0）。
- 这些最大差值是**重编码量化误差**（≤ 半 LSB），不是测量噪声/算法误差。
