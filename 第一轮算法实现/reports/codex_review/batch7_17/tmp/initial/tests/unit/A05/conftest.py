from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest

E = Path(__file__).resolve().parents[3]
TMP_ROOT = E / "experiments" / "A05" / "test_tmp"


@pytest.fixture
def a05_tmp():
    """A disposable directory kept strictly inside A05's experiment area."""

    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    path = TMP_ROOT / ("case-" + uuid.uuid4().hex)
    path.mkdir(parents=False, exist_ok=False)
    resolved = path.resolve()
    allowed = TMP_ROOT.resolve()
    assert resolved.parent == allowed
    try:
        yield path
    finally:
        if resolved.is_dir() and resolved.parent == allowed:
            shutil.rmtree(resolved)
