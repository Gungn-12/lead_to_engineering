"""A16 round 2: consume real A14/A13/A15 results and verify causal ordering."""

from __future__ import annotations

import math

import pytest

from a16_helpers import (
    make_conditions,
    make_rep,
    make_review_prompt,
)

from tests.unit.A13.a13_helpers import (
    PHI,
    curl_series,
    full_target,
    rep as a13_rep,
)
from tests.unit.A14.a14_helpers import (
    TEMPO_CONDITIONS,
    VELOCITY_QUERY,
    tempo_goal,
    tempo_rep,
    tempo_snapshot,
    velocity_observation,
    velocity_trajectory,
)
from tests.unit.A15.a15_helpers import delay_pair

from smartmuscle.coaching import (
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
from smartmuscle.coordination import decompose_delays
from smartmuscle.performance import (
    assess_tempo,
    build_reference_observation,
    estimate_velocity_loss,
)
from smartmuscle.vision import assess_rom, extract_trajectory


# --------------------------------------------------------------- A13 adapters


def _a13_trajectory(amplitudes=((45.0, 165.0),), *, lean_deg: float | None = None, hip_confidence: float | None = None):
    kwargs = {}
    if hip_confidence is not None:
        kwargs["hip_confidence"] = hip_confidence
    frames = curl_series(list(amplitudes), **kwargs)
    if lean_deg is not None:
        mutated = []
        for frame in frames:
            copy = dict(frame)
            copy["keypoints"] = {key: dict(value) for key, value in frame["keypoints"].items()}
            copy["keypoints"]["right_hip"]["x"] = (
                600.0 + 300.0 * math.tan(math.radians(lean_deg))
            ) / 1280.0
            mutated.append(copy)
        frames = mutated
    return extract_trajectory(frames, "side", "right")


def _a13_rom(trajectory, rep_id: str, *, variant: str = "full", start_ms: float = 0.0):
    return assess_rom(
        a13_rep(rep_id, start_ms, start_ms + 1200.0, variant=variant),
        full_target(),
        trajectory,
    )


def _rotated_arm_trajectory(
    phi_deg: float, amplitudes=((45.0, 165.0),), *, time_shift_ms: float = 0.0
):
    """Rotate elbow+wrist about the shoulder in pixel space (same elbow angle)."""

    delta = math.radians(phi_deg) - PHI
    rotated = []
    for frame in curl_series(list(amplitudes)):
        copy = dict(frame)
        copy["t_ms"] = frame["t_ms"] + time_shift_ms
        copy["keypoints"] = {key: dict(value) for key, value in frame["keypoints"].items()}
        width, height = frame["width"], frame["height"]
        shoulder = frame["keypoints"]["right_shoulder"]
        sx, sy = shoulder["x"] * width, shoulder["y"] * height

        def rotate(point):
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


def test_rom_evidence_consumes_real_a13_result_for_amplitude_prompt():
    trajectory = _a13_trajectory(((75.0, 165.0),))
    result = _a13_rom(trajectory, "rep-current")
    assert result.status == "below_target"
    evidence = rom_evidence(result, available_at_ms=1500.0)
    assert evidence["kind"] == "rom_assessment"
    assert evidence["status"] == "available"
    assert evidence["payload"]["rom_class"] == "below_target"
    assert evidence["payload"]["rom"] == pytest.approx(90.0, abs=1e-6)
    assert evidence["payload"]["classification_scope"] == "amplitude_only"
    assert evidence["rep_id"] == "rep-current"

    decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [evidence], []
    )
    assert decision.status == "issued"
    assert decision.selected == "rom_short"
    assert decision.feedback["basis_evidence_ids"] == [evidence["evidence_id"]]

    achieved = _a13_rom(_a13_trajectory(((45.0, 165.0),)), "rep-current")
    assert achieved.status == "achieved"
    none = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0),
        [rom_evidence(achieved, available_at_ms=1500.0)],
        [],
    )
    assert none.status == "no_actionable_candidate"
    assert none.selected is None

    occluded = _a13_rom(
        extract_trajectory(curl_series([(45.0, 165.0)], occluded_cycles=[0]), "side", "right"),
        "rep-current",
    )
    assert occluded.status == "unknown"
    occluded_evidence = rom_evidence(occluded, available_at_ms=1500.0)
    assert occluded_evidence["status"] == "pending"
    unknown = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [occluded_evidence], []
    )
    assert unknown.selected is None
    assert unknown.status == "no_actionable_candidate"


