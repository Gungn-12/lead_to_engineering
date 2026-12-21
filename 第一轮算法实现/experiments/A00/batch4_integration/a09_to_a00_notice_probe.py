#!/usr/bin/env python3
"""Record the A09 to_a00_notice / to_dict interface gap found in integration."""

from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.pipeline.revisions import RevisionLedger
from smartmuscle.repetitions import RepetitionLedger
from tests.unit.A09.a09_helpers import main_candidate

OUT = Path(__file__).resolve().parent / "a09_to_a00_notice_probe.json"


def main() -> int:
    ledger = RepetitionLedger(session_id="s", set_id="t", branch="deployment")
    initial = ledger.ingest_candidates(main=[main_candidate("m", 0.0, 1000.0)])
    initial_notice = initial.new_notices[0]
    revised = ledger.ingest_candidates(
        main=[main_candidate("m", 0.0, 1000.0, revision=2, end_ms=1100.0)]
    )
    notice = revised.new_notices[0]
    to_a00 = notice.to_a00_notice()
    full = notice.to_dict()

    naive = RevisionLedger()
    naive.apply(initial_notice.to_a00_notice())
    error: dict[str, str] | None = None
    try:
        naive.apply(to_a00)
    except Exception as exc:  # record the current A09-facing adapter gap verbatim
        error = {"type": type(exc).__name__, "message": str(exc)}

    full_ledger = RevisionLedger()
    full_ledger.apply(initial_notice.to_dict())
    full_result = full_ledger.apply(full)

    payload = {
        "schema_version": "a00.a09_interface_probe.v1",
        "notice_kind": "same_id_content_revision",
        "set_revision": notice.set_revision,
        "affected_ids": list(notice.affected_ids),
        "replaces": list(notice.replaces),
        "creates": list(notice.creates),
        "to_a00_notice_keys": sorted(to_a00),
        "to_dict_keys": sorted(full),
        "to_a00_notice_carries_affected_ids": "affected_ids" in to_a00,
        "to_a00_notice_apply_error": error,
        "to_dict_apply_status": full_result.status,
        "to_dict_apply_affected": list(full_result.affected_rep_ids),
        "resolution": "A00 consumes RecomputeNotice.to_dict(); A09 should document or add affected_ids to to_a00_notice.",
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

