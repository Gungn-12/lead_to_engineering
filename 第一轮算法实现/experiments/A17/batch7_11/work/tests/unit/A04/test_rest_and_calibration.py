"""A04 · 静息参考与 calibrate（算法 03 的 A04 范围）。"""

from __future__ import annotations

import copy

import pytest

from builders import (
    make_binding,
    make_calibration,
    make_rest,
    make_trial,
    make_trials,
)
from smartmuscle.calibration import (
    CalibrationInputError,
    calibrate,
    summarize_rest,
)


# --------------------------------------------------------------------------
# 静息参考：先查缺口、饱和、运动污染，再估计基线/噪声/偏置
# --------------------------------------------------------------------------


def test_rest_reference_estimates_baselines_noise_and_bias():
    rr = summarize_rest(make_rest())
    assert rr.status == "valid"
    assert rr.usable is True
    assert rr.reasons == ()
    assert rr.duration_ms == pytest.approx(3200.0)
    flex = rr.estimates["flex"]
    assert flex["rest_median_adc"] == pytest.approx(100.0)
    # ±0.4 alternation -> MAD sigma = 1.4826 * 0.4
    assert flex["sigma_adc"] == pytest.approx(1.4826 * 0.4)
    assert rr.sample_counts["flex"] == 160
    assert rr.sample_counts["emg"] == 1600
    assert rr.sample_counts["gyro"] == 320
    emg = rr.estimates["emg"]
    assert abs(emg["mean_uV"]) < 0.1
    assert emg["sigma_uV"] > 0.5
    assert emg["rms_uV"] > 0.5
    gyro = rr.estimates["gyro"]
    assert gyro["bias_rad_s"] == pytest.approx([0.01, -0.02, 0.005], abs=5e-4)
    assert len(gyro["sigma_rad_s"]) == 3
    assert rr.checks["gap"]["ok"] is True
    assert rr.checks["saturation"]["ok"] is True
    assert rr.checks["motion"]["ok"] is True


def test_rest_gap_is_invalid():
    rest = make_rest()
    # remove a 200 ms FLEX slice, keep the declared [0,3200) window
    drop = 20
    del rest["flex"]["t_ms"][drop : drop + 10]
    del rest["flex"]["adc"][drop : drop + 10]
    rr = summarize_rest(rest)
    assert rr.status == "invalid"
    assert "rest_gap" in rr.reasons
    assert rr.checks["gap"]["ok"] is False


def test_rest_saturation_is_invalid():
    rest = make_rest(with_emg=False, with_gyro=False)
    rest["flex"]["rail"] = 2000.0
    rest["flex"]["adc"][40] = 2000.0
    rr = summarize_rest(rest)
    assert rr.status == "invalid"
    assert "rest_saturated" in rr.reasons
    assert rr.checks["saturation"]["ok"] is False


def test_rest_motion_contamination_is_invalid():
    rest = make_rest()
    # raise the last 60 gyro samples (all three axes) well above 0.05 rad/s p95
    for axis in ("x_rad_s", "y_rad_s", "z_rad_s"):
        arr = rest["gyro"][axis]
        for i in range(len(arr) - 60, len(arr)):
            arr[i] += 0.4
    rr = summarize_rest(rest)
    assert rr.status == "invalid"
    assert "rest_motion_contamination" in rr.reasons
    assert rr.checks["motion"]["ok"] is False


def test_rest_short_is_pending_not_invalid():
    rr = summarize_rest(make_rest(duration_ms=1000.0))
    assert rr.status == "pending"
    assert "rest_too_short" in rr.reasons
    assert rr.usable is False


def test_rest_flatline_is_invalid():
    rest = make_rest(with_emg=False, with_gyro=False)
    rest["flex"]["adc"] = [100.0] * len(rest["flex"]["adc"])
    rr = summarize_rest(rest)
    assert rr.status == "invalid"
    assert "rest_flatline" in rr.reasons


def test_rest_empty_is_invalid():
    rr = summarize_rest({"start_ms": 0, "end_ms": 4000})
    assert rr.status == "invalid"
    assert "rest_empty" in rr.reasons


