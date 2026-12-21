"""A02 内部值对象 → A01 冻结 ``contracts/v1`` 记录（dict）的建造器。

只产出**单条**记录 dict（``validate_record`` 可校验）；跨记录引用（如
``clock_segment`` 的设备、``coverage_boundary`` 的 stream/clock、``source_ids``）
由调用方在自己的归档里补齐并跑 ``validate_records``。这些函数不写盘、不改
A01 文件。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .clock import ClockFit
from .state import CoverageBoundary, GapEvent

SCHEMA_VERSION = "1.0.0"


def clock_segment_record(
    fit: ClockFit,
    *,
    record_id: str,
    session_id: str,
    device_id: str,
    sequence: int,
    source_ids: Sequence[str],
    valid_from_ms: float,
    valid_to_ms: float | None,
    available_at_ms: float,
    revision_time_ms: float | None = None,
    event_time_ms: float | None = None,
    revision: int = 1,
    supersedes_clock_segment_id: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """``fit`` → A01 ``clock_segment`` 记录。

    ``valid_from_ms`` / ``valid_to_ms`` 是会话 ms 半开区间；``event_time_ms``
    默认取 ``valid_from_ms``（该段生效点），``revision_time_ms`` 默认等于
    ``available_at_ms``。``device_time_origin_us`` 写成十进制字符串。
    """

    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "record_type": "clock_segment",
        "id": record_id,
        "revision": revision,
        "source_ids": list(source_ids),
        "event_time_ms": float(valid_from_ms if event_time_ms is None else event_time_ms),
        "available_at_ms": float(available_at_ms),
        "revision_time_ms": float(available_at_ms if revision_time_ms is None else revision_time_ms),
        "session_id": session_id,
        "device_id": device_id,
        "sequence": sequence,
        "device_time_origin_us": str(int(fit.device_time_origin_us)),
        "session_time_origin_ms": float(fit.session_time_origin_ms),
        "rate": float(fit.rate),
        "residual_bound_ms": float(fit.fit_residual_bound_ms),
        "valid_from_ms": float(valid_from_ms),
        "valid_to_ms": None if valid_to_ms is None else float(valid_to_ms),
        "method": "affine",
    }
    if supersedes_clock_segment_id is not None:
        record["supersedes_clock_segment_id"] = supersedes_clock_segment_id
    if notes is not None:
        record["notes"] = notes
    return record


def coverage_boundary_record(
    cov: CoverageBoundary,
    *,
    record_id: str,
    source_ids: Sequence[str],
    revision: int = 1,
    available_at_ms: float | None = None,
    revision_time_ms: float | None = None,
) -> dict[str, Any]:
    """:class:`CoverageBoundary` → A01 ``coverage_boundary`` 记录。

    ``available_at_ms`` 缺省使用 cov 的值（可能是 coverage-assumed，调用方
    必须自行知道其依据，见 ``cov.availability_basis``）。
    """

    available = float(cov.available_at_ms if available_at_ms is None else available_at_ms)
    return {
        "schema_version": SCHEMA_VERSION,
        "record_type": "coverage_boundary",
        "id": record_id,
        "revision": revision,
        "source_ids": list(source_ids),
        "stream_id": cov.stream_id,
        "clock_segment_id": cov.clock_segment_id,
        "continuity_id": cov.continuity_id,
        "first_sample_index": int(cov.first_sample_index),
        "sample_count": int(cov.sample_count),
        "coverage_right_ms": float(cov.coverage_right_ms),
        "available_at_ms": available,
        "revision_time_ms": float(available if revision_time_ms is None else revision_time_ms),
    }


def gap_record(
    gap: GapEvent,
    *,
    record_id: str,
    source_ids: Sequence[str],
    revision: int = 1,
    available_at_ms: float | None = None,
    revision_time_ms: float | None = None,
) -> dict[str, Any]:
    """:class:`GapEvent` → A01 ``gap`` 记录（``event_time_ms`` = gap.start_ms）。"""

    available = float(gap.end_ms if available_at_ms is None else available_at_ms)
    return {
        "schema_version": SCHEMA_VERSION,
        "record_type": "gap",
        "id": record_id,
        "revision": revision,
        "source_ids": list(source_ids),
        "event_time_ms": float(gap.start_ms),
        "available_at_ms": available,
        "revision_time_ms": float(available if revision_time_ms is None else revision_time_ms),
        "stream_id": gap.stream_id,
        "clock_segment_id": gap.clock_segment_id,
        "continuity_id": gap.continuity_id,
        "start_ms": float(gap.start_ms),
        "end_ms": float(gap.end_ms),
        "start_sample_index": int(gap.start_sample_index),
        "end_sample_index": int(gap.end_sample_index),
        "reason": gap.reason,
        "confirmed": bool(gap.confirmed),
    }


def signal_stream_record(
    *,
    record_id: str,
    device_id: str,
    binding_segment_id: str,
    session_id: str,
    clock_segment_id: str,
    channel: str,
    modality: str,
    unit: str,
    sample_rate_hz: float,
    grid_origin_device_us: int | str,
    revision: int = 1,
    source_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """建 A01 ``signal_stream`` 记录（仅元数据，不内嵌大数组）。

    ``source_ids`` 是否需要随 Schema 而定（见 A01 冻结 Schema）；调用方可以
    传，本函数只在非 None 时写入。
    """

    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "record_type": "signal_stream",
        "id": record_id,
        "revision": revision,
        "device_id": device_id,
        "binding_segment_id": binding_segment_id,
        "session_id": session_id,
        "clock_segment_id": clock_segment_id,
        "channel": channel,
        "modality": modality,
        "unit": unit,
        "sample_rate_hz": float(sample_rate_hz),
        "grid_origin_device_us": str(int(grid_origin_device_us)),
    }
    if source_ids is not None:
        record["source_ids"] = list(source_ids)
    return record


__all__ = [
    "SCHEMA_VERSION",
    "clock_segment_record",
    "coverage_boundary_record",
    "gap_record",
    "signal_stream_record",
]
