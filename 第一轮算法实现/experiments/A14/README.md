# experiments/A14 — A14 速度损失与外部重力矩 实验/证据

本目录全部输入为**确定性合成向量**，并只读调用真实 A16 快照文件
（`experiments/A16/round1/reference_available.snapshot.json` 等）与真实
A13/A11 形状的数据；**不是实测受试者数据**，无摄像头/设备/网络访问。

## 复现（全部从 E 执行）

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
export PYTHONDONTWRITEBYTECODE=1

python3 -B -m pytest -p no:cacheprovider -q tests/unit/A14/ \
  --junitxml=experiments/A14/pytest_results.xml > experiments/A14/pytest.log 2>&1
python3 -B experiments/A14/minimal_example.py > experiments/A14/minimal_example.log 2>&1
python3 -B experiments/A14/build_evidence.py
python3 -B experiments/A14/make_manifest.py
python3 -B experiments/A14/scope_audit.py
```

实际结果（本轮，2026-12-21）：

* `tests/unit/A14/`：**94 passed, 0 failed, 0 skipped**，0.31 s，
  日志 `pytest.log` / JUnit `pytest_results.xml`。
* 全库回归：**1223 passed**（31.20 s）；日志 `full_repo_pytest.log`。
  全库包含 A14 新增 94 条与已有 A01–A18 测试。
* `minimal_example.py` exit 0；输出 `minimal_example_output.json` /
  `minimal_example.log`。
* `ruff check --no-cache smartmuscle/performance tests/unit/A14 experiments/A14`：
  All checks passed（本轮未保存 ruff.log；可重跑该命令）。
* `file_manifest.sha256` 列出本次 A14 交付文件摘要；
  `scope_audit.json`：manifest 全部在授权路径内、manifest_missing=0、
  本轮 mtime 窗口内无范围外文件。

## `minimal_example.py` 的实际结果（摘要）

| 项 | 实际值 |
|---|---|
| A16 快照 | `a16ref-b5b13fcb05c939db8f03`，revision 1，as_of 30000，median 0.5 m/s |
| 本次 0.4 m/s | available；`velocity_loss_pct ≈ 20.0`，signed delta −0.1 m/s |
| 本次 0.6 m/s | available；`velocity_loss_pct ≈ −20.0`，signed delta +0.1 m/s |
| 近零参考 0.001 m/s | `status=unavailable`, `reason=invalid_ref_velocity`, `velocity_loss_pct=null` |
| tempo 两相/零保持 | 四阶段偏差 0 ms；top/bottom 目标 0 → `deviation_pct=null`, `zero_target_duration` |
| 10 kg × 0.3 m × 9.80665 | `max_moment_nm ≈ 29.41995 N*m` |
| 三峰（moment / decel / EMG） | peak_time = 300 / 500 / 700 ms；progress 30/50/70%；angle 95/121/145° |
| 未标定像素几何 | `absolute_moment_status=unavailable`, reason `uncalibrated_scale`, `max_moment_nm=null`, 仅相对杠杆高位区间（basis `relative_lever`，peak_time 300 ms） |
| 警告 | A16 `reference_available` 是 standard profile：`tempo_condition_profile_not_checked` |

实际 JSON 见 `minimal_example_output.json`。

## 文件

| 文件 | 作用 |
|---|---|
| `minimal_example.py` / `minimal_example_output.json` / `minimal_example.log` | 三个入口的最小可运行调用（含未标定/near-zero 拒绝样例） |
| `build_evidence.py` → `acceptance_map.json` | A14-01/02/03 的输入、预期、实际值、测试引用与结果 |
| `minimal_failures.json` | 预期拒绝（negative control）的最小输入与首个 reason；不是缺陷，未删测试/未改标签 |
| `pytest.log` / `pytest_results.xml` | A14 单测日志与 JUnit（94 passed） |
| `full_repo_pytest.log` | 全库回归 1223 passed |
| `make_manifest.py` / `file_manifest.sha256` | 交付文件清单与 SHA-256（37 个文件；不含 manifest 自身与 `scope_audit.json`） |
| `scope_audit.py` / `scope_audit.json` | 授权路径审计（manifest 内 0 越界；本轮无范围外改动） |
| `README.md` | 本文件 |

## 必须测试与判定对应

* **A14-01**（前三次 0.4/0.5/0.6 → 本次 0.4 得 20%；0.6 得 −20%；近零 `invalid_ref_velocity`）
  → `test_a14_velocity_loss.py` 的
  `test_vl_baseline_20_percent_and_minus_20_percent_tempo_snapshot`、
  `test_vl_uses_real_a16_reference_available_snapshot_and_echoes_snapshot_ids`、
  `test_vl_reference_near_zero_gives_invalid_ref_velocity`；
  另含 ref 不足 `pending` 不补参考、`condition_mismatch/missing`、unit/definition
  不一致、angle-only（真实 A13 `Trajectory`）不给 m/s、伪迹保留速度、coverage/gap。
* **A14-02**（10 kg、0.3 m、g=9.80665 → 29.42 N·m；未标定/只有腕点/无负重 → 不报绝对力矩）
  → `test_a14_moment.py` 的
  `test_moment_10kg_0_3m_is_29_42_nm`、
  `test_moment_uncalibrated_scale_is_relative_lever_only_never_nm`、
  `test_moment_wrist_point_alone_is_never_the_dumbbell_com`、
  `test_moment_missing_load_never_emits_absolute_moment`；
  另含 7 个 applicability 门、像素质心/重力方向叉积、真实零质量、排除窗、
  高位阈值/持续减速、无信号可缺、EMG 污染只暂停肌电。
* **A14-03**（主动慢放且向心稳定不应仅凭总周期给疲劳候选；伪迹保留速度；三峰错开保留位置）
  → `test_a14_tempo.py::test_tempo_active_slowdown_long_cycle_stable_concentric_is_not_fatigue_candidate`、
  `test_a14_velocity_loss.py::test_vl_artifact_or_emg_contamination_keeps_independent_velocity`、
  `test_a14_moment.py::test_moment_three_families_staggered_keep_each_position`；
  另含主动慢放+真实 VL+MDF 下降仍可候选、五混杂因素门、证据冲突、EMG 联合暂停。
* **状态**：`test_a14_ledger.py` 覆盖重复消息、重复内容、冲突、乱序到达、会话切换、
  断流重置（seen 保留/水位清零）与无效消息；纯入口无状态故“重复消息/乱序”不适用于
  它们，只适用于 `PerformanceLedger`。
* **A16 只读快照**：`test_a14_config_reference.py`、
  `test_a14_velocity_loss.py`、`test_a14_reference_observation.py`：真实 A16
  `ReferenceSnapshot`/`to_a00_context()`/`to_dict()`/A01 record 输入；snapshot_id/
  revision/as_of 回显、不改快照、`coverage/contributions` 原样；A14 不调
  `update_reference`，A16 侧显式 update 后才变 rev 2（`test_a14_result_can_be_handed_to_a16_update_which_alone_changes_reference`）。
* **A13/A11 回接**：真实 `extract_trajectory` → `assess_rom` → `assess_tempo(rom=...)`；
  真实 A13 `Trajectory` 只给时间+角度 → 速度 `linear_displacement_unavailable`；
  A11 `PhaseResolution` 形状 phases 被逐阶段读取。全部为只读。
