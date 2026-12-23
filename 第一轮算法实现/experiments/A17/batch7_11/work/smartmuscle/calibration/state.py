"""``update_calibration(state, chunk)``：T1 滚动状态、漂移/换位失效与重置。

State owner: 调用方（A08/A09 的流式主机）持有 ``CalibrationState``。所有
变更原地发生并通过 ``CalibrationUpdate`` 返回；不会写磁盘 / 网络。

覆盖的有状态场景（与任务书 §3 对应）：

* 重复消息：同一 ``message_id``（或逐字节相同的无 id 块）→ ``duplicate=True``，
  状态不变，不重复累计；
* 切换场次：``session_id`` 改变 → 旧标定作废、滚动状态清空、事件上报 A00；
* 换位/重戴：``binding_segment_id`` 改变或 ``event='rewear'`` → 旧标定作废；
* 断流：``event='stream_lost'`` 或 ``continuity_id`` 改变 → 清空 FLEX 滚动
  峰/谷/驻留（**不**沿用旧谷底），但静息标定本身保留（除非漂移超阈）；
* 乱序：样本时间早于已经接收的末尾 → 拒绝并给 ``out_of_order_ignored``；
  部分重叠 → 只保留晚于末尾的新样本（记录 clipped 数）；
* 静息漂移/疑似滑移：``context='rest'`` 的流式块中位数超出标定阈值 →
  作废标定、清空滚动状态、事件上报 A00 请求结束当前 binding 并重标定。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .config import load_config, resolve_config
from .errors import CalibrationInputError, CalibrationStateError, FlexInputError
from .flex import FlexTracker
from .inputs import mean, median, parse_emg_series, parse_flex_series, parse_gyro_series
from .types import Calibration

_ALLOWED_EVENTS = {"samples", "stream_lost", "rewear", "binding_change", "session_switch"}


def _digest(obj: Any) -> str:
    try:
        text = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str, allow_nan=True)
    except (TypeError, ValueError):
        text = repr(obj)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _chunk_channels(chunk: Mapping[str, Any]) -> dict[str, Any]:
    samples = chunk.get("samples")
    if isinstance(samples, Mapping):
        if "t_ms" in samples or "t_session_ms" in samples or "adc" in samples:
            return {"flex": samples}
        out = dict(samples)
        return out
    out = {}
    for key in ("flex", "emg", "gyro"):
        if chunk.get(key) is not None:
            out[key] = chunk[key]
    return out


def _event(
    *,
    kind: str,
    reason: str,
    at_ms: float | None,
    state: "CalibrationState",
    old_calibration_id: str | None,
    action: str,
    local_state_reset: bool,
    detail: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "event_type": kind,
        "reason": reason,
        "at_ms": at_ms,
        "session_id": state.session_id,
        "binding_segment_id": state.binding_segment_id,
        "calibration_id": old_calibration_id,
        "owner": "A00",
        "action": action,
        "local_state_reset": bool(local_state_reset),
        "detail": dict(detail) if detail is not None else None,
    }


@dataclass
class CalibrationState:
    """Mutable streaming state (owned by the caller)."""

    calibration: Calibration | None = None
    config: dict[str, Any] = field(default_factory=load_config)
    session_id: str | None = None
    binding_segment_id: str | None = None
    device_id: str | None = None
    stream_id: str | None = None
    continuity_id: str | None = None
    last_t_ms: float | None = None
    seen_message_ids: set[str] = field(default_factory=set)
    flex_tracker: FlexTracker | None = None
    rest_buffer: dict[str, list] = field(default_factory=lambda: {"flex": [], "emg": [], "gyro": []})
    frozen_calibration_ids: list[str] = field(default_factory=list)
    invalidated_reason: str | None = None
    reset_count: int = 0
    events_emitted: int = 0

    def __post_init__(self) -> None:
        if self.calibration is not None:
            cal = self.calibration
            self.session_id = self.session_id or cal.session_id
            self.binding_segment_id = self.binding_segment_id or cal.binding_segment_id
            self.device_id = self.device_id or cal.device_id
            if self.flex_tracker is None:
                self.flex_tracker = FlexTracker(cal, config=self.config)

    @classmethod
    def from_calibration(
        cls,
        calibration: Calibration,
        *,
        config: Mapping[str, Any] | None = None,
    ) -> "CalibrationState":
        cfg = resolve_config(config) if config is not None else load_config()
        st = cls(calibration=calibration, config=cfg)
        if st.flex_tracker is None:
            st.flex_tracker = FlexTracker(calibration, config=cfg)
        return st

    @property
    def calibration_status(self) -> str:
        if self.calibration is None:
            return "uncalibrated"
        return self.calibration.status

    def attach_calibration(self, calibration: Calibration) -> "CalibrationState":
        """Attach a new calibration for the current session/binding (after reset)."""

        if self.session_id is not None and calibration.session_id != self.session_id:
            raise CalibrationStateError("calibration session_id does not match state.session_id")
        if self.binding_segment_id is not None and calibration.binding_segment_id != self.binding_segment_id:
            raise CalibrationStateError("calibration binding_segment_id does not match state.binding_segment_id")
        self.calibration = calibration
        self.session_id = calibration.session_id
        self.binding_segment_id = calibration.binding_segment_id
        self.device_id = calibration.device_id
        self.flex_tracker = FlexTracker(calibration, config=self.config)
        self.rest_buffer = {"flex": [], "emg": [], "gyro": []}
        self.last_t_ms = None
        self.invalidated_reason = None
        return self

    def _invalidate(self, reason: str, at_ms: float | None) -> Calibration | None:
        old = self.calibration
        if old is not None:
            if old.calibration_id not in self.frozen_calibration_ids:
                self.frozen_calibration_ids.append(old.calibration_id)
        self.calibration = None
        self.flex_tracker = None
        self.rest_buffer = {"flex": [], "emg": [], "gyro": []}
        self.last_t_ms = None
        self.invalidated_reason = reason
        self.reset_count += 1
        return old

    def snapshot(self) -> dict[str, Any] | None:
        """Current rolling flex snapshot (or None if no calibration)."""

        if self.flex_tracker is None:
            return None
        return self.flex_tracker.snapshot()


@dataclass(frozen=True)
class CalibrationUpdate:
    """Result of one ``update_calibration`` call (state is mutated in place)."""

    accepted: bool
    duplicate: bool
    events: tuple[dict[str, Any], ...]
    calibration: Calibration | None
    calibration_status: str
    flex_snapshot: Mapping[str, Any] | None
    reason: str | None
    at_ms: float | None

    @property
    def split_allowed(self) -> bool:
        if not self.flex_snapshot:
            return False
        return bool(self.flex_snapshot.get("split_allowed", False))

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "duplicate": self.duplicate,
            "reason": self.reason,
            "at_ms": self.at_ms,
            "events": list(self.events),
            "calibration_status": self.calibration_status,
            "calibration_id": self.calibration.calibration_id if self.calibration else None,
            "flex_snapshot": dict(self.flex_snapshot) if self.flex_snapshot is not None else None,
            "split_allowed": self.split_allowed,
        }


def _remember_seen(state: "CalibrationState", key: str, cfg: Mapping[str, Any]) -> None:
    """Remember a dedupe key; bound the set per config ``state.max_seen_messages``."""

    state.seen_message_ids.add(key)
    limit = int(cfg["state"]["max_seen_messages"])
    if limit > 0:
        while len(state.seen_message_ids) > limit:
            state.seen_message_ids.pop()  # arbitrary eviction is fine for a duplicate cache


def _max_time_in_channels(channels: Mapping[str, Any]) -> float | None:
    ends: list[float] = []
    if channels.get("flex") is not None:
        t, _ = parse_flex_series(channels["flex"])
        if t:
            ends.append(float(t[-1]))
    if channels.get("emg") is not None:
        t, _ = parse_emg_series(channels["emg"])
        if t:
            ends.append(float(t[-1]))
    if channels.get("gyro") is not None:
        t = parse_gyro_series(channels["gyro"])[0]
        if t:
            ends.append(float(t[-1]))
    return max(ends) if ends else None


def _clip_flex(channels: dict[str, Any], last_t: float) -> tuple[dict[str, Any], int]:
    flex = channels.get("flex")
    if flex is None:
        return channels, 0
    t, v = parse_flex_series(flex)
    keep = [i for i, ti in enumerate(t) if ti > last_t]
    clipped = len(t) - len(keep)
    if clipped <= 0:
        return channels, 0
    new = {"t_ms": [float(t[i]) for i in keep], "adc": [float(v[i]) for i in keep]}
    out = dict(channels)
    out["flex"] = new
    return out, clipped


def _rest_drift(
    state: CalibrationState,
    cfg: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Evaluate drift against the active calibration's rest reference.

    Returns a detail dict on drift, else None. Uses the buffered rest context.
    """

    cal = state.calibration
    if cal is None or cal.status != "valid":
        return None
    scfg = cfg["state"]
    buf = state.rest_buffer
    flex_buf = buf.get("flex") or []
    if len(flex_buf) >= int(scfg["rest_drift_min_flex_samples"]):
        vals = [v for _t, v in flex_buf]
        med = median(vals) or 0.0
        rest_med = cal.flex_rest_median_adc
        sigma = cal.flex_sigma_adc or 0.0
        if rest_med is not None:
            limit = max(float(scfg["rest_drift_sigma_k"]) * sigma, float(scfg["rest_drift_min_flex_adc"]))
            shift = abs(med - rest_med)
            if shift > limit:
                return {
                    "modality": "flex",
                    "metric": "rest_median_shift_adc",
                    "value": shift,
                    "limit": limit,
                    "n": len(vals),
                }
    emg_buf = buf.get("emg") or []
    if len(emg_buf) >= int(scfg["rest_drift_min_flex_samples"]):
        ch = cal.channels.get("emg", {})
        rest_mean = ch.get("rest_mean_uV")
        rest_sigma = ch.get("rest_sigma_uV") or 0.0
        if rest_mean is not None:
            m = mean([v for _t, v in emg_buf]) or 0.0
            limit = float(scfg["rest_drift_emg_sigma_k"]) * float(rest_sigma)
            shift = abs(m - float(rest_mean))
            if limit > 0 and shift > limit:
                return {
                    "modality": "emg",
                    "metric": "rest_mean_shift_uV",
                    "value": shift,
                    "limit": limit,
                    "n": len(emg_buf),
                }
    gyro_buf = buf.get("gyro") or []
    if len(gyro_buf) >= int(scfg["rest_drift_min_flex_samples"]):
        ch = cal.channels.get("gyro", {})
        bias = ch.get("bias_rad_s")
        sigmas = ch.get("sigma_rad_s") or [0.0, 0.0, 0.0]
        if bias is not None:
            mx = mean([v[0] for _t, v in gyro_buf]) or 0.0
            my = mean([v[1] for _t, v in gyro_buf]) or 0.0
            mz = mean([v[2] for _t, v in gyro_buf]) or 0.0
            shift = math.sqrt((mx - bias[0]) ** 2 + (my - bias[1]) ** 2 + (mz - bias[2]) ** 2)
            limit = max(
                float(scfg["rest_drift_gyro_sigma_k"]) * max(float(s) for s in sigmas),
                float(scfg["rest_drift_min_gyro_rad_s"]),
            )
            if shift > limit:
                return {
                    "modality": "gyro",
                    "metric": "bias_shift_rad_s",
                    "value": shift,
                    "limit": limit,
                    "n": len(gyro_buf),
                }
    return None


