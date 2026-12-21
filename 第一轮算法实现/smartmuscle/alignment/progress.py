"""Algorithm 08: pure-kinematic, stage-wise linear progress template.

Public entry::

    fit_progress(valid_reps) -> ProgressMapping

Only kinematics-derived fields are read: (A11) phase intervals and caller
supplied kinematic anchor times.  EMG / envelope / spectral keys that may be
attached to a rep are ignored (and recorded as ignored); the template digest
is computed from kinematic fields only.

First version: piecewise-linear time -> progress within the *common* phases of
the first three qualified repetitions.  Progress endpoints are fixed at 0 and
100; interior anchor progress is the median diagonal position across the three
template reps.  A zero-duration phase or coincident anchors are merged when
consistent, otherwise the mapping is rejected with a diagnostic reason.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .config import (
    AlignmentConfig,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    MODULE_VERSION,
    load_config,
    parameters_frozen,
    unfrozen_parameters,
)
from .errors import AlignmentInputError
from .types import (
    PROGRESS_INTERPRETATION,
    ProgressMapping,
    ProgressTemplate,
    RepProgressMap,
    stable_digest,
)

TOL_MS = 1e-6
_CONTAMINATED = {"contaminated", "artifact", "artifact_suspected", "bad", "invalid", "rejected"}
_SYNC_OK = {"ok", "synchronized", "synchronised", "valid", "clean", "available", "passed"}
_SYNC_BAD = {"missing", "unavailable", "failed", "invalid", "not_available", "disconnected"}

_EMG_KEYS = {
    "emg",
    "emg_features",
    "emg_feature",
    "envelope",
    "emg_envelope",
    "spectrum",
    "spectral_scalars",
    "mdf",
    "psd",
    "raw_uv",
    "samples_uv",
}


@dataclass
class _Rep:
    rep_id: str
    qualified_flag: bool
    reasons: list[str] = field(default_factory=list)
    phases: list[dict[str, Any]] = field(default_factory=list)
    anchors: list[dict[str, Any]] = field(default_factory=list)
    emg_keys_ignored: list[str] = field(default_factory=list)
    zero_duration_phases: list[str] = field(default_factory=list)


def _num(value: Any, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AlignmentInputError("invalid_time_value", f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise AlignmentInputError("invalid_time_value", f"{name} must be finite")
    return number


def _sync_state(raw: Mapping[str, Any]) -> bool | None:
    if "sync_ok" in raw:
        value = raw["sync_ok"]
        return None if value is None else bool(value)
    value = raw.get("sync", raw.get("clock_sync"))
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        token = value.strip().lower()
        if token in _SYNC_OK:
            return True
        if token in _SYNC_BAD:
            return False
        return None
    mapping = value if isinstance(value, Mapping) else None
    if mapping is not None:
        if mapping.get("ok") is not None:
            return bool(mapping["ok"])
        token = str(mapping.get("status", mapping.get("state", ""))).lower()
        if token in _SYNC_OK:
            return True
        if token in _SYNC_BAD:
            return False
    return None


def _phase_sequence(raw: Mapping[str, Any]) -> Any:
    phases = raw.get("phases")
    if phases is None:
        resolution = raw.get("phase_resolution")
        if hasattr(resolution, "to_dict") and not isinstance(resolution, Mapping):
            resolution = resolution.to_dict()
        if isinstance(resolution, Mapping):
            phases = resolution.get("phases")
    return phases


def _normalise_rep(raw: Any) -> _Rep:
    if hasattr(raw, "to_dict") and not isinstance(raw, Mapping):
        raw = raw.to_dict()
    if not isinstance(raw, Mapping):
        raise AlignmentInputError("invalid_valid_rep", "each valid rep must be a mapping")
    rep_id_value = raw.get("rep_id", raw.get("id"))
    if rep_id_value is None or str(rep_id_value) == "":
        raise AlignmentInputError("missing_rep_id", "each valid rep needs a rep_id")
    rep_id = str(rep_id_value)

    emg_keys = sorted(key for key in raw if str(key) in _EMG_KEYS)
    qualified = raw.get("qualified")
    if qualified is None:
        qualified = raw.get("is_qualified", raw.get("valid"))
    qualified_flag = bool(qualified) if qualified is not None else False
    rep = _Rep(rep_id=rep_id, qualified_flag=qualified_flag, emg_keys_ignored=emg_keys)

    if qualified is None:
        rep.reasons.append("qualification_not_stated")
    elif not qualified_flag:
        reason = raw.get("exclusion_reason") or raw.get("reason") or "not_qualified"
        rep.reasons.append(str(reason))

    quality_token = raw.get("quality_status")
    if quality_token is None and isinstance(raw.get("quality"), str):
        quality_token = raw.get("quality")
    if isinstance(quality_token, str) and quality_token.strip().lower() in _CONTAMINATED:
        rep.reasons.append("contaminated_window")
    if raw.get("contaminated_windows"):
        rep.reasons.append("contaminated_window")

    sync = _sync_state(raw)
    if sync is None:
        rep.reasons.append("sync_not_confirmed")
    elif sync is False:
        rep.reasons.append("sync_missing")

    phases_raw = _phase_sequence(raw)
    if phases_raw is None:
        rep.reasons.append("phases_missing")
        phases_raw = []
    if not isinstance(phases_raw, Sequence) or isinstance(phases_raw, (str, bytes)):
        raise AlignmentInputError("invalid_phases", "rep.phases must be a sequence")
    for index, raw_phase in enumerate(phases_raw):
        if hasattr(raw_phase, "to_dict") and not isinstance(raw_phase, Mapping):
            raw_phase = raw_phase.to_dict()
        if not isinstance(raw_phase, Mapping):
            raise AlignmentInputError("invalid_phases", "each phase must be a mapping")
        phase_type = raw_phase.get("phase_type")
        if phase_type is None or str(phase_type) == "":
            raise AlignmentInputError("invalid_phases", "each phase needs a phase_type")
        status = raw_phase.get("status")
        if isinstance(status, str) and status.strip().lower() == "unavailable":
            rep.reasons.append("phase_unavailable")
            continue
        if raw_phase.get("start_ms") is None or raw_phase.get("end_ms") is None:
            raise AlignmentInputError(
                "invalid_phases", f"phase {phase_type!r} needs start_ms and end_ms"
            )
        start = _num(raw_phase["start_ms"], name=f"phases[{index}].start_ms")
        end = _num(raw_phase["end_ms"], name=f"phases[{index}].end_ms")
        if end < start - TOL_MS:
            rep.reasons.append("invalid_phase_interval")
            continue
        rep.phases.append(
            {
                "phase_type": str(phase_type),
                "start_ms": start,
                "end_ms": end,
                "status": status,
            }
        )

    for prev, nxt in zip(rep.phases, rep.phases[1:]):
        if nxt["start_ms"] < prev["end_ms"] - TOL_MS:
            rep.reasons.append("phase_overlap_or_unsorted")
            break
    types = [p["phase_type"] for p in rep.phases]
    if len(types) != len(set(types)):
        rep.reasons.append("duplicate_phase_type")

    zero_duration = {
        p["phase_type"] for p in rep.phases if p["end_ms"] - p["start_ms"] <= TOL_MS
    }
    rep.zero_duration_phases = sorted(zero_duration)
    rep.phases = [p for p in rep.phases if p["phase_type"] not in zero_duration]

    anchor_raw = raw.get("kinematic_anchors", raw.get("anchors"))
    if anchor_raw is None:
        anchor_raw = []
    if not isinstance(anchor_raw, Sequence) or isinstance(anchor_raw, (str, bytes)):
        raise AlignmentInputError("invalid_anchors", "rep anchors must be a sequence")
    seen_names: set[str] = set()
    for index, item in enumerate(anchor_raw):
        if hasattr(item, "to_dict") and not isinstance(item, Mapping):
            item = item.to_dict()
        if not isinstance(item, Mapping):
            raise AlignmentInputError("invalid_anchors", "each anchor must be a mapping")
        name = item.get("name", item.get("anchor"))
        if name is None or str(name) == "":
            raise AlignmentInputError("invalid_anchors", "each anchor needs a name")
        time_value = item.get("time_ms", item.get("t_ms"))
        if time_value is None:
            raise AlignmentInputError("invalid_anchors", f"anchor {name!r} needs time_ms")
        time_ms = _num(time_value, name=f"anchors[{index}].time_ms")
        name = str(name)
        if name in seen_names:
            rep.reasons.append("duplicate_anchor_name")
            continue
        seen_names.add(name)
        rep.anchors.append(
            {
                "name": name,
                "time_ms": time_ms,
                "phase_type": item.get("phase_type"),
            }
        )
    return rep


@dataclass
class _Anchor:
    name: str
    times_s: tuple[float, ...] = ()  # only meaningful for template reps
    progress_pct: float = 0.0
    dispersion_pct: float = 0.0
    merged_from: tuple[str, ...] = ()


def _unavailable_mapping(
    reason: str,
    diagnostics: Mapping[str, Any],
    cfg: AlignmentConfig,
) -> ProgressMapping:
    return ProgressMapping(
        status="unavailable",
        reason=reason,
        template=None,
        reps={},
        diagnostics=dict(diagnostics),
        template_established=False,
        mapping_digest=None,
        parameters_frozen=parameters_frozen(cfg),
        unfrozen_parameters=unfrozen_parameters(cfg),
        config_version=CONFIG_VERSION,
        module_version=MODULE_VERSION,
        contract_version=CONTRACT_VERSION,
        interpretation=PROGRESS_INTERPRETATION,
    )


def _resolve_config(config: Any) -> AlignmentConfig:
    if config is None:
        return load_config()
    if isinstance(config, AlignmentConfig):
        return config
    if isinstance(config, Mapping):
        from .config import config_from_mapping

        return config_from_mapping(config)
    from pathlib import Path

    return load_config(Path(config))


def fit_progress(
    valid_reps: Sequence[Any],
    *,
    config: AlignmentConfig | Mapping[str, Any] | None = None,
) -> ProgressMapping:
    """Fit the personal stage-wise linear progress template.

    ``valid_reps`` is an ordered sequence of rep records.  Each may carry
    ``rep_id``, ``qualified`` (or ``is_qualified``/``valid``),
    ``exclusion_reason``, ``quality_status``, ``sync_ok``/``sync``,
    ``phases`` (A11 ``PhaseInterval`` mappings: ``phase_type``, ``start_ms``,
    ``end_ms``) and optional kinematic ``kinematic_anchors``
    (``{"name","time_ms"}``).  EMG/envelope/spectrum keys are ignored.

    The template uses the first three *eligible* reps in this order:
    qualified == True, not contaminated, synchronisation confirmed, phases
    present.  Fewer than three eligible reps yields ``status='unavailable'``
    with ``reason='insufficient_qualified_reps'``; no provisional template is
    fabricated.
    """

    if isinstance(valid_reps, (str, bytes)) or not isinstance(valid_reps, Sequence):
        raise AlignmentInputError("invalid_valid_reps", "valid_reps must be a sequence of reps")
    cfg = _resolve_config(config)
    required = int(cfg.template_rep_count)

    reps: list[_Rep] = []
    seen_ids: set[str] = set()
    for raw in valid_reps:
        rep = _normalise_rep(raw)
        if rep.rep_id in seen_ids:
            raise AlignmentInputError("duplicate_rep_id", f"duplicate rep_id {rep.rep_id!r}")
        seen_ids.add(rep.rep_id)
        reps.append(rep)

    excluded: list[dict[str, Any]] = []
    eligible: list[_Rep] = []
    for rep in reps:
        if rep.reasons:
            excluded.append({"rep_id": rep.rep_id, "reasons": list(dict.fromkeys(rep.reasons))})
        else:
            eligible.append(rep)

    diagnostics: dict[str, Any] = {
        "provided_rep_count": len(reps),
        "eligible_rep_count": len(eligible),
        "template_rep_count_required": required,
        "excluded": excluded,
        "emg_keys_ignored": {
            rep.rep_id: rep.emg_keys_ignored for rep in reps if rep.emg_keys_ignored
        },
        "emg_participated_in_fit": False,
        "unfrozen_parameters": list(unfrozen_parameters(cfg)),
        "template_source_rule": "first three eligible reps in caller-provided order",
    }

    if len(eligible) < required:
        diagnostics["qualified_rep_ids"] = [rep.rep_id for rep in eligible]
        return _unavailable_mapping("insufficient_qualified_reps", diagnostics, cfg)

    template_reps = eligible[:required]
    diagnostics["template_source_rep_ids"] = [rep.rep_id for rep in template_reps]

    # --- common phases across the three template reps ---------------------
    phase_sets = [{p["phase_type"] for p in rep.phases} for rep in template_reps]
    common = [
        p["phase_type"]
        for p in template_reps[0].phases
        if all(p["phase_type"] in s for s in phase_sets[1:])
    ]
    if not common:
        return _unavailable_mapping("no_common_phases", diagnostics, cfg)
    common_set = set(common)
    diagnostics["common_phase_types"] = list(common)

    for rep in template_reps:
        ordered = [p["phase_type"] for p in rep.phases if p["phase_type"] in common_set]
        if ordered != common:
            diagnostics["bad_rep_id"] = rep.rep_id
            diagnostics["observed_common_order"] = ordered
            return _unavailable_mapping("inconsistent_common_phase_order", diagnostics, cfg)
        selected = [p for p in rep.phases if p["phase_type"] in common_set]
        for prev, nxt in zip(selected, selected[1:]):
            if abs(prev["end_ms"] - nxt["start_ms"]) > TOL_MS:
                diagnostics["bad_rep_id"] = rep.rep_id
                diagnostics["discontinuity_ms"] = {
                    "phase_before": prev["phase_type"],
                    "phase_after": nxt["phase_type"],
                    "end_ms": prev["end_ms"],
                    "next_start_ms": nxt["start_ms"],
                }
                return _unavailable_mapping("common_phase_not_contiguous", diagnostics, cfg)

    domains: dict[str, tuple[float, float]] = {}
    for rep in template_reps:
        selected = [p for p in rep.phases if p["phase_type"] in common_set]
        domains[rep.rep_id] = (selected[0]["start_ms"], selected[-1]["end_ms"])
        if selected[-1]["end_ms"] - selected[0]["start_ms"] <= TOL_MS:
            diagnostics["bad_rep_id"] = rep.rep_id
            return _unavailable_mapping("zero_duration_domain", diagnostics, cfg)

    # --- anchors: automatic stage boundaries + common kinematic anchors ---
    automatic: list[tuple[str, str, str]] = [("start", common[0], "start")]
    for prev, nxt in zip(common, common[1:]):
        automatic.append((f"{prev}_to_{nxt}", prev, "boundary"))
    automatic.append(("end", common[-1], "end"))
    automatic_names = {name for name, _, _ in automatic}

    # Resolve automatic anchor time per template rep by phase type.
    def automatic_time(rep: _Rep, kind: str, phase_type: str) -> float:
        selected = [p for p in rep.phases if p["phase_type"] in common_set]
        if kind == "start":
            return selected[0]["start_ms"]
        if kind == "end":
            return selected[-1]["end_ms"]
        for p in selected:
            if p["phase_type"] == phase_type:
                return p["end_ms"]
        raise KeyError(phase_type)

    template_auto = {
        rep.rep_id: {
            name: automatic_time(rep, kind, phase_type)
            for name, phase_type, kind in automatic
        }
        for rep in template_reps
    }

    # User anchors common to all three template reps, inside the domain.
    anchor_maps = {rep.rep_id: {a["name"]: a["time_ms"] for a in rep.anchors} for rep in template_reps}
    common_anchor_names: list[str] = []
    ignored_anchors: list[dict[str, str]] = []
    for rep in template_reps:
        for anchor in rep.anchors:
            name = anchor["name"]
            if name in automatic_names:
                ignored_anchors.append({"rep_id": rep.rep_id, "name": name, "reason": "collides_automatic_anchor"})
                continue
            present_all = all(name in anchor_maps[r.rep_id] for r in template_reps)
            if not present_all:
                ignored_anchors.append({"rep_id": rep.rep_id, "name": name, "reason": "not_common_across_template_reps"})
                continue
            if name not in common_anchor_names:
                common_anchor_names.append(name)
    filtered_common: list[str] = []
    for name in common_anchor_names:
        ok = True
        for rep in template_reps:
            lo, hi = domains[rep.rep_id]
            if not (lo - TOL_MS <= anchor_maps[rep.rep_id][name] <= hi + TOL_MS):
                ok = False
                ignored_anchors.append({"rep_id": rep.rep_id, "name": name, "reason": "anchor_outside_domain"})
        if ok:
            filtered_common.append(name)
    diagnostics["anchors_ignored"] = ignored_anchors

    # Combine, sort by template rep 0 times, and merge coincident anchors.
    candidates = list(automatic_names) + filtered_common
    times_by_rep = []
    for rep in template_reps:
        mapping = dict(template_auto[rep.rep_id])
        mapping.update({name: anchor_maps[rep.rep_id][name] for name in filtered_common})
        times_by_rep.append(mapping)

    order = sorted(
        candidates, key=lambda name: (times_by_rep[0][name], 0 if name in automatic_names else 1, name)
    )
    merged_names: list[str] = []
    anchors: list[dict[str, Any]] = []
    i = 0
    while i < len(order):
        group = [order[i]]
        j = i + 1
        while j < len(order) and abs(times_by_rep[0][order[j]] - times_by_rep[0][order[i]]) <= TOL_MS:
            group.append(order[j])
            j += 1
        if len(group) > 1:
            # All three reps must agree that these anchors coincide; otherwise reject.
            for rep_index in range(1, required):
                for name in group[1:]:
                    if abs(times_by_rep[rep_index][name] - times_by_rep[rep_index][group[0]]) > TOL_MS:
                        diagnostics["zero_duration_anchor_conflict"] = {
                            "rep_id": template_reps[rep_index].rep_id,
                            "anchors": group,
                        }
                        return _unavailable_mapping("zero_duration_anchor_conflict", diagnostics, cfg)
            merged_names.extend(group[1:])
        anchors.append(
            {
                "name": group[0],
                "merged_from": tuple(group),
                "times": tuple(times_by_rep[r][group[0]] for r in range(required)),
            }
        )
        i = j

    diagnostics["merged_anchor_names"] = merged_names

    # Strictly increasing times in every template rep.
    for r_index, rep in enumerate(template_reps):
        times = [a["times"][r_index] for a in anchors]
        for k in range(1, len(times)):
            if not times[k] > times[k - 1] + TOL_MS:
                diagnostics["non_monotonic_anchors"] = {
                    "rep_id": rep.rep_id,
                    "anchor_before": anchors[k - 1]["name"],
                    "anchor_after": anchors[k]["name"],
                    "time_before_ms": times[k - 1],
                    "time_after_ms": times[k],
                }
                return _unavailable_mapping("non_monotonic_anchors", diagnostics, cfg)

    # Diagonal positions and median template progress.
    diagonals = []
    for a_index, anchor in enumerate(anchors):
        u_values = []
        for r_index, rep in enumerate(template_reps):
            lo, hi = domains[rep.rep_id]
            u_values.append((anchor["times"][r_index] - lo) / (hi - lo))
        diagonals.append(tuple(u_values))
    progresses: list[float] = []
    dispersions: list[float] = []
    for a_index, anchor in enumerate(anchors):
        vals = diagonals[a_index]
        if a_index == 0:
            p = 0.0
        elif a_index == len(anchors) - 1:
            p = 100.0
        else:
            ordered_vals = sorted(vals)
            p = 100.0 * ordered_vals[len(ordered_vals) // 2]
        progresses.append(float(p))
        dispersions.append(float(100.0 * (max(vals) - min(vals))))
    for k in range(1, len(progresses)):
        if not progresses[k] > progresses[k - 1] + 1e-9:
            diagnostics["non_monotonic_template_progress"] = {
                "anchor_before": anchors[k - 1]["name"],
                "anchor_after": anchors[k]["name"],
                "progress_before_pct": progresses[k - 1],
                "progress_after_pct": progresses[k],
            }
            return _unavailable_mapping("non_monotonic_template_progress", diagnostics, cfg)
    # Fixed endpoints by construction.
    progresses[0] = 0.0
    progresses[-1] = 100.0

    anchor_names = tuple(a["name"] for a in anchors)
    template_payload = {
        "anchor_names": list(anchor_names),
        "anchor_progress_pct": progresses,
        "phase_types": list(common),
        "source_rep_ids": [rep.rep_id for rep in template_reps],
    }
    template_id = stable_digest(template_payload)[:16]
    template = ProgressTemplate(
        template_id=template_id,
        source_rep_ids=tuple(rep.rep_id for rep in template_reps),
        phase_types=tuple(common),
        anchor_names=anchor_names,
        anchor_progress_pct=tuple(progresses),
        anchor_dispersion_pct=tuple(dispersions),
        merged_anchor_names=tuple(merged_names),
        removed_zero_duration_phases=tuple(
            sorted({pt for rep in template_reps for pt in rep.zero_duration_phases})
        ),
        interpretation=PROGRESS_INTERPRETATION,
    )

    # --- per-rep maps for every eligible rep ------------------------------
    rep_maps: dict[str, RepProgressMap] = {}
    for rep in eligible:
        ordered = [p["phase_type"] for p in rep.phases if p["phase_type"] in common_set]
        if ordered != common:
            excluded.append({"rep_id": rep.rep_id, "reasons": ["common_phase_mismatch"]})
            continue
        selected = [p for p in rep.phases if p["phase_type"] in common_set]
        if any(abs(prev["end_ms"] - nxt["start_ms"]) > TOL_MS for prev, nxt in zip(selected, selected[1:])):
            excluded.append({"rep_id": rep.rep_id, "reasons": ["common_phase_not_contiguous"]})
            continue
        rep_domain = (selected[0]["start_ms"], selected[-1]["end_ms"])
        if rep_domain[1] - rep_domain[0] <= TOL_MS:
            excluded.append({"rep_id": rep.rep_id, "reasons": ["zero_duration_domain"]})
            continue

        rep_anchor_times: list[float] = []
        missing: list[str] = []
        for a in anchors:
            name = a["name"]
            if name in automatic_names:
                kind = next(k for n, _, k in automatic if n == name)
                phase_type = next(pt for n, pt, _ in automatic if n == name)
                rep_anchor_times.append(automatic_time(rep, kind, phase_type))
            else:
                anchor_lookup = {x["name"]: x["time_ms"] for x in rep.anchors}
                if name not in anchor_lookup:
                    missing.append(name)
                    break
                rep_anchor_times.append(anchor_lookup[name])
        if missing:
            excluded.append({"rep_id": rep.rep_id, "reasons": [f"missing_template_anchor:{missing[0]}"]})
            continue
        bad_order = any(
            rep_anchor_times[k] <= rep_anchor_times[k - 1] + TOL_MS
            for k in range(1, len(rep_anchor_times))
        )
        if bad_order:
            excluded.append({"rep_id": rep.rep_id, "reasons": ["non_monotonic_anchors"]})
            continue

        name_to_progress: dict[str, float] = {}
        for anchor, progress in zip(anchors, progresses):
            for merged_name in anchor["merged_from"]:
                name_to_progress[merged_name] = float(progress)
        phase_spans = []
        for idx, phase_type in enumerate(common):
            start_name = "start" if idx == 0 else f"{common[idx - 1]}_to_{phase_type}"
            end_name = "end" if idx == len(common) - 1 else f"{phase_type}_to_{common[idx + 1]}"
            phase_spans.append(
                {
                    "phase_type": phase_type,
                    "start_ms": selected[idx]["start_ms"],
                    "end_ms": selected[idx]["end_ms"],
                    "progress_start_pct": float(name_to_progress[start_name]),
                    "progress_end_pct": float(name_to_progress[end_name]),
                }
            )
        rep_maps[rep.rep_id] = RepProgressMap(
            rep_id=rep.rep_id,
            role="template" if rep in template_reps else "mapped",
            anchor_time_ms=tuple(float(t) for t in rep_anchor_times),
            anchor_progress_pct=tuple(float(p) for p in progresses),
            domain_start_ms=float(rep_domain[0]),
            domain_end_ms=float(rep_domain[1]),
            phase_spans=tuple(phase_spans),
            strictly_increasing=True,
            interpretation=PROGRESS_INTERPRETATION,
        )

    if not rep_maps:
        return _unavailable_mapping("no_rep_could_be_mapped", diagnostics, cfg)

    diagnostics["excluded"] = excluded
    diagnostics["mapped_rep_ids"] = list(rep_maps)
    diagnostics["anchor_dispersion_pct"] = [
        {"anchor": a["name"], "range_pct": d} for a, d in zip(anchors, dispersions)
    ]

    digest_payload = {
        "template": template_payload,
        "reps": {
            rep_id: {
                "anchor_time_ms": list(item.anchor_time_ms),
                "anchor_progress_pct": list(item.anchor_progress_pct),
                "domain_start_ms": item.domain_start_ms,
                "domain_end_ms": item.domain_end_ms,
            }
            for rep_id, item in sorted(rep_maps.items())
        },
    }
    mapping_digest = stable_digest(digest_payload)

    return ProgressMapping(
        status="available",
        reason=None,
        template=template,
        reps=rep_maps,
        diagnostics=diagnostics,
        template_established=True,
        mapping_digest=mapping_digest,
        parameters_frozen=parameters_frozen(cfg),
        unfrozen_parameters=unfrozen_parameters(cfg),
        config_version=CONFIG_VERSION,
        module_version=MODULE_VERSION,
        contract_version=CONTRACT_VERSION,
        interpretation=PROGRESS_INTERPRETATION,
    )


__all__ = ["TOL_MS", "fit_progress"]
