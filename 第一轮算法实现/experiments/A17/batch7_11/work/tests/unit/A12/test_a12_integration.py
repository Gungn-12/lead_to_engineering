"""A12 integration with the saved A07 feature sample and real A11 phase calls."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from smartmuscle.alignment import fit_progress, project_features
from smartmuscle.phase import resolve_phases, turn_candidates

E = Path(__file__).resolve().parents[3]
A07_SAMPLE = E / "experiments" / "A07" / "samples" / "a12_phase_feature_sample.v1.json"
A11_SAMPLE = E / "experiments" / "A11" / "minimal_example_output.json"


def _a11_rep(rep_id, start, transition, end, session="sess-a12"):
    t = np.arange(0.0, end + 10.0, 10.0)
    gyro = np.zeros((len(t), 3))
    gyro[(t >= start) & (t < transition), 0] = 1.0
    gyro[t >= transition, 0] = -0.2
    ft = np.arange(0.0, end + 20.0, 20.0)
    flex = np.interp(ft, [0, start, transition, transition + 800, end], [50, 50, 100, 80, 55])
    rep = {
        "id": rep_id,
        "session_id": session,
        "set_id": "set-a12",
        "revision": 1,
        "source_ids": ["a12-synthetic-source"],
        "start_ms": float(start),
        "end_ms": float(end),
    }
    signals = {"imu": np.column_stack([np.zeros((len(t), 3)), gyro]), "flex": flex}
    candidates = turn_candidates(rep, signals)
    resolution = resolve_phases(rep, candidates, None, None)
    return rep, resolution


def test_real_a11_historical_phase_dictionaries_fit_a_three_speed_template():
    resolution_payload = json.loads(A11_SAMPLE.read_text(encoding="utf-8"))["historical"]
    phases = resolution_payload["phases"]
    reps = []
    for index, shift in enumerate((0.0, 5000.0, 10000.0)):
        shifted = [
            {**phase, "start_ms": phase["start_ms"] + shift, "end_ms": phase["end_ms"] + shift}
            for phase in phases
        ]
        reps.append(
            {
                "rep_id": f"a11-rep-{index}",
                "qualified": True,
                "sync_ok": True,
                "phases": shifted,
            }
        )
    mapping = fit_progress(reps)
    assert mapping.status == "available"
    assert mapping.template.phase_types == ("concentric", "eccentric")
    # anchor at the single turn: its diagonal position is 1200/6000 = 20 %
    boundary_name = next(name for name in mapping.template.anchor_names if name.endswith("_to_eccentric"))
    progress = mapping.template.anchor_progress_pct[
        mapping.template.anchor_names.index(boundary_name)
    ]
    assert progress == 20.0
    assert mapping.to_progress("a11-rep-0", 1200.0) == 20.0


def test_actual_a11_turn_candidates_align_with_the_a07_phase_window_and_project():
    specs = [
        ("a07-demo-rep-1", 10300.0, 11180.0, 14800.0),
        ("a12-slow-rep", 20300.0, 22160.0, 28700.0),
        ("a12-fast-rep", 30300.0, 30980.0, 33400.0),
    ]
    reps = []
    for rep_id, start, transition, end in specs:
        rep, resolution = _a11_rep(rep_id, start, transition, end)
        assert resolution.status in ("available", "pending")
        phases = [phase.to_dict() for phase in resolution.phases]
        assert [p["phase_type"] for p in phases] == ["concentric", "eccentric"]
        reps.append(
            {
                "rep_id": rep_id,
                "qualified": True,
                "sync_ok": True,
                "phases": phases,
            }
        )
    # A11's first historical turn lands exactly on the A07 phase end 11200 ms.
    assert reps[0]["phases"][0]["end_ms"] == 11200.0
    assert reps[0]["phases"][1]["start_ms"] == 11200.0
    mapping = fit_progress(reps)
    assert mapping.status == "available"
    assert mapping.template.source_rep_ids == tuple(spec[0] for spec in specs)
    assert mapping.template.phase_types == ("concentric", "eccentric")

    a07 = json.loads(A07_SAMPLE.read_text(encoding="utf-8"))["result"]
    result = project_features(mapping, [a07])
    assert result.status == "available"
    projected = result.projection(a07["rep_id"])
    assert projected.status == "available"
    assert list(projected.envelope.value_uv) == pytest.approx(a07["envelope"]["value_uv"])
    assert projected.envelope.n_projected == len(a07["envelope"]["time_ms"])
    assert projected.envelope.progress_pct[0] == pytest.approx(
        mapping.to_progress("a07-demo-rep-1", a07["envelope"]["time_ms"][0])
    )
    mdf = next(s for s in projected.spectral_scalars if s.name == "mdf_hz")
    assert mdf.value == pytest.approx(a07["spectrum"]["mdf_hz"])
    assert mdf.source_window_start_ms == a07["start_ms"]
    assert mdf.source_window_end_ms == a07["end_ms"]
    assert mdf.progress_end_pct == pytest.approx(mapping.to_progress("a07-demo-rep-1", 11200.0))
    # The A07 sample's own rep is the template rep: its boundaries are 0 and the turn anchor.
    assert projected.envelope.peak_progress_pct is not None


def test_progress_anchor_dispersion_is_reported_for_different_shapes():
    from a12_helpers import two_phase_rep

    reps = [
        two_phase_rep("r1", 1000.0, 1000.0, peak_fraction=0.20),
        two_phase_rep("r2", 2000.0, 2000.0, peak_fraction=0.30),
        two_phase_rep("r3", 1500.0, 1500.0, peak_fraction=0.25),
    ]
    mapping = fit_progress(reps)
    assert mapping.status == "available"
    dispersion = dict(
        zip(mapping.template.anchor_names, mapping.template.anchor_dispersion_pct)
    )
    assert dispersion["concentric_peak"] > 0.0
    peak_progress = mapping.template.anchor_progress_pct[
        mapping.template.anchor_names.index("concentric_peak")
    ]
    # median diagonal position: .20 -> 10%, .30 -> 15%, .25 -> 12.5%
    assert peak_progress == 12.5
    # each rep's own peak anchor is mapped to the same common template progress
    for rep in reps:
        peak_time = rep["kinematic_anchors"][0]["time_ms"]
        assert mapping.to_progress(rep["rep_id"], peak_time) == 12.5
