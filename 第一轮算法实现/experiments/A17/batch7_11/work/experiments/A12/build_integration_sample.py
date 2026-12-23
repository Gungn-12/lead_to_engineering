"""Cross-module evidence: real A11 phases + the saved A07 phase feature sample.

Run from E::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A12/build_integration_sample.py

* runs the actual ``smartmuscle.phase.turn_candidates`` / ``resolve_phases`` on
  three synthetic kinematic recordings of three different speeds;
* feeds the resulting A11 phase dictionaries to ``fit_progress``;
* projects the saved A07 ``a12_phase_feature_sample.v1.json`` result through
  that mapping with ``project_features``;
* writes ``integration_sample.v1.json``.

Nothing here is a real-device measurement; the kinematics are synthetic and
the A07 sample is the synthetic saved A07 sample.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.alignment import fit_progress, project_features  # noqa: E402
from smartmuscle.phase import resolve_phases, turn_candidates  # noqa: E402

OUT = Path(__file__).resolve().parent
A07_SAMPLE = E / "experiments" / "A07" / "samples" / "a12_phase_feature_sample.v1.json"

SPECS = [
    ("a07-demo-rep-1", 10300.0, 11180.0, 14800.0),
    ("a12-slow-rep", 20300.0, 22160.0, 28700.0),
    ("a12-fast-rep", 30300.0, 30980.0, 33400.0),
]


def a11_rep(rep_id, start, transition, end):
    t = np.arange(0.0, end + 10.0, 10.0)
    gyro = np.zeros((len(t), 3))
    gyro[(t >= start) & (t < transition), 0] = 1.0
    gyro[t >= transition, 0] = -0.2
    ft = np.arange(0.0, end + 20.0, 20.0)
    flex = np.interp(ft, [0, start, transition, transition + 800, end], [50, 50, 100, 80, 55])
    rep = {
        "id": rep_id,
        "session_id": "sess-a12-integration",
        "set_id": "set-a12-integration",
        "revision": 1,
        "source_ids": ["a12-synthetic-kinematics"],
        "start_ms": float(start),
        "end_ms": float(end),
    }
    signals = {"imu": np.column_stack([np.zeros((len(t), 3)), gyro]), "flex": flex}
    candidates = turn_candidates(rep, signals)
    resolution = resolve_phases(rep, candidates, None, None)
    return rep, candidates, resolution


def main() -> int:
    a07_raw = json.loads(A07_SAMPLE.read_text(encoding="utf-8"))
    a07 = a07_raw["result"]
    a11_output = []
    reps = []
    for rep_id, start, transition, end in SPECS:
        rep, candidates, resolution = a11_rep(rep_id, start, transition, end)
        phases = [phase.to_dict() for phase in resolution.phases]
        a11_output.append(
            {
                "rep_id": rep_id,
                "rep_start_ms": rep["start_ms"],
                "rep_end_ms": rep["end_ms"],
                "candidate_status": candidates.status,
                "selected_candidate": candidates.preferred,
                "turn_time_ms": resolution.turn_time_ms,
                "resolution_status": resolution.status,
                "phases": phases,
            }
        )
        reps.append(
            {
                "rep_id": rep_id,
                "qualified": True,
                "sync_ok": True,
                "phases": phases,
            }
        )

    mapping = fit_progress(reps)
    projection = project_features(mapping, [a07])
    projected = projection.projection(a07["rep_id"])
    envelope = projected.envelope
    scalars = [s.to_dict() for s in projected.spectral_scalars]

    payload = {
        "schema_version": "a12.integration_sample.v1",
        "producer": "A12-B5-R1",
        "contract_version": "1.0.0",
        "evidence_level": "synthetic kinematics through real A11 + saved synthetic A07 sample; "
        "offline T4-shaped integration, not real-device validation",
        "sources": {
            "a07_sample": str(A07_SAMPLE.relative_to(E)),
            "a07_sample_sha256": hashlib.sha256(A07_SAMPLE.read_bytes()).hexdigest(),
            "a07_result_rep_id": a07["rep_id"],
            "a07_result_phase_type": a07["phase_type"],
            "a07_phase_window_ms": [a07["start_ms"], a07["end_ms"]],
        },
        "a11_phase_results": a11_output,
        "mapping": {
            "status": mapping.status,
            "reason": mapping.reason,
            "template_source_rep_ids": list(mapping.template.source_rep_ids),
            "template_phase_types": list(mapping.template.phase_types),
            "template_anchor_names": list(mapping.template.anchor_names),
            "template_anchor_progress_pct": list(mapping.template.anchor_progress_pct),
            "anchor_dispersion_pct": list(mapping.template.anchor_dispersion_pct),
            "mapping_digest": mapping.mapping_digest,
            "rep_2s_like_anchor_time_ms": list(mapping.reps["a07-demo-rep-1"].anchor_time_ms),
            "rep_2s_like_anchor_progress_pct": list(
                mapping.reps["a07-demo-rep-1"].anchor_progress_pct
            ),
            "phase_spans_a07_rep": [dict(x) for x in mapping.reps["a07-demo-rep-1"].phase_spans],
        },
        "projection": {
            "status": projection.status,
            "reason": projection.reason,
            "rep_id": projected.rep_id,
            "rep_status": projected.status,
            "envelope": {
                "n_input": envelope.n_input,
                "n_projected": envelope.n_projected,
                "n_dropped": envelope.n_dropped,
                "first_progress_pct": envelope.progress_pct[0],
                "last_progress_pct": envelope.progress_pct[-1],
                "peak_progress_pct": envelope.peak_progress_pct,
                "peak_time_ms": envelope.peak_time_ms,
                "peak_value_uv": envelope.peak_value_uv,
                "values_equal_a07": list(envelope.value_uv)
                == [float(x) for x in a07["envelope"]["value_uv"]],
                "time_equal_a07": list(envelope.time_ms)
                == [float(x) for x in a07["envelope"]["time_ms"]],
            },
            "spectral_scalars": scalars,
            "welch_window_progress": projected.diagnostics["welch_window_progress"],
        },
        "checks": {
            "mapping_available": mapping.status == "available",
            "template_has_two_common_phases": mapping.template.phase_types
            == ("concentric", "eccentric"),
            "a11_turn_matches_a07_phase_end": a11_output[0]["phases"][0]["end_ms"] == 11200.0,
            "projection_available": projection.status == "available",
            "envelope_values_unchanged": list(envelope.value_uv)
            == [float(x) for x in a07["envelope"]["value_uv"]],
            "mdf_window_projected": any(
                s["name"] == "mdf_hz"
                and s["status"] == "available"
                and s["progress_start_pct"] == 0.0
                and s["progress_end_pct"] is not None
                for s in scalars
            ),
        },
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    (OUT / "integration_sample.v1.json").write_text(text, encoding="utf-8")
    print(json.dumps(payload["checks"], ensure_ascii=False))
    return 0 if all(payload["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
