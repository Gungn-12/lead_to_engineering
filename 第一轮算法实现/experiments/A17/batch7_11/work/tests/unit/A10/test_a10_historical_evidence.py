"""Saved A09 prediction-segment replay and historical B/BP/SP + given-segment checks."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smartmuscle.classification import LR_NAMES, get_feature_spec

E = Path(__file__).resolve().parents[3]
A10 = E / "experiments" / "A10"
R = E.parent / "06_算法研究与复算"
D = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"


def _json(name: str):
    return json.loads((A10 / name).read_text(encoding="utf-8"))


def test_a09_actual_prediction_segment_artifact_matches_its_delivered_aggregate():
    segments = _json("a09_actual_prediction_segments.json")
    assert segments["evidence_level"] == "saved_prediction_replay_through_A09_historical_rule_no_retraining"
    assert segments["counts"] == {"main_intervals": 3079, "split_segments": 3139, "flex_intervals": 3092}
    assert segments["replay_after_n_pred"] == 3139
    assert len(segments["sessions"]) == 100
    assert sum(len(s["main_intervals"]) for s in segments["sessions"]) == 3079
    assert sum(len(s["flex_intervals"]) for s in segments["sessions"]) == 3092
    assert sum(len(s["a09_split_segments"]) for s in segments["sessions"]) == 3139
    assert all(s["subject"].startswith("SIM") for s in segments["sessions"])
    # The derived per-segment file was checked against the A09 persisted aggregate.
    a09 = json.loads((E / "experiments" / "A09" / "historical_split_check.json").read_text())
    assert a09["before"]["n_pred"] == segments["counts"]["main_intervals"]
    assert a09["after"]["n_pred"] == segments["counts"]["split_segments"]
    assert a09["after"]["double_boundary_tp"] == segments["a09_delivered_aggregate"]["after_double_boundary_tp"]
    # Source hash is live, not a historical placeholder.
    source = E.parent / segments["source_csv"]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == segments["source_csv_sha256"]


def test_b_bp_sp_historical_auto_metrics_reproduce_all_original_prediction_cells():
    metrics = _json("historical_auto_metrics.json")
    comparison = metrics["class_sequence_reproduction"]
    for mode in ("B", "BP", "SP"):
        assert comparison[mode] == {"rows": 9310, "matching_original_predictions": 9310, "mismatches": 0}
    expected = {
        "三路": {"n_pred": 3079, "boundary_correct": 2995, "B": 2933, "BP": 2943, "SP": 2927},
        "FLEX": {"n_pred": 3092, "boundary_correct": 3015, "B": 2950, "BP": 2963, "SP": 2945},
        "三路加FLEX拆分": {"n_pred": 3139, "boundary_correct": 3106, "B": 3041, "BP": 3052, "SP": 3036},
    }
    frame = pd.read_csv(A10 / "historical_auto_predictions.csv")
    assert len(frame) == 9310
    assert set(frame["detector"]) == set(expected)
    for detector, values in expected.items():
        sub = frame[frame["detector"] == detector]
        assert len(sub) == values["n_pred"]
        assert int(sub["boundary_ok"].sum()) == values["boundary_correct"]
        for mode in ("B", "BP", "SP"):
            observed = int(((sub[f"{mode}_pred"] == sub["exercise"]) & sub["boundary_ok"]).sum())
            assert observed == values[mode]
            reported = metrics["per_detector"][detector][mode]
            assert reported["joint_correct"] == observed
            assert reported["boundary_correct"] == values["boundary_correct"]
            assert reported["joint_f1_numerator"] == 2 * observed
            assert reported["joint_f1_denominator"] == 3173 + values["n_pred"]
            assert reported["joint_f1"] == pytest.approx(2 * observed / (3173 + values["n_pred"]))
    # Cross-check the stored class sequences equal the CSV columns.
    sequences = _json("historical_auto_class_sequences.json")["sequences"]
    assert len(sequences) >= 1
    for seq in sequences:
        sub = frame[
            (frame["subject"] == seq["subject"])
            & (frame["exercise"] == seq["exercise"])
            & (frame["detector"] == seq["detector"])
        ].sort_values(["start_ms", "end_ms"])
        assert seq["start_ms"] == sub["start_ms"].astype(int).tolist()
        for mode in ("B", "BP", "SP"):
            assert seq[mode] == sub[f"{mode}_pred"].tolist()


def test_historical_bp_split_has_3052_of_3106_category_correct_and_denominator_6312():
    metrics = _json("historical_auto_metrics.json")
    bp = metrics["per_detector"]["三路加FLEX拆分"]["BP"]
    assert bp["joint_correct"] == 3052
    assert bp["boundary_correct"] == 3106
    assert bp["label_accuracy_among_boundary_correct"] == pytest.approx(3052 / 3106)
    assert bp["joint_f1_denominator"] == 3173 + 3139 == 6312
    assert bp["joint_f1"] == pytest.approx(2 * 3052 / 6312) == pytest.approx(0.9670468948035488)
    checks = metrics["target_checks"]
    assert checks["joint_correct_matches_reference"] is True
    assert checks["double_boundary_matches_reference"] is True
    assert checks["denominator_matches_reference"] is True
    assert checks["bp_split_joint_correct"] == 3052 and checks["bp_split_double_boundary_correct"] == 3106
    # Original historical comparison CSV gives the same rounded row, read-only.
    original = pd.read_csv(R / "自动分段与分类对照.csv")
    row = original[(original["检测"] == "三路加FLEX拆分") & (original["分类"] == "BP")].iloc[0]
    assert int(row["双边界正确"]) == 3106
    assert int(row["双边界及类别正确"]) == 3052
    assert int(row["预测次数"]) == 3139
    assert float(row["联合F1"]) == pytest.approx(round(2 * 3052 / 6312, 6))


def test_rejection_and_label_drift_diagnostics_are_explicit_and_not_hidden():
    metrics = _json("historical_auto_metrics.json")
    assert metrics["rejection"]["n_predictions"] == 9310
    assert metrics["rejection"]["n_rejected"] == 0
    assert metrics["rejection"]["rejection_rate"] == 0.0
    # These are diagnostics with a stated definition, not invented frozen thresholds.
    drift = metrics["label_drift_diagnostics"]
    assert "not a frozen drift threshold" in drift["definition"]
    for detector in ("三路", "FLEX", "三路加FLEX拆分"):
        for mode in ("B", "BP", "SP"):
            item = drift["per_detector"][detector][mode]
            assert item["n_sessions_with_prediction"] == 100
            assert item["n_adjacent_pairs"] == metrics["per_detector"][detector][mode]["n_pred"] - 100
            assert 0 <= item["within_session_class_switch_rate"] <= 1
            assert 0 <= item["class_distribution_total_variation_vs_train"] <= 1
            assert sum(item["class_counts"].values()) == metrics["per_detector"][detector][mode]["n_pred"]
    # Specific observed numbers guard against silently dropping the drift report.
    assert drift["per_detector"]["三路加FLEX拆分"]["BP"]["n_within_session_class_switches"] == 77
    assert drift["per_detector"]["三路加FLEX拆分"]["BP"]["n_adjacent_pairs"] == 3039


def test_given_segment_14d_historical_baseline_recovers_73_34_percent_loso():
    metrics = _json("historical_given_metrics.json")
    assert metrics["metrics"]["L"]["accuracy"] == pytest.approx(0.6671919319256224)
    assert metrics["metrics"]["L"]["errors"] == 1056
    assert metrics["metrics"]["LR"]["accuracy"] == pytest.approx(0.7333753545540498)
    assert metrics["metrics"]["LR"]["errors"] == 846
    assert metrics["target_check"]["actual_lr_accuracy_rounded_percent"] == 73.34
    assert metrics["target_check"]["matches_reference_rounded"] is True
    assert metrics["historical_backup_only"] is True and metrics["deployable"] is False
    assert metrics["mdf_profile"] == "history_bin256" and metrics["feature_scope"] == "rep"
    assert metrics["artifact_flags_total"] == 57
    assert metrics["class_sequence_reproduction"]["L"]["mismatches"] == 0
    assert metrics["class_sequence_reproduction"]["LR"]["mismatches"] == 0
    assert metrics["class_sequence_reproduction"]["LR"]["matching_original_predictions"] == 3173
    frame = pd.read_csv(A10 / "historical_given_predictions.csv")
    assert len(frame) == 3173
    assert int(frame["artifact_flag"].sum()) == 57
    assert ((frame["LR_pred"] != frame["exercise"]).sum()) == 846
    assert ((frame["L_pred"] != frame["exercise"]).sum()) == 1056
    original = pd.read_csv(R / "特征消融逐次预测.csv")
    assert len(original) == 3173
    for mode in ("L", "LR"):
        merged = original[["subject", "exercise", "set", "rep", mode]].merge(
            frame[["subject", "exercise", "set", "rep", f"{mode}_pred"]],
            on=["subject", "exercise", "set", "rep"],
            validate="one_to_one",
        )
        assert len(merged) == 3173
        assert (merged[mode].astype(str) == merged[f"{mode}_pred"].astype(str)).all()


def test_given_segment_feature_order_and_no_global_correlation_dimension():
    metrics = _json("historical_given_metrics.json")
    assert metrics["feature_names"]["LR"] == list(LR_NAMES)
    assert len(metrics["feature_names"]["LR"]) == 14
    assert metrics["feature_dimensions"] == {"L": 6, "R": 8, "LR": 14}
    assert metrics["global_correlation_features_in_vector"] is False
    assert not any("corr" in name.lower() for name in metrics["feature_names"]["LR"])
    features = pd.read_csv(A10 / "historical_given_features_14d.csv")
    assert len(features) == 3173
    assert [c for c in features.columns if c in set(LR_NAMES)] == list(LR_NAMES)
    assert np.isfinite(features[list(LR_NAMES)].to_numpy()).all()
    assert list(get_feature_spec("LR").units) == metrics["feature_units"]["LR"]


def test_given_segment_electromechanical_diagnostics_do_not_dimension_features():
    metrics = _json("historical_given_metrics.json")
    diag = pd.read_csv(A10 / "historical_given_electromechanical.csv")
    assert len(diag) == 3173
    assert metrics["diagnostics"]["n_rows"] == 3173
    assert metrics["diagnostics"]["loading_release_available_count"] == 3173
    assert {"emg_peak_time_ms", "flex_peak_time_ms", "peak_order", "median_loading_minus_release_uV"} <= set(diag.columns)
    # The feature CSV has only the canonical 14 feature columns (plus metadata),
    # never extra peak/delay/hysteresis columns.
    feature_columns = pd.read_csv(A10 / "historical_given_features_14d.csv").columns
    assert not any("peak" in col or "delay" in col or "loading" in col or "release" in col for col in feature_columns)
    assert metrics["diagnostics"]["peak_order_counts"] == {
        "emg_after_flex": 2635,
        "emg_before_flex": 531,
        "same_20ms_bin": 7,
    }


def test_auto_breakdown_reports_person_and_action_differences_with_explicit_denominators():
    breakdown = _json("historical_auto_breakdown.json")
    bp = breakdown["per_detector"]["三路加FLEX拆分"]["BP"]
    assert bp["n_pred"] == 3139 and bp["n_ref"] == 3173
    assert bp["joint_correct"] == 3052
    assert bp["joint_f1"] == pytest.approx(2 * 3052 / (3173 + 3139))
    assert sum(v["errors_all"] for v in bp["by_action"].values()) == 55
    assert bp["by_action"]["lateral_raise"]["joint_f1"] == pytest.approx(1.0)
    assert bp["by_action"]["shoulder_press"]["joint_correct"] == 568
    assert bp["by_action"]["shoulder_press"]["joint_f1"] == pytest.approx(2 * 568 / (627 + 618))
    subject_values = list(bp["by_subject"].values())
    assert len(subject_values) == 20
    assert sum(v["n_pred"] for v in subject_values) == 3139
    assert sum(v["n_ref"] for v in subject_values) == 3173
    assert sum(v["joint_correct"] for v in subject_values) == 3052
    assert min(v["joint_f1"] for v in subject_values) == pytest.approx(0.8496732026143791)
    assert max(v["joint_f1"] for v in subject_values) == pytest.approx(1.0)
    assert bp["confusion_matrix_all_rows_actual_columns_predicted"]["bench"]["shoulder_press"] == 14
