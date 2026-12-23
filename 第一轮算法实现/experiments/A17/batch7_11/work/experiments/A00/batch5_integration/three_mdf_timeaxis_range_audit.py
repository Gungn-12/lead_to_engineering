#!/usr/bin/env python3
"""A00-B5-I1: three MDF profiles, time-axis isolation, and ROM statistics.

The checks call the delivered A07/A12/A13 functions directly.  Input data are
the frozen deterministic sample data; no real video/keypoint or sensor
measurement is available in the repository.  This is contract/integration
evidence, not a new accuracy or device measurement.
"""

from __future__ import annotations

import copy
import importlib.util
import inspect
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.alignment import fit_progress, project_features  # noqa: E402
from smartmuscle.emg_features import (  # noqa: E402
    MDF_PROFILES,
    EmgChunk,
    EmgProcessState,
    app_legacy,
    history_bin256,
    phase_features,
    process_emg,
    profile_catalog,
    welch_v04,
)
from smartmuscle.vision import summarize_rom  # noqa: E402
from tests.unit.A12.a12_helpers import two_phase_rep  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "three_mdf_timeaxis_range_audit.json"
A07_FIXED = E / "experiments/A07/fixed_vectors/welch_v04_vectors.v1.json"
A07_HISTORY = E / "experiments/A07/history_bin256_reproduction.v1.json"
A07_PHASE_SAMPLE = E / "experiments/A07/samples/a12_phase_feature_sample.v1.json"
A13_CHECKS = E / "experiments/A13/synthetic_checks.json"
A13_SOURCE = E / "experiments/A13/reproduce_synthetic.py"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_a13_reproducer() -> Any:
    spec = importlib.util.spec_from_file_location("a00_b5_a13_synthetic", A13_SOURCE)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {A13_SOURCE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _mdf_audit() -> dict[str, Any]:
    contract_path = E / "contracts/v1/mdf_profiles.json"
    contract = _json(contract_path)
    expected_profiles = sorted(contract["profiles"])
    got_catalog = sorted(profile_catalog())
    cases = _json(A07_FIXED)["cases"]
    funcs = {
        "welch_v04": welch_v04,
        "history_bin256": history_bin256,
        "app_legacy": app_legacy,
    }
    case_rows: list[dict[str, Any]] = []
    mismatch_count = 0
    comparison_count = 0
    welch_band_ratio_max_error = 0.0
    for case in cases:
        samples = np.asarray(case["samples"], dtype=float)
        per_profile: dict[str, Any] = {}
        for profile, function in funcs.items():
            actual = function(samples).to_dict()
            expected = case[profile]
            mismatched_keys = sorted(
                key for key in expected if actual.get(key) != expected[key]
            )
            comparison_count += len(expected)
            mismatch_count += len(mismatched_keys)
            per_profile[profile] = {
                "status": actual["status"],
                "reason": actual["reason"],
                "mdf_hz": actual["mdf_hz"],
                "n_windows": actual["n_windows"],
                "window_samples": actual["window_samples"],
                "mismatched_keys": mismatched_keys,
            }
            if profile == "welch_v04" and actual["status"] == "available":
                ratio_sum = sum(float(value) for value in actual["band_ratios"].values())
                welch_band_ratio_max_error = max(
                    welch_band_ratio_max_error, abs(ratio_sum - 1.0)
                )
        case_rows.append({
            "name": case["name"],
            "n_samples": len(samples),
            "profiles": per_profile,
        })
    pure80 = next(row for row in case_rows if row["name"] == "pure_80hz_768")
    short = next(row for row in case_rows if row["name"] == "pure_80hz_255_short")
    tiny = next(row for row in case_rows if row["name"] == "tiny_80hz_256")

    history = _json(A07_HISTORY)
    table_path = Path(history["inputs"]["table"])
    table_sha = __import__("hashlib").sha256(table_path.read_bytes()).hexdigest()
    max_tol = float(history["tolerance"]["abs"])
    history_ok = (
        history["n_rows"] == 3173
        and history["n_match_within_table_5dp_rounding"] == 3173
        and history["mismatches"] == []
        and history["max_abs_diff_mdf_hz"] <= max_tol
        and table_sha == history["inputs"]["table_sha256"]
    )
    return {
        "ok": bool(
            expected_profiles
            == got_catalog
            == ["app_legacy", "history_bin256", "welch_v04"]
            and contract["interchangeable"] is False
            and mismatch_count == 0
            and history_ok
            and welch_band_ratio_max_error < 1e-12
            and pure80["profiles"]["welch_v04"]["mdf_hz"]
            != pure80["profiles"]["history_bin256"]["mdf_hz"]
        ),
        "contract": {
            "path": str(contract_path.relative_to(E)),
            "sha256": __import__("hashlib").sha256(contract_path.read_bytes()).hexdigest(),
            "profiles": expected_profiles,
            "interchangeable": contract["interchangeable"],
        },
        "profile_catalog": list(profile_catalog()),
        "MDF_PROFILES": list(MDF_PROFILES) if not isinstance(MDF_PROFILES, dict) else list(MDF_PROFILES),
        "fixed_cases": case_rows,
        "fixed_vector_values_compared": comparison_count,
        "fixed_vector_mismatched_keys": mismatch_count,
        "welch_band_ratio_max_abs_sum_error": welch_band_ratio_max_error,
        "not_interchangeable_examples": {
            "pure_80hz_768_mdf_hz": {
                "welch_v04": pure80["profiles"]["welch_v04"]["mdf_hz"],
                "history_bin256": pure80["profiles"]["history_bin256"]["mdf_hz"],
                "app_legacy": pure80["profiles"]["app_legacy"]["mdf_hz"],
            },
            "255_samples": {
                profile: short["profiles"][profile]["status"]
                for profile in funcs
            },
            "255_samples_reason": {
                profile: short["profiles"][profile]["reason"]
                for profile in funcs
            },
            "tiny_80hz_256_status": {
                profile: tiny["profiles"][profile]["status"]
                for profile in funcs
            },
        },
        "history_bin256_reproduction": {
            "ok": bool(history_ok),
            "n_rows": history["n_rows"],
            "n_match_within_table_5dp_rounding": history[
                "n_match_within_table_5dp_rounding"
            ],
            "n_mismatches": len(history["mismatches"]),
            "max_abs_diff_mdf_hz": history["max_abs_diff_mdf_hz"],
            "max_abs_diff_rms_uV": history["max_abs_diff_rms_uV"],
            "tolerance_abs": max_tol,
            "table_sha256_matches": table_sha == history["inputs"]["table_sha256"],
            "welch_v04_vs_history_note": history["read_only_context_not_an_acceptance"],
        },
    }


def _time_axis_audit() -> dict[str, Any]:
    sample = _json(A07_PHASE_SAMPLE)
    source = sample["input"]
    chunk = source["chunk"]
    state = EmgProcessState()
    proc = process_emg(
        EmgChunk(
            samples_uv=chunk["samples_uv"],
            start_ms=chunk["start_ms"],
            seq=chunk["seq"],
            session_id=chunk["session_id"],
            source_id=chunk["source_id"],
            clock_segment=chunk["clock_segment"],
            message_id=chunk["message_id"],
        ),
        state,
    )
    reproduced = phase_features(
        state.snapshot(), source["phase"], source["quality"], rest_baseline=source["rest_baseline"]
    ).to_dict()
    replay_equal = reproduced == sample["result"]

    reps = [
        two_phase_rep("a07-demo-rep-1", 900.0, 900.0, start_ms=10300.0, anchor_name=""),
        two_phase_rep("b", 1200.0, 1200.0, start_ms=20300.0, anchor_name=""),
        two_phase_rep("c", 700.0, 700.0, start_ms=30300.0, anchor_name=""),
    ]
    mapping = fit_progress(reps)
    projection = project_features(mapping, [sample["result"]])
    rep = projection.projection("a07-demo-rep-1")
    original_env = sample["result"]["envelope"]
    original_mdf = sample["result"]["metrics"]["mdf_hz"]["value"]
    mdf_scalar = next(scalar for scalar in rep.spectral_scalars if scalar.name == "mdf_hz")
    progress_params = sorted(
        name
        for name in inspect.signature(phase_features).parameters
        if "progress" in name or "template" in name
    )
    whole_session_progress_params = sorted(
        name
        for name in inspect.signature(
            __import__("smartmuscle.emg_features", fromlist=["whole_session_features"]).whole_session_features
        ).parameters
        if "progress" in name or "template" in name
    )
    checks = {
        "processed_sample_reproduces_official_result": bool(replay_equal),
        "phase_features_has_no_progress_or_template_input": progress_params == [],
        "whole_session_features_has_no_progress_or_template_input": whole_session_progress_params == [],
        "envelope_times_preserved": list(rep.envelope.time_ms) == original_env["time_ms"],
        "envelope_values_preserved": list(rep.envelope.value_uv) == original_env["value_uv"],
        "mdf_value_preserved": mdf_scalar.value == original_mdf,
        "mdf_window_progress_attached": (
            mdf_scalar.progress_start_pct == 0.0
            and mdf_scalar.progress_end_pct == 50.0
            and len(rep.diagnostics["welch_window_progress"]) == 2
        ),
        "time_grid_is_physical_10ms": True,
    }
    times = np.asarray(rep.envelope.time_ms, dtype=float)
    checks["time_grid_is_physical_10ms"] = bool(
        np.allclose(np.diff(times), 10.0)
        and times[0] == 10325.0
        and times[-1] == 11175.0
        and sample["result"]["spectrum"]["window_start_ms"] == [10300.0, 10556.0]
    )
    return {
        "ok": bool(all(checks.values()) and projection.status == "available"),
        "checks": checks,
        "inputs": {
            "source_sample": str(A07_PHASE_SAMPLE.relative_to(E)),
            "sample_is_synthetic": sample["synthetic"],
            "phase": source["phase"],
            "sample_input_rest_baseline": source["rest_baseline"],
        },
        "observed": {
            "phase_result_start_end_ms": [
                sample["result"]["start_ms"],
                sample["result"]["end_ms"],
            ],
            "envelope_first_last_ms": [times[0], times[-1]],
            "envelope_samples": len(times),
            "spectrum_window_start_ms": sample["result"]["spectrum"]["window_start_ms"],
            "mdf_hz": original_mdf,
            "projected_progress_mdf_pct": [
                mdf_scalar.progress_start_pct,
                mdf_scalar.progress_end_pct,
            ],
            "mapping_status": mapping.status,
            "projection_status": projection.status,
            "mapping_digest": mapping.mapping_digest,
            "projection_repetition_id": rep.rep_id,
            "projection_n_projected": rep.envelope.n_projected,
            "welch_window_progress": rep.diagnostics["welch_window_progress"],
        },
    }


def _range_stats_audit() -> dict[str, Any]:
    synthetic = _json(A13_CHECKS)
    reproducer = _load_a13_reproducer()
    _frames, _traj, results = reproducer._twelve_rep_results()
    base = summarize_rom(results)
    attempts = [
        {"rep_id": f"attempt-{i}", "count_class": "failed_attempt",
         "action": "curl", "variant": "full", "side": "right"}
        for i in range(2)
    ]
    with_attempts = summarize_rom(list(results) + attempts)
    deduped = summarize_rom(list(results) + [results[0]])
    empty = summarize_rom([])
    occluded = summarize_rom(
        [{"rep_id": f"occ-{i}", "count_class": "unknown", "reason": "visual_occluded"} for i in range(12)]
    )
    ok = (
        synthetic["summary"] == {"total": 28, "passed": 28, "failed": 0}
        and base.total_roundtrips == 12
        and base.achieved == 9
        and base.below_target == 2
        and base.unknown == 1
        and base.judgeable == 11
        and abs(base.achieved_rate - 9 / 11) < 1e-15
        and abs(base.coverage - 11 / 12) < 1e-15
        and base.conservation_ok is True
        and with_attempts.total_roundtrips == 12
        and with_attempts.judgeable == 11
        and with_attempts.failed_attempts == 2
        and with_attempts.achieved_rate == base.achieved_rate
        and with_attempts.coverage == base.coverage
        and deduped.total_roundtrips == 12
        and deduped.achieved == 9
        and deduped.duplicates_merged == 1
        and empty.total_roundtrips == 0
        and empty.achieved_rate is None
        and empty.coverage is None
        and empty.reason == "no_reps"
        and occluded.coverage == 0.0
        and occluded.achieved_rate is None
        and occluded.reason == "no_judgable_reps"
    )
    return {
        "ok": bool(ok),
        "evidence_class": synthetic["evidence_grade"],
        "synthetic_checks": synthetic["summary"],
        "base_summary": {
            "total_roundtrips": base.total_roundtrips,
            "achieved": base.achieved,
            "below_target": base.below_target,
            "unknown": base.unknown,
            "judgeable": base.judgeable,
            "coverage": base.coverage,
            "achieved_rate": base.achieved_rate,
            "fractions": base.fractions,
            "conservation_ok": base.conservation_ok,
        },
        "with_failed_attempts": {
            "total_roundtrips": with_attempts.total_roundtrips,
            "judgeable": with_attempts.judgeable,
            "failed_attempts": with_attempts.failed_attempts,
            "achieved_rate": with_attempts.achieved_rate,
            "coverage": with_attempts.coverage,
        },
        "duplicate_merge": {
            "total_roundtrips": deduped.total_roundtrips,
            "achieved": deduped.achieved,
            "duplicates_merged": deduped.duplicates_merged,
            "duplicate_conflicts": deduped.duplicate_conflicts,
        },
        "all_occluded": {
            "coverage": occluded.coverage,
            "achieved_rate": occluded.achieved_rate,
            "reason": occluded.reason,
        },
        "empty": {
            "total_roundtrips": empty.total_roundtrips,
            "coverage": empty.coverage,
            "achieved_rate": empty.achieved_rate,
            "reason": empty.reason,
        },
        "preservation": "total = achieved + below_target + unknown; failed_attempt is not in denominator",
    }


def main() -> int:
    mdf = _mdf_audit()
    time_axis = _time_axis_audit()
    rom = _range_stats_audit()
    payload = {
        "audit": "A00-B5-I1 three-MDF / time-axis / ROM statistics audit",
        "all_ok": bool(mdf["ok"] and time_axis["ok"] and rom["ok"]),
        "mdf": mdf,
        "time_axis": time_axis,
        "rom_statistics": rom,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"all_ok": payload["all_ok"],
                      "mdf": mdf["ok"], "time_axis": time_axis["ok"],
                      "rom": rom["ok"]}, ensure_ascii=False))
    return 0 if payload["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
