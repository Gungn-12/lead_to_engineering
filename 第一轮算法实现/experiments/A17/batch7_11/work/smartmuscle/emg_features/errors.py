"""A07 error types.

``EmgFeatureError`` is raised for programmer/marshalling errors (wrong shape,
non-finite input where a numeric array is required, unsupported sampling rate
for a profile that fixes it).  Data-domain refusals (short window, low power,
missing quality, phase out of range) are *returned* as ``status="unavailable"``
with a concrete ``reason`` and ``None`` values, never raised and never 0.
"""

from __future__ import annotations

from typing import Any, Mapping


class EmgFeatureError(ValueError):
    """A coded A07 input error (never a numeric result)."""

    def __init__(self, code: str, message: str, *, details: Mapping[str, Any] | None = None) -> None:
        self.code = str(code)
        self.message = str(message)
        self.details = dict(details or {})
        super().__init__(f"{self.code}: {self.message}")

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": dict(self.details)}
