"""Provisional runtime models for the A00 control plane.

These dataclasses describe how A00 dispatches work.  They are not the frozen
SmartMuscle domain contract; A01 owns ``contracts/v1`` and ``smartmuscle.core``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

RUNTIME_SCHEMA_VERSION = "runtime.v1"


class TimeScale(StrEnum):
    """The four execution scales from the v0.4 design."""

    T1 = "T1"
    T2 = "T2"
    T3 = "T3"
    T4 = "T4"


class EvidenceKind(StrEnum):
    """Whether a registration is a real module or an explicit test substitute."""

    REAL = "real"
    SUBSTITUTE = "substitute"


class ResetScope(StrEnum):
    """State-reset scopes understood by the first-batch runtime."""

    SESSION = "session"
    STREAM = "stream"
    CLOCK_SEGMENT = "clock_segment"
    SET = "set"
    REVISION = "revision"


@dataclass(frozen=True, slots=True)
class ModuleSpec:
    """Registration descriptor for one runtime module.

    Capability names are provisional opaque, role-qualified strings such as
    ``"candidate.activity@upper_arm.right"``.  A01 is expected to replace the
    string convention with the frozen structured Capability contract.
    """

    name: str
    version: str
    provides: tuple[str, ...]
    time_scales: tuple[TimeScale, ...]
    timeout_ms: float | None
    reset_scopes: tuple[ResetScope, ...]
    state_owner: str
    source_path: str
    evidence: EvidenceKind
    requires: tuple[str, ...] = ()
    optional_requires: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()
    emits: tuple[str, ...] = ()
    depends_on_sources: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        # Accept lists or strings for caller convenience while storing tuples.
        for field_name in (
            "provides",
            "time_scales",
            "reset_scopes",
            "requires",
            "optional_requires",
            "reads",
            "emits",
            "depends_on_sources",
        ):
            value = getattr(self, field_name)
            if isinstance(value, str):
                value = (value,)
            object.__setattr__(self, field_name, tuple(value))
        object.__setattr__(
            self, "time_scales", tuple(TimeScale(s) for s in self.time_scales)
        )
        object.__setattr__(
            self, "reset_scopes", tuple(ResetScope(s) for s in self.reset_scopes)
        )
        object.__setattr__(self, "evidence", EvidenceKind(self.evidence))


@dataclass(frozen=True, slots=True)
class InvocationContext:
    """Read-only per-invocation context passed to a registered handler.

    ``set_revision`` is the 0-based runtime envelope generation.  It is not
    the 1-based record ``revision`` owned by A01 record contracts.
    """

    scale: TimeScale
    operation: str
    task: str | None = None
    session_id: str | None = None
    set_id: str | None = None
    rep_id: str | None = None
    set_revision: int | None = None
    reference_snapshot: Any = None
    active_repetitions: tuple["RepetitionRecord", ...] = ()

    @property
    def revision(self) -> int | None:
        """Compatibility alias for A00-B1-R1 callers; always the set generation."""

        return self.set_revision


@dataclass(frozen=True, slots=True)
class ResetEvent:
    """Description passed to a module's reset callback."""

    scope: ResetScope
    reason: str
    source_id: str | None = None
    session_id: str | None = None
    clock_segment: str | None = None


ModuleHandler = Callable[
    [Mapping[str, Any], InvocationContext],
    Any,
]
ResetHandler = Callable[[ResetEvent], None]


@dataclass(frozen=True, slots=True)
class ModuleBinding:
    """A registration descriptor plus its callable adapter.

    Production integration will wrap a reviewed upstream module in this
    binding.  The first batch uses only bindings located in ``tests/pipeline``.
    """

    spec: ModuleSpec
    handler: ModuleHandler
    reset: ResetHandler | None = None


@dataclass(frozen=True, slots=True)
class RepetitionRecord:
    """Scheduler-side read view of one A09 repetition record.

    A09 owns repetition identity, split decisions and counting.  A00 stores
    only the notices it was given so it can invalidate and replay affected
    derived records.
    """

    rep_id: str
    set_id: str
    session_id: str
    revision: int
    start_ms: float
    end_ms: float
    active: bool = True
    replaced_by: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DispatchResult:
    """Outcome of one synchronous scheduler dispatch."""

    operation: str
    status: str
    invoked_modules: tuple[str, ...] = ()
    outputs: tuple[Mapping[str, Any], ...] = ()
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ResetResult:
    """Which modules received a reset callback."""

    operation: str
    scope: ResetScope
    invoked_modules: tuple[str, ...] = ()
    source_id: str | None = None
    clock_segment: str | None = None


@dataclass(frozen=True, slots=True)
class RevisionApplyResult:
    """Result of applying one A09 revision notice to the scheduler view."""

    status: str
    set_id: str
    revision: int | None = None
    earliest_affected_ms: float | None = None
    affected_rep_ids: tuple[str, ...] = ()
    invalidated: tuple[str, ...] = ()
