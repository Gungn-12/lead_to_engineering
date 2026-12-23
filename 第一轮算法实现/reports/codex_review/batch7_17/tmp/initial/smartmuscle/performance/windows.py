"""Read A11 phase intervals (``PhaseInterval``/``PhaseResolution``) without owning them."""

from __future__ import annotations

from typing import Any, Mapping

from .util import get_field, is_number

PHASE_ALIASES = {
    "concentric": "concentric",
    "con": "concentric",
    "up": "concentric",
    "eccentric": "eccentric",
    "ecc": "eccentric",
    "down": "eccentric",
    "top": "top_hold",
    "top_hold": "top_hold",
    "top_pause": "top_hold",
    "pause_top": "top_hold",
    "bottom": "bottom_hold",
    "bottom_hold": "bottom_hold",
    "bottom_pause": "bottom_hold",
    "pause_bottom": "bottom_hold",
}

TEMPO_ORDER = ("concentric", "eccentric", "top_hold", "bottom_hold")


def canonical_phase_name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return PHASE_ALIASES.get(value.strip().lower())


def iter_phase_items(phases_obj: Any) -> list[Any]:
    """Return the list of phase-like objects from the accepted A11 shapes."""

    if phases_obj is None:
        return []
    if isinstance(phases_obj, (list, tuple)):
        return list(phases_obj)
    if isinstance(phases_obj, Mapping):
        inner = phases_obj.get("phases")
        if inner is not None:
            return iter_phase_items(inner)
        if "phase_type" in phases_obj or ("start_ms" in phases_obj and "end_ms" in phases_obj):
            return [phases_obj]
        return []
    inner_attr = getattr(phases_obj, "phases", None)
    if inner_attr is not None:
        return list(inner_attr)
    if hasattr(phases_obj, "phase_type") or (
        hasattr(phases_obj, "start_ms") and hasattr(phases_obj, "end_ms")
    ):
        return [phases_obj]
    return []


def phase_map_from_items(items: Any) -> dict[str, dict[str, Any]]:
    """Map canonical phase name -> interval view (first occurrence wins)."""

    out: dict[str, dict[str, Any]] = {}
    for item in iter_phase_items(items):
        name = canonical_phase_name(get_field(item, "phase_type"))
        if name is None:
            continue
        start = get_field(item, "start_ms")
        end = get_field(item, "end_ms")
        if not is_number(start) or not is_number(end):
            continue
        status = get_field(item, "status")
        confidence = get_field(item, "confidence")
        out.setdefault(
            name,
            {
                "start_ms": float(start),
                "end_ms": float(end),
                "status": None if status is None else str(status),
                "confidence": float(confidence) if is_number(confidence) else None,
            },
        )
    return out


def extract_phase_map(rep: Any) -> dict[str, dict[str, Any]]:
    """Read ``rep.phases`` (A11) and an optional bottom ``rest_interval``."""

    phases_obj = get_field(rep, "phases", None)
    out = phase_map_from_items(phases_obj)

    if "bottom_hold" not in out:
        rest = get_field(rep, "rest_interval", None)
        start = get_field(rest, "start_ms", None)
        end = get_field(rest, "end_ms", None)
        if is_number(start) and is_number(end) and float(end) >= float(start):
            status = get_field(rest, "status", None)
            out["bottom_hold"] = {
                "start_ms": float(start),
                "end_ms": float(end),
                "status": None if status is None else str(status),
                "confidence": (
                    float(get_field(rest, "confidence"))
                    if is_number(get_field(rest, "confidence", None))
                    else None
                ),
            }
    return out


def get_concentric_window(container: Any) -> dict[str, Any] | None:
    """Return ``{start_ms,end_ms,status,confidence}`` for the concentric phase.

    Accepted shapes: A11 ``PhaseResolution`` (or to_dict), an interval list,
    ``{"phases": [...]}``, or a direct ``concentric``/``concentric_interval``
    mapping.  Returns ``None`` when no usable concentric interval is present.
    """

    direct = None
    for key in ("concentric_interval", "concentric_phase", "concentric"):
        value = get_field(container, key, None)
        if value is not None and not isinstance(value, str):
            direct = value
            break
    if direct is not None:
        start = get_field(direct, "start_ms")
        end = get_field(direct, "end_ms")
        if is_number(start) and is_number(end) and float(end) > float(start):
            status = get_field(direct, "status")
            confidence = get_field(direct, "confidence")
            return {
                "start_ms": float(start),
                "end_ms": float(end),
                "status": None if status is None else str(status),
                "confidence": float(confidence) if is_number(confidence) else None,
            }
        return None

    if isinstance(container, (list, tuple)) or (
        isinstance(container, Mapping) and "phase_type" in container
    ):
        phase_map = phase_map_from_items(container)
    else:
        phase_map = extract_phase_map(container) if container is not None else {}
    item = phase_map.get("concentric")
    if item is None:
        return None
    if float(item["end_ms"]) <= float(item["start_ms"]):
        return None
    return dict(item)


__all__ = [
    "PHASE_ALIASES",
    "TEMPO_ORDER",
    "canonical_phase_name",
    "extract_phase_map",
    "get_concentric_window",
    "iter_phase_items",
    "phase_map_from_items",
]
