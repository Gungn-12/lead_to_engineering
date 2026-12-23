#!/usr/bin/env python3
"""A00-B4-I1: one real saved-prediction session through A08→A09→A00/A10/A11/A05.

This is an integration probe, not a new performance claim.  Candidate
intervals are the saved A08 offline predictions; A09's historical rule is
replayed on them.  Classification and quality use their original LOSO models
on the real raw session, and A11 uses the same raw IMU/FLEX arrays.  It is
therefore explicitly a saved-prediction historical replay, not a causal or
independent-measurement result.
"""

from __future__ import annotations

import collections
import csv
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

import datasets  # noqa: E402
import smartmuscle.acquisition as acquisition  # noqa: E402
from smartmuscle.classification import classify_for_a11, load_classifier_model  # noqa: E402
from smartmuscle.core import validate_record  # noqa: E402
from smartmuscle.emg_quality import (  # noqa: E402
    AutoSegment,
    RawRecording,
    assess_auto_rep,
    load_quality_model,
)
from smartmuscle.phase import resolve_phases, turn_candidates  # noqa: E402
from smartmuscle.pipeline import build_pipeline  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402

OUT = Path(__file__).resolve().parent / "end_to_end_session_audit.json"
SUBJECT = "SIM02"
EXERCISE = "curl"
SET_ID = "a00-b4-probe-SIM02-curl"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _key(row: dict[str, Any]) -> tuple[float, float]:
    return (float(row["start_ms"]), float(row["end_ms"]))


def _candidate(row: dict[str, str], kind: str) -> dict[str, Any]:
    return {
        "id": f"a08-b4-{kind}-{row['pred_index']}",
        "side": "right",
        "kind": kind,
        "start_ms": float(row["start_ms"]),
        "end_ms": float(row["end_ms"]),
        "event_time_ms": float(row["start_ms"]),
        "available_at_ms": float(row["end_ms"]),
        "source_path": f"a08:offline_baseline:{row['mode']}",
        "source_ids": [f"a08:offline_baseline:{row['mode']}"],
        "score": float(row["score"]),
        "complete": row["complete"] == "True",
    }


def _phase_summary(result: Any) -> dict[str, Any]:
    return {
        "status": result.status,
        "reason": result.reason,
        "reasons": list(result.reasons),
        "turn_time_ms": result.turn_time_ms,
        "four_stage_complete": bool(result.four_stage_complete),
        "method": result.method,
        "confidence": result.confidence,
        "phases": [phase.to_dict() for phase in result.phases],
    }


