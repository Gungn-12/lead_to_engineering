"""The A00 runtime skeleton: registration, guarded dispatch and invalidation.

This is a control-plane skeleton, not a signal-processing implementation.  It
contains no decoding, filtering, detection, classification, phase segmentation
or reference calculations.  Those remain with their owning roles.
"""

from __future__ import annotations

import copy
import math
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from smartmuscle.core import (
    RUNTIME_ENVELOPE_VERSION,
    ValidationResult,
    validate_runtime_envelope,
)

from .config import RuntimeConfig, TaskSpec, ensure_runtime_config
from .diagnostics import DiagnosticsReport, build_diagnostics
from .errors import (
    InvalidEnvelopeError,
    ModuleExecutionError,
    PipelineStateError,
    RevisionError,
    RevisionOrderError,
    TaskUnavailableError,
    TimeScaleViolationError,
)
from .models import (
    DispatchResult,
    InvocationContext,
    ModuleBinding,
    RepetitionRecord,
    ResetEvent,
    ResetResult,
    ResetScope,
    RevisionApplyResult,
    TimeScale,
)
from .registry import Registry
from .revisions import RevisionLedger
from .snapshots import freeze_snapshot


def _nonempty_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidEnvelopeError(f"{label} must be a non-empty string")
    return value


def _envelope_error(result: ValidationResult) -> InvalidEnvelopeError:
    details = "; ".join(
        f"{error.code} at {error.path}: {error.message}" for error in result.errors
    )
    return InvalidEnvelopeError(
        f"runtime envelope violates frozen contract 1.0.0: {details}",
        violations=result.errors,
    )


def _prepare_message(
    packet: Mapping[str, Any],
    expected_scale: TimeScale,
) -> tuple[dict[str, Any], Any]:
    """Validate a frozen v1.0.0 runtime envelope and prepare a private copy.

    A01's ``validate_runtime_envelope`` is the single source of truth for
    required fields, allowed additional fields, ids, time order and scale.
    ``reference_snapshot`` is removed from the ordinary handler message and
    returned separately as a frozen value for ``InvocationContext``.
    """

    if not isinstance(packet, Mapping):
        raise InvalidEnvelopeError("packet/session must be a mapping")
    validation = validate_runtime_envelope(
        packet, expected_time_scale=expected_scale.value
    )
    if not validation.valid:
        raise _envelope_error(validation)

    raw = dict(packet)
    reference_snapshot = raw.pop("reference_snapshot", None)
    try:
        data = copy.deepcopy(raw)
    except Exception as exc:  # defensive boundary: do not let exotic input mutate state
        raise InvalidEnvelopeError(f"packet is not copyable: {exc}") from exc
    # The JSON Schema accepts arrays; normalise a caller-supplied tuple for
    # stable handler-facing JSON-like data while preserving uniqueness.
    data["source_ids"] = list(data["source_ids"])
    return data, freeze_snapshot(reference_snapshot)


def _finite_time_hint(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def _normalize_outputs(
    result: Any, module_name: str, scale: TimeScale
) -> list[dict[str, Any]]:
    if result is None:
        return []
    if isinstance(result, Mapping):
        candidates: Iterable[Any] = (result,)
    elif isinstance(result, (str, bytes)):
        raise ModuleExecutionError(
            module_name, scale.value, "handler returned a string instead of mappings"
        )
    else:
        try:
            candidates = iter(result)
        except TypeError as exc:
            raise ModuleExecutionError(
                module_name,
                scale.value,
                "handler must return an iterable of mappings or None",
            ) from exc

    outputs: list[dict[str, Any]] = []
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, Mapping):
            raise ModuleExecutionError(
                module_name,
                scale.value,
                f"output[{index}] is not a mapping",
            )
        try:
            output = copy.deepcopy(dict(candidate))
        except Exception as exc:
            raise ModuleExecutionError(
                module_name,
                scale.value,
                f"output[{index}] is not copyable: {exc}",
            ) from exc
        declared_scale = output.get("time_scale")
        if declared_scale is not None and declared_scale != scale.value:
            raise TimeScaleViolationError(
                module_name, scale.value, str(declared_scale)
            )
        outputs.append(output)
    return outputs


@dataclass(slots=True)
class _DerivedEntry:
    depends_on: frozenset[str]
    value: Any


