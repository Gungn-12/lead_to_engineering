"""Input normalization shared by pairing, synergy and the bounded-wait ledger."""

from __future__ import annotations

import math
import re
from typing import Any, Mapping

from .errors import CoordinationInputError
from .models import SideEvent

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
VALID_MODES = ("synchronous", "alternating")

_SITE_TOKENS = {
    "shoulder": "shoulder",
    "shouldernode": "shoulder",
    "deltoid": "shoulder",
    "shouldergirdle": "shoulder",
    "upperarm": "upper_arm",
    "upperarmnode": "upper_arm",
    "arm": "upper_arm",
    "brachium": "upper_arm",
    "biceps": "upper_arm",
}


def as_mapping(value: Any, *, what: str = "record") -> dict[str, Any]:
    """Accept a plain Mapping or an A09-style object exposing ``to_dict``."""

    if isinstance(value, Mapping):
        return dict(value)
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        result = to_dict()
        if isinstance(result, Mapping):
            return dict(result)
    raise CoordinationInputError(f"{what} must be a mapping or dataclass-like object")


def unwrap_event(value: Any) -> dict[str, Any]:
    """Unwrap ``{"event": {...}, ...enrichment}`` while preserving event fields.

    Outer enrichment keys override the same top-level name inside ``event``.
    This lets a caller attach a verified calibration/clock token to an A09
    ``RepetitionEvent`` without mutating the A09 record.
    """

    mapping = as_mapping(value, what="side event")
    inner = mapping.get("event")
    if isinstance(inner, Mapping):
        merged = dict(inner)
        for key, item in mapping.items():
            if key != "event":
                merged[key] = item
        return merged
    return mapping