def test_tempo_evidence_consumes_real_a14_tempo_assessment():
    snapshot = tempo_snapshot()
    result = assess_tempo(
        tempo_rep(eccentric_ms=1500.0),
        tempo_goal(eccentric_ms=3000.0),
        snapshot,
    )
    eccentric = next(item for item in result.phase_deviations if item.phase == "eccentric")
    assert eccentric.observed_ms == pytest.approx(1500.0)
    assert eccentric.target_ms == pytest.approx(3000.0)
    evidence = tempo_evidence(result, available_at_ms=6100.0)
    assert evidence["kind"] == "tempo_assessment"
    assert evidence["status"] == "available"
    assert evidence["payload"]["tempo_ratio"] == pytest.approx(0.5, abs=1e-9)
    assert evidence["payload"]["active_slowdown"] is False

    rep = make_rep(
        "rep-current",
        session_id="sess-1",
        decision_time_ms=6500.0,
        conditions=TEMPO_CONDITIONS,
    )
    decision = decide_feedback(rep, [evidence], [])
    assert decision.selected == "lowering_fast"
    assert decision.feedback["feedback_key"] == "a16.slower_lowering.v1"
    assert decision.feedback["priority"] == 30

    normal = assess_tempo(
        tempo_rep(eccentric_ms=3000.0), tempo_goal(eccentric_ms=3000.0), snapshot
    )
    normal_evidence = tempo_evidence(normal, available_at_ms=6100.0)
    assert normal_evidence["payload"]["tempo_ratio"] == pytest.approx(1.0)
    normal_decision = decide_feedback(rep, [normal_evidence], [])
    assert normal_decision.selected is None
    assert "lowering_not_fast" in [
        row["suppression_reason"] for row in normal_decision.candidates
    ]

    missing = assess_tempo(
        tempo_rep(eccentric_ms=1500.0, include_eccentric=False),
        tempo_goal(eccentric_ms=3000.0),
        snapshot,
    )
    missing_evidence = tempo_evidence(missing, available_at_ms=6100.0)
    assert missing_evidence["status"] == "unavailable"
    assert missing_evidence["payload"]["tempo_ratio"] is None
    missing_decision = decide_feedback(rep, [missing_evidence], [])
    assert missing_decision.selected is None


def test_compensation_evidence_consumes_real_a13_trajectory_and_respects_hip_visibility():
    leaned = _a13_trajectory(lean_deg=20.0)
    evidence = compensation_evidence(
        leaned, available_at_ms=1500.0, rep_id="rep-current"
    )
    assert evidence["kind"] == "pose_review"
    assert evidence["status"] == "available"
    assert evidence["payload"]["trunk_lean_back_deg"] == pytest.approx(20.0, abs=1e-6)
    assert evidence["payload"]["hip_visible"] is True
    assert evidence["payload"]["compensation_obvious"] is True

    decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [evidence], []
    )
    assert decision.selected == "compensation_obvious"
    assert decision.feedback["feedback_key"] == "a16.arm_by_side.v1"

    occluded_traj = _a13_trajectory(hip_confidence=0.1)
    occluded = compensation_evidence(
        occluded_traj, available_at_ms=1500.0, rep_id="rep-current"
    )
    assert occluded["status"] == "unavailable"
    assert occluded.get("reason") == "hip_landmark_occluded"
    assert occluded["payload"]["hip_visible"] is False
    blocked = decide_feedback(
        make_rep("rep-current", decision_time_ms=2000.0), [occluded], []
    )
    assert blocked.selected is None
    assert blocked.feedback is None


