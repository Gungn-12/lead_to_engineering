"""SmartMuscle A08 多路径活动检测与因果状态机（contract 1.0.0）。

公开入口（A01 §10 冻结名称；A08-B3-R1 提案签名）::

    fit_detector(fold, mode, profile, **kwargs) -> DetectorModel
    predict_offline(streams, detector, **kwargs) -> OfflinePrediction
    push_samples(chunk, state) -> PushOutcome
    flush(state) -> PushOutcome

其他只读/训练前工具：``build_base_features`` / ``build_window_features`` /
``global_sample_indices`` / ``route_paths`` / ``DetectorState`` / ``fit_detector``。

证据等级：因果回放为在保存 CSV 上按覆盖右界（非真实到达日志）的流式回放；
历史基线为复算.py 对齐的离线重训，含未来 400 ms 特征，**禁止**用于 T1。
"""

from .config import (
    BASELINE_OFFSETS,
    BIN_MS,
    CAUSAL_OFFSETS,
    CAUSAL_STREAMING,
    CONTRACT_VERSION,
    FEATURE_VERSION_BASELINE,
    FEATURE_VERSION_CAUSAL,
    MODE_COMPONENTS,
    MODES,
    MODEL_SEED,
    MODEL_VERSION,
    MODULE_VERSION,
    OFFLINE_BASELINE,
    PERIOD_MS,
    FS_HZ,
    REST_BINS,
    SAMPLES_PER_BIN,
    SAMPLES_PER_SESSION,
    N_BINS,
    N_SESSIONS,
    PROFILES,
    REQUIRED_MODES,
    SAMPLING_SEED,
    DetectorConfigError,
    FoldSpec,
    load_config,
)
from .features import (
    BASE_FEATURES,
    FeatureColumn,
    RestReference,
    base_features_from_bins,
    build_base_features,
    build_window_features,
    causal_row_from_history,
    feature_columns,
    feature_spec,
    feature_version,
    validate_feature_columns,
)
from .sampling import (
    fold_sample_rows,
    global_sample_indices,
    table_digest,
    table_summary,
)
from .segmentation import (
    historical_postprocess,
    hysteresis_segments,
    mask_to_intervals,
    true_runs,
)
from .model import (
    DetectorModel,
    DetectorModelError,
    fit_detector,
    load_detector_model,
    model_rel_dir,
    save_detector_model,
    select_causal_thresholds,
)
from .state import (
    BoxOutput,
    Candidate,
    DetectorState,
    DetectorStateError,
    PushOutcome,
    flush,
    push_samples,
)
from .routing import RoutingDecision, route_paths
from .predict import (
    OfflineInputError,
    OfflinePrediction,
    causal_candidates_from_probabilities,
    predict_offline,
)
from .dataset import (
    DetectorDataset,
    arrays_from_native_view,
    arrays_from_stream_mapping,
    build_dataset_from_source,
    dataset_digest,
    labels_from_reference_events,
    load_dataset_cache,
    load_or_build_dataset,
    save_dataset_cache,
)
from .records import (
    RecordAdapterError,
    candidate_to_contract,
    candidates_to_contract,
    watermark_record,
)

__version__ = MODULE_VERSION
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "BASE_FEATURES", "BASELINE_OFFSETS", "BoxOutput", "CAUSAL_STREAMING",
    "BIN_MS", "CAUSAL_OFFSETS", "FS_HZ", "N_BINS", "N_SESSIONS", "PERIOD_MS",
    "REST_BINS", "SAMPLES_PER_BIN", "SAMPLES_PER_SESSION",
    "CONTRACT_VERSION", "Candidate", "DetectorConfigError", "DetectorDataset",
    "DetectorModel", "DetectorModelError", "DetectorState", "DetectorStateError",
    "FEATURE_VERSION_BASELINE", "FEATURE_VERSION_CAUSAL", "FeatureColumn",
    "FoldSpec", "MODE_COMPONENTS", "MODES", "MODEL_SEED", "MODEL_VERSION",
    "MODULE_VERSION", "OFFLINE_BASELINE",
    "OfflineInputError", "OfflinePrediction", "PROFILES", "PushOutcome",
    "RecordAdapterError", "candidate_to_contract", "candidates_to_contract",
    "REQUIRED_MODES", "RestReference", "RoutingDecision", "SAMPLING_SEED",
    "arrays_from_native_view", "arrays_from_stream_mapping", "base_features_from_bins",
    "build_base_features", "build_dataset_from_source", "build_window_features",
    "causal_candidates_from_probabilities", "causal_row_from_history",
    "dataset_digest", "feature_columns", "feature_spec",
    "feature_version", "fit_detector", "flush", "fold_sample_rows",
    "global_sample_indices", "historical_postprocess", "hysteresis_segments",
    "labels_from_reference_events", "load_config", "load_dataset_cache", "load_detector_model",
    "load_or_build_dataset", "mask_to_intervals", "model_rel_dir", "predict_offline",
    "push_samples", "route_paths", "save_dataset_cache", "save_detector_model", "select_causal_thresholds",
    "table_digest", "table_summary", "true_runs", "validate_feature_columns",
    "watermark_record",
]
