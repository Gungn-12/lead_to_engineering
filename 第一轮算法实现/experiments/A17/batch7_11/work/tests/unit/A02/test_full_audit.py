"""必交用例 4 的全量证据检查（100 场 / 450000 包 / 半 LSB）。

全量扫描由 `experiments/A02/batch2/run_full_audit.py` 执行（约 105 s，见
`full_audit_run.log`）；本测试快速验证其输出证据的完整性与通过条件，
不重新扫描数据。需要重跑时执行:

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/run_full_audit.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

E = Path(__file__).resolve().parents[3]
AUDIT_JSON = E / "experiments/A02/batch2/full_audit.json"
AUDIT_SESSIONS = E / "experiments/A02/batch2/full_audit_sessions.csv"


@pytest.mark.audit
def test_full_audit_evidence_present_and_all_ok():
    if not AUDIT_JSON.exists():
        pytest.skip("full_audit.json not generated yet (run experiments/A02/batch2/run_full_audit.py)")
    d = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))
    assert d["all_ok"] is True
    assert d["sessions_audited"] == 100
    t = d["totals"]
    assert t["sessions"] == 100
    assert t["blocks"] == 450000
    assert t["log_lines"] == 450000
    assert t["emg_samples"] == 18000000
    assert t["imu_samples"] == 3600000
    assert t["flex_samples"] == 1800000
    assert t["sessions_replay_bytes_equal_log"] == 100
    assert t["sessions_time_equal"] == 100
    assert t["sessions_zero_gaps"] == 100
    assert t["replay_bytes"] == t["log_bytes"] == 225900000
    assert t["clock_pairs"] == 225000 and t["clock_validation_pairs"] == 225000
    # 每个会话 4500 块、Gap=0、诊断=0、时钟段=1、rate=1、残差/验证=0
    for r in d["per_session"]:
        assert r["ok"] is True
        assert r["blocks"] == 4500 and r["gaps"] == 0 and r["diagnostics"] == 0
        assert r["clock_segments"] == 1
        assert r["clock"]["rate"] == 1.0
        assert r["clock"]["fit_residual_bound_ms"] == 0.0
        assert r["clock"]["validation_error_bound_ms"] == 0.0
        assert r["clock"]["device_max_us"] == "359840000"
        assert all(r["time_equal"].values())
        assert r["replay_bytes_equal_log"] is True
        assert r["flex_exact_equal"] is True
        assert r["coverage_right"] == {"emg": 360000.0, "imu": 360000.0, "flex": 360000.0}
    # 11 列：n、半 LSB 容差、最大绝对差位置；0 个超差、无首个违例
    assert set(d["columns"]) == {
        "emg_uV", "ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s",
        "mx_uT", "my_uT", "mz_uT", "flex_adc",
    }
    for name, st in d["columns"].items():
        assert st["n_over_tolerance"] == 0, name
        assert st["first_over_tolerance"] is None, name
        assert st["max_abs_diff"] <= st["tolerance_half_lsb"] + 1e-12, name
        if name != "flex_adc":
            assert st["max_at"]["session"] and st["max_at"]["sample_index"] >= 0
            assert st["n"] == (18000000 if name == "emg_uV" else 3600000)
        else:
            assert st["n"] == 1800000 and st["max_abs_diff"] == 0.0
    # 索引清单数字
    inv = d["index_inventory"]
    assert inv["rows"] == 100 and inv["subjects"] == 20
    assert inv["sets"] == 300 and inv["reps"] == 3173 and inv["flagged_reps"] == 57
    # 轻量 sessions CSV 行数 = 100（含表头 101 行）
    assert sum(1 for _ in AUDIT_SESSIONS.open(encoding="utf-8")) == 101


@pytest.mark.audit
def test_sim01_three_path_evidence_all_pass():
    p = E / "experiments/A02/batch2/sim01_three_path.json"
    if not p.exists():
        pytest.skip("sim01_three_path.json not generated")
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["all_pass"] is True
    assert d["counts"] == {
        "csv": {"emg": 180000, "imu": 36000, "flex": 18000},
        "log": {"emg": 180000, "imu": 36000, "flex": 18000},
        "replay": {"emg": 180000, "imu": 36000, "flex": 18000},
    }
    assert d["replay_vs_log"]["block_count"] == 4500
    assert d["replay_vs_log"]["reconstructed_bytes_equal_log_bytes"] is True
    assert d["replay_vs_log"]["diagnostic_count"] == 0
    assert d["gaps"] == {"csv": 0, "log": 0, "replay": 0}
