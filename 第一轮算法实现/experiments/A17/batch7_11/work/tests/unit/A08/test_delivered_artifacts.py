from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from smartmuscle.detection import (
    CAUSAL_STREAMING, MODES, OFFLINE_BASELINE, REQUIRED_MODES,
    fold_sample_rows, global_sample_indices, load_detector_model, table_summary,
    FoldSpec,
)
from smartmuscle.core import validate_record

ROOT = Path(__file__).resolve().parents[3]
EVID = ROOT / "experiments" / "A08"


def test_saved_sampling_table_is_global_and_fold_rebuild_matches_bitwise():
    table = np.load(EVID / "sampling_indices.npy")
    full = global_sample_indices()
    assert np.array_equal(table, full)
    summary = json.loads((EVID / "sampling_summary.json").read_text(encoding="utf-8"))
    assert summary["shape"] == [100, 240]
    assert summary["seed"] == 20261130
    assert summary["table_sha256"] == table_summary(full)["table_sha256"]
    assert summary["row_order_sha256"] == table_summary(full)["row_order_sha256"]
    held = [2, 22, 42, 62, 82]
    spec = FoldSpec("LOSO-SIM01", 0, tuple(x for x in range(2, 102) if x not in held), tuple(held))
    r = fold_sample_rows(spec)
    assert np.array_equal(r["table"], table)
    assert r["train_rows"].shape == (95, 240)
    assert r["test_rows"].shape == (5, 240)


def test_feature_spec_has_two_separate_profiles_and_55_dim_three_way():
    spec = json.loads((EVID / "feature_spec.json").read_text(encoding="utf-8"))
    assert spec["profiles"][OFFLINE_BASELINE]["feature_version"] == "a08.baseline_window.v1.0.0"
    assert spec["profiles"][CAUSAL_STREAMING]["feature_version"] == "a08.causal_trailing5.v1.0.0"
    for profile in (OFFLINE_BASELINE, CAUSAL_STREAMING):
        assert spec["profiles"][profile]["modes"]["emg_imu_flex"]["dimension"] == 55
        assert len(spec["profiles"][profile]["modes"]) == len(MODES)
    assert spec["profiles"][OFFLINE_BASELINE]["modes"]["emg_imu_flex"]["offsets_bins"] == [-4, -2, 0, 2, 4]
    assert spec["profiles"][CAUSAL_STREAMING]["modes"]["emg_imu_flex"]["offsets_bins"] == [-8, -6, -4, -2, 0]


def test_model_manifests_have_140_loso_plus_7_full_models_per_profile_and_hashes_validate():
    root = json.loads((ROOT / "models" / "A08" / "manifest.json").read_text(encoding="utf-8"))
    assert root["sha_validation"] == {"total_cards": 294, "failed": 0}
    for profile in (OFFLINE_BASELINE, CAUSAL_STREAMING):
        man = json.loads((ROOT / "models" / "A08" / profile / "1.0.0" / "manifest.json").read_text(encoding="utf-8"))
        assert man["model_count"] == 147 and man["loso_model_count"] == 140
        assert man["deployment_full_model_count"] == 7
        assert man["sha256_validation"] == {"checked": 147, "failed": 0}
        assert man["config"]["config_version"] == "A08-B3-R1"
        assert len(man["config"]["config_sha256"]) == 64
        assert set(man["modes"]) == set(MODES)
        assert man["feature_version"] == spec_fv(profile)
        sample_card = json.loads((ROOT / man["entries"][0]["card_path"]).read_text(encoding="utf-8"))
        assert sample_card["config_sha256"] == man["config"]["config_sha256"]
        assert isinstance(sample_card["config_parameters"], dict)
        for e in man["entries"][:3]:
            assert (ROOT / e["model_path"]).exists()
            assert (ROOT / e["card_path"]).exists()
            assert e["model_sha256_verifies"] is True
        if profile == OFFLINE_BASELINE:
            assert all(e["future_feature_offsets_present"] for e in man["entries"])
            assert all(e["streaming_eligible"] is False for e in man["entries"])
        else:
            assert all(e["future_feature_offsets_present"] is False for e in man["entries"])
            assert all(e["streaming_eligible"] is True for e in man["entries"])


def spec_fv(profile):
    return "a08.baseline_window.v1.0.0" if profile == OFFLINE_BASELINE else "a08.causal_trailing5.v1.0.0"


def test_loaded_models_verify_and_full_deployment_models_exist():
    for profile in (OFFLINE_BASELINE, CAUSAL_STREAMING):
        for mode in ("emg_imu_flex", "flex"):
            p = (ROOT / "models" / "A08" / profile / "1.0.0" / "deployment_full" / mode)
            m = load_detector_model(p, verify=True)
            assert m.mode == mode and m.profile == profile
            assert m.training.get("deployment_only") is True
            assert m.training.get("train_session_count") == 100
            assert m.training.get("test_session_count") == 0


