"""Small immutable-snapshot helper used by the first-batch runtime.

The helper is deliberately generic.  Reference values and their validity rules
remain owned by A16; A00 only ensures an invocation receives a frozen copy.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any


def freeze_snapshot(value: Any) -> Any:
    """Recursively return a read-only copy of plain Python containers.

    Mappings become :class:`types.MappingProxyType`, lists become tuples, and
    sets become frozensets.  Scalar values are returned as-is.  Callers must
    not rely on this helper to freeze arbitrary mutable custom objects.
    """

    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze_snapshot(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze_snapshot(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(freeze_snapshot(item) for item in value)
    return value


def thaw_snapshot(value: Any) -> Any:
    """Copy a frozen snapshot into ordinary JSON-like Python containers."""

    if isinstance(value, Mapping):
        return {key: thaw_snapshot(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [thaw_snapshot(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [thaw_snapshot(item) for item in value]
    return value

