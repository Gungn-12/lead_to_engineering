"""A02 NativeStream -> update_imu sample mapping (read-only adapter)."""

from __future__ import annotations

import types

import pytest

from a06_helpers import G0, make_state
from smartmuscle.orientation import (
    EXPECTED_A02_IMU_AXES,
    OrientationInputError,
    a02_imu_stream_to_samples,
)

AXES = (
    "ax_m_s2", "ay_m_s2", "az_m_s2",
    "gx_rad_s", "gy_rad_s", "gz_rad_s",
    "mx_uT", "my_uT", "mz_uT",
)


def _stream(rows):
    return types.SimpleNamespace(
        values=tuple(rows),
        t_session_ms=tuple(i * 10.0 for i in range(len(rows))),
        sample_index=tuple(range(5, 5 + len(rows))),
        axis_names=AXES,
        clock_segment_id="clk-a02",
        stream_id="stream-imu-a02",
    )


def test_axis_order_constant_matches_a02_documented_order():
    assert EXPECTED_A02_IMU_AXES == AXES


def test_9_axis_rows_map_units_and_order_to_update_imu_samples():
    rows = [(0.0, 0.0, G0, 0.1, 0.2, 0.3, 20.0, -10.0, 30.0)] * 3
    samples = a02_imu_stream_to_samples(_stream(rows), device_id="dev-a02", session_id="sess-a02")
    assert len(samples) == 3
    s0 = samples[0]
    assert s0["device_id"] == "dev-a02" and s0["session_id"] == "sess-a02"
    assert s0["clock_segment_id"] == "clk-a02"
    assert s0["t_ms"] == 0.0
    assert s0["acc_m_s2"] == [0.0, 0.0, G0]
    assert s0["gyro_rad_s"] == [0.1, 0.2, 0.3]  # rad/s unchanged
    assert s0["mag_uT"] == [20.0, -10.0, 30.0]  # uT unchanged
    assert s0["mag_valid"] is True
    assert s0["sample_index"] == 5
    assert s0["source_ids"] == ["stream-imu-a02"]

    state = make_state()
    first = state.update(s0)
    assert first.status == "pending" and first.reason == "warmup"
    assert state.status()[0]["total_samples"] == 1


def test_6_axis_rows_have_no_mag_and_slice_is_half_open():
    rows = [(0.0, 0.0, G0, 0.0, 0.0, 0.0)] * 5
    samples = a02_imu_stream_to_samples(_stream(rows), device_id="d", start=1, end=4)
    assert len(samples) == 3
    assert samples[0]["sample_index"] == 6
    assert samples[-1]["sample_index"] == 8
    assert all("mag_uT" not in s and s["mag_valid"] is False for s in samples)
    assert "session_id" not in samples[0]


def test_bad_axis_order_or_slice_raises_stable_error():
    stream = _stream([(0.0, 0.0, G0, 0.0, 0.0, 0.0)])
    stream.axis_names = ("gx_rad_s", "gy_rad_s", "gz_rad_s", "ax_m_s2", "ay_m_s2", "az_m_s2")
    with pytest.raises(OrientationInputError) as exc:
        a02_imu_stream_to_samples(stream, device_id="d")
    assert exc.value.code == "a02_axis_order_unexpected"
    with pytest.raises(OrientationInputError):
        a02_imu_stream_to_samples(_stream([(0.0, 0.0, G0, 0.0, 0.0, 0.0)]), device_id="d", start=0, end=5)
