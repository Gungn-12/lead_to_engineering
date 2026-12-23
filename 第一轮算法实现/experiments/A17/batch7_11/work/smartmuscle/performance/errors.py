"""Stable A14 input/state errors.

Malformed *structure* raises :class:`PerformanceInputError` with a stable
``code``.  Missing or unusable *evidence* (no calibration, no load, a pending
reference, an absent phase) is **not** an error: public entries return an
explicit ``None`` value together with a reason code on the result.
"""

from __future__ import annotations


class PerformanceError(ValueError):
    """Base class for A14 errors."""


class PerformanceInputError(PerformanceError):
    """Malformed A14 input; ``code`` is the stable machine-readable token."""

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        self.message = message or code
        super().__init__(f"{code}: {self.message}")

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.code}: {self.message}"


class PerformanceStateError(PerformanceError):
    """Invalid use of an instance-owned A14 state ledger."""

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        self.message = message or code
        super().__init__(f"{code}: {self.message}")

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.code}: {self.message}"


__all__ = ["PerformanceError", "PerformanceInputError", "PerformanceStateError"]
