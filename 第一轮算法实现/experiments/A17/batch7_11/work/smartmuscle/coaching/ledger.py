"""A16 optional state owner: frozen snapshot revisions and append-only prompts.

``CoachingLedger`` is the explicit stateful adapter around the four A16 pure
entries.  It owns:

* observation revision history (for as-of snapshots and revision invalidation);
* snapshot families with monotonically increasing revisions;
* an append-only feedback/decision log (never rewritten by re-review);
* message idempotency, session switch, stream-reset and out-of-order gates.

A00 remains the owner of session routing and its own ``_prompt_log`` store.
This ledger never mutates an already returned snapshot or feedback record.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from .arbitration import (
    _history_entries,
    decide_feedback as _pure_decide_feedback,
)
from .config import CoachingConfig, load_config
from .errors import CoachingInputError
from .reference import (
    build_snapshot_from_draft,
    evaluate_reference_draft,
    normalize_observation,
)
from .review import review_response as _pure_review_response
from .types import (
    FeedbackDecision,
    LedgerTransition,
    ReferenceSnapshot,
    ReferenceUpdate,
    ReviewResult,
)
from .util import (
    as_float,
    canonical_json,
    digest,
    digest_text,
)

_INHERITED_OBS_FIELDS = (
    "rep_id",
    "set_id",
    "session_id",
    "subject_id",
    "phase",
    "event_version",
    "event_time_ms",
    "available_at_ms",
    "revision",
    "conditions",
    "day_id",
    "valid",
    "emg_clean",
    "domain",
    "measurement_definition",
    "exclude_reason",
)


class CoachingLedger:
    """Explicit instance-owned A16 state (no module-level default ledger)."""

    def __init__(
        self,
        session_id: str | None = None,
        *,
        config: CoachingConfig | None = None,
    ) -> None:
        self._config = config or load_config()
        self._session_id = session_id
        self._epoch = 0
        self._observations: list[dict[str, Any]] = []
        self._seen_messages: dict[str, str] = {}
        self._seen_contents: dict[str, str] = {}
        self._watermark_ms: float | None = None
        self._snapshot_families: dict[str, dict[str, Any]] = {}
        self._decision_entries: list[dict[str, Any]] = []
        self._feedback_entries: list[dict[str, Any]] = []
        self._decisions_by_dedupe: dict[str, FeedbackDecision] = {}
        self._decisions_by_message: dict[str, FeedbackDecision] = {}
        self._review_entries: list[dict[str, Any]] = []
        self._n_updates = 0

    # -------------------------------------------------------------- properties
    @property
    def session_id(self) -> str | None:
        return self._session_id

    @property
    def epoch(self) -> int:
        return self._epoch

    @property
    def watermark_ms(self) -> float | None:
        return self._watermark_ms

    def snapshot(self) -> dict[str, Any]:
        families = [
            {
                "snapshot_id": family_id,
                "revision": state["revision"],
                "n_snapshots": len(state["all"]),
                "latest_as_of_ms": state["all"][-1].as_of_ms if state["all"] else None,
            }
            for family_id, state in sorted(self._snapshot_families.items())
        ]
        return {
            "session_id": self._session_id,
            "epoch": self._epoch,
            "watermark_ms": self._watermark_ms,
            "n_observations": len(self._observations),
            "n_updates": self._n_updates,
            "snapshot_families": families,
            "n_decision_entries": len(self._decision_entries),
            "n_feedback_entries": len(self._feedback_entries),
            "n_review_entries": len(self._review_entries),
        }

    # ------------------------------------------------------------- reset scope
    def start_session(self, session_id: str) -> LedgerTransition:
        if not isinstance(session_id, str) or not session_id.strip():
            raise CoachingInputError("invalid_session_id", "session_id must be a non-empty string")
        previous = self._session_id
        self._session_id = session_id
        self._epoch += 1
        self._observations.clear()
        self._snapshot_families.clear()
        self._seen_messages.clear()
        self._seen_contents.clear()
        self._watermark_ms = None
        return LedgerTransition(
            operation="start_session",
            status="session_switched",
            accepted=True,
            changed=True,
            session_id=self._session_id,
            epoch=self._epoch,
            diagnostics={
                "previous_session_id": previous,
                "kept_feedback_entries": len(self._feedback_entries),
                "kept_decision_entries": len(self._decision_entries),
            },
        )

    def reset_stream(self, reason: str = "stream_lost") -> LedgerTransition:
        self._watermark_ms = None
        self._epoch += 1
        return LedgerTransition(
            operation="reset_stream",
            status="stream_reset",
            accepted=True,
            changed=True,
            session_id=self._session_id,
            epoch=self._epoch,
            reason=str(reason),
            diagnostics={
                "watermark_reset": True,
                "kept_observations": len(self._observations),
                "kept_feedback_entries": len(self._feedback_entries),
                "kept_seen_messages": len(self._seen_messages),
            },
        )

    # ------------------------------------------------------------- snapshots
    def get_reference(self, context: Mapping[str, Any], as_of: float) -> ReferenceSnapshot:
        if not isinstance(context, Mapping):
            raise CoachingInputError("invalid_context", "context must be a mapping")
        context_session = context.get("session_id")
        if (
            context_session is not None
            and self._session_id is not None
            and str(context_session) != self._session_id
        ):
            raise CoachingInputError("session_mismatch", "context.session_id is not the active ledger session")
        as_of_ms = as_float(as_of, "as_of")
        draft = evaluate_reference_draft(context, as_of_ms, self._observations, self._config)
        family_id = "a16ref-" + digest_text(draft["family_signature"], length=20)
        content_digest = digest(draft, length=40)
        state = self._snapshot_families.setdefault(
            family_id, {"revision": 0, "by_digest": {}, "all": []}
        )
        if content_digest in state["by_digest"]:
            return state["by_digest"][content_digest]
        revision = state["revision"] + 1
        snapshot = build_snapshot_from_draft(draft, family_id, revision, self._config)
        state["revision"] = revision
        state["by_digest"][content_digest] = snapshot
        state["all"].append(snapshot)
        return snapshot

    def snapshots(self) -> tuple[ReferenceSnapshot, ...]:
        out: list[ReferenceSnapshot] = []
        for state in self._snapshot_families.values():
            out.extend(state["all"])
        out.sort(key=lambda item: (item.snapshot_id, item.revision))
        return tuple(out)

    # ----------------------------------------------------------- observation
    def update_reference(
        self, rep: Mapping[str, Any], *, message_id: str | None = None
    ) -> ReferenceUpdate:
        if not isinstance(rep, Mapping):
            raise CoachingInputError("invalid_rep", "rep must be a mapping")

        rep_session = rep.get("session_id")
        if rep_session is not None:
            rep_session = str(rep_session)
            if self._session_id is None:
                self._session_id = rep_session
            elif rep_session != self._session_id:
                return ReferenceUpdate(
                    accepted=False,
                    status="rejected",
                    reason="session_mismatch",
                    session_id=self._session_id,
                    rep_id=rep.get("rep_id"),
                    watermark_ms=self._watermark_ms,
                    epoch=self._epoch,
                )
        if rep.get("suspected_merge") is True:
            return ReferenceUpdate(
                accepted=False,
                status="frozen",
                reason="suspected_merge_frozen",
                session_id=self._session_id,
                rep_id=rep.get("rep_id"),
                watermark_ms=self._watermark_ms,
                epoch=self._epoch,
            )
        if rep.get("confirmed") is False or rep.get("status") == "pending_confirmation":
            return ReferenceUpdate(
                accepted=False,
                status="rejected",
                reason="pending_confirmation",
                session_id=self._session_id,
                rep_id=rep.get("rep_id"),
                watermark_ms=self._watermark_ms,
                epoch=self._epoch,
            )
        if rep.get("status") in {"superseded", "retracted"}:
            return ReferenceUpdate(
                accepted=False,
                status="rejected",
                reason="invalid_rep",
                session_id=self._session_id,
                rep_id=rep.get("rep_id"),
                watermark_ms=self._watermark_ms,
                epoch=self._epoch,
            )

        raw_list = rep.get("observations")
        if raw_list is None:
            raw_list = rep.get("reference_inputs")
        if raw_list is None and "metric_key" in rep:
            raw_list = [rep]
        if raw_list is None:
            raw_list = []
        if isinstance(raw_list, Mapping):
            raw_list = [raw_list]
        if not isinstance(raw_list, (list, tuple)) or not raw_list:
            return ReferenceUpdate(
                accepted=False,
                status="rejected",
                reason="no_observations",
                session_id=self._session_id,
                rep_id=rep.get("rep_id"),
                watermark_ms=self._watermark_ms,
                epoch=self._epoch,
            )

        defaults: dict[str, Any] = {}
        for key in _INHERITED_OBS_FIELDS:
            if key in rep and rep[key] is not None:
                defaults[key] = rep[key]
        if self._session_id is not None and "session_id" not in defaults:
            defaults["session_id"] = self._session_id

        normalized = [normalize_observation(item, defaults) for item in raw_list]
        message_digest = digest(normalized, length=40)

        if message_id is not None:
            if not isinstance(message_id, str) or not message_id:
                raise CoachingInputError("invalid_message_id", "message_id must be a non-empty string")
            prior = self._seen_messages.get(message_id)
            if prior is not None:
                if prior == message_digest:
                    return ReferenceUpdate(
                        accepted=False,
                        status="duplicate_message",
                        reason="same_message_id_and_content",
                        session_id=self._session_id,
                        rep_id=rep.get("rep_id"),
                        watermark_ms=self._watermark_ms,
                        epoch=self._epoch,
                    )
                return ReferenceUpdate(
                    accepted=False,
                    status="duplicate_conflict",
                    reason="same_message_id_different_content",
                    session_id=self._session_id,
                    rep_id=rep.get("rep_id"),
                    watermark_ms=self._watermark_ms,
                    epoch=self._epoch,
                )
        prior_content_id = self._seen_contents.get(message_digest)
        if prior_content_id is not None:
            return ReferenceUpdate(
                accepted=False,
                status="duplicate_content",
                reason="same_observation_content_already_accepted",
                session_id=self._session_id,
                rep_id=rep.get("rep_id"),
                watermark_ms=self._watermark_ms,
                epoch=self._epoch,
            )

        # Build a lineage index over committed data and simulate this message.
        lineage: dict[tuple[str, str, str], dict[str, Any]] = {}
        for item in self._observations:
            key = (item["rep_id"], item["metric_key"], item["phase"])
            entry = lineage.setdefault(key, {"max_rev": 0, "by_rev": {}})
            entry["max_rev"] = max(entry["max_rev"], item["revision"])
            entry["by_rev"].setdefault(item["revision"], []).append(item)

        pending: list[dict[str, Any]] = []
        superseded_ids: list[str] = []
        rejected: list[dict[str, Any]] = []
        duplicates: list[dict[str, Any]] = []
        temp_watermark = self._watermark_ms
        for obs in normalized:
            key = (obs["rep_id"], obs["metric_key"], obs["phase"])
            entry = lineage.setdefault(key, {"max_rev": 0, "by_rev": {}})
            obs_digest = canonical_json(obs)
            existing_same_rev = entry["by_rev"].get(obs["revision"], [])
            if existing_same_rev:
                if any(canonical_json(item) == obs_digest for item in existing_same_rev):
                    duplicates.append(
                        {
                            "observation_id": obs["observation_id"],
                            "revision": obs["revision"],
                            "reason": "duplicate_observation_revision",
                        }
                    )
                    continue
                rejected.append(
                    {
                        "observation_id": obs["observation_id"],
                        "revision": obs["revision"],
                        "reason": "revision_conflict",
                    }
                )
                continue
            if obs["revision"] < entry["max_rev"]:
                rejected.append(
                    {
                        "observation_id": obs["observation_id"],
                        "revision": obs["revision"],
                        "reason": "stale_revision",
                    }
                )
                continue
            if entry["max_rev"] > 0:
                latest_same_lineage = entry["by_rev"][entry["max_rev"]]
                latest_available = max(item["available_at_ms"] for item in latest_same_lineage)
                if obs["available_at_ms"] < latest_available:
                    rejected.append(
                        {
                            "observation_id": obs["observation_id"],
                            "revision": obs["revision"],
                            "reason": "revision_available_before_previous",
                        }
                    )
                    continue
            if temp_watermark is not None and obs["available_at_ms"] < temp_watermark:
                rejected.append(
                    {
                        "observation_id": obs["observation_id"],
                        "revision": obs["revision"],
                        "reason": "out_of_order_arrival",
                    }
                )
                continue
            if entry["max_rev"] > 0:
                superseded_ids.extend(
                    item["observation_id"] for item in entry["by_rev"][entry["max_rev"]]
                )
            pending.append(obs)
            entry["by_rev"][obs["revision"]] = [obs]
            entry["max_rev"] = obs["revision"]
            temp_watermark = (
                obs["available_at_ms"]
                if temp_watermark is None
                else max(temp_watermark, obs["available_at_ms"])
            )

        if rejected:
            return ReferenceUpdate(
                accepted=False,
                status="rejected",
                reason=str(rejected[0]["reason"]),
                session_id=self._session_id,
                rep_id=rep.get("rep_id"),
                rejected_observations=tuple(rejected + duplicates),
                watermark_ms=self._watermark_ms,
                epoch=self._epoch,
            )
        if not pending:
            return ReferenceUpdate(
                accepted=False,
                status="duplicate",
                reason="duplicate_observation_revision",
                session_id=self._session_id,
                rep_id=rep.get("rep_id"),
                rejected_observations=tuple(duplicates),
                watermark_ms=self._watermark_ms,
                epoch=self._epoch,
            )

        self._observations.extend(pending)
        self._n_updates += 1
        self._watermark_ms = temp_watermark
        if message_id is not None:
            self._seen_messages[message_id] = message_digest
        self._seen_contents[message_digest] = message_id or ""
        return ReferenceUpdate(
            accepted=True,
            status="accepted",
            reason=None,
            session_id=self._session_id,
            rep_id=rep.get("rep_id"),
            accepted_observations=tuple(item["observation_id"] for item in pending),
            superseded_observations=tuple(dict.fromkeys(superseded_ids)),
            rejected_observations=tuple(duplicates),
            watermark_ms=self._watermark_ms,
            epoch=self._epoch,
        )

    # ------------------------------------------------------------- feedback
    def decide_feedback(
        self,
        rep: Mapping[str, Any],
        evidence: Any,
        history: Any = None,
        *,
        snapshot: Any | None = None,
    ) -> FeedbackDecision:
        explicit = _history_entries(history)
        combined: list[dict[str, Any]] = [dict(item) for item in self._decision_entries] + explicit
        decision = _pure_decide_feedback(
            rep,
            evidence,
            combined,
            config=self._config,
            snapshot=snapshot,
        )
        message_id = rep.get("message_id") if isinstance(rep, Mapping) else None
        if decision.duplicate:
            return decision
        if decision.status == "issued" and decision.feedback is not None and decision.dedupe_key:
            existing = self._decisions_by_dedupe.get(decision.dedupe_key)
            if existing is not None:
                return replace(
                    existing,
                    duplicate=True,
                    status="duplicate",
                    reason="duplicate_dedupe_key",
                )
            frozen = decision.to_dict()
            self._decision_entries.append(frozen)
            self._feedback_entries.append(frozen)
            self._decisions_by_dedupe[decision.dedupe_key] = decision
            if isinstance(message_id, str) and message_id:
                self._decisions_by_message[message_id] = decision
            return decision

        frozen = decision.to_dict()
        self._decision_entries.append(frozen)
        if isinstance(message_id, str) and message_id:
            self._decisions_by_message[message_id] = decision
        return decision

    def feedback_log(self) -> tuple[dict[str, Any], ...]:
        """Deep-copied append-only prompt log (issued decisions only)."""

        import copy

        return tuple(copy.deepcopy(item) for item in self._feedback_entries)

    def decision_log(self) -> tuple[dict[str, Any], ...]:
        """Deep-copied append-only suppression/decision log (all decisions)."""

        import copy

        return tuple(copy.deepcopy(item) for item in self._decision_entries)

    def review_log(self) -> tuple[dict[str, Any], ...]:
        import copy

        return tuple(copy.deepcopy(item) for item in self._review_entries)

    def review_response(self, prompt: Mapping[str, Any], subsequent_reps: Any) -> ReviewResult:
        result = _pure_review_response(prompt, subsequent_reps, config=self._config)
        if not any(item.get("review_id") == result.review_id for item in self._review_entries):
            self._review_entries.append(result.to_dict())
        return result


def update_reference(
    rep: Mapping[str, Any],
    *,
    ledger: CoachingLedger | None = None,
    config: CoachingConfig | None = None,
) -> ReferenceUpdate:
    """Public entry.

    Stateful use passes ``ledger=`` (or calls ``ledger.update_reference``).
    Without a ledger the input is validated and the same typed update result
    is returned against an ephemeral state; nothing is persisted.
    """

    if ledger is not None:
        return ledger.update_reference(rep)
    ephemeral = CoachingLedger(config=config)
    return ephemeral.update_reference(rep)


__all__ = ["CoachingLedger", "update_reference"]
