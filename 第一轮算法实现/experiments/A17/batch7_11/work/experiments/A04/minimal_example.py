#!/usr/bin/env python3
"""A04 最小调用示例（从 E 执行，只读样例、不写文件、不联网）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.calibration import analyze_flex, calibrate  # noqa: E402

SAMPLES = Path(__file__).resolve().parent / "samples"


def main() -> int:
    s02 = json.loads((SAMPLES / "02_three_trials.json").read_text(encoding="utf-8"))
    inp = s02["input"]
    cal = calibrate(inp["rest"], inp["trials"], inp["binding"], **inp.get("call_options", {}))
    print("calibration:", cal.calibration_id, cal.status, "flex_valid=", cal.flex_valid,
          "flex_polarity=", cal.flex_polarity, "record_valid=", cal.validate().valid)

    s07 = json.loads((SAMPLES / "07_flex_bottom_release.json").read_text(encoding="utf-8"))
    ev = analyze_flex(s07["input"]["samples"], cal, s07["input"]["interval"])
    print("bottom_release:", ev.decision, "split_allowed=", ev.split_allowed, "handoff=", ev.handoff,
          "relative_drop=", ev.features["relative_drop"])
    assert ev.decision == "bottom_release" and ev.split_allowed is True

    s08 = json.loads((SAMPLES / "08_flex_top_hold.json").read_text(encoding="utf-8"))
    ev_top = analyze_flex(s08["input"]["samples"], cal, s08["input"]["interval"])
    print("top_hold:", ev_top.decision, "split_allowed=", ev_top.split_allowed, "handoff=", ev_top.handoff)
    assert ev_top.decision == "top_hold" and ev_top.split_allowed is False

    s09 = json.loads((SAMPLES / "09_flex_pending_release.json").read_text(encoding="utf-8"))
    ev_pending = analyze_flex(s09["input"]["samples"], cal, s09["input"]["interval"])
    print("pending_release:", ev_pending.decision, "split_allowed=", ev_pending.split_allowed,
          "reason=", ev_pending.reason)
    assert ev_pending.decision == "pending_release" and ev_pending.split_allowed is False
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
