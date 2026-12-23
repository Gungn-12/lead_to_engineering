"""SmartMuscle 第一轮 A03 评估（contract 1.0.0）。

公共入口（A01 冻结名称）
------------------------
``match_events(ref, pred)`` -> MatchResult（配对明细 + 计数）
``score_predictions(records)`` -> 总体/分组指标（显式分母）
辅助：``score_classification``、``bootstrap_f1``、
``paired_bootstrap_f1_difference``、``run_saved_prediction_audit``。

口径
----
* 起点容差 500 ms（含等号）；候选三元组 (abs error, ref idx, pred idx)
  排序贪心；再核对终点 ≤500 ms，不按终点重新择优；
* tail = 起点命中终点超差；联合成功 = 双边界 + 类别正确；
* F1 = 2*TP/(Nref+Npred)，三层分别报告（start/double_boundary/joint）；
* 空分母显示 None + reason，不填 0；
* 拒判预测单独报告，不进候选池也不伪装为 FP；
* 固定模型 bootstrap 按人重抽，不声称重训。

完整参数、单位、状态、重置、错误、最小调用见 docs/modules/A03.md。
"""

from .matching import (
    DEFAULT_END_TOLERANCE_MS,
    DEFAULT_START_TOLERANCE_MS,
    EvaluationError,
    MatchResult,
    match_events,
)
from .scoring import (
    SCORE_SCHEMA_VERSION,
    percentile_linear,
    score_classification,
    score_predictions,
)
from .bootstrap import (
    BootstrapError,
    FIXED_MODEL_SCOPE,
    RETRAIN_SCOPE,
    bootstrap_f1,
    counts_from_score_groups,
    paired_bootstrap_f1_difference,
)
from .historical import (
    run_saved_prediction_audit,
    write_bootstrap_history_ci,
    write_details_csv,
)

__version__ = "A03-B2-R1"
__contract_version__ = "1.0.0"

__all__ = [
    "BootstrapError",
    "DEFAULT_END_TOLERANCE_MS",
    "DEFAULT_START_TOLERANCE_MS",
    "EvaluationError",
    "FIXED_MODEL_SCOPE",
    "MatchResult",
    "RETRAIN_SCOPE",
    "SCORE_SCHEMA_VERSION",
    "bootstrap_f1",
    "counts_from_score_groups",
    "match_events",
    "paired_bootstrap_f1_difference",
    "percentile_linear",
    "run_saved_prediction_audit",
    "score_classification",
    "score_predictions",
    "write_bootstrap_history_ci",
    "write_details_csv",
]