def canonical_site(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    key = re.sub(r"[\s_\-]+", "", raw.strip().lower())
    return _SITE_TOKENS.get(key, key or None)


def canonical_mode(raw: Any, *, code: str = "invalid_mode") -> str:
    if not isinstance(raw, str):
        raise CoordinationInputError(
            "mode must be 'synchronous' or 'alternating'", code=code
        )
    value = raw.strip().lower()
    if value not in VALID_MODES:
        raise CoordinationInputError(
            f"unsupported A15 mode {raw!r}; expected synchronous or alternating",
            code=code,
        )
    return value


def finite_number(value: Any, *, name: str, nonnegative: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CoordinationInputError(
            f"{name} must be a finite number", code="invalid_number"
        )
    result = float(value)
    if not math.isfinite(result):
        raise CoordinationInputError(f"{name} must be finite", code="invalid_number")
    if nonnegative and result < 0.0:
        raise CoordinationInputError(f"{name} must be >= 0", code="invalid_number")
    return result


def _optional_number(
    raw: Mapping[str, Any], keys: tuple[str, ...], name: str
) -> float | None:
    for key in keys:
        if key in raw and raw[key] is not None:
            return finite_number(raw[key], name=name, nonnegative=True)
    return None


def _optional_text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _calibration_fields(
    raw: Mapping[str, Any],
) -> tuple[str | None, str | None, str | None]:
    calibration = raw.get("calibration")
    calibration_map = calibration if isinstance(calibration, Mapping) else {}
    calibration_id = _optional_text(raw.get("calibration_id"))
    if calibration_id is None:
        calibration_id = _optional_text(calibration_map.get("id"))
    if calibration_id is None:
        calibration_id = _optional_text(calibration_map.get("calibration_id"))
    if calibration_id is None and isinstance(calibration, str):
        calibration_id = _optional_text(calibration)
    calibration_version = _optional_text(raw.get("calibration_version"))
    if calibration_version is None:
        calibration_version = _optional_text(calibration_map.get("version"))
    reference = raw.get("reference")
    reference_map = reference if isinstance(reference, Mapping) else {}
    reference_id = _optional_text(raw.get("reference_id"))
    if reference_id is None:
        reference_id = _optional_text(reference_map.get("id"))
    if reference_id is None:
        reference_id = _optional_text(reference_map.get("reference_id"))
    if reference_id is None and isinstance(reference, str):
        reference_id = _optional_text(reference)
    return calibration_id, calibration_version, reference_id


def _clock_group(raw: Mapping[str, Any]) -> tuple[str | None, bool | None]:
    for key in ("clock_group_id", "clock_domain_id", "clock_domain", "clock_epoch"):
        value = _optional_text(raw.get(key))
        if value is not None:
            return value, raw.get("clock_comparable")
    clock = raw.get("clock")
    if isinstance(clock, Mapping):
        for key in ("group_id", "comparability_group", "domain_id", "domain"):
            value = _optional_text(clock.get(key))
            if value is not None:
                return value, clock.get("comparable", raw.get("clock_comparable"))
    return None, raw.get("clock_comparable")


def _rom_fields(raw: Mapping[str, Any]) -> tuple[float | None, str | None]:
    rom = raw.get("rom")
    if isinstance(rom, Mapping):
        value = rom.get("value")
        unit = _optional_text(rom.get("unit")) or "deg"
        if value is not None:
            return finite_number(value, name="rom.value"), unit
        return None, unit
    if rom is not None:
        return finite_number(rom, name="rom"), _optional_text(
            raw.get("rom_unit")
        ) or "deg"
    if raw.get("rom_deg") is not None:
        return finite_number(raw["rom_deg"], name="rom_deg"), "deg"
    return None, None


def normalize_side_event(
    value: Any,
    *,
    expected_side: str | None = None,
    index: int = 0,
) -> SideEvent:
    """Validate structure and attach explicit non-eligibility diagnostics.

    Structural errors raise :class:`CoordinationInputError`.  Missing
    calibration/reference/clock/countability evidence does *not* silently
    become an assumed valid fact: it is collected in ``eligibility_issues``
    so the pairing entry can block and explain the empty result.
    """

    raw = unwrap_event(value)
    identifier = raw.get("id") or raw.get("event_id") or raw.get("rep_id")
    if not isinstance(identifier, str) or not _ID_PATTERN.fullmatch(identifier):
        raise CoordinationInputError(
            f"side event #{index} has no A01-safe id (ASCII [A-Za-z0-9_.:-], <=128 chars)",
            code="invalid_event_id",
        )
    revision = raw.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise CoordinationInputError(
            f"event {identifier!r} needs an integer revision >= 1",
            code="invalid_revision",
        )
    side = raw.get("side")
    if side not in ("left", "right"):
        raise CoordinationInputError(
            f"event {identifier!r} must be side 'left' or 'right'", code="invalid_side"
        )
    if expected_side is not None and side != expected_side:
        raise CoordinationInputError(
            f"event {identifier!r} is {side!r}, placed in {expected_side!r} input",
            code="side_bucket_mismatch",
        )

    start_ms = finite_number(raw.get("start_ms"), name="start_ms", nonnegative=True)
    end_ms = finite_number(raw.get("end_ms"), name="end_ms", nonnegative=True)
    if not start_ms < end_ms:
        raise CoordinationInputError(
            f"event {identifier!r} requires [start_ms,end_ms) with start < end",
            code="invalid_interval",
        )

    onset_ms = _optional_number(raw, ("onset_ms", "movement_onset_ms"), "onset_ms")
    if onset_ms is None:
        onset_ms = start_ms
    top_entry_ms = _optional_number(
        raw, ("top_entry_ms", "top_hold_enter_ms", "top_ms", "peak_ms"), "top_entry_ms"
    )
    top_exit_ms = _optional_number(
        raw,
        ("top_exit_ms", "top_hold_exit_ms", "top_leave_ms", "down_start_ms"),
        "top_exit_ms",
    )
    rom, rom_unit = _rom_fields(raw)

    calibration_id, calibration_version, reference_id = _calibration_fields(raw)
    clock_group_id, clock_comparable = _clock_group(raw)
    body_site = canonical_site(
        raw.get("body_site") or raw.get("site") or raw.get("measurement_point")
    )
    session_id = _optional_text(raw.get("session_id"))
    set_id = _optional_text(raw.get("set_id"))
    countable = raw.get("countable")
    mode_value = raw.get("mode") or raw.get("task_mode") or raw.get("action_mode")
    mode = None
    issues: list[str] = []
    if isinstance(mode_value, str) and mode_value.strip().lower() in VALID_MODES:
        mode = mode_value.strip().lower()
    elif mode_value is not None:
        issues.append("unsupported_mode_declared")
    status = _optional_text(raw.get("status"))

    if body_site is None:
        issues.append("body_site_missing")
    elif body_site != "upper_arm":
        issues.append("body_site_not_upper_arm")
    if calibration_id is None:
        issues.append("calibration_id_missing")
    if calibration_version is None:
        issues.append("calibration_version_missing")
    if reference_id is None:
        issues.append("reference_id_missing")
    if session_id is None:
        issues.append("session_id_missing")
    if set_id is None:
        issues.append("set_id_missing")
    if clock_group_id is None:
        issues.append("clock_group_missing")
    if clock_comparable is False:
        issues.append("clock_marked_not_comparable")
    if countable is not True:
        issues.append("not_countable_leaf")
    if status is not None and status != "confirmed":
        issues.append("not_confirmed_leaf")

    available_at_ms = _optional_number(raw, ("available_at_ms",), "available_at_ms")
    event_time_ms = _optional_number(raw, ("event_time_ms",), "event_time_ms")
    revision_time_ms = _optional_number(raw, ("revision_time_ms",), "revision_time_ms")
    if available_at_ms is None:
        available_at_ms = end_ms
    if event_time_ms is None:
        event_time_ms = end_ms
    if revision_time_ms is None:
        revision_time_ms = max(available_at_ms, event_time_ms)
    source_ids_raw = raw.get("source_ids") or ()
    if isinstance(source_ids_raw, str):
        source_ids_raw = (source_ids_raw,)
    source_ids = tuple(str(item) for item in source_ids_raw)

    return SideEvent(
        id=identifier,
        revision=revision,
        side=side,
        body_site=body_site,
        start_ms=start_ms,
        end_ms=end_ms,
        onset_ms=onset_ms,
        top_entry_ms=top_entry_ms,
        top_exit_ms=top_exit_ms,
        rom=rom,
        rom_unit=rom_unit,
        calibration_id=calibration_id,
        calibration_version=calibration_version,
        reference_id=reference_id,
        session_id=session_id,
        set_id=set_id,
        clock_group_id=clock_group_id,
        countable=countable,
        mode=mode,
        status=status,
        available_at_ms=available_at_ms,
        event_time_ms=event_time_ms,
        revision_time_ms=revision_time_ms,
        source_ids=source_ids,
        eligibility_issues=tuple(issues),
    )
