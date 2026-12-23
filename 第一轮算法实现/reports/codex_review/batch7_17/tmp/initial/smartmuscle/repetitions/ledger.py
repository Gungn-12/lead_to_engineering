"""A09 repetition ledger: the single owner of repetition identity and counting.

Public entry names (A01-frozen): ``ingest_candidates``, ``resolve_pending``,
``active_reps``.  They are exposed both as methods of :class:`RepetitionLedger`
(the preferred, isolated state owner) and as module-level functions operating
on one process-local default ledger.

The ledger is *re-derived* from the full observation/evidence store on every
change (deterministic, order independent).  Old versions of every event id
stay in ``history_events()``; changes become new revisions plus one atomic
``RecomputeNotice`` per operation.

State ownership: A09 (this ledger instance).  Reset: ``start_session`` /
``start_set`` clear all state; ``reset_stream`` keeps confirmed leaves and
refuses only still-pending leaves (and restarts the watermark monotonicity
baseline for the new continuity).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Any, Iterable, Mapping, Sequence

from .config import RepetitionConfig
from .errors import (
    CandidateInputError,
    CandidateOriginConflict,
    CandidateRevisionConflict,
    CandidateRevisionOrderError,
    EvidenceConflictError,
    SessionMismatchError,
    WatermarkInputError,
    WatermarkOrderError,
)
from .evidence import NormalizedEvidence, normalize_evidence
from .grouping import (
    CandidateCluster,
    collapse_copies,
    cluster_observations,
    normalize_candidate,
    sanitize_id_token,
)
from .models import (
    ActiveRepsView,
    AlternatingRelation,
    BilateralGroup,
    CountSummary,
    HandoffRecord,
    LedgerResult,
    RepetitionEvent,
    ReplacementRecord,
    RecomputeNotice,
    SourceObservation,
)
from .splitting import (
    DEPLOYMENT_BRANCH,
    GATE_ALLOW,
    GATE_PENDING,
    GATE_TOP_HOLD,
    Gap,
    evaluate_gap_gate,
    evidence_matches_gap,
    flex_gaps_from_intervals,
    historical_split_interval,
)

NON_TARGET_KINDS = frozenset({"non_target", "non_target_motion", "non_target_activity"})
_FREEZE_FLAGS = ("t2_freeze_single_rep_prompt", "t2_freeze_reference_update")


# --------------------------------------------------------------------------
# internal plan/version data
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class _Plan:
    prototype: RepetitionEvent
    visibility_ms: float


@dataclass(frozen=True)
class _StoredCandidate:
    observation: SourceObservation
    digest: str


@dataclass(frozen=True)
class _StoredEvidence:
    evidence: NormalizedEvidence
    digest: str


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def _sha1(value: Any) -> str:
    return hashlib.sha1(_canonical(value).encode("utf-8")).hexdigest()


def _bilateral_group_key(group_event_id: str) -> str:
    """Canonical BilateralGroup.id used identically by precheck and rebuild."""

    return f"bil-{sanitize_id_token(group_event_id)}"


def _group_identity_aliases(group_event_id: str) -> frozenset[str]:
    """All names under which one pairing group identity can be stored.

    Synchronous groups are stored under ``bil-<sanitized token>`` and keep
    their raw ``group_event_id``; alternating relations are stored under the
    raw ``group_event_id``.  Prechecking these aliases catches raw equality,
    sanitize collisions and a raw key equal to the other type's storage key.
    """

    token = sanitize_id_token(group_event_id)
    return frozenset((group_event_id, token, f"bil-{token}"))


def _content_key(event: RepetitionEvent) -> tuple[Any, ...]:
    """Fields that define a version's content (timestamps/revision excluded)."""

    return (
        event.start_ms,
        event.end_ms,
        event.side,
        event.status,
        event.countable,
        event.count_class,
        event.reason,
        event.source_ids,
        event.candidate_ids,
        event.evidence_ids,
        event.start_uncertainty_ms,
        event.end_uncertainty_ms,
        event.supersedes,
        event.replaced_by,
        event.split_from,
        event.rest_intervals,
        event.split_branch,
        event.split_decision,
        event.flags,
        event.handoff,
    )


def _max_optional(values: Iterable[float | None]) -> float | None:
    present = [float(value) for value in values if value is not None]
    return max(present) if present else None


def _receipt_payload(evidence: NormalizedEvidence) -> Mapping[str, Any]:
    if evidence.payload:
        return evidence.payload
    return evidence.raw


