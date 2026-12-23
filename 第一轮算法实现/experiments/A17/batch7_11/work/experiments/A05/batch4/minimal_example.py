"""Minimum real-A09 automatic-segment call through the reserved A05 entry."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
E = HERE.parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from datasets import build_manifest  # noqa: E402
from smartmuscle.emg_quality import (  # noqa: E402
    AutoSegment,
    RawRecording,
    assess_auto_rep,
    load_quality_model,
)


def main() -> int:
    manifest = build_manifest()
    entry = next(e for e in manifest.sessions if e.subject == "SIM01" and e.exercise == "curl")
    segment_source = json.loads((E / "experiments/A10/a09_actual_prediction_segments.json").read_text(encoding="utf-8"))
    session_obj = next(s for s in segment_source["sessions"] if s["subject"] == "SIM01" and s["exercise"] == "curl")
    first = session_obj["a09_split_segments"][0]
    auto_id = f"a09auto:{entry.session_id}:0000"
    auto = AutoSegment(
        segment_id=auto_id, start_ms=float(first["start_ms"]), end_ms=float(first["end_ms"]),
        revision=1, status="confirmed", rep_id=auto_id,
    )
    emg = np.loadtxt(entry.emg_path, delimiter=",", skiprows=1, dtype=float)
    imu = np.loadtxt(entry.imu_path, delimiter=",", skiprows=1, dtype=float)
    flex = np.loadtxt(entry.flex_path, delimiter=",", skiprows=1, dtype=float)
    raw = RawRecording(emg_uv=emg[:, 1], accel_m_s2=imu[:, 1:4], flex_adc=flex[:, 1], session_id=entry.session_id)
    auto_model = load_quality_model(
        E / "models/A05/auto_segment/1.0.0/loso/fold-00/dim-09",
        model_filename="model.bin",
        card_filename="auto_model_card.json",
    )
    given_model = load_quality_model(E / "models/A05/given_segment/1.0.0/loso/fold-00/dim-09")
    result = assess_auto_rep(raw, auto, auto_model)
    refused = assess_auto_rep(raw, auto, given_model)
    # Cross-check the forecast against the saved out-of-fold prediction row.
    rows = (HERE / "auto_loso_predictions.csv").read_text(encoding="utf-8").splitlines()
    import csv
    matches = [r for r in csv.DictReader(rows) if r["feature_set"] == "9" and r["auto_id"] == auto_id]
    assert len(matches) == 1
    saved_p = float(matches[0]["probability"])
    checks = {
        "auto_model_ready": auto_model.ready,
        "auto_model_boundary_source_is_a09_auto": auto_model.boundary_source == "a09_auto",
        "auto_entry_returns_probability": result.probability is not None and math.isfinite(result.probability),
        "auto_entry_scope_is_rep": result.affected_metrics.scope in {"rep", "none"},
        "auto_probability_matches_saved_oof_row": result.probability is not None and math.isclose(result.probability, saved_p, rel_tol=0, abs_tol=1e-15),
        "given_model_refused_for_auto_segment": refused.status == "unavailable" and refused.reason == "model_boundary_source_mismatch",
        "result_json_roundtrip": json.loads(json.dumps(result.to_dict(), allow_nan=False))["boundary_source"] == "a09_auto",
    }
    assert all(checks.values()), checks
    out = {
        "schema_version": "a05.batch4_minimal_example.v1",
        "expected": {k: True for k in checks},
        "actual_checks": checks,
        "actual": {
            "auto_id": auto_id, "start_ms": auto.start_ms, "end_ms": auto.end_ms,
            "auto_entry_status": result.status, "auto_entry_probability": result.probability,
            "auto_entry_reason": result.reason, "auto_entry_boundary_source": result.boundary_source,
            "auto_entry_affected_scope": result.affected_metrics.scope,
            "auto_entry_restricted_metric_keys": list(result.restricted_metric_keys),
            "saved_oof_probability": saved_p,
            "given_model_refusal_status": refused.status, "given_model_refusal_reason": refused.reason,
        },
    }
    (HERE / "minimal_example_output.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