def test_historical_retrain_reproduces_saved_metrics_and_exact_3079_three_path_predictions():
    r = json.loads((EVID / "historical_results.json").read_text(encoding="utf-8"))
    assert r["profile"] == OFFLINE_BASELINE
    assert r["evidence_level"] == "retrained_historical_offline_baseline_reproduction"
    assert set(r["mode_results"]) == set(MODES)
    for mode, mr in r["mode_results"].items():
        o = mr["overall"]
        assert o["saved_metric_all_close_within_csv_rounding"] is True, mode
        assert o["n_pred"] > 0 and o["n_ref"] == 3173
    three = r["mode_results"]["emg_imu_flex"]["overall"]
    cmp = three["saved_three_prediction_comparison"]
    assert cmp["saved_n_pred"] == 3079 and cmp["our_n_pred"] == 3079
    assert cmp["exact_interval_match"] is True and cmp["exact_interval_rows"] == 3079
    assert three["event_fp"] == 0 and three["event_tp"] == 3079
    assert r["sample_table"]["table_sha256"] == table_summary(global_sample_indices())["table_sha256"]


def test_causal_retrain_has_training_only_thresholds_latency_and_coverage():
    r = json.loads((EVID / "causal_results.json").read_text(encoding="utf-8"))
    assert r["profile"] == CAUSAL_STREAMING
    assert "retrained_causal_streaming_replay" in r["evidence_level"]
    assert set(r["mode_results"]) == set(MODES)
    for mode, mr in r["mode_results"].items():
        o = mr["overall"]
        assert mr["n_folds"] == 20
        assert o["thresholds_summary"]["all_folds_selected_from_training_only"] is True
        assert o["thresholds_summary"]["enter_values"] and o["thresholds_summary"]["confirm_values"]
        latency = o["latency"]
        assert latency["matched_onset_error_ms"]["n"] > 0
        assert latency["matched_onset_error_ms"]["p95_ms"] is not None
        # Per-fold selected confirmation frames may be 1..4 bins -> 100..400 ms.
        assert 100.0 <= latency["all_candidate_available_from_end_ms"]["p95_ms"] <= 400.0
        assert latency["availability_basis"] == "coverage_right_assumed_from_csv_no_real_arrival_log"
        assert o["start_coverage"] is not None and o["double_boundary_coverage"] is not None
        assert o["start_f1"] is not None and o["double_boundary_f1"] is not None
    for mode in REQUIRED_MODES:
        o = r["mode_results"][mode]["overall"]
        assert o["start_f1"] > 0.95 and o["double_boundary_f1"] > 0.95
    three = r["mode_results"]["emg_imu_flex"]["overall"]
    assert three["start_tp"] > 3100 and three["start_f1"] > 0.99
    assert three["n_pred"] < 3173
    assert set(three["thresholds_summary"]["confirm_values"]) == {1}
    assert three["latency"]["all_candidate_available_from_end_ms"]["p95_ms"] == 100.0


def test_leakage_checks_prove_prefix_invariance_and_offline_model_rejection():
    r = json.loads((EVID / "leakage_checks.json").read_text(encoding="utf-8"))
    assert r["prefix_messages_identical_full_vs_prefix_only_vs_mutated_suffix"] is True
    assert r["prefix_messages_unchanged_after_suffix"] is True
    assert r["suffix_is_not_the_same_after_cutoff"] is True
    assert r["state_vs_predict_offline_max_abs_probability_diff"] <= 1e-12
    assert r["predict_offline_prefix_probability_max_abs_diff_under_mutated_suffix"] <= 1e-12
    assert r["predict_offline_prefix_active_mask_equal_under_mutated_suffix"] is True
    assert r["predict_offline_prefix_completed_candidates_equal"] is True
    assert r["offline_baseline_model_rejected_by_stream_state"]["code"] == "offline_model_not_streamable"
    assert r["prefix_message_count"] == 480 and r["cutoff_bin"] == 480


def test_a09_main_and_standalone_flex_candidate_samples_are_contract_valid():
    main = json.loads((EVID / "a09_candidates_main.json").read_text(encoding="utf-8"))
    flex = json.loads((EVID / "a09_candidates_flex.json").read_text(encoding="utf-8"))
    assert main["mode"] == "emg_imu_flex" and flex["mode"] == "flex"
    assert main["candidate_count"] == len(main["candidates"]) == len(main["interval_set_ms"]) > 0
    assert flex["candidate_count"] == len(flex["candidates"]) > main["candidate_count"]
    for sample in (main, flex):
        assert sample["profile"] == CAUSAL_STREAMING
        assert sample["candidate_count"] == len(sample["contract_candidate_records"])
        for rec in sample["contract_candidate_records"]:
            vr = validate_record(rec, record_type="candidate")
            assert vr.valid, vr.errors
            assert rec["countable"] is False and rec["status"] == "tentative"
            assert rec["available_at_ms"] >= rec["event_time_ms"]
        assert all(c["complete"] for c in sample["candidates"])
        assert all(c["available_at_ms"] is not None for c in sample["candidates"])
    # A09 split illustration: main has a merged candidate containing several FLEX
    # activity sub-intervals (the standalone FLEX sample is not a smaller clone of main).
    main_ivs = main["interval_set_ms"]
    flex_ivs = flex["interval_set_ms"]
    merged = next((a, b) for a, b in main_ivs if sum(1 for x, y in flex_ivs if x > a + 500 and y < b - 500) >= 3)
    a, b = merged
    inside = [iv for iv in flex_ivs if iv[0] > a + 500 and iv[1] < b - 500]
    assert len(inside) >= 3
