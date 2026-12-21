"""A18 单元测试公共设置：只用本地 A18 的验收 oracle，不修改上游。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def expected_dir(root: Path) -> Path:
    return root / "tests/fixtures/acceptance/expected"
