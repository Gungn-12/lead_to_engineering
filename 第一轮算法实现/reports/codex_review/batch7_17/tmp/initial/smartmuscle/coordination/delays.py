"""Algorithm 18 temporal decomposition with explicit uncertainty gating.

Every difference is **left minus right**:

* ``onset = t_onset(L) - t_onset(R)``
* ``top_entry = t_top_entry(L) - t_top_entry(R)``
* ``top_exit = t_top_exit(L) - t_top_exit(R)``
* ``up_duration = top_entry - onset`` (left value minus right value)
* ``down_duration = end - top_exit`` (left value minus right value)
* ``hold_duration = top_exit - top_entry`` (left value minus right value)
* ``ROM = ROM(L) - ROM(R)`` on the same declared unit

A timing order is emitted only when the closed uncertainty interval excludes
zero.  Missing uncertainty leaves the point estimate but no order claim.  The
output is kinematic association only and not a physiological root-cause
inference.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from .errors import CoordinationInputError
from .inputs import as_mapping, finite_number
from .models import (
    BilateralMatch,
    DelayDecomposition,
    GatedDifference,
    PairingResult,
)

_INTERPRETATION_BOUNDARY = (
    "Left-minus-right timing, duration and ROM differences are kinematic "
    "associations only. They do not identify a physiological root cause, "
    "muscle force, fatigue percentage or individual muscle contribution."
)

_DIRECT_KEYS: dict[str, tuple[str, ...]] = {
    "onset": ("onset_diff_ms", "delta_onset_ms", "onset_difference_ms"),
    "top_entry": ("top_entry_diff_ms", "top_diff_ms", "delta_top_ms"),
    "top_exit": ("top_exit_diff_ms", "delta_top_exit_ms"),
    "up_duration": ("up_diff_ms", "up_duration_diff_ms", "delta_up_ms"),
    "down_duration": ("down_diff_ms", "down_duration_diff_ms", "delta_down_ms"),
    "hold_duration": ("hold_diff_ms", "top_hold_diff_ms", "delta_hold_ms"),
    "rom": ("rom_diff", "delta_rom", "rom_difference"),
}

_SIDE_KEYS: dict[str, tuple[str, ...]] = {
    "onset": ("onset_ms", "onset"),
    "top_entry": ("top_entry_ms", "peak_ms", "top_ms"),
    "top_exit": ("top_exit_ms", "top_hold_exit_ms", "down_start_ms"),
    "end": ("end_ms", "end"),
    "rom": ("rom", "rom_deg"),
}


def _unavailable_metric(metric: str, unit: str, reason: str) -> GatedDifference:
    return GatedDifference(
        metric=metric,
        value=None,
        unit=unit,
        uncertainty=None,
        lower=None,
        upper=None,
        includes_zero=None,
        relation="unavailable",
        claim=None,
        status="unavailable",
        reason=reason,
        left_value=None,
        right_value=None,
        basis=None,
    )


def _empty_decomposition(
    *,
    status: str,
    reason: str,
    group_event_id: str | None = None,
    pairing_version: str | None = None,
    left_id: str | None = None,
    right_id: str | None = None,
) -> DelayDecomposition:
    return DelayDecomposition(
        status=status,
        reason=reason,
        group_event_id=group_event_id,
        pairing_version=pairing_version,
        left_id=left_id,
        right_id=right_id,
        onset=_unavailable_metric("onset", "ms", reason),
        top_entry=_unavailable_metric("top_entry", "ms", reason),
        top_exit=_unavailable_metric("top_exit", "ms", reason),
        up_duration=_unavailable_metric("up_duration", "ms", reason),
        down_duration=_unavailable_metric("down_duration", "ms", reason),
        hold_duration=_unavailable_metric("hold_duration", "ms", reason),
        rom=_unavailable_metric("rom", "deg", reason),
        left_timing={},
        right_timing={},
        confirmed_claims=(),
        interpretation_boundary=_INTERPRETATION_BOUNDARY,
    )


def _pick_number(
    raw: Mapping[str, Any], keys: tuple[str, ...], name: str
) -> float | None:
    for key in keys:
        if key in raw and raw[key] is not None:
            value = finite_number(raw[key], name=name, nonnegative=True)
            return value
    return None


def _side_timing(raw: Mapping[str, Any], side: str) -> dict[str, Any]:
    timing: dict[str, Any] = {
        "id": raw.get("id"),
        "side": raw.get("side"),
        "start_ms": _pick_number(raw, ("start_ms",), f"{side}.start_ms"),
        "end_ms": _pick_number(raw, ("end_ms",), f"{side}.end_ms"),
    }
    timing["onset_ms"] = _pick_number(
        raw, ("onset_ms", "movement_onset_ms"), f"{side}.onset_ms"
    )
    if timing["onset_ms"] is None:
        timing["onset_ms"] = timing["start_ms"]
    timing["top_entry_ms"] = _pick_number(
        raw,
        ("top_entry_ms", "top_hold_enter_ms", "top_ms", "peak_ms"),
        f"{side}.top_entry_ms",
    )
    timing["top_exit_ms"] = _pick_number(
        raw,
        ("top_exit_ms", "top_hold_exit_ms", "top_leave_ms", "down_start_ms"),
        f"{side}.top_exit_ms",
    )
    rom_raw = raw.get("rom")
    timing["rom"] = None
    timing["rom_unit"] = None
    if isinstance(rom_raw, Mapping):
        if rom_raw.get("value") is not None:
            timing["rom"] = finite_number(rom_raw["value"], name=f"{side}.rom.value")
            timing["rom_unit"] = _canonical_unit(str(rom_raw.get("unit", "deg")))
    elif rom_raw is not None:
        timing["rom"] = finite_number(rom_raw, name=f"{side}.rom")
        timing["rom_unit"] = _canonical_unit(str(raw.get("rom_unit", "deg")))
    elif raw.get("rom_deg") is not None:
        timing["rom"] = finite_number(raw["rom_deg"], name=f"{side}.rom_deg")
        timing["rom_unit"] = "deg"
    return timing


def _canonical_unit(unit: str) -> str:
    cleaned = unit.strip().lower()
    return {"degrees": "deg", "degree": "deg"}.get(cleaned, cleaned)


def _duration(start: float | None, end: float | None) -> float | None:
    if start is None or end is None or end < start:
        return None
    return end - start


def _as_pair(
    pair: Any,
) -> tuple[
    Mapping[str, Any] | None,
    Mapping[str, Any] | None,
    str | None,
    str | None,
    str | None,
    str | None,
]:
    """Return (left, right, group_id, pairing_version, early_status, early_reason)."""

    if pair is None:
        return None, None, None, None, "empty", "empty_pair"
    if isinstance(pair, BilateralMatch):
        return (
            pair.left_event.to_dict(),
            pair.right_event.to_dict(),
            pair.group_event_id,
            pair.pairing_version,
            None,
            None,
        )
    # Accept the convenience case of exactly one match in a PairingResult.
    if isinstance(pair, PairingResult):
        status = pair.status
        if status == "ambiguous":
            return (
                None,
                None,
                None,
                pair.pairing_version,
                "ambiguous",
                "ambiguous_pairing",
            )
        if status in ("empty", "unpaired", "blocked"):
            reason = (
                pair.blocking_reasons[0]
                if pair.blocking_reasons
                else (pair.unpaired[0].reason if pair.unpaired else status)
            )
            return None, None, None, pair.pairing_version, status, reason
        if len(pair.matches) == 1:
            match = pair.matches[0]
            return (
                match.left_event.to_dict(),
                match.right_event.to_dict(),
                match.group_event_id,
                match.pairing_version,
                None,
                None,
            )
        return (
            None,
            None,
            None,
            pair.pairing_version,
            "unavailable",
            "one_matched_pair_required",
        )
    if not isinstance(pair, Mapping):
        raise CoordinationInputError(
            "pair must be a BilateralMatch/PairingResult or a mapping with left/right",
            code="invalid_pair_shape",
        )
    raw: Mapping[str, Any] = pair
    group_id = raw.get("group_event_id") or raw.get("group_id")
    pairing_version = raw.get("pairing_version")
    status = raw.get("pairing_status", raw.get("status"))
    if status in ("empty", "unpaired", "blocked", "ambiguous"):
        reason = raw.get("reason") or (
            "ambiguous_pairing" if status == "ambiguous" else f"pairing_{status}"
        )
        return None, None, group_id, pairing_version, str(status), str(reason)
    if raw.get("ambiguity"):
        return None, None, group_id, pairing_version, "ambiguous", "ambiguous_pairing"
    left = raw.get("left", raw.get("left_event"))
    right = raw.get("right", raw.get("right_event"))
    if left is None or right is None:
        return (
            None,
            None,
            group_id,
            pairing_version,
            "unavailable",
            "one_matched_pair_required",
        )
    left_map = as_mapping(left, what="pair.left")
    right_map = as_mapping(right, what="pair.right")
    return left_map, right_map, group_id, pairing_version, None, None


def _half_width(value: Any, *, name: str) -> float:
    if isinstance(value, Mapping):
        for key in ("half_width", "uncertainty", "uncertainty_ms", "value"):
            if key in value:
                return _half_width(value[key], name=f"{name}.{key}")
        raise CoordinationInputError(
            f"{name} must expose a numeric half-width", code="invalid_uncertainty"
        )
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CoordinationInputError(
            f"{name} must be a finite number", code="invalid_uncertainty"
        )
    number = float(value)
    if not math.isfinite(number) or number < 0.0:
        raise CoordinationInputError(
            f"{name} must be finite and >= 0", code="invalid_uncertainty"
        )
    return number


def _leaf_half_widths(value: Any, *, name: str) -> list[float] | None:
    """Expand a declared bound into independent component half-widths.

    A mapping with ``uncertainty_ms``/``total_ms``/``half_width`` is treated
    as one already-combined bound; other mappings/lists contribute each
    numeric leaf separately.  This distinction lets ``rss`` combine the
    original components rather than an already-summed side total.
    """

    if value is None:
        return None
    if isinstance(value, bool):
        raise CoordinationInputError(
            f"{name} component must be numeric", code="invalid_uncertainty"
        )
    if isinstance(value, (int, float)):
        return [_half_width(value, name=name)]
    if isinstance(value, Mapping):
        for total_key in (
            "uncertainty_ms",
            "total_ms",
            "half_width_ms",
            "total",
            "half_width",
        ):
            if total_key in value:
                return [_half_width(value[total_key], name=f"{name}.{total_key}")]
        components: list[float] = []
        for key, item in value.items():
            if item is None:
                continue
            if isinstance(item, (list, tuple)):
                for index, sub in enumerate(item):
                    sub_values = _leaf_half_widths(sub, name=f"{name}.{key}[{index}]")
                    if sub_values is not None:
                        components.extend(sub_values)
            else:
                leaf_values = _leaf_half_widths(item, name=f"{name}.{key}")
                if leaf_values is not None:
                    components.extend(leaf_values)
        return components if components else None
    if isinstance(value, (list, tuple)):
        leaves: list[float] = []
        for index, item in enumerate(value):
            leaf_values = _leaf_half_widths(item, name=f"{name}[{index}]")
            if leaf_values is not None:
                leaves.extend(leaf_values)
        return leaves if leaves else None
    raise CoordinationInputError(
        f"{name} has unsupported uncertainty value", code="invalid_uncertainty"
    )


def _side_boundary_half_width(
    uncertainty: Mapping[str, Any], side: str, metric: str
) -> list[float] | None:
    side_map = uncertainty.get(side)
    if not isinstance(side_map, Mapping):
        return None
    for key in _SIDE_KEYS.get(metric, (metric,)):
        if key in side_map and side_map[key] is not None:
            return _leaf_half_widths(side_map[key], name=f"uncertainty.{side}.{key}")
    return None


def _combine_half_widths(values: list[float], method: str) -> float:
    if method == "rss":
        return math.sqrt(math.fsum(item * item for item in values))
    return math.fsum(values)


def _resolve_uncertainty(
    metric: str,
    uncertainty: Mapping[str, Any],
    boundary_specs: list[tuple[str, str]],
) -> tuple[float | None, str | None]:
    """Resolve direct difference bound first, else propagate boundary bounds."""

    for key in _DIRECT_KEYS.get(metric, ()):
        if key in uncertainty and uncertainty[key] is not None:
            return _half_width(
                uncertainty[key], name=f"uncertainty.{key}"
            ), "direct_difference"
    method = str(uncertainty.get("combine", "conservative_sum")).strip().lower()
    if method not in ("conservative_sum", "rss"):
        raise CoordinationInputError(
            "uncertainty.combine must be 'conservative_sum' or 'rss'",
            code="invalid_uncertainty",
        )
    bound_groups = [
        _side_boundary_half_width(uncertainty, side, boundary)
        for side, boundary in boundary_specs
    ]
    if any(item is None for item in bound_groups):
        return None, None
    components = [
        component for group in bound_groups if group is not None for component in group
    ]
    combined = _combine_half_widths(components, method)
    return combined, ("conservative_sum" if method == "conservative_sum" else "rss")


def _gated(
    *,
    metric: str,
    left_value: float | None,
    right_value: float | None,
    unit: str,
    uncertainty_ms: float | None,
    basis: str | None,
    positive_relation: str,
    negative_relation: str,
    positive_claim: str,
    negative_claim: str,
    missing_reason: str,
) -> GatedDifference:
    if left_value is None or right_value is None:
        return GatedDifference(
            metric=metric,
            value=None,
            unit=unit,
            uncertainty=None,
            lower=None,
            upper=None,
            includes_zero=None,
            relation="unavailable",
            claim=None,
            status="unavailable",
            reason=missing_reason,
            left_value=left_value,
            right_value=right_value,
            basis=None,
        )
    value = left_value - right_value
    if uncertainty_ms is None:
        return GatedDifference(
            metric=metric,
            value=value,
            unit=unit,
            uncertainty=None,
            lower=None,
            upper=None,
            includes_zero=None,
            relation="undetermined",
            claim=None,
            status="undetermined",
            reason="uncertainty_missing",
            left_value=left_value,
            right_value=right_value,
            basis=None,
        )
    lower = value - uncertainty_ms
    upper = value + uncertainty_ms
    includes_zero = lower <= 0.0 <= upper
    if includes_zero:
        return GatedDifference(
            metric=metric,
            value=value,
            unit=unit,
            uncertainty=uncertainty_ms,
            lower=lower,
            upper=upper,
            includes_zero=True,
            relation="uncertain",
            claim=None,
            status="uncertain",
            reason="uncertainty_interval_includes_zero",
            left_value=left_value,
            right_value=right_value,
            basis=basis,
        )
    positive = value > 0.0
    return GatedDifference(
        metric=metric,
        value=value,
        unit=unit,
        uncertainty=uncertainty_ms,
        lower=lower,
        upper=upper,
        includes_zero=False,
        relation=positive_relation if positive else negative_relation,
        claim=positive_claim if positive else negative_claim,
        status="confirmed",
        reason=None,
        left_value=left_value,
        right_value=right_value,
        basis=basis,
    )


def decompose_delays(
    pair: Any,
    uncertainty: Mapping[str, Any] | None = None,
) -> DelayDecomposition:
    """Decompose one matched left/right pair, with left-minus-right gating.

    ``pair`` may be one :class:`BilateralMatch` from :func:`pair_bilateral`,
    a mapping with ``left``/``right`` timing records, or a ``PairingResult``
    with exactly one match.  Missing, unpaired, blocked and ambiguous inputs
    return an empty decomposition with that status/reason and no numeric
    difference.  Timing records use session ms: ``start_ms/end_ms`` plus
    optional ``onset_ms`` (defaults to start), ``top_entry_ms`` (aliases
    ``peak_ms``/``top_ms``), ``top_exit_ms`` and ``rom`` (number or
    ``{value,unit}``).  Top entry and top exit are distinct boundaries; top
    hold and down duration are unavailable if exit evidence is missing.

    ``uncertainty`` is a mapping.  Put a pre-computed difference half-width
    directly under ``onset_diff_ms``, ``top_entry_diff_ms``,
    ``top_exit_diff_ms``, ``up_diff_ms``, ``down_diff_ms``,
    ``hold_diff_ms`` or ``rom_diff``.  Alternatively supply
    ``{"left": {"onset_ms": {...}, "top_entry_ms": {...}, ...}, "right": ...}``:
    numeric boundary values (or nested sync/sampling/localisation components)
    are summed across boundaries and sides by the default conservative worst
    case; ``combine="rss"`` uses root-sum-square instead.  Missing a required
    bound gives ``relation="undetermined"`` and no order claim, never zero.
    A closed interval containing zero gives ``relation="uncertain"`` and no
    claim.  The result only describes kinematic differences, not their
    physiological cause.
    """

    left_raw, right_raw, group_id, pairing_version, early_status, early_reason = (
        _as_pair(pair)
    )
    if early_status is not None:
        return _empty_decomposition(
            status=early_status,
            reason=early_reason or early_status,
            group_event_id=group_id,
            pairing_version=pairing_version,
        )
    assert left_raw is not None and right_raw is not None
    if left_raw.get("side") not in (None, "left") or right_raw.get("side") not in (
        None,
        "right",
    ):
        return _empty_decomposition(
            status="blocked",
            reason="left_right_side_mismatch",
            group_event_id=group_id,
            pairing_version=pairing_version,
        )
    left_id = left_raw.get("id")
    right_id = right_raw.get("id")
    if isinstance(left_id, str) and isinstance(right_id, str) and left_id == right_id:
        return _empty_decomposition(
            status="blocked",
            reason="duplicate_pair_member_id",
            group_event_id=group_id,
            pairing_version=pairing_version,
        )

    left = _side_timing(left_raw, "left")
    right = _side_timing(right_raw, "right")
    left["up_duration_ms"] = _duration(left["onset_ms"], left["top_entry_ms"])
    right["up_duration_ms"] = _duration(right["onset_ms"], right["top_entry_ms"])
    left["down_duration_ms"] = _duration(left["top_exit_ms"], left["end_ms"])
    right["down_duration_ms"] = _duration(right["top_exit_ms"], right["end_ms"])
    left["hold_duration_ms"] = _duration(left["top_entry_ms"], left["top_exit_ms"])
    right["hold_duration_ms"] = _duration(right["top_entry_ms"], right["top_exit_ms"])

    unc: Mapping[str, Any] = uncertainty or {}
    if not isinstance(unc, Mapping):
        raise CoordinationInputError(
            "uncertainty must be a mapping or None", code="invalid_uncertainty"
        )

    onset_eps, onset_basis = _resolve_uncertainty(
        "onset", unc, [("left", "onset"), ("right", "onset")]
    )
    top_entry_eps, top_entry_basis = _resolve_uncertainty(
        "top_entry", unc, [("left", "top_entry"), ("right", "top_entry")]
    )
    top_exit_eps, top_exit_basis = _resolve_uncertainty(
        "top_exit", unc, [("left", "top_exit"), ("right", "top_exit")]
    )
    up_eps, up_basis = _resolve_uncertainty(
        "up_duration",
        unc,
        [
            ("left", "onset"),
            ("left", "top_entry"),
            ("right", "onset"),
            ("right", "top_entry"),
        ],
    )
    down_eps, down_basis = _resolve_uncertainty(
        "down_duration",
        unc,
        [
            ("left", "top_exit"),
            ("left", "end"),
            ("right", "top_exit"),
            ("right", "end"),
        ],
    )
    hold_eps, hold_basis = _resolve_uncertainty(
        "hold_duration",
        unc,
        [
            ("left", "top_entry"),
            ("left", "top_exit"),
            ("right", "top_entry"),
            ("right", "top_exit"),
        ],
    )
    rom_eps, rom_basis = _resolve_uncertainty(
        "rom", unc, [("left", "rom"), ("right", "rom")]
    )

    onset = _gated(
        metric="onset",
        left_value=left["onset_ms"],
        right_value=right["onset_ms"],
        unit="ms",
        uncertainty_ms=onset_eps,
        basis=onset_basis,
        positive_relation="left_later",
        negative_relation="right_later",
        positive_claim="left_started_later",
        negative_claim="right_started_later",
        missing_reason="onset_time_missing",
    )
    top_entry = _gated(
        metric="top_entry",
        left_value=left["top_entry_ms"],
        right_value=right["top_entry_ms"],
        unit="ms",
        uncertainty_ms=top_entry_eps,
        basis=top_entry_basis,
        positive_relation="left_later",
        negative_relation="right_later",
        positive_claim="left_reached_top_entry_later",
        negative_claim="right_reached_top_entry_later",
        missing_reason="top_entry_time_missing",
    )
    top_exit = _gated(
        metric="top_exit",
        left_value=left["top_exit_ms"],
        right_value=right["top_exit_ms"],
        unit="ms",
        uncertainty_ms=top_exit_eps,
        basis=top_exit_basis,
        positive_relation="left_later",
        negative_relation="right_later",
        positive_claim="left_exited_top_later",
        negative_claim="right_exited_top_later",
        missing_reason="top_exit_time_missing",
    )
    up_duration = _gated(
        metric="up_duration",
        left_value=left["up_duration_ms"],
        right_value=right["up_duration_ms"],
        unit="ms",
        uncertainty_ms=up_eps,
        basis=up_basis,
        positive_relation="left_longer",
        negative_relation="right_longer",
        positive_claim="left_up_duration_longer",
        negative_claim="right_up_duration_longer",
        missing_reason="up_duration_unavailable_top_entry_or_onset_missing",
    )
    down_duration = _gated(
        metric="down_duration",
        left_value=left["down_duration_ms"],
        right_value=right["down_duration_ms"],
        unit="ms",
        uncertainty_ms=down_eps,
        basis=down_basis,
        positive_relation="left_longer",
        negative_relation="right_longer",
        positive_claim="left_down_duration_longer",
        negative_claim="right_down_duration_longer",
        missing_reason="down_duration_unavailable_top_exit_or_end_missing",
    )
    hold_duration = _gated(
        metric="hold_duration",
        left_value=left["hold_duration_ms"],
        right_value=right["hold_duration_ms"],
        unit="ms",
        uncertainty_ms=hold_eps,
        basis=hold_basis,
        positive_relation="left_longer",
        negative_relation="right_longer",
        positive_claim="left_hold_duration_longer",
        negative_claim="right_hold_duration_longer",
        missing_reason="hold_duration_unavailable_top_entry_or_exit_missing",
    )

    if (
        left["rom"] is not None
        and right["rom"] is not None
        and left["rom_unit"] == right["rom_unit"]
    ):
        rom_unit = left["rom_unit"] or "deg"
        rom_missing = "rom_unavailable"
        rom_left, rom_right = left["rom"], right["rom"]
    else:
        rom_unit = left["rom_unit"] or right["rom_unit"] or "deg"
        rom_missing = (
            "rom_unit_mismatch"
            if left["rom"] is not None and right["rom"] is not None
            else "rom_missing"
        )
        rom_left, rom_right = None, None
    rom = _gated(
        metric="rom",
        left_value=rom_left,
        right_value=rom_right,
        unit=rom_unit,
        uncertainty_ms=rom_eps if rom_left is not None else None,
        basis=rom_basis if rom_left is not None else None,
        positive_relation="left_larger",
        negative_relation="right_larger",
        positive_claim="left_rom_larger",
        negative_claim="right_rom_larger",
        missing_reason=rom_missing,
    )

    all_metrics = (
        onset,
        top_entry,
        top_exit,
        up_duration,
        down_duration,
        hold_duration,
        rom,
    )
    core = (onset, top_entry, up_duration, down_duration)
    if all(item.value is None for item in core):
        status = "unavailable"
        reason = core[0].reason or "no_decomposable_timing"
    elif any(item.value is None for item in core):
        status = "partial"
        reason = next(item.reason for item in core if item.value is None)
    else:
        status = "available"
        reason = None
    claims = tuple(item.claim for item in all_metrics if item.claim is not None)
    return DelayDecomposition(
        status=status,
        reason=reason,
        group_event_id=group_id,
        pairing_version=pairing_version,
        left_id=left_id,
        right_id=right_id,
        onset=onset,
        top_entry=top_entry,
        top_exit=top_exit,
        up_duration=up_duration,
        down_duration=down_duration,
        hold_duration=hold_duration,
        rom=rom,
        left_timing=left,
        right_timing=right,
        confirmed_claims=claims,
        interpretation_boundary=_INTERPRETATION_BOUNDARY,
    )


__all__ = ["decompose_delays"]
