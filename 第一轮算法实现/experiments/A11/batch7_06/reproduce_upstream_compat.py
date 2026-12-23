"""Reproduce A11 batch-7.06 compatibility against current A09/A10/A13 modules.

All signals/frames are deterministic synthetic inputs.  A09/A10/A13 are the
current real local implementations; no real capture evidence is claimed.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

OUT = Path(__file__).resolve().parent
E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
if str(E / "tests/unit/A11") not in sys.path:
    sys.path.insert(0, str(E / "tests/unit/A11"))

import a11_batch7_06_helpers as h  # noqa: E402
from a11_batch5_helpers import (  # noqa: E402
    actual_a10_curl_output,
    actual_a10_noncurl_payload,
    fallback_signals,
    zero_axis_signals,
)
from smartmuscle.classification import (  # noqa: E402
    MODULE_VERSION as A10_VERSION,
    classify_for_a11,
)
from smartmuscle.core import CONTRACT_VERSION, validate_record  # noqa: E402
from smartmuscle.phase import (  # noqa: E402
    MODULE_VERSION as A11_VERSION,
    PhaseLedger,
    PhaseInputError,
    resolve_phases,
    turn_candidates,
)
from smartmuscle.repetitions import (  # noqa: E402
    MODULE_VERSION as A09_VERSION,
    CandidateRevisionOrderError,
    RepetitionLedger,
)
from smartmuscle.vision import (  # noqa: E402
    MODULE_VERSION as A13_VERSION,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot_role(role: str, root: str, version: str) -> dict:
    files = sorted(
        p for p in (E / root).rglob("*") if p.is_file() and "__pycache__" not in p.parts
    )
    entries = [
        {"path": p.relative_to(E).as_posix(), "sha256": _sha256(p), "size": p.stat().st_size}
        for p in files
    ]
    tree = hashlib.sha256(
        "\n".join(f"{entry['sha256']}  {entry['path']}" for entry in entries).encode()
    ).hexdigest()
    return {
        "role": role,
        "version": version,
        "root": root,
        "file_count": len(files),
        "tree_sha256": tree,
        "files": entries,
    }


def _resolution_summary(value) -> dict:
    return {
        "status": value.status,
        "reasons": list(value.reasons),
        "turn_time_ms": value.turn_time_ms,
        "turn_candidate": value.turn_candidate,
        "start_ms": value.start_ms,
        "end_ms": value.end_ms,
        "boundaries": [item.to_dict() for item in value.boundaries],
        "phases": [item.to_dict() for item in value.phases],
        "rest_interval": None if value.rest_interval is None else value.rest_interval.to_dict(),
        "four_stage_complete": value.four_stage_complete,
        "revision": value.revision,
        "supersedes_revision": value.supersedes_revision,
        "source_revision": value.source_revision,
        "source_status": value.source_status,
        "source_countable": value.source_countable,
        "available_at_ms": value.available_at_ms,
        "source_ids": list(value.source_ids),
        "quality": value.quality,
        "module_version": value.module_version,
        "config_version": value.config_version,
    }


def main() -> int:
    a10_unavailable = classify_for_a11(
        {"start_ms": 0, "end_ms": 6000},
        {},
        {
            "imu_available": False,
            "mag_valid": False,
            "emg_available": False,
            "flex_available": False,
            "flex_calibrated": False,
            "emg_artifact": False,
        },
        {},
    )

    # Real A09-B7 current revision replay: same id, rev1 -> rev2.
    ledger, e1, e2, c1, c2 = h.a09_revision_ledger()
    r1 = resolve_phases(e1, c1)
    r2 = resolve_phases(e2, c2)
    rec1 = r1.to_a01_records(e1)
    rec2 = r2.to_a01_records(e2)
    record_validity = {
        "rep_rev1": validate_record(e1.to_record()).valid,
        "rep_rev2": validate_record(e2.to_record()).valid,
        "phase_rev1": [validate_record(item).valid for item in rec1],
        "phase_rev2": [validate_record(item).valid for item in rec2],
    }
    active_after_rev2 = [
        {"id": event.id, "revision": event.revision, "end_ms": event.end_ms}
        for event in ledger.active_reps().events
    ]
    history_after_rev2 = [
        {"id": event.id, "revision": event.revision, "status": event.status}
        for event in ledger.history_events("rep-m")
    ]
    duplicate_ingest = ledger.ingest_candidates(main=[h.a09_main_candidate("m", 1400.0, revision=2)])
    before_stale = ledger.active_reps().to_dict()
    stale_error = None
    try:
        ledger.ingest_candidates(main=[h.a09_main_candidate("m", 1200.0, revision=1)])
    except CandidateRevisionOrderError as exc:
        stale_error = {"type": type(exc).__name__, "code": getattr(exc, "code", None)}
    stale_ingest_leaves_state_unchanged = ledger.active_reps().to_dict() == before_stale

    phase_ledger = PhaseLedger("sess-a13-synth")
    p1 = phase_ledger.observe(e1, c1, message_id="rev-1", observed_at_ms=1300.0)
    pdup = phase_ledger.observe(e1, c1, message_id="rev-1", observed_at_ms=1320.0)
    p2 = phase_ledger.observe(e2, c2, message_id="rev-2", observed_at_ms=1500.0)
    pstale = phase_ledger.observe(e1, c1, message_id="old-new", observed_at_ms=2000.0)
    pold = phase_ledger.observe(e1, c1, message_id="rev-1", observed_at_ms=2100.0)

    # Real A09 superseded parent and retracted pending leaf must be refused.
    a09h = h.a09_other_helpers()
    split_ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="a11-b7-06-split")
    first = split_ledger.ingest_candidates(
        main=[a09h.main_candidate("m", 0, 3000)], flex=a09h.flex_for_gap(600, 800)
    )
    old_parent_candidates = turn_candidates(first.events[0], fallback_signals(3000), strategy="extended")
    second = split_ledger.ingest_candidates(
        evidence=[
            a09h.flex_evidence("bottom_release", interval=(600.0, 800.0)),
            a09h.direction_evidence(True, interval=(600.0, 800.0)),
        ]
    )
    superseded = split_ledger.history_events("rep-m")[-1]
    superseded_rejection = None
    try:
        resolve_phases(superseded, old_parent_candidates)
    except PhaseInputError as exc:
        superseded_rejection = {"type": type(exc).__name__, "code": exc.code}

    pending_ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="a11-b7-06-retract")
    pending_ledger.ingest_candidates(
        main=[a09h.main_candidate("p", 0, 3000)], flex=a09h.flex_for_gap(600, 800)
    )
    pending_ledger.resolve_pending(None)
    retracted = pending_ledger.active_reps().refused_events[0]
    retracted_rejection = None
    try:
        turn_candidates(retracted, fallback_signals(3000), strategy="extended")
    except PhaseInputError as exc:
        retracted_rejection = {"type": type(exc).__name__, "code": exc.code}

    # Real A13-B5 qualified/occluded trajectory and actual A10-B5 class output.
    _, qualified, found = h.a13_qualified_curl()
    _, occluded, occluded_found = h.a13_qualified_curl(occlude_cycle=True)
    zero = turn_candidates(e2, zero_axis_signals(1400), strategy="extended")
    vision_result = resolve_phases(e2, zero, "curl", qualified)
    missing_result = resolve_phases(e2, zero, "curl", None)
    occluded_result = resolve_phases(e2, zero, "curl", occluded)
    fallback_candidates = turn_candidates(e2, fallback_signals(1400), strategy="extended")
    fallback_result = resolve_phases(e2, fallback_candidates, "curl", None)
    curl_a10 = actual_a10_curl_output()
    noncurl_a10 = actual_a10_noncurl_payload()
    unavail_result = resolve_phases(
        {"id": "rep-unavailable", "session_id": "s", "set_id": "t", "start_ms": 0, "end_ms": 6000},
        turn_candidates(
            {"id": "rep-unavailable", "session_id": "s", "set_id": "t", "start_ms": 0, "end_ms": 6000},
            fallback_signals(6000),
            strategy="extended",
        ),
        a10_unavailable["predicted_class"],
        qualified,
    )

    payload = {
        "schema_version": "a11.batch7_06.compatibility_evidence.v1",
        "captured_local": datetime.now().astimezone().isoformat(),
        "evidence_level": "real_current_modules_with_deterministic_synthetic_inputs",
        "is_real_capture": False,
        "is_real_video": False,
        "is_online_causal": False,
        "contract_version": CONTRACT_VERSION,
        "versions": {
            "A11": A11_VERSION,
            "A09": A09_VERSION,
            "A10": A10_VERSION,
            "A13": A13_VERSION,
            "config_A11": "A11-CFG-B5-R1",
        },
        "time_units": {
            "rep_start_ms": "session_ms",
            "rep_end_ms": "session_ms",
            "turn_time_ms": "session_ms",
            "phase_boundaries_ms": "session_ms",
            "available_at_ms": "session_ms",
            "event_time_ms": "session_ms",
            "IMU": "rad/s gyro at 100 Hz native grid",
            "FLEX": "ADC at 50 Hz native grid",
            "elbow_angle_deg": "degree",
        },
        "inputs": {
            "synthetic_trace": "fallback_signals: 0..1400 ms, +1 rad/s then -0.3 rad/s; linear FLEX",
            "a09_geometry": "tests/unit/A09/a09_helpers.py deterministic synthetic candidates/evidence",
            "a13_geometry": "tests/unit/A13/a13_helpers.py deterministic synthetic curl, 37 frames, turn=600 ms",
            "a10_curl": curl_a10,
            "a10_noncurl": {
                "predicted_class": noncurl_a10["predicted_class"],
                "status": noncurl_a10["status"],
                "primary_predicted_class": noncurl_a10.get("primary_predicted_class"),
                "review_applied": noncurl_a10.get("review_applied"),
            },
            "a10_unavailable": a10_unavailable,
        },
        "revision_replay": {
            "before": {
                "event": {"id": e1.id, "revision": e1.revision, "status": e1.status, "available_at_ms": e1.available_at_ms, "end_ms": e1.end_ms},
                "resolution": _resolution_summary(r1),
                "a01_records": rec1,
            },
            "after": {
                "active_events": active_after_rev2,
                "history": history_after_rev2,
                "event": {"id": e2.id, "revision": e2.revision, "status": e2.status, "available_at_ms": e2.available_at_ms, "end_ms": e2.end_ms},
                "resolution": _resolution_summary(r2),
                "a01_records": rec2,
            },
            "record_validity": record_validity,
            "duplicate_ingest": {
                "changed": duplicate_ingest.changed,
                "duplicate_candidate_ids": list(duplicate_ingest.duplicate_candidate_ids),
                "completed_roundtrip": duplicate_ingest.counts.completed_roundtrip,
            },
            "stale_reingest": {"error": stale_error, "state_unchanged": stale_ingest_leaves_state_unchanged},
            "a11_phase_ledger": {
                "rev1": {"changed": p1.changed, "revision": p1.revision, "source_revision": p1.resolution.source_revision},
                "duplicate": {"changed": pdup.changed, "reason": pdup.reason, "revision": pdup.revision},
                "rev2": {"changed": p2.changed, "revision": p2.revision, "source_revision": p2.resolution.source_revision, "supersedes": p2.resolution.supersedes_revision},
                "stale_source": {"changed": pstale.changed, "reason": pstale.reason, "revision": pstale.revision, "active_source_revision": pstale.active[0].source_revision},
                "old_message": {"changed": pold.changed, "reason": pold.reason, "revision": pold.revision},
            },
        },
        "inactive_leaf_rejection": {
            "a09_active_child_ids": [event.id for event in second.events],
            "superseded_parent": {"revision": superseded.revision, "status": superseded.status, "reason": superseded_rejection},
            "retracted_event": {"id": retracted.id, "status": retracted.status, "reason": retracted_rejection},
        },
        "a13_vision_and_fallbacks": {
            "qualified_result": _resolution_summary(vision_result),
            "qualified_turns": found.turns,
            "missing_vision": _resolution_summary(missing_result),
            "occluded_vision": _resolution_summary(occluded_result),
            "occluded_found_status": occluded_found.status,
            "occluded_found_reason": occluded_found.reason,
            "imu_fallback_pending": _resolution_summary(fallback_result),
        },
        "a10_unavailable_gate": {
            "payload": a10_unavailable,
            "vision_used": unavail_result.diagnostics["vision_used"],
            "turn_candidate": unavail_result.turn_candidate,
            "status": unavail_result.status,
            "reason": unavail_result.reason,
        },
        "no_reliable_signal": {
            "status": missing_result.status,
            "phases": [p.to_dict() for p in missing_result.phases],
            "turn_time_ms": missing_result.turn_time_ms,
        },
    }
    (OUT / "compatibility_evidence.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    snapshot = {
        "schema_version": "a11.batch7_06.upstream_snapshot.v1",
        "captured_local": datetime.now().astimezone().isoformat(),
        "stage": "after_A11_edits_before_delivery",
        "contract_version": CONTRACT_VERSION,
        "roles": {
            "A09": _snapshot_role("A09", "smartmuscle/repetitions", A09_VERSION),
            "A10": _snapshot_role("A10", "smartmuscle/classification", A10_VERSION),
            "A13": _snapshot_role("A13", "smartmuscle/vision", A13_VERSION),
            "A11": _snapshot_role("A11", "smartmuscle/phase", A11_VERSION),
        },
    }
    (OUT / "upstream_snapshot.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print("versions", snapshot["roles"]["A09"]["version"], snapshot["roles"]["A10"]["version"], snapshot["roles"]["A13"]["version"], snapshot["roles"]["A11"]["version"])
    for role in ("A09", "A10", "A13", "A11"):
        print(role, snapshot["roles"][role]["tree_sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
