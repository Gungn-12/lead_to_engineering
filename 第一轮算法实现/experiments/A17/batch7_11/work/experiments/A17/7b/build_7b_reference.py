#!/usr/bin/env python3
"""A17 7B · build the fixed raw SMB1 stream and the Python end-to-end reference.

The stream is synthetic (no human data): the first 55 bins are the A00-B7-PREP-1
A08 causal vector quantised to SMB1 raw integers (50 EMG / 10 IMU / 5 FLEX per
100 ms block); 20 additional rest-like bins (seed 2026122101) let the emg_imu
detector confirm hysteresis exit (candidate [5000,5700) ms, complete=True).

Pipeline (all real local upstream modules, read-only):
  SMB1 line -> A02 decode_block -> A02 IngestState.push_block
            -> A08 DetectorState.push_samples (real deployment_full emg_imu)
            -> candidate -> A09 RepetitionLedger (ingest/duplicate/revision)
            -> A11 turn_candidates + resolve_phases
Also records A08 route_paths cases for the FLEX calibration gate.

Writes only under experiments/A17/7b/.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[3]
OUT = E / "experiments/A17/7b"
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
if str(E / "tests/unit/A02") not in sys.path:
    sys.path.insert(0, str(E / "tests/unit/A02"))

from _smb1_fixture import pack_block, line_of  # noqa: E402
from smartmuscle.acquisition.protocol import (  # noqa: E402
    EMG_SCALE_UV_PER_LSB,
    ACCEL_SCALE_M_S2_PER_LSB,
    GYRO_SCALE_RAD_S_PER_LSB,
    MAG_SCALE_UT_PER_LSB,
    decode_block,
)
from smartmuscle.acquisition.state import IngestState  # noqa: E402
from smartmuscle.acquisition.clock import ClockFit  # noqa: E402
from smartmuscle.detection import (  # noqa: E402
    DetectorState,
    load_detector_model,
)
from smartmuscle.detection.routing import route_paths  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402
from smartmuscle.phase import resolve_phases, turn_candidates  # noqa: E402

STREAM_PATH = OUT / "fixed_smb1_stream_7b.v1.json"
REF_PATH = OUT / "python_reference_7b.v1.json"

SESSION_ID = "a17-7b-demo"
SET_ID = "set-1"
DEVICE_ID = "device:0"
SOURCE_IDS = ["arm-ring-1"]
REST_SEED = 2026122101
N_EXTRA = 20
MODE = "emg_imu"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_json(obj) -> str:
    return sha256_bytes(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def build_stream() -> dict:
    fixed = json.loads((E / "experiments/A00/batch7_prepare/fixed_replay_input.v1.json").read_text(encoding="utf-8"))
    block = fixed["a08_causal_streaming"]
    emg = np.asarray(block["emg"], dtype=np.float64)
    imu = np.asarray(block["imu"], dtype=np.float64).reshape(550, 9)
    flex = np.asarray(block["flex"], dtype=np.float64)
    rest_ref = json.loads((E / "experiments/A00/batch7_prepare/python_expected_outputs.v1.json").read_text(encoding="utf-8"))[
        "nodes"
    ]["a08_causal_streaming"]["rest_reference"]
    rest_acc = np.asarray(rest_ref["imu_accel_median_m_s2"], dtype=np.float64)

    rng = np.random.default_rng(REST_SEED)
    e_extra = rng.normal(0.0, 8.0, N_EXTRA * 50)
    i_extra = np.zeros((N_EXTRA * 10, 9), dtype=np.float64)
    i_extra[:, 0:3] = rest_acc + rng.normal(0.0, 0.01, (N_EXTRA * 10, 3))
    i_extra[:, 3:6] = rng.normal(0.0, 0.02, (N_EXTRA * 10, 3))
    i_extra[:, 6:9] = rng.normal(0.0, 0.05, (N_EXTRA * 10, 3))
    f_extra = 1001.82 + rng.normal(0.0, 2.0, N_EXTRA * 5)
    emg_all = np.concatenate([emg, e_extra])
    imu_all = np.concatenate([imu, i_extra])
    flex_all = np.concatenate([flex, f_extra])
    n_bins = 55 + N_EXTRA
    lines: list[str] = []
    quantized_counts = {"emg": 0, "imu": 0, "flex": 0}
    for i in range(n_bins):
        er = np.rint(emg_all[i * 50 : (i + 1) * 50] / EMG_SCALE_UV_PER_LSB).astype(np.int32).tolist()
        acc = np.rint(imu_all[i * 10 : (i + 1) * 10, :3] / ACCEL_SCALE_M_S2_PER_LSB).astype(np.int32)
        gyr = np.rint(imu_all[i * 10 : (i + 1) * 10, 3:6] / GYRO_SCALE_RAD_S_PER_LSB).astype(np.int32)
        mag = np.rint(imu_all[i * 10 : (i + 1) * 10, 6:9] / MAG_SCALE_UT_PER_LSB).astype(np.int32)
        ir = np.concatenate([acc, gyr, mag], axis=1).reshape(-1).tolist()
        fr = np.rint(flex_all[i * 5 : (i + 1) * 5]).astype(np.int32).tolist()
        quantized_counts["emg"] += len(er)
        quantized_counts["imu"] += len(ir)
        quantized_counts["flex"] += len(fr)
        blob = pack_block(
            t0_us=i * 100000,
            emg_seq=i * 50,
            imu_seq=i * 10,
            flex_seq=i * 5,
            emg_count=50,
            imu_count=10,
            flex_count=5,
            flags=1 | 2 | 4 | 8,
            emg_raw=er,
            imu_raw=ir,
            flex_raw=fr,
        )
        lines.append(line_of(blob))

    doc = {
        "schema_version": "a17.7b.fixed_smb1_stream.v1",
        "owner": "A17",
        "delivery_version": "A17-B7B-R1",
        "purpose": (
            "synthetic raw SMB1 end-to-end replay for 7B: 55 A00-B7-PREP-1 A08 causal bins "
            "(quantised from the fixed float vector to SMB1 integer LD) + 20 deterministic rest-like bins"
        ),
        "synthetic": True,
        "not_real_human_data": True,
        "session_id": SESSION_ID,
        "set_id": SET_ID,
        "device_id": DEVICE_ID,
        "source_ids": SOURCE_IDS,
        "mode": MODE,
        "n_bins": n_bins,
        "bin_ms": 100.0,
        "samples_per_bin": {"emg": 50, "imu": 10, "flex": 5},
        "block_t0_us": "i * 100000",
        "seq": {"emg": "i*50", "imu": "i*10", "flex": "i*5"},
        "flags": 15,
        "imu_axes": 9,
        "rest_seed": REST_SEED,
        "n_extra_rest_bins": N_EXTRA,
        "generator": (
            "bins 0..54: A00 fixed a08_causal_streaming values quantised with np.rint / SMB1 scale; "
            "bins 55..74: numpy default_rng(2026122101): emg N(0,8uV), accel=rest_accel+N(0,0.01), "
            "gyro=N(0,0.02), mag=N(0,0.05), flex=1001.82+N(0,2)"
        ),
        "arrival_ms_rule": "arrival_ms = (i+1)*100 => available_at_ms == coverage right for this replay",
        "lines": lines,
        "quantized_counts": quantized_counts,
    }
    doc["sha256"] = sha256_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    STREAM_PATH.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return doc


def _values_digest(values) -> str:
    return sha256_bytes(np.asarray(values, dtype="<f8").tobytes())


def _raw_digest(raw, dtype: str) -> str:
    return sha256_bytes(np.asarray(raw, dtype=dtype).tobytes())


def build_reference(stream: dict) -> dict:
    lines = stream["lines"]
    decoded = [decode_block(line) for line in lines]
    n = len(decoded)

    decode_summaries = []
    channel_hashes = []
    for b in decoded:
        s = b.summary()
        # dataclass summary does not include version/ime axes? it does include imu_axes etc.
        s["version"] = b.version
        s["reserved"] = b.reserved
        decode_summaries.append(s)
        channel_hashes.append(
            {
                "emg": {
                    "values_sha256_f64le": _values_digest(b.channels["emg"].values),
                    "raw_sha256_i32": _raw_digest(b.channels["emg"].raw, "<i4"),
                },
                "imu": {
                    "values_sha256_f64le": _values_digest(b.channels["imu"].values),
                    "raw_sha256_i16": _raw_digest(b.channels["imu"].raw, "<i2"),
                },
                "flex": {
                    "values_sha256_f64le": _values_digest(b.channels["flex"].values),
                    "raw_sha256_i32": _raw_digest(b.channels["flex"].raw, "<i4"),
                },
            }
        )

    model = load_detector_model(E / f"models/A08/causal_streaming/1.0.0/deployment_full/{MODE}")
    ing = IngestState(session_id=SESSION_ID, device_id=DEVICE_ID, clock=ClockFit.identity())
    det = DetectorState(
        mode=MODE,
        model=model,
        session_id=SESSION_ID,
        warmup_bins=50,
        source_ids=tuple(SOURCE_IDS),
    )
    ingest_steps = []
    detector_steps = []
    boxes = []
    candidates = []
    for i, b in enumerate(decoded):
        arrival = float((i + 1) * 100)
        pr = ing.push_block(b, arrival_ms=arrival)
        out = det.push_samples(pr)
        boxes.extend(x.to_dict() for x in out.boxes)
        candidates.extend(x.to_dict() for x in out.candidates)
        pw = ing.path_watermark(("emg", "imu"))
        pw_all = ing.path_watermark(("emg", "imu", "flex"))
        ingest_steps.append(
            {
                "step": i,
                "status": pr.status,
                "accepted": [
                    {
                        "channel": c.channel,
                        "seq_start": c.seq_start,
                        "sample_count": c.sample_count,
                        "sample_index_start": c.sample_index_start,
                        "t0_us": c.t0_us,
                        "t_session_ms_first": float(c.t_session_ms[0]),
                        "t_session_ms_last": float(c.t_session_ms[-1]),
                        "coverage_right_ms": c.coverage_right_ms,
                        "available_at_ms": c.available_at_ms,
                        "continuity_id": c.continuity_id,
                    }
                    for c in pr.accepted
                ],
                "coverage_right_ms": {ch: (ing.current_coverage(ch).coverage_right_ms if ing.current_coverage(ch) else None) for ch in ("emg", "imu", "flex")},
                "coverage_available_at_ms": {ch: (ing.current_coverage(ch).available_at_ms if ing.current_coverage(ch) else None) for ch in ("emg", "imu", "flex")},
                "path_watermark_emg_imu": None if pw is None else pw.watermark_ms,
                "path_watermark_available_emg_imu": None if pw is None else pw.available_at_ms,
                "path_watermark_emg_imu_flex": None if pw_all is None else pw_all.watermark_ms,
                "gaps": [g.to_dict() for g in pr.gaps],
                "diagnostics": list(pr.diagnostics),
            }
        )
        detector_steps.append(
            {
                "step": i,
                "state": out.state,
                "watermark_ms": out.watermark_ms,
                "available_at_ms": out.available_at_ms,
                "n_boxes": len(out.boxes),
                "n_candidates": len(out.candidates),
                "boxes": [x.to_dict() for x in out.boxes],
                "candidates": [x.to_dict() for x in out.candidates],
            }
        )

    flushed = det.flush()
    flush_dict = {
        "duplicate": flushed.duplicate,
        "flushed": flushed.flushed,
        "complete": flushed.complete,
        "coverage_complete": flushed.coverage_complete,
        "state": flushed.state,
        "mode": flushed.mode,
        "watermark_ms": flushed.watermark_ms,
        "available_at_ms": flushed.available_at_ms,
        "boxes": [x.to_dict() for x in flushed.boxes],
        "candidates": [x.to_dict() for x in flushed.candidates],
        "pending": flushed.pending,
        "diagnostics": list(flushed.diagnostics),
        "reset": flushed.reset,
        "accepted": flushed.accepted,
    }
    candidates.extend(x.to_dict() for x in flushed.candidates)
    boxes.extend(x.to_dict() for x in flushed.boxes)
    snap = det.snapshot()
    final_snapshot = {
        "mode": snap["mode"],
        "profile": snap["profile"],
        "session_id": snap["session_id"],
        "segment_id": snap["segment_id"],
        "machine_state": snap["machine_state"],
        "watermark_ms": snap["watermark_ms"],
        "available_at_ms": snap["available_at_ms"],
        "next_box_index": snap["next_box_index"],
        "last_closed_box_index": snap["last_closed_box_index"],
        "rest_ready": snap["rest_ready"],
        "rest_reference": snap["rest_reference"],
        "coverage": snap["coverage"],
        "coverage_available": snap["coverage_available"],
        "flushed": snap["flushed"],
        "has_partial_samples": snap["has_partial_samples"],
        "candidate_seq": snap["candidate_seq"],
    }

    # ------------------------------------------------------------------ A09
    cand = candidates[0]
    ledger = RepetitionLedger(session_id=SESSION_ID, set_id=SET_ID)
    r1 = ledger.ingest_candidates(main=[cand], evidence=[])

    def event_view(res):
        return [
            {
                k: e.to_dict()[k]
                for k in (
                    "id", "revision", "session_id", "set_id", "ordinal", "start_ms", "end_ms",
                    "side", "status", "countable", "count_class", "reason", "source_ids",
                    "candidate_ids", "evidence_ids", "supersedes", "replaced_by", "split_from",
                    "rest_intervals", "split_branch", "split_decision", "flags", "handoff",
                    "available_at_ms", "revision_time_ms", "event_time_ms",
                )
            }
            for e in res.events
        ]

    r_dup = ledger.ingest_candidates(main=[cand], evidence=[])
    cand_v2 = copy.deepcopy(cand)
    cand_v2["revision"] = 2
    cand_v2["end_ms"] = 5650.0
    cand_v2["n_bins"] = 6
    cand_v2["available_at_ms"] = 5850.0
    r_rev = ledger.ingest_candidates(main=[cand_v2], evidence=[])
    history = [
        {
            k: e.to_dict()[k]
            for k in ("id", "revision", "start_ms", "end_ms", "status", "countable", "count_class", "reason", "available_at_ms", "revision_time_ms")
        }
        for e in ledger.history_events(r1.events[0].id)
    ]

    # conflict: same id+revision 2 but different payload
    cand_conflict = copy.deepcopy(cand_v2)
    cand_conflict["end_ms"] = 5600.0
    conflict_error = None
    try:
        ledger.ingest_candidates(main=[cand_conflict], evidence=[])
    except Exception as exc:  # noqa: BLE001
        conflict_error = {"type": type(exc).__name__, "code": getattr(exc, "code", None), "message": str(exc)}
    # order: an older revision (1) with a different payload after revision 2
    cand_old = copy.deepcopy(cand)
    cand_old["end_ms"] = 5600.0
    order_error = None
    try:
        ledger.ingest_candidates(main=[cand_old], evidence=[])
    except Exception as exc:  # noqa: BLE001
        order_error = {"type": type(exc).__name__, "code": getattr(exc, "code", None), "message": str(exc)}

    a09 = {
        "first_ingest": {
            "changed": bool(r1.changed),
            "counts": r1.counts.to_dict(),
            "events": event_view(r1),
            "accepted_candidate_ids": list(r1.accepted_candidate_ids),
            "duplicate_candidate_ids": list(r1.duplicate_candidate_ids),
            "new_notices": [n.to_dict() for n in r1.new_notices],
        },
        "duplicate_ingest": {
            "changed": bool(r_dup.changed),
            "accepted_candidate_ids": list(r_dup.accepted_candidate_ids),
            "duplicate_candidate_ids": list(r_dup.duplicate_candidate_ids),
            "counts": r_dup.counts.to_dict(),
            "revision": int(r_dup.events[0].revision),
        },
        "revision2_ingest": {
            "changed": bool(r_rev.changed),
            "accepted_candidate_ids": list(r_rev.accepted_candidate_ids),
            "events": event_view(r_rev),
            "counts": r_rev.counts.to_dict(),
            "n_new_notices": len(r_rev.new_notices),
        },
        "history": history,
        "conflict_error": conflict_error,
        "order_error": order_error,
        "revision2_candidate": cand_v2,
        "conflict_candidate": cand_conflict,
        "order_candidate": cand_old,
    }

    # ------------------------------------------------------------------ A11
    rep = r1.events[0].to_dict()
    emg_all = []
    imu_all = []
    flex_all = []
    for b in decoded:
        emg_all.extend(b.channels["emg"].values)
        imu_all.extend(b.channels["imu"].values)
        flex_all.extend(b.channels["flex"].values)
    imu_arr = np.asarray(imu_all, dtype=np.float64).reshape(-1, 9)
    signals = {"imu": imu_arr, "flex": np.asarray(flex_all, dtype=np.float64)}
    tc = turn_candidates(rep, signals, strategy="historical")
    phase = resolve_phases(rep, tc, None, None)
    a11 = {
        "rep": rep,
        "turn_candidates": tc.to_dict(),
        "phase_resolution": phase.to_dict(),
    }

    # ------------------------------------------------------------------ routing
    from smartmuscle.calibration import Calibration

    routing_cases = []
    c02 = json.loads((E / "experiments/A04/samples/02_three_trials.json").read_text(encoding="utf-8"))
    c05 = json.loads((E / "experiments/A04/samples/05_flex_uncalibrated.json").read_text(encoding="utf-8"))
    gates = [
        ("no_calibration", None),
        ("a04_02_three_trials", Calibration.from_dict(c02["expected"]["record"]).flex_gate()),
        ("a04_05_uncalibrated", Calibration.from_dict(c05["expected"]["record"]).flex_gate()),
    ]
    avails = [
        ("emg_imu_flex", ["emg", "imu", "flex"]),
        ("emg_imu", ["emg", "imu"]),
    ]
    for gname, gate in gates:
        for avail_name, avail in avails:
            if gate is None:
                dec = route_paths(None, available_modalities=avail)
            else:
                dec = route_paths({"flex_gate": gate}, available_modalities=avail)
            routing_cases.append(
                {
                    "id": f"{gname}__{avail_name}",
                    "gate": gate,
                    "available_modalities": avail,
                    "expected": dec.to_dict(),
                }
            )

    ref = {
        "schema_version": "a17.7b.python_reference.v1",
        "owner": "A17",
        "delivery_version": "A17-B7B-R1",
        "stream_sha256": stream["sha256"],
        "session_id": SESSION_ID,
        "set_id": SET_ID,
        "mode": MODE,
        "n_bins": n,
        "decode": {
            "summaries": decode_summaries,
            "channel_hashes": channel_hashes,
        },
        "ingest": {"steps": ingest_steps},
        "detector": {
            "mode": MODE,
            "model_id": model.model_id,
            "steps": detector_steps,
            "boxes": boxes,
            "candidates": candidates,
            "flush": flush_dict,
            "final_snapshot": final_snapshot,
        },
        "a09": a09,
        "a11": a11,
        "routing": routing_cases,
    }
    return ref


def main() -> int:
    stream = build_stream()
    ref = build_reference(stream)
    REF_PATH.write_text(json.dumps(ref, ensure_ascii=False, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "stream_lines": len(stream["lines"]),
                "stream_sha256": stream["sha256"],
                "n_boxes": len(ref["detector"]["boxes"]),
                "n_candidates": len(ref["detector"]["candidates"]),
                "candidate_sample": {
                    k: ref["detector"]["candidates"][0][k]
                    for k in ("candidate_id", "start_ms", "end_ms", "status", "complete", "reason", "score", "available_at_ms", "onset_available_at_ms", "n_bins")
                },
                "a09_counts": ref["a09"]["first_ingest"]["counts"],
                "a11_phase": {
                    "status": ref["a11"]["phase_resolution"]["status"],
                    "turn_time_ms": ref["a11"]["phase_resolution"].get("turn_time_ms"),
                    "phases": [(p["phase_type"], p["start_ms"], p["end_ms"]) for p in ref["a11"]["phase_resolution"]["phases"]],
                },
            },
            ensure_ascii=False,
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
