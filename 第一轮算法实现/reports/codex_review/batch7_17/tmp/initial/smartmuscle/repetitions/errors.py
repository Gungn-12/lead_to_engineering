"""Stable A09 error types.

All inherit ``ValueError`` so callers that only guard ``ValueError`` still
fail closed.  ``code`` is a stable machine-readable token.
"""

from __future__ import annotations


class RepetitionError(ValueError):
    code = "REPETITION_ERROR"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        if code is not None:
            self.code = code
        self.message = message
        super().__init__(f"{self.code}: {message}")


class CandidateInputError(RepetitionError):
    code = "CANDIDATE_INPUT_INVALID"


class CandidateRevisionConflict(RepetitionError):
    code = "CANDIDATE_REVISION_CONFLICT"


class CandidateRevisionOrderError(RepetitionError):
    code = "CANDIDATE_REVISION_ORDER"


class CandidateOriginConflict(RepetitionError):
    code = "CANDIDATE_ORIGIN_CONFLICT"


class EvidenceConflictError(RepetitionError):
    code = "EVIDENCE_REVISION_CONFLICT"


class SessionMismatchError(RepetitionError):
    code = "SESSION_MISMATCH"


class WatermarkOrderError(RepetitionError):
    code = "WATERMARK_ORDER"


class WatermarkInputError(RepetitionError):
    code = "WATERMARK_INVALID"


class LedgerResetError(RepetitionError):
    code = "LEDGER_RESET"


__all__ = [
    "RepetitionError",
    "CandidateInputError",
    "CandidateRevisionConflict",
    "CandidateRevisionOrderError",
    "CandidateOriginConflict",
    "EvidenceConflictError",
    "SessionMismatchError",
    "WatermarkOrderError",
    "WatermarkInputError",
    "LedgerResetError",
]
