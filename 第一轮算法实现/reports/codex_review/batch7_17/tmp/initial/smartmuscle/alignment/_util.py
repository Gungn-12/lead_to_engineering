"""Small JSON-safety helpers shared by the A12 alignment module."""

from __future__ import annotations

import math
from dataclasses import asdict, is_dataclass
from typing import Any, Mapping


def jsonable(value: Any) -> Any:
    """Convert dataclasses / numpy scalars / tuples into strict JSON values."""

    if isinstance(value, Mapping):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        return jsonable(asdict(value))
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return value.item()
        except Exception:  # pragma: no cover - defensive
            return value
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def finite_number(value: Any) -> float | None:
    """Return a finite float or ``None`` (``bool`` is not a number)."""

    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def as_mapping(value: Any) -> Mapping[str, Any] | None:
    """Best-effort view of a mapping-like upstream result (A07/A11 objects)."""

    if isinstance(value, Mapping):
        return value
    if hasattr(value, "to_dict"):
        candidate = value.to_dict()
        if isinstance(candidate, Mapping):
            return candidate
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    return None
