"""Error types for A12 onset estimation and progress alignment."""

from __future__ import annotations

from typing import Any, Mapping


class AlignmentError(ValueError):
    """Base error: a stable ``code`` plus human readable context."""

    def __init__(self, code: str, message: str, *, details: Mapping[str, Any] | None = None):
        self.code = str(code)
        self.message = str(message)
        self.details = dict(details or {})
        super().__init__(f"[{self.code}] {self.message}")


class AlignmentInputError(AlignmentError):
    """Malformed caller input / programmer error (shape, units, non-finite)."""


class AlignmentConfigError(AlignmentError):
    """Unknown or invalid A12 configuration value."""


class AlignmentStateError(AlignmentError):
    """Misuse of the explicit stateful ledger."""


__all__ = [
    "AlignmentError",
    "AlignmentInputError",
    "AlignmentConfigError",
    "AlignmentStateError",
]
