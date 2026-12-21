#!/usr/bin/env python3
"""Re-run A08's 480-bin prefix leakage check into an A00-owned output dir.

The upstream script is loaded read-only; only its module-global OUT directory
is redirected before calling its own main(), so no A08 file is overwritten.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

OUT = Path(__file__).resolve().parent / "a08_leakage_rerun"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    upstream = E / "experiments" / "A08" / "leakage_checks.py"
    spec = importlib.util.spec_from_file_location("a08_leakage_rerun_loaded", upstream)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {upstream}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.OUT = OUT
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        exit_code = int(module.main())
    print(captured.getvalue(), end="")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

