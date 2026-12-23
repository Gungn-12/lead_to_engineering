#!/usr/bin/env python3
# ruff: noqa: E402  # local script inserts E on sys.path before package imports
"""A10 batch-5 fixed-input example: frozen A07 whole-session backup + A06 review.

Uses the delivered A07 synthetic whole-session feature sample and the frozen
A10 deployment-backup model version 2.0.0.  Demonstrates the default A07
provider (no provider argument), the A11 payload, and A06 review evidence
adapter.  It is an interface example, not an independent performance number.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from smartmuscle.classification import CLASSES, ClassificationResult, apply_a06_review, classify_for_a11, classify_rep, load_classifier_model
from smartmuscle.orientation import review_class

BATCH = ROOT / "experiments" / "A10" / "batch5"
A07_SAMPLE = ROOT / "experiments" / "A07" / "samples" / "a10_whole_session_feature_sample.v1.json"
CARD = ROOT / "models" / "A10" / "deployment_backup" / "2.0.0" / "full" / "EMG_FLEX_WS" / "card.json"
OUTPUT = BATCH / "minimal_example_output.json"
FOLDS = ROOT / "experiments" / "A06" / "historical_gain_folds.csv"


def main() -> None:
    sample = json.loads(A07_SAMPLE.read_text(encoding="utf-8"))
    rep = sample["input"]["rep"]
    signals = sample["input"]["signals"]
    availability = {
        "imu_available": False,
        "mag_valid": False,
        "emg_available": True,
        "flex_available": True,
        "flex_calibrated": True,
        "emg_artifact": False,
    }
    model = load_classifier_model(CARD)
    models = {"EMG_FLEX_WS": model}
    result = classify_rep(rep, signals, availability, models)
    payload = classify_for_a11(rep, signals, availability, models)
    assert result.status == "available" and result.path == "emg_flex_whole_session"
    assert result.model_version == "2.0.0" and result.feature_version == "2.0.0+welch-v04"
    assert result.diagnostics["a07_provider"] == "smartmuscle.emg_features.whole_session_features"
    assert payload["predicted_class"] == result.predicted_class

    # A06 integration: replay one actual A06 historical training-fold threshold
    # with its actual negative gain report.  The A10 result remains primary.
    fold = pd.read_csv(FOLDS).iloc[0]
    policy = {
        "policy_version": "A10-B5-MINIMAL-EXAMPLE-A06-HISTORICAL-REPLAY-NOT-FROZEN",
        "frozen": True,
        "rule": {
            "kind": "tilt_threshold",
            "feature": "peak_tilt_deg",
            "threshold_deg": float(fold["chosen_threshold_deg"]),
            "above_class": "shoulder_press",
            "below_class": "bench",
            "min_quality": 0.5,
            "min_coverage": 0.5,
        },
        "gain_report": {
            "same_fold": True,
            "same_segments": True,
            "truth_fields_used_for_routing": False,
            "n_reviewable": int(fold["train_n"]),
            "corrected": int(fold["train_corrected"]),
            "new_wrong": int(fold["train_new_wrong"]),
            "net_gain": int(fold["train_net_gain"]),
            "coverage": float(fold["train_coverage"]),
            "evidence_level": "a06_historical_training_fold_candidate_not_a_frozen_policy",
        },
    }
    base = ClassificationResult(
        status="available",
        predicted_class="bench",
        probabilities={"bench": 0.7, "curl": 0.05, "fly": 0.05, "lateral_raise": 0.1, "shoulder_press": 0.1},
        path="imu9_bp",
        confidence=0.7,
        class_order=CLASSES,
    )
    features = {
        "status": "available",
        "mode": "gravity_reference",
        "quality": 1.0,
        "coverage": 1.0,
        "motion_level": "adequate",
        "peak_tilt_deg": 80.0,
        "gravity_change_deg": 40.0,
        "n_samples": 100,
    }
    review = review_class(features, base, policy=policy)
    reviewed = apply_a06_review(base, review)
    assert reviewed.predicted_class == base.predicted_class == "bench"
    assert reviewed.review_applied is False and review.override_enabled is False
    assert "a06_review_conflict" in reviewed.conflict_flags

    out = {
        "schema_version": "a10.batch5.minimal_example_output.v1",
        "module_version": "A10-B5-R1",
        "evidence_level": "fixed_interface_sample_not_independent_performance",
        "a07_sample_source": str(A07_SAMPLE.relative_to(ROOT)),
        "a11_payload": payload,
        "classification_result": result.to_dict(),
        "a06_review_example": {
            "note": "A06 actual training-fold threshold + negative gain replayed against a synthetic initial A10 verdict; primary retained.",
            "review": reviewed.review,
            "final_predicted_class": reviewed.predicted_class,
            "primary_predicted_class": reviewed.primary_predicted_class,
            "review_applied": reviewed.review_applied,
            "conflict_flags": list(reviewed.conflict_flags),
        },
        "assertions_passed": True,
    }
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print("a06_conflict_flags", list(reviewed.conflict_flags))
    print("wrote", OUTPUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
