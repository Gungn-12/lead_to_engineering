#!/usr/bin/env python3
"""A00-B1-R2 read-only contract audit for A01 contract 1.0.0.

Run from any directory.  This script only reads contract fixtures and prints a
machine-readable summary; stdout is saved next to this script as evidence.
"""

from __future__ import annotations

import json
import re
import sys
from importlib.metadata import version
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import smartmuscle  # noqa: E402
from smartmuscle.core import (  # noqa: E402
    CONTRACT_VERSION,
    RECORD_TYPES,
    RUNTIME_ENVELOPE_VERSION,
    TIME_SCALES,
    build_contract_schema,
    build_runtime_envelope_schema,
    load_contract_schema,
    load_runtime_envelope_schema,
    validate_records,
    validate_runtime_envelope,
)
from smartmuscle.pipeline import TimeScale  # noqa: E402


def main() -> int:
    fixtures = PROJECT_ROOT / "tests" / "fixtures" / "contracts"
    valid_records = json.loads(
        (fixtures / "valid" / "all_valid.json").read_text(encoding="utf-8")
    )
    valid_envelopes = json.loads(
        (fixtures / "valid_envelopes.json").read_text(encoding="utf-8")
    )
    record_result = validate_records(
        valid_records, require_references=True, require_sources=True
    )
    envelope_results = [
        validate_runtime_envelope(item, expected_time_scale=item["time_scale"])
        for item in valid_envelopes
    ]
    interfaces_text = (
        PROJECT_ROOT / "contracts" / "v1" / "INTERFACES.md"
    ).read_text(encoding="utf-8")
    role_rows = sorted(
        {
            match.group(1)
            for line in interfaces_text.splitlines()
            if (match := re.match(r"^\|\s*(A\d{2})\s", line))
        }
    )
    # A01's §10 role table intentionally lists the callers/other roles, not
    # A01 itself; A01's own public API is the subject of that document.
    expected_roles = [
        f"A{index:02d}" for index in range(20) if index != 1
    ]
    output = {
        "audit": "A00-B1-R2 contract 1.0.0",
        "python": sys.version.split()[0],
        "smartmuscle_version": smartmuscle.__version__,
        "jsonschema_version": version("jsonschema"),
        "pytest_version": version("pytest"),
        "contract_version": CONTRACT_VERSION,
        "runtime_envelope_version": RUNTIME_ENVELOPE_VERSION,
        "record_type_count": len(RECORD_TYPES),
        "valid_record_fixture_count": len(valid_records),
        "valid_records_validation": record_result.to_dict(),
        "valid_envelope_fixture_count": len(valid_envelopes),
        "valid_envelopes_validation": [item.to_dict() for item in envelope_results],
        "contract_schema_matches_builder": (
            load_contract_schema() == build_contract_schema()
        ),
        "runtime_envelope_schema_matches_builder": (
            load_runtime_envelope_schema() == build_runtime_envelope_schema()
        ),
        "a00_time_scale_values": [item.value for item in TimeScale],
        "contract_time_scales": list(TIME_SCALES),
        "time_scales_match": [item.value for item in TimeScale] == list(TIME_SCALES),
        "a01_role_entry_ids": role_rows,
        "a01_role_entry_count": len(role_rows),
        "a01_role_entries_cover_non_a01_roles": role_rows == expected_roles,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if (
        record_result.valid
        and all(item.valid for item in envelope_results)
        and output["contract_schema_matches_builder"]
        and output["runtime_envelope_schema_matches_builder"]
        and output["time_scales_match"]
        and output["a01_role_entries_cover_non_a01_roles"]
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
