"""A00 batch7_06: explicit offline single-session assembly (real upstream chain)."""
from __future__ import annotations

import shutil
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import datasets
import numpy as np
import pytest

from smartmuscle import acquisition
from smartmuscle.pipeline.offline_assembly import OfflineAssembly

from smartmuscle.pipeline import (
    OfflineInputError,
    assess_magnetic_validity,
    build_candidate_assembly,
    build_offline_assembly,
    build_offline_bindings,
    build_pipeline,
    load_offline_assembly_config,
    validate_detector_candidates,
    validate_offline_clock,
)


def _stream(times, rate=500.0):
    return SimpleNamespace(t_session_ms=tuple(times), sample_rate_hz=rate)


def test_explicit_offline_assembly_diagnostics_and_real_bindings() -> None:
    assembly = build_offline_assembly()
    diag = assembly.diagnostics()

    assert diag["task_state"] == "ready"
    assert diag["offline_only"] is True
    assert diag["production_dispatch"] is False
    assert diag["production_takeover"] is False
    assert diag["external_prompt_delivery"] is False
    assert diag["a19_included"] is False
    assert [b.spec.name for b in build_offline_bindings()] == list(assembly.registry.ordered_bindings and
        [b.spec.name for b in assembly.registry.ordered_bindings])
    assert len(diag["registered_modules"]) == 5
    assert len(diag["usable_modules"]) == 5
    assert all(b.spec.evidence.value == "real" for b in assembly.bindings)
    assert all(b.spec.source_path.startswith("smartmuscle/") for b in assembly.bindings)


def test_default_bootstrap_and_old_candidate_are_unchanged() -> None:
    bootstrap = build_pipeline().diagnostics()
    assert bootstrap.state == "empty"
    assert bootstrap.registered_modules == ()
    assert bootstrap.tasks == ()
    candidate = build_candidate_assembly()
    assert candidate.ready is False
    assert candidate.dispatch_enabled is False


def test_offline_clock_continuous_and_explicit_positive_jump_only() -> None:
    continuous = validate_offline_clock({"emg": _stream([0, 2, 4])})

    assert continuous["mode"] == "continuous"
    with pytest.raises(OfflineInputError, match="rollback_or_overlap"):
        validate_offline_clock({"emg": _stream([0, 2, 1])})
    with pytest.raises(OfflineInputError, match="positive jump not allowed"):
        validate_offline_clock({"emg": _stream([0, 2, 102, 104])})
    declared = validate_offline_clock(
        {"emg": _stream([0, 2, 102, 104])},
        allow_verified_positive_jump=True,
        verified_positive_jumps_ms=(100.0,),
    )
    assert declared["mode"] == "verified_positive_jump"
    with pytest.raises(OfflineInputError, match="lacks an explicit verification marker"):
        validate_offline_clock(
            {"emg": _stream([0, 2, 102, 104])},
            allow_verified_positive_jump=True,
            verified_positive_jumps_ms=(50.0,),
        )


def _candidate(cid="c1", *, mode="emg_imu", session_id=None, start=0.0, end=100.0):
    return {
        "candidate_id": cid, "mode": mode, "profile": "causal_streaming",
        "start_ms": start, "end_ms": end, "score": 0.9, "status": "closed",
        "available_at_ms": end + 100.0, "event_time_ms": start,
        "source_ids": ["a08:causal_streaming:emg_imu"], "session_id": session_id,
    }


def test_candidate_guards_cross_session_overlap_and_mixed_mode() -> None:
    good, info = validate_detector_candidates(
        [_candidate("c2", start=100.0, end=200.0), _candidate("c1"), _candidate("c1")],
        session_id="s", mode="emg_imu", side="right",
    )
    assert [c["candidate_id"] for c in good] == ["c1", "c2"]
    assert info["duplicate_ids"] == 1
    assert all(c["session_id"] == "s" and c["side"] == "right" for c in good)
    with pytest.raises(OfflineInputError, match="another session"):
        validate_detector_candidates([_candidate(session_id="other")], session_id="s", mode="emg_imu", side="right")
    with pytest.raises(OfflineInputError, match="mixed detector mode"):
        validate_detector_candidates(
            [_candidate("c1"), _candidate("c2", mode="imu")], session_id="s", mode="emg_imu", side="right"
        )
    with pytest.raises(OfflineInputError, match="overlapping_intervals"):
        validate_detector_candidates(
            [_candidate("c1", end=150.0), _candidate("c2", start=100.0, end=200.0)],
            session_id="s", mode="emg_imu", side="right",
        )


