"""Offline given-segment assessment and the reserved A09 auto-segment entry."""
from __future__ import annotations

from dataclasses import dataclass
import math

from .features import FeatureVector, extract_given_segment_features
from .models import QualityModel
from .restrictions import AffectedMetricsDirective, NO_EFFECT, pause_emg_comparisons
from .types import AutoSegment, RawRecording, RepWindow


@dataclass(frozen=True)
class RepAssessment:
    """A probability + explicit scope of the paused EMG comparison.

    This object is a quality result only.  It has no count/retract/reset API;
    a consumer must never turn a ``contaminated`` assessment into a deleted
    repetition.  ``is_contaminated=None`` means the model or feature input was
    explicitly refused rather than declaring the repetition clean.
    """

    rep_id: str | None
    boundary_source: str
    model_id: str
    model_version: str
    feature_set: int
    probability: float | None
    threshold: float
    is_contaminated: bool | None
    status: str
    reason: str
    features: FeatureVector
    affected_metrics: AffectedMetricsDirective

    @property
    def restricted_metric_keys(self) -> tuple[str, ...]:
        """Mirror of the directive's restricted families for easy gating."""

        return self.affected_metrics.restricted_metric_keys

    def to_dict(self) -> dict[str, object]:
        return {
            "rep_id": self.rep_id,
            "boundary_source": self.boundary_source,
            "model_id": self.model_id,
            "model_version": self.model_version,
            "feature_set": self.feature_set,
            "probability": self.probability,
            "threshold": self.threshold,
            "is_contaminated": self.is_contaminated,
            "status": self.status,
            "reason": self.reason,
            "features": self.features.to_dict(),
            "affected_metrics": self.affected_metrics.to_dict(),
        }


def _refused(
    *,
    rep: RepWindow,
    model: QualityModel,
    features: FeatureVector,
    reason: str,
) -> RepAssessment:
    return RepAssessment(
        rep_id=rep.rep_id,
        boundary_source=rep.boundary_source,
        model_id=model.model_id,
        model_version=model.model_version,
        feature_set=model.feature_set,
        probability=None,
        threshold=float(model.threshold),
        is_contaminated=None,
        status="unavailable",
        reason=reason,
        features=features,
        affected_metrics=NO_EFFECT,
    )


def assess_rep(raw: RawRecording, rep: RepWindow, model: QualityModel) -> RepAssessment:
    """Assess one confirmed boundary and return a model probability.

    Parameters
    ----------
    raw:
        Native 500/100/50 Hz raw slices and their session-time origins.  EMG
        and optional cross-modal arrays are read only.
    rep:
        Half-open session interval [start_ms,end_ms) and its explicit boundary
        source.  ``given`` is allowed only for the offline baseline study;
        ``a09_auto`` requires a model fitted with that same boundary source.
    model:
        A ready ``QualityModel`` from ``fit_quality`` (or its persisted
        round-trip).  A refused model yields no numeric probability.

    Returns
    -------
    RepAssessment
        ``probability`` is P(saved contact-artifact flag), in [0,1], or None.
        A hit (probability >=0.5) pauses only ``emg.local.*`` and
        ``emg.cross_modal.*`` local comparison; it never changes a count or
        the input samples.  If no rep id can localize the hit, its directive
        scope is the whole session rather than a guessed repetition.
    """

    if not isinstance(raw, RawRecording):
        raise TypeError("raw must be a smartmuscle.emg_quality.RawRecording")
    if not isinstance(rep, RepWindow):
        raise TypeError("rep must be a smartmuscle.emg_quality.RepWindow")
    if not isinstance(model, QualityModel):
        raise TypeError("model must be a smartmuscle.emg_quality.QualityModel")

    features = extract_given_segment_features(raw, rep)
    if rep.status != "confirmed":
        return _refused(rep=rep, model=model, features=features, reason=f"rep_not_confirmed:{rep.status}")
    if rep.boundary_source != model.boundary_source:
        return _refused(
            rep=rep,
            model=model,
            features=features,
            reason="model_boundary_source_mismatch",
        )
    if model.feature_version != features.feature_version:
        return _refused(rep=rep, model=model, features=features, reason="feature_version_mismatch")
    if not model.ready:
        return _refused(rep=rep, model=model, features=features, reason=model.reason or "model_unavailable")
    if not math.isfinite(model.threshold) or not (0.0 <= model.threshold <= 1.0):
        return _refused(rep=rep, model=model, features=features, reason="invalid_model_threshold")

    selected = features.selected(model.feature_set)
    if selected is None:
        detail = features.missing_reason(model.feature_set)
        return _refused(
            rep=rep,
            model=model,
            features=features,
            reason=f"missing_features_for_model:{detail}",
        )
    probability = model.predict_probability(selected)
    if probability is None:
        return _refused(rep=rep, model=model, features=features, reason="model_prediction_unavailable")

    is_contaminated = probability >= float(model.threshold)
    if is_contaminated:
        if rep.rep_id:
            affected = pause_emg_comparisons(
                scope="rep",
                rep_id=rep.rep_id,
                windows=(rep.to_window(),),
                reason="contact_artifact_probability_at_or_above_threshold",
            )
        else:
            # The peak is numeric but we cannot name a repetition: do not
            # pretend a precise local scope; mask the relevant comparison
            # family for the whole session.
            affected = pause_emg_comparisons(
                scope="session",
                rep_id=None,
                windows=(rep.to_window(),),
                reason="rep_id_unavailable_whole_session_emg_comparison",
            )
        return RepAssessment(
            rep_id=rep.rep_id,
            boundary_source=rep.boundary_source,
            model_id=model.model_id,
            model_version=model.model_version,
            feature_set=model.feature_set,
            probability=probability,
            threshold=float(model.threshold),
            is_contaminated=True,
            status="contaminated",
            reason="contact_artifact_probability_at_or_above_threshold",
            features=features,
            affected_metrics=affected,
        )
    return RepAssessment(
        rep_id=rep.rep_id,
        boundary_source=rep.boundary_source,
        model_id=model.model_id,
        model_version=model.model_version,
        feature_set=model.feature_set,
        probability=probability,
        threshold=float(model.threshold),
        is_contaminated=False,
        status="clean",
        reason="contact_artifact_probability_below_threshold",
        features=features,
        affected_metrics=NO_EFFECT,
    )


def assess_auto_rep(raw: RawRecording, auto_segment: AutoSegment, model: QualityModel) -> RepAssessment:
    """Reserved fourth-batch A09 automatic-boundary recheck entry.

    The caller supplies only an A09-confirmed segment; no given/reference
    boundary or artifact label is read.  A batch-3 model fitted on given
    boundaries is deliberately refused (``model_boundary_source_mismatch``).
    Batch 4 must fit/validate its auto-segment model separately and pass it
    here; the given baseline stays untouched.
    """

    if not isinstance(auto_segment, AutoSegment):
        raise TypeError("auto_segment must be a smartmuscle.emg_quality.AutoSegment")
    rep = auto_segment.to_rep_window()
    return assess_rep(raw, rep, model)


# Explicit alias for readers who call the reserved hook a recheck.
reassess_auto_rep = assess_auto_rep


__all__ = ["RepAssessment", "assess_auto_rep", "assess_rep", "reassess_auto_rep"]
