"""SmartMuscle 第一轮 · A06 IMU 姿态与重力轨迹（contract 1.0.0，第 5 批）.

公开入口（A06 任务书 §1；A01 INTERFACES §10 名称一致）::

    update_imu(sample, state, calibration) -> Orientation
    describe_orientation(rep, trajectory, *, calibration=None, config=None) -> OrientationFeatures
    review_class(features, initial, *, policy=None, config=None) -> PoseReview

辅助入口::

    OrientationState / OrientationState.reset
    GravityReferenceTracker                 # 加速度计重力参考（2-DOF，无航向）
    vqf_availability() / create_official_vqf_backend
    describe helpers in smartmuscle.orientation.quaternion
    review_class / override_gate / validate_review_policy

关键约定::

    q = (w, x, y, z) 主动旋转：v_world = R(q) v_sensor（VQF 参考实现约定）
    world: z 向上，重力加速度 g_world = (0, 0, -9.80665) m/s^2
    gyro rad/s, acc m/s^2, mag uT, t_ms 会话毫秒（半开区间 [start_ms, end_ms)）

可选 ``vqf`` 包未安装时，``update_imu`` 返回 ``status='unavailable'``、
``reason='vqf_backend_unavailable'`` 的 Orientation，并照常给出加速度计
重力参考；绝不用简单积分冒充 VQF。当前本机环境即此状态。
"""

from .a02_adapter import EXPECTED_A02_IMU_AXES, a02_imu_stream_to_samples
from .config import (
    ALGORITHM_VERSION,
    CONFIG_PATH_RELATIVE,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    DEFAULT_CONFIG,
    default_config,
    load_config,
    merge_config,
    resolve_config,
)
from .errors import (
    OrientationError,
    OrientationInputError,
    OrientationStateError,
    ReviewPolicyError,
)
from .gravity import GravityReferenceTracker
from .quaternion import (
    GRAVITY_M_S2_DEFAULT,
    WORLD_GRAVITY,
    WORLD_UP,
    angle_between_deg,
    canonical_quaternion_sign,
    enforce_sign_continuity,
    is_rotation_matrix,
    quaternion_conjugate,
    quaternion_dot,
    quaternion_from_axis_angle,
    quaternion_multiply,
    quaternion_normalize,
    quaternion_to_axis_angle,
    rotate_vector,
    rotate_vector_inverse,
)
from .review import (
    ALL_CLASSES,
    REVIEWABLE_CLASSES,
    REVIEW_SOURCE,
    load_review_policy,
    override_gate,
    review_class,
    validate_review_policy,
)
from .state import (
    CalibrationContext,
    ImuSample,
    OrientationState,
    calibration_context,
    parse_imu_sample,
    update_imu,
)
from .trajectory import describe_orientation
from .types import (
    FEATURE_VERSION,
    QUATERNION_CONVENTION,
    REVIEW_VERSION,
    WORLD_FRAME,
    GravityReference,
    Orientation,
    OrientationFeatures,
    OrientationTrajectory,
    PoseReview,
)
from .vqf_adapter import (
    BACKEND_NAME_OFFICIAL,
    BACKEND_NAME_TEST_DOUBLE,
    BackendSelection,
    OfficialVqfBackend,
    VQF_PAPER,
    create_official_vqf_backend,
    vqf_availability,
)

__version__ = ALGORITHM_VERSION
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "ALGORITHM_VERSION",
    "ALL_CLASSES",
    "BACKEND_NAME_OFFICIAL",
    "BACKEND_NAME_TEST_DOUBLE",
    "EXPECTED_A02_IMU_AXES",
    "BackendSelection",
    "CONFIG_PATH_RELATIVE",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "CalibrationContext",
    "DEFAULT_CONFIG",
    "FEATURE_VERSION",
    "GRAVITY_M_S2_DEFAULT",
    "GravityReference",
    "GravityReferenceTracker",
    "ImuSample",
    "OfficialVqfBackend",
    "Orientation",
    "OrientationError",
    "OrientationFeatures",
    "OrientationInputError",
    "OrientationState",
    "OrientationStateError",
    "OrientationTrajectory",
    "PoseReview",
    "QUATERNION_CONVENTION",
    "REVIEWABLE_CLASSES",
    "REVIEW_SOURCE",
    "REVIEW_VERSION",
    "ReviewPolicyError",
    "VQF_PAPER",
    "WORLD_FRAME",
    "WORLD_GRAVITY",
    "WORLD_UP",
    "a02_imu_stream_to_samples",
    "angle_between_deg",
    "calibration_context",
    "canonical_quaternion_sign",
    "create_official_vqf_backend",
    "default_config",
    "describe_orientation",
    "enforce_sign_continuity",
    "is_rotation_matrix",
    "load_config",
    "load_review_policy",
    "merge_config",
    "override_gate",
    "parse_imu_sample",
    "quaternion_conjugate",
    "quaternion_dot",
    "quaternion_from_axis_angle",
    "quaternion_multiply",
    "quaternion_normalize",
    "quaternion_to_axis_angle",
    "resolve_config",
    "review_class",
    "rotate_vector",
    "rotate_vector_inverse",
    "update_imu",
    "validate_review_policy",
    "vqf_availability",
]
