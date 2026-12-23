"""Revision-notice ledger used by the first-batch scheduler.

A09 owns repetition identity, split decisions and counting.  This ledger is an
A00 *read model* of the notices it receives: it checks revision monotonicity,
keeps the supersession tree, finds descendants for invalidation, and exposes
the active leaves for dependency replay.  It never decides that a split is
valid in the domain sense.
"""

from __future__ import annotations

import copy
import json
import math
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

from .errors import RevisionError, RevisionOrderError, UnknownRepetitionError
from .models import RepetitionRecord, RevisionApplyResult


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RevisionError(f"{label} must be a finite number")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise RevisionError(f"{label} must be a finite number")
    return numeric


def _string_list(value: Any, label: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise RevisionError(f"{label} must be a list of strings")
    output: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise RevisionError(f"{label}[{index}] must be a non-empty string")
        output.append(item)
    if len(set(output)) != len(output):
        raise RevisionError(f"{label} contains duplicates")
    return tuple(output)


class RevisionLedger:
    """Validated revision notices plus the active/superseded read view."""

    def __init__(self) -> None:
        self._seen: dict[str, str] = {}
        self._set_revision: dict[str, int] = {}
        self._records: dict[str, RepetitionRecord] = {}
        self._by_set: dict[str, set[str]] = defaultdict(set)
        self._children: dict[str, tuple[str, ...]] = {}

    # ------------------------------------------------------------------ views
    def latest_revision(self, set_id: str) -> int | None:
        return self._set_revision.get(set_id)

    def get(self, rep_id: str) -> RepetitionRecord:
        try:
            return self._records[rep_id]
        except KeyError as exc:
            raise UnknownRepetitionError(f"unknown repetition id: {rep_id!r}") from exc

    def contains(self, rep_id: str) -> bool:
        return rep_id in self._records

    def active(self, set_id: str | None = None) -> tuple[RepetitionRecord, ...]:
        """Active leaves sorted by interval start then id (read-only view)."""

        if set_id is None:
            records = (r for r in self._records.values() if r.active)
        else:
            records = (
                self._records[rep_id]
                for rep_id in self._by_set.get(set_id, set())
                if self._records[rep_id].active
            )
        return tuple(sorted(records, key=lambda r: (r.start_ms, r.rep_id)))

    def descendants(self, rep_id: str) -> tuple[str, ...]:
        """Return the node and all nodes that replaced it, transitively."""

        if rep_id not in self._records:
            raise UnknownRepetitionError(f"unknown repetition id: {rep_id!r}")
        result: set[str] = set()
        pending = [rep_id]
        while pending:
            current = pending.pop()
            if current in result:
                continue
            result.add(current)
            pending.extend(self._children.get(current, ()))
        return tuple(sorted(result))

    # ---------------------------------------------------------------- mutation
    def apply(
        self,
        notice: Mapping[str, Any],
        *,
        default_session_id: str | None = None,
    ) -> RevisionApplyResult:
        """Apply one complete revision notice atomically.

        The adapter accepts both the original A00-B1-R2 shape
        (``revision``, ``replaces``, ``creates``) and the richer
        ``RecomputeNotice.to_dict()`` shape from A09-B4 (``set_revision``,
        ``affected_ids``, optional empty ``creates``).  ``replaces`` may name a
        retracted (inactive, childless) leaf for a late-evidence split, and a
        pure same-id content revision may carry ``affected_ids`` with both
        ``replaces`` and ``creates`` empty.  In those cases the read model only
        moves the set generation / invalidates the ids; A09 still owns the
        authoritative changed boundaries.
        """

        if not isinstance(notice, Mapping):
            raise RevisionError("revision notice must be a mapping")
        raw = copy.deepcopy(dict(notice))
        notice_id = raw.get("notice_id")
        if not isinstance(notice_id, str) or not notice_id.strip():
            raise RevisionError("notice_id must be a non-empty string")
        fingerprint = self._fingerprint(raw, notice_id)
        if notice_id in self._seen:
            if self._seen[notice_id] == fingerprint:
                return RevisionApplyResult(
                    status="duplicate",
                    set_id=str(raw.get("set_id", "")),
                    revision=self._notice_revision(raw),
                )
            raise RevisionError(f"notice_id {notice_id!r} was reused with different content")

        set_id = raw.get("set_id")
        if not isinstance(set_id, str) or not set_id.strip():
            raise RevisionError("set_id must be a non-empty string")
        revision = self._notice_revision(raw)
        replaces = _string_list(raw.get("replaces"), "replaces")
        affected_ids = _string_list(raw.get("affected_ids"), "affected_ids")
        raw_creates = raw.get("creates", [])
        if not isinstance(raw_creates, (list, tuple)):
            raise RevisionError("creates must be a list")
        if not raw_creates and not replaces and not affected_ids:
            raise RevisionError(
                "revision notice has no creates, replaces or affected_ids"
            )

        current = self._set_revision.get(set_id, -1)
        if revision <= current:
            return RevisionApplyResult(
                status="stale",
                set_id=set_id,
                revision=revision,
            )
        if revision != current + 1:
            raise RevisionOrderError(
                f"set {set_id!r}: expected revision {current + 1}, got {revision}"
            )

        replaced_records: list[RepetitionRecord] = []
        for rep_id in replaces:
            record = self._records.get(rep_id)
            if record is None:
                raise RevisionError(f"replaces references unknown rep_id {rep_id!r}")
            if record.set_id != set_id:
                raise RevisionError(
                    f"replaces references {rep_id!r} from set {record.set_id!r}"
                )
            if not record.active and record.replaced_by:
                raise RevisionError(
                    f"cannot replace already superseded repetition {rep_id!r}"
                )
            replaced_records.append(record)

        notice_session = raw.get("session_id")
        if notice_session is not None and (
            not isinstance(notice_session, str) or not notice_session.strip()
        ):
            raise RevisionError("session_id must be a non-empty string when supplied")
        if notice_session is None:
            sessions = {record.session_id for record in replaced_records}
            if len(sessions) == 1:
                notice_session = next(iter(sessions))
            elif default_session_id is not None:
                notice_session = default_session_id
        if not notice_session:
            raise RevisionError("session_id is required for an initial revision notice")

        if replaced_records and any(
            record.session_id != notice_session for record in replaced_records
        ):
            raise RevisionError("revision notice mixes session ids")

        created: list[RepetitionRecord] = []
        for index, item in enumerate(raw_creates):
            created.append(
                self._new_record(
                    item,
                    index=index,
                    set_id=set_id,
                    revision=revision,
                    session_id=notice_session,
                )
            )
        new_ids = [record.rep_id for record in created]
        if len(set(new_ids)) != len(new_ids):
            raise RevisionError("created rep_id values must be unique")
        for new_id in new_ids:
            if new_id in self._records:
                raise RevisionError(f"created rep_id already exists: {new_id!r}")
        for affected_id in affected_ids:
            if affected_id in replaces or affected_id in new_ids:
                continue
            record = self._records.get(affected_id)
            if record is None:
                # A09 may report an intermediate leaf that existed and was
                # split inside the same ingest call.  Such an id never became
                # part of this read model's active view, but is still a valid
                # invalidation target for downstream derived rows.
                continue
            if record.set_id != set_id:
                raise RevisionError(
                    f"affected_ids references {affected_id!r} from set {record.set_id!r}"
                )
        if not replaces and revision == 0 and current == -1 and set_id in self._by_set:
            # An existing set cannot be re-initialised at revision zero.
            raise RevisionError(f"set {set_id!r} is already initialised")

        earliest = raw.get("earliest_affected_ms")
        if earliest is not None:
            earliest_ms = _finite_number(earliest, "earliest_affected_ms")
        elif replaced_records:
            earliest_ms = min(record.start_ms for record in replaced_records)
        elif created:
            earliest_ms = min(record.start_ms for record in created)
        else:
            earliest_ms = min(
                self._records[affected_id].start_ms
                for affected_id in affected_ids
                if affected_id in self._records
            )

        # All validation passed; mutate atomically below.
        for record in replaced_records:
            self._records[record.rep_id] = RepetitionRecord(
                rep_id=record.rep_id,
                set_id=record.set_id,
                session_id=record.session_id,
                revision=record.revision,
                start_ms=record.start_ms,
                end_ms=record.end_ms,
                active=False,
                replaced_by=tuple(new_ids),
                source_ids=record.source_ids,
            )
            self._children[record.rep_id] = tuple(new_ids)
        for record in created:
            self._records[record.rep_id] = record
            self._by_set[set_id].add(record.rep_id)
        self._set_revision[set_id] = revision
        self._seen[notice_id] = fingerprint
        affected = tuple(
            sorted(set(replaces) | set(new_ids) | set(affected_ids))
        )
        return RevisionApplyResult(
            status="applied",
            set_id=set_id,
            revision=revision,
            earliest_affected_ms=earliest_ms,
            affected_rep_ids=affected,
        )

    # --------------------------------------------------------------- internals
    @classmethod
    def _notice_revision(cls, raw: Mapping[str, Any]) -> int:
        """Accept ``revision`` (A00-B1) or ``set_revision`` (A09-B4 notice)."""

        if "revision" in raw and "set_revision" in raw:
            from_revision = cls._coerce_revision(raw.get("revision"))
            from_set_revision = cls._coerce_revision(raw.get("set_revision"))
            if from_revision != from_set_revision:
                raise RevisionError("revision and set_revision disagree")
            return from_revision
        revision = raw.get("revision", raw.get("set_revision"))
        return cls._coerce_revision(revision)

    @staticmethod
    def _coerce_revision(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise RevisionError("revision must be a non-negative integer")
        return value

    @staticmethod
    def _fingerprint(raw: Mapping[str, Any], notice_id: str) -> str:
        try:
            return json.dumps(
                raw,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
                default=str,
            )
        except (TypeError, ValueError) as exc:
            raise RevisionError(
                f"revision notice {notice_id!r} is not JSON-serialisable"
            ) from exc

    @staticmethod
    def _new_record(
        item: Any,
        *,
        index: int,
        set_id: str,
        revision: int,
        session_id: str,
    ) -> RepetitionRecord:
        if not isinstance(item, Mapping):
            raise RevisionError(f"creates[{index}] must be an object")
        rep_id = item.get("rep_id")
        if not isinstance(rep_id, str) or not rep_id.strip():
            raise RevisionError(f"creates[{index}].rep_id must be a non-empty string")
        start_ms = _finite_number(item.get("start_ms"), f"creates[{index}].start_ms")
        end_ms = _finite_number(item.get("end_ms"), f"creates[{index}].end_ms")
        if start_ms >= end_ms:
            raise RevisionError(f"creates[{index}] must have start_ms < end_ms")
        source_ids = _string_list(item.get("source_ids"), f"creates[{index}].source_ids")
        record_session = item.get("session_id", session_id)
        if not isinstance(record_session, str) or not record_session.strip():
            raise RevisionError(f"creates[{index}].session_id must be a non-empty string")
        if record_session != session_id:
            raise RevisionError("created repetition session differs from notice session")
        return RepetitionRecord(
            rep_id=rep_id,
            set_id=set_id,
            session_id=session_id,
            revision=revision,
            start_ms=start_ms,
            end_ms=end_ms,
            active=True,
            source_ids=source_ids,
        )
