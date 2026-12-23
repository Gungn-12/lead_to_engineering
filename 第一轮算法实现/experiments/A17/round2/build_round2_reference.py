#!/usr/bin/env python3
"""A17 round-2 · fixed inputs + Python reference (A09/A11/A16) for the narrowed JS port."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
sys.path.insert(0, str(E / "tests/unit/A16"))
sys.path.insert(0, str(E / "tests/unit/A13"))

from smartmuscle.repetitions import RepetitionLedger  # noqa: E402
from smartmuscle.phase import turn_candidates, resolve_phases  # noqa: E402
from smartmuscle.coaching import get_reference, update_reference, review_response, decide_feedback  # noqa: E402
import numpy as np  # noqa: E402
from a16_helpers import make_conditions, make_review_prompt, make_review_rep  # noqa: E402
from smartmuscle.vision import extract_trajectory, visual_candidates, assess_rom  # noqa: E402
from a13_helpers import curl_series, rep as a13_rep, full_target  # noqa: E402

OUT.mkdir(parents=True, exist_ok=True)


def py(o):
    # normalize tuples/enums to JSON-native objects
    return json.loads(json.dumps(o, ensure_ascii=False, default=str))


def main() -> int:
    node_rb = json.loads((E / "experiments/A17/repair1/after/7b/node_7b_replay_result.json").read_text(encoding="utf-8"))
    cand_step = next(s for s in node_rb["steps"] if s.get("candidates"))
    main_candidate = copy.deepcopy(cand_step["candidates"][0])
    main_candidate["side"] = "right"
    main_candidate["kind"] = "activity"
    # revision 2 for A09 (same id, end shifted as in the 7B python reference's revision2)
    rev2 = copy.deepcopy(main_candidate)
    rev2.update({"revision": 2, "end_ms": 5650.0, "event_time_ms": 5650.0, "available_at_ms": 5900.0})
    rev2_conflict = copy.deepcopy(rev2)
    rev2_conflict["end_ms"] = 5600.0

    # ---------- A09 trace using Python RepetitionLedger ----------
    led = RepetitionLedger(session_id=main_candidate["session_id"], set_id="set-round2-a09")

    def proj_result(r):
        return {
            "changed": bool(r.changed),
            "counts": {k: r.counts.to_dict()[k] for k in ("completed_roundtrip", "event_units", "attempts", "non_target", "pending", "refused")},
            "accepted": list(r.accepted_candidate_ids),
            "duplicates": list(r.duplicate_candidate_ids),
            "new_events": len(r.new_events),
            "active": [{"id": e.id, "revision": e.revision, "start_ms": e.start_ms, "end_ms": e.end_ms,
                        "side": e.side, "status": e.status, "countable": e.countable, "count_class": e.count_class}
                       for e in led.active_reps().events],
            "history_revisions": [e.revision for e in led.history_events()],
            "notice_count": len(r.recompute_notices),
            "new_notice_count": len(r.new_notices),
        }

    steps = []
    steps.append({"name": "ingest_rev1", "result": proj_result(led.ingest_candidates(main=[main_candidate]))})
    steps.append({"name": "duplicate_rev1", "result": proj_result(led.ingest_candidates(main=[main_candidate]))})
    steps.append({"name": "ingest_rev2", "result": proj_result(led.ingest_candidates(main=[rev2]))})
    steps.append({"name": "duplicate_rev2", "result": proj_result(led.ingest_candidates(main=[rev2]))})
    for nm, c in [("old_rev1_after_rev2", main_candidate), ("conflicting_rev2", rev2_conflict)]:
        try:
            led.ingest_candidates(main=[c])
            steps.append({"name": nm, "error": None})
        except Exception as ex:  # noqa: BLE001
            steps.append({"name": nm, "error": getattr(ex, "code", None) or type(ex).__name__, "message": str(ex)[:200]})

    # ---------- A11 minimal historical synthetic example ----------
    rep11 = {"id": "example-rep-1", "session_id": "example-session", "set_id": "example-set", "revision": 1,
             "source_ids": ["example-synthetic-source"], "start_ms": 0, "end_ms": 6000}
    t = list(range(0, 6000, 10))
    gyro = [[(1.0 if v < 1000 else -0.2), 0.0, 0.0] for v in t]
    imu = [[0.0, 0.0, 0.0, *g, 0.0, 0.0, 0.0] for g in gyro]
    ft = list(range(0, 6001, 20))

    def flex_at(v):
        if v <= 1000: return 50.0 + 50.0 * (v / 1000.0)
        if v <= 1800: return 100.0 - 20.0 * ((v - 1000.0) / 800.0)
        if v <= 6000: return 80.0 - 25.0 * ((v - 1800.0) / 4200.0)
        return 55.0
    flex = [flex_at(v) for v in ft]
    tarr = np.arange(0, 6000, 10)
    garr = np.zeros((len(tarr), 3)); garr[:, 0] = np.where(tarr < 1000, 1.0, -0.2)
    simu = np.column_stack([np.zeros((len(tarr), 3)), garr])
    sflex = np.interp(np.arange(0, 6020, 20), [0, 1000, 1800, 6000], [50.0, 100.0, 80.0, 55.0])
    tc = turn_candidates(rep11, {"imu": simu, "flex": sflex})
    rp = resolve_phases(rep11, tc, None, None)

    # ---------- A16 reference (pure-mode minimal example) ----------
    CONDITIONS = {
        "action_variant": "curl/dumbbell/right_sagittal", "load_kg": 8.0,
        "camera_position": "right_sagittal", "side": "right",
        "wear_orientation": "band_arrow_proximal_to_distal", "strap_tightness": "3",
        "calibration_version": "cal-a04-demo-v1",
    }

    def observation(rep_id: str, value: float, t_ms: float) -> dict:
        return {
            "observation_id": f"obs-{rep_id}-rom-r1", "rep_id": rep_id, "revision": 1,
            "event_version": f"{rep_id}@1", "phase": "concentric", "metric_key": "elbow_rom_deg",
            "domain": "kinematics", "value": value, "unit": "deg", "quality": 0.9,
            "status": "available", "valid": True, "event_time_ms": t_ms,
            "available_at_ms": t_ms + 100.0, "measurement_definition": "elbow_rom.v1",
            "set_id": "set-1", "session_id": "session-demo", "subject_id": "subject-demo",
            "day_id": "2026-12-20", "conditions": dict(CONDITIONS),
        }
    observations = [observation("rep-1", 95.0, 1000.0), observation("rep-2", 100.0, 2000.0), observation("rep-3", 105.0, 3000.0)]
    ref_context = {
        "subject_id": "subject-demo", "session_id": "session-demo", "set_id": "set-1",
        "day_id": "2026-12-21", "conditions": dict(CONDITIONS),
        "metric_queries": [{"metric_key": "elbow_rom_deg", "phase": "concentric", "unit": "deg",
                             "measurement_definition": "elbow_rom.v1", "domain": "kinematics"}],
        "observations": observations,
    }
    snap = get_reference(ref_context, 5000)
    sd = snap.to_dict()
    ref_snapshot_projection = {
        "snapshot_id": sd["snapshot_id"], "revision": sd["revision"], "as_of_ms": sd["as_of_ms"],
        "statuses": sd["statuses"], "values": sd["values"], "units": sd["units"], "reasons": sd["reasons"],
        "comparability": {k: sd["comparability"].get(k) for k in ("status", "comparable", "missing_keys", "mismatched_keys", "matched_keys", "profile", "required_keys")},
        "metric": {k: sd["metrics"]["elbow_rom_deg"].get(k) for k in ("value", "unit", "quality", "status", "reason", "n_required", "n_valid", "aggregation", "measurement_definition", "version", "eligible_observation_ids")},
        "entries": sd["entries"],
    }
    # update_reference (pure mode, no ledger): one rep with the 3 observations
    pure_update = update_reference({"rep_id": "rep-1", "observations": observations}), 

    # ---------- A16 review official P2/P3 probes ----------
    def make_pre():
        return [make_review_rep("rep-5", forward=30.0, lean=8.0, rom=100.0),
                make_review_rep("rep-6", forward=32.0, lean=8.0, rom=100.0)]

    def make_post(forward=25.0, lean=8.0, rom=100.0):
        return [make_review_rep("rep-11", forward=forward, lean=lean, rom=rom),
                make_review_rep("rep-12", forward=forward, lean=lean, rom=rom)]

    cases = []
    for cid in ("control", "load", "time", "unit", "duplicate"):
        prompt = make_review_prompt(make_pre())
        post = make_post()
        if cid == "load":
            for r in prompt["pre_reps"]:
                r["conditions"]["load_kg"] = 99
        if cid == "time":
            for i, r in enumerate(post):
                r["available_at_ms"] = 8500 + i * 1000
        if cid == "unit":
            for r in post:
                r["metrics"]["trunk_lean_back_deg"].update(value=0.4, unit="rad")
        if cid == "duplicate":
            post[1] = copy.deepcopy(post[0])
        rr = review_response(prompt, post)
        res = rr.to_dict()
        cases.append({"id": cid, "prompt": py(prompt), "post": py(post), "expected": py(res), "improved": rr.improved})

    # prompt/feedback case: use the fixed 7C priority case as the prompt reference (recheck after A16 revision)
    fr = json.loads((E / "experiments/A17/7c/python_reference_7c.v1.json").read_text(encoding="utf-8"))
    fc = next(c for c in fr["cases"] if c["id"] == "priority_select_rom")
    d = decide_feedback(fc["rep"], fc["evidence"], fc["history"])
    feedback_expected = d.to_dict()

    # ---------- A13 visual candidates: short 400ms / <20deg / peak 130<145 ----------
    visual_inputs = []
    visual_refs = []
    custom_target = {
        "target_id": "tgt-custom-low", "action": "curl", "variant": "custom_low_range", "side": "right",
        "metric": "elbow_angle_deg", "unit": "deg", "comparator": "range",
        "target_low": 55.0, "target_high": 70.0, "tolerance": 3.0,
        "start": {"low": 120.0, "high": 135.0}, "end": {"low": 55.0, "high": 65.0},
        "start_tolerance": 3.0, "end_tolerance": 3.0, "confirmed": True,
    }
    vdesc = [
        ("short_400ms", "short", dict(duration_ms=400.0, samples=16), None, "full", "duration 400ms < old W 800ms gate"),
        ("low_15deg", "low", {}, None, "full", "elbow ROM 15deg < old W minRom 20deg"),
        ("peak_130_not_145", "custom130", {}, "custom_low_range", "custom_low_range", "peak 130deg < old camera 145deg start/return gate"),
    ]
    for vid, kind, kw, variant_for_assess, rep_variant, note in vdesc:
        if kind == "short":
            frames = curl_series([(45.0, 165.0)], **kw)
        elif kind == "low":
            frames = curl_series([(150.0, 165.0)])
        else:
            frames = curl_series([(60.0, 130.0)])
        traj = extract_trajectory(frames, "side", "right")
        found = visual_candidates(traj)
        assert found.candidates, (vid, found.status, found.reason)
        cand = found.candidates[0]
        if kind == "custom130":
            assessment = assess_rom(a13_rep("rep-" + vid, cand["start_ms"], cand["end_ms"], variant="custom_low_range"), custom_target, traj)
        else:
            assessment = assess_rom(a13_rep("rep-" + vid, cand["start_ms"], cand["end_ms"]), full_target(), traj)
        ang = [float(x) for x in traj.elbow_angle_deg]
        led_v = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a13-synth")
        vr1 = led_v.ingest_visual_candidates([cand], list(found.evidence))
        vr2 = led_v.ingest_visual_candidates([cand], list(found.evidence))
        vproj = lambda r: {
            "changed": bool(r.changed),
            "counts": {k: r.counts.to_dict()[k] for k in ("completed_roundtrip", "event_units", "attempts", "non_target", "pending", "refused")},
            "active": [{"id": e.id, "revision": e.revision, "start_ms": e.start_ms, "end_ms": e.end_ms,
                        "side": e.side, "status": e.status, "countable": e.countable, "count_class": e.count_class}
                       for e in led_v.active_reps().events],
            "accepted": list(r.accepted_candidate_ids), "duplicates": list(r.duplicate_candidate_ids),
            "evidence_ids": list(led_v.active_reps().events[0].evidence_ids),
        }
        visual_inputs.append({"id": vid, "note": note, "candidate": py(cand), "evidence": py(list(found.evidence)),
                              "metrics": {"duration_ms": float(cand["end_ms"] - cand["start_ms"]), "rom_deg": float(max(ang) - min(ang)),
                                          "min_elbow_deg": float(min(ang)), "max_elbow_deg": float(max(ang)),
                                          "a11_elbow_qualified": bool(found.a11_elbow and found.a11_elbow.get("qualified"))},
                              "a13": {"visual_status": found.status, "candidate_count": len(found.candidates),
                                      "assess_rom_status": assessment.status, "assess_rom_reason": assessment.reason,
                                      "assess_rom_rom": assessment.rom},
                              "a13_frames_spec": {"kind": kind, "kwargs": kw}})
        visual_refs.append({"id": vid, "first": vproj(vr1), "replay": vproj(vr2)})

    inputs = {
        "schema_version": "a17.round2.inputs.v1",
        "a13_visual_cases": visual_inputs,
        "a09": {"main_candidate": main_candidate, "rev2": rev2, "rev2_conflict": rev2_conflict},
        "a11": {"rep": rep11, "signals": {"imu": imu, "flex": flex}},
        "a16_reference": {"context": ref_context, "as_of": 5000},
        "a16_review": cases,
        "a16_feedback": {"rep": fc["rep"], "evidence": fc["evidence"], "history": fc["history"]},
    }
    (OUT / "round2_inputs.v1.json").write_text(json.dumps(inputs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    reference = {
        "schema_version": "a17.round2.python_reference.v1",
        "owner": "A17", "delivery_version": "A17-B7-ROUND2-R1",
        "versions": {"contract": "1.0.0", "a09": "A09-B7-R1", "a11": "A11-B5-R1", "a16": "A16-B7FIX-R1",
                     "a16_config": "A16-CFG-B7FIX-R1", "a11_config": "A11-CFG-B5-R1"},
        "a09_trace": steps,
        "a11": {"turn_candidates": py(tc.to_dict()), "resolution": py(rp.to_dict())},
        "a16": {"reference_snapshot": ref_snapshot_projection,
                 "update_reference": pure_update[0].to_dict(),
                 "review": {c["id"]: {"status": c["expected"]["status"], "improved": c["improved"],
                                        "reasons": c["expected"].get("reasons"), "changes": c["expected"].get("changes"),
                                        "scope": c["expected"].get("scope"), "mdc_valid": c["expected"].get("mdc_valid"),
                                        "mdc_issues": c["expected"].get("mdc_issues")} for c in cases}},
        "a16_feedback": {"decision": feedback_expected, "note": "rechecked after A16-B7FIX-R1; should equal the stored 7C expected decision"},
        "a13_visual_cases": visual_refs,
    }
    (OUT / "python_reference_round2.v1.json").write_text(json.dumps(reference, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"a09_steps": [s["name"] for s in steps], "a09_step_projection": steps,
                      "a11_preferred": rp.turn_candidate, "a11_status": rp.status,
                      "a16_review_status": {k: v["status"] for k, v in reference["a16"]["review"].items()}}, ensure_ascii=False, indent=1)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
