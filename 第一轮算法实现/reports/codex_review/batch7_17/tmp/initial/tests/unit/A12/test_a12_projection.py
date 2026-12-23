"""A12 algorithm 08: projection of already-computed features onto progress."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from smartmuscle.alignment import AlignmentInputError, fit_progress, project_features
from a12_helpers import make_feature_item, same_shape_three, two_phase_rep

E = Path(__file__).resolve().parents[3]
A07_SAMPLE = E / "experiments" / "A07" / "samples" / "a12_phase_feature_sample.v1.json"


def _mapping():
    return fit_progress(same_shape_three())


def _items():
    return [
        make_feature_item(
            "rep-2s",
            [0.0, 250.0, 600.0, 1000.0, 1500.0, 1999.0],
            [1.0, 50.0, 2.0, 3.0, 4.0, 5.0],
            start_ms=0.0,
            end_ms=1000.0,
        ),
        make_feature_item(
            "rep-4s",
            [0.0, 500.0, 1200.0, 2000.0, 3000.0, 3998.0],
            [1.0, 50.0, 2.0, 3.0, 4.0, 5.0],
            start_ms=0.0,
            end_ms=2000.0,
        ),
    ]


def test_envelope_projection_only_attaches_progress_and_keeps_values():
    mapping = _mapping()
    result = project_features(mapping, _items())
    assert result.status == "available"
    rep_a = result.projection("rep-2s")
    assert rep_a is not None and rep_a.status == "available"
    env = rep_a.envelope
    assert env.n_projected == 6 and env.n_dropped == 0
    assert list(env.time_ms) == [0.0, 250.0, 600.0, 1000.0, 1500.0, 1999.0]
    assert list(env.value_uv) == [1.0, 50.0, 2.0, 3.0, 4.0, 5.0]
    assert env.progress_pct == pytest.approx((0.0, 12.5, 30.0, 50.0, 75.0, 99.95))
    assert env.peak_progress_pct == pytest.approx(12.5)
    assert env.peak_time_ms == 250.0
    assert env.peak_value_uv == 50.0
    assert result.mapping_digest == mapping.mapping_digest


def test_check2_envelope_peaks_of_2s_and_4s_trajectories_share_progress():
    result = project_features(_mapping(), _items())
    peak_a = result.projection("rep-2s").envelope.peak_progress_pct
    peak_b = result.projection("rep-4s").envelope.peak_progress_pct
    assert peak_a == pytest.approx(12.5)
    assert peak_b == pytest.approx(12.5)
    # the raw value stream is identical to its input (nothing recomputed)
    env_b = result.projection("rep-4s").envelope
    assert list(env_b.value_uv) == [1.0, 50.0, 2.0, 3.0, 4.0, 5.0]


def test_spectral_scalars_carry_window_progress_width_and_unchanged_values():
    mapping = _mapping()
    result = project_features(mapping, _items())
    scalars = {s.name: s for s in result.projection("rep-2s").spectral_scalars}
    assert "mdf_hz" in scalars and "band_60_120_ratio" in scalars
    mdf = scalars["mdf_hz"]
    assert mdf.value == 80.0
    assert mdf.unit == "Hz"
    assert mdf.status == "available"
    assert mdf.source_window_start_ms == 0.0
    assert mdf.source_window_end_ms == 1000.0
    assert mdf.progress_start_pct == pytest.approx(0.0)
    assert mdf.progress_end_pct == pytest.approx(50.0)
    assert mdf.progress_mid_pct == pytest.approx(25.0)
    assert mdf.progress_width_pct == pytest.approx(50.0)
    assert scalars["band_60_120_ratio"].value == 0.8
    assert scalars["band_60_120_ratio"].unit == "1"


def test_projecting_does_not_alter_the_mapping():
    mapping = _mapping()
    before = mapping.to_dict()
    project_features(mapping, _items())
    assert mapping.to_dict() == before
    assert mapping.mapping_digest == before["mapping_digest"]


def test_out_of_domain_envelope_points_are_dropped_with_reasons():
    mapping = _mapping()
    item = make_feature_item(
        "rep-2s",
        [-5.0, 0.0, 500.0, 2500.0],
        [9.0, 1.0, 2.0, 8.0],
        start_ms=0.0,
        end_ms=1000.0,
    )
    result = project_features(mapping, [item])
    env = result.projection("rep-2s").envelope
    assert env.n_input == 4
    assert env.n_projected == 2
    assert env.n_dropped == 2
    reasons = sorted(d["reason"] for d in env.dropped)
    assert reasons == ["after_domain_end", "before_domain_start"]
    assert list(env.time_ms) == [0.0, 500.0]


def test_scalar_window_outside_mapping_domain_is_unavailable_but_value_kept():
    mapping = _mapping()
    item = {
        "rep_id": "rep-2s",
        "spectral_scalars": [
            {
                "name": "late_mdf_hz",
                "value": 77.0,
                "unit": "Hz",
                "window_start_ms": 1900.0,
                "window_end_ms": 2100.0,
            }
        ],
    }
    result = project_features(mapping, [item])
    scalar = result.projection("rep-2s").spectral_scalars[0]
    assert scalar.status == "unavailable"
    assert scalar.reason == "window_outside_mapping_domain"
    assert scalar.value == 77.0
    assert scalar.progress_end_pct is None


def test_generic_spectral_scalar_and_window_width_are_supported():
    mapping = _mapping()
    item = {
        "rep_id": "rep-2s",
        "spectral_scalars": [
            {
                "name": "mdf_hz",
                "value": 81.5,
                "unit": "Hz",
                "window_start_ms": 400.0,
                "window_width_ms": 100.0,
            }
        ],
    }
    result = project_features(mapping, [item])
    scalar = result.projection("rep-2s").spectral_scalars[0]
    assert scalar.status == "available"
    assert scalar.source_window_end_ms == pytest.approx(500.0)
    assert scalar.progress_start_pct == pytest.approx(20.0)
    assert scalar.progress_end_pct == pytest.approx(25.0)
    assert scalar.progress_width_pct == pytest.approx(5.0)


def test_raw_emg_samples_are_rejected_explicitly():
    mapping = _mapping()
    bad = {
        "rep_id": "rep-2s",
        "envelope": {"time_ms": [0.0], "value_uv": [1.0]},
        "samples_uv": [1.0, 2.0, 3.0],
    }
    with pytest.raises(AlignmentInputError) as exc:
        project_features(mapping, [bad])
    assert exc.value.code == "raw_emg_not_accepted"
    nested = {
        "rep_id": "rep-2s",
        "envelope": {"time_ms": [0.0], "value_uv": [1.0], "raw_uv": [1.0, 2.0]},
    }
    with pytest.raises(AlignmentInputError) as exc:
        project_features(mapping, [nested])
    assert exc.value.code == "raw_emg_not_accepted"


def test_unavailable_mapping_yields_unavailable_projection():
    mapping = fit_progress(same_shape_three()[:2])
    result = project_features(mapping, _items())
    assert mapping.status == "unavailable"
    assert result.status == "unavailable"
    assert result.reason == "mapping_unavailable:insufficient_qualified_reps"
    assert result.projections == ()


def test_unknown_rep_and_empty_features_are_diagnosed():
    mapping = _mapping()
    item = make_feature_item("rep-unknown", [0.0, 10.0], [1.0, 2.0], start_ms=0.0, end_ms=10.0)
    result = project_features(mapping, [item])
    assert result.status == "unavailable"
    assert result.reason == "no_feature_item_could_be_projected"
    rep = result.projection("rep-unknown")
    assert rep.status == "unavailable" and rep.reason == "rep_not_in_mapping"
    empty = project_features(mapping, [])
    assert empty.status == "unavailable"
    assert empty.reason == "no_features"


def test_partial_when_some_reps_or_streams_unavailable():
    mapping = _mapping()
    items = _items()
    items.append(
        make_feature_item("rep-unknown", [0.0, 10.0], [1.0, 2.0], start_ms=0.0, end_ms=10.0)
    )
    result = project_features(mapping, items)
    assert result.status == "partial"

    one = _items()[0]
    one["spectrum"]["status"] = "unavailable"
    one["spectrum"]["reason"] = "window_too_short"
    result2 = project_features(mapping, [one])
    assert result2.status == "partial"
    rep = result2.projection("rep-2s")
    mdf = next(s for s in rep.spectral_scalars if s.name == "mdf_hz")
    assert mdf.status == "unavailable"
    assert mdf.reason == "window_too_short"
    assert rep.envelope.status == "available"


def test_phase_feature_result_dataclass_shape_is_accepted():
    """A07's PhaseFeatureResult is a dataclass with to_dict(); use a mapping copy."""

    raw = json.loads(A07_SAMPLE.read_text(encoding="utf-8"))
    result_json = raw["result"]

    class FakeResult:
        def to_dict(self):
            return copy.deepcopy(result_json)

    # Build a tiny mapping for the A07 rep id
    reps = [
        two_phase_rep("a07-demo-rep-1", 900.0, 900.0, start_ms=10300.0, anchor_name=""),
        two_phase_rep("b", 1200.0, 1200.0, start_ms=20300.0, anchor_name=""),
        two_phase_rep("c", 700.0, 700.0, start_ms=30300.0, anchor_name=""),
    ]
    mapping = fit_progress(reps)
    result = project_features(mapping, FakeResult())
    assert result.status == "available"
    rep = result.projection("a07-demo-rep-1")
    assert rep.envelope.n_projected == len(result_json["envelope"]["time_ms"])
    assert list(rep.envelope.value_uv) == pytest.approx(result_json["envelope"]["value_uv"])


