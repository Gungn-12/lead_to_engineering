from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from datasets import build_manifest
from smartmuscle.emg_quality import AutoSegment, RawRecording, assess_auto_rep, load_quality_model

E = Path(__file__).resolve().parents[3]
B4 = E / "experiments/A05/batch4"


def _load(name: str):
    return json.loads((B4 / name).read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_portable_a09_auto_backtest_is_distinct_from_third_batch_given_ap():
    result = _load("auto_backtest_result.json")
    matching = _load("auto_matching_summary.json")
    assert result["delivery_version"] == "A05-B4-R1"
    assert result["given_segment_ap_reused"] is False
    assert matching["evidence_level"] == "saved_prediction_replay_through_A09_historical_split_functions"
    assert matching["source"]["segments_sha256"] == _sha(E / "experiments/A10/a09_actual_prediction_segments.json")
    assert matching["source"]["a09_aggregate_sha256"] == _sha(E / "experiments/A09/historical_split_check.json")
    assert matching["protocol"]["start_tolerance_ms"] == 500.0 and matching["protocol"]["end_tolerance_ms"] == 500.0
    assert matching["protocol"]["require_class"] is False
    assert matching["protocol"]["primary_analysis_set"] == "double_boundary_matched (tp)"
    # The count tuple is the already delivered A09 aggregate (and independently
    # reproduced from the materialised per-segment file via A03 match_events).
    assert matching["a09_delivered_aggregate_reproduced"] == {
        "start_tp": 3139, "start_fn": 34, "start_fp": 0,
        "double_boundary_tp": 3106, "double_boundary_fn": 67, "double_boundary_fp": 33,
    }
    assert matching["n_reference"] == 3173 and matching["n_auto"] == 3139
    assert matching["auto_rows"] == {"tail": 33, "tp": 3106}
    assert matching["reference_rows"] == {"fn": 34, "tail": 33, "tp": 3106}
    assert matching["auto_without_reference_link"] == 0
    assert matching["auto_boundary_unqualified_tail"] == 33
    assert matching["reference_without_any_auto_prediction"] == 34
    assert matching["reference_without_strict_match"] == 67
    assert matching["coverage"]["auto_start_link"] == 1.0
    assert math.isclose(matching["coverage"]["auto_strict_double_boundary"], 3106 / 3139, rel_tol=0, abs_tol=1e-15)
    assert math.isclose(matching["coverage"]["reference_start_link"], 3139 / 3173, rel_tol=0, abs_tol=1e-15)
    assert math.isclose(matching["coverage"]["reference_strict_double_boundary"], 3106 / 3173, rel_tol=0, abs_tol=1e-15)
    assert matching["label_counts"]["strict_double_boundary_positive"] == 56
    assert matching["label_counts"]["strict_double_boundary_negative"] == 3050
    assert matching["label_counts"]["matched_any_start_positive"] == 56
    assert matching["label_counts"]["matched_any_start_negative"] == 3083
    assert matching["label_counts"]["reference_positive_without_any_auto"] == 1
    assert matching["label_counts"]["reference_positive_without_strict_match"] == 1
    assert matching["label_counts"]["uncovered_positive_reference_ids"] == ["sess-8346472fef88e9d3:set1:rep2"]


def test_auto_backtest_reports_unjudgeable_and_boundary_exclusions_separately():
    u = _load("auto_unjudgeable_summary.json")
    assert u["total_a09_auto_segments"] == 3139
    assert u["matching"]["auto_boundary_unqualified_not_in_primary"] == 33
    assert u["matching"]["auto_without_reference_label"] == 0
    assert u["matching"]["reference_without_any_auto_prediction"] == 34
    assert u["matching"]["reference_positive_without_any_auto_prediction"] == 1
    assert u["a05_features"]["auto_segments_feature_available"] == 3139
    assert u["a05_features"]["auto_segments_feature_unavailable"] == 0
    assert u["a05_features"]["missing_feature_counts"] == {}
    for fs in ("2", "6", "9"):
        p = u["a05_predictions_by_feature_set"][fs]
        assert p == {"primary_unjudgeable": 0, "sensitivity_unjudgeable": 0, "primary_rejection_rate": 0.0}


def test_auto_primary_and_all_start_sensitivity_recompute_from_saved_predictions():
    result = _load("auto_backtest_result.json")
    metrics = _load("auto_loso_metrics.json")
    with (B4 / "auto_loso_predictions.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 * 3139
    for fs in ("2", "6", "9"):
        subset = [r for r in rows if r["feature_set"] == fs]
        assert len(subset) == 3139 and len({r["auto_id"] for r in subset}) == 3139
        assert all(r["probability"] != "" and math.isfinite(float(r["probability"])) for r in subset)
        assert all((float(r["probability"]) >= 0.5) == (r["predicted"] == "1") for r in subset)
        primary = [r for r in subset if r["in_primary_strict"] == "1"]
        assert len(primary) == 3106 and sum(int(r["artifact_flag"]) for r in primary) == 56
        y = np.asarray([int(r["artifact_flag"]) for r in primary])
        p = np.asarray([float(r["probability"]) for r in primary])
        assert np.mean(p >= 0.5) < 0.1  # sanity only: flag rate is not majority
        expected = {
            "n": 3106, "n_positive": 56, "n_negative": 3050,
            "detected": int(np.sum((p >= 0.5) & (y == 1))),
            "false_positives": int(np.sum((p >= 0.5) & (y == 0))),
            "missed": int(np.sum((p < 0.5) & (y == 1))),
            "true_negatives": int(np.sum((p < 0.5) & (y == 0))),
            "assessed": 3106, "unjudgeable": 0, "coverage": 1.0, "rejection_rate": 0.0,
        }
        m = metrics["feature_sets"][fs]["primary_double_boundary_matched"]
        for k, v in expected.items():
            assert m[k] == v, (fs, k, m[k], v)
        assert m == result["result_primary_double_boundary"][fs]
        sens = metrics["feature_sets"][fs]["sensitivity_all_start_matched"]
        assert sens["n"] == 3139 and sens["n_positive"] == 56 and sens["n_negative"] == 3083
        assert sens["assessed"] == 3139 and sens["unjudgeable"] == 0
        assert sens["n"] == sens["assessed"] + sens["unjudgeable"]
        assert sens["n_positive"] == sens["detected"] + sens["missed"]
        assert sens["detected"] + sens["false_positives"] == sum(int(r["predicted"]) for r in subset)
        fold_rows = metrics["feature_sets"][fs]["per_fold_primary"]
        assert len(fold_rows) == 20
        assert sum(f["n"] for f in fold_rows) == 3106
        assert sum(f["n_positive"] for f in fold_rows) == 56
        for target, group_count in (("breakdown_by_subject_primary", 20), ("breakdown_by_exercise_primary", 5)):
            breakdown = metrics["feature_sets"][fs][target]
            assert len(breakdown) == group_count
            assert sum(g["n"] for g in breakdown.values()) == 3106
            assert sum(g["n_positive"] for g in breakdown.values()) == 56
            assert sum(g["detected"] for g in breakdown.values()) == m["detected"]
            assert sum(g["false_positives"] for g in breakdown.values()) == m["false_positives"]
        for f in fold_rows:
            assert f["status"] == "ready" and f["reason"] is None
            assert f["train_n"] + f["n"] > 0 and f["train_positive"] > 0 and f["n_positive"] > 0
            assert f["unjudgeable"] == 0
            assert f["detected"] + f["missed"] == f["n_positive"]
            assert f["false_positives"] + f["true_negatives"] == f["n_negative"]
    # These are newly obtained automatic-boundary numbers, not the given AP.
    assert math.isclose(result["result_primary_double_boundary"]["9"]["average_precision"], 0.8783966287217112, rel_tol=0, abs_tol=1e-12)
    assert math.isclose(result["result_primary_double_boundary"]["6"]["average_precision"], 0.8688773540092013, rel_tol=0, abs_tol=1e-12)
    assert math.isclose(result["result_primary_double_boundary"]["2"]["average_precision"], 0.5076208690827314, rel_tol=0, abs_tol=1e-12)


def test_auto_models_are_separate_manifested_and_load_for_assess_auto_rep():
    manifest = json.loads((E / "models/A05/auto_segment/1.0.0/manifest.json").read_text(encoding="utf-8"))
    assert manifest["mode"] == "auto_segment_a09_actual" and manifest["boundary_source"] == "a09_auto"
    assert manifest["delivery_version"] == "A05-B4-R1"
    assert manifest["data"]["no_given_boundary_or_given_ap_used"] is True
    assert manifest["data"]["n_auto_segments"] == 3139
    assert manifest["data"]["n_strict_primary"] == 3106
    assert len(manifest["artifacts"]) == 60 and len(manifest["research_full_artifacts"]) == 3
    for a in manifest["artifacts"] + manifest["research_full_artifacts"]:
        assert a["status"] == "ready"
        assert a["model_path"].startswith("models/A05/auto_segment/") and "given_segment" not in a["model_path"]
        assert _sha(E / a["model_path"]) == a["model_sha256"]
        assert _sha(E / a["card_path"]) == a["card_sha256"]
        card = json.loads((E / a["card_path"]).read_text(encoding="utf-8"))
        assert card["boundary_source"] == "a09_auto"
        assert card["applicable_path"]["streaming_eligible"] is False
        assert card["applicable_path"]["auto_segment_eligible_without_refit"] is True
        assert card["applicable_path"]["historical_saved_prediction_boundaries_only"] is True
    audit = _load("auto_fold_audit.json")
    assert audit["fold_count"] == 20
    assert all(not f["subject_intersection"] for f in audit["folds"])
    assert sum(f["test_strict_examples"] for f in audit["folds"]) == 3106
    assert sum(f["test_any_start_examples"] for f in audit["folds"]) == 3139

    # Real call: use the first saved A09 automatic segment and the held-out
    # SIM01 fold model. It must give the same probability as the OOF CSV.
    entry = next(e for e in build_manifest().sessions if e.subject == "SIM01" and e.exercise == "curl")
    session = next(s for s in json.loads((E / "experiments/A10/a09_actual_prediction_segments.json").read_text(encoding="utf-8"))["sessions"]
                   if s["subject"] == "SIM01" and s["exercise"] == "curl")
    seg = session["a09_split_segments"][0]
    auto_id = f"a09auto:{entry.session_id}:0000"
    auto = AutoSegment(auto_id, float(seg["start_ms"]), float(seg["end_ms"]), rep_id=auto_id)
    emg = np.loadtxt(entry.emg_path, delimiter=",", skiprows=1, dtype=float)
    imu = np.loadtxt(entry.imu_path, delimiter=",", skiprows=1, dtype=float)
    flex = np.loadtxt(entry.flex_path, delimiter=",", skiprows=1, dtype=float)
    raw = RawRecording(emg_uv=emg[:, 1], accel_m_s2=imu[:, 1:4], flex_adc=flex[:, 1], session_id=entry.session_id)
    auto_model = load_quality_model(
        E / "models/A05/auto_segment/1.0.0/loso/fold-00/dim-09",
        model_filename="model.bin",
        card_filename="auto_model_card.json",
    )
    result = assess_auto_rep(raw, auto, auto_model)
    assert result.boundary_source == "a09_auto" and result.probability is not None
    with (B4 / "auto_loso_predictions.csv").open(newline="", encoding="utf-8") as f:
        saved = next(r for r in csv.DictReader(f) if r["feature_set"] == "9" and r["auto_id"] == auto_id)
    assert math.isclose(result.probability, float(saved["probability"]), rel_tol=0, abs_tol=1e-15)
    given_model = load_quality_model(E / "models/A05/given_segment/1.0.0/loso/fold-00/dim-09")
    refused = assess_auto_rep(raw, auto, given_model)
    assert refused.status == "unavailable" and refused.probability is None
    assert refused.reason == "model_boundary_source_mismatch"
    minimal = _load("minimal_example_output.json")
    assert all(minimal["actual_checks"].values()) and minimal["actual_checks"] == minimal["expected"]