def test_real_one_session_offline_single_chain() -> None:
    entry = datasets.build_manifest().sessions[1]  # SIM02 curl, saved real CSV
    result = build_offline_assembly().run_session(entry)

    assert result["offline_only"] is True
    assert result["status"] == "partial_real_offline_chain"
    assert result["input"]["session_id"] == entry.session_id
    assert result["input"]["a02_loaded_session_id"] == "SIM02:curl"
    assert result["input"]["clock"]["mode"] == "continuous"
    assert result["detector"]["n_candidates"] == 29
    assert result["events"]["counts"]["completed_roundtrip"] == 29
    assert result["events"]["counts"]["event_units"] == 29
    assert result["events"]["snapshot"][0]["session_id"] == entry.session_id
    assert result["classification"]["predicted_classes"] == {"curl": 29}
    assert result["phase"]["statuses"] == {"pending": 29}
    assert result["phase"]["four_stage_complete"] == 0
    assert result["prompt_snapshot"] == []
    assert [row["owner"] for row in result["call_trace"]] == ["A02", "A08", "A09", "A10", "A11"]
    assert result["classification"]["paths"] == {"imu9_bp": 29}
    assert result["classification"]["magnetic_evidence"]["valid"] is True
    assert result["classification"]["magnetic_evidence"]["all_action_windows_valid"] is True
    assert len(result["classification"]["magnetic_evidence"]["actions"]) == 29
    assert result["input"]["alignment"]["valid"] is True
    assert result["input"]["alignment"]["common_origin_ms"] == 0.0
    assert result["input"]["alignment"]["common_coverage_right_ms"] == 360000.0
    assert result["classification"]["visible_time"]["available_at_ms"] is None
    assert result["classification"]["visible_time"]["status"] == "unknown"
    assert result["phase"]["visible_time"]["status"] == "unknown"
    assert result["phase"]["summary"][0]["visible_time"]["available_at_ms"] is None
    assert result["call_trace"][3]["output_visible_at_ms"] is None
    assert result["call_trace"][4]["output_visible_at_ms"] is None
    assert len(result["classification"]["items"]) == 29
    assert all(item["visible_time"]["status"] == "unknown"
               for item in result["classification"]["items"])
    assert all(item["source_ids"] == ["a08:causal_streaming:emg_imu"]
               for item in result["classification"]["items"])
    assert all(item["source_ids"] for item in result["phase"]["summary"])
    assert all(row["status"] == "called" for row in result["call_trace"])
    assert result["blocked_nodes"]

def test_repeat_same_session_is_idempotent_snapshot_and_no_prompt() -> None:
    entry = datasets.build_manifest().sessions[1]
    assembly = build_offline_assembly()
    first = assembly.run_session(entry)
    second = assembly.run_session(entry)

    assert first["events"]["snapshot"] == second["events"]["snapshot"]
    assert first["events"]["snapshot_sha256"] == second["events"]["snapshot_sha256"]
    assert first["classification"] == second["classification"]
    assert first["phase"]["summary"] == second["phase"]["summary"]
    assert first["prompt_snapshot"] == second["prompt_snapshot"] == []


def test_declared_positive_jump_and_short_step_are_rejected() -> None:
    with pytest.raises(OfflineInputError, match="short step rejected"):
        validate_offline_clock(
            {"imu": _stream((0, 10, 110, 111), rate=100.0)},
            allow_verified_positive_jump=True, verified_positive_jumps_ms=(100.0,),
        )

    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    shifted = {}
    for name, stream in loaded.streams.items():
        times = tuple(t + 1000.0 if t >= 37000.0 else t for t in stream.t_session_ms)
        shifted[name] = replace(stream, t_session_ms=times)
    with patch.object(acquisition, "load_session", return_value=replace(loaded, streams=shifted)):
        for via in ("offline", "chunks"):
            with pytest.raises(OfflineInputError, match="segmented replay is not supported"):
                build_offline_assembly().run_session(
                    entry, via=via, verified_positive_jumps_ms=(1002.0, 1010.0, 1020.0)
                )


