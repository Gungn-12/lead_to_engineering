"""Write the A01 invalid-fixture rejection evidence with the first deviation."""

# ruff: noqa: E402

from __future__ import annotations

import json
import sys
from pathlib import Path


E = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(E))

from smartmuscle.core import validate_record, validate_records


ROOT = E / "tests" / "fixtures" / "contracts"
OUT = E / "experiments" / "A01" / "failure_traces.json"


def main() -> None:
    base = json.loads((ROOT / "valid" / "00_base_bundle.json").read_text(encoding="utf-8"))
    index = json.loads((ROOT / "invalid" / "index.json").read_text(encoding="utf-8"))
    traces = []
    for case in index["cases"]:
        path = ROOT / "invalid" / case["file"]
        records = json.loads(path.read_text(encoding="utf-8"))
        if case["mode"] == "single":
            result = validate_record(records)
            input_records = records
        else:
            fragment = records if isinstance(records, list) else [records]
            result = validate_records(base + fragment)
            input_records = fragment
        errors = [error.to_dict() for error in result.errors]
        if not result.valid and errors:
            traces.append(
                {
                    "file": f"tests/fixtures/contracts/invalid/{case['file']}",
                    "mode": case["mode"],
                    "description": case["description"],
                    "expected_code": case["expected_code"],
                    "actual_valid": result.valid,
                    "first_deviation": errors[0],
                    "all_codes": sorted({error["code"] for error in errors}),
                    "invalid_input_records": input_records,
                }
            )
        else:
            traces.append(
                {
                    "file": case["file"],
                    "expected_code": case["expected_code"],
                    "actual_valid": result.valid,
                    "unexpected_pass": True,
                }
            )
    OUT.write_text(json.dumps(traces, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT} with {len(traces)} cases; all rejected={all(not item.get('actual_valid', True) for item in traces)}")


if __name__ == "__main__":
    main()
