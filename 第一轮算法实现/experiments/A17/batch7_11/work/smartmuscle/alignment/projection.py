"""Algorithm 08: project already-computed native-time features onto progress.

Public entry::

    project_features(mapping, features) -> ProjectionResult

This module never builds, re-windows, stretches or filters raw EMG samples.
It only reads a ``ProgressMapping`` and native-time feature values (for
example the A07 ``PhaseFeatureResult`` envelope ``time_ms/value_uv`` and its
window-level spectral scalars) and attaches ``progress_pct``.  Raw sample
keys are rejected explicitly.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .errors import AlignmentInputError
from .types import (
    PROGRESS_INTERPRETATION,
    EnvelopeProjection,
    ProgressMapping,
    ProjectionResult,
    RepProjection,
    SpectralScalarProjection,
    stable_digest,
)

RAW_EMG_KEYS = {
    "samples_uv",
    "raw_uv",
    "filtered_uv",
    "raw_samples",
    "emg_samples",
}
_BANNED_RECURSIVE = True


def _assert_no_raw_emg(value: Any, path: str = "$") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if str(key) in RAW_EMG_KEYS:
                raise AlignmentInputError(
                    "raw_emg_not_accepted",
                    f"project_features accepts pre-computed features only; raw EMG key "
                    f"{key!r} at {path} is rejected",
                )
            _assert_no_raw_emg(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            if isinstance(item, (Mapping, list, tuple)):
                _assert_no_raw_emg(item, f"{path}[{index}]")


def _as_item(value: Any) -> Mapping[str, Any]:
    if hasattr(value, "to_dict") and not isinstance(value, Mapping):
        candidate = value.to_dict()
        if isinstance(candidate, Mapping):
            return candidate
    if isinstance(value, Mapping):
        return value
    raise AlignmentInputError("invalid_features", "each feature item must be a mapping")


def _feature_items(features: Any) -> list[Mapping[str, Any]]:
    if hasattr(features, "to_dict") and not isinstance(features, Mapping):
        features = features.to_dict()
    items: Any
    if isinstance(features, Mapping) and "items" in features:
        items = features["items"]
    elif isinstance(features, Mapping) and "features" in features and isinstance(
        features.get("features"), (list, tuple)
    ):
        items = features["features"]
    else:
        items = features
    if isinstance(items, Mapping):
        return [_as_item(items)]
    if isinstance(items, Sequence) and not isinstance(items, (str, bytes)):
        return [_as_item(item) for item in items]
    raise AlignmentInputError(
        "invalid_features",
        "features must be a feature mapping, its sequence, or {'items': [...]}",
    )


def _finite_seq(value: Any, *, name: str) -> list[float]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise AlignmentInputError("invalid_features", f"{name} must be a sequence")
    out: list[float] = []
    for index, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise AlignmentInputError(
                "invalid_features", f"{name}[{index}] must be a finite number"
            )
        number = float(item)
        if not math.isfinite(number):
            raise AlignmentInputError("invalid_features", f"{name}[{index}] must be finite")
        out.append(number)
    return out


def _optional_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _project_envelope(
    envelope: Any,
    rep_map: Any,
    *,
    part_index: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (projected points, dropped points) for one envelope block."""

    if hasattr(envelope, "to_dict") and not isinstance(envelope, Mapping):
        envelope = envelope.to_dict()
    if not isinstance(envelope, Mapping):
        raise AlignmentInputError("invalid_envelope", "envelope must be a mapping")
    status = envelope.get("status")
    if status is not None and str(status) not in ("available", "pending"):
        return [], [
            {
                "part_index": part_index,
                "reason": envelope.get("reason") or "envelope_unavailable",
            }
        ]
    time_ms = envelope.get("time_ms")
    values = envelope.get("value_uv", envelope.get("values_uv"))
    if time_ms is None or values is None:
        raise AlignmentInputError("invalid_envelope", "envelope needs time_ms and value_uv")
    times = _finite_seq(time_ms, name="envelope.time_ms")
    raw_values = list(values) if isinstance(values, Sequence) and not isinstance(values, (str, bytes)) else None
    if raw_values is None or len(raw_values) != len(times):
        raise AlignmentInputError(
            "invalid_envelope", "envelope value_uv and time_ms must have the same length"
        )
    if not all(times[i] < times[i + 1] for i in range(len(times) - 1)):
        raise AlignmentInputError(
            "non_monotonic_feature_time", "envelope.time_ms must be strictly increasing"
        )
    valid_mask = envelope.get("valid")
    if isinstance(valid_mask, Sequence) and not isinstance(valid_mask, (str, bytes)):
        if len(valid_mask) != len(times):
            raise AlignmentInputError("invalid_envelope", "envelope.valid length mismatch")
        valid_flags = [bool(x) for x in valid_mask]
    else:
        valid_flags = [True] * len(times)

    projected: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for index, (t_ms, raw_value, is_valid) in enumerate(zip(times, raw_values, valid_flags)):
        query = rep_map.query_time(t_ms)
        value = _optional_float(raw_value)
        if query["status"] != "available":
            dropped.append(
                {
                    "part_index": part_index,
                    "index": index,
                    "time_ms": t_ms,
                    "value_uv": value,
                    "reason": query["reason"],
                }
            )
            continue
        projected.append(
            {
                "time_ms": t_ms,
                "progress_pct": float(query["progress_pct"]),
                "value_uv": value,
                "valid": bool(is_valid) and value is not None,
            }
        )
    return projected, dropped


