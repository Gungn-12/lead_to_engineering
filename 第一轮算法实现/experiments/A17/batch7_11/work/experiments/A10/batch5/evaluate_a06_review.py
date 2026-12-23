#!/usr/bin/env python3
# ruff: noqa: E402  # local script inserts E on sys.path before package imports
"""Replay A06-B5-R1 review evidence through the A10-B5 review adapter.

Reads A06's delivered historical features/gain report/folds only.  It does not
invent a positive-gain policy: the candidate fold thresholds are replayed with
the frozen gate solely to show that A10 reads A06 class_conflict/pose_class,
override_enabled and the negative gain report, flags conflicts, and keeps the
primary A10 class in every case.  No A06 or A10 weight is trained or changed.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from smartmuscle.classification import CLASSES, ClassificationResult, apply_a06_review
from smartmuscle.classification.specs import get_feature_spec
from smartmuscle.orientation import review_class

BATCH = ROOT / "experiments" / "A10" / "batch5"
A06 = ROOT / "experiments" / "A06"
REPORT = A06 / "historical_gain_report.json"
FOLDS = A06 / "historical_gain_folds.csv"
FEATURES = A06 / "historical_review_features.csv"
A10_PRED = ROOT / "experiments" / "A10" / "historical_auto_predictions.csv"
METRICS = BATCH / "a06_review_integration_metrics.json"
PREDICTIONS = BATCH / "a06_review_integration_predictions.csv"


def sha256(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            d.update(block)
    return d.hexdigest()


def build_base(row: Any) -> ClassificationResult:
    probs = {cls: float(getattr(row, f"BP_prob_{cls}")) for cls in CLASSES}
    return ClassificationResult(
        status="available",
        predicted_class=str(row.BP_pred),
        probabilities=probs,
        path="imu9_bp",
        confidence=float(row.BP_confidence),
        class_order=CLASSES,
        feature_version=get_feature_spec("BP").feature_version,
        model_id=None,
        model_version="1.0.0",
    )


def candidate_policy(fold: Any) -> dict[str, Any]:
    """A06's training-side threshold replayed as a negative-gain candidate.

    These policies were *not* frozen by A06 (0/20 positive training folds).
    ``frozen=True`` is only used to pass A06's structural rule path so its
    frozen gate rejects on the actual negative gain; the policy_version says
    it is a replay, not an adopted rule.
    """

    train_corrected = int(fold.train_corrected)
    train_new_wrong = int(fold.train_new_wrong)
    train_net = int(fold.train_net_gain)
    assert train_net == train_corrected - train_new_wrong
    return {
        "policy_version": f"A10-B5-A06-HISTORICAL-THRESHOLD-REPLAY-NOT-FROZEN-{fold.held_out_subject}",
        "frozen": True,
        "rule": {
            "kind": "tilt_threshold",
            "feature": "peak_tilt_deg",
            "threshold_deg": float(fold.chosen_threshold_deg),
            "above_class": "shoulder_press",
            "below_class": "bench",
            "min_quality": 0.5,
            "min_coverage": 0.5,
        },
        "gain_report": {
            "same_fold": True,
            "same_segments": True,
            "truth_fields_used_for_routing": False,
            "n_reviewable": int(fold.train_n),
            "corrected": train_corrected,
            "new_wrong": train_new_wrong,
            "net_gain": train_net,
            "coverage": float(fold.train_coverage),
            "evidence_level": "a06_historical_training_fold_candidate_not_a_frozen_policy",
            "held_out_subject_not_used_for_threshold": str(fold.held_out_subject),
        },
    }


def main() -> dict[str, Any]:
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    folds = pd.read_csv(FOLDS)
    features = pd.read_csv(FEATURES)
    a10 = pd.read_csv(A10_PRED)
    assert len(folds) == 20 and len(features) == 1239
    assert int(report["folds_with_training_positive_gain"]) == 0
    assert int(report["n_segments_total"]) == 3139 and int(report["n_reviewable_by_initial_class"]) == 1239

    pred_sub = a10[a10["detector"] == "三路加FLEX拆分"].copy()
    keys = ["subject", "exercise", "start_ms", "end_ms"]
    for df in (features, pred_sub):
        for c in ("start_ms", "end_ms"):
            df[c] = df[c].round().astype(int)
    merged = features.merge(
        pred_sub[keys + ["BP_pred", "BP_confidence"] + [f"BP_prob_{c}" for c in CLASSES] + ["boundary_ok"]],
        on=keys,
        how="left",
        suffixes=("", "_a10"),
        validate="one_to_one",
    )
    assert len(merged) == 1239 and merged["BP_confidence"].notna().all()
    assert (merged["BP_pred"] == merged["BP_pred_a10"]).all()
    assert np.allclose(merged["BP_confidence"], merged["BP_confidence_a10"])
    folds_by_subject = {row.held_out_subject: row for row in folds.itertuples(index=False)}
    assert set(merged["subject"].unique()) == set(folds_by_subject)

    candidate_rows: list[dict[str, Any]] = []
    default_rows: list[dict[str, Any]] = []
    for i, row in enumerate(merged.itertuples(index=False)):
        base = build_base(row)
        # A06 receives only its feature mapping + A10 primary result (no truth keys).
        feats = row._asdict()
        policy = candidate_policy(folds_by_subject[row.subject])
        review = review_class(feats, base, policy=policy)
        out = apply_a06_review(base, review)
        assert out.predicted_class == base.predicted_class
        assert out.primary_predicted_class == base.predicted_class
        assert out.review_applied is False
        candidate_rows.append(
            {
                "subject": row.subject,
                "exercise": row.exercise,
                "start_ms": int(row.start_ms),
                "end_ms": int(row.end_ms),
                "primary_predicted_class": base.predicted_class,
                "final_predicted_class": out.predicted_class,
                "review_status": review.status,
                "review_reason": review.reason,
                "eligible": bool(review.eligible),
                "pose_class": review.pose_class,
                "class_conflict": bool(review.class_conflict),
                "override_enabled": bool(review.override_enabled),
                "a10_override_applied": bool(out.review_applied),
                "a06_review_conflict_flag": "a06_review_conflict" in out.conflict_flags,
                "chosen_threshold_deg": float(policy["rule"]["threshold_deg"]),
                "train_net_gain": int(policy["gain_report"]["net_gain"]),
                "gain_report_used": True,
            }
        )
        # The same evidence without a candidate rule: A06 default advisory only.
        default_review = review_class(feats, base)
        default_out = apply_a06_review(base, default_review)
        default_rows.append(
            {
                "review_status": default_review.status,
                "review_reason": default_review.reason,
                "eligible": bool(default_review.eligible),
                "class_conflict": bool(default_review.class_conflict),
                "override_enabled": bool(default_review.override_enabled),
                "a10_override_applied": bool(default_out.review_applied),
                "a10_conflict_flag": "a06_review_conflict" in default_out.conflict_flags,
            }
        )

    cand = pd.DataFrame(candidate_rows)
    default = pd.DataFrame(default_rows)
    assert (cand["final_predicted_class"] == cand["primary_predicted_class"]).all()
    assert (~cand["a10_override_applied"].astype(bool)).all()
    assert (~cand["override_enabled"].astype(bool)).all()
    assert (~default["override_enabled"].astype(bool)).all()
    assert (~default["a10_override_applied"].astype(bool)).all()

    base_errors = int((cand["final_predicted_class"] != cand["exercise"]).sum())
    assert base_errors == 55 == int(report["base_a10"]["errors"])
    switched = int((cand["pose_class"].notna() & (cand["pose_class"] != cand["primary_predicted_class"])).sum())
    # A06 reported ungated candidate switched=428; this replay must see the same
    # candidate disagreement while the frozen gate blocks all switches.
    assert switched == int(report["ungated_candidate_rule_counterfactual"]["switched"])
    assert int(cand["a06_review_conflict_flag"].sum()) == switched
    assert int(default["a10_conflict_flag"].sum()) == 0
    assert set(default["review_reason"]) == {"review_rule_not_frozen"}
    assert int(default["eligible"].sum()) == 1239

    cand.to_csv(PREDICTIONS, index=False, encoding="utf-8")
    metrics = {
        "schema_version": "a10.batch5.a06_review_integration_metrics.v1",
        "module_version": "A10-B5-R1",
        "evidence_level": "a06_historical_saved_prediction_review_replay_no_retraining",
        "a06_report_path": str(REPORT.relative_to(ROOT)),
        "a06_report_sha256": sha256(REPORT),
        "a06_folds_csv_sha256": sha256(FOLDS),
        "a06_features_csv_sha256": sha256(FEATURES),
        "a10_predictions_csv_sha256": sha256(A10_PRED),
        "n_segments_total": int(report["n_segments_total"]),
        "n_reviewable": len(cand),
        "n_feature_usable": len(cand),
        "base_a10_correct": int(report["base_a10"]["correct"]),
        "base_a10_errors": int(report["base_a10"]["errors"]),
        "base_a10_accuracy": float(report["base_a10"]["accuracy"]),
        "a06_folds_with_training_positive_gain": int(report["folds_with_training_positive_gain"]),
        "a06_reported_gated_policy_result": report["gated_policy_result"],
        "a06_reported_ungated_candidate": report["ungated_candidate_rule_counterfactual"],
        "a10_candidate_replay": {
            "n_candidate_conflicts_from_pose_class": switched,
            "n_a06_review_conflict_flags": int(cand["a06_review_conflict_flag"].sum()),
            "n_override_enabled_reviews": int(cand["override_enabled"].sum()),
            "n_a10_override_applied": int(cand["a10_override_applied"].sum()),
            "corrected": 0,
            "new_wrong": 0,
            "net_gain": 0,
            "switched": 0,
            "coverage_of_override": 0.0,
            "after_errors": base_errors,
            "after_accuracy": float((~ (cand["final_predicted_class"] != cand["exercise"])).mean()),
            "note": "All candidate pose conflicts are flagged as evidence; A10's frozen policy keeps its primary class because A06's same-fold training gain is negative and no independent positive-gain acceptance exists.",
        },
        "a10_default_no_policy": {
            "review_status_counts": {str(k): int(v) for k, v in default["review_status"].value_counts().items()},
            "review_reason_counts": {str(k): int(v) for k, v in default["review_reason"].value_counts().items()},
            "eligible": int(default["eligible"].sum()),
            "override_enabled": int(default["override_enabled"].sum()),
            "a10_override_applied": int(default["a10_override_applied"].sum()),
            "a06_review_conflict_flags": int(default["a10_conflict_flag"].sum()),
        },
        "truth_fields_used_for_routing": False,
        "same_fold": True,
        "same_segments": True,
        "note": "Candidate thresholds are replayed from A06's training folds as NOT-FROZEN counterfactuals; the actual A06 policy remains None and no override is enabled or applied. Ground-truth exercise is used only for aggregate scoring after the review, never passed to review_class.",
    }
    METRICS.write_text(json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in ("n_reviewable", "base_a10_correct", "base_a10_errors", "a06_folds_with_training_positive_gain")}, ensure_ascii=False))
    print(json.dumps(metrics["a10_candidate_replay"], ensure_ascii=False, indent=2))
    print(json.dumps(metrics["a10_default_no_policy"], ensure_ascii=False, indent=2))
    return metrics


if __name__ == "__main__":
    main()
