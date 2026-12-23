"""A18 SmartMuscle 独立验收与消融实验（第 2 批第 1 轮）。

公开入口（A01 尚未冻结 A18 的函数名，以下为本轮假设；scope 名来自 A01 §10）::

    from tests.integration.a18_acceptance import (
        run_acceptance, run_scope, match_events_independent,
    )

CLI::

    PYTHONDONTWRITEBYTECODE=1 python3 -B -m tests.integration.a18_acceptance \
        --scope contracts baseline --out reports/acceptance/A18_batch2_round1
"""

from .common import ACCEPTANCE_VERSION, CONTRACT_VERSION, RULE_VERSION, SCOPE_ORDER
from .matcher import IndependentMatchResult, AcceptanceMatchError, match_events_independent
from .runner import run_acceptance, run_scope, render_summary, write_outputs

__version__ = ACCEPTANCE_VERSION

__all__ = [
    "ACCEPTANCE_VERSION",
    "CONTRACT_VERSION",
    "RULE_VERSION",
    "SCOPE_ORDER",
    "AcceptanceMatchError",
    "IndependentMatchResult",
    "match_events_independent",
    "render_summary",
    "run_acceptance",
    "run_scope",
    "write_outputs",
]
