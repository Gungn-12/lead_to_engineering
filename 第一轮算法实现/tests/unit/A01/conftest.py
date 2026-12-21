"""Shared fixtures for A01 contract tests (run from E)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest


E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

FIXTURES = E / "tests" / "fixtures" / "contracts"
VALID_DIR = FIXTURES / "valid"
INVALID_DIR = FIXTURES / "invalid"


def _load(path: Path) -> Any:
    # Deliberately Python's permissive json.loads for invalid fixtures: the
    # NaN fixture must reach validate_record as a Python float so its finite
    # number gate is exercised.  from_json has its own stricter parser tests.
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def valid_bundle_paths() -> list[Path]:
    return sorted(p for p in VALID_DIR.glob("*.json") if p.name != "all_valid.json")


@pytest.fixture(scope="session")
def valid_records(valid_bundle_paths: list[Path]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in valid_bundle_paths:
        records.extend(_load(path))
    return records


@pytest.fixture(scope="session")
def valid_by_id(valid_records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {record["id"]: record for record in valid_records}


@pytest.fixture(scope="session")
def base_records() -> list[dict[str, Any]]:
    return _load(VALID_DIR / "00_base_bundle.json")


@pytest.fixture(scope="session")
def base_by_id(base_records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {record["id"]: record for record in base_records}


@pytest.fixture(scope="session")
def invalid_index() -> dict[str, Any]:
    return _load(INVALID_DIR / "index.json")


@pytest.fixture(scope="session")
def valid_envelopes() -> list[dict[str, Any]]:
    return _load(FIXTURES / "valid_envelopes.json")

