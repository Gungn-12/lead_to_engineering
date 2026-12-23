#!/usr/bin/env python3
"""A17 7B · LOCAL-INJECTION consistency checks (NOT raw-packet end-to-end).

Inputs are the candidate(s) produced by the JS ShadowSession from the raw SMB1
fixed stream (node_7b_replay_result.json) - i.e. an intermediate is injected
into Python A09/A11.  Demonstrates the downstream is consistent with the
raw-stream Python reference, but can only prove local consistency; it is NOT
an end-to-end JS A09/A11 port and does not enable takeover.

Writes experiments/A17/7b/local_injection_7b_result.json.
"""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[3]
OUT = E / "experiments/A17/7b"
EVIDENCE_DIR = (E / os.environ["A17_EVIDENCE_DIR"]).resolve() if os.environ.get("A17_EVIDENCE_DIR") else OUT
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.repetitions import RepetitionLedger  # noqa: E402
from smartmuscle.phase import turn_candidates, resolve_phases  # noqa: E402
from smartmuscle.acquisition.protocol import decode_block  # noqa: E402

EVENT_KEYS = (
    "id", "revision", "session_id", "set_id", "ordinal", "start_ms", "end_ms",
    "side", "status", "countable", "count_class", "reason", "source_ids",
    "candidate_ids", "evidence_ids", "supersedes", "replaced_by", "split_from",
    "rest_intervals", "split_branch", "split_decision", "flags", "handoff",
    "available_at_ms", "revision_time_ms", "event_time_ms",
)


def event_view(events):
    return [{k: e.to_dict()[k] for k in EVENT_KEYS} for e in events]


def main() -> int:
    ref = json.loads((OUT / "python_reference_7b.v1.json").read_text(encoding="utf-8"))
    node = json.loads((EVIDENCE_DIR / "node_7b_replay_result.json").read_text(encoding="utf-8"))
    stream = json.loads((OUT / "fixed_smb1_stream_7b.v1.json").read_text(encoding="utf-8"))

    js_candidates = []
    for step in node["steps"]:
        js_candidates.extend(step["candidates"])
    js_candidates.extend(node["final"].get("candidates", []))
    checks = []

    def add(cid, ok, detail=None):
        checks.append({"id": cid, "ok": bool(ok), "detail": detail})

    add(
        "injected_js_candidate_equals_python_raw_candidate",
        js_candidates == ref["detector"]["candidates"],
        {"n_js": len(js_candidates), "n_py": len(ref["detector"]["candidates"])},
    )
    cand = js_candidates[0]
    ledger = RepetitionLedger(session_id=stream["session_id"], set_id=stream["set_id"])

    r1 = ledger.ingest_candidates(main=[cand], evidence=[])
    exp1 = ref["a09"]["first_ingest"]
    add("a09.first.changed", bool(r1.changed) == exp1["changed"])
    add("a09.first.counts", r1.counts.to_dict() == exp1["counts"])
    add("a09.first.events", event_view(r1.events) == exp1["events"])
    add("a09.first.accepted_ids", list(r1.accepted_candidate_ids) == exp1["accepted_candidate_ids"])

    r2 = ledger.ingest_candidates(main=[cand], evidence=[])
    exp2 = ref["a09"]["duplicate_ingest"]
    add("a09.duplicate.changed", bool(r2.changed) == exp2["changed"])
    add("a09.duplicate.ids", list(r2.duplicate_candidate_ids) == exp2["duplicate_candidate_ids"])
    add("a09.duplicate.counts", r2.counts.to_dict() == exp2["counts"])
    add("a09.duplicate.revision", int(r2.events[0].revision) == exp2["revision"])

    r3 = ledger.ingest_candidates(main=[ref["a09"]["revision2_candidate"]], evidence=[])
    exp3 = ref["a09"]["revision2_ingest"]
    add("a09.revision2.changed", bool(r3.changed) == exp3["changed"])
    add("a09.revision2.counts", r3.counts.to_dict() == exp3["counts"])
    add("a09.revision2.events", event_view(r3.events) == exp3["events"])

    def error_of(fn):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            return {"type": type(exc).__name__, "code": getattr(exc, "code", None)}
        return None

    conflict = error_of(lambda: ledger.ingest_candidates(main=[ref["a09"]["conflict_candidate"]], evidence=[]))
    add("a09.conflict_error", conflict == {k: ref["a09"]["conflict_error"][k] for k in ("type", "code")}, conflict)
    order = error_of(lambda: ledger.ingest_candidates(main=[ref["a09"]["order_candidate"]], evidence=[]))
    add("a09.order_error", order == {k: ref["a09"]["order_error"][k] for k in ("type", "code")}, order)

    hist = [
        {k: e.to_dict()[k] for k in ("id", "revision", "start_ms", "end_ms", "status", "countable", "count_class", "reason", "available_at_ms", "revision_time_ms")}
        for e in ledger.history_events(r1.events[0].id)
    ]
    add("a09.history_revisions", hist == ref["a09"]["history"], [h["revision"] for h in hist])

    # A11 with the injected JS candidate event + signals decoded from the raw stream
    rep = r1.events[0].to_dict()
    decoded = [decode_block(line) for line in stream["lines"]]
    imu_all, flex_all = [], []
    for b in decoded:
        imu_all.extend(b.channels["imu"].values)
        flex_all.extend(b.channels["flex"].values)
    signals = {"imu": np.asarray(imu_all, dtype=np.float64).reshape(-1, 9), "flex": np.asarray(flex_all, dtype=np.float64)}
    tc = turn_candidates(rep, signals, strategy="historical")
    phase = resolve_phases(rep, tc, None, None)
    exp11 = ref["a11"]
    add("a11.turn_candidates_equal_python_reference", tc.to_dict() == exp11["turn_candidates"])
    add("a11.phase_resolution_equal_python_reference", phase.to_dict() == exp11["phase_resolution"])
    add(
        "a11.phase_boundaries",
        [(p["phase_type"], p["start_ms"], p["end_ms"]) for p in phase.to_dict()["phases"]]
        == [("concentric", 5000.0, 5560.0), ("eccentric", 5560.0, 5700.0)],
    )

    failed = [c for c in checks if not c["ok"]]
    out = {
        "schema_version": "a17.7b.local_injection.v1",
        "owner": "A17",
        "method": "INJECTED_INTERMEDIATE_LOCAL_ONLY",
        "not_end_to_end": True,
        "caveat": (
            "candidate(s) from the JS shadow replay were injected into Python A09/A11; "
            "this proves only downstream local consistency. A09/A11 are NOT ported to JS "
            "and this does NOT enable takeover."
        ),
        "inputs": {
            "node_7b_replay_result": "experiments/A17/7b/node_7b_replay_result.json",
            "python_reference_7b": "experiments/A17/7b/python_reference_7b.v1.json",
        },
        "summary": {
            "total_checks": len(checks),
            "passed": len(checks) - len(failed),
            "failed": len(failed),
            "ok": not failed,
        },
        "checks": checks,
        "first_failure": failed[0] if failed else None,
    }
    (EVIDENCE_DIR / "local_injection_7b_result.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(json.dumps(out["summary"], ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