def test_real_a07_sample_projects_onto_template_progress_without_recompute():
    raw = json.loads(A07_SAMPLE.read_text(encoding="utf-8"))
    a07 = copy.deepcopy(raw["result"])
    reps = [
        two_phase_rep("a07-demo-rep-1", 900.0, 900.0, start_ms=10300.0, anchor_name=""),
        two_phase_rep("b", 1200.0, 1200.0, start_ms=20300.0, anchor_name=""),
        two_phase_rep("c", 700.0, 700.0, start_ms=30300.0, anchor_name=""),
    ]
    mapping = fit_progress(reps)
    assert mapping.status == "available"
    result = project_features(mapping, [a07])
    assert result.status == "available"
    rep = result.projection("a07-demo-rep-1")
    env = rep.envelope
    assert list(env.value_uv) == pytest.approx(a07["envelope"]["value_uv"])
    assert list(env.time_ms) == pytest.approx(a07["envelope"]["time_ms"])
    assert env.n_projected == len(a07["envelope"]["time_ms"])
    assert env.progress_pct[0] == pytest.approx(
        mapping.to_progress("a07-demo-rep-1", a07["envelope"]["time_ms"][0])
    )
    assert env.progress_pct[-1] == pytest.approx(
        mapping.to_progress("a07-demo-rep-1", a07["envelope"]["time_ms"][-1])
    )
    assert all(env.progress_pct[i] < env.progress_pct[i + 1] for i in range(len(env.progress_pct) - 1))
    scalars = {s.name: s for s in rep.spectral_scalars}
    assert scalars["mdf_hz"].value == pytest.approx(a07["spectrum"]["mdf_hz"])
    assert scalars["mdf_hz"].progress_start_pct == pytest.approx(0.0)
    assert scalars["mdf_hz"].progress_end_pct == pytest.approx(50.0)
    assert scalars["mdf_hz"].progress_width_pct == pytest.approx(50.0)
    # per-Welch-window progress spans (A07 window 256 samples at 500 Hz = 512 ms)
    welch = rep.diagnostics["welch_window_progress"]
    assert len(welch) == len(a07["spectrum"]["window_start_ms"]) == 2
    assert welch[0]["window_end_ms"] == pytest.approx(10300.0 + 512.0)
    assert welch[0]["status"] == "available"
    # all spectral scalars keep their window start/end equal to the A07 phase window
    assert scalars["band_60_120_ratio"].source_window_start_ms == 10300.0
    assert scalars["band_60_120_ratio"].source_window_end_ms == 11200.0


def test_result_to_dict_is_json_serialisable_and_has_interpretation():
    result = project_features(_mapping(), _items())
    payload = result.to_dict()
    json.dumps(payload, allow_nan=False)
    assert "not joint angle" in payload["interpretation"] or "not a joint angle" in payload["interpretation"]
    assert payload["projections"][0]["envelope"]["progress_pct"][1] == 12.5
