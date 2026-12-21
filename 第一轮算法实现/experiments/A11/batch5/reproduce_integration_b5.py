"""Batch-5 A11 integration evidence on real batch-5 upstream outputs.

A13 receives deterministic synthetic keypoint frames (no true video exists),
its real extractor/candidate output feeds the real A09-B5 ledger, and an
actual saved A10-B5 predicted_class drives the A11 curl-only vision gate.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent
E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
if str(E / "tests/unit/A11") not in sys.path:
    sys.path.insert(0, str(E / "tests/unit/A11"))

import a11_batch5_helpers as helpers  # noqa: E402

from smartmuscle.classification import MODULE_VERSION as A10_VERSION  # noqa: E402
from smartmuscle.core import validate_record  # noqa: E402
from smartmuscle.phase import (  # noqa: E402
    DEFAULT_CONFIG,
    MODULE_VERSION as A11_VERSION,
    coerce_elbow_trajectory,
    evaluate_elbow_minimum,
    resolve_phases,
    turn_candidates,
)
from smartmuscle.repetitions import (  # noqa: E402
    MODULE_VERSION as A09_VERSION,
    RepetitionLedger,
)
from smartmuscle.vision import (  # noqa: E402
    MODULE_VERSION as A13_VERSION,
    extract_trajectory,
)

CHECKS: list[dict] = []


def check(name: str, condition: bool, observed=None) -> None:
    CHECKS.append({"name": name, "pass": bool(condition), "observed": observed})
    if not condition:
        raise AssertionError(f"batch-5 check failed: {name}: {observed!r}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _summary(resolution) -> dict:
    return {
        "status": resolution.status,
        "reasons": list(resolution.reasons),
        "turn_time_ms": resolution.turn_time_ms,
        "turn_candidate": resolution.turn_candidate,
        "method": resolution.method,
        "quality": resolution.quality,
        "source_ids": list(resolution.source_ids),
        "four_stage_complete": resolution.four_stage_complete,
        "phases": [phase.to_dict() for phase in resolution.phases],
        "boundaries": [boundary.to_dict() for boundary in resolution.boundaries],
        "vision": resolution.diagnostics.get("vision"),
        "vision_used": resolution.diagnostics.get("vision_used"),
    }


def main() -> int:
    _, trajectory, found = helpers.a13_curl()
    check("A13_B5 trajectory/candidates available", found.status == "available" and len(found.candidates) == 1)
    check("A13 turns give elbow minimum at 600 ms", found.turns[0]["time_ms"] == 600.0, found.turns[0])
    check("A13 turn confidence 0.95", abs(found.turns[0]["confidence"] - 0.95) < 1e-12)
    check("A13 full Trajectory carries break metadata", trajectory.break_before is not None and len(trajectory.break_before) == trajectory.n_frames)
    check("A13 a11_elbow mapping has angle fields", found.a11_elbow is not None and len(found.a11_elbow["t_ms"]) == trajectory.n_frames)
    coerced = coerce_elbow_trajectory(trajectory)
    check("A11 coerces full A13 Trajectory", coerced.trajectory_id == trajectory.trajectory_id and coerced.session_id == trajectory.session_id)
    check("A11 records A13 version", coerced.version == A13_VERSION == "A13-B5-R1")

    _, _, event = helpers.a09_main_event()
    check("A09-B5 returns a real RepetitionEvent", A09_VERSION == "A09-B5-R1" and event.id and event.start_ms == 0.0)
    check("A09 event interval/side/session align with A13", (event.end_ms, event.side, event.session_id) == (1200.0, "right", "sess-a13-synth"))

    a10_curl = helpers.actual_a10_curl_output()
    check("A10-B5 module current", A10_VERSION == "A10-B5-R1")
    check("A10-B5 saved output has curl class", a10_curl["predicted_class"] == "curl", a10_curl)
    zero_signals = helpers.zero_axis_signals()
    zero_candidates = turn_candidates(event, zero_signals, strategy="extended")
    check("zero motion axis is explicitly gated", zero_candidates.status == "axis_degenerate" and zero_candidates.preferred is None)

    zero_resolution = resolve_phases(event, zero_candidates, a10_curl["predicted_class"], trajectory)
    check("zero axis + real A13 has vision turn 600 ms", zero_resolution.turn_time_ms == 600.0 and zero_resolution.turn_candidate == "vision_elbow_minimum", _summary(zero_resolution))
    check("vision replacement is pending, not confirmed four-stage", zero_resolution.status == "pending" and zero_resolution.four_stage_complete is False)
    check(
        "A09+vision sources union and quality recorded",
        zero_resolution.source_ids == ("arm-ring", "video-cam-1")
        and abs((zero_resolution.quality or 0.0) - 0.95) < 1e-12
        and zero_resolution.diagnostics["vision"]["coverage"] == 1.0
        and zero_resolution.diagnostics["vision"]["median_confidence"] == 0.95,
        {k: zero_resolution.diagnostics["vision"].get(k) for k in ("coverage", "median_confidence", "source_ids")},
    )
    check(
        "coarse vision replacement is two half-open phases",
        [(p.phase_type, p.start_ms, p.end_ms) for p in zero_resolution.phases]
        == [("concentric", 0.0, 600.0), ("eccentric", 600.0, 1200.0)],
    )
    check(
        "vision phase records validate against A01 with both sources",
        all(
            validate_record(record).valid
            and record["source_ids"] == ["arm-ring", "video-cam-1"]
            for record in zero_resolution.to_a01_records(event)
        ),
    )
    check(
        "axis_degenerate replacement reason recorded",
        "vision_replacement_for_axis_degenerate" in zero_resolution.reasons,
        list(zero_resolution.reasons),
    )

    # Two actual A13 cycles -> two A09 events; each gets its own elbow minimum.
    _, trajectory2, found2 = helpers.a13_curl([(45.0, 165.0), (45.0, 165.0)])
    ledger2 = RepetitionLedger(session_id="sess-a13-synth", set_id="a11-b5-two-cycles")
    two_events = ledger2.ingest_visual_candidates(list(found2.candidates), list(found2.evidence))
    turn_times = []
    for e in two_events.events:
        c = turn_candidates(e, helpers.zero_axis_signals(2400), strategy="extended")
        r = resolve_phases(
            e, c, helpers.actual_a10_curl_output()["predicted_class"], trajectory2
        )
        turn_times.append(r.turn_time_ms)
    check("two A13 cycles map to events and 600/1800 ms elbow minima", turn_times == [600.0, 1800.0], turn_times)
    check("A13 two-cycle A09 event count is two", two_events.counts.completed_roundtrip == 2 and len(two_events.events) == 2)

    # Full occlusion: real A13 evidence unavailable; zero axis cannot substitute.
    _, occluded_trajectory, occluded_found = helpers.a13_curl(occluded_cycles=(0,))
    check("A13 occlusion emits no visual candidate", occluded_found.status == "unavailable" and occluded_found.reason == "visual_occluded" and not occluded_found.candidates)
    occ_zero = resolve_phases(event, zero_candidates, "curl", occluded_trajectory)
    check(
        "zero axis + occluded vision has zero phases",
        occ_zero.status == "axis_degenerate" and occ_zero.phases == () and "vision_no_usable_elbow_minimum" in occ_zero.reasons,
        _summary(occ_zero),
    )
    check("occlusion quality zero/visible zero recorded", occ_zero.diagnostics["vision"]["coverage"] == 0.0 and occ_zero.diagnostics["vision"]["visible_count"] == 0)
    occ_found = resolve_phases(event, zero_candidates, "curl", occluded_found)
    check("VisualCandidateSet unavailable verdict is honored", occ_found.status == "axis_degenerate" and occ_found.phases == () and "visual_occluded" in occ_found.reasons, _summary(occ_found))

    # Valid IMU fallback without vision, and with occluded vision.
    fallback = turn_candidates(event, helpers.fallback_signals(), strategy="extended")
    check("independent IMU fallback candidate exists", fallback.status == "available" and fallback.preferred == "adaptive_axis_plus_flex")
    no_vision = resolve_phases(event, fallback, "curl", None)
    check(
        "missing vision falls back pending with vision_unavailable",
        no_vision.status == "pending" and no_vision.diagnostics["vision_used"] is False and "vision_unavailable" in no_vision.reasons and no_vision.four_stage_complete is False,
        _summary(no_vision),
    )
    occ_fallback = resolve_phases(event, fallback, "curl", occluded_trajectory)
    check(
        "occluded vision fallback does not use vision and preserves IMU turn",
        occ_fallback.status == "pending" and occ_fallback.diagnostics["vision_used"] is False and occ_fallback.turn_time_ms == no_vision.turn_time_ms and "vision_no_usable_elbow_minimum" in occ_fallback.reasons,
        _summary(occ_fallback),
    )
    check("fallback source has no video", no_vision.source_ids == occ_fallback.source_ids == ("arm-ring",))

    # A13 break_before: a position change exactly at the elbow minimum cuts the
    # run.  The full Trajectory is refused; angle-only mapping warns via metadata.
    broken_frames = copy.deepcopy(helpers.a13_curl()[0])
    for frame in broken_frames:
        if frame["t_ms"] >= 600.0:
            frame["binding_id"] = "bind-cam-2"
    broken_traj = extract_trajectory(broken_frames, "side", "right")
    check("A13 position change creates break_before", "position_change" in broken_traj.break_before, broken_traj.break_before.count("position_change"))
    rep = {
        "id": "rep-break", "session_id": "sess-a13-synth", "side": "right",
        "start_ms": 0, "end_ms": 1200, "source_ids": ["video-cam-1"],
    }
    broken_eval = evaluate_elbow_minimum(broken_traj, rep, predicted_class="curl", cfg=DEFAULT_CONFIG)
    check(
        "A11 refuses elbow minimum across position_change break",
        broken_eval.status == "unavailable" and broken_eval.reason == "vision_no_usable_elbow_minimum" and broken_eval.break_count >= 1,
        {"break_count": broken_eval.break_count, "break_metadata_present": broken_eval.break_metadata_present},
    )
    angle_only = evaluate_elbow_minimum(
        broken_traj.to_a11_elbow_trajectory(), rep, predicted_class="curl", cfg=DEFAULT_CONFIG
    )
    check("angle-only mapping exposes missing break metadata warning", angle_only.break_metadata_present is False)
    augmented = dict(broken_traj.to_a11_elbow_trajectory())
    augmented["break_before"] = list(broken_traj.break_before)
    check(
        "augmented mapping with break_before restores refusal",
        evaluate_elbow_minimum(augmented, rep, predicted_class="curl", cfg=DEFAULT_CONFIG).status == "unavailable",
    )

    gap_frames = [frame for frame in helpers.a13_curl()[0] if not (600.0 < frame["t_ms"] < 1000.0)]
    gap_traj = extract_trajectory(gap_frames, "side", "right")
    gap_eval = evaluate_elbow_minimum(gap_traj, rep, predicted_class="curl", cfg=DEFAULT_CONFIG)
    check("A13 long_gap / >250 ms cut prevents bridging", "long_gap" in gap_traj.break_before and gap_eval.status == "unavailable")

    # Actual A10-B5 non-curl output must not read A13 vision or alter old phases.
    a10_noncurl = helpers.actual_a10_noncurl_payload()
    check("A10-B5 real non-curl payload is lateral_raise", a10_noncurl["predicted_class"] == "lateral_raise")
    check("A10-B5 for_a11 carries primary/review fields", a10_noncurl["primary_predicted_class"] == a10_noncurl["predicted_class"] and a10_noncurl["review_applied"] is False)
    from a11_helpers import asymmetric_signals, base_rep

    old_rep = base_rep(end_ms=6000)
    old_candidates = turn_candidates(old_rep, asymmetric_signals())
    plain = resolve_phases(old_rep, old_candidates)
    noncurl = resolve_phases(old_rep, old_candidates, a10_noncurl["predicted_class"], None)
    noncurl_with_vision = resolve_phases(old_rep, old_candidates, a10_noncurl["predicted_class"], trajectory)
    check("real A10 non-curl payload preserves single-turn baseline", plain.turn_time_ms == noncurl.turn_time_ms == noncurl_with_vision.turn_time_ms == 1200.0)
    check(
        "real A10 non-curl never reads A13 vision",
        noncurl_with_vision.diagnostics["vision_used"] is False
        and "vision_ignored_predicted_class_not_curl" in noncurl_with_vision.reasons
        and noncurl_with_vision.source_ids == ("sensor-1",),
        noncurl_with_vision.reasons,
    )
    check(
        "non-curl old phase intervals unchanged",
        [(p.phase_type, p.start_ms, p.end_ms) for p in plain.phases]
        == [(p.phase_type, p.start_ms, p.end_ms) for p in noncurl_with_vision.phases],
    )

    passed = sum(1 for c in CHECKS if c["pass"])
    payload = {
        "schema_version": "a11.batch5.integration_checks.v1",
        "batch": 5,
        "module_version": A11_VERSION,
        "contract_version": "1.0.0",
        "upstream_versions": {"A09": A09_VERSION, "A10": A10_VERSION, "A13": A13_VERSION},
        "evidence_level": (
            "real_A13_B5_code_on_deterministic_synthetic_keypoints_plus_real_A09_B5_ledger_"
            "plus_actual_saved_A10_B5_predicted_class_through_real_A11_B5"
        ),
        "is_real_video": False,
        "is_real_keypoint_data": False,
        "is_independent_measurement": False,
        "is_online_causal": False,
        "note": (
            "No real video/keypoint data exists; A13 frames are deterministic synthetic curl geometry. "
            "A10 class comes from its actual saved B5 LOSO prediction row (curl) or actual fixed non-curl payload. "
            "A11 receives only the A10 predicted_class string, never truth/probabilities/file path."
        ),
        "inputs": {
            "a10_curl_row": a10_curl,
            "a10_noncurl_payload": {
                key: a10_noncurl.get(key)
                for key in ("predicted_class", "status", "path", "feature_version", "model_version",
                            "primary_predicted_class", "review_applied")
            },
            "a10_noncurl_source": "experiments/A10/batch5/minimal_example_output.json",
            "a13_fixture": "tests/unit/A13/a13_helpers.py:curl_series deterministic synthetic keypoint geometry",
            "a10_saved_predictions_sha256": _sha256(E / "experiments/A10/batch5/deployment_backup_loso_predictions.csv"),
            "a10_minimal_output_sha256": _sha256(E / "experiments/A10/batch5/minimal_example_output.json"),
            "a13_module_version": A13_VERSION,
            "a09_module_version": A09_VERSION,
            "a10_module_version": A10_VERSION,
        },
        "checks_total": len(CHECKS),
        "checks_passed": passed,
        "checks": CHECKS,
        "commands": [
            "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/batch5/reproduce_integration_b5.py",
            "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A11/ -q",
        ],
    }
    (OUT / "batch5_integration_checks.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    minimal_payload = {
        "schema_version": "a11.batch5.minimal_example_output.v1",
        "module_version": A11_VERSION,
        "evidence_level": "deterministic_synthetic_A13_keypoints_plus_real_upstream_modules_and_A10_saved_class",
        "note": "No real video; interface evidence only, not independent performance.",
        "input": {
            "a09_event": {"id": event.id, "start_ms": event.start_ms, "end_ms": event.end_ms, "side": event.side, "session_id": event.session_id, "source_ids": list(event.source_ids)},
            "a10_curl_prediction": {"predicted_class": a10_curl["predicted_class"], "confidence": a10_curl["confidence"], "saved_row_id": a10_curl["row_id"]},
            "a13": {"trajectory_id": trajectory.trajectory_id, "version": trajectory.version, "turn_hint_ms": found.turns[0]["time_ms"], "turn_confidence": found.turns[0]["confidence"]},
            "a11_zero_axis": {"candidate_status": zero_candidates.status, "candidate_preferred": zero_candidates.preferred},
        },
        "resolution": _summary(zero_resolution),
        "a01_phase_records": zero_resolution.to_a01_records(event),
        "checks_passed": passed == len(CHECKS),
    }
    (OUT / "minimal_example_output.json").write_text(
        json.dumps(minimal_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"batch5 integration checks: {passed}/{len(CHECKS)} passed")
    if passed != len(CHECKS):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