class RepetitionLedger:
    """Stateful A09 owner: candidate ingest, split arbitration, unified counting."""

    def __init__(
        self,
        *,
        session_id: str = "sess-a09",
        set_id: str = "set-a09",
        config: RepetitionConfig | None = None,
        branch: str | None = None,
    ) -> None:
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id must be a non-empty string")
        if not isinstance(set_id, str) or not set_id:
            raise ValueError("set_id must be a non-empty string")
        base = config if config is not None else RepetitionConfig()
        if branch is not None:
            base = base.with_branch(branch)
        self.config = base
        self.session_id = session_id
        self.set_id = set_id
        self._reset_state()

    # ------------------------------------------------------------------ state
    def _reset_state(self) -> None:
        self._candidates: dict[str, _StoredCandidate] = {}
        self._evidence: dict[str, _StoredEvidence] = {}
        self._copy_index: dict[tuple[Any, ...], str] = {}
        self._refusals: dict[str, dict[str, Any]] = {}
        self._versions: dict[str, list[RepetitionEvent]] = defaultdict(list)
        self._leaf_latest: dict[str, RepetitionEvent] = {}
        self._groups: dict[str, BilateralGroup] = {}
        self._alternating_relations: dict[str, AlternatingRelation] = {}
        self._superseded_receipt_ids: set[str] = set()
        self._superseded_groups: list[BilateralGroup] = []
        self._superseded_alternating: list[AlternatingRelation] = []
        self._replacements: list[ReplacementRecord] = []
        self._replacement_ids: set[str] = set()
        self._notices: list[RecomputeNotice] = []
        self._handoffs: dict[str, HandoffRecord] = {}
        self._receipt_results: dict[str, dict[str, Any]] = {}
        self._watermark_ms: float | None = None
        self._continuity_id: str | None = None
        self._clock_ms: float = 0.0
        self._set_revision_counter: int = -1
        self._finalized: bool = False
        self._op_count: int = 0

    # ------------------------------------------------------------------ reset
    def start_session(self, session_id: str, set_id: str | None = None) -> ActiveRepsView:
        """Switch session: drop the old session's A09 state entirely."""

        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id must be a non-empty string")
        self.session_id = session_id
        if set_id is not None:
            if not isinstance(set_id, str) or not set_id:
                raise ValueError("set_id must be a non-empty string")
            self.set_id = set_id
        self._reset_state()
        return self.snapshot()

    def reset(self) -> ActiveRepsView:
        """Clear every A09 state item for the current session/set."""

        self._reset_state()
        return self.snapshot()

    def start_set(self, set_id: str) -> ActiveRepsView:
        """Switch set inside the same session: reset per-set A09 state."""

        if not isinstance(set_id, str) or not set_id:
            raise ValueError("set_id must be a non-empty string")
        self.set_id = set_id
        self._reset_state()
        return self.snapshot()

    def reset_stream(self, reason: str = "stream_lost", *, stream_ids: Sequence[str] | None = None) -> LedgerResult:
        """Interruption reset: refuse open pending leaves, keep confirmed leaves.

        The watermark monotonicity baseline restarts (a new continuity may
        start lower).  Accepted candidate/evidence identities stay in the
        dedupe store so a replay after reset never double counts.
        """

        if not isinstance(reason, str) or not reason:
            raise ValueError("reset reason must be a non-empty string")
        wanted = set(stream_ids) if stream_ids is not None else None
        refused: list[str] = []
        for event_id, event in list(self._leaf_latest.items()):
            if event.status != "provisional" or event.count_class != "pending":
                continue
            if wanted is not None:
                tokens = set(event.source_ids) | set(event.evidence_ids) | set(event.candidate_ids)
                if not (tokens & wanted):
                    continue
            self._refusals[event_id] = {
                "fingerprint": self._pending_fingerprint_from_event(event),
                "reason": f"stream_reset:{reason}",
                "watermark_ms": self._watermark_ms,
            }
            refused.append(event_id)
        self._watermark_ms = None
        self._continuity_id = None
        self._finalized = False
        change = self._rebuild("stream_reset")
        return self._result("stream_reset", change, refused_event_ids=tuple(refused))

    # --------------------------------------------------------------- ingestion
    def ingest_candidates(
        self,
        main: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
        flex: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
        vision: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
        evidence: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
    ) -> LedgerResult:
        """Ingest candidate lists (+evidence) and return the ledger delta.

        ``main``: main-path activity candidates; ``flex``: FLEX activity
        candidates used ONLY as gap helpers; ``vision``: A13-style visual
        repetition candidates (reserved slot, fifth batch); ``evidence``:
        A04 FlexEvidence dicts, direction round trip evidence, visual
        evidence and A15 ``bilateral_relation_receipt`` evidence.

        All inputs are mappings (A01 contract records or A08 internal dict
        shapes).  Non-mutating on the inputs; repeated identical messages are
        idempotent.  Returns :class:`LedgerResult` (session ms throughout).
        """

        accepted_candidates: list[str] = []
        duplicate_candidates: list[str] = []
        accepted_evidence: list[str] = []
        duplicate_evidence: list[str] = []

        for origin, values in (("main", main), ("flex", flex), ("vision", vision)):
            for raw in _as_items(values):
                observation = normalize_candidate(raw, origin=origin)
                self._check_session(
                    raw.get("session_id") if isinstance(raw, Mapping) else None, "candidate"
                )
                stored = self._candidates.get(observation.candidate_id)
                if stored is not None:
                    if observation.revision < stored.observation.revision:
                        raise CandidateRevisionOrderError(
                            f"candidate {observation.candidate_id!r}: revision {observation.revision} < accepted "
                            f"{stored.observation.revision}"
                        )
                    if observation.revision == stored.observation.revision:
                        if observation.raw_digest != stored.digest:
                            raise CandidateRevisionConflict(
                                f"candidate {observation.candidate_id!r} revision {observation.revision} "
                                "was replayed with a different payload"
                            )
                        if stored.observation.origin != origin:
                            raise CandidateOriginConflict(
                                f"candidate {observation.candidate_id!r} replayed through origin {origin!r}"
                            )
                        duplicate_candidates.append(observation.candidate_id)
                        continue
                # newer revision or first arrival
                self._candidates[observation.candidate_id] = _StoredCandidate(observation, observation.raw_digest)
                ckey = (
                    observation.source_key,
                    observation.side,
                    observation.kind,
                    round(observation.start_ms, 6),
                    round(observation.end_ms, 6),
                )
                owner = self._copy_index.get(ckey)
                if owner is not None and owner != observation.candidate_id:
                    duplicate_candidates.append(observation.candidate_id)
                else:
                    accepted_candidates.append(observation.candidate_id)
                    self._copy_index.setdefault(ckey, observation.candidate_id)
                self._clock_ms = max(self._clock_ms, observation.available_at_ms, observation.end_ms)

        for raw in _as_items(evidence):
            if not isinstance(raw, Mapping):
                raise CandidateInputError("evidence item must be a mapping")
            raw_session = raw.get("session_id")
            if raw_session is None and isinstance(raw.get("evidence"), Mapping):
                raw_session = raw["evidence"].get("session_id")
            self._check_session(raw_session, "evidence")
            normalized = normalize_evidence(raw)
            digest = _sha1(raw)
            stored_evidence = self._evidence.get(normalized.evidence_id)
            if stored_evidence is not None:
                if stored_evidence.digest == digest:
                    duplicate_evidence.append(normalized.evidence_id)
                    continue
                raise EvidenceConflictError(
                    f"evidence id {normalized.evidence_id!r} was replayed with different content"
                )
            self._evidence[normalized.evidence_id] = _StoredEvidence(normalized, digest)
            accepted_evidence.append(normalized.evidence_id)
            self._clock_ms = max(self._clock_ms, normalized.available_at_ms, normalized.event_time_ms)

        change = self._rebuild("ingest")
        return self._result(
            "ingest",
            change,
            accepted_candidate_ids=tuple(accepted_candidates),
            duplicate_candidate_ids=tuple(duplicate_candidates),
            accepted_evidence_ids=tuple(accepted_evidence),
            duplicate_evidence_ids=tuple(duplicate_evidence),
        )

    def ingest_pairing_receipts(
        self,
        receipts: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
        *,
        replace_existing: bool = False,
    ) -> LedgerResult:
        """A15 bilateral receipts: append/idempotent replay, or T4 full replan.

        ``replace_existing=False`` (default) is the sixth-batch append path:
        identical as ``ingest_candidates(evidence=receipts)``.  With
        ``replace_existing=True`` the call is the atomic T4 pairing replan:
        ``receipts`` is the complete current finalized receipt snapshot and
        old active receipts not in it are superseded (see
        ``replan_pairing_receipts``).
        """

        if replace_existing:
            return self.replan_pairing_receipts(receipts)
        return self.ingest_candidates(evidence=receipts)

    def _invalid_snapshot_reason(
        self, prepared: Sequence[tuple[NormalizedEvidence, str]]
    ) -> str | None:
        """Why an incoming full snapshot is stale/inconsistent (None = valid).

        Paired receipts in a COMPLETE snapshot must reference the current
        active countable leaves, matching sides and declared revisions.  A
        snapshot built from an older leaf revision is stale and must not
        retire the current valid pair.  Member-bearing unpaired receipts are
        validated against the same current leaf identity, side and declared
        revision; memberless withdrawal/empty-pair traces still pass.
        """

        active_leaves = {
            event_id: event
            for event_id, event in self._leaf_latest.items()
            if event.status in ("confirmed", "provisional")
        }
        seen_members: set[str] = set()
        unpaired_members: set[str] = set()
        seen_receipt_ids: set[str] = set()
        for normalized, _digest in prepared:
            if normalized.evidence_id in seen_receipt_ids:
                continue  # identical receipt repeated in the snapshot is benign
            seen_receipt_ids.add(normalized.evidence_id)
            payload = _receipt_payload(normalized)
            member_ids_raw = payload.get("member_ids")
            if not isinstance(member_ids_raw, (list, tuple)):
                return "invalid_pairing_snapshot_member_ids"
            member_ids = [str(item) for item in member_ids_raw]
            declared = (
                payload.get("pairing_status") or payload.get("status") or payload.get("result")
            )
            if declared in ("unpaired", "empty", "empty_pair"):
                reason = self._invalid_unpaired_snapshot_reason(
                    payload, member_ids, active_leaves
                )
                if reason is not None:
                    return reason
                unpaired_members.update(member_ids)
                continue
            if len(member_ids) < 2:
                if declared == "paired":
                    # A receipt declared paired but carrying one member is an
                    # invalid full snapshot: reject it atomically, not as an
                    # unpaired withdrawal.
                    return "invalid_pairing_snapshot_paired_requires_two_members"
                # Legacy unpaired receipt without pairing_status: if it names
                # a member (including the single-member A15 shape), it must
                # still pass the same current-leaf identity/side/revision
                # validation instead of skipping as a withdrawal trace.
                reason = self._invalid_unpaired_snapshot_reason(
                    payload, member_ids, active_leaves
                )
                if reason is not None:
                    return reason
                unpaired_members.update(member_ids)
                continue
            if len(member_ids) != 2 or len(set(member_ids)) != 2:
                return "invalid_pairing_snapshot_member_ids"
            group_event_id = payload.get("group_event_id")
            if not isinstance(group_event_id, str) or not group_event_id:
                return "invalid_pairing_snapshot_missing_group_event_id"
            role = payload.get("role", "bilateral_parent")
            if role != "bilateral_parent":
                return "invalid_pairing_snapshot_role"
            roles = payload.get("member_roles")
            if (
                not isinstance(roles, Mapping)
                or set(str(key) for key in roles) != set(member_ids)
                or sorted(str(value) for value in roles.values()) != ["left", "right"]
            ):
                return "invalid_pairing_snapshot_member_roles"
            for member_id in member_ids:
                leaf = active_leaves.get(member_id)
                if leaf is None:
                    return "stale_pairing_snapshot_member_not_active_leaf"
                if not leaf.countable:
                    return "stale_pairing_snapshot_member_not_countable_leaf"
                if leaf.side != str(roles[member_id]):
                    return "stale_pairing_snapshot_member_side_mismatch"
            for side_id_key, side_rev_key in (
                ("left_id", "left_revision"),
                ("right_id", "right_revision"),
            ):
                member_id = payload.get(side_id_key)
                declared_rev = payload.get(side_rev_key)
                if side_id_key not in payload and side_rev_key not in payload:
                    continue  # legacy synthetic fixture: id-only validation retained
                if not isinstance(member_id, str) or member_id not in active_leaves:
                    return "invalid_pairing_snapshot_member_identity"
                if isinstance(declared_rev, bool) or not isinstance(declared_rev, int):
                    return "invalid_pairing_snapshot_member_revision_type"
                if active_leaves[member_id].revision != declared_rev:
                    return "stale_pairing_snapshot_member_revision_mismatch"
            if seen_members & set(member_ids):
                return "invalid_pairing_snapshot_member_reused"
            seen_members.update(member_ids)
        if seen_members & unpaired_members:
            # One member cannot simultaneously be paired/grouped and
            # independently unpaired in the same complete snapshot.  The check
            # is after collection, so traversal/evidence-id order is irrelevant.
            return "invalid_pairing_snapshot_member_paired_unpaired_conflict"
        return None

    def _invalid_unpaired_snapshot_reason(
        self,
        payload: Mapping[str, Any],
        member_ids: Sequence[str],
        active_leaves: Mapping[str, RepetitionEvent],
    ) -> str | None:
        """Validate a member-bearing unpaired receipt against current leaves.

        A full replacement snapshot must not let a stale unpaired receipt
        (for example an old snapshot that remembers L1's rev1) withdraw a
        currently valid group.  Empty/memberless withdrawal traces stay legal;
        a receipt with a member must match the active leaf identity, its
        declared side/roles and its integer revision.  Missing or non-contract
        types are rejected, never coerced (bool is not an int revision).
        """

        if not member_ids:
            # A truly memberless withdrawal/empty trace is legal only when no
            # OTHER member-declaration field still points to a member.  An empty
            # member_ids list must not erase a still-present member_roles entry,
            # side or side_revision (source_ids is provenance, not a claim).
            roles = payload.get("member_roles")
            if roles is not None and not isinstance(roles, Mapping):
                return "invalid_pairing_snapshot_unpaired_member_roles_type"
            if roles:
                return "invalid_pairing_snapshot_unpaired_empty_member_declaration_conflict"
            for declaration_key in (
                "side",
                "side_revision",
                "left_id",
                "left_revision",
                "right_id",
                "right_revision",
            ):
                if payload.get(declaration_key) is not None:
                    return "invalid_pairing_snapshot_unpaired_empty_member_declaration_conflict"
            return None
        if len(member_ids) != 1:
            return "invalid_pairing_snapshot_unpaired_declaration_conflict"
        member_id = member_ids[0]
        leaf = active_leaves.get(member_id)
        if leaf is None:
            return "invalid_pairing_snapshot_unpaired_member_not_active_leaf"
        if not leaf.countable:
            return "invalid_pairing_snapshot_unpaired_member_not_countable_leaf"
        if "side" not in payload:
            return "invalid_pairing_snapshot_unpaired_missing_side"
        side = payload.get("side")
        if not isinstance(side, str):
            return "invalid_pairing_snapshot_unpaired_side_type"
        if side != leaf.side:
            return "invalid_pairing_snapshot_unpaired_member_side_mismatch"
        roles = payload.get("member_roles")
        if not isinstance(roles, Mapping):
            return "invalid_pairing_snapshot_unpaired_missing_member_roles"
        if set(str(key) for key in roles) != {member_id}:
            return "invalid_pairing_snapshot_unpaired_member_roles_mismatch"
        role = roles.get(member_id)
        if not isinstance(role, str) or role != side:
            return "invalid_pairing_snapshot_unpaired_member_roles_mismatch"
        if "side_revision" not in payload:
            return "invalid_pairing_snapshot_unpaired_missing_side_revision"
        side_revision = payload.get("side_revision")
        if isinstance(side_revision, bool) or not isinstance(side_revision, int):
            return "invalid_pairing_snapshot_unpaired_side_revision_type"
        if side_revision != leaf.revision:
            return "stale_pairing_snapshot_unpaired_member_revision_mismatch"
        return None

    def _snapshot_group_conflict_reason(
        self, prepared: Sequence[tuple[NormalizedEvidence, str]]
    ) -> str | None:
        """Precheck one snapshot's cross-mode group identity before any write.

        Runs after ``_invalid_snapshot_reason`` and before any evidence/state
        mutation.  Group identity is unified across synchronous bilateral
        groups and alternating relations: raw ``group_event_id`` equality,
        ``sanitize_id_token`` collisions and the actual storage aliases
        (``bil-<sanitized token>`` vs raw alternating key) all count as the
        same group identity.  A cross-mode identity reuse is always a
        conflict (no "first by evidence_id wins").  Same-mode exact duplicates
        keep their previous idempotent-duplicate semantics.
        """

        unique: dict[str, NormalizedEvidence] = {}
        for normalized, _digest in prepared:
            unique.setdefault(normalized.evidence_id, normalized)
        accepted: list[dict[str, Any]] = []
        used_aliases: set[str] = set()
        members_seen: set[str] = set()
        for evidence_id in sorted(unique):
            payload = _receipt_payload(unique[evidence_id])
            member_ids = [str(item) for item in payload["member_ids"]]
            declared = (
                payload.get("pairing_status") or payload.get("status") or payload.get("result")
            )
            if len(member_ids) < 2 or declared in ("unpaired", "empty", "empty_pair"):
                continue
            roles = {str(key): str(value) for key, value in payload["member_roles"].items()}
            ordered_members = tuple(
                sorted(member_ids, key=lambda member_id: (roles[member_id] != "left", member_id))
            )
            ordered_roles = tuple((member_id, roles[member_id]) for member_id in ordered_members)
            pairing_version = payload.get("pairing_version")
            if not isinstance(pairing_version, str):
                pairing_version = None
            mode_raw = payload.get("mode")
            mode = mode_raw.lower() if isinstance(mode_raw, str) and mode_raw else "synchronous"
            suggestion = payload.get("summary_suggestion")
            keep_side_counts = isinstance(suggestion, str) and "keep_side_counts" in suggestion
            group_event_id = payload["group_event_id"]
            mode_class = "alternating" if (mode == "alternating" or keep_side_counts) else "synchronous"
            if mode_class == "alternating":
                identity = group_event_id
                signature: tuple[Any, ...] = (
                    "alternating",
                    ordered_members,
                    ordered_roles,
                    pairing_version,
                )
            else:
                identity = _bilateral_group_key(group_event_id)
                signature = ("synchronous", ordered_members, ordered_roles)

            same_identity = [
                record
                for record in accepted
                if record["mode"] == mode_class and record["identity"] == identity
            ]
            if same_identity:
                if same_identity[0]["signature"] == signature:
                    continue  # idempotent same-mode duplicate
                return "group_event_id_conflict"

            aliases = _group_identity_aliases(group_event_id)
            if used_aliases.intersection(aliases):
                # Raw equality, sanitize collision or storage-key alias across
                # sync/alternate (or any other different rebuilt identity).
                return "group_event_id_conflict"
            if mode_class == "synchronous":
                if any(member_id in members_seen for member_id in member_ids):
                    return "member_already_grouped"
                members_seen.update(member_ids)
            accepted.append({"mode": mode_class, "identity": identity, "signature": signature})
            used_aliases.update(aliases)
        return None

    def replan_pairing_receipts(
        self, receipts: Iterable[Mapping[str, Any]] | Mapping[str, Any] = ()
    ) -> LedgerResult:
        """T4: atomically replace the current A15 pairing receipt snapshot.

        A15's ``CoordinationLedger.snapshot().finalized_receipts`` is the
        complete current receipt set after a revision.  Passing that snapshot
        here (after the revised member leaf itself has been delivered through
        ``ingest_candidates``) does all-or-nothing:

        * validates every incoming receipt (and evidence-id conflicts) before
          touching state;
        * retires all previously-active pairing receipts not in the snapshot
          (the old evidence records stay in the store for audit);
        * rebuilds groups/alternating relations from the new active set;
        * appends superseded ``BilateralGroup`` versions to history;
        * emits one ``RecomputeNotice(reason="pairing_replan")`` whose
          ``earliest_affected_ms`` and ``affected_ids`` cover old and new
          relation members (when the relation set actually changed).

        Passing the same snapshot repeatedly is idempotent (no new group, no
        new notice).  An empty snapshot clears active pairing without touching
        leaf counts (all leaves then count independently).
        """

        items = _as_items(receipts)

        # ---- phase 1: validate everything BEFORE any mutation (atomic) ----
        prepared: list[tuple[NormalizedEvidence, str]] = []
        local_digests: dict[str, str] = {}
        for raw in items:
            if not isinstance(raw, Mapping):
                raise CandidateInputError("pairing receipt must be a mapping")
            raw_session = raw.get("session_id")
            if raw_session is None and isinstance(raw.get("evidence"), Mapping):
                raw_session = raw["evidence"].get("session_id")
            self._check_session(raw_session, "evidence")
            normalized = normalize_evidence(raw)
            if normalized.kind != "bilateral_relation_receipt":
                raise CandidateInputError(
                    "replan_pairing_receipts accepts only bilateral_relation_receipt evidence"
                )
            digest = _sha1(raw)
            previous_digest = local_digests.get(normalized.evidence_id)
            if previous_digest is not None and previous_digest != digest:
                raise EvidenceConflictError(
                    f"evidence id {normalized.evidence_id!r} appears twice with different content"
                )
            local_digests[normalized.evidence_id] = digest
            existing = self._evidence.get(normalized.evidence_id)
            if existing is not None and existing.digest != digest:
                raise EvidenceConflictError(
                    f"evidence id {normalized.evidence_id!r} was replayed with different content"
                )
            prepared.append((normalized, digest))

        # ---- phase 1b: stale/invalid full-snapshot guard -------------------
        # The snapshot is authoritative only if it was built from the *current*
        # leaves.  Reject an old snapshot ATOMICALLY (no store mutation, no
        # retiring current pairs, no history/notice) instead of letting it
        # withdraw a newer valid pairing.
        incoming_versions = {
            pairing_version
            for normalized, _digest in prepared
            for pairing_version in [_receipt_payload(normalized).get("pairing_version")]
            if isinstance(pairing_version, str) and pairing_version
        }
        known_versions: set[str] = set()
        for stored_evidence in self._evidence.values():
            if stored_evidence.evidence.kind != "bilateral_relation_receipt":
                continue
            pairing_version = _receipt_payload(stored_evidence.evidence).get("pairing_version")
            if isinstance(pairing_version, str) and pairing_version:
                known_versions.add(pairing_version)
        current_versions = {
            group.pairing_version
            for group in self._groups.values()
            if isinstance(group.pairing_version, str) and group.pairing_version
        } | {
            relation.pairing_version
            for relation in self._alternating_relations.values()
            if isinstance(relation.pairing_version, str) and relation.pairing_version
        }
        stale_reason: str | None = None
        if current_versions and (incoming_versions & known_versions) - current_versions:
            stale_reason = "stale_pairing_snapshot_version"
        if stale_reason is None:
            stale_reason = self._invalid_snapshot_reason(prepared)
        if stale_reason is None:
            stale_reason = self._snapshot_group_conflict_reason(prepared)
        if stale_reason is not None:
            rejected_change = _Change(
                changed=False,
                notes=(f"stale_pairing_snapshot_rejected:{stale_reason}",),
            )
            return self._result("replan_pairing_receipts", rejected_change)

        # ---- phase 2: no validation remains; mutate then rebuild once ------
        accepted: list[str] = []
        duplicates: list[str] = []
        new_ids: set[str] = set()
        for normalized, digest in prepared:
            new_ids.add(normalized.evidence_id)
            if normalized.evidence_id in self._evidence:
                duplicates.append(normalized.evidence_id)
                continue
            self._evidence[normalized.evidence_id] = _StoredEvidence(normalized, digest)
            accepted.append(normalized.evidence_id)
            self._clock_ms = max(
                self._clock_ms, normalized.available_at_ms, normalized.event_time_ms
            )

        active_receipt_ids = {
            evidence_id
            for evidence_id, stored in self._evidence.items()
            if stored.evidence.kind == "bilateral_relation_receipt"
            and evidence_id not in self._superseded_receipt_ids
        }
        self._superseded_receipt_ids |= active_receipt_ids - new_ids
        self._superseded_receipt_ids -= new_ids

        # _rebuild performs one atomic re-derivation, records superseded
        # relation history and emits a RecomputeNotice covering old+new members.
        change = self._rebuild("pairing_replan")

        return self._result(
            "replan_pairing_receipts",
            change,
            accepted_evidence_ids=tuple(accepted),
            duplicate_evidence_ids=tuple(duplicates),
        )

    def ingest_visual_candidates(
        self, candidates: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
        evidence: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
    ) -> LedgerResult:
        """Reserved fifth-batch entry: A13 visual candidates go through ``vision``."""

        return self.ingest_candidates(vision=candidates, evidence=evidence)

    # -------------------------------------------------------------- watermark
    def resolve_pending(self, watermark: Any = None) -> LedgerResult:
        """T3/T4 pending resolution driven by a watermark (session ms).

        ``watermark`` may be a number (path watermark ms, A08/A02 coverage
        right boundary), a mapping with ``watermark_ms`` (optionally
        ``session_id``/``continuity_id``/``available_at_ms``), or ``None``
        for "set end, no more evidence".  Never uses wall-clock time.

        * numeric watermark: pending leaves whose ``end_ms +
          pending_window_ms`` is covered are refused (retracted, uncountable);
        * ``None``: every open pending leaf is refused at set end;
        * the same continuity cannot rewind; a new continuity id restarts the
          baseline.  Old session watermarks are rejected.
        """

        was_pending = {
            event_id: event
            for event_id, event in self._leaf_latest.items()
            if event.status == "provisional" and event.count_class == "pending"
        }
        refused: list[str] = []
        if watermark is None:
            for event_id, event in was_pending.items():
                self._refusals[event_id] = {
                    "fingerprint": self._pending_fingerprint_from_event(event),
                    "reason": "set_end_no_more_evidence",
                    "watermark_ms": float(event.end_ms),
                }
                refused.append(event_id)
            self._finalized = True
            change = self._rebuild("set_end_no_more_evidence")
        else:
            value, session_id, continuity_id, available = _coerce_watermark(watermark)
            self._check_session(session_id, "watermark")
            if continuity_id is None:
                continuity_id = self._continuity_id
            elif continuity_id != self._continuity_id:
                # new continuity: monotonic baseline restarts
                self._watermark_ms = None
                self._continuity_id = continuity_id
            if self._watermark_ms is not None and value < self._watermark_ms:
                raise WatermarkOrderError(
                    f"watermark {value} ms rewinds the same continuity (current {self._watermark_ms} ms)"
                )
            self._watermark_ms = value
            if continuity_id is not None:
                self._continuity_id = continuity_id
            if available is not None:
                self._clock_ms = max(self._clock_ms, available)
            self._clock_ms = max(self._clock_ms, value)
            for event_id, event in was_pending.items():
                deadline = event.end_ms + self.config.pending_window_ms
                if value >= deadline:
                    self._refusals[event_id] = {
                        "fingerprint": self._pending_fingerprint_from_event(event),
                        "reason": "pending_window_timeout",
                        "watermark_ms": value,
                    }
                    refused.append(event_id)
            change = self._rebuild("resolve_pending")
        return self._result("resolve_pending", change, refused_event_ids=tuple(refused), watermark_ms=self._watermark_ms)

    def finalize_set(self) -> LedgerResult:
        """Alias of ``resolve_pending(None)``: group ended, refuse open pending."""

        return self.resolve_pending(None)

    # ------------------------------------------------------------------ views
    def active_reps(self) -> ActiveRepsView:
        """Return active leaves, bilateral groups, replacements and notices."""

        return self.snapshot()

    def snapshot(self) -> ActiveRepsView:
        leaves = sorted(
            (event for event in self._leaf_latest.values() if event.status in ("confirmed", "provisional")),
            key=lambda event: (event.start_ms, event.id),
        )
        # Ordinal is a view-order attribute, not event content: an unrelated
        # boundary change may reorder the set.  Rewriting ordinal here avoids
        # bumping unlrelated leaves' revisions (which would invalidate A15
        # member_revision references in receipts during a T4 re-pair).
        leaves = [replace(event, ordinal=index + 1) for index, event in enumerate(leaves)]
        refused = sorted(
            (event for event in self._leaf_latest.values() if event.status == "retracted"),
            key=lambda event: (event.start_ms, event.id),
        )
        groups = tuple(sorted(self._groups.values(), key=lambda group: (group.start_ms, group.id)))
        return ActiveRepsView(
            session_id=self.session_id,
            set_id=self.set_id,
            events=tuple(leaves),
            bilateral_groups=groups,
            replacement_records=tuple(self._replacements),
            recompute_notices=tuple(self._notices),
            handoffs=tuple(sorted(self._handoffs.values(), key=lambda item: item.handoff_id)),
            counts=self._counts(),
            pending_event_ids=tuple(event.id for event in leaves if event.count_class == "pending"),
            applied_watermark_ms=self._watermark_ms,
            refused_events=tuple(refused),
            alternating_relations=tuple(
                sorted(
                    self._alternating_relations.values(),
                    key=lambda relation: (relation.start_ms, relation.group_event_id),
                )
            ),
            receipt_results=tuple(self._receipt_results.values()),
            superseded_bilateral_groups=tuple(self._superseded_groups),
            superseded_pairing_receipt_ids=tuple(sorted(self._superseded_receipt_ids)),
        )

    def counts(self) -> CountSummary:
        return self._counts()

    def replacement_records(self) -> tuple[ReplacementRecord, ...]:
        return tuple(self._replacements)

    def recompute_notices(self) -> tuple[RecomputeNotice, ...]:
        return tuple(self._notices)

    def handoffs(self) -> tuple[HandoffRecord, ...]:
        return tuple(sorted(self._handoffs.values(), key=lambda item: item.handoff_id))

    def add_vision_evidence(self, evidence: Iterable[Mapping[str, Any]] | Mapping[str, Any]) -> LedgerResult:
        """Reserved helper: attach visual evidence (e.g. occlusion) after candidates."""

        return self.ingest_candidates(evidence=evidence)

    def history_events(self, event_id: str | None = None) -> tuple[RepetitionEvent, ...]:
        """All committed versions (old revisions are never rewritten)."""

        if event_id is not None:
            return tuple(self._versions.get(event_id, ()))
        ordered = sorted(self._versions.items(), key=lambda item: item[0])
        return tuple(event for _, versions in ordered for event in versions)

    # ------------------------------------------------------------------ counts
    def _counts(self) -> CountSummary:
        leaves = list(self._leaf_latest.values())
        completed = [event for event in leaves if event.countable]
        groups = [group for group in self._groups.values() if group.status == "confirmed" and group.counts_as_single_event]
        grouped_members = {member for group in groups for member in group.member_ids}
        event_units = (
            sum(1 for event in completed if event.id not in grouped_members) + len(groups)
        )
        by_side: dict[str, dict[str, int]] = {}
        for side in ("left", "right", "midline", "unknown", "not_applicable"):
            subset = [event for event in leaves if event.side == side]
            by_side[side] = {
                "completed_roundtrip": sum(1 for event in subset if event.countable),
                "attempts": sum(1 for event in subset if event.count_class == "attempt"),
                "non_target": sum(1 for event in subset if event.count_class == "non_target"),
                "pending": sum(
                    1 for event in subset if event.count_class == "pending" and event.status == "provisional"
                ),
                "refused": sum(
                    1 for event in subset if event.count_class == "pending" and event.status == "retracted"
                ),
            }
        return CountSummary(
            completed_roundtrip=len(completed),
            event_units=event_units,
            attempts=sum(1 for event in leaves if event.count_class == "attempt"),
            non_target=sum(1 for event in leaves if event.count_class == "non_target"),
            pending=sum(
                1 for event in leaves if event.count_class == "pending" and event.status == "provisional"
            ),
            refused=sum(
                1 for event in leaves if event.count_class == "pending" and event.status == "retracted"
            ),
            bilateral_groups=len(groups),
            by_side=by_side,
            alternating_relations=len(self._alternating_relations),
        )

    # ----------------------------------------------------------------- helper
    def _check_session(self, session_id: Any, what: str) -> None:
        if session_id is None:
            return
        if not isinstance(session_id, str) or not session_id:
            raise SessionMismatchError(f"{what} session_id must be a non-empty string")
        if session_id != self.session_id:
            raise SessionMismatchError(
                f"{what} belongs to session {session_id!r}, ledger owns {self.session_id!r}"
            )

    def _note_copy_duplicates(self) -> None:
        """Record copy-key membership for duplicate reporting (best effort)."""

        for stored in self._candidates.values():
            observation = stored.observation
            key = (
                observation.source_key,
                observation.side,
                observation.kind,
                round(observation.start_ms, 6),
                round(observation.end_ms, 6),
            )
            self._copy_index.setdefault(key, observation.candidate_id)

    @staticmethod
    def _pending_fingerprint_from_event(event: RepetitionEvent) -> str:
        return _sha1(
            {
                "candidate_ids": list(event.candidate_ids),
                "evidence_ids": list(event.evidence_ids),
                "start_ms": event.start_ms,
                "end_ms": event.end_ms,
                "side": event.side,
                "flags": list(event.flags),
            }
        )

    @staticmethod
    def _pending_fingerprint_from_prototype(event: RepetitionEvent) -> str:
        return RepetitionLedger._pending_fingerprint_from_event(event)

    def _result(
        self,
        operation: str,
        change: "_Change",
        *,
        accepted_candidate_ids: tuple[str, ...] = (),
        duplicate_candidate_ids: tuple[str, ...] = (),
        accepted_evidence_ids: tuple[str, ...] = (),
        duplicate_evidence_ids: tuple[str, ...] = (),
        refused_event_ids: tuple[str, ...] = (),
        watermark_ms: float | None = None,
    ) -> LedgerResult:
        view = self.snapshot()
        return LedgerResult(
            operation=operation,
            changed=change.changed,
            events=view.events,
            bilateral_groups=view.bilateral_groups,
            replacement_records=view.replacement_records,
            recompute_notices=view.recompute_notices,
            new_events=change.new_events,
            new_replacements=change.new_replacements,
            new_notices=change.new_notices,
            counts=view.counts,
            accepted_candidate_ids=accepted_candidate_ids,
            duplicate_candidate_ids=duplicate_candidate_ids,
            accepted_evidence_ids=accepted_evidence_ids,
            duplicate_evidence_ids=duplicate_evidence_ids,
            refused_event_ids=refused_event_ids,
            review_event_ids=tuple(
                event.id for event in view.events if "ambiguous_one_to_many" in event.flags
            ),
            receipt_results=tuple(self._receipt_results.values()),
            watermark_ms=watermark_ms,
            notes=change.notes,
            new_group_ids=change.new_group_ids,
            handoffs=view.handoffs,
            alternating_relations=view.alternating_relations,
            new_alternating_ids=change.new_alternating_ids,
            superseded_group_ids=change.superseded_group_ids,
        )

    # ------------------------------------------------------------------ plans
    def _matched_evidence(self, gap: Gap) -> tuple[NormalizedEvidence, ...]:
        tolerance = self.config.evidence_interval_tolerance_ms
        items = [
            stored.evidence
            for stored in self._evidence.values()
            if stored.evidence.kind in ("flex_release", "direction_roundtrip")
            and evidence_matches_gap(stored.evidence, gap, tolerance)
        ]
        return tuple(sorted(items, key=lambda item: item.evidence_id))

    def _evidence_visibility(self, evidence_ids: Iterable[str]) -> float:
        visibilities = [
            self._evidence[evidence_id].evidence.available_at_ms
            for evidence_id in evidence_ids
            if evidence_id in self._evidence
        ]
        return max(visibilities) if visibilities else 0.0

    def _base_class(self, cluster: CandidateCluster) -> tuple[str, str | None]:
        members = cluster.members
        if any(member.kind in NON_TARGET_KINDS for member in members) or any(
            member.outcome_hint == "non_target" for member in members
        ):
            return "non_target", "non_target_motion"
        if any(member.outcome_hint == "attempt" for member in members) or any(
            member.complete is False for member in members
        ):
            return "attempt", "attempt_incomplete_roundtrip"
        return "completed_roundtrip", None

    def _member_ids(self, cluster: CandidateCluster, event_members: Mapping[str, tuple[str, ...]]) -> tuple[str, ...]:
        ids: set[str] = set()
        for member in cluster.members:
            ids.update(event_members.get(member.candidate_id, (member.candidate_id,)))
        return tuple(sorted(ids))

    def _prototype(
        self,
        cluster: CandidateCluster,
        *,
        start_ms: float,
        end_ms: float,
        count_class: str,
        status: str,
        countable: bool,
        reason: str | None,
        candidate_ids: tuple[str, ...],
        provenance: tuple[SourceObservation, ...],
        source_ids: tuple[str, ...],
        evidence_ids: tuple[str, ...],
        flags: tuple[str, ...] = (),
        supersedes: tuple[str, ...] = (),
        replaced_by: tuple[str, ...] = (),
        split_from: str | None = None,
        rest_intervals: tuple[tuple[float, float], ...] = (),
        split_branch: str | None = None,
        split_decision: str | None = None,
        handoff: str | None = None,
        ordinal: int = 0,
    ) -> RepetitionEvent:
        return RepetitionEvent(
            id=cluster.base_id if split_from is None else cluster.base_id,
            revision=0,
            session_id=self.session_id,
            set_id=self.set_id,
            ordinal=ordinal,
            start_ms=float(start_ms),
            end_ms=float(end_ms),
            side=cluster.side,
            status=status,
            countable=countable,
            count_class=count_class,
            reason=reason,
            source_ids=tuple(source_ids),
            candidate_ids=tuple(candidate_ids),
            evidence_ids=tuple(evidence_ids),
            provenance=tuple(provenance),
            start_uncertainty_ms=_max_optional(item.start_uncertainty_ms for item in provenance),
            end_uncertainty_ms=_max_optional(item.end_uncertainty_ms for item in provenance),
            supersedes=tuple(supersedes),
            replaced_by=tuple(replaced_by),
            split_from=split_from,
            rest_intervals=tuple(rest_intervals),
            split_branch=split_branch,
            split_decision=split_decision,
            flags=tuple(flags),
            handoff=handoff,
            available_at_ms=0.0,
            revision_time_ms=0.0,
            event_time_ms=float(end_ms),
        )

    def _build_plans(self) -> tuple[list[_Plan], list[dict[str, Any]]]:
        """Deterministically derive every current plan from the full store."""

        observations = [stored.observation for stored in self._candidates.values()]
        event_obs = [item for item in observations if item.origin in ("main", "vision")]
        flex_obs = [item for item in observations if item.origin == "flex"]
        canonical_events, event_members = collapse_copies(event_obs)
        canonical_flex, _ = collapse_copies(flex_obs)
        clusters = cluster_observations(canonical_events)

        plans: list[_Plan] = []
        handoff_specs: list[dict[str, Any]] = []

        for cluster in clusters:
            candidate_ids = self._member_ids(cluster, event_members)
            provenance = tuple(sorted(cluster.members, key=lambda item: (item.start_ms, item.candidate_id)))
            source_ids = tuple(sorted({sid for item in provenance for sid in item.source_ids}))
            member_evidence = tuple(sorted({eid for item in provenance for eid in item.evidence_ids}))
            member_visibility = max(
                [item.available_at_ms for item in provenance]
                + [cluster.end_ms]
            )
            base_class, base_reason = self._base_class(cluster)

            unavailable_visual = [
                evidence_id
                for evidence_id in member_evidence
                if evidence_id in self._evidence
                and self._evidence[evidence_id].evidence.kind == "visual_candidate"
                and self._evidence[evidence_id].evidence.status == "unavailable"
            ]
            if unavailable_visual:
                prototype = self._prototype(
                    cluster,
                    start_ms=cluster.start_ms,
                    end_ms=cluster.end_ms,
                    count_class="pending",
                    status="provisional",
                    countable=False,
                    reason="visual_evidence_unavailable",
                    candidate_ids=candidate_ids,
                    provenance=provenance,
                    source_ids=source_ids,
                    evidence_ids=tuple(sorted(set(member_evidence))),
                    flags=("visual_evidence_unavailable", *_FREEZE_FLAGS),
                    split_decision="pending_review",
                )
                prototype = self._apply_refusal(cluster, prototype, member_evidence)
                plans.append(_Plan(prototype, max(member_visibility, prototype.end_ms)))
                continue

            if cluster.ambiguous:
                prototype = self._prototype(
                    cluster,
                    start_ms=cluster.start_ms,
                    end_ms=cluster.end_ms,
                    count_class="pending",
                    status="provisional",
                    countable=False,
                    reason="one_to_many_candidate_review",
                    candidate_ids=candidate_ids,
                    provenance=provenance,
                    source_ids=source_ids,
                    evidence_ids=member_evidence,
                    flags=("ambiguous_one_to_many", "one_to_many_candidate_review", *_FREEZE_FLAGS),
                    split_decision="pending_review",
                )
                prototype = self._apply_refusal(cluster, prototype, member_evidence)
                plans.append(_Plan(prototype, max(member_visibility, prototype.end_ms)))
                continue

            compatible_flex = [
                item
                for item in canonical_flex
                if item.side == cluster.side or item.side in ("unknown", "not_applicable")
            ]
            # Adjacent gaps are derived per FLEX source sequence (never across
            # different sources); identical gaps from parallel sources collapse.
            by_source: dict[str, list[tuple[float, float]]] = defaultdict(list)
            for item in compatible_flex:
                by_source[item.source_key].append(item.interval)
            gap_set: set[tuple[float, float]] = set()
            for intervals in by_source.values():
                for gap in flex_gaps_from_intervals(intervals):
                    gap_set.add((gap.start_ms, gap.end_ms))
            gaps = tuple(Gap(start_ms, end_ms) for start_ms, end_ms in sorted(gap_set))

            if self.config.branch == "historical":
                split = historical_split_interval(
                    cluster.start_ms,
                    cluster.end_ms,
                    gaps,
                    min_subsegment_ms=self.config.min_subsegment_ms,
                )
                if len(split.segments) > 1:
                    matched_ids: set[str] = set()
                    for cut_start, cut_end in split.cuts:
                        for item in self._matched_evidence(Gap(cut_start, cut_end)):
                            matched_ids.add(item.evidence_id)
                    plans.extend(
                        self._split_plans(
                            cluster,
                            split.segments,
                            split.cuts,
                            base_class,
                            candidate_ids,
                            provenance,
                            source_ids,
                            member_evidence,
                            member_visibility,
                            branch="historical",
                            decision="historical_flex_gap_rule",
                            evidence_ids=tuple(sorted(matched_ids)),
                        )
                    )
                else:
                    prototype = self._normal_leaf(
                        cluster,
                        base_class,
                        base_reason,
                        candidate_ids,
                        provenance,
                        source_ids,
                        member_evidence,
                        split_decision=None,
                        flags=(),
                        evidence_ids=(),
                    )
                    plans.append(_Plan(prototype, member_visibility))
                continue

            # ------------------------------------------------ deployment branch
            a, b = cluster.start_ms, cluster.end_ms
            cuts: list[tuple[Gap, tuple[str, ...]]] = []
            top_holds: list[tuple[Gap, tuple[str, ...]]] = []
            refused_gaps: list[tuple[Gap, str, tuple[str, ...]]] = []
            pending_gap: tuple[Gap, str, tuple[str, ...]] | None = None
            for gap in gaps:
                if not (a + self.config.min_subsegment_ms <= gap.start_ms and gap.end_ms <= b - self.config.min_subsegment_ms):
                    continue
                matched = self._matched_evidence(gap)
                outcome = evaluate_gap_gate(gap, matched)
                if outcome.status == GATE_PENDING:
                    pending_gap = (gap, outcome.reason, outcome.evidence_ids)
                    break
                if outcome.status == GATE_ALLOW:
                    cuts.append((gap, outcome.evidence_ids))
                    a = gap.end_ms
                elif outcome.status == GATE_TOP_HOLD:
                    top_holds.append((gap, outcome.evidence_ids))
                else:
                    refused_gaps.append((gap, outcome.reason, outcome.evidence_ids))

            if pending_gap is not None:
                gap, reason, ids = pending_gap
                prototype = self._prototype(
                    cluster,
                    start_ms=cluster.start_ms,
                    end_ms=cluster.end_ms,
                    count_class="pending",
                    status="provisional",
                    countable=False,
                    reason=reason,
                    candidate_ids=candidate_ids,
                    provenance=provenance,
                    source_ids=source_ids,
                    evidence_ids=tuple(sorted(set(member_evidence) | set(ids))),
                    flags=(
                        "split_gap_unconfirmed",
                        f"gap_ms:{gap.start_ms:g}-{gap.end_ms:g}",
                        *_FREEZE_FLAGS,
                    ),
                    split_branch="deployment",
                    split_decision="pending",
                )
                prototype = self._apply_refusal(cluster, prototype, tuple(sorted(set(member_evidence) | set(ids))))
                plans.append(
                    _Plan(
                        prototype,
                        max(member_visibility, prototype.end_ms, self._evidence_visibility(ids)),
                    )
                )
                continue

            if cuts:
                segments: list[tuple[float, float]] = []
                cursor = cluster.start_ms
                for gap, _ in cuts:
                    segments.append((cursor, gap.start_ms))
                    cursor = gap.end_ms
                segments.append((cursor, cluster.end_ms))
                cut_intervals = tuple((gap.start_ms, gap.end_ms) for gap, _ in cuts)
                cut_evidence: set[str] = set()
                for _, ids in cuts:
                    cut_evidence.update(ids)
                for _, ids in top_holds:
                    cut_evidence.update(ids)
                for _, _, ids in refused_gaps:
                    cut_evidence.update(ids)
                plans.extend(
                    self._split_plans(
                        cluster,
                        tuple(segments),
                        cut_intervals,
                        base_class,
                        candidate_ids,
                        provenance,
                        source_ids,
                        member_evidence,
                        max(member_visibility, self._evidence_visibility(cut_evidence)),
                        branch=DEPLOYMENT_BRANCH,
                        decision=(
                            "deployment_bottom_release_roundtrip_split"
                            if not top_holds
                            else "deployment_split_with_top_hold_handoff"
                        ),
                        evidence_ids=tuple(sorted(cut_evidence)),
                    )
                )
                for gap, ids in top_holds:
                    handoff_specs.append(
                        {
                            "event_id": cluster.base_id,
                            "start_ms": gap.start_ms,
                            "end_ms": gap.end_ms,
                            "side": cluster.side,
                            "reason": "top_hold_route_a11",
                            "evidence_ids": ids,
                            "candidate_ids": candidate_ids,
                        }
                    )
                continue

            # no cut in the deployment branch
            matched_ids: set[str] = set()
            for _, ids in top_holds:
                matched_ids.update(ids)
            for _, _, ids in refused_gaps:
                matched_ids.update(ids)
            flags: list[str] = []
            decision: str | None = None
            reason: str | None = base_reason
            handoff: str | None = None
            if top_holds:
                decision = "top_hold_route_a11"
                handoff = "A11"
                flags.append("top_hold_route_a11")
                reason = "top_hold_route_a11"
                for gap, ids in top_holds:
                    handoff_specs.append(
                        {
                            "event_id": cluster.base_id,
                            "start_ms": gap.start_ms,
                            "end_ms": gap.end_ms,
                            "side": cluster.side,
                            "reason": "top_hold_route_a11",
                            "evidence_ids": ids,
                            "candidate_ids": candidate_ids,
                        }
                    )
            elif refused_gaps:
                first_reason = refused_gaps[0][1]
                if first_reason.startswith("flex_uncalibrated") or first_reason in (
                    "bottom_release_not_authorised",
                ):
                    decision = "no_split_uncalibrated"
                    flags.append("split_refused_uncalibrated")
                else:
                    decision = "no_split_indeterminate"
                    flags.append("split_refused_indeterminate")
                reason = first_reason
                flags.extend(item[1] for item in refused_gaps)
            prototype = self._normal_leaf(
                cluster,
                base_class,
                reason,
                candidate_ids,
                provenance,
                source_ids,
                tuple(sorted(set(member_evidence) | matched_ids)),
                split_decision=decision,
                flags=tuple(flags),
                evidence_ids=tuple(sorted(matched_ids)),
                handoff=handoff,
            )
            plans.append(
                _Plan(
                    prototype,
                    max(member_visibility, prototype.end_ms, self._evidence_visibility(matched_ids)),
                )
            )

        # --------------------------------------------------------- ordinals
        ordered = sorted(plans, key=lambda item: (item.prototype.start_ms, item.prototype.id))
        plans = [
            _Plan(replace(item.prototype, ordinal=index + 1), item.visibility_ms)
            for index, item in enumerate(ordered)
        ]
        return plans, handoff_specs

    def _apply_refusal(
        self,
        cluster: CandidateCluster,
        prototype: RepetitionEvent,
        evidence_ids: tuple[str, ...],
    ) -> RepetitionEvent:
        """Apply a stored pending refusal when the evidence fingerprint is unchanged."""

        refusal = self._refusals.get(cluster.base_id)
        if refusal is None:
            return prototype
        fingerprint = self._pending_fingerprint_from_prototype(prototype)
        if refusal.get("fingerprint") != fingerprint:
            return prototype
        return replace(
            prototype,
            status="retracted",
            countable=False,
            reason="pending_refused:" + str(refusal.get("reason", "no_more_evidence")),
            flags=tuple(prototype.flags) + ("pending_refused",),
        )

    def _normal_leaf(
        self,
        cluster: CandidateCluster,
        base_class: str,
        base_reason: str | None,
        candidate_ids: tuple[str, ...],
        provenance: tuple[SourceObservation, ...],
        source_ids: tuple[str, ...],
        member_evidence: tuple[str, ...],
        *,
        split_decision: str | None,
        flags: tuple[str, ...],
        evidence_ids: tuple[str, ...],
        handoff: str | None = None,
    ) -> RepetitionEvent:
        status = "confirmed"
        countable = base_class == "completed_roundtrip"
        reason = base_reason
        if not flags and member_evidence:
            pass
        return self._prototype(
            cluster,
            start_ms=cluster.start_ms,
            end_ms=cluster.end_ms,
            count_class=base_class,
            status=status,
            countable=countable,
            reason=reason,
            candidate_ids=candidate_ids,
            provenance=provenance,
            source_ids=source_ids,
            evidence_ids=tuple(sorted(set(member_evidence) | set(evidence_ids))),
            flags=flags,
            split_branch=DEPLOYMENT_BRANCH if split_decision else None,
            split_decision=split_decision,
            handoff=handoff,
        )

    def _split_plans(
        self,
        cluster: CandidateCluster,
        segments: tuple[tuple[float, float], ...],
        cuts: tuple[tuple[float, float], ...],
        base_class: str,
        candidate_ids: tuple[str, ...],
        provenance: tuple[SourceObservation, ...],
        source_ids: tuple[str, ...],
        member_evidence: tuple[str, ...],
        member_visibility: float,
        *,
        branch: str,
        decision: str,
        evidence_ids: tuple[str, ...],
    ) -> list[_Plan]:
        child_ids = tuple(f"{cluster.base_id}-s{index + 1}" for index in range(len(segments)))
        children: list[_Plan] = []
        child_evidence = tuple(sorted(set(member_evidence) | set(evidence_ids)))
        for index, ((start_ms, end_ms), child_id) in enumerate(zip(segments, child_ids)):
            prototype = self._prototype(
                cluster,
                start_ms=start_ms,
                end_ms=end_ms,
                count_class=base_class,
                status="confirmed",
                countable=base_class == "completed_roundtrip",
                reason=None if base_class == "completed_roundtrip" else (
                    "attempt_incomplete_roundtrip" if base_class == "attempt" else "non_target_motion"
                ),
                candidate_ids=candidate_ids,
                provenance=provenance,
                source_ids=source_ids,
                evidence_ids=child_evidence,
                flags=(
                    "split_child",
                    "split_branch_historical" if branch == "historical" else "split_branch_deployment",
                ),
                supersedes=(cluster.base_id,),
                split_from=cluster.base_id,
                rest_intervals=cuts,
                split_branch=branch,
                split_decision=decision,
                ordinal=0,
            )
            prototype = replace(prototype, id=child_id)
            children.append(_Plan(prototype, max(member_visibility, end_ms)))
        parent = self._prototype(
            cluster,
            start_ms=cluster.start_ms,
            end_ms=cluster.end_ms,
            count_class=base_class,
            status="superseded",
            countable=False,
            reason="superseded_by_split",
            candidate_ids=candidate_ids,
            provenance=provenance,
            source_ids=source_ids,
            evidence_ids=child_evidence,
            flags=(
                "split_parent",
                "split_branch_historical" if branch == "historical" else "split_branch_deployment",
            ),
            replaced_by=child_ids,
            rest_intervals=cuts,
            split_branch=branch,
            split_decision=decision,
        )
        visibility = max(member_visibility, *(child.visibility_ms for child in children))
        return [_Plan(parent, visibility), *children]

    # ------------------------------------------------------------ reconciliation
    def _rebuild(self, reason: str) -> "_Change":
        self._rebuild_indexes()
        plans, handoff_specs = self._build_plans()
        plan_leaves = {
            plan.prototype.id: plan
            for plan in plans
            if plan.prototype.status in ("confirmed", "provisional", "retracted")
        }
        previous_active = {
            event_id: event
            for event_id, event in self._leaf_latest.items()
            if event.status in ("confirmed", "provisional")
        }
        previous_leaf_ids = set(self._leaf_latest)
        new_events: list[RepetitionEvent] = []
        changed_ids: set[str] = set()
        new_leaf_latest: dict[str, RepetitionEvent] = {}

        for plan in plans:
            prototype = plan.prototype
            versions = self._versions.get(prototype.id, [])
            previous = versions[-1] if versions else None
            if previous is not None and _content_key(previous) == _content_key(prototype):
                latest = previous
            else:
                latest = self._commit_version(prototype, plan.visibility_ms, previous)
                new_events.append(latest)
                changed_ids.add(prototype.id)
            if prototype.id in plan_leaves:
                new_leaf_latest[prototype.id] = latest

        # leaves that were present before and disappeared now become retracted
        for event_id, old_event in list(self._leaf_latest.items()):
            if event_id in plan_leaves:
                continue
            latest = self._versions[event_id][-1]
            if latest.status in ("superseded", "retracted"):
                continue
            retracted = self._commit_version(
                replace(
                    latest,
                    revision=0,
                    ordinal=latest.ordinal,
                    status="retracted",
                    countable=False,
                    reason="recluster_or_no_longer_supported",
                    replaced_by=(),
                    supersedes=(),
                ),
                0.0,
                latest,
                forced_revision=latest.revision + 1,
            )
            new_events.append(retracted)
            changed_ids.add(event_id)

        self._leaf_latest = new_leaf_latest

        # ------------------------------------------------------- replacements
        new_replacements: list[ReplacementRecord] = []
        for event_id, event in new_leaf_latest.items():
            pass
        for plan in plans:
            prototype = plan.prototype
            if prototype.status != "superseded" or not prototype.replaced_by:
                continue
            latest = self._versions[prototype.id][-1]
            replacement_id = f"repl-{prototype.id}-r{latest.revision}"
            if replacement_id in self._replacement_ids:
                continue
            previous_parent = self._versions[prototype.id][-2] if len(self._versions[prototype.id]) > 1 else None
            child_revisions = tuple(
                self._versions[child_id][-1].revision if self._versions.get(child_id) else 0
                for child_id in prototype.replaced_by
            )
            record = ReplacementRecord(
                replacement_id=replacement_id,
                session_id=self.session_id,
                set_id=self.set_id,
                parent_id=prototype.id,
                parent_revision=latest.revision,
                previous_parent_revision=previous_parent.revision if previous_parent else None,
                child_ids=tuple(prototype.replaced_by),
                child_revisions=child_revisions,
                earliest_affected_ms=min(
                    [prototype.start_ms]
                    + [self._versions[child][-1].start_ms for child in prototype.replaced_by if self._versions.get(child)]
                ),
                affected_ids=tuple(sorted({prototype.id, *prototype.replaced_by})),
                rest_intervals=prototype.rest_intervals,
                branch=prototype.split_branch or "",
                reason=prototype.split_decision or "",
                evidence_ids=tuple(prototype.evidence_ids),
                candidate_ids=tuple(prototype.candidate_ids),
                revision_time_ms=latest.revision_time_ms,
            )
            self._replacement_ids.add(replacement_id)
            self._replacements.append(record)
            new_replacements.append(record)

        # ------------------------------------------------------------ handoffs
        for spec in handoff_specs:
            handoff_id = f"a11-{spec['event_id']}-{spec['start_ms']:g}-{spec['end_ms']:g}"
            if handoff_id in self._handoffs:
                continue
            self._handoffs[handoff_id] = HandoffRecord(
                handoff_id=handoff_id,
                target="A11",
                session_id=self.session_id,
                set_id=self.set_id,
                event_id=spec["event_id"],
                start_ms=float(spec["start_ms"]),
                end_ms=float(spec["end_ms"]),
                side=spec["side"],
                reason=str(spec["reason"]),
                evidence_ids=tuple(spec["evidence_ids"]),
                candidate_ids=tuple(spec["candidate_ids"]),
                revision_time_ms=self._clock_ms,
            )

        # -------------------------------------------------------------- groups
        previous_groups = dict(self._groups)
        previous_alternating = dict(self._alternating_relations)
        previous_relation_members = {
            member for group in previous_groups.values() for member in group.member_ids
        } | {
            member
            for relation in previous_alternating.values()
            for member in relation.member_ids
        }
        new_group_ids, new_alternating_ids = self._rebuild_groups()

        # ---------------------------------------------------- relation history
        def _group_key(group: BilateralGroup) -> tuple[Any, ...]:
            return (
                group.member_ids,
                group.member_roles,
                group.pairing_version,
                group.evidence_ids,
                group.start_ms,
                group.end_ms,
                group.status,
                group.counts_as_single_event,
            )

        def _alternating_key(relation: AlternatingRelation) -> tuple[Any, ...]:
            return (
                relation.member_ids,
                relation.member_roles,
                relation.pairing_version,
                relation.evidence_ids,
                relation.start_ms,
                relation.end_ms,
                relation.mode,
            )

        relation_changed = (
            {gid: _group_key(g) for gid, g in previous_groups.items()}
            != {gid: _group_key(g) for gid, g in self._groups.items()}
            or {aid: _alternating_key(a) for aid, a in previous_alternating.items()}
            != {aid: _alternating_key(a) for aid, a in self._alternating_relations.items()}
        )
        superseded_group_ids: list[str] = []
        if relation_changed:
            for group_id, old_group in previous_groups.items():
                current = self._groups.get(group_id)
                if current is None or _group_key(current) != _group_key(old_group):
                    self._superseded_groups.append(
                        replace(old_group, revision=old_group.revision + 1, status="superseded")
                    )
                    superseded_group_ids.append(group_id)
            for relation_id, old_relation in previous_alternating.items():
                current_alt = self._alternating_relations.get(relation_id)
                if current_alt is None or _alternating_key(current_alt) != _alternating_key(old_relation):
                    self._superseded_alternating.append(old_relation)
            new_relation_members = {
                member for group in self._groups.values() for member in group.member_ids
            } | {
                member
                for relation in self._alternating_relations.values()
                for member in relation.member_ids
            }
            changed_ids.update(
                (previous_relation_members | new_relation_members) & set(self._versions)
            )

        # ------------------------------------------------------------- notices
        new_notices: list[RecomputeNotice] = []
        if changed_ids or new_events:
            new_notices = self._emit_notice(previous_active, previous_leaf_ids, reason, changed_ids)
        return _Change(
            changed=bool(
                new_events
                or new_replacements
                or new_notices
                or new_group_ids
                or new_alternating_ids
                or superseded_group_ids
            ),
            new_events=tuple(new_events),
            new_replacements=tuple(new_replacements),
            new_notices=tuple(new_notices),
            new_group_ids=tuple(new_group_ids),
            new_alternating_ids=tuple(new_alternating_ids),
            superseded_group_ids=tuple(superseded_group_ids),
        )

    def _rebuild_indexes(self) -> None:
        self._copy_index = {}
        for stored in self._candidates.values():
            observation = stored.observation
            key = (
                observation.source_key,
                observation.side,
                observation.kind,
                round(observation.start_ms, 6),
                round(observation.end_ms, 6),
            )
            self._copy_index.setdefault(key, observation.candidate_id)

    def _commit_version(
        self,
        prototype: RepetitionEvent,
        visibility_ms: float,
        previous: RepetitionEvent | None,
        *,
        forced_revision: int | None = None,
    ) -> RepetitionEvent:
        if forced_revision is not None:
            revision = forced_revision
        else:
            revision = (previous.revision + 1) if previous is not None else 1
        available = max(float(visibility_ms), float(prototype.end_ms))
        if previous is not None:
            available = max(available, previous.available_at_ms)
            revision_time = max(self._clock_ms, previous.revision_time_ms + 0.001, available)
        else:
            revision_time = max(self._clock_ms, available)
        self._clock_ms = max(self._clock_ms, revision_time)
        committed = replace(
            prototype,
            revision=revision,
            available_at_ms=float(available),
            revision_time_ms=float(revision_time),
            event_time_ms=float(prototype.end_ms),
        )
        self._versions[committed.id].append(committed)
        return committed

    def _emit_notice(
        self,
        previous_active: Mapping[str, RepetitionEvent],
        previous_leaf_ids: set[str],
        reason: str,
        changed_ids: set[str],
    ) -> list[RecomputeNotice]:
        if not changed_ids:
            return []
        current_active = {
            event_id: event
            for event_id, event in self._leaf_latest.items()
            if event.status in ("confirmed", "provisional")
        }
        created_ids = sorted(
            event_id for event_id in current_active if event_id not in previous_active
        )
        replaced_ids = sorted(
            event_id for event_id in previous_leaf_ids if event_id not in current_active
        )
        affected = sorted(set(changed_ids) | set(created_ids) | set(replaced_ids))
        starts = [self._versions[event_id][-1].start_ms for event_id in affected]
        earliest = min(starts) if starts else 0.0
        self._set_revision_counter += 1
        notice = RecomputeNotice(
            notice_id=f"a09-notice-{sanitize_id_token(self.set_id)}-{self._set_revision_counter:04d}",
            session_id=self.session_id,
            set_id=self.set_id,
            set_revision=self._set_revision_counter,
            reason=reason,
            earliest_affected_ms=earliest,
            affected_ids=tuple(affected),
            replaces=tuple(replaced_ids),
            creates=tuple(
                {
                    "rep_id": event_id,
                    "start_ms": current_active[event_id].start_ms,
                    "end_ms": current_active[event_id].end_ms,
                    "source_ids": list(current_active[event_id].source_ids),
                    "session_id": self.session_id,
                }
                for event_id in created_ids
            ),
            revision_time_ms=self._clock_ms,
        )
        self._notices.append(notice)
        return [notice]

    # --------------------------------------------------------------- receipts
    def _rebuild_groups(self) -> tuple[list[str], list[str]]:
        """Materialise synchronous aggregates and alternating side relations.

        Synchronous receipts (mode missing or ``synchronous``) create a
        confirmed ``BilateralGroup`` that counts as ONE event unit.  A15
        ``alternating`` receipts keep per-side counting: they are recorded as
        ``AlternatingRelation`` (never an A01 bilateral_group, never reducing
        ``event_units``) so ``by_side`` remains authoritative.  Replay is
        idempotent in both modes.
        """

        new_group_ids: list[str] = []
        new_alt_ids: list[str] = []
        active_leaves = {
            event_id: event
            for event_id, event in self._leaf_latest.items()
            if event.status in ("confirmed", "provisional")
        }
        receipts = sorted(
            (
                stored.evidence
                for stored in self._evidence.values()
                if stored.evidence.kind == "bilateral_relation_receipt"
                and stored.evidence.evidence_id not in self._superseded_receipt_ids
            ),
            key=lambda item: item.evidence_id,
        )
        groups: dict[str, BilateralGroup] = {}
        alternating: dict[str, AlternatingRelation] = {}
        results: dict[str, dict[str, Any]] = {}
        member_to_group: dict[str, str] = {}
        for evidence in receipts:
            payload = _receipt_payload(evidence)
            result_id = evidence.evidence_id
            member_ids_raw = payload.get("member_ids")
            if member_ids_raw is None:
                member_ids_raw = []
            if not isinstance(member_ids_raw, (list, tuple)):
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "member_ids_not_a_list",
                }
                continue
            member_ids = [str(item) for item in member_ids_raw]
            declared = payload.get("pairing_status") or payload.get("status") or payload.get("result")
            if len(member_ids) < 2 or declared in ("unpaired", "empty", "empty_pair"):
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "unpaired",
                    "reason": payload.get("reason") or "second_side_missing",
                    "member_ids": member_ids,
                }
                continue
            group_event_id = payload.get("group_event_id")
            role = payload.get("role", "bilateral_parent")
            member_roles_raw = payload.get("member_roles")
            if not isinstance(group_event_id, str) or not group_event_id:
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "missing_group_event_id",
                    "member_ids": member_ids,
                }
                continue
            if role != "bilateral_parent":
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "bad_role",
                    "member_ids": member_ids,
                }
                continue
            if len(member_ids) != 2 or len(set(member_ids)) != 2:
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "bilateral_requires_exactly_two_unique_members",
                    "member_ids": member_ids,
                }
                continue
            if not isinstance(member_roles_raw, Mapping):
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "missing_member_roles",
                    "member_ids": member_ids,
                }
                continue
            roles = {str(key): str(value) for key, value in member_roles_raw.items()}
            if set(roles) != set(member_ids) or sorted(roles.values()) != ["left", "right"]:
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "member_roles_must_cover_one_left_one_right",
                    "member_ids": member_ids,
                }
                continue
            missing = [member_id for member_id in member_ids if member_id not in active_leaves]
            if missing:
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "unpaired",
                    "reason": "member_not_active_leaf",
                    "missing_member_ids": missing,
                    "member_ids": member_ids,
                }
                continue
            if not all(active_leaves[member_id].countable for member_id in member_ids):
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "unpaired",
                    "reason": "member_not_countable_leaf",
                    "member_ids": member_ids,
                }
                continue
            # A15 paired receipts carry the member revisions they paired
            # (left_revision/right_revision beside left_id/right_id).  A stale
            # receipt must not keep a group alive after the member leaf was
            # revised (T4).  Receipts without those fields (legacy synthetic
            # fixtures) keep the old id-only validation.
            revision_mismatch: list[dict[str, Any]] = []
            for side_id_key, side_rev_key in (
                ("left_id", "left_revision"),
                ("right_id", "right_revision"),
            ):
                member_id = payload.get(side_id_key)
                declared_rev = payload.get(side_rev_key)
                if (
                    isinstance(member_id, str)
                    and member_id in active_leaves
                    and isinstance(declared_rev, int)
                    and not isinstance(declared_rev, bool)
                    and active_leaves[member_id].revision != declared_rev
                ):
                    revision_mismatch.append(
                        {
                            "member_id": member_id,
                            "receipt_revision": declared_rev,
                            "leaf_revision": active_leaves[member_id].revision,
                        }
                    )
            if revision_mismatch:
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "member_revision_mismatch",
                    "member_ids": member_ids,
                    "revision_mismatch": revision_mismatch,
                }
                continue
            side_mismatch = [
                member_id
                for member_id in member_ids
                if active_leaves[member_id].side != roles[member_id]
            ]
            if side_mismatch:
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "member_side_mismatch",
                    "member_ids": side_mismatch,
                }
                continue
            ordered_members = tuple(sorted(member_ids, key=lambda member_id: (roles[member_id] != "left", member_id)))
            ordered_roles = tuple((member_id, roles[member_id]) for member_id in ordered_members)
            start = min(active_leaves[member_id].start_ms for member_id in member_ids)
            end = max(active_leaves[member_id].end_ms for member_id in member_ids)
            available = max([end, evidence.available_at_ms] + [active_leaves[m].available_at_ms for m in member_ids])
            pairing_version = payload.get("pairing_version")
            if not isinstance(pairing_version, str):
                pairing_version = None
            mode_raw = payload.get("mode")
            mode = mode_raw.lower() if isinstance(mode_raw, str) and mode_raw else "synchronous"
            suggestion = payload.get("summary_suggestion")
            keep_side_counts = isinstance(suggestion, str) and "keep_side_counts" in suggestion
            if mode == "alternating" or keep_side_counts:
                # A15 alternating pairing: optional round relation, NOT a
                # synchronous aggregate.  Keep both leaves counted per side.
                existing_alt = alternating.get(group_event_id)
                if existing_alt is not None:
                    same_alt = (
                        existing_alt.member_ids == ordered_members
                        and existing_alt.member_roles == ordered_roles
                        and existing_alt.pairing_version == pairing_version
                    )
                    results[result_id] = {
                        "receipt_id": evidence.evidence_id,
                        "status": "duplicate" if same_alt else "rejected",
                        "reason": "alternating_relation_replayed" if same_alt else "group_event_id_conflict",
                        "group_event_id": group_event_id,
                    }
                    continue
                alternating[group_event_id] = AlternatingRelation(
                    group_event_id=group_event_id,
                    pairing_version=pairing_version,
                    member_ids=ordered_members,
                    member_roles=ordered_roles,
                    start_ms=start,
                    end_ms=end,
                    evidence_ids=(evidence.evidence_id,),
                    available_at_ms=available,
                    mode="alternating",
                    counts_as_single_event=False,
                )
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "alternating_side_counts",
                    "reason": "alternating_pair_keeps_side_counts",
                    "group_event_id": group_event_id,
                    "pairing_version": pairing_version,
                    "member_ids": list(ordered_members),
                    "counts_as_single_event": False,
                }
                continue

            group_id = _bilateral_group_key(group_event_id)
            existing = groups.get(group_id)
            if existing is not None:
                same = (
                    tuple(existing.member_ids) == tuple(sorted(member_ids, key=lambda m: (roles[m] != "left", m)))
                    and existing.roles_mapping() == roles
                )
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "duplicate" if same else "rejected",
                    "reason": "group_event_id_replayed" if same else "group_event_id_conflict",
                    "group_id": group_id,
                }
                continue
            if any(member_id in member_to_group for member_id in member_ids):
                results[result_id] = {
                    "receipt_id": evidence.evidence_id,
                    "status": "rejected",
                    "reason": "member_already_grouped",
                    "member_ids": member_ids,
                }
                continue
            group = BilateralGroup(
                id=group_id,
                revision=1,
                session_id=self.session_id,
                set_id=self.set_id,
                group_event_id=group_event_id,
                member_ids=ordered_members,
                member_roles=ordered_roles,
                start_ms=start,
                end_ms=end,
                status="confirmed",
                counts_as_single_event=True,
                source_ids=ordered_members,
                evidence_ids=(evidence.evidence_id,),
                available_at_ms=available,
                revision_time_ms=max(self._clock_ms, available),
                pairing_version=pairing_version,
                mode="synchronous",
            )
            groups[group_id] = group
            member_to_group.update({member_id: group_id for member_id in member_ids})
            results[result_id] = {
                "receipt_id": evidence.evidence_id,
                "status": "grouped",
                "group_id": group_id,
                "group_event_id": group_event_id,
                "member_ids": list(ordered_members),
            }
            new_group_ids.append(group_id)

        # Keep only still-valid groups; unchanged existing groups are reused.
        final_groups: dict[str, BilateralGroup] = {}
        for group_id, group in groups.items():
            previous = self._groups.get(group_id)
            if previous is not None and (
                previous.member_ids == group.member_ids
                and previous.member_roles == group.member_roles
                and previous.start_ms == group.start_ms
                and previous.end_ms == group.end_ms
                and previous.status == group.status
            ):
                final_groups[group_id] = previous
                if group_id in new_group_ids:
                    new_group_ids.remove(group_id)
            else:
                final_groups[group_id] = group
        self._groups = final_groups

        # Keep unchanged alternating relations (idempotent replay) or replace.
        final_alternating: dict[str, AlternatingRelation] = {}
        for relation_id, relation in alternating.items():
            previous = self._alternating_relations.get(relation_id)
            if previous is not None and (
                previous.member_ids == relation.member_ids
                and previous.member_roles == relation.member_roles
                and previous.pairing_version == relation.pairing_version
                and previous.start_ms == relation.start_ms
                and previous.end_ms == relation.end_ms
            ):
                final_alternating[relation_id] = previous
            else:
                final_alternating[relation_id] = relation
                new_alt_ids.append(relation_id)
        self._alternating_relations = final_alternating
        self._receipt_results = results
        return new_group_ids, new_alt_ids