def test_source_manifest_swap_is_rejected_before_a09(monkeypatch) -> None:
    first, second = datasets.build_manifest().sessions[:2]
    class BombLedger:
        def __init__(self, *args, **kwargs):
            raise AssertionError("A09 ledger must not be constructed for a bad source")
    monkeypatch.setattr("smartmuscle.repetitions.RepetitionLedger", BombLedger)
    with pytest.raises(OfflineInputError, match="manifest binding mismatch"):
        build_offline_assembly().run_session(replace(second, session_id=first.session_id))


def test_direct_mapping_config_cannot_bypass_guards() -> None:
    raw = load_offline_assembly_config()
    with pytest.raises(Exception, match="single_session_only"):
        build_offline_assembly({**raw, "single_session_only": False})
    with pytest.raises(Exception, match="single_side_only"):
        build_offline_assembly({**raw, "pairing_mode": "mixed"})
    for key in ("production_dispatch", "production_takeover", "external_prompt_delivery",
                "audio_output", "app_write", "a19_included"):
        with pytest.raises(Exception, match=key):
            build_offline_assembly({**raw, key: True})


def test_whole_session_zero_magnetic_still_rejects_imu9_bp() -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    imu = loaded.streams["imu"]
    values = np.asarray(imu.values).copy()
    values[:, 6:9] = 0.0
    streams = dict(loaded.streams)
    streams["imu"] = replace(imu, values=values)
    with patch.object(acquisition, "load_session", return_value=replace(loaded, streams=streams)):
        result = build_offline_assembly().run_session(entry)

    evidence = result["classification"]["magnetic_evidence"]
    assert evidence["valid"] is False
    assert evidence["mode"] == "per_action_actual_window"
    assert len(evidence["invalid_rep_ids"]) == 29
    assert all(item["reason"] == "magnetic_axis_all_zero" for item in evidence["actions"])
    assert all(item["nonzero_norm_samples"] == 0 for item in evidence["actions"])
    assert "imu9_bp" not in result["classification"]["paths"]
    assert result["classification"]["paths"] == {"imu6_sp": 29}
    assert result["classification"]["classification_availability"]["mag_valid"] is False


def test_local_magnetic_failure_is_per_action_and_preserves_other_bp() -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    imu = loaded.streams["imu"]
    values = np.asarray(imu.values).copy()
    times = np.asarray(imu.t_session_ms)
    values[(times >= 35000.0) & (times < 40000.0), 6:9] = 0.0
    streams = dict(loaded.streams)
    streams["imu"] = replace(imu, values=values)
    patched = replace(loaded, streams=streams)
    for via in ("offline", "chunks"):
        with patch.object(acquisition, "load_session", return_value=patched):
            result = build_offline_assembly().run_session(entry, via=via)
        assert result["events"]["counts"]["event_units"] == 29
        assert result["classification"]["paths"] == {"imu6_sp": 2, "imu9_bp": 27}
        actions = result["classification"]["magnetic_evidence"]["actions"]
        assert [item["valid"] for item in actions[:2]] == [False, False]
        assert all(item["valid"] for item in actions[2:])
        assert actions[0]["reason"] == "magnetic_axis_all_zero"
        assert actions[0]["window"]["a10_row_range"] == [3600, 3880]
        assert actions[1]["reason"] == "magnetic_axis_zero_samples"
        assert actions[1]["window"]["a10_row_range"] == [3900, 4150]
        assert result["classification"]["items"][0]["path"] == "imu6_sp"
        assert result["classification"]["items"][1]["path"] == "imu6_sp"

    invalid_stream = replace(imu, values=values)
    assert assess_magnetic_validity(invalid_stream, start_ms=36000.0, end_ms=38800.0)["valid"] is False
    partial = assess_magnetic_validity(invalid_stream, start_ms=39800.0, end_ms=41600.0)
    assert partial["valid"] is False and partial["reason"] == "magnetic_axis_zero_samples"
    assert partial["window"]["a10_row_range"] == [3980, 4160]
    after = assess_magnetic_validity(invalid_stream, start_ms=40000.0, end_ms=41600.0)
    assert after["valid"] is True and after["window"]["a10_row_range"] == [4000, 4160]
    no_labels = SimpleNamespace(
        values=np.asarray(imu.values), t_session_ms=imu.t_session_ms,
        axis_names=(), stream_id=imu.stream_id,
    )
    assert assess_magnetic_validity(no_labels, start_ms=36000.0, end_ms=38800.0)["reason"] == (
        "magnetic_axes_or_labels_missing"
    )