def test_review_rep_from_vision_uses_real_a13_metrics_for_improvement_shrink_and_next_set():
    conditions = make_conditions()

    def vision_pair(phi, amplitude, prefix, set_id, prompted=False):
        base_shift = {"pre": 5000.0, "post": 11000.0}.get(prefix, 20000.0)
        reps = []
        for number in (1, 2):
            rep_id = f"rep-{prefix}-{number}"
            shift = base_shift + (number - 1) * 2000.0
            trajectory = _rotated_arm_trajectory(phi, (amplitude,), time_shift_ms=shift)
            rom_result = _a13_rom(trajectory, rep_id, start_ms=shift)
            reps.append(
                review_rep_from_vision(
                    rep_id,
                    trajectory,
                    rom_result=rom_result,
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
    assert pre[0]["metrics"]["upper_arm_trunk_deg"]["value"] == pytest.approx(13.540844097383497, abs=1e-9)
    assert post[0]["metrics"]["upper_arm_trunk_deg"]["value"] == pytest.approx(7.54084409738355, abs=1e-9)
    assert post[0]["metrics"]["elbow_rom_deg"]["value"] == pytest.approx(120.0, abs=1e-6)
    assert post[0]["metrics"]["trunk_lean_back_deg"]["value"] == pytest.approx(0.0, abs=1e-9)

    prompt = make_review_prompt(
        pre, target_metric="upper_arm_trunk_deg", set_id="set-1", conditions=conditions
    )
    improved = review_response(prompt, post)
    assert improved.status == "short_term_improvement_observed"
    assert improved.changes["target_deviation_delta"] == pytest.approx(6.0, abs=1e-6)
    assert improved.changes["elbow_rom_delta_deg"] == pytest.approx(0.0, abs=1e-6)
    assert improved.changes["trunk_lean_back_delta_deg"] == pytest.approx(0.0, abs=1e-6)

    # Fake improvement: the arm-trunk angle drops 6 deg but the elbow ROM shrinks 30 deg.
    shrunk = vision_pair(19.0, (75.0, 165.0), "post", "set-1")
    blocked = review_response(prompt, shrunk)
    assert blocked.status == "not_confirmed"
    assert "rom_shrunk" in blocked.reasons
    assert blocked.changes["elbow_rom_delta_deg"] < -3.0

    # Next set without prompt is evaluated independently, with source groups marked.
    nxt = vision_pair(19.0, (45.0, 165.0), "next", "set-2", prompted=False)
    maintained = review_response(prompt, nxt)
    assert maintained.status == "next_set_maintenance_observed"
    assert maintained.scope == "next_set_unprompted"
    assert set(maintained.source_set_ids) == {"set-1", "set-2"}

    prompted = vision_pair(19.0, (45.0, 165.0), "prompted", "set-2", prompted=True)
    not_eligible = review_response(prompt, prompted)
    assert not_eligible.status == "not_eligible_next_set_prompted"

    # Hip occlusion from the real A13 trajectory makes the review pending, never improved.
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
    assert pending.status == "pending"
    assert pending.improved is None
    assert any("hip_landmark_occluded" in reason for reason in pending.reasons)


# --------------------------------------------------------------- A15 adapter


def test_bilateral_onset_evidence_consumes_real_a15_delay_decomposition():
    decomposition = decompose_delays(
        delay_pair(), {"onset_diff_ms": 40.0, "up_diff_ms": 60.0}
    )
    assert decomposition.onset.claim == "left_started_later"
    evidence = bilateral_onset_evidence(
        decomposition,
        available_at_ms=3000.0,
        quality=0.9,
        view_qualified=True,
        amplitude_comparable=True,
    )
    assert evidence["kind"] == "bilateral_onset_lag"
    assert evidence["status"] == "available"
    assert evidence["payload"]["lagging_side"] == "left"
    assert evidence["payload"]["onset_difference_ms"] == pytest.approx(120.0)
    assert evidence["payload"]["uncertainty_ms"] == pytest.approx(40.0)
    assert evidence["payload"]["interval"] == [80.0, 160.0]

    decision = decide_feedback(
        make_rep("rep-current", decision_time_ms=3500.0), [evidence], []
    )
    assert decision.selected == "bilateral_onset_lag"
    assert decision.feedback["feedback_key"] == "a16.start_together.v1"
    assert decision.feedback["priority"] == 35
    assert decision.feedback["reason"] == "bilateral_onset_lag"

    # Without the caller's view/amplitude reliability checks it is not actionable.
    for change, expected in (
        ({"view_qualified": False}, "bilateral_view_not_qualified"),
        ({"amplitude_comparable": False}, "bilateral_amplitude_not_comparable"),
    ):
        kwargs = {
            "available_at_ms": 3000.0,
            "quality": 0.9,
            "view_qualified": True,
            "amplitude_comparable": True,
        }
        kwargs.update(change)
        ev = bilateral_onset_evidence(decomposition, **kwargs)
        d = decide_feedback(make_rep("rep-current", decision_time_ms=3500.0), [ev], [])
        assert d.selected is None
        assert expected in [row["suppression_reason"] for row in d.candidates]

    # No uncertainty bound -> A15 gives no claim -> not evidence for a prompt.
    no_claim = decompose_delays(delay_pair())
    assert no_claim.onset.claim is None
    ev = bilateral_onset_evidence(
        no_claim,
        available_at_ms=3000.0,
        quality=0.9,
        view_qualified=True,
        amplitude_comparable=True,
    )
    assert ev["status"] == "unavailable"
    d = decide_feedback(make_rep("rep-current", decision_time_ms=3500.0), [ev], [])
    assert d.selected is None


# ------------------------------------------------ get history -> decide -> update


def _ledger_with_tempo_history():
    ledger = CoachingLedger("sess-1")
    for number, value in ((1, 0.4), (2, 0.5), (3, 0.6)):
        obs = velocity_observation(f"rep-{number}", number, value)
        result = ledger.update_reference(
            {
                "rep_id": f"rep-{number}",
                "session_id": "sess-1",
                "set_id": "set-1",
                "revision": 1,
                "conditions": TEMPO_CONDITIONS,
                "observations": [obs],
            }
        )
        assert result.accepted is True
    return ledger


def _tempo_context():
    return {
        "subject_id": "subject-1",
        "session_id": "sess-1",
        "conditions": dict(TEMPO_CONDITIONS),
        "day_id": "2026-12-21",
        "set_id": "set-1",
        "condition_profile": "tempo",
        "metric_queries": [dict(VELOCITY_QUERY)],
    }


def test_run_coaching_cycle_gets_history_then_decides_then_updates_with_real_a14():
    ledger = _ledger_with_tempo_history()
    context = _tempo_context()
    seed = ledger.get_reference(context, 10000.0)
    assert seed.revision == 1
    assert seed.value("concentric_mean_velocity_mps") == pytest.approx(0.5)

    velocity = estimate_velocity_loss(
        velocity_trajectory(0.4, start_ms=4000.0, end_ms=5000.0), seed
    )
    assert velocity.status == "available"
    assert velocity.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)
    assert velocity.reference.revision == 1
    update_obs = build_reference_observation(
        velocity,
        available_at_ms=5500.0,
        conditions=TEMPO_CONDITIONS,
        day_id="2026-12-21",
        subject_id="subject-1",
    )
    assert update_obs is not None

    rom_traj = _a13_trajectory(((75.0, 165.0),))
    rom_result = _a13_rom(rom_traj, "rep-current")
    rom_ev = rom_evidence(rom_result, available_at_ms=5500.0)

    rep = make_rep(
        "rep-current",
        session_id="sess-1",
        set_id="set-1",
        decision_time_ms=6000.0,
        conditions=TEMPO_CONDITIONS,
        ordinal=4,
        message_id="round2-current-rep",
    )
    update_rep = {
        "rep_id": "rep-current",
        "session_id": "sess-1",
        "set_id": "set-1",
        "revision": 1,
        "conditions": TEMPO_CONDITIONS,
        "observations": [update_obs],
    }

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
            tempo_rep(eccentric_ms=1500.0), tempo_goal(eccentric_ms=3000.0), snapshot
        )
        assert tempo.reference.revision == 1
        return [rom_ev, tempo_evidence(tempo, available_at_ms=5500.0)]

    result = run_coaching_cycle(
        ledger,
        context,
        10000.0,
        rep,
        evidence_factory=evidence_factory,
        update_rep=update_rep,
    )

    # Strict causal order: history snapshot -> single decision -> reference update.
    assert calls == ["get_reference", "decide_feedback", "update_reference"]
    assert result.order == ("get_reference", "decide_feedback", "update_reference")
    assert result.snapshot is seed
    assert result.decision.snapshot_id == seed.snapshot_id
    assert result.decision.evaluated_at_ms == 6000.0
    assert result.decision.status == "issued"
    # both real A13 ROM and real A14 tempo evidence are eligible; one prompt only.
    assert len(ledger.feedback_log()) == 1
    assert result.decision.selected == "rom_short"
    eligible = {row["code"]: row for row in result.decision.candidates if row["eligible"]}
    assert set(eligible) == {"rom_short", "lowering_fast"}
    assert result.decision.feedback["basis_evidence_ids"] == [rom_ev["evidence_id"]]

    assert result.reference_update is not None
    assert result.reference_update.accepted is True
    assert any("a14-rep-current" in item for item in result.reference_update.accepted_observations)
    # the pre-update snapshot still has 3 valid contributors and the old value.
    assert result.snapshot.metric("concentric_mean_velocity_mps").n_valid == 3
    assert result.snapshot.value("concentric_mean_velocity_mps") == pytest.approx(0.5)

    after = original_get(context, 10000.0)
    assert after.revision == 2
    assert after.metric("concentric_mean_velocity_mps").n_valid == 4
    assert after.value("concentric_mean_velocity_mps") == pytest.approx(0.5)
    assert result.decision.snapshot_id == result.snapshot.snapshot_id
    assert result.snapshot.to_dict()["revision"] == 1