@dataclass(frozen=True)
class _Change:
    changed: bool
    new_events: tuple[RepetitionEvent, ...] = ()
    new_replacements: tuple[ReplacementRecord, ...] = ()
    new_notices: tuple[RecomputeNotice, ...] = ()
    new_group_ids: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    new_alternating_ids: tuple[str, ...] = ()
    superseded_group_ids: tuple[str, ...] = ()


# --------------------------------------------------------------------------
# parsing helpers
# --------------------------------------------------------------------------
def _as_items(values: Any) -> list[Mapping[str, Any]]:
    if values is None:
        return []
    if isinstance(values, Mapping):
        return [values]
    if isinstance(values, str) or isinstance(values, bytes):
        raise CandidateInputError("candidate/evidence collection must be a mapping or list of mappings")
    return list(values)


def _coerce_watermark(watermark: Any) -> tuple[float, str | None, str | None, float | None]:
    session_id = None
    continuity_id = None
    available = None
    if isinstance(watermark, Mapping):
        value = watermark.get("watermark_ms")
        if value is None:
            value = watermark.get("coverage_right_ms")
        if value is None:
            value = watermark.get("value_ms")
        session_id = watermark.get("session_id")
        continuity_id = watermark.get("continuity_id") or watermark.get("path_id")
        available = watermark.get("available_at_ms")
    else:
        value = watermark
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise WatermarkInputError("watermark must be a finite number of session ms")
    if float(value) < 0:
        raise WatermarkInputError("watermark must be >= 0 ms")
    if available is not None and (
        isinstance(available, bool) or not isinstance(available, (int, float)) or not math.isfinite(float(available))
    ):
        raise WatermarkInputError("available_at_ms must be a finite number")
    return float(value), session_id, continuity_id, (float(available) if available is not None else None)