def update_calibration(
    state: CalibrationState,
    chunk: Mapping[str, Any],
    *,
    config: Mapping[str, Any] | None = None,
) -> CalibrationUpdate:
    """Consume one streaming chunk; mutate ``state``; return ``CalibrationUpdate``.

    ``chunk`` keys:

    * ``message_id`` (optional but recommended) — stable dedupe key;
    * ``session_id`` / ``binding_segment_id`` / ``device_id`` — identity;
    * ``stream_id`` / ``continuity_id`` — stream routing & continuity;
    * ``event`` — ``samples`` (default) | ``stream_lost`` | ``rewear`` |
      ``binding_change`` | ``session_switch``;
    * ``context`` — ``active`` (default) | ``rest`` (for drift monitoring);
    * ``samples`` — mapping with ``flex`` / ``emg`` / ``gyro`` channels
      (or a direct ``{"t_ms":..., "adc":...}`` FLEX series);
    * ``at_ms`` — optional session-time of the chunk (used in events).

    Returns
    -------
    CalibrationUpdate
        ``accepted`` False for duplicate / out-of-order / lost-stream control
        chunks; ``events`` lists reports destined for A00; ``flex_snapshot``
        holds the rolling T1 evidence (``pending_release`` → ``bottom_release``
        once reload is observed). Malformed input raises ``CalibrationInputError``.
    """

    if not isinstance(state, CalibrationState):
        raise CalibrationInputError("MALFORMED_STATE", "state must be a CalibrationState")
    if not isinstance(chunk, Mapping):
        raise CalibrationInputError("MALFORMED_CHUNK", "chunk must be a mapping")
    cfg_all = resolve_config(config if config is not None else state.config)

    events: list[dict[str, Any]] = []
    event = str(chunk.get("event", "samples"))
    if event not in _ALLOWED_EVENTS:
        raise CalibrationInputError("UNKNOWN_EVENT", f"unknown chunk event {event!r}")
    raw_at = chunk.get("at_ms")
    at_ms = float(raw_at) if isinstance(raw_at, (int, float)) and not isinstance(raw_at, bool) else None

    sid = chunk.get("session_id")
    bid = chunk.get("binding_segment_id")
    did = chunk.get("device_id")

    # ---- session / binding identity (any change invalidates old calibration)
    if sid is not None and state.session_id is not None and str(sid) != state.session_id:
        old = state._invalidate("session_switch", at_ms)
        state.session_id = str(sid)
        state.binding_segment_id = str(bid) if bid is not None else None
        state.device_id = str(did) if did is not None else None
        state.stream_id = None
        state.continuity_id = None
        state.seen_message_ids.clear()
        state.reset_count += 1
        events.append(
            _event(
                kind="session_switch",
                reason="session_switch",
                at_ms=at_ms,
                state=state,
                old_calibration_id=old.calibration_id if old else None,
                action="end_old_binding_reset_local_state_start_new_session",
                local_state_reset=True,
            )
        )
    elif bid is not None and state.binding_segment_id is not None and str(bid) != state.binding_segment_id:
        old = state._invalidate("binding_changed", at_ms)
        state.binding_segment_id = str(bid)
        if did is not None:
            state.device_id = str(did)
        events.append(
            _event(
                kind="binding_changed",
                reason="binding_segment_id_changed",
                at_ms=at_ms,
                state=state,
                old_calibration_id=old.calibration_id if old else None,
                action="end_old_binding_reset_local_state_recalibrate",
                local_state_reset=True,
            )
        )

    if state.session_id is None and sid is not None:
        state.session_id = str(sid)
    if state.binding_segment_id is None and bid is not None:
        state.binding_segment_id = str(bid)
    if state.device_id is None and did is not None:
        state.device_id = str(did)

    # ---- dedupe (message_id first, else content digest) ------------------
    message_id = chunk.get("message_id")
    dedupe_key = f"id:{message_id}" if isinstance(message_id, str) and message_id else f"digest:{_digest(chunk)}"
    if dedupe_key in state.seen_message_ids:
        return CalibrationUpdate(
            accepted=False,
            duplicate=True,
            events=tuple(events),
            calibration=state.calibration,
            calibration_status=state.calibration_status,
            flex_snapshot=state.snapshot(),
            reason="duplicate_message",
            at_ms=at_ms,
        )

    # ---- explicit control events -----------------------------------------
    if event == "stream_lost":
        if state.flex_tracker is not None:
            state.flex_tracker.reset("stream_lost")
        state.rest_buffer = {"flex": [], "emg": [], "gyro": []}
        state.last_t_ms = None
        state.reset_count += 1
        events.append(
            _event(
                kind="stream_loss_reset",
                reason="stream_lost",
                at_ms=at_ms,
                state=state,
                old_calibration_id=state.calibration.calibration_id if state.calibration else None,
                action="reset_flex_rolling_state_only",
                local_state_reset=True,
            )
        )
        _remember_seen(state, dedupe_key, cfg_all)
        state.events_emitted += len(events)
        return CalibrationUpdate(
            accepted=False,
            duplicate=False,
            events=tuple(events),
            calibration=state.calibration,
            calibration_status=state.calibration_status,
            flex_snapshot=state.snapshot(),
            reason="stream_lost",
            at_ms=at_ms,
        )
    if event in ("rewear", "binding_change", "session_switch"):
        reason = {
            "rewear": "rewear_detected",
            "binding_change": "binding_change_requested",
            "session_switch": "session_switch_requested",
        }[event]
        old = state._invalidate(reason, at_ms)
        state.last_t_ms = None
        events.append(
            _event(
                kind="calibration_invalidated",
                reason=reason,
                at_ms=at_ms,
                state=state,
                old_calibration_id=old.calibration_id if old else None,
                action="end_binding_reset_local_state_recalibrate",
                local_state_reset=True,
            )
        )
        _remember_seen(state, dedupe_key, cfg_all)
        state.events_emitted += len(events)
        return CalibrationUpdate(
            accepted=False,
            duplicate=False,
            events=tuple(events),
            calibration=state.calibration,
            calibration_status=state.calibration_status,
            flex_snapshot=None,
            reason=reason,
            at_ms=at_ms,
        )

    # ---- stream identity / continuity ------------------------------------
    stream_id = chunk.get("stream_id")
    if isinstance(stream_id, str) and stream_id:
        if state.stream_id is not None and stream_id != state.stream_id:
            if state.flex_tracker is not None:
                state.flex_tracker.reset("stream_switched")
            state.rest_buffer = {"flex": [], "emg": [], "gyro": []}
            state.last_t_ms = None
            state.reset_count += 1
            events.append(
                _event(
                    kind="stream_switched",
                    reason="stream_id_changed",
                    at_ms=at_ms,
                    state=state,
                    old_calibration_id=state.calibration.calibration_id if state.calibration else None,
                    action="reset_rolling_state_new_stream",
                    local_state_reset=True,
                )
            )
        state.stream_id = stream_id
    continuity_id = chunk.get("continuity_id")
    if isinstance(continuity_id, str) and continuity_id:
        if state.continuity_id is not None and continuity_id != state.continuity_id:
            if state.flex_tracker is not None:
                state.flex_tracker.reset("continuity_changed")
            state.rest_buffer = {"flex": [], "emg": [], "gyro": []}
            state.last_t_ms = None
            state.reset_count += 1
            events.append(
                _event(
                    kind="continuity_reset",
                    reason="continuity_id_changed",
                    at_ms=at_ms,
                    state=state,
                    old_calibration_id=state.calibration.calibration_id if state.calibration else None,
                    action="reset_rolling_state_no_old_valley",
                    local_state_reset=True,
                )
            )
        state.continuity_id = continuity_id

    channels = _chunk_channels(chunk)

    # parse FLEX early for out-of-order handling
    flex_t: tuple[float, ...] = ()
    flex_v: tuple[float, ...] = ()
    if channels.get("flex") is not None:
        flex_t, flex_v = parse_flex_series(channels["flex"])
        if any(flex_t[i + 1] <= flex_t[i] for i in range(len(flex_t) - 1)):
            raise FlexInputError("NON_MONOTONIC_TIME", "chunk flex t_ms must be strictly increasing")

    primary_times = list(flex_t)
    if not primary_times:
        mt = _max_time_in_channels(channels)
        if mt is not None:
            primary_times = [mt]

    if primary_times and state.last_t_ms is not None and primary_times[-1] <= state.last_t_ms:
        events.append(
            _event(
                kind="out_of_order_ignored",
                reason="chunk_ends_before_or_at_last_t_ms",
                at_ms=at_ms,
                state=state,
                old_calibration_id=state.calibration.calibration_id if state.calibration else None,
                action="ignore_stale_chunk",
                local_state_reset=False,
                detail={"last_t_ms": state.last_t_ms, "chunk_last_t_ms": primary_times[-1]},
            )
        )
        _remember_seen(state, dedupe_key, cfg_all)
        state.events_emitted += len(events)
        return CalibrationUpdate(
            accepted=False,
            duplicate=False,
            events=tuple(events),
            calibration=state.calibration,
            calibration_status=state.calibration_status,
            flex_snapshot=state.snapshot(),
            reason="out_of_order_ignored",
            at_ms=at_ms,
        )

    clipped = 0
    if primary_times and state.last_t_ms is not None and primary_times[0] <= state.last_t_ms:
        channels, clipped = _clip_flex(channels, state.last_t_ms)
        flex_t, flex_v = parse_flex_series(channels["flex"]) if channels.get("flex") is not None else ((), ())
        if not flex_t:
            _remember_seen(state, dedupe_key, cfg_all)
            return CalibrationUpdate(
                accepted=False,
                duplicate=False,
                events=tuple(events),
                calibration=state.calibration,
                calibration_status=state.calibration_status,
                flex_snapshot=state.snapshot(),
                reason="out_of_order_fully_clipped",
                at_ms=at_ms,
            )

    # ---- process FLEX into rolling tracker -------------------------------
    flex_snapshot = None
    if channels.get("flex") is not None and state.flex_tracker is not None and flex_t:
        flex_snapshot = state.flex_tracker.push(
            {"t_ms": [float(x) for x in flex_t], "adc": [float(x) for x in flex_v]}
        )

    # ---- rest-context drift monitoring -----------------------------------
    if chunk.get("context") == "rest":
        if channels.get("flex") is not None and flex_t:
            state.rest_buffer["flex"].extend((float(ti), float(vi)) for ti, vi in zip(flex_t, flex_v))
        if channels.get("emg") is not None:
            et, ev = parse_emg_series(channels["emg"])
            state.rest_buffer["emg"].extend((float(ti), float(vi)) for ti, vi in zip(et, ev))
        if channels.get("gyro") is not None:
            gt, gx, gy, gz = parse_gyro_series(channels["gyro"])
            state.rest_buffer["gyro"].extend(
                (float(ti), (float(x), float(y), float(z))) for ti, x, y, z in zip(gt, gx, gy, gz)
            )
        # bound buffers
        for key in ("flex", "emg", "gyro"):
            if len(state.rest_buffer[key]) > 2000:
                state.rest_buffer[key] = state.rest_buffer[key][-2000:]
        drift = _rest_drift(state, cfg_all)
        if drift is not None:
            old = state._invalidate("rest_drift_detected", at_ms)
            events.append(
                _event(
                    kind="calibration_invalidated",
                    reason="rest_drift_detected",
                    at_ms=at_ms,
                    state=state,
                    old_calibration_id=old.calibration_id if old else None,
                    action="end_binding_reset_local_state_recalibrate",
                    local_state_reset=True,
                    detail=drift,
                )
            )
            flex_snapshot = None

    # ---- advance last_t (only on accepted data) --------------------------
    if primary_times:
        new_last = primary_times[-1]
        if clipped:
            new_last = flex_t[-1] if flex_t else new_last
        if state.last_t_ms is None or new_last > state.last_t_ms:
            state.last_t_ms = float(new_last)

    _remember_seen(state, dedupe_key, cfg_all)
    state.events_emitted += len(events)

    reason = None
    if clipped:
        reason = "out_of_order_partially_clipped"
    if flex_snapshot is None and state.flex_tracker is not None:
        flex_snapshot = state.flex_tracker.snapshot()

    return CalibrationUpdate(
        accepted=True,
        duplicate=False,
        events=tuple(events),
        calibration=state.calibration,
        calibration_status=state.calibration_status,
        flex_snapshot=flex_snapshot,
        reason=reason,
        at_ms=at_ms,
    )
