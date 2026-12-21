"""Fixed synthetic input -> actual output for all A05 public entry points."""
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

from smartmuscle.emg_quality import (  # noqa: E402
    AutoSegment,
    EmgChunk,
    RawRecording,
    RepWindow,
    StreamState,
    assess_auto_rep,
    assess_rep,
    extract_given_segment_features,
    fit_quality,
    screen_stream,
)


def main() -> int:
    t_ms = np.arange(120, dtype=float) * 2.0
    emg = 50.0 * np.sin(2.0 * np.pi * 10.0 * t_ms / 1000.0) + 5.0
    accel = np.zeros((21, 3), dtype=float)
    accel[:, 0] = np.arange(21, dtype=float) * 0.25
    flex = 100.0 + 2.0 * np.arange(11, dtype=float)
    raw = RawRecording(emg_uv=emg, accel_m_s2=accel, flex_adc=flex)
    rep = RepWindow(0.0, 200.0, rep_id="example-rep-1", boundary_source="given")
    features = extract_given_segment_features(raw, rep)

    rng = np.random.default_rng(20261219)
    rows = []
    labels = []
    for label in (0, 1):
        for _ in range(24):
            rows.append([
                float(rng.uniform(20, 50) + label * 10), float(rng.uniform(20, 50) + label * 10),
                float(rng.uniform(1.2, 3.5)), float(rng.uniform(0, 0.2) + label * 0.5),
                float(rng.uniform(0, 0.1) + label * 0.2), float(rng.uniform(0, 0.1) + label * 0.3),
                float(rng.uniform(0.05, 0.3) + label), float(rng.uniform(1000, 9000) + label * 5000),
                float(rng.uniform(5000, 50000) + label * 20000),
            ])
            labels.append(label)
    fold = {
        "fold_id": "minimal-example-fold", "features": rows, "labels": labels,
        "boundary_source": "given", "training_id": "A05-B3-MINIMAL-EXAMPLE",
    }
    model = fit_quality(fold, 9)
    assessment = assess_rep(raw, rep, model)
    auto_refusal = assess_auto_rep(
        raw, AutoSegment("a09-example-segment", 0.0, 200.0, rep_id="example-auto-rep"), model
    )

    rng_stream = np.random.default_rng(20261219)
    state = StreamState()
    rest_statuses = []
    rest_count = 14
    for seq in range(rest_count):
        result = screen_stream(EmgChunk(
            session_id="example-session", source_id="emg-1", site="biceps", side="right",
            sequence=seq, start_ms=seq * 100.0, samples_uv=10.0 * rng_stream.standard_normal(50),
            message_id=f"rest-{seq}", context="rest",
        ), state)
        rest_statuses.append(result.status)
    artifact_results = []
    for k in range(2):
        t0 = (rest_count + k) * 100.0
        tt = t0 + np.arange(50, dtype=float) * 2.0
        artifact_results.append(screen_stream(EmgChunk(
            session_id="example-session", source_id="emg-1", site="biceps", side="right",
            sequence=rest_count + k, start_ms=t0,
            samples_uv=200.0 * np.sin(2.0 * np.pi * 10.0 * tt / 1000.0),
            message_id=f"artifact-{k}", context="exercise",
        ), state))
    t1 = artifact_results[-1]
    checks = {
        "features_available": features.status == "available" and len(features.values) == 9,
        "model_ready": model.status == "ready",
        "assessment_probability_finite": assessment.probability is not None and math.isfinite(assessment.probability),
        "auto_entry_refuses_given_model": auto_refusal.status == "unavailable" and auto_refusal.reason == "model_boundary_source_mismatch",
        "rest_last_is_clean": rest_statuses[-1] == "clean",
        "t1_two_artifact_chunks_end_suspected": t1.status == "suspected",
        "t1_has_site_window": t1.contaminated_sites == ("biceps",) and t1.window is not None,
        "t1_restricts_only_emg_families": set(t1.restricted_metric_keys) == {"emg.local.*", "emg.cross_modal.*"},
        "result_json_roundtrip": json.loads(json.dumps(t1.to_dict(), allow_nan=False))["status"] == "suspected",
    }
    output = {
        "schema_version": "a05.minimal_example.v1",
        "expected": {k: True for k in checks},
        "actual_checks": checks,
        "actual": {
            "given_feature_status": features.status,
            "given_feature_values": list(features.values),
            "model_status": model.status,
            "assessment_status": assessment.status,
            "assessment_probability": assessment.probability,
            "assessment_affected_scope": assessment.affected_metrics.scope,
            "auto_entry_status": auto_refusal.status,
            "auto_entry_reason": auto_refusal.reason,
            "t1_rest_statuses": rest_statuses,
            "t1_last_status": t1.status,
            "t1_risk": t1.risk,
            "t1_window": None if t1.window is None else t1.window.to_dict(),
            "t1_contaminated_sites": list(t1.contaminated_sites),
            "t1_restricted_metric_keys": list(t1.restricted_metric_keys),
        },
    }
    assert all(checks.values()), checks
    out_path = HERE / "minimal_example_output.json"
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
