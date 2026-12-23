"""Run the batch7_13 A09 verification commands and record raw stdout/stderr/times.

Only writes inside experiments/A09/batch7_13. Does not run the full suite.
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

D = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[3]
TMP = D / "tmp"
TMP.mkdir(parents=True, exist_ok=True)
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"
ENV["TMPDIR"] = str(TMP)


def run(cmd_id, argv, stdout_name, stderr_name, exit_name):
    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    proc = subprocess.run(
        argv,
        cwd=str(ROOT),
        env=ENV,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    finished = datetime.datetime.now(datetime.timezone.utc).isoformat()
    (D / stdout_name).write_text(proc.stdout, encoding="utf-8")
    (D / stderr_name).write_text(proc.stderr, encoding="utf-8")
    (D / exit_name).write_text(str(proc.returncode) + "\n", encoding="utf-8")
    print(f"{cmd_id}: exit={proc.returncode}")
    return {
        "command_id": cmd_id,
        "cwd": str(ROOT),
        "argv": argv,
        "exit_code": proc.returncode,
        "started_at": started,
        "finished_at": finished,
        "stdout_path": str(D / stdout_name),
        "stderr_path": str(D / stderr_name),
        "exit_path": str(D / exit_name),
        "stdout_bytes": len(proc.stdout.encode()),
        "stderr_bytes": len(proc.stderr.encode()),
    }


def main():
    py = sys.executable
    records = []
    records.append(
        run(
            "build_pairing_trace",
            [py, "-B", "experiments/A09/batch7_13/build_pairing_trace.py"],
            "build_trace.stdout.txt",
            "build_trace.stderr.txt",
            "build_trace.exitcode",
        )
    )
    records.append(
        run(
            "verify_expectations",
            [py, "-B", "experiments/A09/batch7_13/verify_expectations.py"],
            "verify_expectations.stdout.txt",
            "verify_expectations.stderr.txt",
            "verify_expectations.exitcode",
        )
    )
    records.append(
        run(
            "a09_targeted_pytest",
            [
                py,
                "-B",
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "tests/unit/A09/test_pairing_revision.py",
                "tests/unit/A09/test_a15_pairing_integration.py",
                "tests/unit/A09/test_bilateral_receipt.py",
            ],
            "pytest_targeted.stdout.txt",
            "pytest_targeted.stderr.txt",
            "pytest_targeted.exitcode",
        )
    )
    records.append(
        run(
            "history_probe_readonly_replay",
            [py, "-B", "reports/codex_review/batch7_13/history_probe.py"],
            "history_probe_replayed.json",
            "history_probe_replayed.stderr.txt",
            "history_probe_replayed.exitcode",
        )
    )
    records.append(
        run(
            "hash_readonly_inputs_after",
            [py, "-B", "experiments/A09/batch7_13/hash_readonly_inputs.py", "readonly_input_sha_after.json"],
            "hash_after.stdout.txt",
            "hash_after.stderr.txt",
            "hash_after.exitcode",
        )
    )
    out = {
        "schema_version": "a09.batch7_13.command_records.v1",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "root": str(ROOT),
        "tmpdir": str(TMP),
        "env": {"PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(TMP)},
        "commands": records,
    }
    (D / "command_records.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("wrote command_records.json")


if __name__ == "__main__":
    main()