def _spectral_sources(item: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Collect native-time spectral scalars *with their analysis window*."""

    out: list[dict[str, Any]] = []
    generic = item.get("spectral_scalars")
    if isinstance(generic, Sequence) and not isinstance(generic, (str, bytes)):
        for entry in generic:
            mapping = entry if isinstance(entry, Mapping) else None
            if mapping is None:
                raise AlignmentInputError("invalid_features", "spectral_scalars entries must be mappings")
            name = mapping.get("name")
            if name is None:
                raise AlignmentInputError("invalid_features", "spectral scalar needs a name")
            ws = mapping.get("window_start_ms", mapping.get("start_ms"))
            we = mapping.get("window_end_ms", mapping.get("end_ms"))
            if ws is not None and we is None and mapping.get("window_width_ms") is not None:
                we = float(ws) + float(mapping["window_width_ms"])
            out.append(
                {
                    "name": str(name),
                    "value": _optional_float(mapping.get("value")),
                    "unit": mapping.get("unit"),
                    "window_start_ms": _optional_float(ws),
                    "window_end_ms": _optional_float(we),
                    "phase_type": mapping.get("phase_type", item.get("phase_type")),
                    "status_hint": mapping.get("status", "available"),
                    "reason_hint": mapping.get("reason"),
                }
            )

    spectrum = item.get("spectrum")
    if spectrum is not None:
        if hasattr(spectrum, "to_dict") and not isinstance(spectrum, Mapping):
            spectrum = spectrum.to_dict()
        if isinstance(spectrum, Mapping):
            ws = item.get("start_ms", spectrum.get("start_ms"))
            we = item.get("end_ms", spectrum.get("end_ms"))
            spec_status = spectrum.get("status")
            if spec_status is None or str(spec_status) == "available":
                if "mdf_hz" in spectrum:
                    out.append(
                        {
                            "name": "mdf_hz",
                            "value": _optional_float(spectrum.get("mdf_hz")),
                            "unit": "Hz",
                            "window_start_ms": _optional_float(ws),
                            "window_end_ms": _optional_float(we),
                            "phase_type": item.get("phase_type"),
                            "status_hint": "available",
                            "reason_hint": None,
                        }
                    )
                if "mnf_hz" in spectrum:
                    out.append(
                        {
                            "name": "mnf_hz",
                            "value": _optional_float(spectrum.get("mnf_hz")),
                            "unit": "Hz",
                            "window_start_ms": _optional_float(ws),
                            "window_end_ms": _optional_float(we),
                            "phase_type": item.get("phase_type"),
                            "status_hint": "available",
                            "reason_hint": None,
                        }
                    )
                ratios = spectrum.get("band_ratios")
                if isinstance(ratios, Mapping):
                    for band, value in ratios.items():
                        out.append(
                            {
                                "name": f"band_{band}_ratio",
                                "value": _optional_float(value),
                                "unit": "1",
                                "window_start_ms": _optional_float(ws),
                                "window_end_ms": _optional_float(we),
                                "phase_type": item.get("phase_type"),
                                "status_hint": "available",
                                "reason_hint": None,
                            }
                        )
            else:
                out.append(
                    {
                        "name": "mdf_hz",
                        "value": None,
                        "unit": "Hz",
                        "window_start_ms": _optional_float(ws),
                        "window_end_ms": _optional_float(we),
                        "phase_type": item.get("phase_type"),
                        "status_hint": "unavailable",
                        "reason_hint": spectrum.get("reason") or "spectrum_unavailable",
                    }
                )
    return out


def _project_scalar(source: Mapping[str, Any], rep_map: Any) -> SpectralScalarProjection:
    ws = source.get("window_start_ms")
    we = source.get("window_end_ms")
    value = source.get("value")
    unit = source.get("unit")
    name = source["name"]
    phase_type = source.get("phase_type")
    if ws is None or we is None:
        return SpectralScalarProjection(
            name=name,
            value=value,
            unit=unit,
            status="unavailable",
            reason="spectral_window_missing",
            source_window_start_ms=ws,
            source_window_end_ms=we,
            progress_start_pct=None,
            progress_end_pct=None,
            progress_mid_pct=None,
            progress_width_pct=None,
            phase_type=phase_type,
        )
    if we <= ws:
        return SpectralScalarProjection(
            name=name,
            value=value,
            unit=unit,
            status="unavailable",
            reason="spectral_window_invalid",
            source_window_start_ms=ws,
            source_window_end_ms=we,
            progress_start_pct=None,
            progress_end_pct=None,
            progress_mid_pct=None,
            progress_width_pct=None,
            phase_type=phase_type,
        )
    qs = rep_map.query_time(ws)
    qe = rep_map.query_time(we)
    qm = rep_map.query_time(0.5 * (ws + we))
    if qs["status"] != "available" or qe["status"] != "available" or qm["status"] != "available":
        reason = "window_outside_mapping_domain"
        return SpectralScalarProjection(
            name=name,
            value=value,
            unit=unit,
            status="unavailable",
            reason=reason,
            source_window_start_ms=ws,
            source_window_end_ms=we,
            progress_start_pct=qs.get("progress_pct"),
            progress_end_pct=qe.get("progress_pct"),
            progress_mid_pct=qm.get("progress_pct"),
            progress_width_pct=None,
            phase_type=phase_type,
        )
    p_start = float(qs["progress_pct"])
    p_end = float(qe["progress_pct"])
    if source.get("status_hint") not in (None, "available"):
        return SpectralScalarProjection(
            name=name,
            value=value,
            unit=unit,
            status="unavailable",
            reason=source.get("reason_hint") or "source_scalar_unavailable",
            source_window_start_ms=ws,
            source_window_end_ms=we,
            progress_start_pct=p_start,
            progress_end_pct=p_end,
            progress_mid_pct=float(qm["progress_pct"]),
            progress_width_pct=float(p_end - p_start),
            phase_type=phase_type,
        )
    if value is None:
        return SpectralScalarProjection(
            name=name,
            value=None,
            unit=unit,
            status="unavailable",
            reason=source.get("reason_hint") or "value_unavailable",
            source_window_start_ms=ws,
            source_window_end_ms=we,
            progress_start_pct=p_start,
            progress_end_pct=p_end,
            progress_mid_pct=float(qm["progress_pct"]),
            progress_width_pct=float(p_end - p_start),
            phase_type=phase_type,
        )
    return SpectralScalarProjection(
        name=name,
        value=value,
        unit=unit,
        status="available",
        reason=None,
        source_window_start_ms=ws,
        source_window_end_ms=we,
        progress_start_pct=p_start,
        progress_end_pct=p_end,
        progress_mid_pct=float(qm["progress_pct"]),
        progress_width_pct=float(p_end - p_start),
        phase_type=phase_type,
    )


def project_features(mapping: ProgressMapping, features: Any) -> ProjectionResult:
    """Attach template progress to already-computed native-time features.

    ``features`` is one feature mapping or a sequence of them.  A feature
    mapping may be an A07 ``PhaseFeatureResult`` (or its ``to_dict()``) with
    ``rep_id``, ``start_ms``/``end_ms``, ``envelope.{time_ms,value_uv}`` and
    ``spectrum`` (``mdf_hz`` / ``band_ratios`` ...), and/or generic
    ``spectral_scalars`` entries
    ``{"name","value","unit","window_start_ms","window_end_ms"}``.

    The projection is the identity on values: only ``progress_pct`` is added.
    Points/windows outside the rep mapping domain are reported as dropped
    (no extrapolation by default).  Passing raw EMG sample arrays raises
    ``AlignmentInputError(code='raw_emg_not_accepted')``.
    """

    if not isinstance(mapping, ProgressMapping):
        raise AlignmentInputError("invalid_mapping", "mapping must be a ProgressMapping")
    items = _feature_items(features)
    _assert_no_raw_emg(items)

    diagnostics: dict[str, Any] = {
        "items_seen": len(items),
        "mapping_status": mapping.status,
        "mapping_digest": mapping.mapping_digest,
        "raw_emg_accepted": False,
        "interpretation": PROGRESS_INTERPRETATION,
    }
    if mapping.status != "available":
        return ProjectionResult(
            status="unavailable",
            reason=f"mapping_unavailable:{mapping.reason}",
            projections=(),
            diagnostics=diagnostics,
            mapping_digest=mapping.mapping_digest,
        )
    if not items:
        return ProjectionResult(
            status="unavailable",
            reason="no_features",
            projections=(),
            diagnostics=diagnostics,
            mapping_digest=mapping.mapping_digest,
        )

    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for item in items:
        rep_id = item.get("rep_id")
        if rep_id is None or str(rep_id) == "":
            raise AlignmentInputError(
                "missing_feature_rep_id", "each feature item needs rep_id to select a mapping"
            )
        grouped.setdefault(str(rep_id), []).append(item)

    projections: list[RepProjection] = []
    for rep_id, rep_items in grouped.items():
        rep_map = mapping.reps.get(rep_id)
        if rep_map is None:
            projections.append(
                RepProjection(
                    rep_id=rep_id,
                    status="unavailable",
                    reason="rep_not_in_mapping",
                    envelope=None,
                    spectral_scalars=(),
                    diagnostics={"available_rep_ids": list(mapping.reps)},
                )
            )
            continue

        points: list[dict[str, Any]] = []
        dropped: list[dict[str, Any]] = []
        scalars: list[SpectralScalarProjection] = []
        welch_window_progress: list[dict[str, Any]] = []
        env_status = "absent"
        env_reasons: list[str] = []
        for part_index, item in enumerate(rep_items):
            envelope = item.get("envelope")
            if envelope is not None:
                env_status = "present"
                part_points, part_dropped = _project_envelope(
                    envelope, rep_map, part_index=part_index
                )
                for point in part_points:
                    point["part_index"] = part_index
                points.extend(part_points)
                dropped.extend(part_dropped)
                if not part_points and part_dropped and part_dropped[0].get("reason"):
                    env_reasons.append(str(part_dropped[0]["reason"]))
                env_map = envelope if isinstance(envelope, Mapping) else envelope.to_dict()
                if str(env_map.get("status")) == "unavailable":
                    env_reasons.append(str(env_map.get("reason") or "envelope_unavailable"))
                spectrum = item.get("spectrum")
                if isinstance(spectrum, Mapping) and spectrum.get("window_start_ms") is not None:
                    width_ms = None
                    ws_samples = spectrum.get("window_samples")
                    fs = spectrum.get("sampling_rate_hz")
                    if ws_samples is not None and fs:
                        width_ms = 1000.0 * float(ws_samples) / float(fs)
                    for w_index, w_start in enumerate(spectrum.get("window_start_ms") or []):
                        start = _optional_float(w_start)
                        if start is None:
                            continue
                        end = start + width_ms if width_ms is not None else None
                        qs = rep_map.query_time(start)
                        qe = rep_map.query_time(end) if end is not None else {"status": "unavailable", "progress_pct": None}
                        welch_window_progress.append(
                            {
                                "part_index": part_index,
                                "window_index": w_index,
                                "window_start_ms": start,
                                "window_end_ms": end,
                                "progress_start_pct": qs.get("progress_pct"),
                                "progress_end_pct": qe.get("progress_pct"),
                                "status": "available"
                                if qs["status"] == "available" and qe.get("status") == "available"
                                else "unavailable",
                            }
                        )
            for source in _spectral_sources(item):
                scalars.append(_project_scalar(source, rep_map))

        points.sort(key=lambda p: (p["progress_pct"], p["time_ms"]))
        progress_values = [p["progress_pct"] for p in points]
        if any(progress_values[i] >= progress_values[i + 1] for i in range(len(progress_values) - 1)):
            # φ is strictly increasing, so this would indicate collapsed duplicate points.
            deduped: list[dict[str, Any]] = []
            for p in points:
                if deduped and p["progress_pct"] == deduped[-1]["progress_pct"]:
                    dropped.append(
                        {
                            "part_index": p.get("part_index"),
                            "time_ms": p["time_ms"],
                            "value_uv": p["value_uv"],
                            "reason": "duplicate_progress_collapsed",
                        }
                    )
                    continue
                deduped.append(p)
            points = deduped

        if env_status == "present":
            if points:
                best = None
                for p in points:
                    if p["value_uv"] is None or not p["valid"]:
                        continue
                    if best is None or p["value_uv"] > best["value_uv"]:
                        best = p
                envelope_projection = EnvelopeProjection(
                    status="available",
                    reason=None,
                    time_ms=tuple(p["time_ms"] for p in points),
                    progress_pct=tuple(p["progress_pct"] for p in points),
                    value_uv=tuple(p["value_uv"] for p in points),
                    valid=tuple(p["valid"] for p in points),
                    n_input=len(points) + sum(
                        1 for d in dropped if "index" in d
                    ),
                    n_projected=len(points),
                    n_dropped=sum(1 for d in dropped if "index" in d),
                    dropped=tuple(d for d in dropped if "index" in d),
                    peak_progress_pct=best["progress_pct"] if best else None,
                    peak_time_ms=best["time_ms"] if best else None,
                    peak_value_uv=best["value_uv"] if best else None,
                    interpretation=PROGRESS_INTERPRETATION,
                )
            else:
                envelope_projection = EnvelopeProjection(
                    status="unavailable",
                    reason=env_reasons[0] if env_reasons else "no_envelope_point_inside_mapping_domain",
                    n_input=sum(1 for d in dropped if "index" in d),
                    n_dropped=sum(1 for d in dropped if "index" in d),
                    dropped=tuple(d for d in dropped if "index" in d),
                    interpretation=PROGRESS_INTERPRETATION,
                )
        else:
            envelope_projection = None

        scalar_available = any(s.status == "available" for s in scalars)
        if envelope_projection is not None and envelope_projection.status == "available":
            rep_status = "available"
            rep_reason = None
        elif scalar_available:
            rep_status = "available"
            rep_reason = None
        else:
            rep_status = "unavailable"
            rep_reason = (
                envelope_projection.reason
                if envelope_projection is not None and envelope_projection.reason
                else ("no_supported_feature_stream" if not scalars else "no_projectable_feature")
            )
        if rep_status == "available" and (
            (envelope_projection is not None and envelope_projection.status != "available")
            or any(s.status != "available" for s in scalars)
        ):
            rep_status = "partial"

        projections.append(
            RepProjection(
                rep_id=rep_id,
                status=rep_status,
                reason=rep_reason,
                envelope=envelope_projection,
                spectral_scalars=tuple(scalars),
                diagnostics={
                    "n_spectral_scalars": len(scalars),
                    "n_spectral_scalars_available": sum(1 for s in scalars if s.status == "available"),
                    "n_envelope_points_dropped": sum(1 for d in dropped if "index" in d),
                    "welch_window_progress": welch_window_progress,
                    "interpretation": PROGRESS_INTERPRETATION,
                },
            )
        )

    available_reps = [p for p in projections if p.status != "unavailable"]
    if not available_reps:
        status = "unavailable"
        reason = "no_feature_item_could_be_projected"
    elif all(p.status == "available" for p in projections):
        status = "available"
        reason = None
    else:
        status = "partial"
        reason = "some_features_unavailable_or_partial"

    diagnostics["reps_seen"] = list(grouped)
    diagnostics["reps_projected"] = [p.rep_id for p in available_reps]
    diagnostics["projection_digest"] = stable_digest(
        {
            "mapping_digest": mapping.mapping_digest,
            "reps": [p.rep_id for p in projections],
            "envelope_points": sum(
                p.envelope.n_projected for p in projections if p.envelope is not None
            ),
            "spectral_scalars": sum(len(p.spectral_scalars) for p in projections),
        }
    )

    return ProjectionResult(
        status=status,
        reason=reason,
        projections=tuple(projections),
        diagnostics=diagnostics,
        mapping_digest=mapping.mapping_digest,
    )


__all__ = ["RAW_EMG_KEYS", "project_features"]
