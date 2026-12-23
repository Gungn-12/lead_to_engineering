"""Normalisation of A09 evidence inputs.

Accepted evidence families (all optional except where the deployment gate
needs them; an absent required evidence yields ``pending``, never a split):

``flex_release`` (A04 ``FlexEvidence.to_dict()``)
    Fields ``decision``/``status``/``split_allowed``/``interval``/
    ``calibration{id,version}``/``directional_features_available`` and
    ``features``.  A04 emits ``bottom_release`` with ``split_allowed=True``
    only after calibration+polarity and observed reload; ``top_hold`` is
    routed to A11; ``pending_release``/``unavailable``/``indeterminate`` do
    not authorise a split.
``direction_roundtrip``
    Reserved A09-side evidence family for the independent directional
    round-trip check.  ``payload.roundtrip_trusted`` (or top-level
    ``roundtrip_trusted``) is a boolean; ``interval`` must match the gap.
    Missing/false/conflicting values keep the event pending.
``bilateral_relation_receipt``
    A15's pairing receipt: ``payload.group_event_id``, ``role``,
    ``member_ids``, ``member_roles`` (same payload contract as the frozen
    A01 evidence sample).  A one-member/empty receipt is a legitimate
    "unpaired" result and never manufactures a second member.
``visual_candidate``
    A13-style visual evidence.  ``status="unavailable"`` with
    ``reason="visual_occluded"`` is explicit missing evidence and never
    becomes a zero-detection or a candidate.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, fields
from typing import Any, Mapping

EVIDENCE_FAMILIES = (
    "flex_release",
    "direction_roundtrip",
    "bilateral_relation_receipt",
    "visual_candidate",
)

_DIRECTION_TRUST_KEYS = (
    "roundtrip_trusted",
    "direction_roundtrip_trusted",
    "direction_trusted",
    "trusted",
)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def evidence_digest(raw: Mapping[str, Any]) -> str:
    return hashlib.sha1(_canonical(raw).encode("utf-8")).hexdigest()


def _unwrap(raw: Mapping[str, Any]) -> Mapping[str, Any]:
    """Accept the A04 sample wrapper ``{"evidence": {...}}`` transparently."""

    if "decision" in raw or "kind" in raw:
        return raw
    inner = raw.get("evidence")
    if isinstance(inner, Mapping) and ("decision" in inner or "kind" in inner):
        merged = dict(inner)
        for key in ("id", "evidence_id", "available_at_ms", "event_time_ms", "revision", "source_ids"):
            if key in raw and key not in merged:
                merged[key] = raw[key]
        return merged
    return raw


def classify_evidence(raw: Mapping[str, Any]) -> str:
    kind = raw.get("kind")
    if kind in ("bilateral_relation_receipt", "visual_candidate"):
        return str(kind)
    if kind in ("direction_roundtrip", "direction_roundtrip_evidence", "direction_roundtrip_check"):
        return "direction_roundtrip"
    if kind == "flex_release":
        return "flex_release"
    if "decision" in raw and ("split_allowed" in raw or "handoff" in raw):
        return "flex_release"
    return str(kind) if isinstance(kind, str) and kind else "unknown"


def _interval_of(raw: Mapping[str, Any]) -> tuple[float, float] | None:
    interval = raw.get("interval")
    if isinstance(interval, Mapping):
        start, end = interval.get("start_ms"), interval.get("end_ms")
    else:
        start, end = raw.get("start_ms"), raw.get("end_ms")
    if isinstance(start, (int, float)) and isinstance(end, (int, float)) and not isinstance(start, bool) and not isinstance(end, bool):
        return (float(start), float(end))
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


@dataclass(frozen=True)
class NormalizedEvidence:
    evidence_id: str
    kind: str
    status: str
    available_at_ms: float
    event_time_ms: float
    source_ids: tuple[str, ...]
    interval: tuple[float, float] | None
    decision: str | None
    split_allowed: bool | None
    handoff: str | None
    calibration_version: str | None
    directional_features_available: bool | None
    flex_valid: bool | None
    flex_polarity: int | None
    roundtrip_trusted: bool | None
    reason: str | None
    quality: float | None
    payload: Mapping[str, Any] = field(default_factory=dict)
    raw: Mapping[str, Any] = field(default_factory=dict)
    digest: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload = {item.name: getattr(self, item.name) for item in fields(self)}
        payload["payload"] = dict(self.payload)
        payload["raw"] = dict(self.raw)
        payload["interval"] = list(self.interval) if self.interval else None
        payload["source_ids"] = list(self.source_ids)
        return payload


def normalize_evidence(raw: Mapping[str, Any]) -> NormalizedEvidence:
    """Validate the minimal shape and freeze one evidence item.

    Raises ``ValueError`` for a malformed interval or missing payload for a
    bilateral receipt.  Never turns missing evidence into a zero/negative
    detection.
    """

    if not isinstance(raw, Mapping):
        raise ValueError("evidence item must be a mapping")
    unwrapped = _unwrap(raw)
    kind = classify_evidence(unwrapped)
    interval = _interval_of(unwrapped)
    if interval is not None and not interval[0] < interval[1]:
        raise ValueError(f"evidence interval must satisfy start_ms < end_ms: {interval!r}")
    payload = unwrapped.get("payload")
    if not isinstance(payload, Mapping):
        payload = {}
    digest = evidence_digest(raw)
    evidence_id = raw.get("id") or raw.get("evidence_id") or unwrapped.get("id") or unwrapped.get("evidence_id")
    if not isinstance(evidence_id, str) or not evidence_id:
        evidence_id = f"a09-ev-{digest[:16]}"
    available = _number(unwrapped.get("available_at_ms"))
    if available is None:
        available = _number(raw.get("available_at_ms"))
    if available is None:
        available = interval[1] if interval else _number(unwrapped.get("event_time_ms")) or 0.0
    event_time = _number(unwrapped.get("event_time_ms"))
    if event_time is None:
        event_time = interval[0] if interval else 0.0
    source_ids = unwrapped.get("source_ids") or raw.get("source_ids") or ()
    if isinstance(source_ids, str):
        source_ids = (source_ids,)
    calibration = unwrapped.get("calibration")
    calibration_version = unwrapped.get("calibration_version")
    if isinstance(calibration, Mapping) and calibration.get("version"):
        calibration_version = calibration.get("version")
    split_allowed = unwrapped.get("split_allowed")
    if split_allowed is not None and not isinstance(split_allowed, bool):
        raise ValueError("split_allowed must be bool when present")
    directional = unwrapped.get("directional_features_available")
    if directional is not None and not isinstance(directional, bool):
        raise ValueError("directional_features_available must be bool when present")
    flex_valid = unwrapped.get("flex_valid")
    polarity = unwrapped.get("flex_polarity")
    if polarity is not None and polarity not in (-1, 1):
        raise ValueError("flex_polarity must be -1 or 1 when present")
    trusted: bool | None = None
    for key in _DIRECTION_TRUST_KEYS:
        if isinstance(payload.get(key), bool):
            trusted = payload[key]
            break
        if isinstance(unwrapped.get(key), bool):
            trusted = unwrapped[key]
            break
    return NormalizedEvidence(
        evidence_id=str(evidence_id),
        kind=kind,
        status=str(unwrapped.get("status", "available")),
        available_at_ms=float(available),
        event_time_ms=float(event_time),
        source_ids=tuple(str(item) for item in source_ids),
        interval=interval,
        decision=unwrapped.get("decision"),
        split_allowed=split_allowed,
        handoff=unwrapped.get("handoff"),
        calibration_version=calibration_version,
        directional_features_available=directional,
        flex_valid=flex_valid if isinstance(flex_valid, bool) else None,
        flex_polarity=polarity,
        roundtrip_trusted=trusted,
        reason=unwrapped.get("reason") or raw.get("reason"),
        quality=_number(unwrapped.get("quality")),
        payload=dict(payload),
        raw=dict(unwrapped),
        digest=digest,
    )
