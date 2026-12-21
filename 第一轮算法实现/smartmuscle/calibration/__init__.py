"""SmartMuscle 第一轮 A04 佩戴校准与柔性形变（contract 1.0.0）。

公开入口（A01 ``INTERFACES.md`` §10 已冻结的名字）::

    calibrate(rest, trials, binding)      -> Calibration
    analyze_flex(samples, calibration, interval) -> FlexEvidence
    update_calibration(state, chunk)      -> CalibrationUpdate

辅助入口::

    summarize_rest(rest)                  -> RestReference
    CalibrationState.from_calibration(cal); state.attach_calibration(cal)
    FlexTracker(calibration).push(samples)

最小调用（从 E 执行）::

    from smartmuscle.calibration import calibrate, analyze_flex, CalibrationState

    cal = calibrate(rest, trials, binding)
    assert cal.flex_valid and cal.flex_polarity in (1, -1)
    ev = analyze_flex(samples, cal, (0.0, 300.0))
    assert ev.decision in {"bottom_release", "top_hold", "pending_release"}

接口样例、参数/单位/状态所有者/重置/错误与阈值说明见
``docs/modules/A04.md``；交接证据见 ``reports/handoff/A04_交接报告.md``。
"""

from .adapters import (
    emg_window_from_stream,
    flex_window_from_stream,
    gyro_window_from_stream,
    rest_from_streams,
    trial_from_streams,
)
from .calibrate import calibrate
from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    DEFAULT_CONFIG,
    default_config,
    load_config,
    merge_config,
    resolve_config,
)
from .errors import (
    CalibrationError,
    CalibrationInputError,
    CalibrationStateError,
    FlexInputError,
)
from .flex import FEATURE_KEYS, FlexTracker, analyze_flex
from .rest import summarize_rest
from .state import CalibrationState, CalibrationUpdate, update_calibration
from .types import Calibration, FlexEvidence, RestReference

__version__ = ALGORITHM_VERSION
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "ALGORITHM_VERSION",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG",
    "Calibration",
    "CalibrationError",
    "CalibrationInputError",
    "CalibrationState",
    "CalibrationStateError",
    "CalibrationUpdate",
    "FEATURE_KEYS",
    "FlexEvidence",
    "FlexInputError",
    "FlexTracker",
    "RestReference",
    "analyze_flex",
    "calibrate",
    "default_config",
    "emg_window_from_stream",
    "flex_window_from_stream",
    "gyro_window_from_stream",
    "load_config",
    "merge_config",
    "resolve_config",
    "rest_from_streams",
    "summarize_rest",
    "trial_from_streams",
    "update_calibration",
]
