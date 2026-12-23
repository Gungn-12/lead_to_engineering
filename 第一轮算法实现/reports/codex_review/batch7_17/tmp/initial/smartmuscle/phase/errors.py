"""Stable error types for the A11 phase module."""

from __future__ import annotations


class PhaseError(ValueError):
    """Base error carrying a stable, testable ``code``."""

    def __init__(self, code: str, message: str | None = None):
        self.code = code
        self.message = message or code
        super().__init__(f"{code}: {self.message}" if message else code)


class PhaseInputError(PhaseError):
    """Malformed input, incompatible identity or an invalid configuration."""


class PhaseStateError(PhaseError):
    """Invalid state transition in :class:`smartmuscle.phase.PhaseLedger`."""


__all__ = ["PhaseError", "PhaseInputError", "PhaseStateError"]
