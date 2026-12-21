"""A05's only downstream effect: pause EMG-dependent comparisons.

It never exposes a delete, recount, reset or status-write operation.  Consumer
metric keys are matched by family prefix: ``emg.local.*`` and
``emg.cross_modal.*``.  A09 count/status, pace, video and encoder outputs are
explicitly outside these families and remain untouched even on a hit.
"""
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Iterable

from .constants import PROTECTED_METRIC_KEYS, RESTRICTED_METRIC_KEYS
from .types import TimeWindow


def is_restricted_metric(metric_key: str) -> bool:
    """True only for EMG-local or EMG-involving cross-modal comparison keys."""

    return any(fnmatchcase(str(metric_key), pattern) for pattern in RESTRICTED_METRIC_KEYS)


def is_protected_metric(metric_key: str) -> bool:
    """True for the explicitly independent outputs A05 must never gate."""

    return any(fnmatchcase(str(metric_key), pattern) for pattern in PROTECTED_METRIC_KEYS)


@dataclass(frozen=True)
class AffectedMetricsDirective:
    """A pause directive, not a waveform/count mutation.

    ``scope`` is ``rep`` when a usable repetition id is present, ``window`` for
    a T1 site-and-time localization, and ``session`` when evidence exists but
    cannot be tied to one repetition/site/window (whole-session EMG comparison
    masking, while independent outputs are still untouched).  ``none`` means
    there is no active restriction.
    """

    action: str
    scope: str
    rep_id: str | None
    site: str | None
    windows: tuple[TimeWindow, ...]
    restricted_metric_keys: tuple[str, ...]
    protected_metric_keys: tuple[str, ...] = PROTECTED_METRIC_KEYS
    reason: str = ""

    def affects(self, metric_key: str) -> bool:
        if self.action == "none":
            return False
        return is_restricted_metric(metric_key)

    def to_dict(self) -> dict[str, object]:
        return {
            "action": self.action,
            "scope": self.scope,
            "rep_id": self.rep_id,
            "site": self.site,
            "windows": [w.to_dict() for w in self.windows],
            "restricted_metric_keys": list(self.restricted_metric_keys),
            "protected_metric_keys": list(self.protected_metric_keys),
            "reason": self.reason,
        }


NO_EFFECT = AffectedMetricsDirective(
    action="none",
    scope="none",
    rep_id=None,
    site=None,
    windows=(),
    restricted_metric_keys=(),
    reason="no_active_quality_restriction",
)


def pause_emg_comparisons(
    *,
    scope: str,
    rep_id: str | None = None,
    site: str | None = None,
    windows: Iterable[TimeWindow] = (),
    reason: str,
) -> AffectedMetricsDirective:
    """Construct a directive that pauses only EMG-dependent comparisons."""

    if scope not in {"rep", "window", "session"}:
        raise ValueError("scope must be rep, window or session")
    return AffectedMetricsDirective(
        action="pause_emg_comparison_only",
        scope=scope,
        rep_id=rep_id,
        site=site,
        windows=tuple(windows),
        restricted_metric_keys=RESTRICTED_METRIC_KEYS,
        reason=reason,
    )
