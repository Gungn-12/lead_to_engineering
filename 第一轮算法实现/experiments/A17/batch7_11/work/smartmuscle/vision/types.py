"""Immutable return types for A13 public entries.

All times are session milliseconds.  Coordinates are pixels after the A13
coordinate normalization described in ``docs/modules/A13.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import ALGORITHM_VERSION


def _list(value: Any) -> list[Any]:
    return list(value) if value is not None else []


@dataclass(frozen=True)
class Trajectory:
    """Per-frame geometric series extracted from keypoints (session ms).

    ``visible`` means the *elbow angle* is usable.  ``confidence`` is an alias
    of ``elbow_confidence`` for the A11 ``ElbowTrajectory`` adapter.  Every
    per-metric confidence is an uncalibrated heuristic in [0,1].
    """

    trajectory_id: str
    t_ms: tuple[float, ...]
    elbow_angle_deg: tuple[float | None, ...]
    visible: tuple[bool, ...]
    elbow_confidence: tuple[float, ...]
    upper_arm_trunk_deg: tuple[float | None, ...]
    upper_arm_trunk_confidence: tuple[float, ...]
    trunk_from_vertical_deg: tuple[float | None, ...]
    trunk_lean_signed_deg: tuple[float | None, ...]
    trunk_confidence: tuple[float, ...]
    wrist_above_shoulder: tuple[float | None, ...]
    wrist_confidence: tuple[float, ...]
    reasons: tuple[dict[str, str | None], ...]
    break_before: tuple[str | None, ...]
    view: str
    projection: str
    side: str
    mirrored: bool | None
    width: int | None
    height: int | None
    qualified: bool
    source_ids: tuple[str, ...]
    session_id: str | None
    body_scale: float | None
    body_scale_source: str | None
    diagnostics: dict[str, Any] = field(default_factory=dict)
    version: str = ALGORITHM_VERSION

    @property
    def confidence(self) -> tuple[float, ...]:
        return self.elbow_confidence

    @property
    def n_frames(self) -> int:
        return len(self.t_ms)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trajectory_id": self.trajectory_id,
            "t_ms": _list(self.t_ms),
            "elbow_angle_deg": _list(self.elbow_angle_deg),
            "visible": _list(self.visible),
            "confidence": _list(self.elbow_confidence),
            "elbow_confidence": _list(self.elbow_confidence),
            "upper_arm_trunk_deg": _list(self.upper_arm_trunk_deg),
            "upper_arm_trunk_confidence": _list(self.upper_arm_trunk_confidence),
            "trunk_from_vertical_deg": _list(self.trunk_from_vertical_deg),
            "trunk_lean_signed_deg": _list(self.trunk_lean_signed_deg),
            "trunk_confidence": _list(self.trunk_confidence),
            "wrist_above_shoulder": _list(self.wrist_above_shoulder),
            "wrist_confidence": _list(self.wrist_confidence),
            "reasons": [dict(reason) for reason in self.reasons],
            "break_before": _list(self.break_before),
            "view": self.view,
            "projection": self.projection,
            "side": self.side,
            "mirrored": self.mirrored,
            "width": self.width,
            "height": self.height,
            "qualified": self.qualified,
            "source_ids": _list(self.source_ids),
            "session_id": self.session_id,
            "body_scale": self.body_scale,
            "body_scale_source": self.body_scale_source,
            "diagnostics": dict(self.diagnostics),
            "version": self.version,
        }

    def to_a11_elbow_trajectory(self) -> dict[str, Any]:
        """Mapping accepted by A11 ``coerce_elbow_trajectory`` (ElbowTrajectory)."""

        return {
            "t_ms": _list(self.t_ms),
            "elbow_angle_deg": _list(self.elbow_angle_deg),
            "visible": _list(self.visible),
            "confidence": _list(self.elbow_confidence),
            "view": self.view,
            "side": self.side,
            "qualified": self.qualified,
            "source_ids": _list(self.source_ids),
            "version": self.version,
        }


@dataclass(frozen=True)
class VisualCandidateSet:
    """Result of ``visual_candidates`` (event-independent round-trip candidates)."""

    status: str
    reason: str | None
    signal: str | None
    candidates: tuple[dict[str, Any], ...]
    evidence: tuple[dict[str, Any], ...]
    turns: tuple[dict[str, Any], ...]
    a11_elbow: dict[str, Any] | None
    diagnostics: dict[str, Any] = field(default_factory=dict)
    version: str = ALGORITHM_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "signal": self.signal,
            "candidates": [dict(item) for item in self.candidates],
            "evidence": [dict(item) for item in self.evidence],
            "turns": [dict(item) for item in self.turns],
            "a11_elbow": None if self.a11_elbow is None else dict(self.a11_elbow),
            "diagnostics": dict(self.diagnostics),
            "version": self.version,
        }


@dataclass(frozen=True)
class RomResult:
    """One confirmed repetition's ROM assessment (A13-owned Evidence-lite shape)."""

    rep_id: str | None
    session_id: str | None
    set_id: str | None
    action: str | None
    variant: str | None
    side: str | None
    start_ms: float | None
    end_ms: float | None
    status: str
    reason: str
    rom: float | None
    unit: str
    coverage: float
    quality: float
    measured: dict[str, Any]
    checks: tuple[dict[str, Any], ...]
    target_id: str | None
    source_ids: tuple[str, ...]
    n_frames: int
    n_visible: int
    details: dict[str, Any] = field(default_factory=dict)
    version: str = ALGORITHM_VERSION

    @property
    def count_class(self) -> str:
        return self.status

    def to_dict(self) -> dict[str, Any]:
        return {
            "rep_id": self.rep_id,
            "session_id": self.session_id,
            "set_id": self.set_id,
            "action": self.action,
            "variant": self.variant,
            "side": self.side,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "status": self.status,
            "count_class": self.status,
            "reason": self.reason,
            "rom": self.rom,
            "unit": self.unit,
            "coverage": self.coverage,
            "quality": self.quality,
            "measured": dict(self.measured),
            "checks": [dict(item) for item in self.checks],
            "target_id": self.target_id,
            "source_ids": _list(self.source_ids),
            "n_frames": self.n_frames,
            "n_visible": self.n_visible,
            "details": dict(self.details),
            "version": self.version,
        }