def test_shifted_imu_origin_is_rejected_both_paths_before_detection(monkeypatch) -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    imu = loaded.streams["imu"]
    shifted = replace(imu, t_session_ms=tuple(x + 40000.0 for x in imu.t_session_ms))
    patched = replace(loaded, streams={**loaded.streams, "imu": shifted})
    def bomb(*args, **kwargs):
        raise AssertionError("A08/A09 must not run for a misaligned clock")
    monkeypatch.setattr("smartmuscle.detection.predict_offline", bomb)
    monkeypatch.setattr("smartmuscle.detection.push_samples", bomb)
    monkeypatch.setattr("smartmuscle.repetitions.RepetitionLedger", bomb)
    with patch.object(acquisition, "load_session", return_value=patched):
        for via in ("offline", "chunks"):
            with pytest.raises(OfflineInputError, match="channel alignment unsupported"):
                build_offline_assembly().run_session(entry, via=via)


def test_replaced_sessions_dir_and_other_source_symlink_rejected_before_ledger(tmp_path, monkeypatch) -> None:
    first, second = datasets.build_manifest().sessions[:2]
    def bomb(*args, **kwargs):
        raise AssertionError("A09 ledger must not be built for a rejected source")
    monkeypatch.setattr("smartmuscle.repetitions.RepetitionLedger", bomb)

    named = tmp_path / "named-copy"
    for name in ("emg", "imu", "flex"):
        target = named / getattr(second, name + "_file")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(getattr(first, name + "_path"), target)
    for via in ("offline", "chunks"):
        with pytest.raises(OfflineInputError, match="resolved_source_paths"):
            build_offline_assembly().run_session(replace(second, sessions_dir=named), via=via)

    linked = tmp_path / "symlink-other"
    for name in ("emg", "imu", "flex"):
        target = linked / getattr(second, name + "_file")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(getattr(first, name + "_path"))
    for via in ("offline", "chunks"):
        with pytest.raises(OfflineInputError, match="resolved_source_paths"):
            build_offline_assembly().run_session(replace(second, sessions_dir=linked), via=via)


def test_symlink_alias_to_same_trusted_source_still_loads(tmp_path) -> None:
    entry = datasets.build_manifest().sessions[1]
    alias_dir = tmp_path / "alias-to-canonical"
    alias_dir.symlink_to(entry.sessions_dir, target_is_directory=True)
    result = build_offline_assembly().run_session(replace(entry, sessions_dir=alias_dir))
    assert result["input"]["session_id"] == entry.session_id
    assert result["input"]["a02_loaded_session_id"] == "SIM02:curl"
    assert result["events"]["counts"]["event_units"] == 29


