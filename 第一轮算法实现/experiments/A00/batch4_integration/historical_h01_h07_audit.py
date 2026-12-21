#!/usr/bin/env python3
"""A00-B4-I1: verify the applicable H01–H07 historical rows.

This script reads the batch-four evidence and the frozen input manifest.  It
does not retrain a model and does not invoke an online detector.  Every row is
tagged with its actual evidence class so saved-prediction replay, retraining
and causal replay cannot be conflated.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

import datasets  # noqa: E402

OUT = Path(__file__).resolve().parent / "historical_h01_h07_audit.json"


def _json(rel: str) -> dict[str, Any]:
    return json.loads((E / rel).read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _h01() -> dict[str, Any]:
    manifest = datasets.build_manifest()
    rep_labels = datasets.load_rep_labels(manifest)
    full = _json("experiments/A00/batch3/a02_full_audit/full_audit.json")
    totals = full["totals"]
    inventory = full["index_inventory"]
    ok = (
        manifest.summary["session_count"] == 100
        and manifest.summary["subject_count"] == 20
        and manifest.summary["total_sets"] == 300
        and len(rep_labels) == 3173
        and sum(1 for row in rep_labels if row["flag"]) == 57
        and len({row["session_id"] for row in rep_labels}) == 100
        and len({(row["session_id"], row["set"]) for row in rep_labels}) == 300
        and full["all_ok"] is True
        and totals["sessions"] == 100
        and totals["blocks"] == 450000
        and totals["emg_samples"] == 18_000_000
        and totals["imu_samples"] == 3_600_000
        and totals["flex_samples"] == 1_800_000
        and inventory["reps"] == 3173
        and inventory["flagged_reps"] == 57
    )
    return {
        "ok": bool(ok),
        "evidence_class": "dataset_protocol_inventory",
        "expected": {
            "subjects": 20,
            "sessions": 100,
            "sets": 300,
            "planned_reps": 3173,
            "flagged_reps": 57,
            "blocks": 450000,
            "emg_samples": 18_000_000,
            "imu_samples": 3_600_000,
            "flex_samples": 1_800_000,
        },
        "actual": {
            "subjects": manifest.summary["subject_count"],
            "sessions": manifest.summary["session_count"],
            "sets": manifest.summary["total_sets"],
            "planned_reps": len(rep_labels),
            "flagged_reps": sum(1 for row in rep_labels if row["flag"]),
            "blocks": totals["blocks"],
            "emg_samples": totals["emg_samples"],
            "imu_samples": totals["imu_samples"],
            "flex_samples": totals["flex_samples"],
            "full_audit_all_ok": full["all_ok"],
        },
        "manifest_digest": manifest.manifest_digest,
        "full_audit": "experiments/A00/batch3/a02_full_audit/full_audit.json",
    }


def _from_split_check() -> tuple[dict[str, Any], dict[str, Any]]:
    split = _json("experiments/A09/historical_split_check.json")
    before = split["before"]
    after = split["after"]
    source_ok = _sha(E.parent / split["source_csv"]) == split["source_csv_sha256"]
    comparison_ok = (
        _sha(E.parent / split["comparison_csv"]) == split["comparison_csv_sha256"]
    )
    start_f1 = 2 * after["start_tp"] / (
        2 * after["start_tp"] + after["start_fp"] + after["start_fn"]
    )
    double_f1 = 2 * after["double_boundary_tp"] / (
        2 * after["double_boundary_tp"]
        + after["double_boundary_fp"]
        + after["double_boundary_fn"]
    )
    h02 = {
        "ok": bool(
            before["n_pred"] == 3079
            and before["start_tp"] == 3079
            and before["double_boundary_tp"] == 2995
            and split["status"] == "pass"
        ),
        "evidence_class": "saved_prediction_replay_no_retraining",
        "n_pred": before["n_pred"],
        "start_tp": before["start_tp"],
        "double_boundary_tp": before["double_boundary_tp"],
        "source_sha256_ok": source_ok,
        "comparison_csv_sha256_ok": comparison_ok,
    }
    h03 = {
        "ok": bool(
            after["n_pred"] == 3139
            and after["start_fn"] == 34
            and after["start_fp"] == 0
            and after["double_boundary_tp"] == 3106
            and after["double_boundary_fn"] == 67
            and after["double_boundary_fp"] == 33
            and math.isclose(after["start_f1"], start_f1, rel_tol=1e-15)
            and math.isclose(after["double_boundary_f1"], double_f1, rel_tol=1e-15)
            and round(after["start_f1"], 6) == 0.994613
            and round(after["double_boundary_f1"], 6) == 0.984157
        ),
        "evidence_class": "saved_prediction_replay_no_retraining",
        "n_pred": after["n_pred"],
        "start_tp": after["start_tp"],
        "start_fn": after["start_fn"],
        "start_fp": after["start_fp"],
        "start_f1": after["start_f1"],
        "double_boundary_tp": after["double_boundary_tp"],
        "double_boundary_fn": after["double_boundary_fn"],
        "double_boundary_fp": after["double_boundary_fp"],
        "double_boundary_f1": after["double_boundary_f1"],
        "source_sha256_ok": source_ok,
        "comparison_csv_sha256_ok": comparison_ok,
    }
    return h02, h03


def _h04_h07() -> tuple[dict[str, Any], dict[str, Any]]:
    auto = _json("experiments/A10/historical_auto_metrics.json")
    split_bp = auto["per_detector"]["三路加FLEX拆分"]["BP"]
    split_b = auto["per_detector"]["三路加FLEX拆分"]["B"]
    target = auto["target_checks"]
    joint_f1 = 2 * split_bp["joint_correct"] / (
        auto["n_ref_total"] + split_bp["n_pred"]
    )
    h04 = {
        "ok": bool(
            auto["n_ref_total"] == 3173
            and split_bp["n_pred"] == 3139
            and split_b["joint_correct"] == 3041
            and split_bp["joint_correct"] == 3052
            and split_bp["boundary_correct"] == 3106
            and split_bp["joint_f1_denominator"] == 6312
            and math.isclose(split_bp["joint_f1"], joint_f1, rel_tol=1e-15)
            and target["bp_split_joint_correct"] == 3052
            and target["bp_split_double_boundary_correct"] == 3106
            and target["bp_split_joint_f1_denominator"] == 6312
            and target["denominator_matches_reference"] is True
        ),
        "evidence_class": "raw_waveform_retrained_loso_on_saved_prediction_boundaries",
        "detector": "三路加FLEX拆分",
        "n_ref": auto["n_ref_total"],
        "n_pred": split_bp["n_pred"],
        "all_detectors_prediction_rows": auto["n_pred_total"],
        "B_joint_correct": split_b["joint_correct"],
        "BP_joint_correct": split_bp["joint_correct"],
        "BP_joint_f1": split_bp["joint_f1"],
        "BP_joint_f1_denominator": split_bp["joint_f1_denominator"],
        "B_joint_f1": split_b["joint_f1"],
        "class_sequence_reproduction": auto["class_sequence_reproduction"],
    }
    given = _json("experiments/A10/historical_given_metrics.json")
    metrics = given["metrics"]
    h07 = {
        "ok": bool(
            given["n"] == 3173
            and round(metrics["L"]["accuracy"] * 100, 2) == 66.72
            and round(metrics["LR"]["accuracy"] * 100, 2) == 73.34
            and metrics["L"]["errors"] == 1056
            and metrics["LR"]["errors"] == 846
        ),
        "evidence_class": "historical_given_segment_ablative_retrain_history_bin256",
        "6d": {
            "accuracy": metrics["L"]["accuracy"],
            "accuracy_percent": metrics["L"]["accuracy"] * 100,
            "errors": metrics["L"]["errors"],
            "n": metrics["L"]["n"],
        },
        "14d": {
            "accuracy": metrics["LR"]["accuracy"],
            "accuracy_percent": metrics["LR"]["accuracy"] * 100,
            "errors": metrics["LR"]["errors"],
            "n": metrics["LR"]["n"],
        },
        "deployable": given["deployable"],
    }
    return h04, h07


def _h05() -> dict[str, Any]:
    turn = _json("experiments/A11/historical_single_turn_metrics.json")
    actual = turn["actual"]
    checks = turn["target_checks"]
    ok = (
        turn["status"] == "pass"
        and actual["overall"]["n"] == 3106
        and actual["non_curl"]["n"] == 2478
        and actual["curl"]["n"] == 628
        and all(checks.values())
        and round(actual["overall"]["mae_ms"], 2) == 13.46
        and round(actual["non_curl"]["mae_ms"], 2) == 7.38
        and round(actual["curl"]["mae_ms"], 2) == 37.42
        and turn["is_online_causal"] is False
        and turn["is_four_stage_validation"] is False
    )
    return {
        "ok": bool(ok),
        "evidence_class": "saved_prediction_selection_plus_raw_waveform_offline_recomputation",
        "evidence_level": turn["evidence_level"],
        "n_double_boundary_matches": turn["matching"]["n_double_boundary_matches"],
        "overall": actual["overall"],
        "non_curl": actual["non_curl"],
        "curl": actual["curl"],
        "target_checks": checks,
        "is_four_stage_validation": turn["is_four_stage_validation"],
        "is_online_causal": turn["is_online_causal"],
        "is_independent_measurement": turn["is_independent_measurement"],
    }


def _h06() -> dict[str, Any]:
    loso = _json("experiments/A05/batch3/loso_metrics.json")
    six = loso["feature_sets"]["6"]["overall"]
    nine = loso["feature_sets"]["9"]["overall"]
    ok = (
        six["detected"] == 52
        and six["missed"] == 5
        and six["false_positives"] == 4
        and nine["detected"] == 52
        and nine["missed"] == 5
        and nine["false_positives"] == 3
        and six["n"] == nine["n"] == 3173
        and six["n_positive"] == nine["n_positive"] == 57
        and six["coverage"] == nine["coverage"] == 1.0
        and six["rejection_rate"] == nine["rejection_rate"] == 0.0
        and math.isclose(six["average_precision"], 0.9233640297276309, rel_tol=1e-15)
        and math.isclose(nine["average_precision"], 0.9387397842076102, rel_tol=1e-15)
    )
    return {
        "ok": bool(ok),
        "evidence_class": "raw_waveform_retrained_loso_on_given_reference_boundaries",
        "evidence_level": loso["evidence_level"],
        "6d": {
            "average_precision": six["average_precision"],
            "detected": six["detected"],
            "missed": six["missed"],
            "false_positives": six["false_positives"],
            "coverage": six["coverage"],
            "rejection_rate": six["rejection_rate"],
            "n": six["n"],
            "n_positive": six["n_positive"],
        },
        "9d": {
            "average_precision": nine["average_precision"],
            "detected": nine["detected"],
            "missed": nine["missed"],
            "false_positives": nine["false_positives"],
            "coverage": nine["coverage"],
            "rejection_rate": nine["rejection_rate"],
            "n": nine["n"],
            "n_positive": nine["n_positive"],
        },
    }


def _separate_auto_backtest() -> dict[str, Any]:
    """New A05-B4 evidence, explicitly not used to fill H06/H07."""

    result = _json("experiments/A05/batch4/auto_backtest_result.json")
    primary = result["result_primary_double_boundary"]
    sensitivity = result["result_sensitivity_all_start_matched"]
    return {
        "note": "A05-B4 automatic-boundary backtest is separate new evidence; it is NOT the H06/H07 given-boundary result.",
        "evidence_class": result["evidence_level"],
        "given_segment_ap_reused": result["given_segment_ap_reused"],
        "n_auto": result["matching"]["n_auto"],
        "n_reference": result["matching"]["n_reference"],
        "primary_double_boundary_assessed": 3106,
        "primary_6d_ap": primary["6"]["average_precision"],
        "primary_6d_detected": primary["6"]["detected"],
        "primary_6d_false_positives": primary["6"]["false_positives"],
        "primary_6d_missed": primary["6"]["missed"],
        "primary_9d_ap": primary["9"]["average_precision"],
        "primary_9d_detected": primary["9"]["detected"],
        "primary_9d_false_positives": primary["9"]["false_positives"],
        "primary_9d_missed": primary["9"]["missed"],
        "sensitivity_6d_ap": sensitivity["6"]["average_precision"],
        "sensitivity_9d_ap": sensitivity["9"]["average_precision"],
        "unjudgeable_primary": 0,
        "coverage": primary["9"]["coverage"],
    }


def main() -> int:
    h01 = _h01()
    h02, h03 = _from_split_check()
    h04, h07 = _h04_h07()
    h05 = _h05()
    h06 = _h06()
    rows = {"H01": h01, "H02": h02, "H03": h03, "H04": h04,
            "H05": h05, "H06": h06, "H07": h07}
    auto = _separate_auto_backtest()
    payload = {
        "audit": "A00-B4-I1 historical H01-H07 checks",
        "all_ok": all(row["ok"] for row in rows.values()),
        "rows": rows,
        "separate_evidence": {
            "a05_auto_boundary_backtest": auto,
            "causal_replay_used_for_H": False,
        },
        "evidence_boundary": {
            "saved_prediction_replay": ["H02", "H03"],
            "retraining": ["H04", "H06", "H07"],
            "raw_waveform_offline_recomputation_no_retrain": ["H05"],
            "dataset_inventory": ["H01"],
        },
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"all_ok": payload["all_ok"],
                      "rows": {key: value["ok"] for key, value in rows.items()}},
                     ensure_ascii=False))
    return 0 if payload["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
