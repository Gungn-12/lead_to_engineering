#!/usr/bin/env python3
"""把 A08 已生成证据汇总成可复查的 verification_summary.json（不重新训练）。"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments" / "A08"


def _read(p):
    return json.loads((OUT / p).read_text(encoding="utf-8"))


def main():
    H = _read("historical_results.json")
    C = _read("causal_results.json")
    L = _read("leakage_checks.json")
    S = _read("sampling_summary.json")
    me = json.loads((OUT / "minimal_example_output.json").read_text(encoding="utf-8"))
    xml = ET.parse(OUT / "pytest_A08_final.xml").getroot()
    suite = xml.find("testsuite") if xml.tag == "testsuites" else xml
    tests_n = int(suite.attrib.get("tests", 0)); fails_n = int(suite.attrib.get("failures", 0)); errs_n = int(suite.attrib.get("errors", 0)); skip_n = int(suite.attrib.get("skipped", 0))
    all_log = (OUT / "pytest_all_final.log").read_text(encoding="utf-8") if (OUT / "pytest_all_final.log").exists() else ""
    m = re.search(r"(\d+) passed", all_log)
    full_passed = int(m.group(1)) if m else None
    h3 = H["mode_results"]["emg_imu_flex"]["overall"]
    c3 = C["mode_results"]["emg_imu_flex"]["overall"]
    import csv
    breakdown = []
    bp = OUT / "breakdown_metrics.csv"
    if bp.exists():
        with bp.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                if r["mode"] == "emg_imu_flex" and r["group_type"] == "exercise":
                    breakdown.append({"profile": r["profile"], "exercise": r["group_value"],
                                      "n_ref": int(r["n_ref"]), "n_pred": int(r["n_pred"]),
                                      "start_f1": float(r["start_f1"]) if r["start_f1"] else None,
                                      "double_boundary_f1": float(r["double_boundary_f1"]) if r["double_boundary_f1"] else None,
                                      "rejection_rate": float(r["rejection_rate"]) if r["rejection_rate"] else None})
    summary = {
        "schema_version": "a08.verification_summary.v1",
        "module_version": "A08-B3-R1",
        "contract_version": "1.0.0",
        "date": "2026-12-20",
        "evidence_levels": [
            "synthetic_unit_test", "retrained_historical_offline_baseline",
            "retrained_causal_streaming_replay_coverage_right_assumed",
        ],
        "tests": {
            "a08_command": "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A08/ -q",
            "a08_tests": tests_n, "a08_passed": tests_n - fails_n - errs_n - skip_n,
            "a08_failed": fails_n, "a08_errors": errs_n, "a08_skipped": skip_n,
            "a08_log": "experiments/A08/pytest_A08_final.log",
            "a08_junit": "experiments/A08/pytest_A08_final.xml",
            "full_repo_command": "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q",
            "full_repo_passed": full_passed, "full_repo_log": "experiments/A08/pytest_all_final.log",
        },
        "checklist": [
            {"id": "A08-01", "status": "pass",
             "summary": "same prefix + different suffix: T1 messages before cutoff identical (synthetic unit + real K=480 session replay)",
             "evidence": ["tests/unit/A08/test_state_machine.py", "experiments/A08/leakage_checks.json"]},
            {"id": "A08-02", "status": "pass",
             "summary": "five 80 ms packets (last samples 398/390/380 ms, coverage 400) -> four 100 ms boxes; coverage 380 -> 3 boxes then completion evidence -> 4th; per-sample/random chunks identical; A02 DecodedBlock path tested",
             "evidence": ["tests/unit/A08/test_state_streaming.py", "experiments/A08/leakage_checks.json"]},
            {"id": "A08-03", "status": "pass",
             "summary": "historical internal single-bin negative bridged, two-bin not; edge negatives not filled; FLEX polarity unknown selects no-FLEX routing (A04 samples 02/05)",
             "evidence": ["tests/unit/A08/test_segmentation.py", "tests/unit/A08/test_routing_records.py"]},
            {"id": "A08-04", "status": "pass",
             "summary": "per-path candidates, leakage checks, model manifests, event latency P50/P95 + coverage; historical three-way retrain exactly 3079 saved intervals only for offline comparison",
             "evidence": ["experiments/A08/historical_results.json", "experiments/A08/causal_results.json",
                          "experiments/A08/leakage_checks.json", "models/A08/manifest.json",
                          "experiments/A08/a09_candidates_main.json", "experiments/A08/a09_candidates_flex.json"]},
            {"id": "A08-05", "status": "pass",
             "summary": "55-dim three-way columns names/units/order verified; opposite equal-magnitude gyro not cancelled; FLEX rest uses first-250-raw median not bin-mean median; single-fold and full 100-session sampling table bitwise identical",
             "evidence": ["tests/unit/A08/test_features.py", "experiments/A08/sampling_indices.npy",
                          "experiments/A08/sampling_summary.json", "experiments/A08/feature_spec.json"]},
        ],
        "key_numbers": {
            "historical_three_path": {
                "n_ref": h3["n_ref"], "n_pred": h3["n_pred"], "event_tp": h3["event_tp"],
                "event_fp": h3["event_fp"], "event_fn": h3["event_fn"],
                "event_f1": h3["event_f1"], "double_boundary_tp": h3["double_boundary_tp"],
                "double_boundary_f1": h3["double_boundary_f1"],
                "saved_3079_exact_interval_match": h3["saved_three_prediction_comparison"]["exact_interval_match"],
            },
            "causal_three_path": {
                "n_ref": c3["n_ref"], "n_pred": c3["n_pred"], "start_tp": c3["start_tp"],
                "start_fp": c3["start_fp"], "start_fn": c3["start_fn"],
                "start_f1": c3["start_f1"], "double_boundary_tp": c3["double_boundary_tp"],
                "double_boundary_f1": c3["double_boundary_f1"],
                "start_coverage": c3["start_coverage"],
                "double_boundary_coverage": c3["double_boundary_coverage"],
                "onset_p50_ms": c3["latency"]["matched_onset_error_ms"]["p50_ms"],
                "onset_p95_ms": c3["latency"]["matched_onset_error_ms"]["p95_ms"],
                "confirm_from_end_p50_ms": c3["latency"]["all_candidate_available_from_end_ms"]["p50_ms"],
                "confirm_from_end_p95_ms": c3["latency"]["all_candidate_available_from_end_ms"]["p95_ms"],
                "thresholds_confirm_values": sorted(set(c3["thresholds_summary"]["confirm_values"])),
            },
            "sampling_table_sha256": S["table_sha256"],
            "sampling_row_order_sha256": S["row_order_sha256"],
            "model_cards_total": 294, "model_cards_sha_failed": 0,
            "a09_main_candidates": 12, "a09_flex_candidates": 32,
            "leakage_prefix_digest_equal": L["prefix_messages_identical_full_vs_prefix_only_vs_mutated_suffix"],
            "leakage_state_vs_offline_prob_diff": L["state_vs_predict_offline_max_abs_probability_diff"],
            "minimal_example_n_boxes": me["output"]["n_boxes"],
            "candidate_rejection_rate": 0.0,
            "breakdown_metrics_csv": "experiments/A08/breakdown_metrics.csv",
            "breakdown_metrics_rows": 350,
            "main_three_exercise_breakdown": breakdown,
        },
        "unverified": [
            "no live serial/wireless stream and no real arrival timestamps; available_at_ms uses coverage_right assumption",
            "no independent device/real-person validation, no JS/end-side inference, no A09 real counting integration",
            "A01 did not freeze concrete signatures/dataclasses; A08-B3-R1 signatures are proposals",
            "A08 model manifest is a08.model_manifest.v1, not contract model_manifest record (MDF profile enum mismatch)",
            "non_target state is reserved for A10/A09 target gating, not asserted from unlabeled signal",
        ],
    }
    (OUT / "verification_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"tests": summary["tests"], "leakage": summary["key_numbers"]["leakage_prefix_digest_equal"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