def _half_native_stream(stream):
    n = len(stream.values)
    fields = {k: v[::2] for k, v in vars(stream).items()
              if isinstance(v, (list, tuple)) and len(v) == n}
    for name in ("seq", "sample_index"):
        fields[name] = getattr(stream, name)[: n // 2]
    return replace(stream, sample_rate_hz=float(stream.sample_rate_hz) / 2.0, **fields)


def _guard_call(entry, patched_loaded, via, expected_match):
    """Run one synthetic boundary case; assert reject before detector/ledger."""
    with patch.object(OfflineAssembly, "_run_detection",
                      side_effect=AssertionError("A08 must not be called")) as detect,          patch("smartmuscle.repetitions.RepetitionLedger",
               side_effect=AssertionError("A09 must not be called")) as ledger,          patch.object(acquisition, "load_session", return_value=patched_loaded):
        with pytest.raises(OfflineInputError, match=expected_match):
            build_offline_assembly().run_session(entry, via=via)
        assert detect.call_count == 0
        assert ledger.call_count == 0


@pytest.mark.parametrize("channels", [("emg",), ("imu",), ("flex",), ("emg", "imu", "flex")])
@pytest.mark.parametrize("via", ["offline", "chunks"])
def test_downsampled_declared_rates_rejected_before_detection(channels, via) -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    streams = dict(loaded.streams)
    for channel in channels:
        streams[channel] = _half_native_stream(streams[channel])
    coverage = {name: replace(cov, sample_count=len(streams[name].values))
                for name, cov in loaded.coverage.items()}
    _guard_call(entry, replace(loaded, streams=streams, coverage=coverage), via, "sample_rate_hz")


@pytest.mark.parametrize("bad_rate", [float("nan"), float("inf"), 0.0, -100.0, None])
def test_nonfinite_or_nonpositive_sample_rate_rejected(bad_rate) -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    streams = dict(loaded.streams)
    streams["imu"] = replace(streams["imu"], sample_rate_hz=bad_rate)
    _guard_call(entry, replace(loaded, streams=streams), "offline", "imu")


def test_declared_frequency_does_not_match_actual_grid_or_native_standard() -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    streams = dict(loaded.streams)
    streams["imu"] = replace(streams["imu"], sample_rate_hz=200.0)   # grid stays 10 ms
    _guard_call(entry, replace(loaded, streams=streams), "offline", "imu")


@pytest.mark.parametrize(("field", "value"), [
    ("available_at_ms", float("nan")),
    ("coverage_right_ms", float("nan")),
    ("available_at_ms", None),
    ("coverage_right_ms", None),
    ("sample_count", float("nan")),
    ("sample_count", None),
])
@pytest.mark.parametrize("via", ["offline", "chunks"])
def test_nonfinite_or_missing_coverage_metadata_rejected(field, value, via) -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    coverage = dict(loaded.coverage)
    coverage["imu"] = replace(coverage["imu"], **{field: value})
    _guard_call(entry, replace(loaded, coverage=coverage), via, "imu")


def test_empty_stream_or_missing_stream_does_not_crash_before_guard() -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    streams = dict(loaded.streams)
    streams["imu"] = replace(streams["imu"], t_session_ms=(), values=())
    _guard_call(entry, replace(loaded, streams=streams), "offline", "imu")
    missing = dict(loaded.streams)
    del missing["imu"]
    _guard_call(entry, replace(loaded, streams=missing), "offline", "imu")


def test_values_length_mismatch_is_rejected_before_detection() -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    streams = dict(loaded.streams)
    imu = streams["imu"]
    streams["imu"] = replace(imu, values=tuple(imu.values[:-1]))
    _guard_call(entry, replace(loaded, streams=streams), "offline", "imu")


@pytest.mark.parametrize("channel", ["emg", "imu", "flex"])
@pytest.mark.parametrize("bad", ["none", "bad_item"])
@pytest.mark.parametrize("via", ["offline", "chunks"])
def test_missing_or_none_timestamps_report_the_actual_channel(channel, bad, via) -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    streams = dict(loaded.streams)
    stream = streams[channel]
    streams[channel] = replace(
        stream, t_session_ms=None if bad == "none" else (None,) + stream.t_session_ms[1:]
    )
    _guard_call(entry, replace(loaded, streams=streams), via, channel)


@pytest.mark.parametrize("via", ["offline", "chunks"])
def test_normal_native_session_reaches_detection_both_entries(via) -> None:
    entry = datasets.build_manifest().sessions[1]
    result = build_offline_assembly().run_session(entry, via=via)
    assert result["events"]["counts"]["event_units"] == 29
    assert result["classification"]["paths"] == {"imu9_bp": 29}
    assert result["prompt_snapshot"] == []


@pytest.mark.parametrize("via", ["offline", "chunks"])
def test_delayed_available_time_is_still_rejected_both_entries(via) -> None:
    entry = datasets.build_manifest().sessions[1]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    coverage = dict(loaded.coverage)
    coverage["imu"] = replace(coverage["imu"], available_at_ms=360100.0)
    _guard_call(entry, replace(loaded, coverage=coverage), via, "available_at_ms")
