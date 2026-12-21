"""Executable A01 minimal input/output example; run from E."""

# ruff: noqa: E402

from __future__ import annotations

import json
import sys
from pathlib import Path


E = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(E))

from smartmuscle.core import (
    coverage_right_ms,
    from_json,
    to_json,
    validate_record,
    validate_records,
)


def main() -> None:
    records = json.loads(
        (E / "tests/fixtures/contracts/valid/all_valid.json").read_text(encoding="utf-8")
    )
    by_id = {record["id"]: record for record in records}
    metric = by_id["metric-mdf-rep1"]
    result = validate_records(records, require_sources=True)
    roundtrip = from_json(to_json(metric), expected_type="metric")
    clock = by_id["clock-emg-1"]
    stream = by_id["stream-emg-1"]
    output = {
        "validation_valid": result.valid,
        "records_checked": result.checked_records,
        "roundtrip_equal": roundtrip == metric,
        "metric": {
            "id": metric["id"],
            "value": metric["value"],
            "unit": metric["unit"],
            "quality": metric["quality"],
            "status": metric["status"],
            "reason": metric["reason"],
            "source_ids": metric["source_ids"],
        },
        "coverage_example": {
            "sample_rate_hz": stream["sample_rate_hz"],
            "sample_count": 5,
            "coverage_right_ms": coverage_right_ms(stream, clock, sample_count=5),
            "last_sample_ms": 8.0,
            "available_at_ms_of_base_coverage": by_id["cov-emg-1"]["available_at_ms"],
        },
        "null_and_zero_are_distinct": validate_record(metric).valid
        and isinstance(metric["value"], type(None))
        and by_id["metric-zero-rep1"]["value"] == 0
        and by_id["metric-zero-rep1"]["status"] == "available",
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