# --------------------------------------------------------------------------
# calibrate：contract 记录、三次试做、极性、一致性与门控
# --------------------------------------------------------------------------


def test_calibration_record_validates_and_is_bound_to_binding():
    from smartmuscle.core import validate_record, validate_records

    rest = make_rest()
    trials = make_trials(1)
    binding = make_binding()
    cal = calibrate(rest, trials, binding)

    assert cal.status == "valid"
    assert cal.usable is True
    assert cal.flex_valid is True
    assert cal.flex_polarity == 1
    assert cal.record["record_type"] == "calibration"
    assert cal.record["binding_segment_id"] == binding["id"]
    assert cal.record["session_id"] == binding["session_id"]
    assert cal.record["device_id"] == binding["device_id"]
    assert cal.record["schema_version"] == "1.0.0"
    assert validate_record(cal.record, record_type="calibration").valid
    res = validate_records([binding, cal.record], require_references=False)
    assert res.valid, [e.to_dict() if hasattr(e, "to_dict") else e for e in res.errors]
    # deterministic id + standard metadata
    assert cal.calibration_id.startswith("cal-a04-")
    assert cal.parameters["config_version"] == "A04-CFG-B3-R1"
    assert cal.parameters["contract_version"] == "1.0.0"
    assert cal.record["valid_from_ms"] == cal.record["available_at_ms"]
    assert cal.record["available_at_ms"] == cal.record["revision_time_ms"]
    assert cal.record["valid_from_ms"] == pytest.approx(3200.0 + 3 * 2500.0)


def test_three_trials_persist_polarity_amplitude_and_consistency():
    cal = make_calibration(1)
    assert len(cal.trials) == 3
    assert [t["index"] for t in cal.trials] == [1, 2, 3]
    assert [t["polarity"] for t in cal.trials] == [1, 1, 1]
    for t in cal.trials:
        assert t["valid"] is True
        assert t["amplitude_adc"] == pytest.approx(40.0, abs=0.01)
        assert t["direction_verified"] is True
        assert t["reasons"] == []
    flex = cal.channels["flex"]
    assert flex["trials_consistent"] is True
    assert flex["amplitude_cv"] == pytest.approx(0.0, abs=1e-9)
    assert flex["mean_amplitude_adc"] == pytest.approx(40.0, abs=0.01)
    assert flex["trial_polarities"] == [1, 1, 1]


def test_positive_and_negative_polarity_both_amplitude_40():
    """静息 100、加载 140 与静息 100、加载 60：极性 +1/-1，增量同为 40。"""

    cal_pos = make_calibration(1)
    cal_neg = make_calibration(-1)
    assert cal_pos.flex_polarity == 1
    assert cal_neg.flex_polarity == -1
    assert cal_pos.channels["flex"]["mean_amplitude_adc"] == pytest.approx(40.0, abs=0.01)
    assert cal_neg.channels["flex"]["mean_amplitude_adc"] == pytest.approx(40.0, abs=0.01)
    assert cal_pos.flex_rest_median_adc == pytest.approx(100.0)
    assert cal_neg.flex_rest_median_adc == pytest.approx(100.0)


def test_conflicting_trial_polarities_disable_flex_without_forcing_sign():
    trials = [make_trial(1, 40.0), make_trial(2, 40.0), make_trial(3, -40.0)]
    cal = calibrate(make_rest(), trials, make_binding())
    assert cal.status == "valid"  # rest baseline itself is fine
    assert cal.flex_valid is False
    assert cal.flex_polarity is None
    assert cal.channels["flex"]["reason"] == "flex_polarity_conflict"
    gate = cal.flex_gate()
    assert gate["use_flex"] is False
    assert gate["reason"] == "flex_polarity_conflict"


def test_incomplete_trials_disable_flex():
    cal = calibrate(make_rest(), make_trials(1, count=2), make_binding())
    assert cal.flex_valid is False
    assert cal.channels["flex"]["reason"] == "flex_trials_incomplete"
    assert cal.flex_gate()["use_flex"] is False


