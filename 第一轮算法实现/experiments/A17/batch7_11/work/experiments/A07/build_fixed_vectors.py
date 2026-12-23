"""Build A07 fixed vectors and the read-only JS parity fixture (deterministic).

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A07/build_fixed_vectors.py

Writes only under experiments/A07/fixed_vectors/.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.emg_features import (  # noqa: E402
    CONFIG_VERSION,
    MODULE_VERSION,
    app_legacy,
    history_bin256,
    welch_v04,
)
from smartmuscle.emg_features.profiles import profile_contract_sha256  # noqa: E402

OUT = E / "experiments" / "A07" / "fixed_vectors"
OUT.mkdir(parents=True, exist_ok=True)


def _t(n: int) -> np.ndarray:
    return np.arange(n, dtype=np.float64) / 500.0


def cases() -> list[dict]:
    out = []
    n = 768
    t = _t(n)
    out.append({"name": "pure_80hz_768", "samples": np.sin(2 * np.pi * 80.0 * t)})

    n = 1024
    t = _t(n)
    out.append(
        {
            "name": "mixed_60_120_170_1024",
            "samples": (
                0.8 * np.sin(2 * np.pi * 60.0 * t)
                + 0.5 * np.sin(2 * np.pi * 120.0 * t + 0.3)
                + 0.2 * np.cos(2 * np.pi * 170.0 * t)
                + 0.05 * np.sin(2 * np.pi * 30.0 * t + 0.1)
            ),
        }
    )

    n = 384
    t = _t(n)
    out.append({"name": "two_tone_80_160_384", "samples": np.sin(2 * np.pi * 80.0 * t) + 0.4 * np.sin(2 * np.pi * 160.0 * t)})

    n = 512
    t = _t(n)
    out.append({"name": "chirp_40_to_200_512", "samples": np.sin(2 * np.pi * (40.0 * t + 0.5 * 160.0 * t * t))})

    n = 255
    out.append({"name": "pure_80hz_255_short", "samples": np.sin(2 * np.pi * 80.0 * _t(n))})

    n = 256
    out.append({"name": "zero_256", "samples": np.zeros(n)})
    out.append({"name": "dc_256", "samples": np.full(n, 5.0)})
    out.append({"name": "tiny_80hz_256", "samples": 1e-8 * np.sin(2 * np.pi * 80.0 * _t(n))})
    return out


def _summary(result, include_psd: bool = True) -> dict:
    payload = {
        "profile": result.profile,
        "status": result.status,
        "reason": result.reason,
        "n_samples": result.n_samples,
        "n_windows": result.n_windows,
        "window_start_samples": list(result.window_start_samples),
        "window_start_ms": None if result.window_start_ms is None else list(result.window_start_ms),
        "window_samples": result.window_samples,
        "overlap_samples": result.overlap_samples,
        "sampling_rate_hz": result.sampling_rate_hz,
        "window_type": result.window_type,
        "band_hz": list(result.band_hz),
        "mdf_hz": result.mdf_hz,
        "mnf_hz": result.mnf_hz,
        "band_ratios": dict(result.band_ratios),
        "band_powers_uv2": dict(result.band_powers_uv2),
        "total_band_power_uv2": result.total_band_power_uv2,
        "algorithm_version": result.algorithm_version,
    }
    if include_psd:
        payload["freq_hz"] = list(result.freq_hz)
        payload["psd_uv2_per_hz"] = list(result.psd_uv2_per_hz)
        payload["integration_grid_hz"] = (
            None if result.integration_grid_hz is None else list(result.integration_grid_hz)
        )
        payload["cumulative_band_power_uv2"] = (
            None
            if result.cumulative_band_power_uv2 is None
            else list(result.cumulative_band_power_uv2)
        )
    return payload


def main() -> None:
    doc = {
        "schema_version": "a07.welch_v04_fixed_vectors.v1",
        "module_version": MODULE_VERSION,
        "config_version": CONFIG_VERSION,
        "profile_contract_sha256": profile_contract_sha256(),
        "note": ("Fixed vectors are generated from deterministic formulas.  They are a "
                 "reproducibility contract for welch_v04, not tuned thresholds."),
        "welch_window_count_contract": {"255": 0, "256": 1, "384": 2},
        "welch_v04_definition": {
            "sampling_rate_hz": 500.0,
            "window_type": "hann_periodic",
            "window_samples": 256,
            "step_samples": 128,
            "overlap_samples": 128,
            "per_window_demean": True,
            "spectrum": "arithmetic mean of one-sided periodograms",
            "one_sided_scale": "2*|X|^2/(fs*sum(w^2)) for interior bins; DC and Nyquist once",
            "band_hz": [20.0, 210.0],
            "interpolation_endpoints_hz": [20.0, 60.0, 120.0, 210.0],
            "integration": "linear endpoint interpolation, trapezoid",
            "mdf_rule": "linear interpolation between adjacent cumulative-integral points at half total",
            "short_window": "window_too_short (n_windows == 0)",
            "zero_power": "zero_power (total band power exactly 0)",
            "low_power_floor_uv2": 1e-12,
        },
        "cases": [],
    }
    for case in cases():
        x = np.asarray(case["samples"], dtype=np.float64)
        w = welch_v04(x, sampling_rate_hz=500.0, scope="fixed_vector", branch="filtered")
        h = history_bin256(x, sampling_rate_hz=500.0, scope="fixed_vector", branch="filtered")
        a = app_legacy(x, sampling_rate_hz=500.0, scope="fixed_vector", branch="filtered")
        doc["cases"].append(
            {
                "name": case["name"],
                "n_samples": int(x.size),
                "formula_sha256": hashlib.sha256(x.astype("<f8").tobytes()).hexdigest(),
                "samples": [float(v) for v in x],
                "welch_v04": _summary(w),
                "history_bin256": _summary(h),
                "app_legacy": _summary(a),
            }
        )
    target = OUT / "welch_v04_vectors.v1.json"
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", target, target.stat().st_size)

    # ---- JS parity fixture: a deterministic raw EMG-like chunk ---------------
    n = 600
    t = _t(n)
    raw = (
        12.0 * np.sin(2 * np.pi * 80.0 * t)
        + 5.0 * np.sin(2 * np.pi * 50.0 * t + 0.2)
        + 4.0 * np.sin(2 * np.pi * 120.0 * t + 0.7)
        + 2.0 * np.cos(2 * np.pi * 33.0 * t)
    )
    raw = np.round(raw, 9)
    js_input = {
        "description": "A07 JS parity raw chunks: 600 samples @ 500 Hz, includes a 50 Hz component and is split in two chunks for state parity",
        "fs_hz": 500.0,
        "chunks": [
            {"start_ms": 1000.0, "seq": 0, "samples_uv": [float(v) for v in raw[:240]]},
            {"start_ms": 1480.0, "seq": 240, "samples_uv": [float(v) for v in raw[240:]]},
        ],
        "joined_samples_uv": [float(v) for v in raw],
    }
    (OUT / "js_parity_input.json").write_text(json.dumps(js_input) + "\n", encoding="utf-8")
    node_script = E / "experiments" / "A07" / "node_app_legacy_parity.js"
    out = OUT / "app_legacy_node_parity.v1.json"
    subprocess.run(["node", str(node_script), str(OUT / "js_parity_input.json"), str(out)], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