def main() -> int:
    manifest = datasets.build_manifest()
    entry = next(
        row
        for row in manifest.sessions
        if row.subject == SUBJECT and row.exercise == EXERCISE
    )
    labels = datasets.load_rep_labels(manifest)
    session_labels = [row for row in labels if row["session_id"] == entry.session_id]
    session_labels_by_key = {
        (float(row["start_ms"]), float(row["pause_start_ms"])): row
        for row in session_labels
    }
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    emg = np.asarray(loaded.streams["emg"].values, dtype=float)
    imu = np.asarray(loaded.streams["imu"].values, dtype=float)
    flex = np.asarray(loaded.streams["flex"].values, dtype=float)

    # 1. Read one raw session (A02) and check the native arrays used below.
    raw_checks = {
        "session_id": entry.session_id,
        "subject": entry.subject,
        "exercise": entry.exercise,
        "samples": {"emg": len(emg), "imu": int(imu.shape[0]), "flex": len(flex)},
        "shapes": {"emg": list(emg.shape), "imu": list(imu.shape), "flex": list(flex.shape)},
        "rates_hz": {
            "emg": float(loaded.streams["emg"].sample_rate_hz),
            "imu": float(loaded.streams["imu"].sample_rate_hz),
            "flex": float(loaded.streams["flex"].sample_rate_hz),
        },
        "filtered": {
            "emg": bool(loaded.streams["emg"].filtered),
            "imu": bool(loaded.streams["imu"].filtered),
            "flex": bool(loaded.streams["flex"].filtered),
        },
        "start_ms": {
            "emg": float(loaded.streams["emg"].t_session_ms[0]),
            "imu": float(loaded.streams["imu"].t_session_ms[0]),
            "flex": float(loaded.streams["flex"].t_session_ms[0]),
        },
    }
    ok_raw = (
        raw_checks["samples"] == {"emg": 180000, "imu": 36000, "flex": 18000}
        and raw_checks["shapes"]["imu"] == [36000, 9]
        and raw_checks["rates_hz"] == {"emg": 500.0, "imu": 100.0, "flex": 50.0}
        and not any(raw_checks["filtered"].values())
        and all(value == 0.0 for value in raw_checks["start_ms"].values())
    )

    # 2. Candidate step: saved A08 historical predictions for this session.
    a08_path = E / "experiments/A08/historical_predictions.csv"
    a08_rows = _csv(a08_path)
    a08_select = [
        row
        for row in a08_rows
        if row["session_id"] == entry.session_id
        and row["profile"] == "offline_baseline"
        and row["mode"] in ("emg_imu_flex", "flex")
    ]
    main_rows = [row for row in a08_select if row["mode"] == "emg_imu_flex"]
    flex_rows = [row for row in a08_select if row["mode"] == "flex"]
    main_candidates = [_candidate(row, "activity") for row in main_rows]
    flex_candidates = [_candidate(row, "flex_activity") for row in flex_rows]
    candidate_ok = (
        len(main_rows) == 29
        and len(flex_rows) == 30
        and all(row["complete"] == "True" for row in a08_select)
    )

    # 3. A09 historical split/count + A00 RevisionLedger adapter.
    repetition_ledger = RepetitionLedger(
        session_id=entry.session_id, set_id=SET_ID, branch="historical"
    )
    ledger_result = repetition_ledger.ingest_candidates(
        main=main_candidates, flex=flex_candidates
    )
    events = list(ledger_result.events)
    split_children = [event for event in events if event.supersedes]
    split_parent_ids = sorted({parent for event in split_children for parent in event.supersedes})
    split_ok = (
        len(events) == 30
        and ledger_result.counts.completed_roundtrip == 30
        and ledger_result.counts.event_units == 30
        and ledger_result.counts.pending == 0
        and len(split_children) == 2
        and len(split_parent_ids) == 1
        and all(event.split_branch == "historical" for event in split_children)
        and all(event.rest_intervals for event in split_children)
    )
    materialized = _json(E / "experiments/A10/a09_actual_prediction_segments.json")
    materialized_session = next(
        item
        for item in materialized["sessions"]
        if item["subject"] == SUBJECT and item["exercise"] == EXERCISE
    )
    materialized_intervals = sorted(
        (float(item["start_ms"]), float(item["end_ms"]))
        for item in materialized_session["a09_split_segments"]
    )
    ledger_intervals = sorted((float(event.start_ms), float(event.end_ms)) for event in events)
    materialized_equal = ledger_intervals == materialized_intervals
    parent_history = repetition_ledger.history_events(split_parent_ids[0])[-1]
    split_detail = {
        "parent_id": split_parent_ids[0],
        "parent_status": parent_history.status,
        "parent_countable": parent_history.countable,
        "children": [
            {"id": event.id, "start_ms": event.start_ms, "end_ms": event.end_ms}
            for event in split_children
        ],
        "rest_intervals": [list(item) for item in split_children[0].rest_intervals],
    }

    pipeline = build_pipeline()
    revision_results = [
        pipeline.apply_revision(notice.to_dict())
        for notice in repetition_ledger.recompute_notices()
    ]
    pipeline_active = sorted(record.rep_id for record in pipeline.repetition_view(SET_ID))
    a00_adapter_ok = (
        bool(revision_results)
        and all(result.status == "applied" for result in revision_results)
        and pipeline_active == sorted(event.id for event in events)
    )

    # 4. Classification on the A09 leaves using this subject's LOSO models.
    auto_manifest = _json(E / "models/A10/auto_segment/1.0.0/manifest.json")
    fold_id = f"LOSO-{entry.subject}"
    fold_entries = {
        item["mode"]: item
        for item in auto_manifest["entries"]
        if item["fold_id"] == fold_id
    }
    records = [event.to_record() for event in events]
    models = {
        mode: load_classifier_model(E / fold_entries[mode]["card"])
        for mode in ("BP", "SP")
    }
    availability = {"imu_available": True, "mag_valid": True}
    classification = [
        classify_for_a11(record, {"imu": imu}, availability, models)
        for record in records
    ]
    auto_pred_path = E / "experiments/A10/historical_auto_predictions.csv"
    auto_pred = [
        row
        for row in _csv(auto_pred_path)
        if row["subject"] == SUBJECT
        and row["exercise"] == EXERCISE
        and row["detector"] == "三路加FLEX拆分"
    ]
    auto_pred_by_key = {_key(row): row for row in auto_pred}
    class_mismatches = []
    confidence_deltas: list[float] = []
    for event, result in zip(events, classification):
        expected = auto_pred_by_key.get((float(event.start_ms), float(event.end_ms)))
        if expected is None or expected["BP_pred"] != result["predicted_class"]:
            class_mismatches.append(
                {
                    "start_ms": event.start_ms,
                    "end_ms": event.end_ms,
                    "got": result["predicted_class"],
                    "saved": None if expected is None else expected["BP_pred"],
                }
            )
        elif expected is not None:
            confidence_deltas.append(
                abs(float(expected["BP_confidence"]) - float(result["confidence"]))
            )
    class_counts = dict(collections.Counter(result["predicted_class"] for result in classification))
    classification_ok = (
        len(auto_pred) == 30
        and all(result["status"] == "available" for result in classification)
        and all(result["path"] == "imu9_bp" for result in classification)
        and not class_mismatches
        and max(confidence_deltas, default=0.0) <= 1e-12
    )

    # 5. A11 phase on the same A09 leaves and raw session arrays.
    phase_results = []
    phase_status: dict[str, int] = collections.Counter()
    phase_reasons: dict[str, int] = collections.Counter()
    preferred_counts: dict[str, int] = collections.Counter()
    candidate_status_counts: dict[str, int] = collections.Counter()
    phase_turns: list[tuple[float, float, float]] = []
    for record, prediction in zip(records, classification):
        candidates = turn_candidates(record, {"imu": imu, "flex": flex})
        resolved = resolve_phases(
            record, candidates, prediction["predicted_class"], None
        )
        phase_results.append(resolved)
        phase_status[resolved.status] += 1
        phase_reasons[resolved.reason] += 1
        candidate_status_counts[candidates.status] += 1
        preferred = candidates.preferred
        preferred_name = preferred
        preferred_counts[str(preferred_name)] += 1
        phase_turns.append(
            (float(record["start_ms"]), float(record["end_ms"]), float(resolved.turn_time_ms))
        )
    h05_path = E / "experiments/A11/historical_single_turn_predictions.csv"
    h05_rows = [
        row
        for row in _csv(h05_path)
        if row["subject"] == SUBJECT and row["exercise"] == EXERCISE
    ]
    h05_by_key = {_key(row): row for row in h05_rows}
    turn_mismatches = []
    for start, end, turn_ms in phase_turns:
        saved = h05_by_key.get((start, end))
        if saved is None or abs(float(saved["predicted_turn_ms"]) - turn_ms) > 1e-9:
            turn_mismatches.append(
                {
                    "start_ms": start,
                    "end_ms": end,
                    "got": turn_ms,
                    "saved": None if saved is None else float(saved["predicted_turn_ms"]),
                }
            )
    chosen_index = next(
        i
        for i, event in enumerate(events)
        if event.id == split_children[0].id
    )
    chosen_record = records[chosen_index]
    chosen_phase = phase_results[chosen_index]
    chosen_records = chosen_phase.to_a01_records(chosen_record)
    chosen_valid = [validate_record(record).valid for record in chosen_records]
    chosen_saved_h05 = h05_by_key[(float(chosen_record["start_ms"]), float(chosen_record["end_ms"]))]
    phase_ok = (
        len(h05_rows) == 30
        and not turn_mismatches
        and all(result.four_stage_complete is False for result in phase_results)
        and all(chosen_valid)
        and bool(chosen_phase.phases)
        and chosen_phase.phases[0].phase_type == "concentric"
        and chosen_phase.phases[1].phase_type == "eccentric"
        and chosen_phase.phases[0].end_ms == chosen_phase.phases[1].start_ms
    )

    # 6. A05 automatic-boundary quality on the same leaves and raw waveforms.
    quality_manifest = _json(E / "models/A05/auto_segment/1.0.0/manifest.json")
    quality_entry = next(
        item
        for item in quality_manifest["artifacts"]
        if item["fold_id"] == fold_id and item["feature_set"] == 9
    )
    quality_model = load_quality_model(
        E / quality_entry["model_path"].rsplit("/", 1)[0],
        model_filename="model.bin",
        card_filename="auto_model_card.json",
    )
    raw = RawRecording(
        emg_uv=emg,
        emg_start_ms=float(loaded.streams["emg"].t_session_ms[0]),
        accel_m_s2=imu[:, :3],
        accel_start_ms=float(loaded.streams["imu"].t_session_ms[0]),
        flex_adc=flex,
        flex_start_ms=float(loaded.streams["flex"].t_session_ms[0]),
        source_id=str(loaded.streams["emg"].stream_id),
        site="right_upper_arm",
        side="right",
        session_id=entry.session_id,
    )
    quality_results = [
        assess_auto_rep(
            raw,
            AutoSegment(
                segment_id=event.id,
                start_ms=float(event.start_ms),
                end_ms=float(event.end_ms),
                revision=event.revision,
                status=event.status,
                rep_id=event.id,
            ),
            quality_model,
        )
        for event in events
    ]
    a05_pred_path = E / "experiments/A05/batch4/auto_loso_predictions.csv"
    a05_pred = [
        row
        for row in _csv(a05_pred_path)
        if row["feature_set"] == "9"
        and row["subject"] == SUBJECT
        and row["exercise"] == EXERCISE
    ]
    a05_by_key = {_key(row): row for row in a05_pred}
    probability_mismatches = []
    quality_probability_deltas: list[float] = []
    for event, result in zip(events, quality_results):
        saved = a05_by_key.get((float(event.start_ms), float(event.end_ms)))
        if (
            saved is None
            or result.probability is None
            or abs(float(saved["probability"]) - float(result.probability)) > 1e-12
        ):
            probability_mismatches.append(
                {
                    "start_ms": event.start_ms,
                    "end_ms": event.end_ms,
                    "got": result.probability,
                    "saved": None if saved is None else saved["probability"],
                }
            )
        elif saved is not None:
            quality_probability_deltas.append(
                abs(float(saved["probability"]) - float(result.probability))
            )
    quality_status = dict(collections.Counter(result.status for result in quality_results))
    max_i = max(
        range(len(quality_results)),
        key=lambda i: -1.0 if quality_results[i].probability is None else float(quality_results[i].probability),
    )
    flagged = [
        {
            "id": events[i].id,
            "start_ms": events[i].start_ms,
            "end_ms": events[i].end_ms,
            "probability": quality_results[i].probability,
            "status": quality_results[i].status,
            "flag": True,
            "reference_id": a05_by_key[
                (float(events[i].start_ms), float(events[i].end_ms))
            ]["reference_id"],
        }
        for i in range(len(events))
        if a05_by_key.get(
            (float(events[i].start_ms), float(events[i].end_ms)), {}
        ).get("artifact_flag") == "1"
    ]
    quality_ok = (
        len(a05_pred) == 30
        and not probability_mismatches
        and max(quality_probability_deltas, default=0.0) <= 1e-12
        and quality_model.boundary_source == "a09_auto"
        and quality_model.feature_set == 9
    )

    payload = {
        "audit": "A00-B4-I1 one-session raw-data historical integration probe",
        "evidence_class": "saved_A08_prediction_replay_plus_raw_waveform_LOSO_models",
        "not_claims": {
            "online_causal": False,
            "independent_measurement": False,
            "deployment": False,
            "four_stage_validated": False,
        },
        "stages": {
            "raw_A02": {
                "ok": bool(ok_raw),
                "session": entry.session_id,
                "expected": {"emg": 180000, "imu": 36000, "flex": 18000},
                "actual": raw_checks,
            },
            "candidates_A08_saved": {
                "ok": bool(candidate_ok),
                "evidence_level": "saved_prediction_replay_no_retraining",
                "source": str(a08_path.relative_to(E)),
                "source_sha256": _sha(a08_path),
                "main_candidates": len(main_rows),
                "flex_candidates": len(flex_rows),
            },
            "split_count_A09": {
                "ok": bool(split_ok and materialized_equal),
                "branch": "historical",
                "counts": ledger_result.counts.to_dict(),
                "leaf_count": len(events),
                "reference_count": len(session_labels),
                "reference_flag_count": sum(1 for row in session_labels if row["flag"]),
                "materialized_intervals_equal": bool(materialized_equal),
                "materialized_source": "experiments/A10/a09_actual_prediction_segments.json",
                "split_detail": split_detail,
            },
            "A00_revision_adapter": {
                "ok": bool(a00_adapter_ok),
                "notices_applied": len(revision_results),
                "statuses": [result.status for result in revision_results],
                "active_count": len(pipeline_active),
                "uses_real_A09_to_dict": True,
                "note": "A00-B4 adapter accepts set_revision/affected_ids, empty creates, retraction and late re-split.",
            },
            "classification_A10": {
                "ok": bool(classification_ok),
                "evidence_class": "raw_waveform_retrained_loso_on_saved_prediction_boundaries",
                "fold_id": fold_id,
                "predicted_counts": class_counts,
                "mismatches_vs_saved_9310_row_file": len(class_mismatches),
                "max_abs_confidence_delta": max(confidence_deltas, default=0.0),
                "statuses": dict(collections.Counter(result["status"] for result in classification)),
                "paths": dict(collections.Counter(result["path"] for result in classification)),
            },
            "phase_A11": {
                "ok": bool(phase_ok),
                "evidence_class": "saved_prediction_select_plus_raw_waveform_offline_recomputation",
                "status_counts": dict(phase_status),
                "reason_counts": dict(phase_reasons),
                "candidate_status_counts": dict(candidate_status_counts),
                "preferred_counts": dict(preferred_counts),
                "mismatches_vs_saved_H05_prediction_file": len(turn_mismatches),
                "four_stage_complete_count": sum(
                    result.four_stage_complete for result in phase_results
                ),
                "chosen_phase": _phase_summary(chosen_phase),
                "chosen_saved_H05": chosen_saved_h05,
                "chosen_a01_phase_records_valid": chosen_valid,
            },
            "quality_A05_auto": {
                "ok": bool(quality_ok),
                "evidence_class": "raw_waveform_retrained_loso_with_saved_A09_automatic_boundaries",
                "boundary_source": quality_model.boundary_source,
                "feature_set": quality_model.feature_set,
                "model_id": quality_model.model_id,
                "status_counts": quality_status,
                "probability_mismatches": len(probability_mismatches),
                "max_abs_probability_delta": max(quality_probability_deltas, default=0.0),
                "highest_probability": {
                    "id": events[max_i].id,
                    "start_ms": events[max_i].start_ms,
                    "end_ms": events[max_i].end_ms,
                    "probability": quality_results[max_i].probability,
                    "status": quality_results[max_i].status,
                },
                "flagged_results": flagged,
                "given_segment_ap_reused": False,
            },
        },
    }
    payload["all_ok"] = all(stage["ok"] for stage in payload["stages"].values())
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str)
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"all_ok": payload["all_ok"],
                      "stage_ok": {key: value["ok"] for key, value in payload["stages"].items()}},
                     ensure_ascii=False))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