def test_direction_unverified_trial_is_recorded_and_disables_flex():
    trials = make_trials(1)
    trials[1]["direction_verified"] = False
    cal = calibrate(make_rest(), trials, make_binding())
    assert cal.flex_valid is False
    assert cal.channels["flex"]["reason"] == "flex_trials_incomplete"
    bad = [t for t in cal.trials if not t["valid"]]
    assert len(bad) == 1
    assert "trial_direction_unverified" in bad[0]["reasons"]


def test_inconsistent_amplitudes_disable_flex():
    trials = [make_trial(1, 40.0), make_trial(2, 40.0), make_trial(3, 160.0)]
    cal = calibrate(make_rest(), trials, make_binding())
    assert cal.flex_valid is False
    assert cal.channels["flex"]["reason"] == "flex_trial_amplitude_inconsistent"


def test_trial_gap_is_recorded_as_invalid_trial():
    trials = make_trials(1)
    # remove a middle slice from trial 1 flex -> gap in the trial window
    ft = trials[0]["flex"]["t_ms"]
    fv = trials[0]["flex"]["adc"]
    del ft[60:90]
    del fv[60:90]
    cal = calibrate(make_rest(), trials, make_binding())
    assert cal.trials[0]["valid"] is False
    assert "trial_gap" in cal.trials[0]["reasons"]
    assert cal.flex_valid is False


def test_emg_reference_quantiles_come_from_loading_phase_only():
    cal = make_calibration(1)
    emg = cal.channels["emg"]
    assert emg["calibrated"] is True
    assert emg["ref_p50_uV"] is not None and emg["ref_p50_uV"] > 50.0
    assert emg["ref_p90_uV"] is not None and emg["ref_p90_uV"] >= emg["ref_p50_uV"]


def test_gain_alpha_null_without_reliable_reference():
    cal = make_calibration(1)
    gain = cal.parameters["gain"]
    assert gain["cross_day_comparison"] == "blocked_until_A16_conditions_verified"
    for modality in ("emg", "flex"):
        assert gain[modality]["available"] is False
        assert gain[modality]["alpha"] is None
        assert gain[modality]["reason"] == "no_reliable_personal_reference"
    assert cal.parameters["channels"]["emg"]["rest_mean_uV"] is not None


def test_gain_alpha_has_explicit_numerator_denominator_and_units():
    base = make_calibration(1)
    emg_p50 = base.channels["emg"]["ref_p50_uV"]
    flex_amp = base.channels["flex"]["mean_amplitude_adc"]
    cal = calibrate(
        make_rest(),
        make_trials(1),
        make_binding(),
        personal_reference={"emg_ref_p50_uV": emg_p50 / 2.0, "flex_mean_amplitude_adc": flex_amp / 4.0},
    )
    gain = cal.parameters["gain"]
    assert gain["emg"]["available"] is True
    assert gain["emg"]["alpha"] == pytest.approx(2.0)
    assert gain["emg"]["unit"] == "1"
    assert gain["emg"]["numerator"]["unit"] == "uV"
    assert gain["emg"]["denominator"]["unit"] == "uV"
    assert gain["emg"]["numerator"]["value"] == pytest.approx(emg_p50)
    assert gain["emg"]["denominator"]["value"] == pytest.approx(emg_p50 / 2.0)
    assert gain["flex"]["alpha"] == pytest.approx(4.0)
    assert gain["flex"]["numerator"]["unit"] == "ADC"
    assert gain["flex"]["denominator"]["unit"] == "ADC"
    # descriptive only; never claims cross-day comparability
    assert gain["cross_day_comparison"] == "blocked_until_A16_conditions_verified"


# --------------------------------------------------------------------------
# 安装方向：无姿态约束保留可识别主轴；有约束才求旋转并检查正交/行列式
# --------------------------------------------------------------------------


def test_mount_axis_is_kept_without_posture_constraints():
    cal = make_calibration(1)
    mount = cal.channels["mount"]
    axis = mount["main_axis_device"]
    assert axis == pytest.approx([1.0, 0.0, 0.0], abs=1e-3)
    assert mount["axis_valid"] is True
    assert mount["rotation"]["matrix"] is None
    assert mount["rotation"]["reason"] == "insufficient_posture_constraints"
    assert mount["calibrated"] is False


