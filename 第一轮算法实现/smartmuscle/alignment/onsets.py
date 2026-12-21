"""Algorithm 07: onset estimates and onset time differences (native time).

Public entry::

    estimate_onsets(native, quality, delays) -> OnsetResult

The three channels are detected independently on their native session-time
axis.  A known channel delay (an explicit numeric value) is subtracted from
the observed onset; an unknown delay is *not* treated as zero: the corrected
time and the cross-modal difference then stay ``None`` with reasons.  The
uncertainty interval combines the sampling interval, the caller's synchrony
uncertainty and the detector's localisation error; if the interval includes
zero the order is reported as ``uncertain``.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from .config import (
    AlignmentConfig,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    MODULE_VERSION,
    load_config,
    parameters_frozen,
    unfrozen_parameters,
)
from .detect import detect_emg_onset, detect_flex_onset, detect_imu_onset
from .errors import AlignmentInputError
from .types import (
    DIFFERENCE_INTERPRETATION,
    ChannelOnset,
    Detection,
    OnsetResult,
    TimeDifference,
)

CHANNELS = ("emg", "imu", "flex")
_CLEAN = {"clean", "ok", "pass", "passed", "valid", "good", "available"}
_CONTAMINATED = {"contaminated", "artifact", "artifact_suspected", "bad", "invalid", "rejected"}
_PENDING = {"pending", "unknown", "unavailable", "not_assessed", "missing", "none"}


def _quality_token(value: Any) -> tuple[str, dict[str, Any]]:
    """Normalise one channel quality verdict to clean / contaminated / pending."""

    if value is None:
        return "pending", {"token": None}
    if isinstance(value, str):
        token = value.strip().lower()
        if token in _CLEAN:
            return "clean", {"token": token}
        if token in _CONTAMINATED:
            return "contaminated", {"token": token}
        return "pending", {"token": token}
    brief: dict[str, Any] = {}
    mapping = value
    if hasattr(value, "to_dict") and not isinstance(value, Mapping):
        mapping = value.to_dict()
    if isinstance(mapping, Mapping):
        for key in ("status", "reason", "gate", "probability", "threshold", "quality"):
            if key in mapping and (
                mapping[key] is None or isinstance(mapping[key], (str, int, float, bool))
            ):
                brief[key] = mapping[key]
        if "is_contaminated" in mapping:
            flag = mapping["is_contaminated"]
            brief["is_contaminated"] = flag
            if flag is True:
                return "contaminated", brief
            if flag is False:
                return "clean", brief
            return "pending", brief
        token_value = mapping.get("gate", mapping.get("status"))
        if isinstance(token_value, str):
            token = token_value.strip().lower()
            if token in _CLEAN:
                return "clean", brief
            if token in _CONTAMINATED:
                return "contaminated", brief
            return "pending", brief
        if brief.get("quality") is not None:
            return "pending", brief
    return "pending", brief


def parse_quality(quality: Any) -> dict[str, dict[str, Any]]:
    """Resolve a caller quality verdict into per-channel states.

    Accepted shapes:

    * ``None`` -> all channels pending (never silently clean);
    * a bare string (``"clean"`` ...) or a mapping with ``is_contaminated`` /
      ``gate`` / ``status`` -> an EMG-only A05-style assessment;
    * ``{"emg": ..., "imu": ..., "flex": ...}`` -> per-channel verdicts.
      Each value may be a token string or a mapping with ``status``/``gate``/
      ``is_contaminated`` (e.g. an A05 ``RepAssessment.to_dict()`` for EMG).
    """

    out: dict[str, dict[str, Any]] = {
        channel: {"state": "pending", "detail": {"token": None}} for channel in CHANNELS
    }
    if quality is None:
        return out
    mapping = quality
    if hasattr(quality, "to_dict") and not isinstance(quality, Mapping):
        mapping = quality.to_dict()
    if isinstance(mapping, str):
        state, detail = _quality_token(mapping)
        out["emg"] = {"state": state, "detail": detail}
        return out
    if isinstance(mapping, Mapping):
        has_channels = any(channel in mapping for channel in CHANNELS)
        if has_channels:
            for channel in CHANNELS:
                if channel in mapping:
                    state, detail = _quality_token(mapping[channel])
                    out[channel] = {"state": state, "detail": detail}
            return out
        state, detail = _quality_token(mapping)
        out["emg"] = {"state": state, "detail": detail}
        return out
    state, detail = _quality_token(quality)
    out["emg"] = {"state": state, "detail": detail}
    return out


def _as_finite_number(value: Any, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AlignmentInputError("invalid_delays", f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise AlignmentInputError("invalid_delays", f"{name} must be finite")
    return number


def parse_delays(delays: Any) -> tuple[dict[str, dict[str, Any]], dict[str, float | None]]:
    """Resolve known channel delays and uncertainty inputs.

    ``delays`` is a mapping keyed by channel.  A channel entry may be a plain
    number (a known delay in ms; its synchrony uncertainty is then unknown) or
    a mapping with ``delay_ms`` (required for a known delay),
    ``sync_uncertainty_ms``, optional ``localisation_error_ms`` override,
    optional total ``uncertainty_ms`` override and ``known`` (defaults to
    ``delay_ms is not None``).  A missing entry or ``delay_ms=None`` means
    *unknown* delay and is never silently replaced by 0.

    ``combined_uncertainty_ms`` may be a number (applies to both pairs) or a
    mapping keyed by pair name (``imu_minus_emg`` / ``flex_minus_emg``); it is
    a caller-supplied validated total bound that overrides the RSS composition.
    """

    info: dict[str, dict[str, Any]] = {
        channel: {
            "delay_ms": None,
            "delay_known": False,
            "sync_uncertainty_ms": None,
            "uncertainty_ms": None,
            "localisation_error_ms": None,
        }
        for channel in CHANNELS
    }
    combined: dict[str, float | None] = {
        "imu_minus_emg": None,
        "flex_minus_emg": None,
    }
    if delays is None:
        return info, combined
    if not isinstance(delays, Mapping):
        raise AlignmentInputError("invalid_delays", "delays must be a mapping keyed by channel")

    for channel in CHANNELS:
        if channel not in delays:
            continue
        entry = delays[channel]
        if entry is None:
            continue
        if isinstance(entry, (int, float)) and not isinstance(entry, bool):
            info[channel]["delay_ms"] = _as_finite_number(entry, name=f"delays[{channel}]")
            info[channel]["delay_known"] = True
            continue
        if not isinstance(entry, Mapping):
            raise AlignmentInputError(
                "invalid_delays",
                f"delays[{channel!r}] must be a number or a mapping",
            )
        known = entry.get("known")
        delay = entry.get("delay_ms")
        if known is False or delay is None:
            info[channel]["delay_known"] = False
            info[channel]["delay_ms"] = None
        else:
            if known is not None and not isinstance(known, bool):
                raise AlignmentInputError("invalid_delays", "delays.known must be a bool")
            info[channel]["delay_ms"] = _as_finite_number(delay, name=f"delays[{channel}].delay_ms")
            info[channel]["delay_known"] = True
        for key, out_key in (
            ("sync_uncertainty_ms", "sync_uncertainty_ms"),
            ("uncertainty_ms", "uncertainty_ms"),
            ("localisation_error_ms", "localisation_error_ms"),
            ("onset_error_ms", "localisation_error_ms"),
        ):
            if entry.get(key) is not None:
                value = _as_finite_number(entry[key], name=f"delays[{channel}].{key}")
                if value < 0.0:
                    raise AlignmentInputError(
                        "invalid_delays", f"delays[{channel}].{key} must be >= 0"
                    )
                info[channel][out_key] = value

    raw_combined = delays.get("combined_uncertainty_ms")
    if raw_combined is not None:
        if isinstance(raw_combined, Mapping):
            for pair in combined:
                if raw_combined.get(pair) is not None:
                    value = _as_finite_number(raw_combined[pair], name=f"combined_uncertainty_ms[{pair}]")
                    if value < 0.0:
                        raise AlignmentInputError("invalid_delays", "combined uncertainty must be >= 0")
                    combined[pair] = value
        else:
            value = _as_finite_number(raw_combined, name="combined_uncertainty_ms")
            if value < 0.0:
                raise AlignmentInputError("invalid_delays", "combined uncertainty must be >= 0")
            for pair in combined:
                combined[pair] = value
    return info, combined


def _finalise_channel(detection: Detection, delay: Mapping[str, Any]) -> ChannelOnset:
    """Apply the known-delay correction and compose the channel uncertainty."""

    delay_ms = delay.get("delay_ms")
    delay_known = bool(delay.get("delay_known")) and delay_ms is not None
    sync = delay.get("sync_uncertainty_ms")
    localisation = delay.get("localisation_error_ms")
    if localisation is None:
        localisation = detection.localisation_error_ms
    uncertainty = None
    corrected = None
    if detection.status == "available" and detection.observed_ms is not None:
        if delay_known:
            corrected = float(detection.observed_ms) - float(delay_ms)
        if delay.get("uncertainty_ms") is not None:
            uncertainty = float(delay["uncertainty_ms"])
        elif (
            sync is not None
            and localisation is not None
            and detection.sampling_interval_ms is not None
        ):
            uncertainty = math.sqrt(
                float(sync) ** 2
                + float(detection.sampling_interval_ms) ** 2
                + float(localisation) ** 2
            )
    return ChannelOnset(
        channel=detection.channel,
        status=detection.status,
        reason=detection.reason,
        observed_ms=detection.observed_ms,
        delay_ms=float(delay_ms) if delay_ms is not None else None,
        delay_known=delay_known,
        corrected_ms=corrected,
        sampling_rate_hz=detection.sampling_rate_hz,
        sampling_interval_ms=detection.sampling_interval_ms,
        sync_uncertainty_ms=float(sync) if sync is not None else None,
        localisation_error_ms=float(localisation) if localisation is not None else None,
        uncertainty_ms=uncertainty,
        threshold=detection.threshold,
        threshold_unit=detection.threshold_unit,
        baseline_value=detection.baseline_value,
        baseline_sigma=detection.baseline_sigma,
        rest_sample_count=detection.rest_sample_count,
        rest_window_ms=detection.rest_window_ms,
        warmup_ms=detection.warmup_ms,
        sustain_ms=detection.sustain_ms,
        sustain_samples=detection.sustain_samples,
        n_samples_considered=detection.n_samples_considered,
        crossing_index=detection.crossing_index,
        n_consecutive_above=detection.n_consecutive_above,
        method=detection.method,
        notes=dict(detection.notes),
    )


def _unavailable_channel(
    channel: str, reason: str, *, status: str = "unavailable", **extra: Any
) -> ChannelOnset:
    return ChannelOnset(
        channel=channel,
        status=status,
        reason=reason,
        observed_ms=None,
        delay_ms=extra.get("delay_ms"),
        delay_known=bool(extra.get("delay_known", False)),
        corrected_ms=None,
        sampling_rate_hz=None,
        sampling_interval_ms=None,
        sync_uncertainty_ms=extra.get("sync_uncertainty_ms"),
        localisation_error_ms=None,
        uncertainty_ms=None,
        threshold=None,
        threshold_unit=None,
        baseline_value=None,
        baseline_sigma=None,
        rest_sample_count=0,
        rest_window_ms=None,
        warmup_ms=None,
        sustain_ms=None,
        sustain_samples=None,
        n_samples_considered=0,
        crossing_index=None,
        n_consecutive_above=None,
        method=None,
        notes=dict(extra.get("notes", {})),
    )


def time_difference(
    reference: ChannelOnset,
    other: ChannelOnset,
    *,
    combined_uncertainty_ms: float | None = None,
) -> TimeDifference:
    """``other - reference`` after delay correction, with the zero gate.

    If either observed onset is unavailable or a delay is unknown the numeric
    difference is ``None``.  If the uncertainty cannot be composed the corrected
    point difference is still reported (status ``partial``) but ordering is
    ``undetermined``.  An interval containing zero yields ``order='uncertain'``
    and ``later_channel=None``.
    """

    name = f"{other.channel}_minus_{reference.channel}"
    base = dict(
        name=name,
        reference_channel=reference.channel,
        other_channel=other.channel,
        reference_observed_ms=reference.observed_ms,
        reference_delay_ms=reference.delay_ms,
        reference_corrected_ms=reference.corrected_ms,
        other_observed_ms=other.observed_ms,
        other_delay_ms=other.delay_ms,
        other_corrected_ms=other.corrected_ms,
    )

    missing = [
        ch.channel
        for ch in (reference, other)
        if ch.status != "available" or ch.observed_ms is None
    ]
    if missing:
        return TimeDifference(
            status="unavailable",
            reason=f"{missing[0]}_onset_unavailable",
            difference_ms=None,
            uncertainty_ms=None,
            interval_lower_ms=None,
            interval_upper_ms=None,
            includes_zero=None,
            order="undetermined",
            later_channel=None,
            details={
                "missing_channels": missing,
                "reasons": {ch.channel: ch.reason for ch in (reference, other)},
            },
            **base,
        )

    unknown_delay = [
        ch.channel for ch in (reference, other) if not ch.delay_known or ch.corrected_ms is None
    ]
    if unknown_delay:
        return TimeDifference(
            status="unavailable",
            reason="unknown_channel_delay",
            difference_ms=None,
            uncertainty_ms=None,
            interval_lower_ms=None,
            interval_upper_ms=None,
            includes_zero=None,
            order="undetermined",
            later_channel=None,
            details={"unknown_delay_channels": unknown_delay},
            **base,
        )

    difference = float(other.corrected_ms) - float(reference.corrected_ms)
    uncertainty: float | None
    if combined_uncertainty_ms is not None:
        uncertainty = float(combined_uncertainty_ms)
    elif reference.uncertainty_ms is not None and other.uncertainty_ms is not None:
        uncertainty = math.sqrt(
            float(reference.uncertainty_ms) ** 2 + float(other.uncertainty_ms) ** 2
        )
    else:
        uncertainty = None

    if uncertainty is None:
        return TimeDifference(
            status="partial",
            reason="missing_sync_uncertainty",
            difference_ms=difference,
            uncertainty_ms=None,
            interval_lower_ms=None,
            interval_upper_ms=None,
            includes_zero=None,
            order="undetermined",
            later_channel=None,
            details={
                "missing_uncertainty_channels": [
                    ch.channel
                    for ch in (reference, other)
                    if ch.uncertainty_ms is None
                ]
            },
            **base,
        )

    lower = difference - uncertainty
    upper = difference + uncertainty
    includes_zero = bool(lower <= 0.0 <= upper)
    if includes_zero:
        order = "uncertain"
        later_channel = None
    else:
        order = f"{other.channel}_later" if difference > 0.0 else f"{other.channel}_earlier"
        later_channel = other.channel if difference > 0.0 else reference.channel
    return TimeDifference(
        status="available",
        reason="interval_includes_zero" if includes_zero else None,
        difference_ms=difference,
        uncertainty_ms=uncertainty,
        interval_lower_ms=lower,
        interval_upper_ms=upper,
        includes_zero=includes_zero,
        order=order,
        later_channel=later_channel,
        details={"uncertainty_source": "combined_override" if combined_uncertainty_ms is not None else "rss_components"},
        **base,
    )


def _resolve_config(config: Any) -> AlignmentConfig:
    if config is None:
        return load_config()
    if isinstance(config, AlignmentConfig):
        return config
    if isinstance(config, Mapping):
        from .config import config_from_mapping

        return config_from_mapping(config)
    from pathlib import Path

    return load_config(Path(config))


def _native_channel(native: Mapping[str, Any], channel: str) -> Mapping[str, Any] | None:
    channels = native.get("channels")
    if isinstance(channels, Mapping) and channels.get(channel) is not None:
        return channels[channel]
    value = native.get(channel)
    if value is not None:
        return value
    return None


def estimate_onsets(
    native: Mapping[str, Any],
    quality: Any = None,
    delays: Any = None,
    *,
    config: AlignmentConfig | Mapping[str, Any] | None = None,
) -> OnsetResult:
    """Estimate EMG / IMU / FLEX onsets on native session time and their diffs.

    Parameters
    ----------
    native:
        Mapping with ``rep_start_ms``/``rep_end_ms`` and optional
        ``session_id``/``set_id``/``rep_id``, ``search_start_ms``,
        ``search_end_ms`` and ``channels`` (or top-level ``emg``/``imu``/
        ``flex``).  Channels use session milliseconds and native samples:
        ``emg.samples_uv`` (500 Hz), ``imu.gyro_rad_s`` (N,3, 100 Hz),
        ``flex.values_adc`` + an A04 ``calibration``/``calibrated_adc`` (50 Hz).
        Each channel needs ``start_ms`` + ``sampling_rate_hz`` or ``time_ms``.
    quality:
        Per-channel verdict mapping (``{"emg": "clean", ...}``) or an A05-style
        EMG assessment.  ``None`` is never treated as clean.
    delays:
        Known channel delay mapping, see :func:`parse_delays`.
    config:
        Optional ``AlignmentConfig``/mapping/path (defaults to configs/A12).

    Returns
    -------
    OnsetResult
        Per-channel ``ChannelOnset`` (observed, delay, corrected, components,
        uncertainty, threshold, warmup, sustain) and ``TimeDifference`` for
        ``imu_minus_emg`` and ``flex_minus_emg``.  Pure function: no state,
        no reset.
    """

    if not isinstance(native, Mapping):
        raise AlignmentInputError("invalid_native", "native must be a mapping")
    cfg = _resolve_config(config)

    def required_ms(name: str) -> float:
        value = native.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AlignmentInputError("missing_rep_window", f"native.{name} is required (session ms)")
        number = float(value)
        if not math.isfinite(number):
            raise AlignmentInputError("invalid_rep_window", f"native.{name} must be finite")
        return number

    rep_start = required_ms("rep_start_ms")
    rep_end = required_ms("rep_end_ms")
    if not rep_end > rep_start:
        raise AlignmentInputError("invalid_rep_window", "rep_end_ms must be > rep_start_ms")

    search = native.get("search") if isinstance(native.get("search"), Mapping) else {}
    search_start = native.get("search_start_ms", search.get("start_ms"))
    search_end = native.get("search_end_ms", search.get("end_ms"))
    if search_start is None:
        search_start = rep_start - float(cfg.rest_context_ms)
    if search_end is None:
        search_end = rep_end
    if isinstance(search_start, bool) or not isinstance(search_start, (int, float)):
        raise AlignmentInputError("invalid_search_window", "search_start_ms must be a number")
    if isinstance(search_end, bool) or not isinstance(search_end, (int, float)):
        raise AlignmentInputError("invalid_search_window", "search_end_ms must be a number")
    search_start = float(search_start)
    search_end = float(search_end)

    session_id = native.get("session_id")
    set_id = native.get("set_id")
    rep_id = native.get("rep_id", native.get("id"))

    quality_states = parse_quality(quality)
    delay_info, combined = parse_delays(delays)

    rest_lo = max(search_start, rep_start - float(cfg.rest_context_ms))
    rest_span_ms = rep_start - rest_lo

    diagnostics: dict[str, Any] = {
        "method": "sustained_threshold_v1",
        "search_start_ms": search_start,
        "search_end_ms": search_end,
        "rest_window_ms": [rest_lo, rep_start],
        "rest_context_span_ms": rest_span_ms,
        "min_rest_context_ms": float(cfg.min_rest_context_ms),
        "rest_context_sufficient": bool(rest_span_ms >= float(cfg.min_rest_context_ms)),
        "quality": quality_states,
        "config_version": CONFIG_VERSION,
        "module_version": MODULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "unfrozen_parameters": list(unfrozen_parameters(cfg)),
        "garch_reproduction_claimed": False,
        "garch_experimental_entry": "smartmuscle.alignment.garch.detect_emg_onset_garch",
    }

    prefilled_reason: str | None = None
    if float(cfg.min_rest_context_ms) <= 0.0 or rest_span_ms < float(cfg.min_rest_context_ms):
        prefilled_reason = "insufficient_rest_context"
    if search_start >= rep_start:
        prefilled_reason = "insufficient_rest_context"
    if search_end <= rep_start:
        prefilled_reason = "search_window_ends_before_rep_start"
    if not search_end <= rep_end:
        raise AlignmentInputError(
            "invalid_search_window", "search_end_ms must not exceed rep_end_ms"
        )

    provided: list[str] = []
    channels: dict[str, ChannelOnset] = {}
    detections: dict[str, Detection] = {}

    for channel_name in CHANNELS:
        channel_obj = _native_channel(native, channel_name)
        delay = delay_info[channel_name]
        if channel_obj is None:
            channels[channel_name] = _unavailable_channel(channel_name, "channel_missing")
            continue
        provided.append(channel_name)
        if not isinstance(channel_obj, Mapping):
            raise AlignmentInputError(
                "invalid_channel", f"native[{channel_name!r}] must be a mapping"
            )

        if prefilled_reason is not None:
            channels[channel_name] = _unavailable_channel(channel_name, prefilled_reason)
            continue
        state = quality_states[channel_name]["state"]
        if state == "contaminated":
            channels[channel_name] = _unavailable_channel(
                channel_name, "quality_contaminated"
            )
            continue
        if state != "clean":
            channels[channel_name] = _unavailable_channel(
                channel_name, "quality_not_assessed", status="pending"
            )
            continue

        try:
            if channel_name == "emg":
                detection = detect_emg_onset(
                    channel_obj,
                    rep_start_ms=rep_start,
                    rest_lo_ms=rest_lo,
                    search_start_ms=search_start,
                    search_end_ms=search_end,
                    config=cfg,
                )
            elif channel_name == "imu":
                detection = detect_imu_onset(
                    channel_obj,
                    rep_start_ms=rep_start,
                    rest_lo_ms=rest_lo,
                    search_start_ms=search_start,
                    search_end_ms=search_end,
                    config=cfg,
                )
            else:
                detection = detect_flex_onset(
                    channel_obj,
                    rep_start_ms=rep_start,
                    rest_lo_ms=rest_lo,
                    search_start_ms=search_start,
                    search_end_ms=search_end,
                    config=cfg,
                )
        except AlignmentInputError as exc:
            if exc.code in ("missing_channel_data",):
                channels[channel_name] = _unavailable_channel(
                    channel_name, exc.code, notes={"message": exc.message}
                )
                continue
            raise
        detections[channel_name] = detection
        channels[channel_name] = _finalise_channel(detection, delay)

    differences: dict[str, TimeDifference] = {}
    for other in ("imu", "flex"):
        pair = f"{other}_minus_emg"
        if "emg" in provided or other in provided:
            differences[pair] = time_difference(
                channels["emg"],
                channels[other],
                combined_uncertainty_ms=combined.get(pair),
            )

    available = [c for c in provided if channels[c].status == "available"]
    if not provided:
        status = "unavailable"
        reason = "no_channels_provided"
    elif not available:
        if any(channels[c].status == "pending" for c in provided):
            status = "pending"
            reason = prefilled_reason or "quality_not_assessed"
        else:
            status = "unavailable"
            reason = prefilled_reason or "no_channel_onset_available"
    elif len(available) == len(provided):
        status = "available"
        reason = None
    else:
        status = "partial"
        reason = "some_channels_unavailable"

    diagnostics["provided_channels"] = provided
    diagnostics["available_channels"] = available
    diagnostics["unavailable_channels"] = [
        {"channel": c, "reason": channels[c].reason}
        for c in provided
        if channels[c].status != "available"
    ]

    return OnsetResult(
        status=status,
        reason=reason,
        session_id=str(session_id) if session_id is not None else None,
        set_id=str(set_id) if set_id is not None else None,
        rep_id=str(rep_id) if rep_id is not None else None,
        rep_start_ms=rep_start,
        rep_end_ms=rep_end,
        search_start_ms=search_start,
        search_end_ms=search_end,
        channels=channels,
        differences=differences,
        quality=quality_states,
        diagnostics=diagnostics,
        config_version=CONFIG_VERSION,
        module_version=MODULE_VERSION,
        contract_version=CONTRACT_VERSION,
        parameters_frozen=parameters_frozen(cfg),
        unfrozen_parameters=unfrozen_parameters(cfg),
        interpretation=DIFFERENCE_INTERPRETATION,
    )


__all__ = [
    "CHANNELS",
    "estimate_onsets",
    "parse_delays",
    "parse_quality",
    "time_difference",
]