@dataclass(frozen=True)
class RomSummary:
    """Denominator-protected group summary from ``summarize_rom``."""

    total_roundtrips: int
    achieved: int
    below_target: int
    unknown: int
    judgeable: int
    coverage: float | None
    achieved_rate: float | None
    failed_attempts: int
    non_target: int
    results_seen: int
    unique_items: int
    duplicates_merged: int
    duplicate_conflicts: int
    conservation_ok: bool
    reason: str | None
    reasons: dict[str, str | None]
    fractions: dict[str, str]
    by_action: dict[str, dict[str, Any]]
    by_variant: dict[str, dict[str, Any]]
    by_side: dict[str, dict[str, Any]]
    version: str = ALGORITHM_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_roundtrips": self.total_roundtrips,
            "achieved": self.achieved,
            "below_target": self.below_target,
            "unknown": self.unknown,
            "judgeable": self.judgeable,
            "coverage": self.coverage,
            "achieved_rate": self.achieved_rate,
            "failed_attempts": self.failed_attempts,
            "non_target": self.non_target,
            "results_seen": self.results_seen,
            "unique_items": self.unique_items,
            "duplicates_merged": self.duplicates_merged,
            "duplicate_conflicts": self.duplicate_conflicts,
            "conservation_ok": self.conservation_ok,
            "reason": self.reason,
            "reasons": dict(self.reasons),
            "fractions": dict(self.fractions),
            "by_action": {k: dict(v) for k, v in self.by_action.items()},
            "by_variant": {k: dict(v) for k, v in self.by_variant.items()},
            "by_side": {k: dict(v) for k, v in self.by_side.items()},
            "version": self.version,
        }


@dataclass(frozen=True)
class VisionLedgerResult:
    """Result of one ``VisionLedger`` stateful operation."""

    operation: str
    accepted: bool
    status: str
    reason: str | None
    session_id: str | None
    epoch: int
    changed: bool
    candidates: tuple[dict[str, Any], ...]
    evidence: tuple[dict[str, Any], ...]
    message_id: str | None
    watermark_ms: float | None
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "accepted": self.accepted,
            "status": self.status,
            "reason": self.reason,
            "session_id": self.session_id,
            "epoch": self.epoch,
            "changed": self.changed,
            "candidates": [dict(item) for item in self.candidates],
            "evidence": [dict(item) for item in self.evidence],
            "message_id": self.message_id,
            "watermark_ms": self.watermark_ms,
            "diagnostics": dict(self.diagnostics),
        }


__all__ = [
    "Trajectory",
    "VisualCandidateSet",
    "RomResult",
    "RomSummary",
    "VisionLedgerResult",
]