def test_mount_rotation_validated_for_orthonormality_and_determinant():
    import math

    cal = calibrate(
        make_rest(),
        make_trials(1),
        make_binding(),
        posture_constraints={
            "body_frame": "demo_body_frame",
            "pairs": [
                {"device": [1.0, 0.0, 0.0], "body": [0.0, 1.0, 0.0]},
                {"device": [0.0, 1.0, 0.0], "body": [-1.0, 0.0, 0.0]},
            ],
        },
    )
    mount = cal.channels["mount"]
    rot = mount["rotation"]
    assert rot["status"] == "valid"
    assert rot["direction"] == "device_to_body"
    assert rot["determinant"] == pytest.approx(1.0, abs=1e-9)
    assert rot["orthogonality_max_error"] < 1e-9
    expected = [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
    for i in range(3):
        for j in range(3):
            assert abs(rot["matrix"][i][j] - expected[i][j]) < 1e-9
    # R^T R == I
    r = rot["matrix"]
    for i in range(3):
        for j in range(3):
            assert sum(r[k][i] * r[k][j] for k in range(3)) == pytest.approx(1.0 if i == j else 0.0)
    assert math.isclose(rot["determinant"], 1.0)


def test_mount_rotation_rejects_non_orthonormal_constraints():
    cal = calibrate(
        make_rest(),
        make_trials(1),
        make_binding(),
        posture_constraints={
            "pairs": [
                {"device": [1.0, 0.0, 0.0], "body": [1.0, 0.0, 0.0]},
                {"device": [1.0, 0.0, 0.0], "body": [0.0, 1.0, 0.0]},
            ]
        },
    )
    rot = cal.channels["mount"]["rotation"]
    assert rot["status"] == "unavailable"
    assert rot["matrix"] is None
    assert rot["reason"] == "posture_constraints_not_orthonormal"


# --------------------------------------------------------------------------
# 质量门控传播 / 输入错误 / 不修改输入
# --------------------------------------------------------------------------


def test_rest_gap_propagates_to_invalid_calibration_and_flex_gate():
    rest = make_rest()
    del rest["flex"]["t_ms"][20:30]
    del rest["flex"]["adc"][20:30]
    cal = calibrate(rest, make_trials(1), make_binding())
    assert cal.status == "invalid"
    assert cal.flex_valid is False
    assert cal.channels["flex"]["reason"] == "rest_not_valid"
    assert cal.flex_gate()["use_flex"] is False


def test_short_rest_yields_pending_calibration_not_usable():
    cal = calibrate(make_rest(duration_ms=1000.0), make_trials(1), make_binding())
    assert cal.status == "pending"
    assert cal.usable is False
    assert cal.flex_valid is False
    assert "rest_too_short" in cal.parameters["reasons"]


def test_calibrate_does_not_mutate_its_inputs():
    rest = make_rest()
    trials = make_trials(1)
    binding = make_binding()
    before = copy.deepcopy((rest, trials, binding))
    calibrate(rest, trials, binding)
    assert (rest, trials, binding) == before


def test_malformed_binding_raises_input_error():
    bad = make_binding()
    bad.pop("session_id")
    with pytest.raises(CalibrationInputError) as excinfo:
        calibrate(make_rest(), make_trials(1), bad)
    assert excinfo.value.code == "MALFORMED_BINDING"


def test_non_monotonic_rest_time_raises_input_error():
    rest = make_rest(with_emg=False, with_gyro=False)
    rest["flex"]["t_ms"][10], rest["flex"]["t_ms"][11] = (
        rest["flex"]["t_ms"][11],
        rest["flex"]["t_ms"][10],
    )
    with pytest.raises(CalibrationInputError):
        summarize_rest(rest)


def test_config_file_matches_baked_default():
    from smartmuscle.calibration import DEFAULT_CONFIG, load_config

    loaded = load_config("configs/A04/calibration.json")
    assert loaded == DEFAULT_CONFIG
    assert loaded["config_version"] == "A04-CFG-B3-R1"
    assert loaded["status"] == "example_default_unfrozen"
