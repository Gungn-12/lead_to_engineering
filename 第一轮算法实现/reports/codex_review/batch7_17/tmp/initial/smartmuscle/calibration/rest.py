"""算法 03 的静息参考：先查缺口/饱和/运动污染，再估计基线、噪声与偏置。

输入是 A02 原生物理量（EMG µV、gyro rad/s、FLEX ADC）。所有通道可选；
只有出现的通道才会被估计，缺失通道在 ``Calibration.channels`` 里标
``calibrated=false`` + ``missing_channel``。

本模块只做参考估计，不滤波、不做姿态解算/融合、不生产候选。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .config import resolve_config
from .errors import CalibrationInputError
from .inputs import (
    mean,
    median,
    parse_emg_series,
    parse_flex_series,
    parse_gyro_series,
    percentile,
    robust_sigma,
    stdev,
)
from .types import RestReference

_INVALID_REASONS = (
    "rest_gap",
    "rest_saturated",
    "rest_motion_contamination",
    "rest_flatline",
    "rest_too_few_samples",
    "rest_empty",
)
_PENDING_REASONS = ("rest_too_short",)


def _check_saturation(channel_obj: Any, values: Sequence[float], rest: Mapping[str, Any]) -> bool:
    if rest.get("saturated") is True:
        return True
    if isinstance(channel_obj, Mapping):
        if channel_obj.get("saturated") is True:
            return True
        indices = channel_obj.get("saturated_indices")
        if isinstance(indices, (list, tuple)) and len(indices) > 0:
            return True
        rail = channel_obj.get("rail", channel_obj.get("rail_value"))
        if isinstance(rail, (int, float)) and not isinstance(rail, bool) and rail != 0:
            limit = abs(float(rail)) * 0.999
            if any(abs(float(v)) >= limit for v in values):
                return True
    return False


def summarize_rest(rest: Any, *, config: Mapping[str, Any] | None = None) -> RestReference:
    """Summarize a rest reference window.

    Parameters
    ----------
    rest:
        Mapping with optional channels ``emg`` / ``gyro`` / ``flex`` (see
        ``inputs.py`` for shapes), optional ``start_ms``/``end_ms``,
        optional ``source_ids``, optional saturation metadata.
        ``t_ms`` are session milliseconds. EMG is µV; gyro rad/s; FLEX ADC.
    config:
        ``None`` (read ``configs/A04/calibration.json``), a partial override
        mapping, or a full config dict.

    Returns
    -------
    RestReference
        Never raises for data quality: ``status`` is ``valid`` / ``pending`` /
        ``invalid`` with ``reasons``. Malformed shapes raise
        ``CalibrationInputError``.

    Notes
    -----
    * duration < ``rest_min_duration_ms`` → pending (keep collecting) ;
    * gap / saturation / motion / flatline → invalid (must re-collect);
    * this is **deployment standard rest**, NOT the historical first-5 s
      statistic (kept separately in ``experiments/A04`` only for reproduction).
    """

    cfg_all = resolve_config(config)
    cfg = cfg_all["calibration"]
    if not isinstance(rest, Mapping):
        raise CalibrationInputError("MALFORMED_REST", "rest must be a mapping")

    source_ids = tuple(str(s) for s in rest.get("source_ids", ()))
    reasons: list[str] = []
    checks: dict[str, Any] = {}
    estimates: dict[str, Any] = {}
    counts: dict[str, int] = {}

    channels: dict[str, Any] = {}
    if rest.get("emg") is not None:
        channels["emg"] = parse_emg_series(rest["emg"])
    if rest.get("gyro") is not None:
        channels["gyro"] = parse_gyro_series(rest["gyro"])
    if rest.get("flex") is not None:
        channels["flex"] = parse_flex_series(rest["flex"])

    if not channels:
        checks["missing"] = {"ok": False, "channels": []}
        return RestReference(
            status="invalid",
            reasons=("rest_empty",),
            checks=checks,
            estimates=estimates,
            sample_counts=counts,
            duration_ms=0.0,
            source_ids=source_ids,
            config_version=str(cfg_all["config_version"]),
            algorithm_version=str(cfg_all["algorithm_version"]),
        )

    # --- duration ---------------------------------------------------------
    declared_start = rest.get("start_ms")
    declared_end = rest.get("end_ms")
    if (declared_start is None) != (declared_end is None):
        raise CalibrationInputError("INVALID_INTERVAL", "rest must give both start_ms and end_ms or neither")
    if declared_start is not None:
        if not (isinstance(declared_start, (int, float)) and isinstance(declared_end, (int, float))):
            raise CalibrationInputError("INVALID_INTERVAL", "rest start_ms/end_ms must be numbers")
        start_ms = float(declared_start)
        end_ms = float(declared_end)
        if end_ms <= start_ms:
            raise CalibrationInputError("INVALID_INTERVAL", "rest end_ms must be > start_ms")
        duration_ms = end_ms - start_ms
        declared_span: float | None = duration_ms
    else:
        start_ms = None
        end_ms = None
        declared_span = None

    per_channel_gap: dict[str, Any] = {}
    all_t_first: list[float] = []
    all_t_end: list[float] = []
    gap_found = False
    too_few = False
    flatline = False
    saturated = False

    # --- per-channel structural checks ------------------------------------
    for name, parsed in channels.items():
        if name == "gyro":
            t = parsed[0]
            value_arrays = list(parsed[1:])
            flat_values = [v for arr in value_arrays for v in arr]
        else:
            t, flat_values = parsed
        counts[name] = len(t)
        if len(t) < int(cfg["rest_min_samples_per_channel"]):
            too_few = True
            per_channel_gap[name] = {"ok": False, "reason": "too_few_samples", "n": len(t)}
            continue

        # monotonic times are required for gap/coverage reasoning
        dt = [t[i + 1] - t[i] for i in range(len(t) - 1)]
        if any(d <= 0 for d in dt):
            raise CalibrationInputError("NON_MONOTONIC_TIME", f"rest.{name} t_ms must be strictly increasing")
        med_dt = median(dt) or 0.0
        max_gap = max(dt) if dt else 0.0
        gap_ok = max_gap <= float(cfg["gap_factor"]) * med_dt + 1e-9
        coverage_ms = (t[-1] - t[0]) + med_dt
        if declared_span is not None:
            coverage_fraction = min(1.0, coverage_ms / declared_span) if declared_span > 0 else 0.0
            if coverage_fraction + 1e-9 < 1.0 - float(cfg["max_gap_fraction"]):
                gap_ok = False
            if t[0] < start_ms - med_dt - 1e-9 or t[-1] + med_dt > end_ms + med_dt + 1e-9:
                # samples outside the declared window are a shape error, not a quality flag
                raise CalibrationInputError(
                    "SAMPLES_OUTSIDE_WINDOW",
                    f"rest.{name} has samples outside declared [start_ms,end_ms)",
                )
        per_channel_gap[name] = {
            "ok": gap_ok,
            "median_dt_ms": med_dt,
            "max_gap_ms": max_gap,
            "coverage_ms": coverage_ms,
            "coverage_fraction": (coverage_ms / declared_span) if declared_span else None,
            "n": len(t),
        }
        if not gap_ok:
            gap_found = True
        all_t_first.append(float(t[0]))
        all_t_end.append(float(t[-1] + med_dt))

        if len(set(flat_values)) <= int(cfg["flatline_unique_max"]):
            flatline = True
        if _check_saturation(rest.get(name), flat_values, rest):
            saturated = True

    checks["gap"] = {"ok": (not gap_found) and (not too_few), "channels": per_channel_gap}
    checks["saturation"] = {"ok": not saturated}
    checks["flatline"] = {"ok": not flatline}

    if declared_span is None:
        duration_ms = max(all_t_end) - min(all_t_first) if all_t_end else 0.0
    if gap_found:
        reasons.append("rest_gap")
    if saturated:
        reasons.append("rest_saturated")
    if flatline:
        reasons.append("rest_flatline")
    if too_few:
        reasons.append("rest_too_few_samples")

    # --- estimates (computed even when invalid, for diagnosis) ------------
    if "emg" in channels:
        _t, emg_values = channels["emg"]
        if emg_values:
            m = mean(emg_values)
            assert m is not None
            rms = math.sqrt(math.fsum(v * v for v in emg_values) / len(emg_values))
            estimates["emg"] = {
                "mean_uV": m,
                "sigma_uV": stdev(emg_values),
                "rms_uV": rms,
                "n": len(emg_values),
            }
    if "gyro" in channels:
        t, xs, ys, zs = channels["gyro"]
        if len(t):
            estimates["gyro"] = {
                "bias_rad_s": [mean(xs), mean(ys), mean(zs)],
                "sigma_rad_s": [stdev(xs), stdev(ys), stdev(zs)],
                "n": len(t),
            }
    if "flex" in channels:
        t, values = channels["flex"]
        if values:
            med = median(values)
            assert med is not None
            estimates["flex"] = {
                "rest_median_adc": med,
                "sigma_adc": robust_sigma(values, med),
                "std_adc": stdev(values),
                "n": len(values),
            }

    # --- motion contamination --------------------------------------------
    motion_checks: dict[str, Any] = {"ok": True}
    if "gyro" in channels:
        t, xs, ys, zs = channels["gyro"]
        if len(t) >= 2:
            norms = [math.sqrt(x * x + y * y + z * z) for x, y, z in zip(xs, ys, zs)]
            p95 = percentile(norms, 95.0) or 0.0
            limit = float(cfg["rest_gyro_motion_norm_rad_s"])
            motion_checks["gyro_p95_norm_rad_s"] = p95
            motion_checks["gyro_limit_rad_s"] = limit
            if p95 > limit:
                motion_checks["ok"] = False
                motion_checks["gyro_motion"] = True
    if "emg" in channels:
        t, values = channels["emg"]
        if len(t) >= 4:
            bin_ms = float(cfg["rest_emg_activity_bin_ms"])
            bin_start = float(t[0])
            bins: dict[int, list[float]] = {}
            for ti, vi in zip(t, values):
                key = int((ti - bin_start) // bin_ms)
                bins.setdefault(key, []).append(vi)
            rms_bins = [math.sqrt(math.fsum(v * v for v in arr) / len(arr)) for arr in bins.values() if arr]
            if len(rms_bins) >= 2:
                med_rms = median(rms_bins) or 0.0
                ratio = (max(rms_bins) / med_rms) if med_rms > 0 else (0.0 if max(rms_bins) == 0 else float("inf"))
                motion_checks["emg_activity_ratio"] = ratio
                motion_checks["emg_activity_ratio_max"] = float(cfg["rest_emg_activity_ratio_max"])
                if math.isfinite(ratio) and ratio > float(cfg["rest_emg_activity_ratio_max"]):
                    motion_checks["ok"] = False
                    motion_checks["emg_activity"] = True
                elif not math.isfinite(ratio):
                    motion_checks["ok"] = False
                    motion_checks["emg_activity"] = True
    checks["motion"] = motion_checks
    if not motion_checks["ok"]:
        reasons.append("rest_motion_contamination")

    # --- FLEX rest drift (first quarter vs last quarter) -----------------
    if "flex" in channels:
        _t, values = channels["flex"]
        if len(values) >= 8:
            q = len(values) // 4
            q1 = median(list(values[:q]))
            q4 = median(list(values[-q:]))
            sigma = robust_sigma(values)
            shift = abs((q4 or 0.0) - (q1 or 0.0))
            limit = float(cfg["rest_flex_drift_sigma_k"]) * sigma
            checks["flex_drift"] = {
                "ok": shift <= limit + 1e-9,
                "first_quarter_median_adc": q1,
                "last_quarter_median_adc": q4,
                "shift_adc": shift,
                "limit_adc": limit,
            }
            if shift > limit + 1e-9:
                reasons.append("rest_motion_contamination")

    # --- short rest → pending (only if nothing invalid) -------------------
    if duration_ms < float(cfg["rest_min_duration_ms"]) - 1e-9:
        reasons.append("rest_too_short")
    checks["duration"] = {
        "ok": duration_ms >= float(cfg["rest_min_duration_ms"]) - 1e-9,
        "duration_ms": duration_ms,
        "min_duration_ms": float(cfg["rest_min_duration_ms"]),
    }

    deduped_reasons = tuple(dict.fromkeys(reasons))
    invalid = any(r in _INVALID_REASONS for r in deduped_reasons)
    pending = any(r in _PENDING_REASONS for r in deduped_reasons)
    status = "invalid" if invalid else ("pending" if pending else "valid")

    return RestReference(
        status=status,
        reasons=deduped_reasons,
        checks=checks,
        estimates=estimates,
        sample_counts=counts,
        duration_ms=duration_ms,
        source_ids=source_ids,
        config_version=str(cfg_all["config_version"]),
        algorithm_version=str(cfg_all["algorithm_version"]),
    )
