from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
E_ROOT = HERE.parents[2]
if str(E_ROOT) not in sys.path:
    sys.path.insert(0, str(E_ROOT))

DATA_ROOT = E_ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估"
RESEARCH_ROOT = E_ROOT.parent / "06_算法研究与复算"


@pytest.fixture(scope="session")
def e_root() -> Path:
    return E_ROOT


@pytest.fixture(scope="session")
def data_root() -> Path:
    if not (DATA_ROOT / "场次索引.csv").is_file():
        pytest.skip("real D dataset not available in this environment")
    return DATA_ROOT


@pytest.fixture(scope="session")
def research_root() -> Path:
    if not (RESEARCH_ROOT / "自动分段逐次预测.csv").is_file():
        pytest.skip("research data root not available")
    return RESEARCH_ROOT


@pytest.fixture(scope="session")
def manifest(data_root: Path):
    from datasets import build_manifest

    return build_manifest(data_root)


@pytest.fixture(scope="session")
def audit_report(data_root: Path, research_root: Path):
    from evaluation import run_saved_prediction_audit

    return run_saved_prediction_audit(data_root, research_root=research_root, collect_details=False)
