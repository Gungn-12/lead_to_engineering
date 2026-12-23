"""Test substitutes and message helpers for the A00 first-batch skeleton.

Nothing in this file is a real algorithm module.  Every descriptor points at
this file and is marked ``evidence=substitute``.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from smartmuscle.pipeline import (
    PROJECT_ROOT,
    EvidenceKind,
    InvocationContext,
    ModuleBinding,
    ModuleSpec,
    ResetEvent,
    ResetScope,
    TimeScale,
)

FAKE_SOURCE = str(Path(__file__).resolve().relative_to(PROJECT_ROOT))
Responder = Callable[[dict[str, Any], InvocationContext], Any]


def make_spec(
    name: str,
    provides: Iterable[str],
    *,
    requires: Iterable[str] = (),
    optional_requires: Iterable[str] = (),
    time_scales: Iterable[TimeScale] = (TimeScale.T1,),
    timeout_ms: float | None = 50.0,
    reset_scopes: Iterable[ResetScope] = (),
    state_owner: str = "A00-test-substitute",
    depends_on_sources: Iterable[str] = (),
    source_path: str = FAKE_SOURCE,
    evidence: EvidenceKind = EvidenceKind.SUBSTITUTE,
    reads: Iterable[str] = (),
    emits: Iterable[str] = (),
    version: str = "test.v1",
    phase: str | None = None,
) -> ModuleSpec:
    if phase is not None:
        reads = (*tuple(reads), f"phase:{phase}")
        emits = (*tuple(emits), f"phase:{phase}:result")
    return ModuleSpec(
        name=name,
        version=version,
        provides=tuple(provides),
        time_scales=tuple(time_scales),
        timeout_ms=timeout_ms,
        reset_scopes=tuple(reset_scopes),
        state_owner=state_owner,
        source_path=source_path,
        evidence=evidence,
        requires=tuple(requires),
        optional_requires=tuple(optional_requires),
        reads=tuple(reads),
        emits=tuple(emits),
        depends_on_sources=tuple(depends_on_sources),
    )


@dataclass
class RecordingModule:
    """A stateful substitute that records calls, outputs and resets."""

    spec: ModuleSpec
    responder: Responder | None = None
    trace: list[str] | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)
    resets: list[ResetEvent] = field(default_factory=list)
    count: int = 0

    def handler(
        self, message: dict[str, Any], context: InvocationContext
    ) -> Any:
        self.calls.append(
            {"message": copy.deepcopy(message), "context": context}
        )
        self.count += 1
        if self.trace is not None:
            self.trace.append(self.spec.name)
        if self.responder is None:
            return []
        return self.responder(message, context)

    def reset(self, event: ResetEvent) -> None:
        self.resets.append(event)
        if self.trace is not None:
            self.trace.append(f"reset:{self.spec.name}:{event.scope.value}")

    def binding(self) -> ModuleBinding:
        return ModuleBinding(
            spec=self.spec,
            handler=self.handler,
            reset=self.reset,
        )


def message(
    *,
    kind: str = "candidate.activity",
    session_id: str = "sess-1",
    dedupe_key: str = "k-1",
    event_time_ms: float = 100.0,
    available_at_ms: float = 180.0,
    source_ids: Iterable[str] = ("emg-1",),
    task: str | None = None,
    set_id: str | None = "set-1",
    rep_id: str | None = None,
    set_revision: int = 0,
    payload: dict[str, Any] | None = None,
    **extras: Any,
) -> dict[str, Any]:
    envelope: dict[str, Any] = {
        "envelope_version": "1.0.0",
        "message_id": f"msg:{dedupe_key}",
        "kind": kind,
        "time_scale": TimeScale.T1.value,
        "session_id": session_id,
        "set_id": set_id,
        "rep_id": rep_id,
        "set_revision": set_revision,
        "event_time_ms": event_time_ms,
        "available_at_ms": available_at_ms,
        "source_ids": list(source_ids),
        "dedupe_key": dedupe_key,
        "payload": {} if payload is None else payload,
    }
    if task is not None:
        envelope["task"] = task
    envelope.update(extras)
    return envelope


def make_tracing_modules(specs: list[ModuleSpec]) -> tuple[list[RecordingModule], list[str]]:
    """Create recording modules sharing one call-order trace."""

    trace: list[str] = []
    modules = [RecordingModule(spec=spec, trace=trace) for spec in specs]
    return modules, trace
