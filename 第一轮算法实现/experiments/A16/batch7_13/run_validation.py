#!/usr/bin/env python3
"""Run the batch7_13 A16 read-only/independent probes and directed tests.

Writes only under experiments/A16/batch7_13. TMPDIR is set to D/tmp for children.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
D = Path(__file__).resolve().parent
PY = "/opt/anaconda3/bin/python3"
OUT = D / "commands"
OUT.mkdir(exist_ok=True)


def now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def run(cid: str, argv: list[str], *, expected_exit: int = 0) -> dict:
    stdout_path = OUT / f"{cid}.stdout"
    stderr_path = OUT / f"{cid}.stderr"
    env = os.environ.copy()
    env["TMPDIR"] = str((D / "tmp").resolve())
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    started = now()
    proc = subprocess.run(argv, cwd=str(E), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    ended = now()
    stdout_path.write_text(proc.stdout, encoding="utf-8")
    stderr_path.write_text(proc.stderr, encoding="utf-8")
    short = shlex.join(argv).replace(str(E) + "/", "")
    result = {
        "id": cid,
        "argv": argv,
        "command": f"cd {E} && TMPDIR={env['TMPDIR']} PYTHONDONTWRITEBYTECODE=1 {short}",
        "cwd": str(E),
        "started_at": started,
        "ended_at": ended,
        "exit_code": proc.returncode,
        "expected_exit": expected_exit,
        "ok": proc.returncode == expected_exit,
        "stdout_path": str(stdout_path.relative_to(E)),
        "stderr_path": str(stderr_path.relative_to(E)),
        "stdout_bytes": len(proc.stdout.encode("utf-8")),
        "stderr_bytes": len(proc.stderr.encode("utf-8")),
    }
    (OUT / f"{cid}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    py = [PY, "-B"]
    pt = [PY, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q"]
    rows = [
        run("01_anchor_7c_recompute", py + ["experiments/A16/batch7_13/recompute_anchor_and_7c.py"]),
        run("02_baseline_21_recheck", py + ["experiments/A16/batch7_13/check_baseline_refs.py"]),
        run("03_threshold_probe", py + ["experiments/A16/batch7_13/threshold_probe.py"]),
        run("04_version_matrix", py + ["experiments/A16/batch7_13/build_version_matrix.py"]),
        run("05_pytest_config", pt + ["tests/unit/A16/test_a16_config_conditions.py"]),
        run("06_pytest_feedback_reference", pt + [
            "tests/unit/A16/test_a16_feedback.py",
            "tests/unit/A16/test_a16_reference.py",
            "tests/unit/A16/test_a16_reference_ledger.py",
            "tests/unit/A16/test_a16_ledger_flow.py",
        ]),
        run("07_pytest_b7_repairs", pt + [
            "tests/unit/A16/test_a16_batch7_06_review_repair.py",
            "tests/unit/A16/test_a16_batch7_04_review_repair.py",
            "tests/unit/A16/test_a16_batch7_03_review_repair.py",
            "tests/unit/A16/test_a16_batch7_02_review_repair.py",
            "tests/unit/A16/test_a16_batch7_review_hardening.py",
            "tests/unit/A16/test_a16_round2_integration.py",
        ]),
        run("08_pytest_a16_full", pt + ["tests/unit/A16/", "--junitxml=experiments/A16/batch7_13/pytest_junit.xml"]),
        run("09_pytest_upstream_related", pt + [
            "tests/unit/A14/", "tests/unit/A13/", "tests/unit/A15/"
        ]),
        run("10_source_snapshot_after_check", [
            "shasum", "-a", "256", "-c",
            "experiments/A16/batch7_13/source_snapshot.sha256",
        ]),
    ]
    doc = {
        "schema_version": "a16.batch7_13.commands.v1",
        "role": "A16",
        "batch": "batch7_13",
        "cwd": str(E),
        "tmpdir": str((D / "tmp").resolve()),
        "python": PY,
        "commands": rows,
        "all_expected_exit_codes": all(r["ok"] for r in rows),
        "created_at": now(),
    }
    (D / "commands.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for r in rows:
        print(r["id"], r["exit_code"], r["ok"])
    print("all_expected_exit_codes", doc["all_expected_exit_codes"])
    return 0 if doc["all_expected_exit_codes"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
