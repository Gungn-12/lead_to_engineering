"""标准试做：极性、变幅、一致性、EMG 个人分位数、安装主轴/旋转。

设计要点：

* **极性只从可信加载阶段的实测 FLEX 变化得到**；三次试做要求方向标注已
  由外部核对（``direction_verified=True``）并给出 ``loading_interval_ms``。
  A04 不凭动作名称猜方向，也不强行给正方向。
* 三次极性必须一致、变幅一致，否则 ``channels.flex.calibrated=False``，
  原因保留（A08 据此走无 FLEX 路径）。
* 安装旋转``R_mount`` 只有在调用方给了姿态约束基向量时才求解；否则保留
  可识别的设备主轴 ``main_axis_device``，并明确说 ``insufficient_posture_constraints``。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .errors import CalibrationInputError
from .inputs import (
    mean,
    median,
    parse_emg_series,
    parse_flex_series,
    parse_gyro_series,
    parse_interval,
    percentile,
    stdev,
)

_TRIAL_INVALID_REASONS = (
    "trial_missing_flex",
    "trial_direction_unverified",
    "trial_loading_phase_invalid",
    "trial_gap",
    "trial_saturated",
    "trial_flatline",
    "trial_low_snr",
    "trial_loading_not_credible",
)


def _norm(v: Sequence[float]) -> float:
    return math.sqrt(math.fsum(float(x) * float(x) for x in v))


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return math.fsum(float(x) * float(y) for x, y in zip(a, b))


def _cross(a: Sequence[float], b: Sequence[float]) -> list[float]:
    return [
        float(a[1]) * float(b[2]) - float(a[2]) * float(b[1]),
        float(a[2]) * float(b[0]) - float(a[0]) * float(b[2]),
        float(a[0]) * float(b[1]) - float(a[1]) * float(b[0]),
    ]


def _unit(v: Sequence[float]) -> list[float] | None:
    n = _norm(v)
    if n <= 1e-12:
        return None
    return [float(x) / n for x in v]


def _matmul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [
        [math.fsum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)]
        for i in range(3)
    ]


def _transpose(a: list[list[float]]) -> list[list[float]]:
    return [[a[j][i] for j in range(3)] for i in range(3)]


def _det3(m: list[list[float]]) -> float:
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )


def solve_mount_rotation(
    posture_constraints: Mapping[str, Any] | None,
    *,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    """Solve ``R_mount`` (device→body) from orthonormal posture basis pairs.

    Accepted shape::

        {"pairs": [{"device": [..3..], "body": [..3..]}, ...], "body_frame": "..."}

    or ``{"device_vectors": [[...],[...]], "body_vectors": [[...],[...]]}``.

    Requires at least two non-collinear (orthonormal within tolerance) vector
    pairs in the same handedness. Returns ``status='valid'`` with a 3×3
    row-major ``matrix``, ``determinant``, ``orthogonality_max_error`` and
    ``direction='device_to_body'``; otherwise ``status='unavailable'`` with
    a reason (never a fabricated identity matrix).
    """

    tol = float(config["calibration"]["rotation_orthogonality_tol"])
    empty = {
        "calibrated": False,
        "matrix": None,
        "determinant": None,
        "orthogonality_max_error": None,
        "direction": None,
        "body_frame": None,
        "reason": None,
        "status": "unavailable",
    }
    if not posture_constraints:
        empty["reason"] = "insufficient_posture_constraints"
        return empty
    dvecs: list[Sequence[float]] = []
    bvecs: list[Sequence[float]] = []
    frame = None
    if isinstance(posture_constraints, Mapping):
        frame = posture_constraints.get("body_frame")
        if "pairs" in posture_constraints and isinstance(posture_constraints["pairs"], Sequence):
            for i, pair in enumerate(posture_constraints["pairs"]):
                if not isinstance(pair, Mapping) or "device" not in pair or "body" not in pair:
                    raise CalibrationInputError("MALFORMED_POSTURE", f"posture_constraints.pairs[{i}] needs device/body")
                dvecs.append(pair["device"])
                bvecs.append(pair["body"])
        elif "device_vectors" in posture_constraints and "body_vectors" in posture_constraints:
            dvecs = list(posture_constraints["device_vectors"])
            bvecs = list(posture_constraints["body_vectors"])
        else:
            empty["reason"] = "malformed_posture_constraints"
            return empty
    else:
        empty["reason"] = "malformed_posture_constraints"
        return empty

    if len(dvecs) != len(bvecs) or len(dvecs) < 2:
        empty["reason"] = "insufficient_posture_constraints"
        return empty
    try:
        d1 = _unit([float(x) for x in dvecs[0]])
        d2 = _unit([float(x) for x in dvecs[1]])
        b1 = _unit([float(x) for x in bvecs[0]])
        b2 = _unit([float(x) for x in bvecs[1]])
    except (TypeError, ValueError):
        raise CalibrationInputError("MALFORMED_POSTURE", "posture constraint vectors must be 3 numbers")
    if d1 is None or d2 is None or b1 is None or b2 is None:
        empty["reason"] = "degenerate_posture_constraints"
        return empty
    if abs(_dot(d1, d2)) > tol or abs(_dot(b1, b2)) > tol:
        empty["reason"] = "posture_constraints_not_orthonormal"
        return empty
    d3 = _cross(d1, d2)
    b3 = _cross(b1, b2)
    d_mat = [[d1[i], d2[i], d3[i]] for i in range(3)]
    b_mat = [[b1[i], b2[i], b3[i]] for i in range(3)]
    # R = B * D^T  (columns: body basis = R * device basis)
    r = _matmul(b_mat, _transpose(d_mat))
    rt_r = _matmul(_transpose(r), r)
    orth_err = max(
        abs(rt_r[i][j] - (1.0 if i == j else 0.0)) for i in range(3) for j in range(3)
    )
    det = _det3(r)
    out = dict(empty)
    out.update(
        {
            "matrix": r,
            "determinant": det,
            "orthogonality_max_error": orth_err,
            "direction": "device_to_body",
            "body_frame": frame,
        }
    )
    if orth_err > tol or abs(det - 1.0) > tol:
        out["status"] = "unavailable"
        out["calibrated"] = False
        out["reason"] = "rotation_not_orthonormal"
        return out
    out["status"] = "valid"
    out["calibrated"] = True
    return out


def _trial_loading_interval(trial: Mapping[str, Any]) -> tuple[float, float] | None:
    if "loading_interval_ms" in trial:
        try:
            return parse_interval(trial["loading_interval_ms"])
        except Exception:
            return None
    if "loading_interval" in trial:
        try:
            return parse_interval(trial["loading_interval"])
        except Exception:
            return None
    if "loading_start_ms" in trial and "loading_end_ms" in trial:
        try:
            return parse_interval((trial["loading_start_ms"], trial["loading_end_ms"]))
        except Exception:
            return None
    return None


def evaluate_trials(
    trials: Sequence[Mapping[str, Any]] | None,
    rest_estimates: Mapping[str, Any],
    cfg_all: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Evaluate the standard trials and aggregate FLEX polarity / EMG ref / axis.

    Returns ``(trial_summaries, flex_channel, emg_reference, mount_axis)``.
    """

    cfg = cfg_all["calibration"]
    rest_flex = rest_estimates.get("flex") or {}
    rest_median = rest_flex.get("rest_median_adc")
    rest_sigma = rest_flex.get("sigma_adc")
    rest_emg = rest_estimates.get("emg") or {}
    rest_emg_mean = rest_emg.get("mean_uV")
    rest_gyro_bias = (rest_estimates.get("gyro") or {}).get("bias_rad_s")

    summaries: list[dict[str, Any]] = []
    emg_abs_dev: list[float] = []
    axis_units: list[list[float]] = []
    trial_list = list(trials or [])
    for pos, trial in enumerate(trial_list):
        if not isinstance(trial, Mapping):
            raise CalibrationInputError("MALFORMED_TRIAL", f"trial[{pos}] must be a mapping")
        idx = trial.get("index", pos + 1)
        reasons: list[str] = []
        summary: dict[str, Any] = {
            "index": idx,
            "valid": False,
            "reasons": reasons,
            "motion": trial.get("motion"),
            "direction_verified": bool(
                trial.get("direction_verified", trial.get("motion_direction_verified", False))
            ),
            "start_ms": trial.get("start_ms"),
            "end_ms": trial.get("end_ms"),
            "loading_interval_ms": None,
            "loading_samples": 0,
            "signed_loading_change_adc": None,
            "amplitude_adc": None,
            "polarity": None,
            "emg_p50_uV": None,
            "emg_p90_uV": None,
            "main_axis_device": None,
            "axis_consistency": None,
            "source_ids": [str(s) for s in trial.get("source_ids", ())],
        }

        if trial.get("flex") is None:
            reasons.append("trial_missing_flex")
            summaries.append(summary)
            continue
        try:
            ft, fv = parse_flex_series(trial["flex"])
        except CalibrationInputError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            raise CalibrationInputError("MALFORMED_TRIAL", f"trial[{pos}].flex is malformed") from exc
        summary["n_flex_samples"] = len(ft)
        if len(ft) < 3:
            reasons.append("trial_loading_phase_invalid")
            summaries.append(summary)
            continue
        if any(ft[i + 1] <= ft[i] for i in range(len(ft) - 1)):
            raise CalibrationInputError("NON_MONOTONIC_TIME", f"trial[{pos}].flex t_ms must be strictly increasing")

        # structural quality of the trial FLEX window
        dt = [ft[i + 1] - ft[i] for i in range(len(ft) - 1)]
        med_dt = median(dt) or 0.0
        if max(dt) > float(cfg["gap_factor"]) * med_dt + 1e-9:
            reasons.append("trial_gap")
        if len(set(fv)) <= int(cfg["flatline_unique_max"]):
            reasons.append("trial_flatline")
        flex_obj = trial.get("flex")
        if isinstance(flex_obj, Mapping):
            rail = flex_obj.get("rail", flex_obj.get("rail_value"))
            if flex_obj.get("saturated") is True or flex_obj.get("saturated_indices"):
                reasons.append("trial_saturated")
            elif isinstance(rail, (int, float)) and rail != 0 and any(abs(v) >= abs(rail) * 0.999 for v in fv):
                reasons.append("trial_saturated")

        if not summary["direction_verified"]:
            reasons.append("trial_direction_unverified")

        interval = _trial_loading_interval(trial)
        if interval is None:
            reasons.append("trial_loading_phase_invalid")
            summaries.append(summary)
            continue
        lo, hi = interval
        summary["loading_interval_ms"] = [lo, hi]
        if rest_median is None or rest_sigma is None:
            reasons.append("rest_missing_flex")
            summaries.append(summary)
            continue

        loading_idx = [i for i, t in enumerate(ft) if lo <= t < hi]
        summary["loading_samples"] = len(loading_idx)
        if len(loading_idx) < int(cfg["trial_loading_min_samples"]):
            reasons.append("trial_loading_phase_invalid")
            summaries.append(summary)
            continue
        if lo < ft[0] - med_dt - 1e-9 or hi > ft[-1] + med_dt + 1e-9:
            reasons.append("trial_loading_phase_invalid")
        deltas = [fv[i] - float(rest_median) for i in loading_idx]
        signed_change = median(deltas)
        assert signed_change is not None
        amplitude = abs(signed_change)
        epsilon = float(cfg["trial_amplitude_sigma_k"]) * float(rest_sigma)
        summary["signed_loading_change_adc"] = signed_change
        summary["amplitude_adc"] = amplitude
        summary["noise_epsilon_adc"] = epsilon
        if amplitude <= 0.0 or amplitude < epsilon - 1e-12:
            reasons.append("trial_low_snr")
        else:
            polarity = 1 if signed_change > 0 else -1
            same_sign = sum(
                1 for d in deltas if (d > 0) == (signed_change > 0) and abs(d) >= 0.5 * epsilon
            )
            frac = same_sign / len(deltas)
            summary["loading_sign_consistency"] = frac
            if frac < float(cfg["trial_loading_sign_consistency_min"]):
                reasons.append("trial_loading_not_credible")
            summary["polarity"] = polarity

        # trial EMG quantiles (absolute deviation from rest mean, during loading)
        if trial.get("emg") is not None and rest_emg_mean is not None:
            et, ev = parse_emg_series(trial["emg"])
            vals = [abs(v - float(rest_emg_mean)) for t, v in zip(et, ev) if lo <= t < hi]
            if vals:
                p50 = percentile(vals, 50.0)
                p90 = percentile(vals, 90.0)
                summary["emg_p50_uV"] = p50
                summary["emg_p90_uV"] = p90
                if not reasons:
                    emg_abs_dev.extend(vals)

        # trial gyro loading mean vector → main motion axis in device coordinates
        if trial.get("gyro") is not None:
            gt, gx, gy, gz = parse_gyro_series(trial["gyro"])
            sel = [(x, y, z) for t, x, y, z in zip(gt, gx, gy, gz) if lo <= t < hi]
            if sel:
                mv = [mean([v[0] for v in sel]) or 0.0, mean([v[1] for v in sel]) or 0.0, mean([v[2] for v in sel]) or 0.0]
                if rest_gyro_bias is not None:
                    mv = [mv[i] - float(rest_gyro_bias[i]) for i in range(3)]
                unit = _unit(mv)
                summary["loading_gyro_mean_rad_s"] = mv
                if unit is not None and _norm(mv) > float(cfg["rest_gyro_motion_norm_rad_s"]):
                    summary["main_axis_device"] = unit
                    if not reasons:
                        axis_units.append(unit)

        summary["valid"] = not reasons
        summaries.append(summary)

    valid_trials = [s for s in summaries if s["valid"]]
    polarities = [s["polarity"] for s in valid_trials]
    amplitudes = [float(s["amplitude_adc"]) for s in valid_trials if s["amplitude_adc"] is not None]

    flex_channel: dict[str, Any] = {
        "calibrated": False,
        "reason": None,
        "rest_median_adc": rest_median,
        "sigma_adc": rest_sigma,
        "polarity": None,
        "trials_consistent": False,
        "trial_polarities": polarities,
        "trial_amplitudes_adc": amplitudes,
        "amplitude_cv": None,
        "mean_amplitude_adc": None,
        "noise_epsilon_adc": None,
        "n_trials_valid": len(valid_trials),
    }

    if rest_median is None or rest_sigma is None:
        flex_channel["reason"] = "rest_missing_flex"
    elif len(valid_trials) < int(cfg["trials_min"]):
        flex_channel["reason"] = "flex_trials_incomplete"
        flex_channel["failed_trials"] = [
            {"index": s["index"], "reasons": list(s["reasons"])} for s in summaries if not s["valid"]
        ]
    elif len(set(polarities)) > 1:
        flex_channel["reason"] = "flex_polarity_conflict"
    else:
        mean_amp = mean(amplitudes) or 0.0
        cv = (stdev(amplitudes) / mean_amp) if mean_amp > 0 else float("inf")
        flex_channel["mean_amplitude_adc"] = mean_amp
        flex_channel["amplitude_cv"] = cv
        flex_channel["noise_epsilon_adc"] = float(cfg["trial_amplitude_sigma_k"]) * float(rest_sigma)
        if not math.isfinite(cv) or cv > float(cfg["trial_amplitude_consistency_cv_max"]):
            flex_channel["reason"] = "flex_trial_amplitude_inconsistent"
        else:
            flex_channel["calibrated"] = True
            flex_channel["trials_consistent"] = True
            flex_channel["polarity"] = polarities[0]

    emg_reference: dict[str, Any] = {
        "p50_uV": None,
        "p90_uV": None,
        "n": len(emg_abs_dev),
        "method": "percentile_abs_deviation_from_rest_mean_during_loading",
        "reason": None if emg_abs_dev else "trial_emg_missing",
    }
    if emg_abs_dev:
        pcts = [float(p) for p in cfg["emg_ref_percentiles"]]
        if len(pcts) >= 2:
            emg_reference["p50_uV"] = percentile(emg_abs_dev, pcts[0])
            emg_reference["p90_uV"] = percentile(emg_abs_dev, pcts[1])

    # --- mount axis -------------------------------------------------------
    mount_axis: dict[str, Any] = {
        "main_axis_device": None,
        "axis_consistency": None,
        "axis_valid": False,
        "reason": None,
    }
    if axis_units:
        avg = [
            math.fsum(u[i] for u in axis_units) / len(axis_units) for i in range(3)
        ]
        consistency = _norm(avg)
        axis = _unit(avg)
        mount_axis["axis_consistency"] = consistency
        mount_axis["main_axis_device"] = axis
        if consistency >= float(cfg["mount_axis_consistency_min"]) and axis is not None:
            mount_axis["axis_valid"] = True
        else:
            mount_axis["reason"] = "axis_inconsistent"
    else:
        mount_axis["reason"] = "missing_trial_gyro"

    return summaries, flex_channel, emg_reference, mount_axis
