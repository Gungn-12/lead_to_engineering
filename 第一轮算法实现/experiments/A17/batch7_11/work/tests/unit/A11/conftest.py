"""Pytest fixtures for A11; synthetic facts live in a11_helpers.py."""

from __future__ import annotations

import pytest

from a11_helpers import (
    asymmetric_signals,
    base_rep,
    elbow_trajectory,
    hold_next_rep,
    hold_signals,
)


@pytest.fixture
def rep():
    return base_rep()


@pytest.fixture
def signals():
    return asymmetric_signals()


@pytest.fixture
def hold_fixture():
    return base_rep(end_ms=4200), hold_signals(), hold_next_rep()


@pytest.fixture
def curl_vision():
    return elbow_trajectory()
