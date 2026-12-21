"""算法 05：FLEX 形变回落、释放与停顿判定。

状态分开（都是离散、可复核的）：

====================  ==============  ==========  ===========  ==========
decision              status          split_allowed  handoff     含义
====================  ==============  ==========  ===========  ==========
bottom_release        available       True        A09         低位回落 + 已再加载
top_hold              available       False       A11         高位平台 + 低回落
pending_release       pending         False       —           低位回落但尚未再加载
indeterminate         pending         False       —           形态不明，不授权拆分
unavailable           unavailable     False       —           未标定/低信噪比/缺口
====================  ==============  ==========  ===========  ==========

方向统一：``ΔF(t) = s_flex · (F(t) − F_rest_median)``（ADC 原码）。只有通过
03 标定且极性已知的 FLEX 才输出方向特征。相对回落深度
``D_rel = (ΔF_peak − ΔF_valley) / (ΔF_peak − ΔF_base)``，``ΔF_base = 0``
（静息基线对齐后的零）。分母 ``ΔF_peak − ΔF_base`` 小于
``max(k·σ_FLEX, min_delta)`` 即 ``flex_low_snr``，**不做除法**。

``analyze_flex(samples, calibration, interval)`` 的 ``samples`` 是一段单周期
分析窗（包含候选低速区间 ``interval`` 之前的加载、区间本身、以及区间之后的
再加载片段）；``interval`` 是待判的低速区间（半开）。峰取整个分析窗的最大
ΔF，谷取 ``interval`` 内的最小 ΔF，再加载只用 ``interval`` 之后的样本。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .config import resolve_config
from .errors import FlexInputError
from .inputs import median, parse_flex_series, parse_interval
from .types import Calibration, FlexEvidence

FEATURE_KEYS = (
    "delta_base_adc",
    "delta_peak_adc",
    "delta_valley_adc",
    "relative_drop",
    "noise_epsilon_adc",
    "noise_sigma_adc",
    "valley_dwell_ms",
    "plateau_dwell_ms",
    "reload_rise_adc",
    "reload_slope_adc_per_s",
    "zero_residual_adc",
    "peak_t_ms",
    "valley_t_ms",
    "n_window_samples",
    "n_interval_samples",
    "n_post_samples",
)


def _feature_template() -> dict[str, Any]:
    return {key: None for key in FEATURE_KEYS}


def _coerce_calibration(calibration: Any) -> Calibration:
    if isinstance(calibration, Calibration):
        return calibration
    if isinstance(calibration, Mapping):
        try:
            return Calibration.from_dict(calibration)
        except Exception as exc:
            raise FlexInputError("MALFORMED_CALIBRATION", "calibration mapping is not a valid calibration record") from exc
    raise FlexInputError("MALFORMED_CALIBRATION", "calibration must be a Calibration or calibration record mapping")


def _sample_source_ids(samples: Any, calibration: Calibration) -> tuple[str, ...]:
    if isinstance(samples, Mapping):
        raw = samples.get("source_ids")
        if isinstance(raw, (list, tuple)) and raw:
            return tuple(str(s) for s in raw)
    return tuple(str(s) for s in calibration.record.get("source_ids", ()))


def _unavailable(
    *,
    reason: str,
    calibration: Calibration | None,
    start_ms: float,
    end_ms: float,
    window_start_ms: float | None,
    window_end_ms: float | None,
    source_ids: tuple[str, ...],
    config: Mapping[str, Any],
    directional_features_available: bool = False,
    features: Mapping[str, Any] | None = None,
    notes: Sequence[str] = (),
    quality: float = 0.0,
) -> FlexEvidence:
    return FlexEvidence(
        decision="unavailable",
        status="unavailable",
        reason=reason,
        split_allowed=False,
        handoff=None,
        start_ms=start_ms,
        end_ms=end_ms,
        window_start_ms=window_start_ms,
        window_end_ms=window_end_ms,
        features=dict(features) if features is not None else _feature_template(),
        quality=quality,
        source_ids=source_ids,
        calibration_id=calibration.calibration_id if calibration is not None else None,
        calibration_version=calibration.calibration_version if calibration is not None else None,
        binding_segment_id=calibration.binding_segment_id if calibration is not None else None,
        session_id=calibration.session_id if calibration is not None else None,
        directional_features_available=directional_features_available,
        algorithm_version=str(config["algorithm_version"]),
        config_version=str(config["config_version"]),
        reasons=(reason,),
        notes=tuple(notes),
    )


def _dwell_ms(t: Sequence[float], deltas: Sequence[float], indices: Sequence[int], threshold: float, *, high: bool) -> float:
    """Longest contiguous run (in the index subset) satisfying a threshold."""

    best = 0.0
    run_start: int | None = None
    prev_idx: int | None = None
    for idx in indices:
        ok = deltas[idx] >= threshold if high else deltas[idx] <= threshold
        contiguous = prev_idx is not None and idx == prev_idx + 1
        if ok:
            if run_start is None or not contiguous:
                run_start = idx
            span = float(t[idx] - t[run_start])
            if span > best:
                best = span
        else:
            run_start = None
        prev_idx = idx
    return best


def _linear_slope(t: Sequence[float], y: Sequence[float]) -> float | None:
    """Least-squares slope dy/dt in units per second; None if degenerate."""

    n = len(t)
    if n < 2:
        return None
    ts = [float(x) / 1000.0 for x in t]
    mt = math.fsum(ts) / n
    my = math.fsum(y) / n
    sxx = math.fsum((x - mt) ** 2 for x in ts)
    if sxx <= 1e-15:
        return None
    sxy = math.fsum((x - mt) * (yy - my) for x, yy in zip(ts, y))
    return sxy / sxx


def _quality(peak_delta: float, epsilon: float, n_interval: int, duration_ms: float, fs_hz: float) -> float:
    if peak_delta <= 0:
        return 0.0
    amp = min(1.0, peak_delta / max(2.0 * epsilon, 1e-12))
    expected = max(1.0, duration_ms / 1000.0 * fs_hz)
    cov = min(1.0, n_interval / expected)
    return round(max(0.0, min(1.0, 0.5 * amp + 0.5 * cov)), 4)


def analyze_flex(
    samples: Any,
    calibration: Any,
    interval: Any,
    *,
    config: Mapping[str, Any] | None = None,
) -> FlexEvidence:
    """Judge one candidate low-speed interval from FLEX shape (algorithm 05).

    Parameters
    ----------
    samples:
        One-cycle analysis window with FLEX ADC samples. Accepts
        ``{"t_ms": [...], "adc": [...]}``, a sequence of
        ``{"t_ms":..., "adc":...}`` / ``(t, adc)`` pairs, or an outer
        ``{"flex": {...}}`` wrapper. ``t_ms`` = session milliseconds.
        Must cover the loading rise, ``interval`` and (for a confirmed
        release) at least part of the reload after ``interval``.
    calibration:
        ``Calibration`` from ``calibrate`` (or its JSON record). Must be
        ``status='valid'`` and ``channels.flex.calibrated=True``.
    interval:
        Candidate low-speed interval ``(start_ms, end_ms)`` or
        ``{"start_ms":..., "end_ms":...}``, half-open.
    config:
        Optional override mapping / full config.

    Returns
    -------
    FlexEvidence
        ``decision`` ∈ {bottom_release, top_hold, pending_release,
        indeterminate, unavailable}; ``split_allowed`` True only for
        ``bottom_release``; ``handoff`` is ``A09`` or ``A11`` or None.
        Never raises for data-quality issues; malformed shapes raise
        ``FlexInputError``.
    """

    cfg_all = resolve_config(config)
    cfg = cfg_all["flex"]
    start_ms, end_ms = parse_interval(interval)
    cal = _coerce_calibration(calibration)
    source_ids = _sample_source_ids(samples, cal)

    if samples is None:
        return _unavailable(
            reason="flex_no_samples",
            calibration=cal,
            start_ms=start_ms,
            end_ms=end_ms,
            window_start_ms=None,
            window_end_ms=None,
            source_ids=source_ids,
            config=cfg_all,
        )

    try:
        t, v = parse_flex_series(samples)
    except FlexInputError:
        raise
    except Exception as exc:
        raise FlexInputError("MALFORMED_FLEX_SAMPLES", "samples is not a supported FLEX series shape") from exc
    if not t:
        return _unavailable(
            reason="flex_no_samples",
            calibration=cal,
            start_ms=start_ms,
            end_ms=end_ms,
            window_start_ms=None,
            window_end_ms=None,
            source_ids=source_ids,
            config=cfg_all,
        )
    if any(t[i + 1] <= t[i] for i in range(len(t) - 1)):
        raise FlexInputError("NON_MONOTONIC_TIME", "samples t_ms must be strictly increasing")

    window_start_ms, window_end_ms = float(t[0]), float(t[-1])

    # --- calibration gates ------------------------------------------------
    if cal.status != "valid":
        reason = "calibration_not_valid"
        return _unavailable(
            reason=reason,
            calibration=cal,
            start_ms=start_ms,
            end_ms=end_ms,
            window_start_ms=window_start_ms,
            window_end_ms=window_end_ms,
            source_ids=source_ids,
            config=cfg_all,
            notes=[f"calibration.status={cal.status}; reasons={list(cal.reasons)}"],
        )
    if not cal.flex_valid or cal.flex_polarity not in (-1, 1):
        flex = cal.channels.get("flex", {})
        reason = flex.get("reason") or "flex_uncalibrated"
        return _unavailable(
            reason=str(reason),
            calibration=cal,
            start_ms=start_ms,
            end_ms=end_ms,
            window_start_ms=window_start_ms,
            window_end_ms=window_end_ms,
            source_ids=source_ids,
            config=cfg_all,
            notes=["FLEX polarity unknown; no direction-corrected features emitted"],
        )

    # --- window structure -------------------------------------------------
    if isinstance(samples, Mapping):
        gaps = samples.get("gaps")
        if (isinstance(gaps, (list, tuple)) and len(gaps) > 0) or samples.get("gap") is True:
            return _unavailable(
                reason="flex_gap",
                calibration=cal,
                start_ms=start_ms,
                end_ms=end_ms,
                window_start_ms=window_start_ms,
                window_end_ms=window_end_ms,
                source_ids=source_ids,
                config=cfg_all,
            )
    if len(t) < int(cfg["min_samples"]):
        return _unavailable(
            reason="window_too_short",
            calibration=cal,
            start_ms=start_ms,
            end_ms=end_ms,
            window_start_ms=window_start_ms,
            window_end_ms=window_end_ms,
            source_ids=source_ids,
            config=cfg_all,
        )
    dt = [t[i + 1] - t[i] for i in range(len(t) - 1)]
    med_dt = median(dt) or 0.0
    if med_dt > 0 and max(dt) > float(cfg["gap_factor"]) * med_dt + 1e-9:
        return _unavailable(
            reason="flex_gap",
            calibration=cal,
            start_ms=start_ms,
            end_ms=end_ms,
            window_start_ms=window_start_ms,
            window_end_ms=window_end_ms,
            source_ids=source_ids,
            config=cfg_all,
        )

    interval_idx = [i for i, ti in enumerate(t) if start_ms <= ti < end_ms]
    if len(interval_idx) < int(cfg["min_interval_samples"]):
        return _unavailable(
            reason="interval_too_short",
            calibration=cal,
            start_ms=start_ms,
            end_ms=end_ms,
            window_start_ms=window_start_ms,
            window_end_ms=window_end_ms,
            source_ids=source_ids,
            config=cfg_all,
        )

    polarity = int(cal.flex_polarity)
    rest_median = float(cal.flex_rest_median_adc if cal.flex_rest_median_adc is not None else 0.0)
    sigma = float(cal.flex_sigma_adc if cal.flex_sigma_adc is not None else 0.0)
    deltas = [polarity * (float(x) - rest_median) for x in v]
    epsilon = max(float(cfg["low_snr_sigma_k"]) * sigma, float(cfg["low_snr_min_delta_adc"]))

    peak_value = max(deltas)
    peak_i = deltas.index(peak_value)
    peak_t = float(t[peak_i])
    base_value = 0.0
    features = _feature_template()
    features.update(
        {
            "delta_base_adc": base_value,
            "delta_peak_adc": peak_value,
            "noise_epsilon_adc": epsilon,
            "noise_sigma_adc": sigma,
            "peak_t_ms": peak_t,
            "n_window_samples": len(t),
            "n_interval_samples": len(interval_idx),
        }
    )

    # --- low-SNR / denominator guard (no division) ------------------------
    denominator = peak_value - base_value
    if denominator <= 0.0 or denominator < epsilon:
        return _unavailable(
            reason="flex_low_snr",
            calibration=cal,
            start_ms=start_ms,
            end_ms=end_ms,
            window_start_ms=window_start_ms,
            window_end_ms=window_end_ms,
            source_ids=source_ids,
            config=cfg_all,
            directional_features_available=True,
            features=features,
        )

    valley_value = min(deltas[i] for i in interval_idx)
    valley_i = next(i for i in interval_idx if deltas[i] == valley_value)
    valley_t = float(t[valley_i])
    relative_drop = (peak_value - valley_value) / denominator

    valley_threshold = valley_value + float(cfg["low_band_frac"]) * (peak_value - valley_value)
    valley_dwell = _dwell_ms(t, deltas, interval_idx, valley_threshold, high=False)
    plateau_threshold = float(cfg["plateau_ratio"]) * peak_value
    plateau_dwell = _dwell_ms(t, deltas, interval_idx, plateau_threshold, high=True)

    post_idx = [
        i
        for i, ti in enumerate(t)
        if end_ms <= ti < end_ms + float(cfg["reload_window_ms"])
    ]
    post_rise: float | None = None
    post_slope: float | None = None
    if post_idx:
        post_deltas = [deltas[i] for i in post_idx]
        post_rise = max(post_deltas) - valley_value
        if len(post_idx) >= 2:
            post_slope = _linear_slope([t[i] for i in post_idx], post_deltas)

    reload_confirmed = bool(
        len(post_idx) >= int(cfg["reload_min_post_samples"])
        and post_rise is not None
        and post_rise >= float(cfg["reload_min_rise_ratio"]) * peak_value
        and post_slope is not None
        and post_slope >= float(cfg["reload_min_slope_ratio_per_s"]) * peak_value
    )

    features.update(
        {
            "delta_valley_adc": valley_value,
            "relative_drop": relative_drop,
            "valley_dwell_ms": valley_dwell,
            "plateau_dwell_ms": plateau_dwell,
            "reload_rise_adc": post_rise,
            "reload_slope_adc_per_s": post_slope,
            "zero_residual_adc": deltas[-1],
            "valley_t_ms": valley_t,
            "n_post_samples": len(post_idx),
        }
    )
    quality = _quality(peak_value, epsilon, len(interval_idx), end_ms - start_ms, float(cfg["nominal_fs_hz"]))

    release_depth = float(cfg["release_depth_min"])
    top_depth = float(cfg["top_hold_depth_max"])
    if relative_drop >= release_depth:
        if reload_confirmed:
            decision, status, reason, split, handoff = (
                "bottom_release",
                "available",
                "bottom_release_confirmed",
                True,
                "A09",
            )
        elif valley_dwell < float(cfg["valley_dwell_min_ms"]):
            decision, status, reason, split, handoff = (
                "indeterminate",
                "pending",
                "valley_dwell_too_short",
                False,
                None,
            )
        else:
            decision, status, reason, split, handoff = (
                "pending_release",
                "pending",
                "reload_not_observed",
                False,
                None,
            )
    elif relative_drop <= top_depth and plateau_dwell >= float(cfg["top_hold_min_dwell_ms"]):
        decision, status, reason, split, handoff = (
            "top_hold",
            "available",
            "high_plateau_low_drop",
            False,
            "A11",
        )
    else:
        decision, status, reason, split, handoff = (
            "indeterminate",
            "pending",
            "shape_indeterminate",
            False,
            None,
        )

    return FlexEvidence(
        decision=decision,
        status=status,
        reason=reason,
        split_allowed=split,
        handoff=handoff,
        start_ms=start_ms,
        end_ms=end_ms,
        window_start_ms=window_start_ms,
        window_end_ms=window_end_ms,
        features=features,
        quality=quality,
        source_ids=source_ids,
        calibration_id=cal.calibration_id,
        calibration_version=cal.calibration_version,
        binding_segment_id=cal.binding_segment_id,
        session_id=cal.session_id,
        directional_features_available=True,
        algorithm_version=str(cfg_all["algorithm_version"]),
        config_version=str(cfg_all["config_version"]),
        reasons=(reason,) if reason else (),
        notes=(),
    )


class FlexTracker:
    """T1 滚动状态：维护既往峰、平台、谷底、驻留与时间（每候选窗重置）。

    State owner = caller (A08/A09 streaming host or ``CalibrationState``).
    Call ``reset(reason)`` on new cycle / gap / rewear / stream loss. A gap
    never carries the old valley forward.
    """

    def __init__(self, calibration: Calibration, *, config: Mapping[str, Any] | None = None) -> None:
        self.calibration = calibration
        self.config = resolve_config(config)
        self.reset_count = 0
        self.reset_reason: str | None = None
        self._reset_fields()

    def _reset_fields(self) -> None:
        self.buffer_t: list[float] = []
        self.buffer_v: list[float] = []
        self.peak_delta_adc: float | None = None
        self.peak_t_ms: float | None = None
        self.valley_delta_adc: float | None = None
        self.valley_t_ms: float | None = None
        self.max_since_valley: float | None = None
        self.max_since_valley_t_ms: float | None = None
        self.n_since_valley = 0
        self.reload_confirmed = False
        self.last_t_ms: float | None = None
        self.last_delta_adc: float | None = None
        self.n_samples = 0

    def reset(self, reason: str = "reset") -> None:
        self._reset_fields()
        self.reset_count += 1
        self.reset_reason = reason

    def push(self, samples: Any) -> dict[str, Any]:
        """Push a chunk of FLEX samples (time must be strictly increasing)."""

        t, v = parse_flex_series(samples)
        if not t:
            return self.snapshot()
        if self.last_t_ms is not None and t[0] <= self.last_t_ms:
            raise FlexInputError(
                "NON_MONOTONIC_TIME", f"samples start t_ms={t[0]} <= state last_t_ms={self.last_t_ms}"
            )
        if any(t[i + 1] <= t[i] for i in range(len(t) - 1)):
            raise FlexInputError("NON_MONOTONIC_TIME", "samples t_ms must be strictly increasing")
        cal = self.calibration
        if not (cal.status == "valid" and cal.flex_valid and cal.flex_polarity in (-1, 1)):
            # Still record time/samples for state bookkeeping but no direction features.
            self.buffer_t.extend(float(x) for x in t)
            self.buffer_v.extend(float(x) for x in v)
            self.n_samples += len(t)
            self.last_t_ms = float(t[-1])
            return self.snapshot()
        polarity = int(cal.flex_polarity)
        rest_median = float(cal.flex_rest_median_adc if cal.flex_rest_median_adc is not None else 0.0)
        cfg = self.config["flex"]
        for ti, vi in zip(t, v):
            ti = float(ti)
            d = polarity * (float(vi) - rest_median)
            self.buffer_t.append(ti)
            self.buffer_v.append(float(vi))
            self.n_samples += 1
            if self.peak_delta_adc is None or d > self.peak_delta_adc:
                self.peak_delta_adc = d
                self.peak_t_ms = ti
                self.valley_delta_adc = d
                self.valley_t_ms = ti
                self.max_since_valley = d
                self.max_since_valley_t_ms = ti
                self.n_since_valley = 0
                self.reload_confirmed = False
            else:
                if self.valley_delta_adc is None or d < self.valley_delta_adc:
                    self.valley_delta_adc = d
                    self.valley_t_ms = ti
                    self.max_since_valley = d
                    self.max_since_valley_t_ms = ti
                    self.n_since_valley = 0
                    self.reload_confirmed = False
                else:
                    self.n_since_valley += 1
                    if self.max_since_valley is None or d > self.max_since_valley:
                        self.max_since_valley = d
                        self.max_since_valley_t_ms = ti
                # reload confirmation uses rise + slope relative to the peak
                if (
                    self.valley_delta_adc is not None
                    and self.peak_delta_adc is not None
                    and self.peak_delta_adc > 0
                    and self.max_since_valley is not None
                    and self.valley_t_ms is not None
                    and self.max_since_valley_t_ms is not None
                    and self.n_since_valley >= int(cfg["reload_min_post_samples"])
                ):
                    rise = self.max_since_valley - self.valley_delta_adc
                    dt_s = (self.max_since_valley_t_ms - self.valley_t_ms) / 1000.0
                    slope = (rise / dt_s) if dt_s > 0 else None
                    if (
                        rise >= float(cfg["reload_min_rise_ratio"]) * self.peak_delta_adc
                        and slope is not None
                        and slope >= float(cfg["reload_min_slope_ratio_per_s"]) * self.peak_delta_adc
                    ):
                        self.reload_confirmed = True
            self.last_t_ms = ti
            self.last_delta_adc = d

        # bound the buffer (does not affect peak/valley/dwell fields already held)
        if len(self.buffer_t) > 20000:
            self.buffer_t = self.buffer_t[-20000:]
            self.buffer_v = self.buffer_v[-20000:]
        return self.snapshot()

    def _features(self) -> dict[str, Any]:
        features = _feature_template()
        if self.peak_delta_adc is None:
            return features
        cal = self.calibration
        sigma = float(cal.flex_sigma_adc if cal.flex_sigma_adc is not None else 0.0)
        cfg = self.config["flex"]
        epsilon = max(float(cfg["low_snr_sigma_k"]) * sigma, float(cfg["low_snr_min_delta_adc"]))
        polarity = int(cal.flex_polarity) if cal.flex_polarity in (-1, 1) else 0
        rest_median = float(cal.flex_rest_median_adc if cal.flex_rest_median_adc is not None else 0.0)
        deltas = [polarity * (v - rest_median) for v in self.buffer_v]
        features.update(
            {
                "delta_base_adc": 0.0,
                "delta_peak_adc": self.peak_delta_adc,
                "delta_valley_adc": self.valley_delta_adc,
                "noise_epsilon_adc": epsilon,
                "noise_sigma_adc": sigma,
                "peak_t_ms": self.peak_t_ms,
                "valley_t_ms": self.valley_t_ms,
                "n_window_samples": self.n_samples,
            }
        )
        if self.peak_delta_adc > 0 and self.valley_delta_adc is not None:
            features["relative_drop"] = (self.peak_delta_adc - self.valley_delta_adc) / self.peak_delta_adc
        if self.valley_delta_adc is not None:
            low_thr = self.valley_delta_adc + float(cfg["low_band_frac"]) * (
                self.peak_delta_adc - self.valley_delta_adc
            )
            # dwell is only counted **after** the peak sample: samples on the
            # rising ramp are not a "high plateau".
            from bisect import bisect_left

            start_idx = (
                bisect_left(self.buffer_t, float(self.peak_t_ms))
                if self.peak_t_ms is not None
                else 0
            )
            idx = list(range(min(start_idx, len(self.buffer_t)), len(self.buffer_t)))
            features["valley_dwell_ms"] = _dwell_ms(self.buffer_t, deltas, idx, low_thr, high=False)
            high_thr = float(cfg["plateau_ratio"]) * self.peak_delta_adc
            features["plateau_dwell_ms"] = _dwell_ms(self.buffer_t, deltas, idx, high_thr, high=True)
        if self.max_since_valley is not None and self.valley_delta_adc is not None:
            features["reload_rise_adc"] = self.max_since_valley - self.valley_delta_adc
            if self.valley_t_ms is not None and self.max_since_valley_t_ms is not None:
                dt_s = (self.max_since_valley_t_ms - self.valley_t_ms) / 1000.0
                if dt_s > 0:
                    features["reload_slope_adc_per_s"] = (
                        self.max_since_valley - self.valley_delta_adc
                    ) / dt_s
            features["n_post_samples"] = self.n_since_valley
        features["zero_residual_adc"] = self.last_delta_adc
        return features

    def snapshot(self) -> dict[str, Any]:
        """Rolling T1 evidence snapshot (pending until reload is observed)."""

        cfg = self.config["flex"]
        cal = self.calibration
        base = {
            "calibration": {"id": cal.calibration_id, "version": cal.calibration_version},
            "binding_segment_id": cal.binding_segment_id,
            "session_id": cal.session_id,
            "window": {"start_ms": self.buffer_t[0] if self.buffer_t else None, "end_ms": self.last_t_ms},
            "at_ms": self.last_t_ms,
            "n_samples": self.n_samples,
            "features": self._features(),
            "quality": 0.0,
            "reset_count": self.reset_count,
            "reset_reason": self.reset_reason,
        }
        if not (cal.status == "valid" and cal.flex_valid and cal.flex_polarity in (-1, 1)):
            flex = cal.channels.get("flex", {})
            reason = flex.get("reason") or ("calibration_not_valid" if cal.status != "valid" else "flex_uncalibrated")
            return {
                **base,
                "decision": "unavailable",
                "status": "unavailable",
                "reason": str(reason),
                "split_allowed": False,
                "handoff": None,
                "directional_features_available": False,
            }
        if self.peak_delta_adc is None:
            return {
                **base,
                "decision": "unavailable",
                "status": "pending",
                "reason": "awaiting_samples",
                "split_allowed": False,
                "handoff": None,
                "directional_features_available": True,
            }
        epsilon = base["features"]["noise_epsilon_adc"]
        if self.peak_delta_adc <= 0 or self.peak_delta_adc < epsilon:
            return {
                **base,
                "decision": "unavailable",
                "status": "unavailable",
                "reason": "flex_low_snr",
                "split_allowed": False,
                "handoff": None,
                "directional_features_available": True,
            }
        features = base["features"]
        relative_drop = features["relative_drop"]
        if self.reload_confirmed and relative_drop is not None and relative_drop >= float(cfg["release_depth_min"]):
            decision, status, reason, split, handoff = (
                "bottom_release",
                "available",
                "bottom_release_confirmed",
                True,
                "A09",
            )
        elif relative_drop is not None and relative_drop >= float(cfg["release_depth_min"]):
            decision, status, reason, split, handoff = (
                "pending_release",
                "pending",
                "reload_not_observed",
                False,
                None,
            )
        elif (
            relative_drop is not None
            and relative_drop <= float(cfg["top_hold_depth_max"])
            and (features["plateau_dwell_ms"] or 0.0) >= float(cfg["top_hold_min_dwell_ms"])
        ):
            decision, status, reason, split, handoff = (
                "top_hold",
                "available",
                "high_plateau_low_drop",
                False,
                "A11",
            )
        else:
            decision, status, reason, split, handoff = (
                "indeterminate",
                "pending",
                "shape_indeterminate",
                False,
                None,
            )
        return {
            **base,
            "decision": decision,
            "status": status,
            "reason": reason,
            "split_allowed": split,
            "handoff": handoff,
            "directional_features_available": True,
            "quality": _quality(
                self.peak_delta_adc,
                float(epsilon),
                len(self.buffer_t),
                (self.last_t_ms or 0.0) - (self.buffer_t[0] if self.buffer_t else 0.0),
                float(cfg["nominal_fs_hz"]),
            ),
        }
