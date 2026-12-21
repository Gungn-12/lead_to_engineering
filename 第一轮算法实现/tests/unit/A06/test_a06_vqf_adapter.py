"""A06 VQF adapter: optional-dependency reporting and interface mapping.

The "fake vqf module" below is a **test double** that mimics the documented
official API surface; it is not VQF and is not imported by the package.
"""

from __future__ import annotations

import importlib.util
import types

import pytest

from smartmuscle.orientation import (
    OrientationState,
    create_official_vqf_backend,
    describe_orientation,
    vqf_availability,
)
from smartmuscle.orientation.vqf_adapter import OfficialVqfBackend
from a06_helpers import feed_rest, make_sample

from smartmuscle.orientation.vqf_adapter import BACKEND_NAME_OFFICIAL


def test_vqf_availability_reports_this_environment_honestly():
    info = vqf_availability()
    assert info["backend"] == BACKEND_NAME_OFFICIAL
    assert "Laidig" in info["paper"] and "2023" in info["paper"]
    assert set(info) >= {"available", "version", "reason", "detail"}
    if importlib.util.find_spec("vqf") is None:
        assert info["available"] is False
        assert info["reason"] == "vqf_backend_unavailable"
    else:  # pragma: no cover - only if the optional package gets installed later
        assert info["available"] is True


def test_official_backend_selection_is_unavailable_without_package():
    if importlib.util.find_spec("vqf") is not None:  # pragma: no cover
        pytest.skip("optional official vqf package is installed in this environment")
    selection = create_official_vqf_backend()
    assert selection.available is False
    assert selection.backend is None
    assert selection.reason == "vqf_backend_unavailable"


def test_default_state_reports_unavailable_but_still_gives_gravity_reference():
    state = OrientationState()
    rows = feed_rest(state, 40)
    last = rows[-1]
    assert last.status == "unavailable"
    assert last.reason == "vqf_backend_unavailable"
    assert last.quaternion_wxyz is None
    assert last.quality == 0.0
    assert last.six_axis is True
    assert last.gravity_reference is not None and last.gravity_reference.valid
    assert last.gravity_reference.up_sensor == pytest.approx((0.0, 0.0, 1.0), abs=1e-9)

    feats = describe_orientation({"start_ms": 0.0, "end_ms": 400.0}, state.trajectory())
    assert feats.status == "available"
    assert feats.mode == "gravity_reference"
    assert feats.rotation_axis_world is None
    assert feats.axis_gravity_angle_deg is None
    assert feats.axis_reason == "requires_quaternion_orientation"
    assert feats.start_up_sensor == pytest.approx((0.0, 0.0, 1.0), abs=1e-9)
    assert "quaternion_unavailable" in feats.reasons
    assert feats.heading_reliable is False


class _FakeVqf:
    """Mimics the documented official ``vqf.VQF`` API (test double only)."""

    instances: list = []

    def __init__(self, gyrTs, accTs=-1, magTs=-1):
        self.gyrTs = gyrTs
        self.accTs = accTs
        self.magTs = magTs
        self.gyro_calls = []
        self.acc_calls = []
        self.mag_calls = []
        self.biasEstimationEnabled = True
        _FakeVqf.instances.append(self)

    def updateGyro(self, g, ts):
        self.gyro_calls.append((list(g), ts))

    def updateAcc(self, a, ts):
        self.acc_calls.append((list(a), ts))

    def updateMag(self, m, ts):
        self.mag_calls.append((list(m), ts))

    def getQuat6D(self):
        return [1.0, 0.0, 0.0, 0.0]

    def getQuat9D(self):
        return [0.7071067811865476, 0.0, 0.7071067811865475, 0.0]

    def getBiasEstimate(self):
        return [0.001, 0.002, 0.003, 0.0, 0.0, 0.0]


def _fake_vqf_module():
    mod = types.SimpleNamespace(VQF=_FakeVqf)
    return mod