# --------------------------------------------------------------------------
# module-level default ledger (A01-frozen entry names)
# --------------------------------------------------------------------------
_default_ledger: RepetitionLedger | None = None


def configure(
    *,
    session_id: str = "sess-a09-default",
    set_id: str = "set-a09-default",
    config: RepetitionConfig | None = None,
    branch: str | None = None,
) -> RepetitionLedger:
    """Create and install the process-local default ledger (fresh state)."""

    global _default_ledger
    _default_ledger = RepetitionLedger(session_id=session_id, set_id=set_id, config=config, branch=branch)
    return _default_ledger


def get_default_ledger() -> RepetitionLedger:
    global _default_ledger
    if _default_ledger is None:
        _default_ledger = RepetitionLedger()
    return _default_ledger


def ingest_candidates(
    main: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
    flex: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
    vision: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
    evidence: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
) -> LedgerResult:
    """Module-level A01-frozen entry; delegates to the default ledger."""

    return get_default_ledger().ingest_candidates(main, flex, vision, evidence)


def resolve_pending(watermark: Any = None) -> LedgerResult:
    """Module-level A01-frozen entry; delegates to the default ledger."""

    return get_default_ledger().resolve_pending(watermark)


def active_reps() -> ActiveRepsView:
    """Module-level A01-frozen entry: events + replacements + recompute notices."""

    return get_default_ledger().active_reps()


def ingest_visual_candidates(
    candidates: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
    evidence: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
) -> LedgerResult:
    """Fifth-batch reserved module-level entry for A13 visual candidates."""

    return get_default_ledger().ingest_visual_candidates(candidates, evidence)


def ingest_pairing_receipts(
    receipts: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
    *,
    replace_existing: bool = False,
) -> LedgerResult:
    """Sixth-batch module-level entry for A15 pairing receipts."""

    return get_default_ledger().ingest_pairing_receipts(
        receipts, replace_existing=replace_existing
    )


def replan_pairing_receipts(
    receipts: Iterable[Mapping[str, Any]] | Mapping[str, Any] = (),
) -> LedgerResult:
    """Batch-7 module-level T4 entry: atomic pairing snapshot replace."""

    return get_default_ledger().replan_pairing_receipts(receipts)


__all__ = [
    "RepetitionLedger",
    "configure",
    "get_default_ledger",
    "ingest_candidates",
    "resolve_pending",
    "active_reps",
    "ingest_visual_candidates",
    "ingest_pairing_receipts",
    "replan_pairing_receipts",
]
