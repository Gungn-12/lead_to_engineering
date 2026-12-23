from __future__ import annotations

import math

import pytest


def test_audit_report_all_checks_pass(audit_report):
    assert audit_report["ok"] is True
    cs = audit_report["checks_summary"]
    assert cs["failed"] == 0 and cs["passed"] == cs["total"] and cs["total"] >= 30
    assert audit_report["evidence_level"] == "saved_prediction_offline_audit"
    assert audit_report["retraining"]["performed"] is False
    assert audit_report["bootstrap"]["scope"] == "fixed_model_saved_predictions"
    assert audit_report["bootstrap"]["retraining_performed"] is False
    assert audit_report["bootstrap"]["retraining_interval"]["performed"] is False


def test_required_historical_numbers_and_f1(audit_report):
    rn = audit_report["required_numbers"]
    nums = rn["numbers"]
    assert nums["3173"]["value"] == 3173 and nums["3173"]["is_tp"] is False
    assert nums["3139"]["value"] == 3139 and nums["3139"]["is_tp"] is False
    assert nums["3106"]["value"] == 3106 and nums["3106"]["is_tp"] is True
    assert nums["3052"]["value"] == 3052 and nums["3052"]["is_tp"] is True
    assert "Nref" in nums["3173"]["meaning"] and "Npred" in nums["3139"]["meaning"]
    assert "双边界" in nums["3106"]["meaning"] and "联合" in nums["3052"]["meaning"]
    f = rn["f1"]
    assert f["start_match"]["tp"] == 3139
    assert f["double_boundary"]["tp"] == 3106
    assert f["joint_BP"]["tp"] == 3052
    assert f["start_match"]["denominator"] == f["double_boundary"]["denominator"] == f["joint_BP"]["denominator"] == 6312
    assert math.isclose(f["start_match"]["f1"], 2 * 3139 / 6312, abs_tol=1e-12)
    assert math.isclose(f["double_boundary"]["f1"], 2 * 3106 / 6312, abs_tol=1e-12)
    assert math.isclose(f["joint_BP"]["f1"], 2 * 3052 / 6312, abs_tol=1e-12)
    assert math.isclose(f["double_boundary"]["f1"], 0.984157, abs_tol=1e-6)
    assert math.isclose(f["joint_BP"]["f1"], 0.967047, abs_tol=1e-6)


def test_independent_rematch_agrees_with_saved_boundary_flag_all_9310(audit_report):
    b = audit_report["auto_segment"]["boundary_flag_agreement"]
    assert b["checked_predictions"] == 9310
    assert b["mismatches"] == 0 and b["missing_in_recompute"] == 0
    assert len(audit_report["auto_segment"]["results"]) == 9
    by = {(r["detector"], r["code"]): r for r in audit_report["auto_segment"]["results"]}
    assert by[("三路加FLEX拆分", "BP")]["double_boundary_tp"] == 3106
    assert by[("三路加FLEX拆分", "BP")]["joint_tp"] == 3052
    assert by[("三路加FLEX拆分", "BP")]["tail"] == 33
    assert by[("三路加FLEX拆分", "BP")]["joint_f1"] == pytest.approx(3052 * 2 / 6312)
    assert by[("三路", "BP")]["double_boundary_tp"] == 2995
    assert by[("FLEX", "B")]["double_boundary_tp"] == 3015
    # 历史汇总的 9 行均核对通过
    auto_checks = [c for c in audit_report["checks"] if c["check"].startswith("auto_segment_summary")]
    assert len(auto_checks) == 9 and all(c["pass"] for c in auto_checks)


def test_given_segment_saved_classifier_summary_matches(audit_report):
    gs = audit_report["given_segment"]
    assert len(gs["results"]) == 7
    assert gs["overall_macro_f1_ap_unavailable"] is True
    by = {r["mode"]: r for r in gs["results"]}
    assert by["EMG+IMU+FLEX"]["accuracy"] == pytest.approx(0.9745, abs=1e-4)
    assert by["EMG+IMU+FLEX"]["macro_f1"] == pytest.approx(0.9742, abs=1e-4)
    assert all(r["ap_macro"] is None and r["ap_macro_reason"] == "no_probability_scores" for r in gs["results"])
    assert all(r["coverage"]["value"] == 1.0 for r in gs["results"])
    gchecks = [c for c in audit_report["checks"] if c["check"].startswith("given_segment[")]
    assert len(gchecks) == 7 and all(c["pass"] for c in gchecks)


def test_old_event_detail_metrics_match_historical_summary(audit_report):
    old = audit_report["historical_event_detail_check"]["results"]
    assert len(old) == 7 and all(r["ok"] for r in old)
    by = {r["mode"]: r for r in old}
    assert by["EMG+IMU+FLEX"]["start_tp"] == 3079
    assert by["EMG+IMU+FLEX"]["double_boundary_tp"] == 2995
    assert by["EMG+IMU+FLEX"]["tail"] == 84
    assert by["EMG"]["double_boundary_tp"] == 2930
    # 直接核对 EMG: 3025 start TP 中终点超差者
    assert by["EMG"]["tail"] == by["EMG"]["start_tp"] - by["EMG"]["double_boundary_tp"]


def test_bootstrap_reproduces_historical_fixed_model_intervals(audit_report):
    comps = audit_report["bootstrap"]["paired_comparisons"]
    assert len(comps) == 3
    for c in comps:
        h = c["historical_interval"]
        assert h["matches"] is True
        assert c["numpy_pcg64"]["scope"] == "fixed_model_saved_predictions"
        assert c["numpy_pcg64"]["retraining_performed"] is False
        assert c["stdlib"]["ci_low"] <= c["stdlib"]["ci_high"]
    first = comps[0]
    assert first["numpy_pcg64"]["ci_low"] == pytest.approx(0.01974985686519389, abs=1e-12)
    assert first["numpy_pcg64"]["ci_high"] == pytest.approx(0.03914592635746544, abs=1e-12)


def test_audit_details_preserve_session_order_and_match_identity(data_root, research_root):
    from evaluation import run_saved_prediction_audit
    from datasets import build_manifest

    rep = run_saved_prediction_audit(data_root, research_root=research_root, collect_details=True)
    details = rep["details"]
    assert len(details) == 9 * 3173  # 3 detectors × 3 class codes × 3173 reference rows
    # 第一块 = detector 三路, code B；按 sessions.csv 顺序的第一场 SIM01/curl
    assert details[0]["detector"] == "三路" and details[0]["code"] == "B"
    assert details[0]["subject"] == "SIM01" and details[0]["exercise"] == "curl"
    assert details[0]["sessions_csv_line"] == 2
    # 每个 (detector,code) 块内部，session 的出现顺序 == sessions.csv 行号顺序
    man = build_manifest(data_root)
    block = details[:3173]
    seen_order = []
    for r in block:
        if not seen_order or seen_order[-1] != r["sessions_csv_line"]:
            seen_order.append(r["sessions_csv_line"])
    assert seen_order == [e.sessions_csv_line for e in man.sessions]
    # 配对身份/误差/状态列存在且非空对应正确：tp/tail 必有 match_id，fn/fp 必无匹配号
    for r in details[:200]:
        if r["status"] in {"tp", "tail"}:
            assert r["match_id"] and r["reference_id"] and r["prediction_id"]
            assert r["start_error_ms"] is not None and r["end_error_ms"] is not None
        else:
            assert r["match_id"] is None
