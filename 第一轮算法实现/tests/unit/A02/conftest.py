"""A02 测试的共享夹具（只读真实数据；合成样本在本目录构造）。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
E = HERE.parents[3]
DATA_ROOT = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"

# 让 _smb1_fixture 可被直接 import。
sys.path.insert(0, str(HERE.parent))


def pytest_configure(config):
    config.addinivalue_line("markers", "audit: full 100-session data audit (slow; opt-in via A02_FULL_AUDIT=1)")


@pytest.fixture(scope="session")
def data_root() -> Path:
    if not (DATA_ROOT / "场次索引.csv").exists():
        pytest.skip(f"dataset root not available: {DATA_ROOT}")
    return DATA_ROOT


@pytest.fixture(scope="session")
def index_sources(data_root):
    from smartmuscle.acquisition import load_index

    return load_index(data_root / "场次索引.csv")


@pytest.fixture(scope="session")
def sim01_source(index_sources):
    for s in index_sources:
        if s.subject == "SIM01" and s.exercise == "curl":
            return s
    pytest.skip("SIM01/curl row not found in 场次索引.csv")


@pytest.fixture(scope="session")
def sim01_csv(data_root, sim01_source):
    from smartmuscle.acquisition import load_session

    return load_session(sim01_source, mode="csv")
