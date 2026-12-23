"""SmartMuscle A07 — phase EMG spectrum (algorithm 01) and envelope (06).

Public entries
--------------
``process_emg(chunk, state)``
    Causal-500 Hz chunk processor: raw UV, causal notch+bandpass filtered UV
    (exact App SOS / Filter.next port), 25-point RMS envelope on physical
    session-ms timestamps.  Stateful (``EmgProcessState`` is caller-owned).
``phase_features(signal, phase, quality)``
    Pure phase analysis on the native grid: amplitude RMS/MAV, envelope shape
    (active duration, Top-10 % concentration, CoG, decay50), ``welch_v04``
    PSD / MDF / 20-60-120-210 Hz band ratios, optional independent db4 branch.
``trend_by_phase(reps)``
    Same-group/same-phase Theil–Sen slopes for MDF and low-band ratio.
``whole_session_features(rep, signals)``
    A10-compatible 14-d whole-repetition RMS/MDF+quarter-profile provider
    (frozen ``EMG_FLEX_WS`` FeatureSpec; scope ``whole_session``,
    ``mdf_profile=welch_v04``, branch raw).

The three MDF profiles (``history_bin256``, ``app_legacy``, ``welch_v04``) are
exposed separately in ``smartmuscle.emg_features.spectrum`` and are never
interchanged.  Detail contract, units, reset rules and limitations are in
``docs/modules/A07.md`` and ``reports/handoff/A07_交接报告.md``.
"""

from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    DEFAULT_CONFIG,
    FEATURE_VERSION,
    MDF_PROFILES,
    MODULE_VERSION,
    PROFILE_APP_LEGACY,
    PROFILE_HISTORY,
    PROFILE_WELCH,
    EmgFeatureConfig,
    config_from_mapping,
    load_config,
)
from .envelope import envelope_metrics, extract_envelope, select_phase_envelope, top10_count
from .errors import EmgFeatureError
from .features import phase_features
from .filtering import (
    BAND_SOS_500,
    NOTCH50_SOS_500,
    NOTCH60_SOS_500,
    CausalSOSChain,
    EmgChunk,
    EmgProcessState,
    ProcessEmgResult,
    chain_for_notch,
    filter_provenance,
    filter_response_diagnostics,
    process_emg,
)
from .profiles import profile_catalog, get_profile
from .records import (
    phase_evidence_record,
    phase_feature_spec,
    phase_metric_records,
    whole_session_feature_spec,
)
from .signal import EmgSignal, as_signal
from .spectrum import (
    app_legacy,
    app_legacy_band_upper_hz,
    app_legacy_window_length,
    hann_periodic,
    hann_symmetric,
    history_bin256,
    welch_v04,
    welch_v04_from_windows,
    welch_window_count,
)
from .trend import theil_sen, trend_by_phase
from .types import (
    PHASE_METRIC_UNITS,
    WAVELET_METRIC_KEYS,
    EnvelopeSeries,
    Metric,
    PhaseFeatureResult,
    PhaseTrend,
    QualityGate,
    SenSlope,
    SpectrumResult,
)
from .wavelet import combine_wavelet_runs, wavelet_band_energies
from .whole_session import (
    WHOLE_SESSION_FEATURE_ID,
    WHOLE_SESSION_FEATURE_SPEC,
    WHOLE_SESSION_FEATURE_VERSION,
    WHOLE_SESSION_PROFILE,
    WS_NAMES,
    WS_UNITS,
    a07_whole_session_provider,
    whole_session_emg,
    whole_session_features,
)

__version__ = MODULE_VERSION
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "ALGORITHM_VERSION",
    "BAND_SOS_500",
    "CausalSOSChain",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG",
    "EmgChunk",
    "EmgFeatureConfig",
    "EmgFeatureError",
    "EmgProcessState",
    "EmgSignal",
    "EnvelopeSeries",
    "FEATURE_VERSION",
    "MDF_PROFILES",
    "MODULE_VERSION",
    "Metric",
    "NOTCH50_SOS_500",
    "NOTCH60_SOS_500",
    "PHASE_METRIC_UNITS",
    "PROFILE_APP_LEGACY",
    "PROFILE_HISTORY",
    "PROFILE_WELCH",
    "PhaseFeatureResult",
    "PhaseTrend",
    "ProcessEmgResult",
    "QualityGate",
    "SenSlope",
    "SpectrumResult",
    "WAVELET_METRIC_KEYS",
    "WHOLE_SESSION_FEATURE_ID",
    "WHOLE_SESSION_FEATURE_SPEC",
    "WHOLE_SESSION_FEATURE_VERSION",
    "WHOLE_SESSION_PROFILE",
    "WS_NAMES",
    "WS_UNITS",
    "a07_whole_session_provider",
    "app_legacy",
    "app_legacy_band_upper_hz",
    "app_legacy_window_length",
    "as_signal",
    "chain_for_notch",
    "combine_wavelet_runs",
    "config_from_mapping",
    "envelope_metrics",
    "extract_envelope",
    "filter_provenance",
    "filter_response_diagnostics",
    "get_profile",
    "hann_periodic",
    "hann_symmetric",
    "history_bin256",
    "load_config",
    "phase_evidence_record",
    "phase_feature_spec",
    "phase_features",
    "phase_metric_records",
    "process_emg",
    "profile_catalog",
    "select_phase_envelope",
    "theil_sen",
    "top10_count",
    "trend_by_phase",
    "wavelet_band_energies",
    "welch_v04",
    "welch_v04_from_windows",
    "welch_window_count",
    "whole_session_emg",
    "whole_session_feature_spec",
    "whole_session_features",
]
