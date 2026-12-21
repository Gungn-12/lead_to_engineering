"""A16 input errors (malformed caller input; gated evidence is not an error)."""

from __future__ import annotations


class CoachingInputError(ValueError):
    """Raised when a caller supplies a structurally malformed A16 input."""

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        super().__init__(message or code)


__all__ = ["CoachingInputError"]
