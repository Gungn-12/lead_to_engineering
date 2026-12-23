from __future__ import annotations

import copy
import json

import numpy as np

from smartmuscle.emg_quality import EmgChunk, StreamState, screen_stream


def _rest_prefix(*, seed: int = 20261219, n_chunks: int = 14, site: str | None = "biceps", session_id: str = "sess-1"):
    rng = np.random.default_rng(seed)
    state = StreamState()
    results = []
    t_ms = 0.0
    chunks = []
    for seq in range(n_chunks):
        chunk = EmgChunk(
            session_id=session_id, source_id="emg-1", site=site, side="right",
            sequence=seq, start_ms=t_ms, samples_uv=10.0 * rng.standard_normal(50),
            message_id=f"rest-{seq}", context="rest",
        )
        chunks.append(chunk)
        results.append(screen_stream(chunk, state))
        t_ms += 100.0
    assert results[-1].status == "clean" and results[-1].baseline_ready
    return state, rng, results, chunks, n_chunks, t_ms


def _two_artifact_chunks(state, seq0: int, t0: float, *, site: str | None = "biceps", session_id: str = "sess-1"):
    results = []
    for k in range(2):
        t = t0 + k * 100.0
        t_ms = t + np.arange(50, dtype=float) * 2.0
        arr = 200.0 * np.sin(2.0 * np.pi * 10.0 * t_ms / 1000.0)
        chunk = EmgChunk(
            session_id=session_id, source_id="emg-1", site=site, side="right",
            sequence=seq0 + k, start_ms=t, samples_uv=arr,
            message_id=f"artifact-{seq0+k}", context="exercise",
        )
        results.append(screen_stream(chunk, state))
    return results


def _clean_exercise(state, rng, seq0: int, t0: float, n_chunks: int):
    out = []
    for k in range(n_chunks):
        chunk = EmgChunk(
            session_id="sess-1", source_id="emg-1", site="biceps", side="right",
            sequence=seq0 + k, start_ms=t0 + k * 100.0,
            samples_uv=10.0 * rng.standard_normal(50),
            message_id=f"ex-clean-{seq0+k}", context="exercise",
        )
        out.append(screen_stream(chunk, state))
    return out


def test_causal_rest_baseline_artifact_detection_and_observed_recovery_gate():
    state, rng, rest_results, _, seq0, t0 = _rest_prefix()
    # Baseline is built only from previously observed rest windows; initial
    # calls never masquerade as clean assessments.
    assert rest_results[0].status == "unavailable" and rest_results[0].risk is None
    assert rest_results[0].reason == "trailing_window_incomplete"
    assert rest_results[0].baseline_ready is False
    assert any(r.status == "unavailable" and r.reason == "baseline_learning" for r in rest_results)
    assert rest_results[-1].risk is not None and rest_results[-1].risk < 0.5

    arts = _two_artifact_chunks(state, seq0, t0)
    assert arts[0].status == "unavailable" and arts[0].reason == "trailing_window_incomplete"
    hit = arts[1]
    assert hit.status == "suspected" and hit.risk is not None and hit.risk >= 0.5
    assert hit.risk_level == "elevated"
    assert hit.window is not None and hit.window.start_ms == 1400.0 and hit.window.end_ms == 1600.0
    assert hit.contaminated_sites == ("biceps",)
    assert len(hit.contaminated_windows) >= 1
    assert set(hit.restricted_metric_keys) == {"emg.local.*", "emg.cross_modal.*"}
    assert hit.affected_metrics.scope == "window"
    assert hit.affected_metrics.affects("emg.local.compare") is True
    for key in ("rep.count", "pace.rhythm", "video.rom", "encoder.speed"):
        assert hit.affected_metrics.affects(key) is False

    # A single quiet trailing window is not yet observed recovery.  The same
    # low-risk-looking score must not be published as clean until two
    # consecutive clean windows have actually been observed.
    cleansw = _clean_exercise(state, rng, seq0 + 2, t0 + 200.0, 5)
    assert cleansw[0].status == "recovery_pending"
    assert cleansw[1].status == "recovery_pending"
    assert set(cleansw[1].restricted_metric_keys) == {"emg.local.*", "emg.cross_modal.*"}
    assert cleansw[2].status == "cleared" and cleansw[2].restricted_metric_keys == ()
    assert cleansw[2].affected_metrics.action == "none"
    assert cleansw[3].status == "clean"
    json.dumps(cleansw[2].to_dict(), allow_nan=False)