class Pipeline:
    """A stateful but deterministic scheduler built from explicit modules.

    Business state is not owned here.  The object stores only runtime plumbing:
    dedupe keys, active session, module lifetimes, a read-only view of A09
    revision notices, derived-cache rows to invalidate, and an append-only
    history of prompt records owned by A16.
    """

    def __init__(self, config: RuntimeConfig, registry: Registry) -> None:
        self._config = config
        self._registry = registry
        self._task_specs = {task.name: task for task in config.tasks}
        self._seen_stream: set[tuple[str, str]] = set()
        self._current_session_id: str | None = None
        self._latest_available_at_ms: float | None = None
        self._clock_segments: dict[str, str] = {}
        self._revisions = RevisionLedger()
        self._derived: dict[str, _DerivedEntry] = {}
        self._prompt_log: list[dict[str, Any]] = []
        self._recomputed: set[tuple[str, int]] = set()

    # -------------------------------------------------------------- read views
    @property
    def config(self) -> RuntimeConfig:
        return self._config

    @property
    def registry(self) -> Registry:
        return self._registry

    @property
    def current_session_id(self) -> str | None:
        return self._current_session_id

    @property
    def latest_available_at_ms(self) -> float | None:
        """Largest arrival/availability clock seen by this runtime (not a watermark)."""

        return self._latest_available_at_ms

    @property
    def clock_segments(self) -> dict[str, str]:
        return dict(self._clock_segments)

    def diagnostics(self) -> DiagnosticsReport:
        return build_diagnostics(self._config, self._registry)

    def repetition_view(self, set_id: str | None = None) -> tuple[RepetitionRecord, ...]:
        """Scheduler read view of active leaves received from the A09 substitute."""

        return self._revisions.active(set_id)

    def repetition(self, rep_id: str) -> RepetitionRecord:
        return self._revisions.get(rep_id)

    def prompt_log(self) -> tuple[dict[str, Any], ...]:
        """Return a defensive copy of the append-only prompt log."""

        return tuple(copy.deepcopy(entry) for entry in self._prompt_log)

    def prompt_count(self) -> int:
        return len(self._prompt_log)

    # ------------------------------------------------------------ prompt store
    def append_prompt(self, entry: Mapping[str, Any]) -> int:
        """Append one A16-owned prompt record; no mutation/removal API exists."""

        if not isinstance(entry, Mapping):
            raise TypeError("prompt entry must be a mapping")
        self._prompt_log.append(copy.deepcopy(dict(entry)))
        return len(self._prompt_log)

    # ---------------------------------------------------------- derived cache
    def cache_derived(
        self,
        key: str,
        depends_on: Iterable[str],
        value: Any,
    ) -> None:
        """Store a replayable downstream value and the IDs it depends on.

        This is scheduler bookkeeping only; it is not a business metrics store
        or an alternative owner of repetition/classification state.
        """

        if not isinstance(key, str) or not key.strip():
            raise ValueError("derived key must be a non-empty string")
        dependencies = frozenset(depends_on)
        if not dependencies or any(
            not isinstance(item, str) or not item.strip() for item in dependencies
        ):
            raise ValueError("depends_on must contain non-empty string ids")
        self._derived[key] = _DerivedEntry(dependencies, copy.deepcopy(value))

    def has_derived(self, key: str) -> bool:
        return key in self._derived

    def cached_derived(self, key: str) -> Any:
        if key not in self._derived:
            raise KeyError(key)
        return copy.deepcopy(self._derived[key].value)

    def derived_keys(self) -> tuple[str, ...]:
        return tuple(sorted(self._derived))

    def _invalidate_derived(
        self, rep_ids: Iterable[str], set_id: str
    ) -> tuple[str, ...]:
        tokens = set(rep_ids)
        tokens.add(f"set:{set_id}")
        invalidated = tuple(
            sorted(
                key
                for key, entry in self._derived.items()
                if entry.depends_on & tokens
            )
        )
        for key in invalidated:
            del self._derived[key]
        return invalidated

    # ---------------------------------------------------------- session/reset
    def _reset_bindings(
        self,
        bindings: Sequence[ModuleBinding],
        event: ResetEvent,
    ) -> tuple[str, ...]:
        invoked: list[str] = []
        for binding in bindings:
            if event.scope not in binding.spec.reset_scopes:
                continue
            reset = binding.reset
            if reset is None:  # validated at registration, defensive only
                continue
            try:
                reset(event)
            except Exception as exc:
                raise ModuleExecutionError(
                    binding.spec.name, event.scope.value, f"reset failed: {exc}"
                ) from exc
            invoked.append(binding.spec.name)
        return tuple(invoked)

    def _activate_session(self, session_id: str) -> None:
        if self._current_session_id == session_id:
            return
        previous = self._current_session_id
        self._current_session_id = session_id
        if previous is None:
            return
        candidates = tuple(
            binding
            for binding in self._registry.usable_bindings
            if ResetScope.SESSION in binding.spec.reset_scopes
        )
        event = ResetEvent(
            scope=ResetScope.SESSION,
            reason="session_switch",
            session_id=previous,
        )
        self._reset_bindings(candidates, event)

    def reset_stream(self, source_id: str, reason: str = "gap") -> ResetResult:
        """Reset only modules that declare this source and the stream scope."""

        _nonempty_string(source_id, "source_id")
        if not isinstance(reason, str) or not reason:
            raise ValueError("reason must be a non-empty string")
        candidates = tuple(
            binding
            for binding in self._registry.usable_bindings
            if ResetScope.STREAM in binding.spec.reset_scopes
            and source_id in binding.spec.depends_on_sources
        )
        event = ResetEvent(
            scope=ResetScope.STREAM,
            reason=reason,
            source_id=source_id,
            session_id=self._current_session_id,
        )
        invoked = self._reset_bindings(candidates, event)
        return ResetResult(
            operation="reset_stream",
            scope=ResetScope.STREAM,
            invoked_modules=invoked,
            source_id=source_id,
        )

    def reset_for_clock_rollback(
        self, source_id: str, new_clock_segment: str
    ) -> ResetResult:
        """Advance one source's clock segment and reset only its dependent nodes."""

        _nonempty_string(source_id, "source_id")
        _nonempty_string(new_clock_segment, "new_clock_segment")
        previous_segment = self._clock_segments.get(source_id)
        if previous_segment == new_clock_segment:
            raise PipelineStateError(
                "new_clock_segment must differ from the current clock segment"
            )
        candidates = tuple(
            binding
            for binding in self._registry.usable_bindings
            if ResetScope.CLOCK_SEGMENT in binding.spec.reset_scopes
            and source_id in binding.spec.depends_on_sources
        )
        event = ResetEvent(
            scope=ResetScope.CLOCK_SEGMENT,
            reason="clock_rollback",
            source_id=source_id,
            session_id=self._current_session_id,
            clock_segment=new_clock_segment,
        )
        invoked = self._reset_bindings(candidates, event)
        self._clock_segments[source_id] = new_clock_segment
        return ResetResult(
            operation="reset_for_clock_rollback",
            scope=ResetScope.CLOCK_SEGMENT,
            invoked_modules=invoked,
            source_id=source_id,
            clock_segment=new_clock_segment,
        )

    # --------------------------------------------------------------- dispatch
    def _selected_bindings(
        self, task_name: str | None, scale: TimeScale
    ) -> tuple[ModuleBinding, ...]:
        if task_name is not None:
            task = self._task_specs.get(task_name)
            if task is None:
                raise TaskUnavailableError(task_name, ("<unknown task>",))
            selected = self._registry.select_task_bindings(task)
            if selected is None:
                diagnosis = build_diagnostics(self._config, self._registry).task(
                    task_name
                )
                raise TaskUnavailableError(task_name, diagnosis.missing_required)
        else:
            selected = self._registry.usable_bindings
        return tuple(binding for binding in selected if scale in binding.spec.time_scales)

    def _dispatch(
        self,
        scale: TimeScale,
        message: Mapping[str, Any],
        *,
        operation: str,
        task_name: str | None,
        reference_snapshot: Any = None,
        active_repetitions: tuple[RepetitionRecord, ...] = (),
    ) -> DispatchResult:
        selected = self._selected_bindings(task_name, scale)
        context = InvocationContext(
            scale=scale,
            operation=operation,
            task=task_name,
            session_id=message.get("session_id"),
            set_id=message.get("set_id"),
            rep_id=message.get("rep_id"),
            set_revision=message.get("set_revision"),
            reference_snapshot=reference_snapshot,
            active_repetitions=active_repetitions,
        )
        invoked: list[str] = []
        all_outputs: list[Mapping[str, Any]] = []
        for binding in selected:
            try:
                handler_message = copy.deepcopy(dict(message))
            except Exception as exc:
                raise ModuleExecutionError(
                    binding.spec.name, scale.value, f"message copy failed: {exc}"
                ) from exc
            try:
                raw_output = binding.handler(handler_message, context)
                outputs = _normalize_outputs(raw_output, binding.spec.name, scale)
            except (TimeScaleViolationError, ModuleExecutionError):
                raise
            except Exception as exc:
                raise ModuleExecutionError(
                    binding.spec.name,
                    scale.value,
                    f"{type(exc).__name__}: {exc}",
                ) from exc
            invoked.append(binding.spec.name)
            all_outputs.extend(outputs)
        if not invoked:
            return DispatchResult(
                operation=operation,
                status="no_handlers",
                reason="no eligible modules for this time scale or task",
            )
        return DispatchResult(
            operation=operation,
            status="processed",
            invoked_modules=tuple(invoked),
            outputs=tuple(all_outputs),
        )

    # ----------------------------------------------------------- public entries
    def process_stream(self, packet: Mapping[str, Any]) -> DispatchResult:
        """Dispatch one T1 stream packet to eligible T1 modules only."""

        message, reference_snapshot = _prepare_message(packet, TimeScale.T1)
        session_id = message["session_id"]
        token = (session_id, message["dedupe_key"])
        if token in self._seen_stream:
            return DispatchResult(
                operation="process_stream",
                status="duplicate",
                reason="duplicate dedupe_key within session",
            )

        self._activate_session(session_id)
        available_at = message["available_at_ms"]
        if self._latest_available_at_ms is None:
            self._latest_available_at_ms = available_at
        else:
            self._latest_available_at_ms = max(
                self._latest_available_at_ms, available_at
            )
        task_name = message.get("task")
        result = self._dispatch(
            TimeScale.T1,
            message,
            operation="process_stream",
            task_name=task_name,
            reference_snapshot=reference_snapshot,
        )
        self._seen_stream.add(token)
        return result

    def analyze_session(self, session: Mapping[str, Any]) -> DispatchResult:
        """Dispatch a completed-session review at T4 only.

        The canonical input is a formal v1.0.0 T4 runtime envelope.  For the
        convenience methods kept from A00-B1-R1, a mapping that supplies only
        allowed envelope fields and ``session_id`` is completed with neutral
        runtime defaults before A01 validates the result.  Unknown fields are
        rejected rather than silently passed through.
        """

        if not isinstance(session, Mapping):
            raise InvalidEnvelopeError("session must be a mapping")
        session_id = _nonempty_string(session.get("session_id"), "session_id")
        message = dict(session)
        message.setdefault("envelope_version", RUNTIME_ENVELOPE_VERSION)
        message.setdefault("kind", "session.analyze")
        message.setdefault("dedupe_key", f"analyze:{session_id}")
        message.setdefault("event_time_ms", 0.0)
        if "available_at_ms" not in message:
            event_hint = _finite_time_hint(message.get("event_time_ms"))
            candidates = [
                candidate
                for candidate in (event_hint, self._latest_available_at_ms)
                if candidate is not None
            ]
            message["available_at_ms"] = max(candidates) if candidates else 0.0
        message.setdefault("source_ids", [])
        message.setdefault("time_scale", TimeScale.T4.value)
        if "set_revision" not in message:
            candidate_set_id = message.get("set_id")
            latest_revision = (
                self._revisions.latest_revision(candidate_set_id)
                if isinstance(candidate_set_id, str)
                else None
            )
            message["set_revision"] = (
                latest_revision if latest_revision is not None else 0
            )
        message.setdefault("payload", {})
        message, reference_snapshot = _prepare_message(message, TimeScale.T4)
        self._activate_session(session_id)
        result = self._dispatch(
            TimeScale.T4,
            message,
            operation="analyze_session",
            task_name=message.get("task"),
            reference_snapshot=reference_snapshot,
        )
        return result

    def finalize_set(self, set_id: str) -> DispatchResult:
        """Dispatch the post-set T4 pass for the current runtime session."""

        _nonempty_string(set_id, "set_id")
        if self._current_session_id is None:
            raise PipelineStateError("finalize_set requires an active session")
        revision = self._revisions.latest_revision(set_id)
        message: dict[str, Any] = {
            "envelope_version": RUNTIME_ENVELOPE_VERSION,
            "kind": "set.finalize",
            "time_scale": TimeScale.T4.value,
            "session_id": self._current_session_id,
            "set_id": set_id,
            "rep_id": None,
            "set_revision": revision if revision is not None else 0,
            "dedupe_key": f"finalize:{self._current_session_id}:{set_id}",
            "event_time_ms": 0.0,
            "available_at_ms": (
                self._latest_available_at_ms
                if self._latest_available_at_ms is not None
                else 0.0
            ),
            "source_ids": [],
            "payload": {},
        }
        message, reference_snapshot = _prepare_message(message, TimeScale.T4)
        return self._dispatch(
            TimeScale.T4,
            message,
            operation="finalize_set",
            task_name=None,
            reference_snapshot=reference_snapshot,
        )

    # ------------------------------------------------------------- revisions
    def apply_revision(self, notice: Mapping[str, Any]) -> RevisionApplyResult:
        """Apply one complete A09-style notice and invalidate dependent cache rows.

        For A09-B4 ``RecomputeNotice`` values, pass ``notice.to_dict()`` (the
        full form with ``set_revision``/``affected_ids``).  The older
        ``revision``/``replaces``/``creates`` form remains accepted.
        """

        result = self._revisions.apply(
            notice, default_session_id=self._current_session_id
        )
        if result.status != "applied":
            return result
        invalidated = self._invalidate_derived(
            result.affected_rep_ids, result.set_id
        )
        return RevisionApplyResult(
            status=result.status,
            set_id=result.set_id,
            revision=result.revision,
            earliest_affected_ms=result.earliest_affected_ms,
            affected_rep_ids=result.affected_rep_ids,
            invalidated=invalidated,
        )

    def recompute_repetition(self, rep_id: str, revision: int) -> DispatchResult:
        """Invalidate affected derived rows and replay T4 consumers from current leaves.

        This is an explicit first-batch adapter between an A09 notice and replay.
        Once A01 freezes the revision event, the integration adapter will chain
        ``apply_revision`` into this call.  No past prompt record is modified.
        """

        _nonempty_string(rep_id, "rep_id")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            raise InvalidEnvelopeError("revision must be a non-negative integer")
        record = self._revisions.get(rep_id)
        latest = self._revisions.latest_revision(record.set_id)
        if latest is None:  # defensive; every record is created with a revision
            raise RevisionError("revision state is not initialised for this set")
        if revision > latest:
            raise RevisionOrderError(
                f"set {record.set_id!r}: requested revision {revision} is ahead of {latest}"
            )
        if revision < latest:
            return DispatchResult(
                operation="recompute_repetition",
                status="stale",
                reason=f"current revision is {latest}",
            )
        token = (rep_id, revision)
        if token in self._recomputed:
            return DispatchResult(
                operation="recompute_repetition",
                status="duplicate_recompute",
                reason="this repetition revision was already replayed",
            )

        affected = self._revisions.descendants(rep_id)
        self._invalidate_derived(affected, record.set_id)

        reset_event = ResetEvent(
            scope=ResetScope.REVISION,
            reason=f"recompute:{rep_id}@{revision}",
            session_id=record.session_id,
        )
        revision_scoped = tuple(
            binding
            for binding in self._registry.usable_bindings
            if ResetScope.REVISION in binding.spec.reset_scopes
        )
        self._reset_bindings(revision_scoped, reset_event)

        message: dict[str, Any] = {
            "envelope_version": RUNTIME_ENVELOPE_VERSION,
            "kind": "repetition.recompute",
            "time_scale": TimeScale.T4.value,
            "session_id": record.session_id,
            "set_id": record.set_id,
            "rep_id": rep_id,
            "set_revision": revision,
            "dedupe_key": f"recompute:{record.set_id}:{rep_id}:{revision}",
            "event_time_ms": record.start_ms,
            "available_at_ms": max(
                record.start_ms,
                self._latest_available_at_ms
                if self._latest_available_at_ms is not None
                else record.start_ms,
            ),
            "source_ids": list(record.source_ids),
            "payload": {
                "affected_rep_ids": list(affected),
                "earliest_affected_ms": record.start_ms,
            },
        }
        message, reference_snapshot = _prepare_message(message, TimeScale.T4)
        result = self._dispatch(
            TimeScale.T4,
            message,
            operation="recompute_repetition",
            task_name=None,
            reference_snapshot=reference_snapshot,
            active_repetitions=self._revisions.active(record.set_id),
        )
        self._recomputed.add(token)
        return result


def build_pipeline(
    config: (
        RuntimeConfig | Mapping[str, Any] | str | os.PathLike[str] | None
    ) = None,
    modules: Iterable[ModuleBinding] | None = None,
) -> Pipeline:
    """Build a pipeline from a runtime config and explicit module bindings.

    No automatic discovery is performed.  ``modules=None`` means an empty
    registry; the bootstrap config intentionally has no tasks and starts in a
    diagnostic ``empty`` state.  Missing required capabilities block the
    affected task but not independent tasks.  Malformed configuration,
    duplicate module names, unverifiable source files and dependency cycles
    raise typed errors during build.
    """

    resolved = ensure_runtime_config(config)
    bindings = tuple(modules or ())
    registry = Registry(bindings)
    return Pipeline(resolved, registry)