def test_run_coaching_cycle_suspected_merge_skips_reference_update():
    ledger = CoachingLedger("sess-1")
    context = _tempo_context()
    rep = make_rep(
        "rep-frozen",
        session_id="sess-1",
        set_id="set-1",
        decision_time_ms=6000.0,
        conditions=TEMPO_CONDITIONS,
        suspected_merge=True,
    )
    obs = velocity_observation("rep-frozen", 9, 0.45)
    update_rep = {
        "rep_id": "rep-frozen",
        "session_id": "sess-1",
        "set_id": "set-1",
        "revision": 1,
        "conditions": TEMPO_CONDITIONS,
        "observations": [obs],
    }
    result = run_coaching_cycle(
        ledger,
        context,
        10000.0,
        rep,
        evidence=[
            {"evidence_id": "ev-rom", "kind": "rom_assessment", "status": "available",
             "quality": 0.9, "available_at_ms": 5500.0,
             "payload": {"rom_class": "below_target"}, "rep_id": "rep-frozen"}
        ],
        update_rep=update_rep,
    )
    assert result.decision.status == "frozen_suspected_merge"
    assert result.reference_update is None
    assert result.skipped_update_reason == "suspected_merge_frozen"
    assert result.order == (
        "get_reference",
        "decide_feedback",
        "update_reference_skipped",
    )
    assert ledger.snapshot()["n_observations"] == 0
    assert ledger.feedback_log() == ()


def test_review_log_does_not_rewrite_prompt_or_snapshot_history():
    ledger = _ledger_with_tempo_history()
    context = _tempo_context()
    seed = ledger.get_reference(context, 10000.0)
    prompt_log_before = ledger.feedback_log()
    decision = ledger.decide_feedback(
        make_rep("rep-current", session_id="sess-1", set_id="set-1",
                 decision_time_ms=6000.0, conditions=TEMPO_CONDITIONS),
        [
            {
                "evidence_id": "ev-rom", "kind": "rom_assessment", "status": "available",
                "quality": 0.9, "available_at_ms": 5500.0,
                "payload": {"rom_class": "below_target"},
            }
        ],
        [],
        snapshot=seed,
    )
    assert decision.status == "issued"
    prompt_log = ledger.feedback_log()
    assert len(prompt_log) == 1
    assert prompt_log[0]["feedback"]["event_time_ms"] == 6000.0
    # reusing the old snapshot cannot change its frozen revision/value
    assert seed.revision == 1 and seed.value("concentric_mean_velocity_mps") == pytest.approx(0.5)
    assert ledger.feedback_log() == prompt_log
    assert prompt_log_before == ()
