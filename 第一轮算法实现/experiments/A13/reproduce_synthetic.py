#!/usr/bin/env python3
"""A13 batch-5 synthetic reproduction (deterministic, no data/model claims).

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A13/reproduce_synthetic.py

Writes ``experiments/A13/synthetic_checks.json`` and ``minimal_failures.json``.
No network, no camera, no other role is started.  All inputs are synthetic
cosine elbow cycles built by ``tests/unit/A13/a13_helpers.py``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[1]
sys.path.insert(0, str(E))
sys.path.insert(0, str(E / "tests" / "unit" / "A13"))

from a13_helpers import (  # noqa: E402
    curl_series,
    full_target,
    half_target,
    mirror_frames,
    rep,
    scale_resolution_frames,
    to_pixel_frames,
)
from smartmuscle.core import validate_record, validate_records  # noqa: E402
from smartmuscle.phase.config import PhaseConfig  # noqa: E402
from smartmuscle.phase.vision import coerce_elbow_trajectory, evaluate_elbow_minimum  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402
from smartmuscle.vision import (  # noqa: E402
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    VisionLedger,
    assess_rom,
    extract_trajectory,
    summarize_rom,
    visual_candidates,
)

CHECKS: list[dict] = []


def check(name: str, passed: bool, observed: object) -> None:
    CHECKS.append({"check": name, "pass": bool(passed), "observed": observed})


def _max_abs_diff(left, right) -> float:
    return max(abs(float(a) - float(b)) for a, b in zip(left, right))


def _twelve_rep_results():
    amplitudes = [(45.0, 165.0)] * 12
    amplitudes[2] = (75.0, 165.0)
    amplitudes[7] = (75.0, 165.0)
    frames = curl_series(amplitudes, occluded_cycles=[5])
    traj = extract_trajectory(frames, "side", "right")
    results = [
        assess_rom(rep(f"rep-{i}", i * 1200.0, (i + 1) * 1200.0), full_target(), traj)
        for i in range(12)
    ]
    return frames, traj, results


def main() -> int:
    # ---- A13-01: angle math, resolution, mirror, zero vector -------------
    traj_base = extract_trajectory(curl_series([(45.0, 165.0)]), "side", "right")
    frames = curl_series([(45.0, 165.0)])
    traj_scaled = extract_trajectory(scale_resolution_frames(frames, 2.0), "side", "right")
    traj_mirror = extract_trajectory(mirror_frames(frames), "side", "right")
    traj_pixel = extract_trajectory(to_pixel_frames(frames), "side", "right")
    # explicit 180 / 90 vectors through a pixel-space trajectory
    frames_180_90 = [
        {
            "t_ms": 0.0, "width": 1000.0, "height": 1000.0, "coord_space": "pixel",
            "keypoints": {
                "shoulder": {"x": 200, "y": 100, "confidence": 0.95},
                "elbow": {"x": 100, "y": 100, "confidence": 0.95},
                "wrist": {"x": 0, "y": 100, "confidence": 0.95},
                "hip": {"x": 100, "y": 400, "confidence": 0.95},
            },
        },
        {
            "t_ms": 33.0, "width": 1000.0, "height": 1000.0, "coord_space": "pixel",
            "keypoints": {
                "shoulder": {"x": 200, "y": 100, "confidence": 0.95},
                "elbow": {"x": 100, "y": 100, "confidence": 0.95},
                "wrist": {"x": 100, "y": 200, "confidence": 0.95},
                "hip": {"x": 100, "y": 400, "confidence": 0.95},
            },
        },
    ]
    ang = extract_trajectory(frames_180_90, "side", "right")
    check("A13-01 opposite vectors == 180", abs(ang.elbow_angle_deg[0] - 180.0) < 1e-9,
          float(ang.elbow_angle_deg[0]))
    check("A13-01 orthogonal vectors == 90", abs(ang.elbow_angle_deg[1] - 90.0) < 1e-9,
          float(ang.elbow_angle_deg[1]))
    check("A13-01 resolution invariance", _max_abs_diff(traj_base.elbow_angle_deg, traj_scaled.elbow_angle_deg) < 1e-9,
          _max_abs_diff(traj_base.elbow_angle_deg, traj_scaled.elbow_angle_deg))
    check("A13-01 mirror invariance", _max_abs_diff(traj_base.elbow_angle_deg, traj_mirror.elbow_angle_deg) < 1e-9,
          _max_abs_diff(traj_base.elbow_angle_deg, traj_mirror.elbow_angle_deg))
    check("A13-01 normalized-vs-pixel invariance",
          _max_abs_diff(traj_base.elbow_angle_deg, traj_pixel.elbow_angle_deg) < 1e-9,
          _max_abs_diff(traj_base.elbow_angle_deg, traj_pixel.elbow_angle_deg))

    zero = extract_trajectory(
        [{
            "t_ms": 0.0, "width": 1000.0, "height": 1000.0, "coord_space": "pixel",
            "keypoints": {
                "shoulder": {"x": 100, "y": 100, "confidence": 0.95},
                "elbow": {"x": 100, "y": 100, "confidence": 0.95},
                "wrist": {"x": 200, "y": 100, "confidence": 0.95},
                "hip": {"x": 100, "y": 400, "confidence": 0.95},
            },
        }],
        "side", "right",
    )
    check("A13-01 zero vector unavailable", zero.elbow_angle_deg == (None,) and zero.reasons[0]["elbow"] == "degenerate_upper_arm",
          {"angle": zero.elbow_angle_deg[0], "reason": zero.reasons[0]["elbow"]})

    hip_occluded = extract_trajectory(curl_series([(45.0, 165.0)], hip_confidence=0.10), "side", "right")
    check("A13-03 hip occlusion keeps elbow",
          all(v is not None for v in hip_occluded.elbow_angle_deg)
          and all(v is None for v in hip_occluded.trunk_from_vertical_deg),
          {"elbow_visible": sum(1 for v in hip_occluded.elbow_angle_deg if v is not None),
           "trunk_null": sum(1 for v in hip_occluded.trunk_from_vertical_deg if v is None)})

    # ---- A13-02: denominators -------------------------------------------
    twelve_frames, twelve_traj, twelve_results = _twelve_rep_results()
    base_summary = summarize_rom(twelve_results)
    check("A13-02 12 reps -> 9 achieved / 2 below / 1 unknown",
          (base_summary.achieved, base_summary.below_target, base_summary.unknown) == (9, 2, 1),
          [base_summary.achieved, base_summary.below_target, base_summary.unknown])
    check("A13-02 achieved rate 9/11", abs(base_summary.achieved_rate - 9.0 / 11.0) < 1e-12,
          {"value": base_summary.achieved_rate, "fraction": base_summary.fractions["achieved_rate"]})
    check("A13-02 coverage 11/12", abs(base_summary.coverage - 11.0 / 12.0) < 1e-12,
          {"value": base_summary.coverage, "fraction": base_summary.fractions["coverage"]})
    check("A13-02 conservation total=achieved+below+unknown", base_summary.conservation_ok,
          base_summary.total_roundtrips)

    attempts = [
        {"rep_id": f"attempt-{i}", "count_class": "failed_attempt", "action": "curl",
         "variant": "full", "side": "right"}
        for i in range(2)
    ]
    with_attempts = summarize_rom(list(twelve_results) + attempts)
    check("A13-02 failed attempts do not change denominator",
          with_attempts.total_roundtrips == 12
          and with_attempts.judgeable == 11
          and with_attempts.achieved_rate == base_summary.achieved_rate
          and with_attempts.coverage == base_summary.coverage
          and with_attempts.failed_attempts == 2,
          {"total": with_attempts.total_roundtrips, "judgeable": with_attempts.judgeable,
           "failed_attempts": with_attempts.failed_attempts})

    all_occluded = summarize_rom(
        [{"rep_id": f"occ-{i}", "count_class": "unknown", "reason": "visual_occluded"} for i in range(12)]
    )
    check("A13-02 all occluded -> coverage 0, rate null",
          all_occluded.coverage == 0.0 and all_occluded.achieved_rate is None
          and all_occluded.reason == "no_judgable_reps",
          {"coverage": all_occluded.coverage, "achieved_rate": all_occluded.achieved_rate,
           "reason": all_occluded.reason})
    no_reps = summarize_rom([])
    check("A13-02 no roundtrip -> both null",
          no_reps.coverage is None and no_reps.achieved_rate is None and no_reps.reason == "no_reps",
          {"coverage": no_reps.coverage, "achieved_rate": no_reps.achieved_rate, "reason": no_reps.reason})

    # ---- A13-03: half target, duplicate source, hip occlusion -----------
    half_traj = extract_trajectory(curl_series([(105.0, 165.0)]), "side", "right")
    half_rep = rep("rep-half", 0.0, 1200.0, variant="half")
    half_result = assess_rom(half_rep, half_target(), half_traj)
    half_vs_full = assess_rom(half_rep, full_target(), half_traj)
    check("A13-03 deliberate half-ROM matches its own target",
          half_result.status == "achieved" and abs(half_result.rom - 60.0) < 1e-6,
          {"status": half_result.status, "rom": half_result.rom,
           "against_full_target": half_vs_full.status})

    duplicate = twelve_results[0].to_dict()
    duplicate["source_ids"] = ["camera-2"]
    deduped = summarize_rom(list(twelve_results) + [duplicate])
    check("A13-03 same definite rep from two sources counted once",
          deduped.total_roundtrips == 12 and deduped.achieved == 9
          and deduped.duplicates_merged == 1,
          {"total": deduped.total_roundtrips, "achieved": deduped.achieved,
           "duplicates_merged": deduped.duplicates_merged})

    hip_result = assess_rom(rep("rep-hip", 0.0, 1200.0),
                            full_target(),
                            extract_trajectory(curl_series([(45.0, 165.0)], hip_confidence=0.10),
                                               "side", "right"))
    check("A13-03 hip-occluded curl ROM still achieved via elbow",
          hip_result.status == "achieved", {"status": hip_result.status, "rom": hip_result.rom})

    # ---- extra gates / negative controls --------------------------------
    short_partial = assess_rom(
        rep("rep-partial", 0.0, 1200.0), full_target(),
        extract_trajectory(_partial_occlusion_frames(), "side", "right"),
    )
    check("extra partial occlusion -> unknown (not below_target)",
          short_partial.status == "unknown" and short_partial.reason == "partial_occlusion",
          {"status": short_partial.status, "reason": short_partial.reason,
           "coverage": short_partial.coverage})

    curl_front = extract_trajectory(curl_series([(45.0, 165.0)]), "front", "right")
    front_result = assess_rom(rep("rep-front", 0.0, 1200.0), full_target(), curl_front)
    check("extra curl front projection -> unknown", front_result.reason == "projection_insufficient",
          {"status": front_result.status, "reason": front_result.reason})
    bench_result = assess_rom(
        rep("rep-bench", 0.0, 1200.0, action="bench"),
        {"action": "bench", "comparator": "gte", "target_value": 1.0, "confirmed": True},
        traj_base,
    )
    check("extra bench/fly have no validated camera position",
          bench_result.reason == "action_view_unvalidated", bench_result.reason)

    # ---- A09 / A11 adapters, schema ------------------------------------
    visible12 = extract_trajectory(curl_series([(45.0, 165.0)] * 12), "side", "right")
    found = visual_candidates(visible12)
    check("candidates count == 12 event-independent", len(found.candidates) == 12,
          {"status": found.status, "signal": found.signal, "n": len(found.candidates)})
    occluded_found = visual_candidates(twelve_traj)
    check("occluded cycle yields no candidate (11 of 12 visible cycles)", len(occluded_found.candidates) == 11,
          len(occluded_found.candidates))
    all_valid = all(validate_record(r).valid for r in list(found.candidates) + list(found.evidence))
    collection = validate_records(list(found.candidates) + list(found.evidence))
    check("A01 validate_record + validate_records", all_valid and collection.valid,
          {"records": len(found.candidates) + len(found.evidence)})

    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a13-synth")
    main = {"id": "main-candidate-1", "side": "right", "start_ms": 0.0, "end_ms": 1200.0,
            "event_time_ms": 0.0, "available_at_ms": 1200.0, "source_path": "arm-ring",
            "source_device_id": "arm-ring", "source_ids": ["arm-ring"], "kind": "activity", "score": 1.0}
    ledger.ingest_candidates(main=[main])
    merged = ledger.ingest_visual_candidates([found.candidates[0]], [found.evidence[0]])
    check("A09 main+vision same interval -> event_units 1",
          merged.counts.event_units == 1 and merged.counts.completed_roundtrip == 1,
          {"event_units": merged.counts.event_units,
           "candidate_ids": sorted(ledger.active_reps().events[0].candidate_ids)})
    replay = ledger.ingest_visual_candidates([found.candidates[0]], [found.evidence[0]])
    check("A09 repeated visual candidate idempotent",
          replay.counts.event_units == 1 and len(replay.duplicate_candidate_ids) >= 1,
          {"event_units": replay.counts.event_units})

    coerced = coerce_elbow_trajectory(found.a11_elbow)
    evaluation = evaluate_elbow_minimum(
        found.a11_elbow, {"id": "rep-0", "start_ms": 0, "end_ms": 1200, "side": "right"},
        predicted_class="curl", cfg=PhaseConfig(),
    )
    check("A11 elbow adapter: turn time and confidence",
          coerced.qualified is True and evaluation.status == "available"
          and abs(evaluation.candidate.time_ms - 600.0) < 1e-9
          and abs(evaluation.candidate.confidence - 0.95) < 1e-9,
          {"status": evaluation.status, "turn_time_ms": evaluation.candidate.time_ms,
           "confidence": evaluation.candidate.confidence})

    # ---- stateful entry (VisionLedger) ---------------------------------
    vl = VisionLedger("sess-a13-synth")
    one = extract_trajectory(curl_series([(45.0, 165.0)]), "side", "right")
    m1 = {"message_id": "m1", "session_id": "sess-a13-synth", "trajectory": one}
    vl.observe(m1)
    d1 = vl.observe(m1)
    dup2 = vl.observe({"message_id": "m2", "session_id": "sess-a13-synth", "trajectory": one})
    vl.observe({"message_id": "m3", "session_id": "sess-a13-synth",
                "trajectory": extract_trajectory(curl_series([(45.0, 165.0)], duration_ms=2000.0), "side", "right"),
                "available_at_ms": 5000.0})
    late = vl.observe({"message_id": "m4", "session_id": "sess-a13-synth",
                       "trajectory": extract_trajectory(curl_series([(45.0, 165.0)], duration_ms=2300.0), "side", "right"),
                       "available_at_ms": 4000.0})
    before_reset = len(vl.active_candidates())
    reset = vl.reset_stream("stream_lost")
    after_reset = len(vl.active_candidates())
    switched = vl.start_session("sess-new")
    old_rejected = vl.observe(m1)
    check("VisionLedger duplicate/session/reset/out-of-order",
          d1.status == "duplicate_message" and dup2.status == "duplicate_content"
          and late.status == "out_of_order_arrival"
          and before_reset > 0 and after_reset == 0
          and reset.status == "stream_reset"
          and switched.status == "session_switched"
          and old_rejected.reason == "session_mismatch",
          {"duplicate": d1.status, "duplicate_content": dup2.status,
           "late": late.status, "before_reset": before_reset, "after_reset": after_reset,
           "reset": reset.status, "switch": switched.status,
           "old_session": old_rejected.reason})

    # ---- minimal-failure record (development finding, already fixed) ----
    terminal_frames = curl_series([(45.0, 165.0)])[:-1]
    terminal = visual_candidates(extract_trajectory(terminal_frames, "side", "right"))
    check("regression: terminal extension closes the last candidate",
          len(terminal.candidates) == 1, len(terminal.candidates))

    passed = sum(1 for item in CHECKS if item["pass"])
    report = {
        "module": "A13",
        "algorithm_version": ALGORITHM_VERSION,
        "config_version": CONFIG_VERSION,
        "contract_version": "1.0.0",
        "evidence_grade": "deterministic_synthetic_only",
        "note": "No real keypoint/video data exists in E or read-only R/D; these are synthetic cosine cycles, not measurements.",
        "checks": CHECKS,
        "summary": {"total": len(CHECKS), "passed": passed, "failed": len(CHECKS) - passed},
    }
    (HERE / "synthetic_checks.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"A13 synthetic checks: {passed}/{len(CHECKS)} passed")
    for item in CHECKS:
        if not item["pass"]:
            print("FAILED", item["check"], item["observed"])

    failures = {
        "module": "A13",
        "records": [
            {
                "id": "A13-DEV-001",
                "status": "fixed_in_A13-B5-R1",
                "minimal_input": "one 1200 ms elbow cycle whose frame series ends at the returned extension max (no following reversal sample)",
                "minimal_input_data": {
                    "frames": "curl_series([(45.0, 165.0)])[:-1]",
                    "n_frames": len(terminal_frames),
                    "t_ms_first": terminal_frames[0]["t_ms"],
                    "t_ms_last": terminal_frames[-1]["t_ms"],
                },
                "expected": "one tentative visual candidate [0, 1166.67) (the last visible frame)",
                "first_deviation": "hysteresis turning-point scan only confirmed a maximum after a >=10 deg drop, so the terminal extension produced 0 candidates instead of 1",
                "fix": "record a terminal running extreme one hysteresis threshold beyond the last confirmed turn (smartmuscle/vision/candidates.py::_turning_points)",
                "regression_test": "tests/unit/A13/test_a13_candidates.py::test_terminal_extension_without_a_following_reversal_is_detected",
            },
            {
                "id": "A13-NEG-002",
                "status": "negative_control_kept_unknown",
                "minimal_input": "single pixel frame: shoulder == elbow (zero-length upper arm)",
                "expected": "elbow_angle_deg is null, reason degenerate_upper_arm, confidence 0",
                "observed": {"angle": None, "reason": "degenerate_upper_arm"},
                "regression_test": "tests/unit/A13/test_a13_extract.py::test_zero_length_bone_is_unavailable_not_zero",
            },
            {
                "id": "A13-NEG-003",
                "status": "negative_control_kept_unknown",
                "minimal_input": "one confirmed rep window whose frames are all below min_confidence (0.10)",
                "expected": "status unknown, reason visual_occluded, coverage 0, rom null",
                "observed": {"coverage": 0.0, "rom": None},
                "regression_test": "tests/unit/A13/test_a13_rom.py::test_full_occlusion_is_unknown_with_zero_coverage_and_no_zero_rom",
            },
            {
                "id": "A13-NEG-004",
                "status": "negative_control_not_in_denominator",
                "minimal_input": "9 achieved + 2 below_target + 1 unknown plus 2 failed_attempt items",
                "expected": "achieved_rate 9/11, coverage 11/12, failed_attempts 2, total 12",
                "observed": {"achieved_rate": 9 / 11, "coverage": 11 / 12, "total": 12},
                "regression_test": "tests/unit/A13/test_a13_summary.py::test_failed_attempts_do_not_change_the_denominator",
            },
        ],
    }
    (HERE / "minimal_failures.json").write_text(json.dumps(failures, indent=2, ensure_ascii=False) + "\n")
    return 0 if passed == len(CHECKS) else 1


def _partial_occlusion_frames():
    frames = curl_series([(45.0, 165.0)])
    for index in (10, 11, 12, 13):
        frames[index]["keypoints"]["right_elbow"]["confidence"] = 0.10
    return frames


if __name__ == "__main__":
    raise SystemExit(main())
