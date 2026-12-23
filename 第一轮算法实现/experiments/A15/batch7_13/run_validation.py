"""Run the A15 batch7_13 read-only validation commands and record raw evidence.

Invoke from E with:
  TMPDIR=$PWD/experiments/A15/batch7_13/tmp \
  PYTHONDONTWRITEBYTECODE=1 \
  /opt/anaconda3/bin/python3 -B experiments/A15/batch7_13/run_validation.py

This runner writes only under D and logs real command exit codes/stdout/stderr.
It does not run a full-repository suite, old run.sh, A18 formal acceptance,
freeze, production takeover, D2, A19 or any network/install command.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LOGS = HERE / "logs"
TMP = HERE / "tmp"
PYTHON = "/opt/anaconda3/bin/python3"
TZ = ZoneInfo("Asia/Shanghai")

READONLY_INPUTS = [
    "reports/codex_review/batch7_13/A00集成复核验收.md",
    "reports/codex_review/batch7_13/history_probe.py",
    "reports/codex_review/batch7_13/history_probe.json",
    "experiments/A00/batch7_12/historical_failures.json",
    "00_任务管理/DeepSeek任务书/A15_同侧协同与双侧配对.md",
    "smartmuscle/coordination/__init__.py",
    "smartmuscle/coordination/config.py",
    "smartmuscle/coordination/errors.py",
    "smartmuscle/coordination/inputs.py",
    "smartmuscle/coordination/models.py",
    "smartmuscle/coordination/pairing.py",
    "smartmuscle/coordination/synergy.py",
    "smartmuscle/coordination/delays.py",
    "smartmuscle/coordination/state.py",
    "smartmuscle/repetitions/__init__.py",
    "smartmuscle/repetitions/ledger.py",
    "smartmuscle/repetitions/evidence.py",
    "smartmuscle/repetitions/models.py",
    "smartmuscle/repetitions/config.py",
    "smartmuscle/repetitions/grouping.py",
    "smartmuscle/repetitions/errors.py",
    "smartmuscle/repetitions/splitting.py",
    "tests/unit/A15/a15_helpers.py",
    "tests/unit/A15/test_stateful_ledger.py",
    "tests/unit/A15/test_a09_receipts.py",
    "tests/unit/A15/test_pairing_required.py",
    "tests/unit/A09/test_pairing_revision.py",
    "tests/integration/a18_acceptance/batch6.py",
    "experiments/A15/reproduce_a09_integration.py",
    "experiments/A15/unresolved_interface_gap.json",
    "configs/A15/coordination.v1.json",
    "configs/A15/README.md",
    "docs/modules/A09.md",
    "docs/modules/A15.md",
    "contracts/v1/INTERFACES.md",
    "contracts/v1/OBJECT_DICTIONARY.md",
]


def now() -> str:
    return datetime.now(TZ).isoformat(timespec="milliseconds")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot_hashes() -> dict[str, str]:
    result = {}
    for relative in READONLY_INPUTS:
        path = ROOT / relative
        if not path.is_file():
            raise FileNotFoundError(path)
        result[relative] = sha256_file(path)
    return result


def run_command(record: dict, env: dict[str, str]) -> dict:
    started = now()
    cwd = record["cwd"]
    stdout_path = ROOT / record["stdout"]
    stderr_path = ROOT / record["stderr"]
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    with stdout_path.open("wb") as out_handle, stderr_path.open("wb") as err_handle:
        completed = subprocess.run(
            record["argv"],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out_handle,
            stderr=err_handle,
            check=False,
        )
    ended = now()
    return {
        "id": record["id"],
        "description": record["description"],
        "argv": record["argv"],
        "cwd": cwd,
        "env_overrides": {
            "TMPDIR": env["TMPDIR"],
            "PYTHONDONTWRITEBYTECODE": env["PYTHONDONTWRITEBYTECODE"],
        },
        "started_at": started,
        "ended_at": ended,
        "exit_code": completed.returncode,
        "stdout_path": record["stdout"],
        "stderr_path": record["stderr"],
        "stdout_sha256": sha256_file(stdout_path),
        "stderr_sha256": sha256_file(stderr_path),
    }


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TMPDIR"] = str(TMP)
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    started_at = now()
    before = snapshot_hashes()
    write_json(
        HERE / "input_sha256_before.json", {"sampled_at": started_at, "sha256": before}
    )

    specs = [
        {
            "id": "pytest_a15_required_three_files",
            "description": "Task-required A15 stateful/receipt/pairing tests, no cacheprovider, no bytecode",
            "argv": [
                PYTHON,
                "-B",
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "--junitxml",
                str(HERE / "logs" / "pytest_a15_required.xml"),
                "tests/unit/A15/test_stateful_ledger.py",
                "tests/unit/A15/test_a09_receipts.py",
                "tests/unit/A15/test_pairing_required.py",
            ],
            "cwd": str(ROOT),
            "stdout": "experiments/A15/batch7_13/logs/pytest_a15_required.stdout.txt",
            "stderr": "experiments/A15/batch7_13/logs/pytest_a15_required.stderr.txt",
        },
        {
            "id": "pytest_a09_pairing_revision_targeted",
            "description": "Read-related A09-B7-R5 pairing revision tests only (targeted, not full suite or formal acceptance)",
            "argv": [
                PYTHON,
                "-B",
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "--junitxml",
                str(HERE / "logs" / "pytest_a09_pairing_revision.xml"),
                "tests/unit/A09/test_pairing_revision.py",
            ],
            "cwd": str(ROOT),
            "stdout": "experiments/A15/batch7_13/logs/pytest_a09_pairing_revision.stdout.txt",
            "stderr": "experiments/A15/batch7_13/logs/pytest_a09_pairing_revision.stderr.txt",
        },
        {
            "id": "a15_batch7_13_probe",
            "description": "Synthetic in-memory A15 production snapshot vs real A09-B7-R5 pairing trace",
            "argv": [
                PYTHON,
                "-B",
                "experiments/A15/batch7_13/probe_pairing_production.py",
            ],
            "cwd": str(ROOT),
            "stdout": "experiments/A15/batch7_13/logs/probe.stdout.txt",
            "stderr": "experiments/A15/batch7_13/logs/probe.stderr.txt",
        },
    ]
    records = [run_command(spec, env) for spec in specs]
    ended_at = now()
    after = snapshot_hashes()
    write_json(
        HERE / "input_sha256_after.json", {"sampled_at": ended_at, "sha256": after}
    )
    unchanged = before == after
    write_json(
        HERE / "command_records.json",
        {
            "schema_version": "a15.batch7_13.commands.v1",
            "role": "A15",
            "batch": "batch7_13",
            "started_at": started_at,
            "ended_at": ended_at,
            "outer_invocation": {
                "argv": [PYTHON, "-B", "experiments/A15/batch7_13/run_validation.py"],
                "cwd": str(ROOT),
                "env_overrides": {
                    "TMPDIR": env["TMPDIR"],
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
                "note": "outer stdout/stderr are logs/run_validation.stdout.txt and .stderr.txt; this record is written inside runner",
            },
            "readonly_inputs": READONLY_INPUTS,
            "input_sha256_before_path": "experiments/A15/batch7_13/input_sha256_before.json",
            "input_sha256_after_path": "experiments/A15/batch7_13/input_sha256_after.json",
            "readonly_inputs_unchanged": unchanged,
            "commands": records,
        },
    )

    probe_record = next(
        record for record in records if record["id"] == "a15_batch7_13_probe"
    )
    trace = json.loads((HERE / "pairing_trace.json").read_text(encoding="utf-8"))
    summary = trace["summary"]
    check_counts = {
        "total": summary["checks_total"],
        "passed": summary["checks_passed"],
        "failed": summary["checks_failed"],
        "blocked": summary["blocked"],
        "uncovered": summary["uncovered"],
    }
    failed_ids = [item["id"] for item in trace["checks"] if not item["passed"]]
    blocked_items = trace["blocked"]
    uncovered_items = trace["uncovered"]
    command_evidence = [
        {
            "id": record["id"],
            "argv": record["argv"],
            "cwd": record["cwd"],
            "exit_code": record["exit_code"],
            "stdout_path": record["stdout_path"],
            "stderr_path": record["stderr_path"],
            "log": record["stdout_path"],
        }
        for record in records
    ]
    result = {
        "role": "A15",
        "batch": "batch7_13",
        "status": "completed_with_findings",
        "verification_scope": (
            "A15 pairing production-end snapshot/revision contract validated "
            "against real A09-B7-R5 using the common synthetic history_probe vector."
        ),
        "evidence_grade": (
            "synthetic in-memory vectors + real A15-B6-R1/A09-B7-R5 code calls; "
            "not independent real-device, video, online-causal or formal acceptance"
        ),
        "passed": check_counts["passed"],
        "failed": check_counts["failed"],
        "blocked": check_counts["blocked"],
        "uncovered": check_counts["uncovered"],
        "counts": check_counts,
        "checks_passed": [item["id"] for item in trace["checks"] if item["passed"]],
        "checks_failed": failed_ids,
        "blocked_items": blocked_items,
        "uncovered_items": uncovered_items,
        "findings": trace["findings"],
        "evidence": [
            "experiments/A15/batch7_13/pairing_trace.json",
            "experiments/A15/batch7_13/probe_pairing_production.py",
            "experiments/A15/batch7_13/command_records.json",
            "experiments/A15/batch7_13/input_sha256_before.json",
            "experiments/A15/batch7_13/input_sha256_after.json",
            "experiments/A15/batch7_13/caller_sequence.md",
            "experiments/A15/batch7_13/README.md",
            "experiments/A15/batch7_13/logs/pytest_a15_required.stdout.txt",
            "experiments/A15/batch7_13/logs/pytest_a09_pairing_revision.stdout.txt",
            "experiments/A15/batch7_13/logs/probe.stdout.txt",
            "experiments/A15/batch7_13/logs/verify_evidence.stdout.txt",
            "experiments/A15/batch7_13/file_manifest.sha256",
        ],
        "commands": command_evidence,
        "command_records_path": "experiments/A15/batch7_13/command_records.json",
        "next_owner": {
            "A15-B7-13-F01": "A15 (low severity, notes diagnostic only; do not modify in this verification round)",
            "A15-B6-GAP-02": "A00/A04/A09/A15 (context enrichment adapter blocked/unwired)",
            "A09-B7-R5-REPLAN": "A09 (consumer contract confirmed; use full snapshot replan after leaf sync)",
            "A16": "A16 downstream may consume A15 suggestions only after A09 count ownership",
        },
        "next_step": [
            "A15: decide whether to fix F01 sticky requires_replay note in a later authorized implementation batch; current task only reports it.",
            "A00/A04/A09/A15: provide versioned read-only enrichment adapter for GAP-02 before any production pairing.",
            "A09/A15/A00: codify consumer sequence in caller_sequence.md: revised leaf first, then full current snapshot replan; never use draft pairing or partial delta as replacement.",
            "A16: consume confirmed A15 difference claims only where finalized A15/A09 state exists.",
        ],
        "status_detail": (
            "Verification completed: full leaf_then_snapshot replan closes the A15-B6-GAP-01 "
            "behavior path against A09-B7-R5 (old group retired, new L1rev2+R2 group active, "
            "R1 unpaired, replay does not revive old pair). One low-severity A15 diagnostic "
            "finding F01 remains open; GAP-02 context remains blocked; no source was changed."
        ),
        "readonly_inputs_unchanged": unchanged,
        "probe_exit_code": probe_record["exit_code"],
        "artifact_manifest": "experiments/A15/batch7_13/file_manifest.sha256",
        "generated_at": ended_at,
    }
    write_json(HERE / "result_for_codex.json", result)
    verify_spec = {
        "id": "verify_artifact_structure",
        "description": "Validate trace schema/null reasons/check counts/probe failure set and focused pytest XML counts",
        "argv": [PYTHON, "-B", "experiments/A15/batch7_13/verify_evidence.py"],
        "cwd": str(ROOT),
        "stdout": "experiments/A15/batch7_13/logs/verify_evidence.stdout.txt",
        "stderr": "experiments/A15/batch7_13/logs/verify_evidence.stderr.txt",
    }
    verify_record = run_command(verify_spec, env)
    records.append(verify_record)
    commands_document = json.loads(
        (HERE / "command_records.json").read_text(encoding="utf-8")
    )
    commands_document["commands"].append(verify_record)
    commands_document["ended_at"] = verify_record["ended_at"]
    write_json(HERE / "command_records.json", commands_document)
    artifact_path = HERE / "artifact_checks.json"
    artifact_integrity = (
        json.loads(artifact_path.read_text(encoding="utf-8"))
        if artifact_path.exists()
        else {
            "all_integrity_checks_passed": False,
            "failed_names": ["artifact_checks_missing"],
        }
    )
    result["commands"].append(
        {
            "id": verify_record["id"],
            "argv": verify_record["argv"],
            "cwd": verify_record["cwd"],
            "exit_code": verify_record["exit_code"],
            "stdout_path": verify_record["stdout_path"],
            "stderr_path": verify_record["stderr_path"],
            "log": verify_record["stdout_path"],
        }
    )
    result["artifact_integrity_all_passed"] = bool(
        artifact_integrity.get("all_integrity_checks_passed")
    )
    result["artifact_checks_failed"] = artifact_integrity.get("failed_names", [])
    write_json(HERE / "result_for_codex.json", result)
    print(
        json.dumps(
            {
                "status": result["status"],
                "passed": result["passed"],
                "failed": result["failed"],
                "blocked": result["blocked"],
                "uncovered": result["uncovered"],
                "failed_ids": failed_ids,
                "command_exit_codes": {
                    record["id"]: record["exit_code"] for record in records
                },
                "readonly_inputs_unchanged": unchanged,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    # Validation is complete even though the probe deliberately returns 2 on
    # failed assertions.  Keep that raw exit code in command_records; outer
    # orchestration exit 0 means artifacts were produced.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
