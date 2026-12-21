"""SmartMuscle 第一轮 A02 数据接入与时钟同步（contract 1.0.0）。

公开入口（与 A01 ``INTERFACES.md`` §10 冻结名称一致）::

    load_session(source, *, mode="csv", ...)   -> LoadedSession     # 原生流/时钟/缺口/诊断
    decode_block(line)                        -> DecodedBlock      # 单条 SMB1 文本行
    push_block(state, block)                  -> PushResult        # 有状态接入
    fit_clock(pairs, ...)                     -> ClockFit          # 连续段仿射拟合
    map_time(clock, t_us)                     -> float (session ms)

最小调用::

    from smartmuscle.acquisition import decode_block, fit_clock, map_time
    block = decode_block("SMB1:...")             # 一条 80ms 全通道块 → 40/8/4 样本
    fit = fit_clock([(1_000_000, 1_030.1), (2_000_000, 2_030.2)])   # us → ms
    assert map_time(fit, 1_500_000) == 1_530.15

详细接口、单位、状态所有者、重置与错误行为见 ``docs/modules/A02.md``。
"""

from .clock import ClockFit, ClockPair, fit_clock, map_time
from .errors import (
    AcquisitionError,
    ClockFitError,
    IngestContractError,
    IngestStateError,
    SMB1DecodeError,
    SessionFormatError,
)
from .loader import (
    CSV_AXIS_NAMES,
    CSV_HEADERS,
    CSV_NOMINAL_FS_HZ,
    CSV_UNITS,
    InferenceView,
    LoadedSession,
    NativeStream,
    SessionSource,
    load_index,
    load_session,
    opaque_session_id,
)
from .protocol import (
    ACCEL_SCALE_M_S2_PER_LSB,
    ACCEL_UNIT,
    CHANNEL_FLAGS,
    CHANNEL_ORDER,
    CRC_BYTES,
    EMG_SCALE_UV_PER_LSB,
    EMG_UNIT,
    FLAG_EMG,
    FLAG_FLEX,
    FLAG_IMU,
    FLAG_MAG,
    FLEX_UNIT,
    GYRO_SCALE_RAD_S_PER_LSB,
    GYRO_UNIT,
    HEADER_BYTES,
    IMU_AXIS_NAMES_6,
    IMU_AXIS_NAMES_9,
    IMU_UNITS_6,
    IMU_UNITS_9,
    MAG_SCALE_UT_PER_LSB,
    MAG_UNIT,
    SMB1_PREFIX,
    BlockDiagnostic,
    ChannelBlock,
    DecodedBlock,
    ReplayDecodeResult,
    ReplayLineSplitter,
    crc16_ccitt,
    decode_block,
    decode_replay_file,
    decode_replay_fragments,
    decode_serial_log,
    load_replay_json,
    read_replay_fragments,
    sample_time_us,
    try_decode_block,
)
from .records import (
    clock_segment_record,
    coverage_boundary_record,
    gap_record,
    signal_stream_record,
)
from .state import (
    AcceptedChunk,
    BoxClosure,
    CoverageBoundary,
    GapEvent,
    IngestConfig,
    IngestState,
    PathWatermark,
    PushResult,
    ResetNotice,
    expire_pending,
    push_block,
)

__version__ = "A02-B2-R1"
__contract_version__ = "1.0.0"

__all__ = [
    "ACCEL_SCALE_M_S2_PER_LSB",
    "ACCEL_UNIT",
    "AcceptedChunk",
    "AcquisitionError",
    "BlockDiagnostic",
    "BoxClosure",
    "CHANNEL_FLAGS",
    "CHANNEL_ORDER",
    "CRC_BYTES",
    "CSV_AXIS_NAMES",
    "CSV_HEADERS",
    "CSV_NOMINAL_FS_HZ",
    "CSV_UNITS",
    "ChannelBlock",
    "ClockFit",
    "ClockFitError",
    "ClockPair",
    "CoverageBoundary",
    "DecodedBlock",
    "EMG_SCALE_UV_PER_LSB",
    "EMG_UNIT",
    "FLAG_EMG",
    "FLAG_FLEX",
    "FLAG_IMU",
    "FLAG_MAG",
    "FLEX_UNIT",
    "GapEvent",
    "GYRO_SCALE_RAD_S_PER_LSB",
    "GYRO_UNIT",
    "HEADER_BYTES",
    "IMU_AXIS_NAMES_6",
    "IMU_AXIS_NAMES_9",
    "IMU_UNITS_6",
    "IMU_UNITS_9",
    "InferenceView",
    "IngestConfig",
    "IngestContractError",
    "IngestState",
    "IngestStateError",
    "LoadedSession",
    "MAG_SCALE_UT_PER_LSB",
    "MAG_UNIT",
    "NativeStream",
    "PathWatermark",
    "PushResult",
    "ReplayDecodeResult",
    "ReplayLineSplitter",
    "ResetNotice",
    "SMB1DecodeError",
    "SMB1_PREFIX",
    "SessionFormatError",
    "SessionSource",
    "crc16_ccitt",
    "decode_block",
    "decode_replay_file",
    "decode_replay_fragments",
    "decode_serial_log",
    "expire_pending",
    "fit_clock",
    "load_index",
    "load_replay_json",
    "load_session",
    "map_time",
    "opaque_session_id",
    "push_block",
    "read_replay_fragments",
    "sample_time_us",
    "try_decode_block",
    "clock_segment_record",
    "coverage_boundary_record",
    "gap_record",
    "signal_stream_record",
]
