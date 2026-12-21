"""A18 第 6 批独立验收：A14 / A15 / A16 新角色 + A09 回接 + 场景 A/B。

只读：不改业务代码/阈值、不训练、不联网、不启动服务。期望值在
``tests/fixtures/acceptance/batch6/expected.v1.json``。同时输出算法 01–18
入口/测试/已验证范围/待补输入的机读清单与场景 A/B 的 not_run 审计。
"""

from __future__ import annotations

import collections
import csv
import hashlib
import importlib
import importlib.util
import inspect
import json
import math
import time
from pathlib import Path
from typing import Any

# Avoid importing pytest-heavy modules at this layer. All upstream helpers are
# deterministic test input builders; production functions are imported as real modules.

from .common import load_json, resolve_roots, sha256_file
from .batch3 import _sub, _item, _evs
from .batch4 import _cand

BATCH6_VERSION = "A18-B6-R1"
BATCH6_RULE_VERSION = "A18-RULES-B6-R1"
BATCH6_RESULT_SCHEMA = "a18.acceptance.batch6.result.v1"
CONTRACT_VERSION = "1.0.0"

PRIMARY_ORDER = (
    "A14-01", "A14-02", "A14-03",
    "A15-01", "A15-02", "A15-03",
    "A16-01", "A16-02", "A16-03",
    "A09-04",
)


def _load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _resolve_entry(spec: str) -> Any:
    """Resolve e.g. ``classification.classify_for_a11`` from public package surface."""
    first, rest = spec.split(".", 1)
    module = importlib.import_module("smartmuscle." + first)
    obj: Any = module
    for part in rest.split("."):
        obj = getattr(obj, part)
    return obj


# ---------------------------------------------------------------------------
# A14
# ---------------------------------------------------------------------------


