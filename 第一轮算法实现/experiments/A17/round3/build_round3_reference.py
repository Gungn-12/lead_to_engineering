#!/usr/bin/env python3
"""A17 round-3 · one fixed 7B SMB1 stream through decode → candidate → A10 class →
A09 revision → A11 historical phase → A16 feedback/prompt; Python reference."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.acquisition import decode_block  # noqa: E402
from smartmuscle.emg_features.whole_session import whole_session_features  # noqa: E402
from smartmuscle.classification import classify_rep, load_classifier_model  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402
from smartmuscle.phase import turn_candidates, resolve_phases  # noqa: E402
from smartmuscle.coaching import decide_feedback  # noqa: E402


def py(o):
    return json.loads(json.dumps(o, ensure_ascii=False, default=str))


def main() -> int:
    stream = json.loads((E / "experiments/A17/7b/fixed_smb1_stream_7b.v1.json").read_text(encoding="utf-8"))
    py7b = json.loads((E / "experiments/A17/7b/python_reference_7b.v1.json").read_text(encoding="utf-8"))
    r2 = json.loads((E / "experiments/A17/round2/round2_inputs.v1.json").read_text(encoding="utf-8"))
    lines = stream["lines"]
    blocks = [decode_block(l) for l in lines]
    emg = np.concatenate([np.asarray(b.channels["emg"].values, dtype=float) for b in blocks])
    imu = np.concatenate([np.asarray(b.channels["imu"].values, dtype=float).reshape(-1, 9) for b in blocks])
    flex = np.concatenate([np.asarray(b.channels["flex"].values, dtype=float) for b in blocks])

    cand = copy.deepcopy(py7b["detector"]["candidates"][0])
    rep_whole = {"start_ms": cand["start_ms"], "end_ms": cand["end_ms"], "rep_id": cand["candidate_id"],
                 "set_id": stream["set_id"], "session_id": stream["session_id"]}
    feats = whole_session_features(rep_whole, {"emg": emg, "flex": flex})
    model = load_classifier_model("models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json")
    cls = classify_rep(rep_whole, {"emg": emg, "flex": flex},
                       {"imu_available": False, "emg_available": True, "flex_available": True,
                        "flex_calibrated": True, "emg_artifact": False},
                       {"EMG_FLEX_WS": model})

    # A09 ledger trace: main rev1 -> rev2 (same candidate id, as provided by round2 fixture)
    a09_in = r2["a09"]
    main_cand = a09_in["main_candidate"]
    rev2 = a09_in["rev2"]
    ledger = RepetitionLedger(session_id=stream["session_id"], set_id=stream["set_id"])
    r1 = ledger.ingest_candidates(main=[main_cand])
    r2res = ledger.ingest_candidates(main=[rev2])
    ev1 = r1.events[0].to_dict()
    ev2 = ledger.active_reps().events[0].to_dict()
    ledger_proj = lambda ev: {k: ev[k] for k in ("id", "revision", "session_id", "set_id", "ordinal", "start_ms", "end_ms",
                                                  "side", "status", "countable", "count_class", "candidate_ids")}

    # A11 historical on the revision-2 event interval, with the same full-session signals
    rep_a11 = {"id": ev2["id"], "session_id": ev2["session_id"], "set_id": ev2["set_id"],
               "revision": ev2["revision"], "start_ms": ev2["start_ms"], "end_ms": ev2["end_ms"],
               "source_ids": ev2["source_ids"]}
    turn = turn_candidates(rep_a11, {"imu": imu, "flex": flex})
    res = resolve_phases(rep_a11, turn, None, None)

    # A16 prompt on the same A09 event (synthetic ROM evidence; explicitly labelled test fixture)
    feedback_rep = {"rep_id": ev2["id"], "revision": ev2["revision"], "session_id": ev2["session_id"],
                    "set_id": ev2["set_id"], "ordinal": ev2["ordinal"], "decision_time_ms": int(ev2["available_at_ms"])}
    evidence = {"evidence_id": "chain-rom-e", "kind": "rom_assessment", "status": "available",
                "quality": 0.9, "available_at_ms": 5800, "rep_id": ev2["id"],
                "payload": {"rom_class": "below_target"}}
    decision = decide_feedback(feedback_rep, [evidence], [])

    inputs = {
        "schema_version": "a17.round3.inputs.v1",
        "delivery_version": "A17-B7-ROUND3-R1",
        "stream_path": "experiments/A17/7b/fixed_smb1_stream_7b.v1.json",
        "stream_sha256": stream["sha256"],
        "n_lines": len(lines),
        "a10_model": "models/bundles/a10_emg_flex_ws_full",
        "rev2": rev2,
        "feedback_rep": feedback_rep,
        "feedback_evidence": evidence,
        "a09_ledger": {"session_id": stream["session_id"], "set_id": stream["set_id"]},
        "note": "one fixed 7B synthetic stream. feedback_evidence is a synthetic A16 evidence fixture for wiring only, not a measured ROM result.",
    }
    (OUT / "round3_inputs.v1.json").write_text(json.dumps(inputs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    reference = {
        "schema_version": "a17.round3.python_reference.v1",
        "owner": "A17", "delivery_version": "A17-B7-ROUND3-R1",
        "versions": {"contract": "1.0.0", "a09": "A09-B7-R1", "a11": "A11-B5-R1", "a16": "A16-B7FIX-R1",
                     "a10": "A10-B5-R1", "a07": "A07-B5-R1"},
        "decode": {"n_lines": len(lines), "n_decoded": len(blocks), "n_emg": int(emg.size), "n_imu": int(imu.shape[0]),
                   "n_flex": int(flex.size)},
        "candidate": cand,
        "whole_session": {
            "status": "available", "values": py(feats.get("values")), "names": py(feats.get("names")),
            "units": py(feats.get("units")), "n_windows": cls.diagnostics.get("feature", {}).get("welch_n_windows"),
            "window_start_ms": cls.diagnostics.get("feature", {}).get("welch_window_start_ms"),
            "feature_version": feats.get("feature_version"),
        },
        "classification": {
            "status": cls.status, "reason": cls.reason, "predicted_class": cls.predicted_class,
            "probabilities": dict(cls.probabilities), "class_order": list(cls.class_order),
            "confidence": cls.confidence, "feature_version": cls.feature_version,
            "model_id": cls.model_id, "model_version": cls.model_version,
        },
        "a09": {"rev1": ledger_proj(ev1), "rev2": ledger_proj(ev2),
                 "counts": {"completed_roundtrip": r2res.counts.completed_roundtrip, "event_units": r2res.counts.event_units}},
        "a11": {"turn_candidates": py(turn.to_dict()), "resolution": py(res.to_dict())},
        "feedback": {"decision": py(decision.to_dict())},
    }
    (OUT / "python_reference_round3.v1.json").write_text(json.dumps(reference, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"whole_status": feats.get("status"), "pred": cls.predicted_class,
                      "class_conf": cls.confidence, "a11_preferred": turn.preferred, "a11_turn": res.turn_time_ms,
                      "feedback": decision.status, "selected": decision.selected,
                      "feedback_id": decision.feedback["id"] if decision.feedback else None}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
