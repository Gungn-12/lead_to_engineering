"""Read-only view of the frozen ``contracts/v1/mdf_profiles.json`` catalogue.

The catalogue is owned by A01 and is never rewritten here.  A07 helpers only
read it to carry the exact identifiers, scopes and restrictions with results.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from .errors import EmgFeatureError

_PROFILE_PATH = Path(__file__).resolve().parents[2] / "contracts" / "v1" / "mdf_profiles.json"
_EXPECTED_SHA256 = "9299ade24c20f0b9581e20611191fe190412fd565b679a02de8c1c27342f7d71"


def profile_contract_path() -> Path:
    return _PROFILE_PATH


def profile_contract_sha256() -> str | None:
    try:
        return hashlib.sha256(_PROFILE_PATH.read_bytes()).hexdigest()
    except OSError:
        return None


def load_profile_contract() -> dict[str, Any]:
    with open(_PROFILE_PATH, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data


def profile_catalog() -> dict[str, Mapping[str, Any]]:
    return copy.deepcopy(load_profile_contract()["profiles"])


def get_profile(profile_id: str) -> Mapping[str, Any]:
    profiles = load_profile_contract()["profiles"]
    if profile_id not in profiles:
        raise EmgFeatureError("unknown_mdf_profile", f"unknown MDF profile {profile_id!r}")
    return copy.deepcopy(profiles[profile_id])


def assert_catalog_fingerprint() -> dict[str, Any]:
    """Report whether the on-disk contract still matches the read-only hash."""

    actual = profile_contract_sha256()
    return {"expected_sha256": _EXPECTED_SHA256, "actual_sha256": actual, "matches": actual == _EXPECTED_SHA256}


__all__ = [
    "assert_catalog_fingerprint",
    "get_profile",
    "load_profile_contract",
    "profile_catalog",
    "profile_contract_path",
    "profile_contract_sha256",
]