def test_adapter_maps_si_units_period_and_wxyz_quaternion_to_the_official_api():
    _FakeVqf.instances.clear()
    cfg = {"config_version": "unit-test-config"}
    backend = OfficialVqfBackend(cfg, bias_estimation_enabled=True, vqf_module=_fake_vqf_module())
    obj = _FakeVqf.instances[-1]
    # sampling period comes from t_ms config: 10 ms -> 0.01 s
    assert obj.gyrTs == pytest.approx(0.01)
    assert obj.accTs == pytest.approx(0.01)
    assert obj.magTs == pytest.approx(0.01)
    # values are passed through in SI units (rad/s, m/s^2, uT) unchanged
    backend.update_gyro((0.1, -0.2, 0.3), 0.01)
    backend.update_acc((0.0, 0.0, 9.80665), 0.01)
    assert obj.gyro_calls == [([0.1, -0.2, 0.3], 0.01)]
    assert obj.acc_calls == [([0.0, 0.0, 9.80665], 0.01)]
    assert backend.get_quaternion() == pytest.approx((1.0, 0.0, 0.0, 0.0))
    assert backend.get_bias_estimate() == pytest.approx((0.001, 0.002, 0.003))
    # after a magnetic update the 9D quaternion accessor is used
    backend.update_mag((20.0, -10.0, 30.0), 0.01)
    assert obj.mag_calls == [([20.0, -10.0, 30.0], 0.01)]
    assert backend.get_quaternion() == pytest.approx((0.7071067811865476, 0.0, 0.7071067811865475, 0.0))
    # the internal estimator stays enabled when requested (A04 bias not used)
    assert obj.biasEstimationEnabled is True
    assert backend.bias_estimation_controllable is True

    # disabling the internal estimator is propagated to the documented VQF parameter
    _FakeVqf.instances.clear()
    backend_no_internal = OfficialVqfBackend(
        cfg, bias_estimation_enabled=False, vqf_module=_fake_vqf_module()
    )
    assert _FakeVqf.instances[-1].biasEstimationEnabled is False
    assert backend_no_internal.bias_estimation_controllable is True


def test_factory_uses_fake_module_when_available(monkeypatch):
    _FakeVqf.instances.clear()
    import smartmuscle.orientation.vqf_adapter as adapter

    monkeypatch.setattr(adapter.importlib, "import_module", lambda name: _fake_vqf_module())
    selection = create_official_vqf_backend(bias_estimation_enabled=True)
    assert selection.available is True
    assert selection.backend is not None
    assert selection.backend_name == BACKEND_NAME_OFFICIAL
    assert selection.bias_estimation_controllable is True


def test_backend_init_failure_is_reported_as_structured_unavailable(monkeypatch):
    import smartmuscle.orientation.vqf_adapter as adapter

    monkeypatch.setattr(
        adapter,
        "vqf_availability",
        lambda: {"available": True, "version": "0.0-test", "reason": None, "detail": None},
    )

    class _Broken:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("boom")

    monkeypatch.setattr(adapter.importlib, "import_module", lambda name: types.SimpleNamespace(VQF=_Broken))
    selection = create_official_vqf_backend()
    assert selection.available is False
    assert selection.reason == "vqf_backend_init_failed"
    assert selection.backend is None
    assert any("boom" in n for n in selection.notes)


def test_state_with_injected_test_double_is_labelled_not_vqf():
    """The state machine can be driven with a test-double backend."""

    from a06_helpers import make_factory

    state = OrientationState(backend_factory=make_factory())
    row = state.update(make_sample(0.0))
    assert row.status == "pending" and row.reason == "warmup"
    rows = feed_rest(state, 30)
    last = rows[-1]
    assert last.status == "available"
    assert last.quaternion_wxyz == pytest.approx((1.0, 0.0, 0.0, 0.0), abs=1e-12)
    info = state.status()[0]
    assert info["backend_name"] == "test_double_not_vqf"
    assert info["backend_available"] is True