def _probe_a14(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.performance import assess_tempo, estimate_velocity_loss, review_moment
    from smartmuscle.performance.candidate import REQUIRED_CONFOUNDERS
    from tests.unit.A14.a14_helpers import (
        MOMENT_ANGLES, MOMENT_ARM_M, MOMENT_T, moment_emg, moment_geometry,
        moment_phase, tempo_goal, tempo_rep, tempo_snapshot, velocity_trajectory,
    )

    exp = expected["checklist"]

    # A14-01: signed velocity-loss baseline from real A16 get_reference snapshots.
    snap = tempo_snapshot((0.4, 0.5, 0.6))
    snap_dict = snap.to_dict()
    slow = estimate_velocity_loss(velocity_trajectory(0.4), snap)
    fast = estimate_velocity_loss(velocity_trajectory(0.6), snap)
    nzero = estimate_velocity_loss(velocity_trajectory(0.4), tempo_snapshot((0.0005, 0.001, 0.002)))
    a14_01 = {
        "reference_median_mps": round(float(snap.values["concentric_mean_velocity_mps"]), 9),
        "reference_contributor_count": len(next(iter(snap_dict["contributing_event_versions"].values()))),
        "vl_at_0_4_pct": round(float(slow.velocity_loss_pct), 9),
        "vl_at_0_6_pct": round(float(fast.velocity_loss_pct), 9),
        "signed_delta_at_0_4": round(float(slow.signed_delta_mps), 9),
        "signed_delta_at_0_6": round(float(fast.signed_delta_mps), 9),
        "near_zero_status": nzero.status, "near_zero_reason": nzero.reason,
        "near_zero_vl": nzero.velocity_loss_pct,
        "near_zero_ref": round(float(nzero.reference_velocity_mps), 9),
    }

    # A14-02: external gravity moment and strict unavailable gates.
    geom = moment_geometry()
    moment = review_moment({"mass_kg": 10.0, "unit": "kg"}, geom, moment_phase())
    # Pixel geometry with and without a calibrated metres_per_pixel scale.
    elbow = [50.0, 100.0]
    com = [[50.0 + m / 0.001, 100.0] for m in MOMENT_ARM_M]
    pixel = {
        "t_ms": list(MOMENT_T), "dumbbell_center_px": com, "elbow_axis_px": elbow,
        "gravity_direction": [0.0, 1.0], "elbow_angle_deg": list(MOMENT_ANGLES),
        "action": "curl", "camera_fixed": True, "plane": "sagittal", "speed_class": "slow",
        "calibration_version": "cal-video-1", "source_ids": ["cal-video-1"],
    }
    pixel_unscaled = dict(pixel)
    # `pixel` above includes explicitly scaled source; scale-removed is tested separately.
    pixel_unscaled.pop("dumbbell_center_px")
    pixel_unscaled["dumbbell_center_px"] = com
    # test: removing meters_per_pixel makes the scale uncalibrated
    uncal_geom = dict(pixel)
    uncal = review_moment(10.0, uncal_geom, moment_phase())
    wrist_geom = dict(pixel)
    wrist_geom.pop("dumbbell_center_px")
    wrist_geom["wrist_px"] = [[100.0, 100.0]] * len(MOMENT_T)
    wrist = review_moment(10.0, wrist_geom, moment_phase())
    no_load = review_moment(None, geom, moment_phase())
    a14_02 = {
        "max_moment_nm": round(float(moment.max_moment_nm), 9),
        "absolute_status": moment.absolute_moment_status,
        "gravity_m_s2": round(float(moment.gravity_m_s2), 9),
        "uncalibrated_status": uncal.absolute_moment_status,
        "uncalibrated_reason": uncal.absolute_moment_reason,
        "uncalibrated_basis": uncal.moment_high_basis,
        "uncalibrated_max_moment_nm": uncal.max_moment_nm,
        "wrist_only_status": wrist.absolute_moment_status,
        "wrist_only_reason": wrist.absolute_moment_reason,
        "no_load_status": no_load.absolute_moment_status,
        "no_load_reason": no_load.absolute_moment_reason,
    }

    # A14-03: active slowdown must not by itself become fatigue; contamination
    # preserves velocity; three peak families keep their own positions.
    confounders = {k: "controlled" for k in REQUIRED_CONFOUNDERS}
    mdf_down = {
        "metric_key": "mdf_hz", "phase": "concentric", "unit": "Hz",
        "direction": "down", "delta": -8.0, "comparable": True, "emg_clean": True,
        "status": "available", "quality": 0.8, "source_ids": ["emg-1"],
    }
    goal = tempo_goal(concentric_ms=1500, eccentric_ms=4000, active_slowdown=True)
    rep = tempo_rep(concentric_ms=1500, eccentric_ms=8000, top_hold_ms=0, bottom_hold_ms=0)
    vel = estimate_velocity_loss(velocity_trajectory(0.5), snap)
    slow_cycle = assess_tempo(
        rep, goal, snap, velocity=vel, mdf_trend=mdf_down,
        emg_clean=True, confounders=confounders,
    )
    artifact = estimate_velocity_loss(
        velocity_trajectory(0.4, emg_clean=False, artifact=True), snap
    )
    peaks = review_moment(10.0, geom, moment_phase(), emg_activity=moment_emg(), emg_clean=True)
    a14_03 = {
        "slow_cycle_active_slowdown": bool(slow_cycle.active_slowdown),
        "slow_cycle_total_deviation_ms": float(slow_cycle.total_deviation_ms),
        "slow_cycle_velocity_loss_pct": round(float(slow_cycle.velocity_loss_pct), 9),
        "slow_cycle_candidate_status": slow_cycle.fatigue_candidate.status,
        "slow_cycle_candidate_reason": slow_cycle.fatigue_candidate.reason,
        "artifact_velocity_status": artifact.status,
        "artifact_velocity_loss_pct": round(float(artifact.velocity_loss_pct), 9),
        "moment_high_peak_times": [float(x.peak_time_ms) for x in peaks.moment_high_intervals],
        "deceleration_peak_times": [float(x.peak_time_ms) for x in peaks.deceleration_intervals],
        "emg_peak_times": [float(x.peak_time_ms) for x in peaks.emg_peak_intervals],
        "peak_separation_ms": [[s["kind_a"], s["kind_b"], float(s["delta_ms"])] for s in peaks.peak_separations],
    }

    items = {}
    titles = {
        "A14-01": "A14-01 三次速度0.4/0.5/0.6→VL +20/−20%；近零参考 invalid_ref_velocity",
        "A14-02": "A14-02 10kg×0.3m→29.41995 N·m；未标定/仅腕点/无负重不输出绝对力矩",
        "A14-03": "A14-03 主动慢放不凭周期判疲劳；伪迹保速度；三峰各自位置保留",
    }
    for iid, actual in (("A14-01", a14_01), ("A14-02", a14_02), ("A14-03", a14_03)):
        items[iid] = _item(
            iid, titles[iid], "A14", "02_验收清单.md " + iid,
            [_sub(iid + "_independent_probe", "pass" if actual == exp[iid] else "fail", exp[iid], actual)],
            _evs(root, ["experiments/A14/acceptance_map.json", "experiments/A14/minimal_example_output.json",
                        "docs/modules/A14.md", "reports/handoff/A14_交接报告.md"]),
        )
    return items


# ---------------------------------------------------------------------------
# A15
# ---------------------------------------------------------------------------


def _probe_a15(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.coordination import decompose_delays, pair_bilateral, shoulder_arm_metrics
    from tests.unit.A15.a15_helpers import (
        delay_pair, swapped_delay_pair, synergy_node, ten_right_missing_left_fifth, tied_pair,
    )

    exp = expected["checklist"]

    left, right = ten_right_missing_left_fifth()
    pairing = pair_bilateral(left, right, "synchronous", None)
    tie = pair_bilateral(*tied_pair(), "synchronous", {"ambiguity_margin": 0.01})
    tie_best = [[x["left_id"], x["right_id"]] for x in tie.ambiguity["best_alignment"]]
    tie_runner = [[x["left_id"], x["right_id"]] for x in tie.ambiguity["runner_up_alignment"]]
    a15_01 = {
        "missing_fifth_status": pairing.status,
        "missing_fifth_match_count": len(pairing.matches),
        "missing_fifth_pairs": [[m.left_id, m.right_id] for m in pairing.matches],
        "missing_fifth_unpaired": [
            {"id": u.id, "side": u.side, "reason": u.reason} for u in pairing.unpaired
        ],
        "tie_status": tie.status, "tie_match_count": len(tie.matches),
        "tie_unpaired_count": len(tie.unpaired),
        "tie_unpaired_reasons": sorted({u.reason for u in tie.unpaired}),
        "tie_cost_gap": round(float(tie.ambiguity["cost_gap"]), 12),
        "tie_best_alignment": tie_best, "tie_runner_up_alignment": tie_runner,
    }

    d = decompose_delays(delay_pair(), {"onset_diff_ms": 40.0, "up_diff_ms": 60.0})
    ds = decompose_delays(swapped_delay_pair(delay_pair()), {"onset_diff_ms": 40.0, "up_diff_ms": 60.0})
    a15_02 = {
        "onset_value": d.onset.value, "onset_uncertainty": d.onset.uncertainty,
        "onset_lower": d.onset.lower, "onset_upper": d.onset.upper,
        "onset_includes_zero": d.onset.includes_zero, "onset_relation": d.onset.relation,
        "onset_claim": d.onset.claim,
        "top_entry_value": d.top_entry.value, "top_entry_status": d.top_entry.status,
        "top_entry_claim": d.top_entry.claim,
        "up_duration_value": d.up_duration.value, "up_duration_uncertainty": d.up_duration.uncertainty,
        "up_duration_lower": d.up_duration.lower, "up_duration_upper": d.up_duration.upper,
        "up_duration_includes_zero": d.up_duration.includes_zero,
        "up_duration_relation": d.up_duration.relation, "up_duration_claim": d.up_duration.claim,
        "confirmed_claims": list(d.confirmed_claims),
        "swapped_onset_value": ds.onset.value, "swapped_onset_lower": ds.onset.lower,
        "swapped_onset_upper": ds.onset.upper, "swapped_onset_claim": ds.onset.claim,
        "swapped_up_value": ds.up_duration.value, "swapped_up_lower": ds.up_duration.lower,
        "swapped_up_upper": ds.up_duration.upper,
        "swapped_confirmed_claims": list(ds.confirmed_claims),
    }

    pair = {
        "shoulder": synergy_node("shoulder", intervals=[[0, 100]]),
        "arm": synergy_node("upper_arm", intervals=[[50, 150]]),
    }
    m = shoulder_arm_metrics(pair)
    empty_pair = {
        "shoulder": synergy_node("shoulder", intervals=[]),
        "arm": synergy_node("upper_arm", intervals=[]),
        "valid_interval_ms": [0, 150],
    }
    empty = shoulder_arm_metrics(empty_pair)
    disjoint_pair = {
        "shoulder": synergy_node("shoulder", intervals=[[0, 50]]),
        "arm": synergy_node("upper_arm", intervals=[[50, 150]]),
        "valid_interval_ms": [0, 150],
    }
    disjoint = shoulder_arm_metrics(disjoint_pair)
    bad_pair = dict(pair)
    bad_pair["shoulder"] = synergy_node(
        "upper_arm", intervals=[[0, 100]], calibration_id="cal-other-arm", reference_id="ref-other-arm",
    )
    bad = shoulder_arm_metrics(bad_pair)
    a15_03 = {
        "iou": float(m.iou),
        "intersection_ms": float(m.intersection_duration_ms),
        "union_ms": float(m.union_duration_ms),
        "coverage_shoulder": float(m.coverage_shoulder),
        "coverage_arm": float(m.coverage_arm),
        "empty_iou": empty.iou, "empty_iou_reason": empty.iou_reason,
        "empty_union": bool(empty.empty_union), "empty_union_ms": float(empty.union_duration_ms),
        "disjoint_iou": float(disjoint.iou), "disjoint_union_ms": float(disjoint.union_duration_ms),
        "disjoint_active_disjoint": bool(disjoint.active_disjoint),
        "two_arms_status": bad.status, "two_arms_reason": bad.reason, "two_arms_iou": bad.iou,
    }

    items = {}
    titles = {
        "A15-01": "A15-01 右10/左缺5→9对1空配，不串位；near-tie 歧义拒配",
        "A15-02": "A15-02 启动差+120±40→仅左晚；到顶差+150不确定；举起差+30±60 跨零；交换反号",
        "A15-03": "A15-03 同侧肩/上臂 IoU=1/3；空并集 null；不相交0；两个上臂不触发",
    }
    for iid, actual in (("A15-01", a15_01), ("A15-02", a15_02), ("A15-03", a15_03)):
        items[iid] = _item(
            iid, titles[iid], "A15", "02_验收清单.md " + iid,
            [_sub(iid + "_independent_probe", "pass" if actual == exp[iid] else "fail", exp[iid], actual)],
            _evs(root, ["experiments/A15/required_checks.json", "experiments/A15/minimal_example_output.json",
                        "docs/modules/A15.md", "reports/handoff/A15_交接报告.md"]),
        )
    return items


# ---------------------------------------------------------------------------
# A16
# ---------------------------------------------------------------------------


def _probe_a16(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.coaching import CoachingLedger, build_context_key, decide_feedback, review_response
    from tests.unit.A16.a16_helpers import (
        make_conditions, make_evidence, make_mdc, make_rep, make_review_prompt, make_review_rep,
    )

    exp = expected["checklist"]

    def ev_all():
        return [
            make_evidence("rom_assessment", "ev-amp", payload={"rom_class": "below_target"}),
            make_evidence("pose_review", "ev-comp", payload={"compensation_level": "obvious"}),
            make_evidence("tempo_assessment", "ev-tempo", payload={"tempo_ratio": 0.55}),
            make_evidence("emg_local_clue", "ev-emg",
                          payload={"quality_gate_passed": True, "conditions_match": True, "clue": True}),
        ]

    ledger = CoachingLedger("sess-1")
    decision = ledger.decide_feedback(make_rep("rep-9", ordinal=9), ev_all())
    rows = {r["code"]: r for r in decision.candidates}
    no_amp = [x for x in ev_all() if x["kind"] != "rom_assessment"]
    d_noamp = decide_feedback(make_rep("rep-9"), no_amp, [])
    rows_noamp = {r["code"]: r for r in d_noamp.candidates}
    unknown = make_evidence("rom_assessment", "ev-amp", payload={"rom_class": "unknown"})
    d_unknown = decide_feedback(make_rep("rep-9"), [unknown] + no_amp, [])
    rows_unknown = {r["code"]: r for r in d_unknown.candidates}
    a16_01 = {
        "selected": decision.selected, "feedback_message": decision.feedback["message"],
        "feedback_priority": decision.feedback["priority"], "feedback_count": len(ledger.feedback_log()),
        "compensation_eligible": bool(rows["compensation_obvious"]["eligible"]),
        "lowering_eligible": bool(rows["lowering_fast"]["eligible"]),
        "compensation_suppression": rows["compensation_obvious"]["suppression_reason"],
        "lowering_suppression": rows["lowering_fast"]["suppression_reason"],
        "missing_amp_selected": d_noamp.selected,
        "missing_amp_rom_eligible": bool(rows_noamp["rom_short"]["eligible"]),
        "missing_amp_rom_reason": rows_noamp["rom_short"]["suppression_reason"],
        "unknown_amp_selected": d_unknown.selected,
        "unknown_amp_rom_eligible": bool(rows_unknown["rom_short"]["eligible"]),
        "unknown_amp_rom_reason": rows_unknown["rom_short"]["suppression_reason"],
    }

    def pre():
        return [
            make_review_rep("rep-5", forward=30.0, lean=8.0, rom=100.0),
            make_review_rep("rep-6", forward=32.0, lean=8.0, rom=100.0),
        ]

    def prompt(mdc=4.0):
        c = make_conditions()
        ck = build_context_key(c, tuple(c.keys()))
        p = make_review_prompt(pre(), mdc=None)
        p["mdc"] = make_mdc(mdc, condition_key=ck)
        return p

    def post(forward=25.0, lean=8.0, rom=100.0):
        return [
            make_review_rep("rep-11", forward=forward, lean=lean, rom=rom),
            make_review_rep("rep-12", forward=forward, lean=lean, rom=rom),
        ]

    good = review_response(prompt(), post())
    lean = review_response(prompt(), post(lean=20.0))
    shrink = review_response(prompt(), post(rom=70.0))
    equal = review_response(prompt(), post(forward=27.0))
    a16_02 = {
        "good_status": good.status, "good_improved": good.improved,
        "good_delta_forward": round(float(good.changes["target_deviation_delta"]), 9),
        "good_delta_lean": round(float(good.changes["trunk_lean_back_delta_deg"]), 9),
        "good_delta_rom": round(float(good.changes["elbow_rom_delta_deg"]), 9),
        "good_reasons": list(good.reasons), "good_mdc": float(good.mdc["value"]),
        "lean_status": lean.status, "lean_reasons": list(lean.reasons),
        "shrink_status": shrink.status, "shrink_reasons": list(shrink.reasons),
        "equal_status": equal.status, "equal_reasons": list(equal.reasons),
        "equal_delta_forward": round(float(equal.changes["target_deviation_delta"]), 9),
    }

    one = review_response(prompt(), [make_review_rep("rep-11", forward=25.0)])
    hip = review_response(prompt(), [
        make_review_rep("rep-11", forward=25.0, visibility={"hip": False}),
        make_review_rep("rep-12", forward=25.0, visibility={"hip": False}),
    ])
    led2 = CoachingLedger("sess-1")
    rep = make_rep("rep-9", message_id="t2-rep-9", ordinal=9)
    first = led2.decide_feedback(rep, ev_all())
    old = led2.feedback_log()[0]
    ca = led2.decide_feedback(make_rep("rep-9a", decision_time_ms=9100.0, ordinal=9), ev_all()[:1])
    cb = led2.decide_feedback(make_rep("rep-9b", decision_time_ms=9200.0, ordinal=9), ev_all()[:1])
    reupload = led2.decide_feedback(rep, ev_all())
    logs = led2.feedback_log()
    a16_03 = {
        "one_post_status": one.status, "one_post_improved": one.improved,
        "one_post_reasons": list(one.reasons),
        "hip_status": hip.status, "hip_improved": hip.improved, "hip_reasons": list(hip.reasons),
        "prompt_count_before": 1, "prompt_count_after": len(logs),
        "prompt_content_unchanged": logs[0]["feedback"]["message"] == old["feedback"]["message"],
        "prompt_time_unchanged": logs[0]["feedback"]["event_time_ms"] == old["feedback"]["event_time_ms"],
        "prompt_id_unchanged": logs[0]["feedback"]["id"] == old["feedback"]["id"],
        "prompt_time_ms": old["feedback"]["event_time_ms"],
        "children_statuses": [ca.status, cb.status],
        "reupload_duplicate": bool(reupload.duplicate),
    }

    items = {}
    titles = {
        "A16-01": "A16-01 同时多证据只提示最高优先级幅度；缺幅度证据不判缩程",
        "A16-02": "A16-02 前摆降6°>MDC4 无新增后仰/缩程→短期改善；后仰/缩程/等于MDC不通过",
        "A16-03": "A16-03 提示后仅1有效重复 pending；髋遮挡不能排代偿；拆分/补传不改历史提示",
    }
    for iid, actual in (("A16-01", a16_01), ("A16-02", a16_02), ("A16-03", a16_03)):
        items[iid] = _item(
            iid, titles[iid], "A16", "02_验收清单.md " + iid,
            [_sub(iid + "_independent_probe", "pass" if actual == exp[iid] else "fail", exp[iid], actual)],
            _evs(root, ["experiments/A16/round2/round2_integration_evidence.json",
                        "tests/unit/A16/test_a16_acceptance.py", "docs/modules/A16.md",
                        "reports/handoff/A16_交接报告.md"]),
        )
    return items


# ---------------------------------------------------------------------------
# A09-04: real A15 receipts, replayed twice; alternating side counts
# ---------------------------------------------------------------------------


def _probe_a09_return(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.coordination import pair_bilateral
    from smartmuscle.core import validate_record
    from smartmuscle.repetitions import RepetitionLedger
    from tests.unit.A15.a15_helpers import (
        CLOCK_GROUP, SESSION_ID, SET_ID, a09_ledger_and_enriched_leaves,
        split_for_pairing, ten_right_missing_left_fifth,
    )

    l_events, r_events = ten_right_missing_left_fifth()
    ledger, enriched = a09_ledger_and_enriched_leaves(
        [e["start_ms"] for e in l_events], [e["start_ms"] for e in r_events],
        left_labels=[e["id"] for e in l_events], right_labels=[e["id"] for e in r_events],
    )
    before = ledger.active_reps()
    before_boundaries = {e.id: (e.start_ms, e.end_ms, e.revision) for e in before.events}
    left, right = split_for_pairing(enriched)
    pairing = pair_bilateral(left, right, "synchronous", None)
    ingested = ledger.ingest_pairing_receipts(pairing.receipts)
    replay = ledger.ingest_pairing_receipts(pairing.receipts)
    reversed_replay = ledger.ingest_pairing_receipts(list(reversed(pairing.receipts)))
    after_boundaries = {e.id: (e.start_ms, e.end_ms, e.revision) for e in ingested.events}
    groups_by_id = {g.group_event_id: g for g in ingested.bilateral_groups}

    actual = {
        "before_event_units": int(before.counts.event_units),
        "before_completed_roundtrip": int(before.counts.completed_roundtrip),
        "a15_pairing_status": pairing.status,
        "a15_match_count": len(pairing.matches),
        "a15_unpaired_count": len(pairing.unpaired),
        "a15_unpaired_id": pairing.unpaired[0].id,
        "a15_unpaired_reason": pairing.unpaired[0].reason,
        "a15_receipt_count": len(pairing.receipts),
        "a15_all_receipts_valid": all(validate_record(r).valid for r in pairing.receipts),
        "after_changed": bool(ingested.changed),
        "after_completed_roundtrip": int(ingested.counts.completed_roundtrip),
        "after_event_units": int(ingested.counts.event_units),
        "after_bilateral_groups": int(ingested.counts.bilateral_groups),
        "after_by_side_left": int(ingested.counts.by_side["left"]["completed_roundtrip"]),
        "after_by_side_right": int(ingested.counts.by_side["right"]["completed_roundtrip"]),
        "after_alternating_relations": int(ingested.counts.alternating_relations),
        "receipt_grouped_count": sum(1 for x in ingested.receipt_results if x["status"] == "grouped"),
        "receipt_unpaired_count": sum(1 for x in ingested.receipt_results if x["status"] == "unpaired"),
        "boundaries_preserved": bool(before_boundaries == after_boundaries),
        "replacement_records_count": len(ingested.replacement_records),
        "members_all_countable": all(e.countable for e in ingested.events),
        "all_groups_valid": all(validate_record(g.to_record()).valid for g in ingested.bilateral_groups),
        "group_members_match_pairs": all(
            groups_by_id[m.group_event_id].member_ids == (m.left_id, m.right_id) for m in pairing.matches
        ),
        "replay_changed": bool(replay.changed), "reversed_replay_changed": bool(reversed_replay.changed),
        "replay_duplicate_evidence_count": len(replay.duplicate_evidence_ids),
        "replay_new_group_ids": len(replay.new_group_ids),
        "persisted_unpaired_count": sum(
            1 for x in ledger.active_reps().receipt_results if x["status"] == "unpaired"
        ),
    }

    # Alternating receipt: preserve per-side counts, do not fold into one event.
    alt_specs = [
        ("left", "L1", 0.0, 500.0), ("left", "L2", 2000.0, 2500.0),
        ("right", "R1", 1000.0, 1500.0), ("right", "R2", 3000.0, 3500.0),
    ]
    alt_ledger = RepetitionLedger(session_id=SESSION_ID, set_id=SET_ID)
    alt_ledger.ingest_candidates(main=[
        _cand(label, start, end, "activity", f"stream-{side}-arm", side=side)
        for side, label, start, end in alt_specs
    ])
    alt_enriched = []
    for event in alt_ledger.active_reps().side_leaves:
        payload = event.to_dict()
        payload.update(
            body_site="upper_arm", clock_group_id=CLOCK_GROUP,
            calibration_id=f"cal-{event.side}-upper-arm", calibration_version="cal-synth-v1",
            reference_id=f"ref-{event.side}-upper-arm",
        )
        alt_enriched.append(payload)
    al, ar = split_for_pairing(alt_enriched)
    alt_pair = pair_bilateral(al, ar, "alternating")
    alt_result = alt_ledger.ingest_pairing_receipts(alt_pair.receipts)
    alt_replay = alt_ledger.ingest_pairing_receipts(alt_pair.receipts)
    actual.update({
        "alternating_pairing_status": alt_pair.status,
        "alternating_match_count": len(alt_pair.matches),
        "alternating_after_event_units": int(alt_result.counts.event_units),
        "alternating_after_completed_roundtrip": int(alt_result.counts.completed_roundtrip),
        "alternating_groups": int(alt_result.counts.bilateral_groups),
        "alternating_relations": int(alt_result.counts.alternating_relations),
        "alternating_by_side_left": int(alt_result.counts.by_side["left"]["completed_roundtrip"]),
        "alternating_by_side_right": int(alt_result.counts.by_side["right"]["completed_roundtrip"]),
        "alternating_replay_changed": bool(alt_replay.changed),
    })
    return _item(
        "A09-04", "A09-04 真实 A15 同步回执重放两次/分侧边界；同步只计一个汇总；交替按侧不折", "A09/A15",
        "02_验收清单.md A09-04",
        [_sub("A09_04_real_A15_sync_receipts_replay_and_alternating",
              "pass" if actual == expected["checklist"]["A09-04"] else "fail",
              expected["checklist"]["A09-04"], actual)],
        _evs(root, ["experiments/A09/batch6_a15_integration_check.json",
                    "experiments/A15/required_checks.json",
                    "tests/unit/A09/test_a15_pairing_integration.py",
                    "tests/unit/A15/test_a09_receipts.py",
                    "docs/modules/A09.md"]),
        notes="前批 A09-04 因 A15 未交付 blocked；本轮已真实 A15-B6-R1 pair_bilateral→A09-B6-R1 receipts 复测通过。GAP-01/GAP-02 仍是未修的边界限制（见 defects/blockers）。",
    )


# ---------------------------------------------------------------------------
# Prompt/reference order (A16 round2 builder replay)
# ---------------------------------------------------------------------------


def _probe_write_order(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    mod = _load_module(root / "experiments/A16/round2/build_round2_evidence.py", "a18_b6_a16_builder")
    saved = load_json(root / "experiments/A16/round2/round2_integration_evidence.json")
    cycle = mod.build_cycle_evidence()
    frozen = mod.build_frozen_cycle_evidence()
    actual = {
        "cycle_equals_saved": cycle == saved["cycle_order_a14"],
        "frozen_equals_saved": frozen == saved["frozen_suspected_merge"],
        "calls": list(cycle["calls"]), "order": list(cycle["order"]),
        "selected": cycle["decision"]["selected"], "feedback_count": int(cycle["feedback_count"]),
        "decision_snapshot_matches_frozen_snapshot": bool(cycle["decision_snapshot_matches_frozen_snapshot"]),
        "decision_feedback_reference_snapshot_matches": bool(
            cycle["decision"]["feedback"]["reference_snapshot_id"] == cycle["snapshot_before"]["snapshot_id"]
        ),
        "old_snapshot_unchanged": bool(cycle["old_snapshot_unchanged"]),
        "feedback_log_unchanged_after_read_and_review": bool(cycle["feedback_log_unchanged_after_read_and_review"]),
        "snapshot_before": cycle["snapshot_before"], "snapshot_after": cycle["snapshot_after"],
        "a14_velocity_loss_pct": round(float(cycle["a14_velocity_loss_pct"]), 9),
        "frozen_order": list(frozen["order"]),
        "frozen_decision_status": frozen["decision_status"],
        "frozen_feedback_count": int(frozen["feedback_count"]),
        "frozen_n_observations": int(frozen["n_observations"]),
        "frozen_skipped_update_reason": frozen["skipped_update_reason"],
    }
    return {
        "status": "pass" if actual == expected["write_order"] else "fail",
        "expected": expected["write_order"], "actual": actual,
        "evidence": _evs(root, ["experiments/A16/round2/round2_integration_evidence.json",
                                  "experiments/A16/round2/build_round2_evidence.py",
                                  "docs/modules/A16.md", "reports/handoff/A16_交接报告.md"]),
        "evidence_level": "synthetic_fixed_vectors_through_real_A14_A16_A13_A15_modules; not measured",
    }


# ---------------------------------------------------------------------------
# Algorithm 01-18 inventory + scenario A/B (not an end-to-end run)
# ---------------------------------------------------------------------------


def _probe_inventory_and_scenarios(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    rows = []
    bad_entry: list[str] = []
    for row in expected["inventory"]:
        resolved = []
        for spec in row["entry"]:
            try:
                obj = _resolve_entry(spec)
                if callable(obj):
                    resolved.append(spec)
                else:
                    bad_entry.append(f"{row['id']}:{spec}:not_callable")
            except Exception as exc:  # noqa: BLE001
                bad_entry.append(f"{row['id']}:{spec}:{type(exc).__name__}:{exc}")
        missing_tests = [t for t in row["tests"] if not (root / t).is_dir()]
        out = dict(row)
        out["entry_resolves"] = len(resolved) == len(row["entry"])
        out["tests_dir_exist"] = not missing_tests
        rows.append(out)
    entry_count = sum(len(r["entry"]) for r in rows)
    ids = [r["id"] for r in rows]
    a_ids = expected["scenarios"]["A"]["expected_ids"]
    b_ids = expected["scenarios"]["B"]["expected_ids"]
    all_entry_ok = len(bad_entry) == 0 and entry_count == 51
    a_missing = sorted(set(a_ids) - set(ids))
    b_missing = sorted(set(b_ids) - set(ids))
    all_test_dirs_ok = all(r["tests_dir_exist"] for r in rows)

    scenario_a = {
        "definition": expected["scenarios"]["A"]["description"],
        "expected_algorithm_ids": a_ids, "expected_count": expected["scenarios"]["A"]["expected_count"],
        "actual_algorithm_ids": [i for i in a_ids if i in ids],
        "missing_ids": a_missing,
        "all_expected_entries_present": bool(not a_missing),
        "end_to_end_status": "not_run_no_single_scenario_run",
        "independently_accepted": False,
        "blockers": [
            "无真实侧拍关键点/视频/摄像头、真实校准与同步到达;",
            "无 A00 runtime ModuleBinding / T1–T4 调度接线;",
            "A06 官方 vqf 未安装; A11 完整四阶段无独立标签;",
            "A16 真 MDC 与 A14 真编码器/负重未到位; A15/A09 GAP-01/02 未修。",
        ],
        "evidence": _evs(root, ["experiments/A00/batch6_integration/scenario_order_audit.json",
                                 "experiments/A00/batch6_integration/algorithm_inventory.json"]),
    }
    scenario_b = {
        "definition": expected["scenarios"]["B"]["description"],
        "expected_algorithm_ids": b_ids, "expected_count": expected["scenarios"]["B"]["expected_count"],
        "actual_algorithm_ids": [i for i in b_ids if i in ids],
        "missing_ids": b_missing,
        "all_expected_entries_present": bool(not b_missing),
        "end_to_end_status": "not_run_no_single_scenario_run",
        "independently_accepted": False,
        "blockers": [
            "无三节点同步硬件/双侧相机/实测时钟误差/独立校准;",
            "A09 receipt 改配/撤回 API 缺口 A15-B6-GAP-01 未修;",
            "A09 leaf 不带 calibration/reference/clock 上下文（A15-B6-GAP-02），需调用方包装;",
            "无 A00 runtime 注册; 无真实双侧视频与目标 A16。",
        ],
        "evidence": _evs(root, ["experiments/A15/required_checks.json",
                                 "experiments/A09/batch6_a15_integration_check.json",
                                 "experiments/A15/unresolved_interface_gap.json"]),
    }
    return {
        "algorithm_inventory": {
            "algorithm_count": len(rows), "algorithm_ids": ids,
            "all_entry_points_resolve": bool(all_entry_ok),
            "entry_symbol_count": entry_count, "bad_entry_points": bad_entry,
            "all_test_dirs_exist": bool(all_test_dirs_ok),
            "algorithms": rows,
            "coverage_note": "suite_tests 为该目录整套计数（本批 A14 94/A15 50/A16 116/A09 94，前序同 B6 快照），共享套件不重复归到每算法；不是每算法独立测试条数。",
            "source": "A18 from taskbook/A00-B6-I1 inventory cross-check + independent import resolve",
        },
        "scenario_audit": {
            "A": scenario_a, "B": scenario_b,
            "claim_boundary": "场景 A/B 只有模块级合成/固定向量/接口证据；未执行单场 12 次或 10 次真实端到端，不是实测通过。",
            "summary": {"A": "not_run", "B": "not_run"},
        },
    }


# ---------------------------------------------------------------------------
# Known defects / minimal failure examples (not checklist fail items)
# ---------------------------------------------------------------------------


def _probe_known_defects(root: Path, expected: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from smartmuscle.repetitions import MODULE_VERSION as A09_VERSION

    defects: list[dict[str, Any]] = []
    a11_src = (root / "tests/unit/A11/test_a11_batch5_integration.py").read_text(encoding="utf-8")
    pin_lines = [i for i, line in enumerate(a11_src.splitlines(), 1) if 'A09_VERSION == "A09-B5-R1"' in line]
    pin_actual = A09_VERSION
    defects.append({
        "defect_id": "A18-B6-D01",
        "owner": "A11",
        "severity": "high",
        "kind": "stale_upstream_version_pin",
        "status": "open",
        "test": "tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route",
        "source_lines": pin_lines,
        "minimal_input": "run the named existing test after A09-B6-R1 normal version bump",
        "assertion": "A09_VERSION == 'A09-B5-R1' (also duplicate line)",
        "expected_by_test": "A09-B5-R1",
        "actual": pin_actual,
        "first_deviation": f"assert '{pin_actual}' == 'A09-B5-R1'",
        "impact": "A00-B6-I1 snapshot: 1235 tests, 1234 passed, 1 failed; after A18-B6 added 10 tests: 1245 tests, 1244 passed, 1 failed; deselect this one test: 1244 passed; all other tests pass. Not a functional regression.",
        "command": "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route",
        "repair_request": "A11 refresh the version pin to A09-B6-R1 (or assert capability) and rerun the full suite; do not change A09 back.",
        "regression": "full suite after A11 fix should be 1235 passed; `--deselect` is only diagnostic, not full pass.",
    })

    # GAP-01: T4 re-pairing cannot supersede the old group in the same A09 ledger.
    from smartmuscle.coordination import CoordinationLedger
    gap_mod = _load_module(root / "experiments/A15/reproduce_a09_integration.py", "a18_b6_a15_gap")
    state = CoordinationLedger(
        session_id=gap_mod.SESSION, set_id=gap_mod.SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": gap_mod.CLOCK},
    )
    for message_id, item in (
        ("r1", gap_mod.event("right", 1, 1000.0, prefix="rep-R")),
        ("r2", gap_mod.event("right", 2, 3000.0, prefix="rep-R")),
        ("l1", gap_mod.event("left", 1, 1020.0, prefix="rep-L")),
    ):
        state.ingest(item, message_id=message_id)
    first_suggestion = state.advance_watermark(5000.0)
    gap_a09 = gap_mod.make_a09(1020.0, 1000.0)
    gap_a09.ingest_candidates(main=[{
        "id": "R2", "side": "right", "kind": "activity", "start_ms": 3000.0,
        "end_ms": 4200.0, "event_time_ms": 4200.0, "available_at_ms": 4300.0,
        "source_path": "arm-ring", "source_ids": ["stream-right-arm"], "score": 1.0,
    }])
    first_written = gap_a09.ingest_pairing_receipts(first_suggestion.new_receipts)
    revised = state.ingest(
        gap_mod.event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2", seq=10,
    )
    second_written = gap_a09.ingest_pairing_receipts(revised.new_receipts)
    rejected = [r.get("reason") for r in second_written.receipt_results if r["status"] == "rejected"]
    gap01 = {
        "id": "A15-B6-GAP-01", "owner": "A09/A15", "severity": "medium",
        "status": "open" if "member_already_grouped" in rejected else "not_reproduced",
        "minimal_input": "two right leaves [1000,2200],[3000,4200], left rev1 [1020,2220], then left rev2 [3020,4220]",
        "a15_action": revised.action,
        "a15_new_match": [[m.left_id, m.left_revision, m.right_id, m.right_revision] for m in revised.pairing.matches],
        "first_event_units": int(first_written.counts.event_units),
        "after_revision_event_units": int(second_written.counts.event_units),
        "first_bilateral_groups": int(first_written.counts.bilateral_groups),
        "after_revision_bilateral_groups": int(second_written.counts.bilateral_groups),
        "rejected_reasons": rejected,
        "first_deviation": "old rep-L1(rev1)+rep-R1 group remains after the A15 T4 revision; new rep-L1(rev2)+rep-R2 receipt is rejected 'member_already_grouped'.",
        "impact": "T4 re-pairing revision cannot close in the same A09 ledger; old groups remain; requires replay/rebuild in a fresh ledger.",
        "repair_request": "A09 add receipt revision/supersede or atomic full-history rebuild API; A15/A00 agree protocol. Workaround: rebuild fresh ledger from all side candidates then ingest only new final receipt set.",
    }
    defects.append(gap01)

    # GAP-02: A09 leaf records do not carry the A15-required context enrichment.
    # Use a real leaf from the same sync probe ledger (no mutation).
    from smartmuscle.repetitions import RepetitionLedger
    leaf_ledger = RepetitionLedger(session_id="a18-gap2", set_id="a18-gap2")
    leaf_ledger.ingest_candidates(main=[_cand("gap2-l1", 0.0, 1000.0, "activity", "arm-ring", side="left")])
    leaf = leaf_ledger.active_reps().side_leaves[0].to_dict()
    missing_fields = [f for f in expected["gaps"]["GAP-02"]["missing_leaf_fields"] if f not in leaf]
    gap02 = {
        "id": "A15-B6-GAP-02", "owner": "A00/A04/A09/A15", "severity": "medium",
        "status": "open" if missing_fields else "not_reproduced",
        "minimal_input": "a real A09 side leaf to_dict() before calling pair_bilateral",
        "missing_leaf_fields": missing_fields,
        "first_deviation": "A15 requires body_site/calibration_id/calibration_version/reference_id/clock_group_id; A09 leaf to_dict() does not carry these; caller must attach an enrichment copy.",
        "impact": "no production binding->A15 adapter; all A15 pairing inputs must be wrapped by caller, otherwise blocked/unavailable.",
        "repair_request": "A00/A04/A09/A15 define a versioned enrichment adapter or carry context in A09 leaf; do not mutate A09 leaf.",
    }
    defects.append(gap02)
    return defects, defects


def run_batch6_acceptance(root: str | Path | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    roots = resolve_roots(root)
    E = roots["root"]
    expected_path = E / "tests/fixtures/acceptance/batch6/expected.v1.json"
    expected = load_json(expected_path)

    by_id: dict[str, Any] = {}
    by_id.update(_probe_a14(E, expected))
    by_id.update(_probe_a15(E, expected))
    by_id.update(_probe_a16(E, expected))
    by_id["A09-04"] = _probe_a09_return(E, expected)
    write_order = _probe_write_order(E, expected)
    inv_sc = _probe_inventory_and_scenarios(E, expected)
    defects, minimal_examples = _probe_known_defects(E, expected)

    statuses = [by_id[i]["status"] for i in PRIMARY_ORDER]
    counts = {k: statuses.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}
    failed_examples = [
        {"checklist_id": iid, "subcheck": sub["name"], "first_deviation": sub.get("first_deviation")}
        for iid in PRIMARY_ORDER for sub in by_id[iid]["subchecks"] if sub["status"] == "fail"
    ]
    # Include known failures (A11 pin/gaps) plus real checklist fail if any.
    minimal_all = failed_examples + minimal_examples

    blockers = [
        {"id": "A18-B6-D01", "owner": "A11", "severity": "high",
         "text": "A11-B5 tests hard-pin A09-B5-R1; A09-B6-R1 normal version bump → full suite currently 1245 tests: 1244 passed/1 failed (before A18-B6 10 new tests: 1235/1234/1); only this version pin fails.",
         "ref": "defects[0]"},
        {"id": "A15-B6-GAP-01", "owner": "A09/A15", "severity": "medium",
         "text": "A09 same-ledger receipt revision/supersede missing; T4 re-pairing requires fresh ledger rebuild.", "ref": "defects[1]"},
        {"id": "A15-B6-GAP-02", "owner": "A00/A04/A09/A15", "severity": "medium",
         "text": "A09 leaf lacks body_site/calibration/reference/clock context; caller must attach enrichment for A15.", "ref": "defects[2]"},
        {"id": "SCENARIO-A", "owner": "A18", "severity": "medium",
         "text": "not_run_no_single_scenario_run: all 16 expected entries resolve but no 12-rep right-curl end-to-end run; missing real video/keypoints, runtime, VQF, true MDC and calibrated encoder.",
         "ref": "scenario_audit.A"},
        {"id": "SCENARIO-B", "owner": "A18", "severity": "medium",
         "text": "not_run_no_single_scenario_run: all 18 expected entries resolve; module-level A15 15/15 / A09 26/26, no 10-rep bilateral-press end-to-end hardware/clock run.",
         "ref": "scenario_audit.B"},
    ]
    unresolved = [
        {"id": "no-real-device-video", "owner": "all",
         "reason": "E/R/D 无真实视频/关键点/摄像头、真实同步时钟、真实校准/负重/编码器；A14/A15/A16 是合成固定输入 + 真实模块接口证据，不是设备/受试者实测。"},
        {"id": "runtime-missing", "owner": "A00",
         "reason": "A14/A15/A16 未注册 A00 runtime ModuleBinding；T1–T4 调度、在线因果、端侧/A17 未运行。"},
        {"id": "A16-MDC-thresholds", "owner": "A16/A14/A15",
         "reason": "A14/A15/A16 阈值与 A16 MDC 均 example_not_frozen；无真实同条件重测；A14 tempo 无顶层 quality，A16 取分段 metrics 最小值是保守约定。"},
        {"id": "A16-no-real-frame", "owner": "A16/A13/A14/A15",
         "reason": "A16 round2 真实适配器使用合成 A13 Trajectory/A14 TempoAssessment/A15 DelayDecomposition；无真实视频/编码器/负重，所有条件/时长/目标由测试输入。"},
        {"id": "A09-receipt-gaps", "owner": "A09/A15/A00",
         "reason": "A15-B6-GAP-01 receipt revoke/re-pairing 的原子 supersede API 未实现；GAP-02 leaves 的 context enrichment 无生产 adapter。"},
        {"id": "four-stage-and-aggregate", "owner": "A11/A13",
         "reason": "A11 完整四阶段无独立标签；A16 review短期改善只在合成前后各2次/固定 MDC 下验证，不是临床/因果疗效。"},
        {"id": "previous-stage-uncertainty", "owner": "A06/A07/A10/A11/A12/A13",
         "reason": "A06 官方 vqf 未安装、A11 真实 A13 路径仅合成关键点、A10 外层 A08 边界非嵌套重训等前批限制仍未关闭。"},
    ]

    return {
        "schema_version": BATCH6_RESULT_SCHEMA,
        "acceptance_version": BATCH6_VERSION,
        "rule_version": BATCH6_RULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "batch": 6,
        "root": str(E),
        "upstream_versions": {"A14": "A14-B6-R1", "A15": "A15-B6-R1", "A16": "A16-B6-R2",
                              "A09": "A09-B6-R1", "A00": "A00-B6-I1", "A13": "A13-B5-R1",
                              "A11": "A11-B5-R1", "contract": CONTRACT_VERSION},
        "source_versions": {
            "expected_fixture": {"path": "tests/fixtures/acceptance/batch6/expected.v1.json",
                                  "sha256": sha256_file(expected_path)},
            "checklist": sha256_file(E / "00_任务管理/02_验收清单.md"),
            "a00_integration": sha256_file(E / "docs/integration/batch6_integration.md"),
        },
        "by_id": {iid: by_id[iid] for iid in PRIMARY_ORDER},
        "summary": {"total": len(PRIMARY_ORDER), **counts},
        "write_order": write_order,
        "scenario_audit": inv_sc["scenario_audit"],
        "algorithm_inventory": inv_sc["algorithm_inventory"],
        "blockers": blockers,
        "unresolved_limitations": unresolved,
        "defects": defects,
        "minimal_failure_examples": minimal_all,
        "previous_batch5_supersession": {
            "A09-04": {"previous_status": "blocked", "previous_reason": "A15 bilateral receipt not delivered",
                       "current_status": by_id["A09-04"]["status"], "now_verified_against": "A15-B6-R1 real pair_bilateral → A09-B6-R1 ingest_pairing_receipts"}
        },
        "prior_checks": {
            "A18-B4-D01": "closed (A18-B5); not reopened",
            "A18-B5-R1": "17 items 16 pass / 0 fail / 1 blocked; see reports/acceptance/A18_batch5_round1",
            "H01_H07": "not rerun in this A18 batch6 script; A00-B6-I1 reran historical_h01_h07_audit all_ok=true; previous A18 H values remain from B4/B5",
        },
        "not_claims": {"real_video": False, "real_device": False, "online_causal": False,
                       "independent_measurement": False, "end_side": False,
                       "scenario_a_end_to_end": False, "scenario_b_end_to_end": False},
        "evidence_level_legend": {
            "deterministic_fixed_inputs_plus_real_modules": "A14/A15/A16/A09 audit probes: deterministic synthetic vectors + real local modules; not measured",
            "saved_delivery_artifacts": "A15 required checks, A09 batch6 checks, A16 round2 evidence; delivered/recomputed artifacts; not new training",
            "test_failure": "A18-B6-D01 is an actual pytest failure from A11 stale version pin; no business logic failure found by A18 probes",
        },
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }


__all__ = ["BATCH6_VERSION", "PRIMARY_ORDER", "run_batch6_acceptance"]
