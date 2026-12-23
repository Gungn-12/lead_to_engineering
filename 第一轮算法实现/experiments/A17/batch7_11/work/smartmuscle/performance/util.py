"""Small shared helpers for A14 (no algorithm logic, no I/O)."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import fields as dataclass_fields, is_dataclass
from typing import Any, Mapping

from .errors import PerformanceInputError


def get_field(obj: Any, name: str, default: Any = None) -> Any:
    """Read ``name`` from a mapping or an attribute (``None`` object safe)."""

    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def has_field(obj: Any, name: str) -> bool:
    if obj is None:
        return False
    if isinstance(obj, Mapping):
        return name in obj
    return hasattr(obj, name)


def is_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def as_float(value: Any, code: str, label: str) -> float:
    if not is_number(value):
        raise PerformanceInputError(code, f"{label} must be a finite number, got {value!r}")
    return float(value)


def opt_float(value: Any, code: str, label: str) -> float | None:
    if value is None:
        return None
    return as_float(value, code, label)


def as_int(value: Any, code: str, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PerformanceInputError(code, f"{label} must be an integer, got {value!r}")
    return int(value)


def get_int(obj: Any, name: str, default: int | None) -> int | None:
    value = get_field(obj, name, None)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise PerformanceInputError("invalid_integer_field", f"{name} must be an integer")
    return int(value)


def as_sequence(value: Any, code: str, label: str) -> list[Any]:
    if isinstance(value, (str, bytes, Mapping)) or value is None:
        raise PerformanceInputError(code, f"{label} must be a sequence")
    try:
        return list(value)
    except TypeError as exc:  # pragma: no cover - defensive
        raise PerformanceInputError(code, f"{label} must be a sequence") from exc


def jsonable(value: Any) -> Any:
    """Recursively convert A14 values to JSON-native Python objects."""

    if isinstance(value, Mapping):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: jsonable(getattr(value, field.name))
            for field in dataclass_fields(value)
        }
    if hasattr(value, "item"):
        try:
            return jsonable(value.item())
        except (ValueError, TypeError):  # pragma: no cover - defensive
            pass
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(
        jsonable(value), sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )


def digest_hex(value: Any, length: int = 40) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()[:length]


def safe_token(text: str, fallback: str = "unknown") -> str:
    """ASCII-only id token (never used as a label or decision)."""

    import re

    value = str(text) if text not in (None, "") else fallback
    token = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")
    return token or fallback


def clamp01(value: float) -> float:
    if not math.isfinite(value):
        return 0.0
    return max(0.0, min(1.0, float(value)))


def bool_or_none(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    return None


def non_empty_text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