def test_sustained_100hz_contraction_after_rest_does_not_trigger_low_frequency_screen():
    state, rng, _, _, seq0, t0 = _rest_prefix()
    results = []
    for k in range(2):
        t = t0 + k * 100.0
        t_ms = t + np.arange(50, dtype=float) * 2.0
        arr = 100.0 * np.sin(2.0 * np.pi * 100.0 * t_ms / 1000.0)
        results.append(screen_stream(EmgChunk(
            session_id="sess-1", source_id="emg-1", site="biceps", side="right",
            sequence=seq0 + k, start_ms=t, samples_uv=arr,
            message_id=f"hf-{k}", context="exercise",
        ), state))
    assert results[0].status == "unavailable"
    assert results[1].status == "clean"
    assert results[1].risk is not None and results[1].risk < 0.5
    assert results[1].affected_metrics.action == "none"


def test_changing_future_never_changes_already_published_t1_snapshots():
    state, _, results, _, seq0, t0 = _rest_prefix()
    # The already-published risk snapshots are immutable values independent of
    # later state mutations; this is the literal future-perturbation check.
    before = [json.dumps(r.to_dict(), sort_keys=True, allow_nan=False) for r in results]
    branch_a = copy.deepcopy(state)
    branch_b = copy.deepcopy(state)
    _two_artifact_chunks(branch_a, seq0, t0)
    future = np.zeros(50, dtype=float)
    for k in range(2):
        screen_stream(EmgChunk(
            "sess-1", "emg-1", "biceps", "right", seq0 + k, t0 + k * 100.0,
            future if k == 0 else np.ones(50), message_id=f"future-b-{k}", context="exercise",
        ), branch_b)
    after = [json.dumps(r.to_dict(), sort_keys=True, allow_nan=False) for r in results]
    assert after == before
    # Identical prefixes from two equal states must also be identical before
    # the divergence (no hidden global or future memory in screen_stream).
    state2 = copy.deepcopy(state)
    next_chunk = EmgChunk(
        "sess-1", "emg-1", "biceps", "right", seq0, t0, 10.0 * np.ones(50),
        message_id="same-next", context="exercise",
    )
    r1 = screen_stream(next_chunk, state)
    r2 = screen_stream(copy.deepcopy(next_chunk), state2)
    assert r1 == r2


def test_duplicate_out_of_order_and_message_conflict_are_state_noops():
    state, _, results, chunks, _, _ = _rest_prefix()
    last_chunk = chunks[-1]
    last_result = results[-1]
    before = copy.deepcopy(state)
    duplicate = screen_stream(last_chunk, state)
    assert duplicate.disposition == "duplicate"
    assert duplicate.status == last_result.status and duplicate.risk == last_result.risk
    assert state == before

    conflict = EmgChunk(
        session_id=last_chunk.session_id, source_id=last_chunk.source_id, site=last_chunk.site,
        side=last_chunk.side, sequence=last_chunk.sequence, start_ms=last_chunk.start_ms,
        samples_uv=np.asarray(last_chunk.samples_uv) + 1.0, message_id=last_chunk.message_id,
        context=last_chunk.context,
    )
    refused = screen_stream(conflict, state)
    assert refused.disposition == "message_conflict"
    assert refused.status == "unavailable" and refused.risk is None
    assert state == before

    old = EmgChunk(
        session_id="sess-1", source_id="emg-1", site="biceps", side="right",
        sequence=last_chunk.sequence - 1, start_ms=last_chunk.start_ms - 100.0,
        samples_uv=np.ones(50), message_id="older-new-id", context="rest",
    )
    old_result = screen_stream(old, state)
    assert old_result.disposition == "out_of_order"
    assert old_result.status == last_result.status
    assert state == before


