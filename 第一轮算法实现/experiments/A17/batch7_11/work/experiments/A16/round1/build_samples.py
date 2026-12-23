#!/usr/bin/env python3
"""Build A16 batch-6 round-1 get_reference samples deterministically.

Run from E:  PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A16/round1/build_samples.py

The inputs are synthetic fixed vectors, not measured subject data.  The
output is written next to this script only (experiments/A16/round1/).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coaching import (  # noqa: E402
    CoachingLedger,
    build_context_key,
    condition_key_document,
    load_config,
)
from smartmuscle.core import validate_record  # noqa: E402

OUT = Path(__file__).resolve().parent
SUBJECT = "subject-demo-a16"
CONDITIONS = {
    "action_variant": "curl/dumbbell/right_sagittal",
    "load_kg": 8.0,
    "camera_position": "right_sagittal",
    "side": "right",
    "wear_orientation": "band_arrow_proximal_to_distal",
    "strap_tightness": "3",
    "calibration_version": "cal-a04-demo-v1",
}

VELOCITY_QUERY = {
    "metric_key": "concentric_mean_velocity_mps",
    "phase": "concentric",
    "unit": "m/s",
    "measurement_definition": "encoder_mean_velocity.v1",
    "domain": "tempo",
}
ROM_QUERY = {
    "metric_key": "elbow_rom_deg",
    "phase": "concentric",
    "unit": "deg",
    "measurement_definition": "elbow_rom.v1",
    "domain": "kinematics",
}
EMG_QUERY = {
    "metric_key": "emg_rms_concentric_uv",
    "phase": "concentric",
    "unit": "uV",
    "measurement_definition": "emg_rms_phase.v1",
    "domain": "emg",
}


def _write_json(name: str, payload: object) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    (OUT / name).write_text(text + "\n", encoding="utf-8")


def _obs(
    rep_id: str,
    number: int,
    *,
    metric_key: str,
    value: float,
    unit: str,
    measurement_definition: str,
    domain: str,
    revision: int = 1,
    emg_clean: bool | None = None,
    day_id: str = "2026-12-20",
    set_id: str = "set-1",
    available_at_ms: float | None = None,
    event_time_ms: float | None = None,
    status: str = "available",
) -> dict:
    if event_time_ms is None:
        event_time_ms = number * 1000.0
    if available_at_ms is None:
        available_at_ms = event_time_ms + 100.0
    return {
        "observation_id": f"obs-{rep_id}-{metric_key}-r{revision}",
        "rep_id": rep_id,
        "revision": revision,
        "event_version": f"{rep_id}@{revision}",
        "phase": "concentric",
        "metric_key": metric_key,
        "domain": domain,
        "value": value,
        "unit": unit,
        "quality": 0.9,
        "status": status,
        "valid": True,
        "emg_clean": emg_clean,
        "event_time_ms": float(event_time_ms),
        "available_at_ms": float(available_at_ms),
        "measurement_definition": measurement_definition,
        "set_id": set_id,
        "session_id": "session-demo-a16",
        "subject_id": SUBJECT,
        "day_id": day_id,
        "conditions": dict(CONDITIONS),
    }


def _context(
    queries: list[dict],
    *,
    conditions: dict | None = None,
    as_of_day: str = "2026-12-21",
    exclude: list[str] | None = None,
) -> dict:
    return {
        "subject_id": SUBJECT,
        "session_id": "session-demo-a16",
        "set_id": "set-1",
        "day_id": as_of_day,
        "conditions": dict(CONDITIONS if conditions is None else conditions),
        "metric_queries": queries,
        "exclude_rep_ids": list(exclude or []),
    }


def _sha256_dict(payload: object) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sample_check(name: str, snapshot: dict) -> dict:
    validation = validate_record(snapshot["record"])
    return {
        "file": name,
        "record_valid": validation.valid,
        "errors": [error.to_dict() for error in validation.errors],
        "snapshot_id": snapshot["snapshot_id"],
        "revision": snapshot["revision"],
        "as_of_ms": snapshot["as_of_ms"],
        "statuses": snapshot["statuses"],
        "values": snapshot["values"],
    }


def build_condition_keys() -> dict:
    cfg = load_config()
    doc = condition_key_document(cfg)
    doc["example_conditions"] = dict(CONDITIONS)
    doc["example_context_key"] = build_context_key(
        CONDITIONS, cfg.required_condition_keys("standard")
    )
    tempo_conditions = dict(CONDITIONS)
    tempo_conditions.update(
        {
            "target_tempo": "concentric=2000ms|eccentric=3000ms|top=0ms|bottom=0ms",
            "rom_band": "80-100%",
            "measurement_method": "calibrated_video",
        }
    )
    doc["example_tempo_conditions"] = tempo_conditions
    doc["example_tempo_context_key"] = build_context_key(
        tempo_conditions, cfg.required_condition_keys("tempo")
    )
    support_conditions = {
        "platform_calibration": "force-plate-a04-v2",
        "foot_position_orientation": "shoulder_width_forward",
        "support_condition": "both_feet_planted",
        "support_task": "dynamic_shoulder_press",
        "action_variant": "shoulder_press/dumbbell",
        "loaded_side": "bilateral",
        "load_kg": 8.0,
        "time_window": "baseline_stable",
        "filter_version": "raw_v1",
    }
    doc["example_support_conditions"] = support_conditions
    doc["example_support_context_key"] = build_context_key(
        support_conditions, cfg.required_condition_keys("support")
    )
    doc["notes"] = [
        "standard = v0.4 7.1 required 7 cross-day keys (exact order shown)",
        "tempo adds target_tempo / rom_band / measurement_method for A14",
        "support is optional and missing support data never pauses EMG/ROM references",
        "missing keys render as <missing> in the context key; comparability pauses",
    ]
    _write_json("condition_keys.v1.json", doc)
    return doc


def build_available_sample() -> tuple[dict, dict]:
    ledger = CoachingLedger("session-demo-a16")
    velocity = {1: 0.50, 2: 0.48, 3: 0.52, 4: 0.60}
    rom = {1: 96.0, 2: 100.0, 3: 98.0, 4: 104.0}
    emg = {1: 110.0, 2: 105.0, 3: 108.0, 4: 130.0}
    for number in (1, 2, 3, 4):
        rep_id = f"rep-{number}"
        ledger.update_reference(
            {
                "rep_id": rep_id,
                "session_id": "session-demo-a16",
                "set_id": "set-1",
                "revision": 1,
                "event_version": f"{rep_id}@1",
                "event_time_ms": float(number * 1000),
                "available_at_ms": float(number * 1000 + 100),
                "subject_id": SUBJECT,
                "phase": "concentric",
                "conditions": dict(CONDITIONS),
                "day_id": "2026-12-20",
                "observations": [
                    _obs(
                        rep_id,
                        number,
                        metric_key=VELOCITY_QUERY["metric_key"],
                        value=velocity[number],
                        unit=VELOCITY_QUERY["unit"],
                        measurement_definition=VELOCITY_QUERY["measurement_definition"],
                        domain="tempo",
                    ),
                    _obs(
                        rep_id,
                        number,
                        metric_key=ROM_QUERY["metric_key"],
                        value=rom[number],
                        unit=ROM_QUERY["unit"],
                        measurement_definition=ROM_QUERY["measurement_definition"],
                        domain="kinematics",
                    ),
                    _obs(
                        rep_id,
                        number,
                        metric_key=EMG_QUERY["metric_key"],
                        value=emg[number],
                        unit=EMG_QUERY["unit"],
                        measurement_definition=EMG_QUERY["measurement_definition"],
                        domain="emg",
                        emg_clean=True,
                    ),
                ],
            },
            message_id=f"sample-pre-{number}",
        )

    # The current repetition is already registered but is NOT yet visible at
    # the snapshot's as_of_ms, and is additionally excluded explicitly.
    ledger.update_reference(
        {
            "rep_id": "rep-current",
            "session_id": "session-demo-a16",
            "set_id": "set-1",
            "revision": 1,
            "event_version": "rep-current@1",
            "event_time_ms": 29950.0,
            "available_at_ms": 30500.0,
            "subject_id": SUBJECT,
            "phase": "concentric",
            "conditions": dict(CONDITIONS),
            "day_id": "2026-12-21",
            "observations": [
                _obs(
                    "rep-current",
                    5,
                    metric_key=VELOCITY_QUERY["metric_key"],
                    value=0.36,
                    unit=VELOCITY_QUERY["unit"],
                    measurement_definition=VELOCITY_QUERY["measurement_definition"],
                    domain="tempo",
                    event_time_ms=29950.0,
                    available_at_ms=30500.0,
                    day_id="2026-12-21",
                )
            ],
        },
        message_id="sample-current",
    )

    context = _context(
        [VELOCITY_QUERY, ROM_QUERY, EMG_QUERY],
        exclude=["rep-current"],
    )
    snapshot = ledger.get_reference(context, 30000.0)
    payload = snapshot.to_dict()
    payload["usage"] = {
        "as_of_ms": 30000.0,
        "current_rep_id": "rep-current",
        "current_rep_available_at_ms": 30500.0,
        "why_it_is_history_only": (
            "as_of is before rep-current becomes visible and the rep id is "
            "also in exclude_rep_ids; the first four visible reps are used"
        ),
        "expected": {
            "concentric_mean_velocity_mps": 0.5,
            "elbow_rom_deg": 98.0,
            "emg_rms_concentric_uv": 108.0,
        },
    }
    _write_json("reference_available.snapshot.json", payload)
    return ledger, payload


def build_insufficient_sample() -> dict:
    ledger = CoachingLedger("session-demo-a16")
    for number, velocity in ((1, 0.50), (2, 0.48)):
        rep_id = f"rep-{number}"
        ledger.update_reference(
            {
                "rep_id": rep_id,
                "session_id": "session-demo-a16",
                "set_id": "set-1",
                "revision": 1,
                "event_version": f"{rep_id}@1",
                "event_time_ms": float(number * 1000),
                "available_at_ms": float(number * 1000 + 100),
                "subject_id": SUBJECT,
                "phase": "concentric",
                "conditions": dict(CONDITIONS),
                "day_id": "2026-12-20",
                "observations": [
                    _obs(
                        rep_id,
                        number,
                        metric_key=VELOCITY_QUERY["metric_key"],
                        value=velocity,
                        unit=VELOCITY_QUERY["unit"],
                        measurement_definition=VELOCITY_QUERY["measurement_definition"],
                        domain="tempo",
                    )
                ],
            },
            message_id=f"insufficient-pre-{number}",
        )
    context = _context([VELOCITY_QUERY, ROM_QUERY])
    snapshot = ledger.get_reference(context, 5000.0)
    payload = snapshot.to_dict()
    payload["usage"] = {
        "expected": {
            "concentric_mean_velocity_mps": {
                "status": "pending",
                "value": None,
                "reason": "insufficient_valid_repetitions",
                "n_valid": 2,
            },
            "elbow_rom_deg": {
                "status": "unavailable",
                "value": None,
                "reason": "no_observations_visible",
            },
        },
        "rule": "2 valid reps is insufficient for the 3-rep median reference; no value is filled",
    }
    _write_json("reference_insufficient.snapshot.json", payload)
    return payload


def build_condition_gate_samples(ledger: CoachingLedger, available_snapshot: dict) -> dict:
    missing_conditions = dict(CONDITIONS)
    missing_conditions.pop("load_kg")
    missing_ctx = _context(
        [VELOCITY_QUERY], conditions=missing_conditions, exclude=["rep-current"]
    )
    missing = ledger.get_reference(missing_ctx, 30000.0).to_dict()

    mismatch_ctx = _context(
        [VELOCITY_QUERY],
        conditions={**CONDITIONS, "load_kg": 12.0},
        exclude=["rep-current"],
    )
    mismatch = ledger.get_reference(mismatch_ctx, 30000.0).to_dict()

    payload = {
        "description": (
            "Comparability gate: missing or mismatching condition keys pause "
            "trend inference while the visible history stays side by side."
        ),
        "condition_missing": {
            "missing_keys": list(missing["comparability"]["missing_keys"]),
            "status": missing["comparability"]["status"],
            "entry": missing["entries"][0],
            "visible_history_count": len(missing["visible_history"]),
            "snapshot": missing,
        },
        "condition_mismatch": {
            "mismatched_keys": list(mismatch["comparability"]["mismatched_keys"]),
            "status": mismatch["comparability"]["status"],
            "entry": mismatch["entries"][0],
            "visible_history_count": len(mismatch["visible_history"]),
            "snapshot": mismatch,
        },
        "available_snapshot_for_reference": {
            "snapshot_id": available_snapshot["snapshot_id"],
            "revision": available_snapshot["revision"],
            "comparability_status": available_snapshot["comparability"]["status"],
        },
    }
    _write_json("condition_gate.snapshots.json", payload)
    return payload


def build_revision_invalidation_sample() -> dict:
    ledger = CoachingLedger("session-demo-a16")
    for number, value in ((1, 100.0), (2, 120.0), (3, 140.0), (4, 160.0)):
        rep_id = f"rep-{number}"
        ledger.update_reference(
            {
                "rep_id": rep_id,
                "session_id": "session-demo-a16",
                "set_id": "set-1",
                "revision": 1,
                "event_version": f"{rep_id}@1",
                "event_time_ms": float(number * 1000),
                "available_at_ms": float(number * 1000 + 100),
                "subject_id": SUBJECT,
                "phase": "concentric",
                "conditions": dict(CONDITIONS),
                "day_id": "2026-12-20",
                "observations": [
                    _obs(
                        rep_id,
                        number,
                        metric_key=EMG_QUERY["metric_key"],
                        value=value,
                        unit=EMG_QUERY["unit"],
                        measurement_definition=EMG_QUERY["measurement_definition"],
                        domain="emg",
                        emg_clean=True,
                    )
                ],
            },
            message_id=f"invalid-pre-{number}",
        )

    context = _context([EMG_QUERY])
    before = ledger.get_reference(context, 4500.0)
    before_dict = before.to_dict()

    invalidating = _obs(
        "rep-2",
        2,
        metric_key=EMG_QUERY["metric_key"],
        value=120.0,
        unit=EMG_QUERY["unit"],
        measurement_definition=EMG_QUERY["measurement_definition"],
        domain="emg",
        revision=2,
        emg_clean=False,
        available_at_ms=5000.0,
        status="available",
    )
    update = ledger.update_reference(
        {"rep_id": "rep-2", "observations": [invalidating]},
        message_id="invalid-rev2-rep-2",
    )
    after = ledger.get_reference(context, 6000.0)
    after_dict = after.to_dict()
    replay_old = ledger.get_reference(context, 4500.0)

    log = {
        "description": (
            "A later revision marks rep-2's EMG contaminated.  The later "
            "snapshot excludes it and bumps the snapshot revision; the "
            "already-returned snapshot is unchanged and old as-of replay is "
            "the same frozen object."
        ),
        "sequence": [
            {
                "step": 1,
                "action": "get_reference",
                "as_of_ms": 4500.0,
                "snapshot_revision": before.revision,
                "value": before.value(EMG_QUERY["metric_key"]),
                "n_valid": before.metric(EMG_QUERY["metric_key"]).n_valid,
                "contributing_event_versions": [
                    item["event_version"]
                    for item in before.metric(EMG_QUERY["metric_key"]).contributions
                ],
            },
            {
                "step": 2,
                "action": "update_reference",
                "accepted": update.accepted,
                "status": update.status,
                "rep_id": "rep-2",
                "revision": 2,
                "available_at_ms": 5000.0,
                "superseded_observations": list(update.superseded_observations),
            },
            {
                "step": 3,
                "action": "get_reference",
                "as_of_ms": 6000.0,
                "snapshot_revision": after.revision,
                "value": after.value(EMG_QUERY["metric_key"]),
                "n_valid": after.metric(EMG_QUERY["metric_key"]).n_valid,
                "contributing_event_versions": [
                    item["event_version"]
                    for item in after.metric(EMG_QUERY["metric_key"]).contributions
                ],
                "excluded": [
                    {"observation_id": item["observation_id"], "reason": item["reason"]}
                    for item in after.metric(EMG_QUERY["metric_key"]).excluded
                ],
                "superseded": [
                    {"observation_id": item["observation_id"], "event_version": item["event_version"]}
                    for item in after.metric(EMG_QUERY["metric_key"]).superseded
                ],
            },
            {
                "step": 4,
                "action": "get_reference",
                "as_of_ms": 4500.0,
                "same_object_as_before": replay_old is before,
                "matches_original": replay_old.to_dict() == before_dict,
            },
        ],
        "old_snapshot_unchanged": before.to_dict() == before_dict,
        "old_snapshot_sha256": _sha256_dict(before_dict),
        "old_snapshot_sha256_after": _sha256_dict(replay_old.to_dict()),
        "before_snapshot_id": before.snapshot_id,
        "before_revision": before.revision,
        "after_revision": after.revision,
        "same_snapshot_family_id": before.snapshot_id == after.snapshot_id,
        "record_valid_before": validate_record(before.to_record()).valid,
        "record_valid_after": validate_record(after.to_record()).valid,
    }
    _write_json("revision_invalidation.before.snapshot.json", before_dict)
    _write_json("revision_invalidation.after.snapshot.json", after_dict)
    _write_json("revision_invalidation.log.json", log)
    return log


def main() -> int:
    condition_doc = build_condition_keys()
    ledger, available = build_available_sample()
    insufficient = build_insufficient_sample()
    gate = build_condition_gate_samples(ledger, available)
    invalidation = build_revision_invalidation_sample()

    checks = [
        _sample_check("reference_available.snapshot.json", available),
        _sample_check("reference_insufficient.snapshot.json", insufficient),
        _sample_check("condition_gate.snapshots.json (missing)",
                      gate["condition_missing"]["snapshot"]),
        _sample_check("condition_gate.snapshots.json (mismatch)",
                      gate["condition_mismatch"]["snapshot"]),
        _sample_check("revision_invalidation.before.snapshot.json",
                      json.loads((OUT / "revision_invalidation.before.snapshot.json").read_text())),
        _sample_check("revision_invalidation.after.snapshot.json",
                      json.loads((OUT / "revision_invalidation.after.snapshot.json").read_text())),
    ]
    expectations = {
        "available_values": available["values"],
        "available_revision": available["revision"],
        "available_as_of_ms": available["as_of_ms"],
        "available_contributing_event_versions": available["metrics"]
        ["concentric_mean_velocity_mps"]["contributions"],
        "available_current_rep_absent": "rep-current" not in json.dumps(available["metrics"]),
        "insufficient_status": insufficient["statuses"],
        "insufficient_reasons": insufficient["reasons"],
        "condition_missing_status": gate["condition_missing"]["status"],
        "condition_mismatch_status": gate["condition_mismatch"]["status"],
        "invalidation_log": {
            "before_value": invalidation["before_value"] if "before_value" in invalidation else None,
        },
    }
    expectations["invalidation_sequence_values"] = [
        item.get("value") for item in invalidation["sequence"] if "value" in item
    ]
    expectations["invalidation_old_snapshot_unchanged"] = invalidation["old_snapshot_unchanged"]
    expectations["invalidation_revisions"] = [
        invalidation["before_revision"], invalidation["after_revision"]
    ]
    all_valid = all(item["record_valid"] for item in checks)
    summary = {
        "all_expected_snapshots_contract_valid": all_valid,
        "checks": checks,
        "expectations": expectations,
        "condition_key_version": condition_doc["version"],
        "synthetic_not_measured": True,
    }
    _write_json("sample_check.json", summary)
    assert all_valid, [item for item in checks if not item["record_valid"]]
    assert available["values"]["concentric_mean_velocity_mps"] == 0.5
    assert available["values"]["elbow_rom_deg"] == 98.0
    assert available["values"]["emg_rms_concentric_uv"] == 108.0
    assert insufficient["statuses"]["concentric_mean_velocity_mps"] == "pending"
    assert insufficient["statuses"]["elbow_rom_deg"] == "unavailable"
    assert gate["condition_missing"]["status"] == "condition_missing"
    assert gate["condition_mismatch"]["status"] == "condition_mismatch"
    assert invalidation["old_snapshot_unchanged"] is True
    assert invalidation["before_revision"] == 1 and invalidation["after_revision"] == 2
    print("A16 round1 samples written to", OUT)
    print("all snapshot records valid:", all_valid)
    print("available values:", available["values"])
    print("insufficient statuses:", insufficient["statuses"])
    print("invalidation values:", expectations["invalidation_sequence_values"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
