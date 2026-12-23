#!/usr/bin/env python3
"""A00-B5-I1: verify real A13→A09→A10→A11 and real A07→A10 hand-offs.

No substitute module is called: actual production modules are imported.  The
keypoint frames are A13's deterministic synthetic fixture because no video
exists in E/R/D; no real-video or device accuracy is implied.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.classification import (  # noqa: E402
    classify_rep,
    load_classifier_model,
)
from smartmuscle.core import validate_record  # noqa: E402
from smartmuscle.emg_features import whole_session_features  # noqa: E402
from smartmuscle.phase import resolve_phases, turn_candidates  # noqa: E402
from smartmuscle.pipeline import build_pipeline  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402
from smartmuscle.vision import extract_trajectory, visual_candidates  # noqa: E402
from tests.unit.A09.a09_helpers import main_candidate  # noqa: E402
from tests.unit.A13.a13_helpers import curl_series  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "real_upstream_chain_audit.json"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _saved_a10_curl() -> dict[str, Any]:
    path = E / "experiments/A10/batch5/deployment_backup_loso_predictions.csv"
    for row in _csv(path):
        if row["predicted_class"] == "curl":
            return {
                "predicted_class": row["predicted_class"],
                "confidence": float(row["confidence"]),
                "subject": row["subject"],
                "row_id": row["row_id"],
                "saved_start_ms": float(row["start_ms"]),
                "saved_end_ms": float(row["end_ms"]),
                "source": str(path.relative_to(E)),
            }
    raise AssertionError("A10-B5 saved predictions contain no curl row")


def _chain() -> dict[str, Any]:
    frames = curl_series([(45.0, 165.0)], source_id="video-cam-1")
    trajectory = extract_trajectory(frames, "side", "right")
    found = visual_candidates(trajectory)
    frame_times = tuple(float(frame["t_ms"]) for frame in frames)
    a13_ok = (
        len(frames) == 37
        and len(trajectory.t_ms) == 37
        and tuple(trajectory.t_ms) == frame_times
        and found.status == "available"
        and len(found.candidates) == 1
        and found.candidates[0]["start_ms"] == 0.0
        and found.candidates[0]["end_ms"] == 1200.0
        and found.candidates[0]["countable"] is False
        and found.candidates[0]["status"] == "tentative"
        and found.turns[0]["time_ms"] == 600.0
        and found.turns[0]["confidence"] == 0.95
        and found.a11_elbow is not None
    )

    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="a00-b5-chain")
    main = main_candidate(
        "a00-b5-main", 0.0, 1200.0, side="right", source="arm-ring",
        available_at=1200.0,
    )
    first = ledger.ingest_candidates(main=[main])
    combined = ledger.ingest_visual_candidates(
        list(found.candidates), list(found.evidence)
    )
    event = combined.events[0]
    event_record = event.to_record()
    replay = ledger.ingest_visual_candidates(
        list(found.candidates), list(found.evidence)
    )
    a09_ok = (
        len(combined.events) == 1
        and combined.counts.completed_roundtrip == 1
        and combined.counts.event_units == 1
        and combined.counts.pending == 0
        and event.countable is True
        and event.start_ms == 0.0
        and event.end_ms == 1200.0
        and set(event.source_ids) == {"arm-ring", "video-cam-1"}
        and replay.changed is False
        and replay.counts.event_units == 1
        and validate_record(event_record).valid
    )

    a10_curl = _saved_a10_curl()
    signals = {
        "imu": np.zeros((120, 9), dtype=float),
        "flex": np.linspace(50.0, 100.0, 121),
    }
    candidates = turn_candidates(event, signals, strategy="extended")
    resolution = resolve_phases(
        event, candidates, a10_curl["predicted_class"], trajectory
    )
    phase_records = resolution.to_a01_records(event)
    a11_ok = (
        candidates.status == "axis_degenerate"
        and candidates.preferred is None
        and resolution.status == "pending"
        and resolution.turn_candidate == "vision_elbow_minimum"
        and abs(float(resolution.turn_time_ms) - 600.0) <= 1e-9
        and resolution.method == "a13_elbow_angle_minimum"
        and resolution.four_stage_complete is False
        and [(phase.phase_type, phase.start_ms, phase.end_ms) for phase in resolution.phases]
        == [("concentric", 0.0, 600.0), ("eccentric", 600.0, 1200.0)]
        and set(resolution.source_ids) == {"arm-ring", "video-cam-1"}
        and abs(float(resolution.quality) - 0.95) < 1e-12
        and resolution.diagnostics.get("vision_used") is True
        and all(validate_record(record).valid for record in phase_records)
    )
    return {
        "ok": bool(a13_ok and a09_ok and a11_ok),
        "a13": {
            "ok": bool(a13_ok),
            "frames": len(frames),
            "native_time_equal_to_frames": tuple(trajectory.t_ms) == frame_times,
            "t_ms_first_last": [trajectory.t_ms[0], trajectory.t_ms[-1]],
            "candidate_count": len(found.candidates),
            "candidate_interval_ms": [
                found.candidates[0]["start_ms"],
                found.candidates[0]["end_ms"],
            ],
            "candidate_status": found.candidates[0]["status"],
            "candidate_countable": found.candidates[0]["countable"],
            "turn_ms": found.turns[0]["time_ms"],
            "turn_confidence": found.turns[0]["confidence"],
            "a11_elbow_has_break_metadata": "break_before" in found.a11_elbow,
        },
        "a09": {
            "ok": bool(a09_ok),
            "counts": combined.counts.to_dict(),
            "event_id": event.id,
            "event_interval_ms": [event.start_ms, event.end_ms],
            "event_source_ids": list(event.source_ids),
            "event_candidate_ids": list(event.candidate_ids),
            "replay_changed": replay.changed,
            "first_ingest_after_main": first.counts.event_units,
        },
        "a10": {
            "predicted_class": a10_curl["predicted_class"],
            "confidence": a10_curl["confidence"],
            "subject": a10_curl["subject"],
            "row_id": a10_curl["row_id"],
            "saved_boundary_ms": [a10_curl["saved_start_ms"], a10_curl["saved_end_ms"]],
            "source": a10_curl["source"],
            "note": "saved A10-B5 LOSO prediction; only predicted_class was passed to A11",
        },
        "a11": {
            "ok": bool(a11_ok),
            "candidate_status": candidates.status,
            "preferred": candidates.preferred,
            "resolution_status": resolution.status,
            "turn_candidate": resolution.turn_candidate,
            "turn_time_ms": resolution.turn_time_ms,
            "method": resolution.method,
            "four_stage_complete": resolution.four_stage_complete,
            "phase_intervals": [
                [phase.phase_type, phase.start_ms, phase.end_ms]
                for phase in resolution.phases
            ],
            "source_ids": list(resolution.source_ids),
            "quality": resolution.quality,
            "vision_used": resolution.diagnostics.get("vision_used"),
            "vision": resolution.diagnostics.get("vision"),
            "reasons": list(resolution.reasons),
            "a01_phase_records_valid": [
                validate_record(record).valid for record in phase_records
            ],
        },
    }


def _a07_to_a10() -> dict[str, Any]:
    sample_path = E / "experiments/A07/samples/a10_whole_session_feature_sample.v1.json"
    sample = _json(sample_path)
    provider = whole_session_features(
        sample["input"]["rep"], sample["input"]["signals"]
    )
    expected = sample["provider_output"]
    provider_equal = provider == expected
    model = load_classifier_model(
        E
        / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json"
    )
    availability = {
        "imu_available": False,
        "emg_available": True,
        "flex_available": True,
        "flex_calibrated": True,
        "emg_artifact": False,
    }
    # Deliberately do NOT pass a07_feature_provider: B5 must select the real
    # A07 default provider lazily.
    result = classify_rep(
        sample["input"]["rep"],
        sample["input"]["signals"],
        availability,
        {"EMG_FLEX_WS": model},
    )
    ok = (
        provider_equal
        and result.status == "available"
        and result.predicted_class == "lateral_raise"
        and result.path == "emg_flex_whole_session"
        and abs(float(result.confidence) - 0.5746001341702144) < 1e-12
        and result.feature_version == "2.0.0+welch-v04"
        and result.model_version == "2.0.0"
        and result.review_applied is False
    )
    default_provider = result.diagnostics.get("a07_provider")
    ok = ok and default_provider == "smartmuscle.emg_features.whole_session_features"
    return {
        "ok": bool(ok),
        "sample": str(sample_path.relative_to(E)),
        "provider_equals_official_sample": provider_equal,
        "provider_feature_version": provider["feature_version"],
        "provider_scope": provider["feature_scope"],
        "provider_mdf_profile": provider["mdf_profile"],
        "values": provider["values"],
        "classify_without_explicit_provider": {
            "status": result.status,
            "predicted_class": result.predicted_class,
            "confidence": result.confidence,
            "path": result.path,
            "feature_version": result.feature_version,
            "model_version": result.model_version,
            "review_applied": result.review_applied,
        },
        "default_provider_diagnostic": default_provider,
        "default_provider_selected": default_provider
        == "smartmuscle.emg_features.whole_session_features",
    }


def _a06_review_bridge() -> dict[str, Any]:
    payload = _json(E / "experiments/A10/batch5/minimal_example_output.json")
    ex = payload["a06_review_example"]
    review = ex["review"]
    metrics = _json(E / "experiments/A10/batch5/a06_review_integration_metrics.json")
    a = metrics["a10_candidate_replay"]
    ok = (
        ex["final_predicted_class"] == ex["primary_predicted_class"]
        and ex["review_applied"] is False
        and "a06_review_conflict" in ex["conflict_flags"]
        and review["applied"] is False
        and review["override_enabled"] is False
        and review["class_conflict"] is True
        and review["pose_class"] == "shoulder_press"
        and review["initial_class"] == "bench"
        and metrics["n_reviewable"] == 1239
        and metrics["base_a10_correct"] == 1184
        and metrics["base_a10_errors"] == 55
        and metrics["a06_folds_with_training_positive_gain"] == 0
        and a["n_a06_review_conflict_flags"] == 428
        and a["n_a10_override_applied"] == 0
        and a["net_gain"] == 0
    )
    return {
        "ok": bool(ok),
        "source": "experiments/A10/batch5/minimal_example_output.json + a06_review_integration_metrics.json",
        "review_status": review["status"],
        "review_reason": review["reason"],
        "review_applied": ex["review_applied"],
        "primary_predicted_class": ex["primary_predicted_class"],
        "final_predicted_class": ex["final_predicted_class"],
        "conflict_flags": ex["conflict_flags"],
        "n_reviewable": metrics["n_reviewable"],
        "base_a10_correct": metrics["base_a10_correct"],
        "base_a10_errors": metrics["base_a10_errors"],
        "folds_positive_gain": metrics["a06_folds_with_training_positive_gain"],
        "n_candidate_conflict_flags": a["n_a06_review_conflict_flags"],
        "n_override_applied": a["n_a10_override_applied"],
        "net_gain": a["net_gain"],
    }


def _a09_notice_fixed() -> dict[str, Any]:
    ledger = RepetitionLedger(session_id="s", set_id="a00-b5-notice", branch="deployment")
    initial = ledger.ingest_candidates(main=[main_candidate("m", 0.0, 1000.0)])
    revised = ledger.ingest_candidates(
        main=[main_candidate("m", 0.0, 1000.0, revision=2, end_ms=1100.0)]
    )
    notice = revised.new_notices[0]
    converted = notice.to_a00_notice()
    pipeline = build_pipeline()
    first = pipeline.apply_revision(initial.new_notices[0].to_a00_notice())
    second = pipeline.apply_revision(converted)
    ok = (
        "affected_ids" in converted
        and converted.get("affected_ids") == ["rep-m"]
        and converted.get("set_revision") == notice.set_revision
        and any(k in converted for k in ("revision", "set_revision"))
        and first.status == "applied"
        and second.status == "applied"
        and [r.rep_id for r in pipeline.repetition_view("a00-b5-notice")] == ["rep-m"]
    )
    return {
        "ok": bool(ok),
        "keys": sorted(converted),
        "affected_ids": converted.get("affected_ids"),
        "applied_statuses": [first.status, second.status],
        "fix": "A09-B5-R1 now carries affected_ids/set_revision; A00 adapter accepts both aliases",
    }


def main() -> int:
    chain = _chain()
    a07a10 = _a07_to_a10()
    a06review = _a06_review_bridge()
    a09notice = _a09_notice_fixed()
    payload = {
        "audit": "A00-B5-I1 real-upstream chain audit",
        "all_ok": bool(
            chain["ok"] and a07a10["ok"] and a06review["ok"] and a09notice["ok"]
        ),
        "evidence_class": "real_modules_with_deterministic_synthetic_keypoints",
        "not_claims": {
            "real_video": False,
            "real_device": False,
            "online_causal": False,
            "independent_measurement": False,
        },
        "a13_a09_a10_a11_chain": chain,
        "a07_a10_default_provider": a07a10,
        "a06_review_bridge": a06review,
        "a09_to_a00_notice_fixed": a09notice,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"all_ok": payload["all_ok"],
                      "chain": chain["ok"], "a07_a10": a07a10["ok"],
                      "a06_review": a06review["ok"], "a09_notice": a09notice["ok"]},
                     ensure_ascii=False))
    return 0 if payload["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
