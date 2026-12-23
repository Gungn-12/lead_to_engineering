"""Small deterministic helpers shared by the A16 coaching modules."""

from __future__ import annotations

import hashlib
import json
import math
from types import MappingProxyType
from typing import Any, Mapping


def is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def as_float(value: Any, name: str) -> float:
    if not is_finite_number(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def as_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be an integer")
    if float(value) != int(value):
        raise ValueError(f"{name} must be an integer")
    return int(value)


def jsonable(value: Any) -> Any:
    """Recursively turn frozen containers back into fresh JSON-like objects."""

    if isinstance(value, Mapping):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [jsonable(item) for item in sorted(value, key=str)]
    return value


def deep_freeze(value: Any) -> Any:
    """Copy a JSON-like value into deeply read-only Python containers."""

    if isinstance(value, Mapping):
        return MappingProxyType({str(key): deep_freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(deep_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(deep_freeze(item) for item in value)
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(
        jsonable(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest_text(text: str, *, length: int = 20) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:length]


def digest(value: Any, *, length: int = 20) -> str:
    return digest_text(canonical_json(value), length=length)


def safe_token(text: str, *, prefix: str = "a16") -> str:
    """Make an ASCII RecordId-compatible token (not a security boundary)."""

    cleaned = "".join(ch if (ch.isalnum() or ch in "_.:-") else "_" for ch in str(text))
    cleaned = cleaned.lstrip("_.:-") or "x"
    return f"{prefix}-{cleaned}"[:120]
