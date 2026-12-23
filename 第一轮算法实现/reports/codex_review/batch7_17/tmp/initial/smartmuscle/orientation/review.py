"""``review_class(features, initial) -> PoseReview``.

Optional, **advisory** pose review for ``bench`` vs ``shoulder_press`` only.

Rules of engagement (from the A06 task book):

* the final class always belongs to A10 — A06 returns evidence with
  ``applied=False`` and never writes a classification result;
* the default is to keep the initial class: without a *frozen* review rule
  and a *same-fold, same-prediction-segment* gain report showing strictly
  positive net gain, ``override_enabled`` is False and the recommended class
  is the initial class;
* the review never reads a truth label.  Only ``initial``'s predicted class
  (and its availability) is used; any ``true_class`` / ``label`` keys that
  might be present in a caller mapping are ignored;
* a pose-vs-initial mismatch is reported as ``class_conflict=True`` in the
  returned evidence (the optional ``pose_class`` is diagnostic when override
  is not enabled).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping

from .config import resolve_config
from .errors import OrientationInputError, ReviewPolicyError
from .types import PoseReview

ALL_CLASSES = ("bench", "curl", "fly", "lateral_raise", "shoulder_press")
REVIEWABLE_CLASSES = ("bench", "shoulder_press")
REVIEW_SOURCE = "a06_pose_review"

THRESHOLD_FEATURES = (
    "peak_tilt_deg",
    "start_tilt_deg",
    "end_tilt_deg",
    "rotation_angle_deg",
    "axis_gravity_angle_deg",
)

_EVIDENCE_KEYS = (
    "rep_id",
    "start_ms",
    "end_ms",
    "status",
    "reason",
    "mode",
    "n_samples",
    "expected_samples",
    "coverage",
    "quality",
    "motion_level",
    "mount_used",
    "heading_reliable",
    "rotation_angle_deg",
    "rotation_axis_world",
    "rotation_axis_body",
    "axis_gravity_angle_deg",
    "axis_reason",
    "start_tilt_deg",
    "end_tilt_deg",
    "tilt_change_deg",
    "tilt_reason",
    "gravity_change_deg",
    "peak_tilt_deg",
    "peak_tilt_t_ms",
    "start_up_sensor",
    "end_up_sensor",
    "source_ids",
    "feature_version",
)


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _extract_initial(initial: Any) -> tuple[str | None, str]:
    """Return ``(predicted_class, availability_status)``; truth keys ignored."""

    if initial is None:
        return None, "unavailable"
    if isinstance(initial, str):
        return (initial if initial in ALL_CLASSES else None), "available"
    cls = _get(initial, "predicted_class", None)
    status = _get(initial, "status", "available")
    if status is None:
        status = "available"
    if not isinstance(status, str):
        status = "available"
    if cls is None or not isinstance(cls, str) or cls not in ALL_CLASSES:
        return None, status
    return cls, status


def _feature_evidence(features: Any) -> dict[str, Any]:
    return {key: _plain(_get(features, key)) for key in _EVIDENCE_KEYS if _get(features, key) is not None} | {
        "source_ids": _plain(_get(features, "source_ids", ()) or ())
    }


def _base_review(
    *,
    status: str,
    reason: str,
    initial_class: str | None,
    recommended_class: str | None,
    eligible: bool,
    pose_class: str | None = None,
    confidence: float | None = None,
    class_conflict: bool = False,
    overridden: bool = False,
    override_enabled: bool = False,
    policy_version: str | None = None,
    gain_report: Mapping[str, Any] | None = None,
    evidence: Mapping[str, Any] | None = None,
    config_version: str,
) -> PoseReview:
    return PoseReview(
        status=status,
        reason=reason,
        initial_class=initial_class,
        recommended_class=recommended_class,
        pose_class=pose_class,
        confidence=confidence,
        eligible=eligible,
        class_conflict=class_conflict,
        applied=False,
        override_enabled=override_enabled,
        policy_version=policy_version,
        gain_report=gain_report,
        evidence=dict(evidence or {}),
        source=REVIEW_SOURCE,
        config_version=config_version,
    )


def validate_review_policy(policy: Any) -> Mapping[str, Any]:
    """Structural validation of a review policy (raises ``ReviewPolicyError``)."""

    if not isinstance(policy, Mapping):
        raise ReviewPolicyError("review policy must be a mapping", code="review_policy_invalid")
    version = policy.get("policy_version")
    if not isinstance(version, str) or not version:
        raise ReviewPolicyError("review policy needs a non-empty policy_version", code="review_policy_invalid")
    rule = policy.get("rule")
    if not isinstance(rule, Mapping):
        raise ReviewPolicyError("review policy needs a rule mapping", code="review_policy_invalid")
    kind = rule.get("kind")
    if kind != "tilt_threshold":
        raise ReviewPolicyError(f"unsupported review rule kind: {kind!r}", code="review_policy_invalid")
    feature = rule.get("feature")
    if feature not in THRESHOLD_FEATURES:
        raise ReviewPolicyError(f"unsupported review feature: {feature!r}", code="review_policy_invalid")
    threshold = rule.get("threshold_deg")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(float(threshold)):
        raise ReviewPolicyError("rule.threshold_deg must be a finite number", code="review_policy_invalid")
    above = rule.get("above_class")
    below = rule.get("below_class")
    if above not in REVIEWABLE_CLASSES or below not in REVIEWABLE_CLASSES or above == below:
        raise ReviewPolicyError(
            "rule above_class/below_class must be distinct bench/shoulder_press classes",
            code="review_policy_invalid",
        )
    for key in ("min_quality", "min_coverage"):
        value = rule.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise ReviewPolicyError(f"rule.{key} must be numeric", code="review_policy_invalid")
    if "frozen" in policy and not isinstance(policy["frozen"], bool):
        raise ReviewPolicyError("policy.frozen must be boolean", code="review_policy_invalid")
    return policy


def override_gate(policy: Any, config: Mapping[str, Any] | None = None) -> tuple[bool, str]:
    """Return ``(override_enabled, reason)``; fail closed on any missing evidence."""

    validate_review_policy(policy)
    if policy.get("frozen") is not True:
        return False, "review_rule_not_frozen"
    gain = policy.get("gain_report")
    if not isinstance(gain, Mapping):
        return False, "gain_report_missing"
    if gain.get("same_fold") is not True:
        return False, "gain_report_not_same_fold"
    if gain.get("same_segments") is not True:
        return False, "gain_report_not_same_segments"
    if gain.get("truth_fields_used_for_routing", True) is not False:
        return False, "gain_report_truth_routing_unsafe"
    try:
        n_reviewable = int(gain.get("n_reviewable", 0))
        corrected = int(gain.get("corrected", 0))
        new_wrong = int(gain.get("new_wrong", 0))
        coverage = float(gain.get("coverage", 0.0))
    except (TypeError, ValueError):
        return False, "gain_report_malformed"
    net = corrected - new_wrong
    if "net_gain" in gain:
        try:
            if int(gain["net_gain"]) != net:
                return False, "gain_report_net_gain_inconsistent"
        except (TypeError, ValueError):
            return False, "gain_report_malformed"
    if n_reviewable <= 0:
        return False, "gain_report_empty"
    if corrected <= 0 or net <= 0:
        return False, "no_positive_net_gain"
    if not math.isfinite(coverage) or coverage <= 0.0:
        return False, "gain_report_coverage_zero"
    return True, "frozen_positive_net_gain"


def _apply_threshold_rule(features: Any, rule: Mapping[str, Any]) -> tuple[str | None, str | None]:
    value = _get(features, rule["feature"])
    if value is None or isinstance(value, bool):
        return None, "pose_feature_missing_for_rule"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None, "pose_feature_missing_for_rule"
    if not math.isfinite(v):
        return None, "pose_feature_missing_for_rule"
    if v >= float(rule["threshold_deg"]):
        return str(rule["above_class"]), None
    return str(rule["below_class"]), None


def review_class(
    features: Any,
    initial: Any,
    *,
    policy: Any = None,
    config: Mapping[str, Any] | None = None,
) -> PoseReview:
    """Return optional, advisory pose-review evidence for a classification.

    Parameters
    ----------
    features
        ``OrientationFeatures`` (or mapping with the same keys) from
        :func:`describe_orientation`.
    initial
        A10 result: object/mapping with ``predicted_class`` (and optional
        ``status``) or a class label string.  Truth / label keys are ignored.
    policy
        Optional review policy mapping (see :func:`validate_review_policy`).
        ``None`` (default) means no frozen rule exists → keep initial class.
    config
        Optional config override.

    Returns
    -------
    PoseReview
        ``applied`` is always False.  ``recommended_class`` is the class A06
        advises (initial unless an explicitly frozen, positive-gain policy is
        supplied).  ``class_conflict`` reports a pose-vs-initial mismatch.
    """

    cfg = resolve_config(config)
    cfg_version = str(cfg["config_version"])
    initial_class, initial_status = _extract_initial(initial)
    evidence = _feature_evidence(features) if features is not None else {}

    if initial_status != "available" or initial_class is None:
        return _base_review(
            status="not_applicable",
            reason="initial_class_unavailable",
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=False,
            evidence=evidence,
            config_version=cfg_version,
        )

    reviewable = tuple(cfg["review"]["reviewable_classes"])
    if initial_class not in reviewable:
        return _base_review(
            status="not_applicable",
            reason="initial_class_not_reviewable",
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=False,
            evidence=evidence,
            config_version=cfg_version,
        )

    # feature availability gates ------------------------------------------
    f_status = _get(features, "status") if features is not None else None
    if features is None or f_status != "available":
        reason = str(_get(features, "reason") or "pose_features_unavailable")
        return _base_review(
            status="unavailable",
            reason=reason,
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=False,
            evidence=evidence,
            config_version=cfg_version,
        )
    try:
        quality = float(_get(features, "quality", 0.0))
        coverage = float(_get(features, "coverage", 0.0))
    except (TypeError, ValueError):
        quality = coverage = 0.0
    if quality < float(cfg["review"]["min_quality"]):
        return _base_review(
            status="unavailable",
            reason="pose_quality_below_threshold",
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=False,
            evidence=evidence,
            config_version=cfg_version,
        )
    if coverage < float(cfg["review"]["min_coverage"]):
        return _base_review(
            status="unavailable",
            reason="pose_coverage_below_threshold",
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=False,
            evidence=evidence,
            config_version=cfg_version,
        )
    if _get(features, "motion_level") == "low":
        return _base_review(
            status="unavailable",
            reason="low_motion_amplitude",
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=False,
            evidence=evidence,
            config_version=cfg_version,
        )
    if _get(features, "motion_level") == "unknown":
        return _base_review(
            status="unavailable",
            reason="pose_motion_unknown",
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=False,
            evidence=evidence,
            config_version=cfg_version,
        )

    # eligible from here on ------------------------------------------------
    if policy is None:
        return _base_review(
            status="advisory",
            reason="review_rule_not_frozen",
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=True,
            evidence=evidence,
            config_version=cfg_version,
        )

    validate_review_policy(policy)
    rule = policy["rule"]
    # policy-local quality / coverage gates are stricter, never weaker
    try:
        if quality < float(rule.get("min_quality", cfg["review"]["min_quality"])):
            return _base_review(
                status="unavailable",
                reason="pose_quality_below_rule_threshold",
                initial_class=initial_class,
                recommended_class=initial_class,
                eligible=False,
                evidence=evidence,
                policy_version=str(policy.get("policy_version")),
                config_version=cfg_version,
            )
        if coverage < float(rule.get("min_coverage", cfg["review"]["min_coverage"])):
            return _base_review(
                status="unavailable",
                reason="pose_coverage_below_rule_threshold",
                initial_class=initial_class,
                recommended_class=initial_class,
                eligible=False,
                evidence=evidence,
                policy_version=str(policy.get("policy_version")),
                config_version=cfg_version,
            )
    except (TypeError, ValueError):
        pass

    pose_class, rule_issue = _apply_threshold_rule(features, rule)
    if rule_issue is not None or pose_class is None:
        return _base_review(
            status="unavailable",
            reason=rule_issue or "pose_feature_missing_for_rule",
            initial_class=initial_class,
            recommended_class=initial_class,
            eligible=False,
            evidence=evidence,
            policy_version=str(policy.get("policy_version")),
            config_version=cfg_version,
        )

    enabled, gate_reason = override_gate(policy, cfg)
    conflict = pose_class != initial_class
    recommended = pose_class if enabled else initial_class
    confidence = rule.get("confidence")
    if confidence is not None:
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            confidence = None

    return _base_review(
        status="advisory",
        reason="override_enabled" if enabled else gate_reason,
        initial_class=initial_class,
        recommended_class=recommended,
        pose_class=pose_class,
        confidence=confidence,
        class_conflict=conflict,
        eligible=True,
        override_enabled=enabled,
        policy_version=str(policy.get("policy_version")),
        gain_report=dict(policy["gain_report"]) if isinstance(policy.get("gain_report"), Mapping) else None,
        evidence=evidence,
        config_version=cfg_version,
    )


def load_review_policy(path: str | Path) -> dict[str, Any]:
    """Load and structurally validate a review policy JSON file."""

    p = Path(path)
    if not p.is_file():
        raise OrientationInputError(f"review policy not found: {p}", code="review_policy_not_found")
    try:
        policy = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReviewPolicyError(f"cannot read review policy: {exc}", code="review_policy_invalid") from exc
    validate_review_policy(policy)
    return policy


__all__ = [
    "ALL_CLASSES",
    "REVIEWABLE_CLASSES",
    "REVIEW_SOURCE",
    "load_review_policy",
    "override_gate",
    "review_class",
    "validate_review_policy",
]