def test_session_switch_clears_prior_state_and_new_session_gap_does_not_remove_recovery():
    state, rng, _, _, seq0, t0 = _rest_prefix()
    _two_artifact_chunks(state, seq0, t0)
    assert state.episode is not None
    old_active = screen_stream(
        EmgChunk("sess-1", "emg-1", "biceps", "right", seq0 + 2, t0 + 200.0,
                 np.zeros(50), message_id="active-before-switch", context="exercise"), state
    )
    assert old_active.status == "recovery_pending"
    newer = screen_stream(
        EmgChunk("sess-2", "emg-1", "biceps", "right", 0, 0.0, 10.0 * rng.standard_normal(50),
                 message_id="new-session-0", context="rest"), state
    )
    assert newer.disposition == "session_reset"
    assert newer.session_id == "sess-2"
    assert newer.status == "unavailable" and newer.reason == "trailing_window_incomplete"
    assert newer.restricted_metric_keys == ()
    assert state.episode is None and state.baseline_metrics == []
    assert state.session_id == "sess-2" and state.last_sequence == 0

    # A gap during an unresolved recovery cannot clear the restriction and
    # cannot leave a stale baseline pretending the post-gap stream is clean.
    state2, rng2, _, _, s2, t2 = _rest_prefix(seed=77)
    _two_artifact_chunks(state2, s2, t2)
    gap_marker = EmgChunk(
        "sess-1", "emg-1", "biceps", "right", s2 + 2, t2 + 200.0, (),
        message_id="cutoff", context="exercise", gap_before=True,
    )
    gap_result = screen_stream(gap_marker, state2)
    assert gap_result.disposition == "gap_reset"
    assert gap_result.status == "recovery_pending"
    assert set(gap_result.restricted_metric_keys) == {"emg.local.*", "emg.cross_modal.*"}
    assert gap_result.baseline_window_count == 0 and gap_result.baseline_ready is False
    assert state2.episode is not None
    state2.reset()
    assert state2.episode is None and state2.baseline_metrics == []
    assert state2.session_id is None and state2.last_sequence is None and state2.last_result is None


def test_99_zero_saturation_and_cutoff_results_never_emit_nan_or_clean():
    cases = [
        (EmgChunk("sess-1", "emg-1", "biceps", "right", 0, 0.0, np.ones(99), message_id="s99", context="rest"), "trailing_window_incomplete"),
        (EmgChunk("sess-1", "emg-1", "biceps", "right", 0, 0.0, np.zeros(100), message_id="szero", context="rest"), "zero_variance"),
        (EmgChunk("sess-1", "emg-1", "biceps", "right", 0, 0.0, np.linspace(-100, 100, 100), message_id="ssat", context="rest", saturated=True), "sensor_saturated"),
        (EmgChunk("sess-1", "emg-1", "biceps", "right", 0, 0.0, np.where(np.arange(100) == 5, np.nan, 2.0), message_id="snan", context="rest"), "non_finite_emg"),
        (EmgChunk("sess-1", "emg-1", "biceps", "right", 0, 0.0, (), message_id="sempty", gap_before=True, context="rest"), "stream_gap_reset_empty_chunk"),
    ]
    for chunk, expected in cases:
        state = StreamState()
        result = screen_stream(chunk, state)
        assert result.status == "unavailable"
        assert result.reason == expected
        assert result.risk is None and result.risk_level == "unknown"
        assert result.restricted_metric_keys == ()
        json.dumps(result.to_dict(), allow_nan=False)


def test_evidence_without_a_site_uses_whole_session_emg_comparison_scope():
    state, _, _, _, seq0, t0 = _rest_prefix(site=None)
    arts = _two_artifact_chunks(state, seq0, t0, site=None)
    hit = arts[1]
    assert hit.status == "suspected"
    assert hit.contaminated_sites == ()
    assert hit.affected_metrics.scope == "session"
    assert set(hit.restricted_metric_keys) == {"emg.local.*", "emg.cross_modal.*"}
    # The time window is still supplied; whole-session only broadens the
    # affected comparison family, not a count or detector operation.
    assert hit.contaminated_windows and hit.window is not None
