"""Frozen A10 feature orders, units and feature/model compatibility metadata.

The five exercise labels and all feature orders are constants.  Nothing in this
module reads labels, file names or plan boundaries at inference time.  Units
are ASCII tokens (``uV`` for microvolt, ``rad/s``, ``m/s^2``, ``uT``,
``ADC``, ``Hz``, ``deg/s`` and dimensionless ``1``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MODULE_VERSION = "A10-B5-R1"
CLASSES: tuple[str, ...] = ("bench", "curl", "fly", "lateral_raise", "shoulder_press")
CLASS_INDEX: dict[str, int] = {name: index for index, name in enumerate(CLASSES)}

IMU_SAMPLE_STEP_MS = 10.0
EMG_SAMPLE_STEP_MS = 2.0
FLEX_SAMPLE_STEP_MS = 20.0
BIN_MS = 20.0
EMG_SAMPLES_PER_BIN = 10
FLEX_BASELINE_SAMPLES = 250
RELATIVE_DENOM_EPS = 1e-8
HISTORY_MDF_PROFILE = "history_bin256"
DEPLOYMENT_MDF_PROFILE = "welch_v04"

AXES = ("ax", "ay", "az", "gx", "gy", "gz", "mx", "my", "mz")
AXIS_UNITS = ("m/s^2", "m/s^2", "m/s^2", "rad/s", "rad/s", "rad/s", "uT", "uT", "uT")
SIX_AXES = AXES[:6]
SIX_AXIS_UNITS = AXIS_UNITS[:6]

B_NAMES = tuple(
    [f"imu_mean_{axis}_m_s2" for axis in ("ax", "ay", "az")]
    + [f"imu_mean_{axis}_rad_s" for axis in ("gx", "gy", "gz")]
    + [f"imu_mean_{axis}_uT" for axis in ("mx", "my", "mz")]
    + [f"imu_std_{axis}_m_s2" for axis in ("ax", "ay", "az")]
    + [f"imu_std_{axis}_rad_s" for axis in ("gx", "gy", "gz")]
    + [f"imu_std_{axis}_uT" for axis in ("mx", "my", "mz")]
    + ["imu_gyro_norm_p95_deg_s"]
)
B_UNITS = AXIS_UNITS + AXIS_UNITS + ("deg/s",)

S_NAMES = tuple(
    [f"imu6_mean_{axis}_m_s2" for axis in ("ax", "ay", "az")]
    + [f"imu6_mean_{axis}_rad_s" for axis in ("gx", "gy", "gz")]
    + [f"imu6_std_{axis}_m_s2" for axis in ("ax", "ay", "az")]
    + [f"imu6_std_{axis}_rad_s" for axis in ("gx", "gy", "gz")]
    + ["imu_gyro_norm_p95_deg_s"]
)
S_UNITS = SIX_AXIS_UNITS + SIX_AXIS_UNITS + ("deg/s",)

P_NAMES = tuple(
    f"imu_q{quarter}_mean_{axis}_{'m_s2' if axis[0] == 'a' else 'rad_s'}"
    for quarter in (1, 2, 3, 4)
    for axis in ("ax", "ay", "az", "gx", "gy", "gz")
)
P_UNITS = SIX_AXIS_UNITS * 4

BP_NAMES = B_NAMES + P_NAMES
BP_UNITS = B_UNITS + P_UNITS
SP_NAMES = S_NAMES + P_NAMES
SP_UNITS = S_UNITS + P_UNITS

L_NAMES = (
    "emg_rms_uV",
    "emg_mdf_Hz",
    "flex_delta_p10_ADC",
    "flex_delta_p50_ADC",
    "flex_delta_p90_ADC",
    "flex_delta_p100_ADC",
)
L_UNITS = ("uV", "Hz", "ADC", "ADC", "ADC", "ADC")
R_NAMES = tuple(
    f"{signal}_rel_mean_q{quarter}"
    for signal in ("emg", "flex")
    for quarter in (1, 2, 3, 4)
)
R_UNITS = ("1",) * 8
LR_NAMES = L_NAMES + R_NAMES
LR_UNITS = L_UNITS + R_UNITS


@dataclass(frozen=True)
class FeatureSpec:
    """Versioned feature definition used by both training and inference.

    ``mdf_profile`` and the Hann window fields describe the MDF provenance
    where MDF is actually used (histograms/whole-session EMG branches).  They
    are ``None``/zero for IMU-only definitions, which have no MDF dependency.
    """

    profile: str
    feature_id: str
    feature_version: str
    feature_scope: str
    mdf_profile: str | None
    branch: str
    sampling_rate_hz: float
    window_type: str
    window_samples: int
    overlap_samples: int
    band_hz: tuple[float, float] | None
    algorithm_version: str
    names: tuple[str, ...]
    units: tuple[str, ...]

    def spec_dict(self) -> dict[str, Any]:
        """Return the generic fields as a JSON-compatible mapping."""

        return {
            "profile": self.profile,
            "feature_id": self.feature_id,
            "feature_version": self.feature_version,
            "feature_scope": self.feature_scope,
            "mdf_profile": self.mdf_profile,
            "branch": self.branch,
            "sampling_rate_hz": self.sampling_rate_hz,
            "window_type": self.window_type,
            "window_samples": self.window_samples,
            "overlap_samples": self.overlap_samples,
            "band_hz": list(self.band_hz) if self.band_hz is not None else None,
            "algorithm_version": self.algorithm_version,
        }

    def contract_dict(self) -> dict[str, Any]:
        """Return an A01 ``FeatureSpec`` mapping when MDF provenance exists."""

        if self.mdf_profile is None:
            raise ValueError(
                "IMU-only feature definitions have no MDF profile and are intentionally "
                "not represented as A01 FeatureSpec records"
            )
        data = self.spec_dict()
        data.pop("profile")
        return data

    def card_dict(self) -> dict[str, Any]:
        data = self.spec_dict()
        data["names"] = list(self.names)
        data["units"] = list(self.units)
        data["dimension"] = len(self.names)
        return data


def _imu_spec(
    profile: str,
    feature_id: str,
    feature_version: str,
    names: tuple[str, ...],
    units: tuple[str, ...],
) -> FeatureSpec:
    return FeatureSpec(
        profile=profile,
        feature_id=feature_id,
        feature_version=feature_version,
        feature_scope="rep",
        mdf_profile=None,
        branch="raw",
        sampling_rate_hz=100.0,
        window_type="rep_index_ceil_10ms",
        window_samples=0,
        overlap_samples=0,
        band_hz=None,
        algorithm_version="a10.imu_features.v1.0.0",
        names=names,
        units=units,
    )


def _hist_given_spec(
    profile: str,
    feature_id: str,
    feature_version: str,
    names: tuple[str, ...],
    units: tuple[str, ...],
) -> FeatureSpec:
    return FeatureSpec(
        profile=profile,
        feature_id=feature_id,
        feature_version=feature_version,
        feature_scope="rep",
        mdf_profile=HISTORY_MDF_PROFILE,
        branch="raw",
        sampling_rate_hz=500.0,
        window_type="hann",
        window_samples=256,
        overlap_samples=128,
        band_hz=(20.0, 210.0),
        algorithm_version="history_bin256",
        names=names,
        units=units,
    )


FEATURE_SPECS: dict[str, FeatureSpec] = {
    "B": _imu_spec("B", "a10_imu_b_19d", "1.0.0+imu-b", B_NAMES, B_UNITS),
    "S": _imu_spec("S", "a10_imu_s_13d", "1.0.0+imu-s", S_NAMES, S_UNITS),
    "P": _imu_spec("P", "a10_imu_p_24d", "1.0.0+imu-p", P_NAMES, P_UNITS),
    "BP": _imu_spec("BP", "a10_imu_bp_43d", "1.0.0+imu-bp", BP_NAMES, BP_UNITS),
    "SP": _imu_spec("SP", "a10_imu_sp_37d", "1.0.0+imu-sp", SP_NAMES, SP_UNITS),
    "L": _hist_given_spec("L", "a10_emg_flex_l_6d_history", "1.0.0+history-bin256", L_NAMES, L_UNITS),
    "R": _hist_given_spec("R", "a10_emg_flex_r_8d_history", "1.0.0+history-bin256", R_NAMES, R_UNITS),
    "LR": _hist_given_spec(
        "LR", "a10_emg_flex_lr_14d_history", "1.0.0+history-bin256", LR_NAMES, LR_UNITS
    ),
    # Reserved contract for batch 5.  No trained deployment model is shipped in
    # batch 4; classify_rep will only use this path when a future A07 provider
    # and a separately validated whole_session model are injected together.
    "EMG_FLEX_WS": FeatureSpec(
        profile="EMG_FLEX_WS",
        feature_id="a10_emg_flex_lr_14d_whole_session",
        feature_version="2.0.0+welch-v04",
        feature_scope="whole_session",
        mdf_profile=DEPLOYMENT_MDF_PROFILE,
        branch="raw",
        sampling_rate_hz=500.0,
        window_type="hann_periodic",
        window_samples=256,
        overlap_samples=128,
        band_hz=(20.0, 210.0),
        algorithm_version="welch_v04",
        names=LR_NAMES,
        units=LR_UNITS,
    ),
}


def get_feature_spec(profile: str) -> FeatureSpec:
    """Return the exact feature definition or raise ``KeyError``."""

    if profile not in FEATURE_SPECS:
        raise KeyError(f"unknown A10 feature profile: {profile!r}")
    return FEATURE_SPECS[profile]


def feature_names(profile: str) -> tuple[str, ...]:
    return get_feature_spec(profile).names


def feature_units(profile: str) -> tuple[str, ...]:
    return get_feature_spec(profile).units


def dimension(profile: str) -> int:
    return len(feature_names(profile))


__all__ = [
    "AXES",
    "AXIS_UNITS",
    "BIN_MS",
    "BP_NAMES",
    "BP_UNITS",
    "B_NAMES",
    "B_UNITS",
    "CLASSES",
    "CLASS_INDEX",
    "DEPLOYMENT_MDF_PROFILE",
    "EMG_SAMPLES_PER_BIN",
    "FEATURE_SPECS",
    "FLEX_BASELINE_SAMPLES",
    "FLEX_SAMPLE_STEP_MS",
    "HISTORY_MDF_PROFILE",
    "IMU_SAMPLE_STEP_MS",
    "L_NAMES",
    "L_UNITS",
    "LR_NAMES",
    "LR_UNITS",
    "MODULE_VERSION",
    "P_NAMES",
    "P_UNITS",
    "RELATIVE_DENOM_EPS",
    "R_NAMES",
    "R_UNITS",
    "SP_NAMES",
    "SP_UNITS",
    "S_NAMES",
    "S_UNITS",
    "FeatureSpec",
    "dimension",
    "feature_names",
    "feature_units",
    "get_feature_spec",
]
