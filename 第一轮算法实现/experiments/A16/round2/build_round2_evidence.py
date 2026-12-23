#!/usr/bin/env python3
"""Build A16 round-2 evidence: real A14/A13/A15 module calls on synthetic inputs.

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A16/round2/build_round2_evidence.py

This script only writes inside experiments/A16/round2/.  All numerical inputs
are deterministic synthetic vectors; the local A14/A13/A15 modules are real.
No network, no model, no measured subject data.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coaching import (  # noqa: E402
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    MODULE_VERSION,
    CoachingLedger,
    bilateral_onset_evidence,
    compensation_evidence,
    decide_feedback,
    review_rep_from_vision,
    review_response,
    rom_evidence,
    run_coaching_cycle,
    tempo_evidence,
)
from smartmuscle.coordination import decompose_delays  # noqa: E402
from smartmuscle.performance import (  # noqa: E402
    assess_tempo,
    build_reference_observation,
    estimate_velocity_loss,
)
from smartmuscle.vision import assess_rom, extract_trajectory  # noqa: E402

from tests.unit.A13.a13_helpers import (  # noqa: E402
    PHI,
    curl_series,
    full_target,
    rep as a13_rep,
)
from tests.unit.A14.a14_helpers import (  # noqa: E402
    TEMPO_CONDITIONS,
    VELOCITY_QUERY,
    tempo_goal,
    tempo_rep,
    tempo_snapshot,
    velocity_observation,
    velocity_trajectory,
)
from tests.unit.A15.a15_helpers import delay_pair  # noqa: E402
from tests.unit.A16.a16_helpers import (  # noqa: E402
    make_conditions,
    make_rep,
    make_review_prompt,
)

OUT = Path(__file__).resolve().parent


def _write(name: str, payload: object) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str)
    (OUT / name).write_text(text + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def _lean_trajectory(lean_deg: float):
    frames = curl_series([(45.0, 165.0)])
    mutated = []
    for frame in frames:
        copy = dict(frame)
        copy["keypoints"] = {key: dict(value) for key, value in frame["keypoints"].items()}
        copy["keypoints"]["right_hip"]["x"] = (
            600.0 + 300.0 * math.tan(math.radians(lean_deg))
        ) / 1280.0
        mutated.append(copy)
    return extract_trajectory(mutated, "side", "right")


def _rotated_arm_trajectory(
    phi_deg: float, amplitude: tuple[float, float], *, time_shift_ms: float = 0.0
):
    delta = math.radians(phi_deg) - PHI
    rotated = []
    for frame in curl_series([amplitude]):
        copy = dict(frame)
        copy["t_ms"] = float(frame["t_ms"]) + time_shift_ms
        copy["keypoints"] = {key: dict(value) for key, value in frame["keypoints"].items()}
        width, height = frame["width"], frame["height"]
        shoulder = frame["keypoints"]["right_shoulder"]
        sx, sy = shoulder["x"] * width, shoulder["y"] * height

        def rotate(point: dict) -> dict:
            x = point["x"] * width - sx
            y = point["y"] * height - sy
            return {
                "x": (sx + math.cos(delta) * x - math.sin(delta) * y) / width,
                "y": (sy + math.sin(delta) * x + math.cos(delta) * y) / height,
                "confidence": point["confidence"],
            }

        copy["keypoints"]["right_elbow"] = rotate(frame["keypoints"]["right_elbow"])
        copy["keypoints"]["right_wrist"] = rotate(frame["keypoints"]["right_wrist"])
        rotated.append(copy)
    return extract_trajectory(rotated, "side", "right")


def _a13_rom(trajectory, rep_id: str, *, start_ms: float = 0.0):
    return assess_rom(
        a13_rep(rep_id, start_ms, start_ms + 1200.0), full_target(), trajectory
    )


def _decision_summary(decision) -> dict:
    return {
        "status": decision.status,
        "selected": decision.selected,
        "reason": decision.reason,
        "feedback": decision.feedback,
        "dedupe_key": decision.dedupe_key,
        "candidates": [
            {
                "code": row["code"],
                "eligible": row["eligible"],
                "suppression_reason": row["suppression_reason"],
                "evidence_ids": row["evidence_ids"],
            }
            for row in decision.candidates
        ],
    }


def build_rom_evidence() -> dict:
    below_traj = extract_trajectory(curl_series([(75.0, 165.0)]), "side", "right")
    below_result = _a13_rom(below_traj, "rep-current")
    assert below_result.status == "below_target"
    below_evidence = rom_evidence(below_result, available_at_ms=1500.0)
    below_decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [below_evidence], []
    )
    assert below_decision.selected == "rom_short"

    achieved_result = _a13_rom(
        extract_trajectory(curl_series([(45.0, 165.0)]), "side", "right"), "rep-current"
    )
    achieved_evidence = rom_evidence(achieved_result, available_at_ms=1500.0)
    achieved_decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [achieved_evidence], []
    )
    assert achieved_decision.selected is None

    occluded_result = _a13_rom(
        extract_trajectory(curl_series([(45.0, 165.0)], occluded_cycles=[0]), "side", "right"),
        "rep-current",
    )
    occluded_evidence = rom_evidence(occluded_result, available_at_ms=1500.0)
    occluded_decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [occluded_evidence], []
    )
    assert occluded_decision.selected is None

    return {
        "below_target": {
            "a13_status": below_result.status,
            "a13_rom_deg": below_result.rom,
            "evidence": below_evidence,
            "decision": _decision_summary(below_decision),
        },
        "achieved": {
            "a13_status": achieved_result.status,
            "a13_rom_deg": achieved_result.rom,
            "evidence_status": achieved_evidence["status"],
            "decision_selected": achieved_decision.selected,
        },
        "occluded_unknown": {
            "a13_status": occluded_result.status,
            "a13_reason": occluded_result.reason,
            "evidence_status": occluded_evidence["status"],
            "decision_selected": occluded_decision.selected,
        },
    }


def build_tempo_evidence() -> dict:
    snapshot = tempo_snapshot()
    fast_result = assess_tempo(
        tempo_rep(eccentric_ms=1500.0), tempo_goal(eccentric_ms=3000.0), snapshot
    )
    fast_evidence = tempo_evidence(fast_result, available_at_ms=6100.0)
    fast_decision = decide_feedback(
        make_rep(
            "rep-current",
            session_id="sess-1",
            decision_time_ms=6500.0,
            conditions=TEMPO_CONDITIONS,
        ),
        [fast_evidence],
        [],
    )
    assert fast_decision.selected == "lowering_fast"

    normal_result = assess_tempo(
        tempo_rep(eccentric_ms=3000.0), tempo_goal(eccentric_ms=3000.0), snapshot
    )
    normal_evidence = tempo_evidence(normal_result, available_at_ms=6100.0)
    normal_decision = decide_feedback(
        make_rep(
            "rep-current",
            session_id="sess-1",
            decision_time_ms=6500.0,
            conditions=TEMPO_CONDITIONS,
        ),
        [normal_evidence],
        [],
    )

    missing_result = assess_tempo(
        tempo_rep(eccentric_ms=1500.0, include_eccentric=False),
        tempo_goal(eccentric_ms=3000.0),
        snapshot,
    )
    missing_evidence = tempo_evidence(missing_result, available_at_ms=6100.0)

    return {
        "fast_eccentric_1500_of_target_3000": {
            "a14_status": fast_result.status,
            "a14_eccentric_pct": [
                d.deviation_pct for d in fast_result.phase_deviations if d.phase == "eccentric"
            ][0],
            "a16_tempo_ratio": fast_evidence["payload"]["tempo_ratio"],
            "a16_quality": fast_evidence["quality"],
            "decision": _decision_summary(fast_decision),
        },
        "normal_eccentric_3000_of_3000": {
            "a14_status": normal_result.status,
            "a16_tempo_ratio": normal_evidence["payload"]["tempo_ratio"],
            "decision_selected": normal_decision.selected,
            "suppression_reason": next(
                row["suppression_reason"]
                for row in normal_decision.candidates
                if row["code"] == "lowering_fast"
            ),
        },
        "missing_eccentric": {
            "a14_status": missing_result.status,
            "a16_status": missing_evidence["status"],
            "a16_tempo_ratio": missing_evidence["payload"]["tempo_ratio"],
        },
    }


def build_compensation_evidence() -> dict:
    leaned = _lean_trajectory(20.0)
    evidence = compensation_evidence(leaned, available_at_ms=1500.0, rep_id="rep-current")
    decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [evidence], []
    )
    assert decision.selected == "compensation_obvious"

    occluded_traj = extract_trajectory(
        curl_series([(45.0, 165.0)], hip_confidence=0.1), "side", "right"
    )
    occluded = compensation_evidence(
        occluded_traj, available_at_ms=1500.0, rep_id="rep-current"
    )
    occluded_decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [occluded], []
    )
    return {
        "lean_20deg": {
            "evidence_status": evidence["status"],
            "trunk_lean_back_deg": evidence["payload"]["trunk_lean_back_deg"],
            "upper_arm_forward_deg": evidence["payload"]["upper_arm_forward_deg"],
            "hip_visible": evidence["payload"]["hip_visible"],
            "decision": _decision_summary(decision),
        },
        "hip_occluded": {
            "evidence_status": occluded["status"],
            "evidence_reason": occluded.get("reason"),
            "hip_visible": occluded["payload"]["hip_visible"],
            "decision_selected": occluded_decision.selected,
            "decision_status": occluded_decision.status,
        },
    }


def build_vision_review() -> dict:
    conditions = make_conditions()

    def vision_pair(phi: float, amplitude: tuple[float, float], prefix: str,
                    set_id: str, prompted: bool = False):
        base_shift = {"pre": 5000.0, "post": 11000.0}.get(prefix, 20000.0)
        reps = []
        for number in (1, 2):
            rep_id = f"rep-{prefix}-{number}"
            shift = base_shift + (number - 1) * 2000.0
            trajectory = _rotated_arm_trajectory(phi, amplitude, time_shift_ms=shift)
            reps.append(
                review_rep_from_vision(
                    rep_id,
                    trajectory,
                    rom_result=_a13_rom(trajectory, rep_id, start_ms=shift),
                    set_id=set_id,
                    session_id="sess-1",
                    subject_id="subject-1",
                    conditions=conditions,
                    available_at_ms=float(shift + 1700.0),
                    prompted=prompted,
                )
            )
        return reps

    pre = vision_pair(25.0, (45.0, 165.0), "pre", "set-1")
    post = vision_pair(19.0, (45.0, 165.0), "post", "set-1")
    prompt = make_review_prompt(
        pre,
        target_metric="upper_arm_trunk_deg",
        set_id="set-1",
        conditions=conditions,
    )
    improved = review_response(prompt, post)
    assert improved.status == "short_term_improvement_observed"

    shrunk = vision_pair(19.0, (75.0, 165.0), "post", "set-1")
    blocked = review_response(prompt, shrunk)
    assert blocked.status == "not_confirmed" and "rom_shrunk" in blocked.reasons

    nxt = vision_pair(19.0, (45.0, 165.0), "next", "set-2", prompted=False)
    maintained = review_response(prompt, nxt)

    prompted = vision_pair(19.0, (45.0, 165.0), "prompted", "set-2", prompted=True)
    not_eligible = review_response(prompt, prompted)

    occluded_post = []
    for number in (1, 2):
        shift = 11000.0 + (number - 1) * 2000.0
        occluded_frames = curl_series([(45.0, 165.0)], hip_confidence=0.1)
        for frame in occluded_frames:
            frame["t_ms"] = float(frame["t_ms"]) + shift
        occluded_traj = extract_trajectory(occluded_frames, "side", "right")
        occluded_post.append(
            review_rep_from_vision(
                f"rep-occ-{number}",
                occluded_traj,
                rom_result=_a13_rom(occluded_traj, f"rep-occ-{number}", start_ms=shift),
                set_id="set-1",
                session_id="sess-1",
                subject_id="subject-1",
                conditions=conditions,
                available_at_ms=float(shift + 1700.0),
            )
        )
    pending = review_response(prompt, occluded_post)

    return {
        "pre_metrics": {
            key: {k: value.get(k) for k in ("value", "quality", "status")}
            for key, value in pre[0]["metrics"].items()
        },
        "post_metrics": {
            key: {k: value.get(k) for k in ("value", "quality", "status")}
            for key, value in post[0]["metrics"].items()
        },
        "short_term_improvement": {
            "status": improved.status,
            "changes": improved.changes,
            "mdc_valid": improved.mdc_valid,
            "reasons": list(improved.reasons),
            "pre_window": improved.pre_window,
            "post_window": improved.post_window,
            "causal_claim": improved.causal_claim,
        },
        "rom_shrink_fake_improvement": {
            "status": blocked.status,
            "reasons": list(blocked.reasons),
            "changes": blocked.changes,
        },
        "next_set_unprompted": {
            "status": maintained.status,
            "scope": maintained.scope,
            "source_set_ids": list(maintained.source_set_ids),
            "changes": maintained.changes,
            "reasons": list(maintained.reasons),
        },
        "next_set_prompted": {
            "status": not_eligible.status,
            "reasons": list(not_eligible.reasons),
        },
        "hip_occlusion": {
            "status": pending.status,
            "reasons": list(pending.reasons),
            "improved": pending.improved,
        },
    }


def build_bilateral_evidence() -> dict:
    decomposition = decompose_delays(
        delay_pair(), {"onset_diff_ms": 40.0, "up_diff_ms": 60.0}
    )
    evidence = bilateral_onset_evidence(
        decomposition,
        available_at_ms=3000.0,
        quality=0.9,
        view_qualified=True,
        amplitude_comparable=True,
    )
    decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=3500.0), [evidence], []
    )
    assert decision.selected == "bilateral_onset_lag"
    not_qualified = bilateral_onset_evidence(
        decomposition,
        available_at_ms=3000.0,
        quality=0.9,
        view_qualified=False,
        amplitude_comparable=True,
    )
    no_claim = decompose_delays(delay_pair())
    no_claim_evidence = bilateral_onset_evidence(
        no_claim,
        available_at_ms=3000.0,
        quality=0.9,
        view_qualified=True,
        amplitude_comparable=True,
    )
    return {
        "a15_onset_claim": decomposition.onset.claim,
        "a15_onset_difference_ms": decomposition.onset.value,
        "a15_interval": [decomposition.onset.lower, decomposition.onset.upper],
        "evidence": evidence,
        "decision": _decision_summary(decision),
        "view_not_qualified": {
            "candidate_suppression": next(
                row["suppression_reason"]
                for row in decide_feedback(
                    make_rep("rep-current", decision_time_ms=3500.0),
                    [not_qualified],
                    [],
                ).candidates
                if row["code"] == "bilateral_onset_lag"
            )
        },
        "no_uncertainty_bound": {
            "a15_claim": no_claim.onset.claim,
            "a16_evidence_status": no_claim_evidence["status"],
            "a16_reason": no_claim_evidence["payload"]["evidence_reason"],
        },
    }


def _ledger_with_tempo_history() -> CoachingLedger:
    ledger = CoachingLedger("sess-1")
    for number, value in ((1, 0.4), (2, 0.5), (3, 0.6)):
        result = ledger.update_reference(
            {
                "rep_id": f"rep-{number}",
                "session_id": "sess-1",
                "set_id": "set-1",
                "revision": 1,
                "conditions": TEMPO_CONDITIONS,
                "observations": [velocity_observation(f"rep-{number}", number, value)],
            }
        )
        assert result.accepted is True
    return ledger


def _tempo_context() -> dict:
    return {
        "subject_id": "subject-1",
        "session_id": "sess-1",
        "conditions": dict(TEMPO_CONDITIONS),
        "day_id": "2026-12-21",
        "set_id": "set-1",
        "condition_profile": "tempo",
        "metric_queries": [dict(VELOCITY_QUERY)],
    }


def build_cycle_evidence() -> dict:
    ledger = _ledger_with_tempo_history()
    context = _tempo_context()
    seed = ledger.get_reference(context, 10000.0)
    seed_dict = seed.to_dict()
    velocity = estimate_velocity_loss(
        velocity_trajectory(0.4, start_ms=4000.0, end_ms=5000.0), seed
    )
    update_obs = build_reference_observation(
        velocity,
        available_at_ms=5500.0,
        conditions=TEMPO_CONDITIONS,
        day_id="2026-12-21",
        subject_id="subject-1",
    )
    assert update_obs is not None
    rom_traj = extract_trajectory(curl_series([(75.0, 165.0)]), "side", "right")
    rom_result = _a13_rom(rom_traj, "rep-current")
    rom_ev = rom_evidence(rom_result, available_at_ms=5500.0)

    calls: list[str] = []
    original_get = ledger.get_reference
    original_decide = ledger.decide_feedback
    original_update = ledger.update_reference

    def recording_get(*args, **kwargs):
        calls.append("get_reference")
        return original_get(*args, **kwargs)

    def recording_decide(*args, **kwargs):
        calls.append("decide_feedback")
        return original_decide(*args, **kwargs)

    def recording_update(*args, **kwargs):
        calls.append("update_reference")
        return original_update(*args, **kwargs)

    ledger.get_reference = recording_get
    ledger.decide_feedback = recording_decide
    ledger.update_reference = recording_update

    def evidence_factory(snapshot):
        assert snapshot is seed
        tempo = assess_tempo(
            tempo_rep(eccentric_ms=1500.0),
            tempo_goal(eccentric_ms=3000.0),
            snapshot,
        )
        assert tempo.reference.revision == 1
        return [rom_ev, tempo_evidence(tempo, available_at_ms=5500.0)]

    result = run_coaching_cycle(
        ledger,
        context,
        10000.0,
        make_rep(
            "rep-current",
            session_id="sess-1",
            set_id="set-1",
            decision_time_ms=6000.0,
            conditions=TEMPO_CONDITIONS,
            ordinal=4,
            message_id="round2-current-rep",
        ),
        evidence_factory=evidence_factory,
        update_rep={
            "rep_id": "rep-current",
            "session_id": "sess-1",
            "set_id": "set-1",
            "revision": 1,
            "conditions": TEMPO_CONDITIONS,
            "observations": [update_obs],
        },
    )
    feedback_log_after_cycle = ledger.feedback_log()
    after = original_get(context, 10000.0)
    after_feedback_log = ledger.feedback_log()
    assert list(calls) == ["get_reference", "decide_feedback", "update_reference"]
    assert result.reference_update is not None and result.reference_update.accepted
    assert list(result.order) == ["get_reference", "decide_feedback", "update_reference"]
    assert after.revision == 2
    assert result.snapshot.to_dict() == seed_dict
    assert feedback_log_after_cycle == after_feedback_log
    return {
        "calls": list(calls),
        "order": list(result.order),
        "decision": _decision_summary(result.decision),
        "feedback_count": len(feedback_log_after_cycle),
        "feedback_log_unchanged_after_read_and_review": feedback_log_after_cycle == after_feedback_log,
        "snapshot_before": {
            "revision": result.snapshot.revision,
            "value_mps": result.snapshot.value("concentric_mean_velocity_mps"),
            "n_valid": result.snapshot.metric("concentric_mean_velocity_mps").n_valid,
            "snapshot_id": result.snapshot.snapshot_id,
        },
        "snapshot_after": {
            "revision": after.revision,
            "value_mps": after.value("concentric_mean_velocity_mps"),
            "n_valid": after.metric("concentric_mean_velocity_mps").n_valid,
            "snapshot_id": after.snapshot_id,
        },
        "decision_snapshot_matches_frozen_snapshot": result.decision.snapshot_id
        == result.snapshot.snapshot_id,
        "reference_update": result.reference_update.to_dict(),
        "a14_velocity_loss_pct": velocity.velocity_loss_pct,
        "a14_reference_revision": velocity.reference.revision,
        "eligible_candidates": [
            row["code"] for row in result.decision.candidates if row["eligible"]
        ],
        "old_snapshot_unchanged": result.snapshot.to_dict() == seed_dict,
    }


def build_frozen_cycle_evidence() -> dict:
    ledger = CoachingLedger("sess-1")
    rep = make_rep(
        "rep-frozen",
        session_id="sess-1",
        set_id="set-1",
        decision_time_ms=6000.0,
        conditions=TEMPO_CONDITIONS,
        suspected_merge=True,
    )
    observation = velocity_observation("rep-frozen", 9, 0.45)
    ev = {
        "evidence_id": "ev-rom",
        "kind": "rom_assessment",
        "status": "available",
        "quality": 0.9,
        "available_at_ms": 5500.0,
        "payload": {"rom_class": "below_target"},
        "rep_id": "rep-frozen",
    }
    result = run_coaching_cycle(
        ledger,
        _tempo_context(),
        10000.0,
        rep,
        evidence=[ev],
        update_rep={
            "rep_id": "rep-frozen",
            "session_id": "sess-1",
            "set_id": "set-1",
            "revision": 1,
            "conditions": TEMPO_CONDITIONS,
            "observations": [observation],
        },
    )
    assert result.decision.status == "frozen_suspected_merge"
    assert result.reference_update is None
    return {
        "decision_status": result.decision.status,
        "decision_reason": result.decision.reason,
        "order": list(result.order),
        "skipped_update_reason": result.skipped_update_reason,
        "n_observations": ledger.snapshot()["n_observations"],
        "feedback_count": len(ledger.feedback_log()),
    }


def main() -> int:
    evidence = {
        "evidence_kind": "synthetic fixed vectors + real local A14/A13/A15/A16 modules; not measured subject data",
        "versions": {
            "module": MODULE_VERSION,
            "algorithm": ALGORITHM_VERSION,
            "config": CONFIG_VERSION,
            "contract": "1.0.0",
        },
        "rom_a13": build_rom_evidence(),
        "tempo_a14": build_tempo_evidence(),
        "compensation_a13": build_compensation_evidence(),
        "review_vision_a13": build_vision_review(),
        "bilateral_a15": build_bilateral_evidence(),
        "cycle_order_a14": build_cycle_evidence(),
        "frozen_suspected_merge": build_frozen_cycle_evidence(),
    }
    _write("round2_integration_evidence.json", evidence)

    # Upstream read-only snapshot used for this round (hashes only).
    upstream = [
        "smartmuscle/performance/__init__.py",
        "smartmuscle/performance/types.py",
        "smartmuscle/performance/observation.py",
        "smartmuscle/performance/reference.py",
        "smartmuscle/performance/tempo.py",
        "smartmuscle/performance/velocity.py",
        "smartmuscle/performance/moment.py",
        "smartmuscle/performance/candidate.py",
        "smartmuscle/performance/config.py",
        "smartmuscle/performance/ledger.py",
        "smartmuscle/performance/windows.py",
        "smartmuscle/vision/types.py",
        "smartmuscle/vision/rom.py",
        "smartmuscle/vision/trajectory.py",
        "smartmuscle/coordination/models.py",
        "smartmuscle/coordination/delays.py",
        "docs/modules/A14.md",
        "docs/modules/A15.md",
        "reports/handoff/A14_交接报告.md",
        "reports/handoff/A15_交接报告.md",
        "tests/unit/A14/a14_helpers.py",
        "tests/unit/A13/a13_helpers.py",
        "tests/unit/A15/a15_helpers.py",
    ]
    lines = []
    for rel in upstream:
        path = ROOT / rel
        if path.exists():
            lines.append(f"{_sha256(path)}  {rel}")
    (OUT / "upstream_snapshot.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("A16 round2 evidence written to", OUT)
    print("order:", evidence["cycle_order_a14"]["order"])
    print("selected:", evidence["cycle_order_a14"]["decision"]["selected"])
    print("before:", evidence["cycle_order_a14"]["snapshot_before"])
    print("after:", evidence["cycle_order_a14"]["snapshot_after"])
    print("review improvement:", evidence["review_vision_a13"]["short_term_improvement"]["status"])
    print("review shrink:", evidence["review_vision_a13"]["rom_shrink_fake_improvement"]["status"])
    print("next set:", evidence["review_vision_a13"]["next_set_unprompted"]["status"])
    print("bilateral:", evidence["bilateral_a15"]["decision"]["selected"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
