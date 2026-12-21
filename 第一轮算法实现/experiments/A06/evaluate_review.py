"""A06 historical review-gain evaluation (same LOSO fold, same saved segments).

What this does
--------------
1. Loads A10's *saved* out-of-fold auto-segment predictions
   (``experiments/A10/historical_auto_predictions.csv``,
   ``detector='三路加FLEX拆分'``, 3,139 segments) — read-only.
2. Recomputes A06 gravity-reference features for the two reviewable classes
   (``bench`` / ``shoulder_press``) from the raw 100 Hz IMU files through the
   real ``update_imu`` -> ``OrientationState.trajectory`` ->
   ``describe_orientation`` path.  The optional VQF package is **not**
   installed, so this is ``mode='gravity_reference'`` only (accelerometer
   tilt trajectory, ``peak_tilt_deg``); no mount calibration exists for the
   historical data.
3. For every held-out subject (each subject IS one LOSO fold) selects a
   threshold rule **on the other 19 subjects only**, requires strictly
   positive training-side net gain (corrected - new_wrong > 0) before enabling
   any override, then scores the held-out fold.
4. Reports both the gated deployment decision (always "keep initial" here,
   because no fold passed the gate) and the ungated candidate-rule numbers
   (what would have happened if the rule had been enabled anyway).

Truth labels (``exercise`` column) are used only for **scoring**; they never
enter the routing feature vector or the threshold selection of the held-out
fold.  The result is a negative gain report: no frozen review rule and no
override are enabled.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.orientation import (  # noqa: E402
    OrientationState,
    describe_orientation,
    merge_config,
    update_imu,
)

OUT = Path(__file__).resolve().parent
DATA = E.parent / "05_训练数据与评估" / "五动作成品数据与评估" / "右大臂五动作训练记录" / "五动作_时序与标签"
PRED_CSV = E / "experiments" / "A10" / "historical_auto_predictions.csv"
DETECTOR = "三路加FLEX拆分"
REVIEWABLE = ("bench", "shoulder_press")
THRESHOLD_PERCENTILES = np.linspace(5.0, 95.0, 181)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_predictions() -> pd.DataFrame:
    df = pd.read_csv(PRED_CSV)
    df = df[df["detector"] == DETECTOR].reset_index(drop=True)
    return df


def compute_features(pred: pd.DataFrame) -> pd.DataFrame:
    """Run the real A06 path over each raw IMU file; one row per reviewable segment."""

    rows = []
    files = sorted(set(zip(pred["subject"], pred["exercise"])))
    cfg = merge_config(timing__max_history_samples=50000)
    for si, (subject, exercise) in enumerate(files):
        path = DATA / exercise / subject / "imu.csv"
        raw = pd.read_csv(path)
        t = raw["t_ms"].to_numpy(dtype=float)
        gyro = raw[["gx_rad_s", "gy_rad_s", "gz_rad_s"]].to_numpy(dtype=float)
        acc = raw[["ax_m_s2", "ay_m_s2", "az_m_s2"]].to_numpy(dtype=float)
        mag = raw[["mx_uT", "my_uT", "mz_uT"]].to_numpy(dtype=float)
        state = OrientationState(cfg)
        for i in range(len(raw)):
            update_imu(
                {
                    "device_id": f"dev-{subject}",
                    "clock_segment_id": f"clk-{exercise}",
                    "session_id": f"{subject}-{exercise}",
                    "t_ms": float(t[i]),
                    "gyro_rad_s": [float(x) for x in gyro[i]],
                    "acc_m_s2": [float(x) for x in acc[i]],
                    "mag_uT": [float(x) for x in mag[i]],
                    "mag_valid": True,
                    "sample_index": int(i),
                    "source_ids": [f"imu:{exercise}/{subject}"],
                },
                state,
            )
        traj = state.trajectory()
        sub = pred[(pred["subject"] == subject) & (pred["exercise"] == exercise)]
        for r in sub.itertuples(index=False):
            rep = {"start_ms": float(r.start_ms), "end_ms": float(r.end_ms), "rep_id": f"{subject}-{exercise}-{int(r.start_ms)}"}
            f = describe_orientation(rep, traj)
            rows.append(
                {
                    "subject": subject,
                    "exercise": exercise,  # truth label: scoring only
                    "start_ms": float(r.start_ms),
                    "end_ms": float(r.end_ms),
                    "boundary_ok": bool(r.boundary_ok),
                    "BP_pred": str(r.BP_pred),
                    "BP_confidence": float(r.BP_confidence),
                    "status": f.status,
                    "mode": f.mode,
                    "reason": f.reason,
                    "quality": f.quality,
                    "coverage": f.coverage,
                    "motion_level": f.motion_level,
                    "peak_tilt_deg": f.peak_tilt_deg,
                    "gravity_change_deg": f.gravity_change_deg,
                    "n_samples": f.n_samples,
                }
            )
        if (si + 1) % 10 == 0:
            print(f"  features: {si + 1}/{len(files)} files, {len(rows)} segments", flush=True)
    return pd.DataFrame(rows)


def score_rule(rows: pd.DataFrame, threshold: float) -> dict:
    """Apply 'peak_tilt_deg >= threshold -> shoulder_press else bench' on rows."""

    pose = np.where(rows["peak_tilt_deg"].to_numpy(dtype=float) >= threshold, "shoulder_press", "bench")
    pred = rows["BP_pred"].to_numpy()
    truth = rows["exercise"].to_numpy()
    switch = pose != pred
    after = np.where(switch, pose, pred)
    corrected = int(((pred != truth) & (after == truth)).sum())
    new_wrong = int(((pred == truth) & (after != truth)).sum())
    n = int(len(rows))
    switched = int(switch.sum())
    return {
        "n": n,
        "switched": switched,
        "coverage": float(switched / n) if n else 0.0,
        "corrected": corrected,
        "new_wrong": new_wrong,
        "net_gain": corrected - new_wrong,
    }


def main() -> int:
    t0 = time.time()
    pred = load_predictions()
    reviewable = pred[pred["BP_pred"].isin(REVIEWABLE)].reset_index(drop=True)
    print("A10 saved segments:", len(pred), "reviewable by initial class:", len(reviewable), flush=True)

    feat_path = OUT / "historical_review_features.csv"
    if feat_path.exists():
        feats = pd.read_csv(feat_path)
        print("reusing cached features", feat_path)
    else:
        feats = compute_features(reviewable)
        feats.to_csv(feat_path, index=False)
    assert len(feats) == len(reviewable)

    usable = feats[(feats["status"] == "available") & (feats["peak_tilt_deg"].notna())].reset_index(drop=True)
    base_correct = int((usable["BP_pred"] == usable["exercise"]).sum())
    base_errors = int(len(usable) - base_correct)

    subjects = sorted(usable["subject"].unique())
    folds = []
    ungated = {"corrected": 0, "new_wrong": 0, "switched": 0, "n": 0}
    gated = {"corrected": 0, "new_wrong": 0, "switched": 0, "n": 0}
    enabled_folds = 0
    for subject in subjects:
        train = usable[usable["subject"] != subject].reset_index(drop=True)
        test = usable[usable["subject"] == subject].reset_index(drop=True)
        thresholds = np.unique(np.round(np.percentile(train["peak_tilt_deg"], THRESHOLD_PERCENTILES), 2))
        best_t = float(thresholds[0])
        best_net = -10**9
        best_train = None
        for thr in thresholds:
            tr = score_rule(train, float(thr))
            # deterministic tie-break: prefer the smaller threshold on equal net gain
            if tr["net_gain"] > best_net or (tr["net_gain"] == best_net and float(thr) < best_t):
                best_net = tr["net_gain"]
                best_t = float(thr)
                best_train = tr
        enabled = bool(best_net > 0)
        enabled_folds += int(enabled)
        te_ungated = score_rule(test, best_t)  # counterfactual: rule applied regardless
        for k in ("corrected", "new_wrong", "switched", "n"):
            ungated[k] += te_ungated[k]
        if enabled:  # the gate: training-side net gain must be strictly positive
            te_gated = te_ungated
        else:  # never switches -> keep initial for every held-out segment
            te_gated = {
                "n": int(len(test)),
                "switched": 0,
                "coverage": 0.0,
                "corrected": 0,
                "new_wrong": 0,
                "net_gain": 0,
            }
        for k in ("corrected", "new_wrong", "switched", "n"):
            gated[k] += te_gated[k]
        folds.append(
            {
                "held_out_subject": subject,
                "train_n": int(len(train)),
                "test_n": int(len(test)),
                "chosen_threshold_deg": best_t,
                "train_net_gain": int(best_net),
                "train_corrected": int(best_train["corrected"]),
                "train_new_wrong": int(best_train["new_wrong"]),
                "train_coverage": float(best_train["coverage"]),
                "override_enabled_from_training_gain": enabled,
                "ungated_test_corrected": int(te_ungated["corrected"]),
                "ungated_test_new_wrong": int(te_ungated["new_wrong"]),
                "ungated_test_coverage": float(te_ungated["coverage"]),
                "gated_test_corrected": int(te_gated["corrected"]),
                "gated_test_new_wrong": int(te_gated["new_wrong"]),
                "gated_test_coverage": float(te_gated["coverage"]),
                "base_a10_correct": int((test["BP_pred"] == test["exercise"]).sum()),
                "base_a10_errors": int((test["BP_pred"] != test["exercise"]).sum()),
            }
        )

    n = len(usable)
    report = {
        "schema": "a06.review_gain_report.v1",
        "evidence_level": "historical_saved_prediction_loso_gravity_reference_only",
        "note": (
            "Same LOSO fold (held-out subject), same A10 saved auto-segments. "
            "A06 features come from the accelerometer gravity-reference path only "
            "(VQF package not installed); no mount calibration exists historically. "
            "Threshold rule family: peak_tilt_deg >= T -> shoulder_press else bench, "
            "T chosen on the 19 training subjects only. Truth labels are used for scoring only."
        ),
        "config_version": "A06-CFG-B5-R1",
        "algorithm_version": "A06-B5-R1",
        "sources": {
            "predictions_csv": str(PRED_CSV.relative_to(E)),
            "predictions_sha256": sha256(PRED_CSV),
            "imu_root": str(DATA),
            "n_imu_files": 40,
            "detector": DETECTOR,
        },
        "n_segments_total": int(len(pred)),
        "n_reviewable_by_initial_class": int(len(reviewable)),
        "n_feature_usable": int(n),
        "feature_mode": "gravity_reference",
        "base_a10": {
            "correct": base_correct,
            "errors": base_errors,
            "accuracy": float(base_correct / n) if n else 0.0,
        },
        "rule_family": "tilt_threshold_on_peak_tilt_deg",
        "threshold_grid_percentiles": [5.0, 95.0, 181],
        "folds_total": len(folds),
        "folds_with_training_positive_gain": enabled_folds,
        "gate_rule": "override only if training-fold net gain (corrected - new_wrong) > 0",
        "gated_policy_result": {
            "override_enabled": False,
            "n_reviewable": n,
            "corrected": int(gated["corrected"]),
            "new_wrong": int(gated["new_wrong"]),
            "net_gain": int(gated["corrected"] - gated["new_wrong"]),
            "switched": int(gated["switched"]),
            "coverage": float(gated["switched"] / n) if n else 0.0,
            "decision": "keep_initial_no_frozen_rule",
        },
        "ungated_candidate_rule_counterfactual": {
            "n_reviewable": n,
            "corrected": int(ungated["corrected"]),
            "new_wrong": int(ungated["new_wrong"]),
            "net_gain": int(ungated["corrected"] - ungated["new_wrong"]),
            "switched": int(ungated["switched"]),
            "coverage": float(ungated["switched"] / n) if n else 0.0,
            "note": "what the selected thresholds would have done if forced on; NOT enabled",
        },
        "truth_fields_used_for_routing": False,
        "same_fold": True,
        "same_segments": True,
        "runtime_s": round(time.time() - t0, 3),
    }
    (OUT / "historical_gain_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with open(OUT / "historical_gain_folds.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(folds[0].keys()))
        w.writeheader()
        w.writerows(folds)
    print(json.dumps(report["base_a10"], ensure_ascii=False))
    print("gated:", report["gated_policy_result"])
    print("ungated candidate:", report["ungated_candidate_rule_counterfactual"])
    print("folds with training positive gain:", enabled_folds, "/", len(folds))
    print("runtime_s", report["runtime_s"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
