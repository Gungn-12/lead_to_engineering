"""Batch 5 evidence: run REAL A13 candidate outputs through the A09 ledger.

Uses A13's deterministic synthetic keypoint frames (no real video exists in E).
Writes only ``experiments/A09/batch5_a13_integration_check.json``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.core import validate_record  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402
from smartmuscle.vision import (  # noqa: E402
    MODULE_VERSION as A13_MODULE_VERSION,
    extract_trajectory,
    visual_candidates,
)

OUT = Path(__file__).resolve().parent / "batch5_a13_integration_check.json"
A09_MODULE_VERSION = "A09-B5-R1"


def _load_a13_helpers():
    path = E / "tests" / "unit" / "A13" / "a13_helpers.py"
    spec = importlib.util.spec_from_file_location("a09_batch5_a13_helpers", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


HELPERS = _load_a13_helpers()
CHECKS: list[dict] = []


def check(name: str, condition: bool, detail=None) -> None:
    CHECKS.append({"name": name, "ok": bool(condition), "detail": detail})
    if not condition:
        raise AssertionError(f"check failed: {name} ({detail!r})")


def found(amplitudes, **kwargs):
    frames = HELPERS.curl_series(amplitudes, **kwargs)
    traj = extract_trajectory(frames, "side", "right")
    return visual_candidates(traj)


def main_candidate():
    return {
        "id": "main-candidate-1", "side": "right", "kind": "activity",
        "start_ms": 0.0, "end_ms": 1200.0, "event_time_ms": 0.0,
        "available_at_ms": 1200.0, "source_path": "arm-ring",
        "source_device_id": "arm-ring", "source_ids": ["arm-ring"], "score": 1.0,
    }


def main() -> int:
    single = found([(45.0, 165.0)])
    candidate = single.candidates[0]
    evidence = single.evidence[0]
    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-check")
    r1 = ledger.ingest_visual_candidates(list(single.candidates), list(single.evidence))
    check("a13_single_candidate_count_is_one", r1.counts.completed_roundtrip == 1)
    check("a13_candidate_is_tentative_uncountable",
          candidate["status"] == "tentative" and candidate["countable"] is False)
    check("a13_candidate_is_a01_valid", validate_record(candidate).valid and validate_record(evidence).valid)
    check("a09_event_is_a01_valid", validate_record(r1.events[0].to_record()).valid)
    check("a09_event_source_is_a13_camera", r1.events[0].source_ids == ("video-cam-1",))
    replay = ledger.ingest_visual_candidates(list(single.candidates), list(single.evidence))
    check("a13_candidate_replay_is_idempotent",
          replay.changed is False and replay.counts.completed_roundtrip == 1
          and candidate["id"] in replay.duplicate_candidate_ids)

    first = found([(45.0, 165.0)], source_id="video-cam-1")
    second = found([(45.0, 165.0)], source_id="video-cam-2")
    ledger2 = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-3src")
    ledger2.ingest_candidates(main=[main_candidate()])
    r2 = ledger2.ingest_visual_candidates(
        list(first.candidates) + list(second.candidates),
        list(first.evidence) + list(second.evidence),
    )
    event2 = r2.events[0]
    check("two_a13_cameras_plus_arm_ring_is_one_event",
          r2.counts.completed_roundtrip == 1 and r2.counts.event_units == 1
          and len(r2.events) == 1)
    check("three_sources_are_distinct_provenance_sources",
          {o.source_key for o in event2.provenance}
          == {"arm-ring", "video-cam-1", "video-cam-2"})
    check("three_source_candidate_ids_include_both_a13_candidates",
          {candidate["id"] for candidate in first.candidates + second.candidates}
          <= set(event2.candidate_ids))
    check("three_source_dedupe_not_same_source_copy",
          r2.duplicate_candidate_ids == () and len(event2.provenance) == 3)

    ledger3 = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-vision-only")
    r3 = ledger3.ingest_visual_candidates(
        list(first.candidates) + list(second.candidates),
        list(first.evidence) + list(second.evidence),
    )
    check("two_vision_sources_only_still_one_event",
          r3.counts.completed_roundtrip == 1 and r3.counts.event_units == 1)

    occluded = found([(45.0, 165.0)], occluded_cycles=[0])
    check("a13_full_occlusion_emits_no_candidate",
          occluded.candidates == () and len(occluded.evidence) == 1)
    check("a13_occlusion_evidence_is_explicit_unavailable",
          occluded.evidence[0]["status"] == "unavailable"
          and occluded.evidence[0]["reason"] == "visual_occluded")
    ledger4 = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-occlusion")
    ledger4.ingest_candidates(main=[main_candidate()])
    r4 = ledger4.ingest_visual_candidates([], list(occluded.evidence))
    check("occlusion_does_not_block_independent_main_path",
          r4.counts.completed_roundtrip == 1 and r4.counts.pending == 0
          and len(r4.events) == 1 and r4.new_events == ())

    partial = found([(45.0, 165.0), (75.0, 165.0)], occluded_cycles=[0])
    check("a13_partial_occlusion_emits_only_visible_cycle_candidate",
          len(partial.candidates) == 1
          and (partial.candidates[0]["start_ms"], partial.candidates[0]["end_ms"]) == (1200.0, 2400.0))
    ledger5 = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-partial")
    ledger5.ingest_candidates(main=[main_candidate()])
    r5 = ledger5.ingest_visual_candidates(list(partial.candidates), list(partial.evidence))
    check("occluded_cycle_main_plus_visible_cycle_vision_are_two_events",
          r5.counts.completed_roundtrip == 2
          and [(e.start_ms, e.end_ms) for e in r5.events] == [(0.0, 1200.0), (1200.0, 2400.0)])

    ledger6 = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-no-vision")
    r6 = ledger6.ingest_candidates(main=[main_candidate()])
    r6b = ledger6.ingest_visual_candidates([])
    check("no_vision_input_main_path_counts_independently",
          r6.counts.completed_roundtrip == 1 and r6b.changed is False
          and r6b.counts.completed_roundtrip == 1)

    import smartmuscle.vision as vision_module

    check("a13_exports_no_count_owner_entry",
          "active_reps" not in vision_module.__all__ and "counts" not in vision_module.__all__)
    before = ledger6.counts().to_dict()
    found([(45.0, 165.0)])
    check("a13_pure_candidate_generation_does_not_mutate_a09_counts",
          ledger6.counts().to_dict() == before)

    # A00-B4 feedback: the old to_a00_notice lacked affected_ids/reason/time.
    from smartmuscle.pipeline import build_pipeline

    notice = r1.new_notices[0]
    serial = notice.to_a00_notice()
    check("a00_notice_carries_full_fields",
          {"affected_ids", "reason", "revision_time_ms", "set_revision"} <= set(serial))
    check("a00_b4_adapter_accepts_to_a00_notice",
          build_pipeline().apply_revision(serial).status == "applied")

    payload = {
        "schema_version": "a09.batch5.a13_integration_check.v1",
        "module_version": A09_MODULE_VERSION,
        "a13_module_version": A13_MODULE_VERSION,
        "contract_version": "1.0.0",
        "evidence_level": "synthetic_a13_keypoints_through_real_a13_and_real_a09",
        "note": "A13 synthetic keypoint frames; no real video/keypoint data exists. A09 is the only count writer.",
        "checks_total": len(CHECKS),
        "checks_passed": sum(1 for item in CHECKS if item["ok"]),
        "checks": CHECKS,
        "commands": [
            "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/run_a13_integration_check.py",
            "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A09/ -q",
        ],
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"a13 integration checks: {payload['checks_passed']}/{payload['checks_total']} passed")
    return 0 if payload["checks_passed"] == payload["checks_total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
