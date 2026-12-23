"""Pytest fixtures for A10 tests; shared helpers live in a10_helpers.py."""

from __future__ import annotations

import pytest

from a10_helpers import make_model, synthetic_signals


@pytest.fixture
def signals():
    return synthetic_signals()


@pytest.fixture
def rep():
    return {"start_ms": 5000.0, "end_ms": 5400.0}


@pytest.fixture
def models():
    return {
        profile: make_model(profile, chosen=chosen)
        for profile, chosen in (
            ("BP", "bench"),
            ("SP", "fly"),
            ("B", "curl"),
            ("EMG_FLEX_WS", "lateral_raise"),
        )
    }
