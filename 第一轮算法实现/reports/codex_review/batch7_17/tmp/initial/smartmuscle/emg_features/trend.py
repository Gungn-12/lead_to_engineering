"""Same-group, same-phase Theil–Sen spectral trends (algorithm 01).

Only frequency-domain trend slopes are emitted: MDF (Hz per rep order) and
the low-band energy ratio (1 per rep order; default 20–60 Hz share) from the
same ``welch_v04`` phase result.  Velocity loss/tempo mixing is explicitly
out of scope (A14 owns it); callers that need to compare only comparable
conditions pass a ``condition`` string and groups are never merged across
different condition values.  No model, label or plan boundary is read.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

from .config import DEFAULT_CONFIG, FEATURE_VERSION, EmgFeatureConfig
from .types import PhaseFeatureResult, PhaseTrend, SenSlope

_WAVELET_KEYS = tuple(f"wavelet_d{level}_ratio" for level in range(1, 5))
_PROVENANCE_FIELDS = (
    "mdf_profile",
    "feature_scope",
    "feature_version",
    "branch",
    "sampling_rate_hz",
    "window_type",
    "window_samples",
    "overlap_samples",
    "band_hz",
    "algorithm_version",
)


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _metric_value(metrics: Any, key: str) -> tuple[float | None, str | None]:
    if metrics is None:
        return None, None
    item = _get(metrics, key)
    if item is None:
        return None, None
    if isinstance(item, Mapping):
        value = item.get("value")
        reason = item.get("reason")
    else:
        value = getattr(item, "value", item)
        reason = getattr(item, "reason", None)
    try:
        out = None if value is None else float(value)
    except (TypeError, ValueError):
        out = None
    return out, None if reason in (None, "") else str(reason)


def _coerce_point(item: Any, index: int, low_band: str = "20_60") -> dict[str, Any]:
    """Normalise a PhaseFeatureResult or mapping to a small trend point dict."""

    if isinstance(item, PhaseFeatureResult):
        metrics = item.metrics
        mdf, mdf_reason = _metric_value(metrics, "mdf_hz")
        ratio, ratio_reason = _metric_value(metrics, f"band_{low_band}_ratio")
        spectrum = item.spectrum or {}
        out = {
            "rep_id": item.rep_id or f"item-{index}",
            "session_id": item.session_id,
            "set_id": item.set_id,
            "phase_type": item.phase_type,
            "condition": None,
            "rep_order": index,
            "mdf_hz": mdf,
            "low_band_ratio": ratio,
            "mdf_reason": mdf_reason,
            "low_band_reason": ratio_reason,
            "status": item.status,
            "reason": item.reason,
            "quality": float(item.quality),
            "comparable": True,
            "mdf_profile": item.mdf_profile,
            "feature_scope": "phase",
            "feature_version": item.feature_version,
            "branch": item.branch,
            "sampling_rate_hz": float(spectrum.get("sampling_rate_hz", 500.0)),
            "window_type": str(spectrum.get("window_type", "hann_periodic")),
            "window_samples": int(spectrum.get("window_samples", 256)),
            "overlap_samples": int(spectrum.get("overlap_samples", 128)),
            "band_hz": tuple(spectrum.get("band_hz", (20.0, 210.0))),
            "algorithm_version": str(spectrum.get("algorithm_version", "welch_v04")),
            "wavelet_ratios": {},
        }
        for key in _WAVELET_KEYS:
            value, _ = _metric_value(metrics, key)
            if value is not None:
                out["wavelet_ratios"][key] = value
        return out

    if not isinstance(item, Mapping):
        raise TypeError("trend_by_phase accepts PhaseFeatureResult objects or mappings")
    metrics = item.get("metrics")
    if metrics is not None:
        mdf, mdf_reason = _metric_value(metrics, "mdf_hz")
        ratio, ratio_reason = _metric_value(metrics, f"band_{low_band}_ratio")
        # allow our PhaseFeatureResult mapping (to_dict) as well
        status = item.get("status", "available")
        reason = item.get("reason")
        quality = item.get("quality", 1.0)
        branch = item.get("branch", "filtered")
        mdf_profile = item.get("mdf_profile", "welch_v04")
        feature_version = item.get("feature_version", FEATURE_VERSION)
    else:
        raw_mdf = item.get("mdf_hz")
        raw_ratio = item.get(f"band_{low_band}_ratio", item.get("low_band_ratio"))
        mdf, mdf_reason = _coerce_number(raw_mdf)
        ratio, ratio_reason = _coerce_number(raw_ratio)
        status = item.get("status", "available")
        reason = item.get("reason")
        quality = item.get("quality", 1.0)
        branch = item.get("branch", "filtered")
        mdf_profile = item.get("mdf_profile", "welch_v04")
        feature_version = item.get("feature_version", FEATURE_VERSION)
    band = item.get("band_hz", (20.0, 210.0))
    wavelet_ratios: dict[str, float] = {}
    for key in _WAVELET_KEYS:
        direct = item.get(key)
        if direct is None and metrics is not None:
            direct, _ = _metric_value(metrics, key)
        if direct is not None:
            value, _ = _coerce_number(direct)
            if value is not None:
                wavelet_ratios[key] = value
    wavelet_map = item.get("wavelet") if metrics is None else None
    if wavelet_map is not None and isinstance(wavelet_map, Mapping):
        for key in _WAVELET_KEYS:
            if key in wavelet_map:
                value, _ = _coerce_number(wavelet_map[key])
                if value is not None:
                    wavelet_ratios[key] = value
    order = item.get("rep_order")
    try:
        order_value = float(order) if order is not None and math.isfinite(float(order)) else float(index)
    except (TypeError, ValueError):
        order_value = float(index)
    quality_value = 1.0
    try:
        q = float(quality)
        if math.isfinite(q):
            quality_value = min(1.0, max(0.0, q))
    except (TypeError, ValueError):
        pass
    return {
        "rep_id": str(item.get("rep_id", item.get("id", f"item-{index}"))),
        "session_id": item.get("session_id"),
        "set_id": item.get("set_id"),
        "phase_type": str(item.get("phase_type", "unknown")),
        "condition": item.get("condition"),
        "rep_order": order_value,
        "mdf_hz": mdf,
        "low_band_ratio": ratio,
        "mdf_reason": item.get("mdf_reason", mdf_reason),
        "low_band_reason": item.get("low_band_reason", ratio_reason),
        "status": str(status),
        "reason": reason,
        "quality": quality_value,
        "comparable": bool(item.get("comparable", True)),
        "mdf_profile": str(mdf_profile),
        "feature_scope": str(item.get("feature_scope", "phase")),
        "feature_version": str(feature_version),
        "branch": str(branch),
        "sampling_rate_hz": float(item.get("sampling_rate_hz", 500.0)),
        "window_type": str(item.get("window_type", "hann_periodic")),
        "window_samples": int(item.get("window_samples", 256)),
        "overlap_samples": int(item.get("overlap_samples", 128)),
        "band_hz": tuple(float(x) for x in band),
        "algorithm_version": str(item.get("algorithm_version", "welch_v04")),
        "wavelet_ratios": wavelet_ratios,
    }


def _coerce_number(value: Any) -> tuple[float | None, str | None]:
    if value is None:
        return None, None
    if isinstance(value, Mapping):
        return _metric_value({"v": value}, "v")
    if hasattr(value, "value"):
        reason = getattr(value, "reason", None)
        value = getattr(value, "value")
        return (None, reason) if value is None else (float(value), reason)
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None, "value_not_numeric"
    return (out, None) if math.isfinite(out) else (None, "value_not_finite")


def theil_sen(x: Sequence[float], y: Sequence[float]) -> dict[str, Any]:
    """Exact Theil–Sen slope = median pairwise slope, intercept = median residual.

    Returns dict(``slope``, ``intercept``, ``n``, ``n_pairs``).  Pairs with
    non-positive x difference are skipped.  With fewer than two distinct x
    values slope/intercept are ``None``.
    """

    xa = np.asarray(x, dtype=np.float64)
    ya = np.asarray(y, dtype=np.float64)
    if xa.ndim != 1 or ya.ndim != 1 or xa.size != ya.size:
        raise ValueError("x and y must be equal-length 1-D arrays")
    good = np.isfinite(xa) & np.isfinite(ya)
    xa, ya = xa[good], ya[good]
    slopes: list[float] = []
    for i in range(xa.size):
        for j in range(i + 1, xa.size):
            dx = xa[j] - xa[i]
            if dx > 0.0:
                slopes.append(float((ya[j] - ya[i]) / dx))
    if not slopes:
        return {"slope": None, "intercept": None, "n": int(xa.size), "n_pairs": 0}
    slope = float(np.median(np.asarray(slopes, dtype=np.float64)))
    intercept = float(np.median(ya - slope * xa))
    return {"slope": slope, "intercept": intercept, "n": int(xa.size), "n_pairs": len(slopes)}


def _empty_sen(key: str, unit: str, reason: str, n: int = 0) -> SenSlope:
    return SenSlope(key=key, unit=unit, slope=None, intercept=None, n=int(n), n_pairs=0,
                    status="unavailable", reason=reason)


def _slope_or_none(points: list[dict[str, Any]], key: str, unit: str, min_points: int,
                   getter) -> SenSlope:
    xs: list[float] = []
    ys: list[float] = []
    for point in points:
        value = getter(point)
        if value is None or not math.isfinite(float(value)):
            continue
        xs.append(float(point["rep_order"]))
        ys.append(float(value))
    if len(xs) < int(min_points):
        return _empty_sen(key, unit, "insufficient_valid_reps", n=len(xs))
    result = theil_sen(xs, ys)
    if result["slope"] is None:
        return _empty_sen(key, unit, "no_distinct_rep_order", n=result["n"])
    return SenSlope(key=key, unit=unit, slope=float(result["slope"]),
                    intercept=float(result["intercept"]), n=int(result["n"]),
                    n_pairs=int(result["n_pairs"]), status="available", reason=None)


def trend_by_phase(
    reps: Iterable[Any],
    *,
    min_points: int | None = None,
    min_quality: float = 0.0,
    include_wavelet: bool = False,
    low_band: str | None = None,
    config: EmgFeatureConfig | None = None,
) -> tuple[PhaseTrend, ...]:
    """Theil–Sen slopes for same-group/same-phase MDF and low-band ratio.

    Parameters
    ----------
    reps:
        Iterable of :class:`PhaseFeatureResult` or mapping trend points.
        Mapping keys: ``session_id,set_id,rep_id,phase_type,rep_order,
        condition,mdf_hz|metrics,band_20_60_ratio|low_band_ratio,
        status,quality,reason,comparable`` plus provenance fields
        ``mdf_profile,feature_scope,feature_version,branch,sampling_rate_hz,
        window_type,window_samples,overlap_samples,band_hz,algorithm_version``.
        ``PhaseFeatureResult`` values are extracted from its metrics; its
        enumeration index is the default ``rep_order``.
    min_points:
        Minimum number of usable points for a slope (default 3).
    min_quality:
        Points below this quality are excluded (reason ``below_min_quality``).
    include_wavelet:
        Additionally report Theil–Sen slopes for provided db4 detail ratios.
    low_band:
        Band name (``20_60`` default) whose ratio is trended.
    config:
        Versioned config; supplies the default ``min_points`` and low band.

    Returns
    -------
    tuple[PhaseTrend, ...]
        One entry per ``(session_id, set_id, phase_type, condition)`` group.
        Different provenance or mixed conditions are never merged; an
        incompatible group is returned ``unavailable`` with
        ``incompatible_feature_provenance``.
    """

    cfg = config or DEFAULT_CONFIG
    if low_band is None:
        low_band = cfg.trend_low_band
    if min_points is None:
        min_points = cfg.trend_min_points
    if int(min_points) < 2:
        raise ValueError("min_points must be >= 2")
    try:
        mq = float(min_quality)
    except (TypeError, ValueError) as exc:
        raise ValueError("min_quality must be numeric") from exc

    points = [_coerce_point(item, index, low_band=low_band) for index, item in enumerate(reps)]
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for point in points:
        key = (
            point["session_id"],
            point["set_id"],
            point["phase_type"],
            point["condition"],
        )
        groups[key].append(point)

    results: list[PhaseTrend] = []
    for key in sorted(groups, key=lambda k: tuple("" if v is None else str(v) for v in k)):
        group_points = groups[key]
        session_id, set_id, phase_type, condition = key
        n_total = len(group_points)
        excluded: dict[str, int] = defaultdict(int)

        # Comparability/provenance first: never pool unlike definitions.
        provenance = set()
        for p in group_points:
            prov = tuple(
                tuple(p[field]) if isinstance(p[field], (list, tuple)) else p[field]
                for field in _PROVENANCE_FIELDS
            )
            provenance.add(prov)
        if len(provenance) > 1:
            results.append(
                PhaseTrend(
                    session_id=session_id, set_id=set_id, phase_type=phase_type,
                    condition=condition, n_total=n_total, n_used=0, n_excluded=n_total,
                    excluded={"incompatible_feature_provenance": n_total},
                    status="unavailable", reason="incompatible_feature_provenance",
                    mdf=_empty_sen("mdf_hz", "Hz/rep", "incompatible_feature_provenance", 0),
                    low_band_ratio=_empty_sen(f"band_{low_band}_ratio", "1/rep",
                                              "incompatible_feature_provenance", 0),
                    wavelet={}, used_rep_ids=(),
                    x_definition="caller rep_order, else zero-based input position",
                )
            )
            continue

        used: list[dict[str, Any]] = []
        for p in group_points:
            if not p["comparable"]:
                excluded["not_comparable"] += 1
                continue
            if str(p["status"]) != "available":
                excluded[f"status_{p['status']}"] += 1
                continue
            if p["mdf_hz"] is None or p["low_band_ratio"] is None:
                reason_code = p.get("mdf_reason") or p.get("low_band_reason") or "missing_mdf_or_low_band_ratio"
                excluded[f"missing:{reason_code}"] += 1
                continue
            if not (math.isfinite(float(p["mdf_hz"])) and math.isfinite(float(p["low_band_ratio"]))):
                excluded["non_finite_value"] += 1
                continue
            if p["quality"] < mq:
                excluded["below_min_quality"] += 1
                continue
            used.append(p)
        used.sort(key=lambda item: (item["rep_order"], item["rep_id"]))

        mdf_slope = _slope_or_none(used, "mdf_hz", "Hz/rep", int(min_points),
                                   lambda point: point["mdf_hz"])
        ratio_slope = _slope_or_none(used, f"band_{low_band}_ratio", "1/rep", int(min_points),
                                     lambda point: point["low_band_ratio"])
        wavelet_slopes: dict[str, SenSlope] = {}
        if include_wavelet:
            for wkey in _WAVELET_KEYS:
                wavelet_slopes[wkey] = _slope_or_none(
                    used, wkey, "1/rep", int(min_points),
                    lambda point, _k=wkey: point["wavelet_ratios"].get(_k),
                )

        n_used = len(used)
        status = "available" if (mdf_slope.status == "available" and ratio_slope.status == "available") else "unavailable"
        if n_used < int(min_points):
            reason: str | None = "insufficient_valid_reps"
        elif status != "available":
            reason = mdf_slope.reason or ratio_slope.reason or "trend_unavailable"
        else:
            reason = None
        results.append(
            PhaseTrend(
                session_id=session_id, set_id=set_id, phase_type=phase_type,
                condition=condition, n_total=n_total, n_used=n_used,
                n_excluded=n_total - n_used, excluded=dict(excluded), status=status,
                reason=reason, mdf=mdf_slope, low_band_ratio=ratio_slope,
                wavelet=wavelet_slopes,
                used_rep_ids=tuple(str(p["rep_id"]) for p in used),
                x_definition="caller rep_order, else zero-based input position",
            )
        )
    return tuple(results)


__all__ = ["theil_sen", "trend_by_phase"]
