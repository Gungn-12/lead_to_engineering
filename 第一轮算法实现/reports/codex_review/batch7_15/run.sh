set -eu
R="$(cd "$(dirname "$0")" && pwd)"
export PATH="/opt/anaconda3/bin:$PATH" TMPDIR="$R/tmp" PYTHONDONTWRITEBYTECODE=1
python3 -B "$R/mirror.py"
python3 -B "$R/snapshot.py" > "$R/snapshot.json"
cd "$R/check/第一轮算法实现"
set +e
record(){ local log="$1"; shift; "$@" > "$R/$log" 2> "$R/$log.err"; echo "$log $?" >> "$R/exit.log"; }
(
record pytest.log python3 -B -m pytest -p no:cacheprovider -q --tb=short --junitxml="$R/full.xml"
)&
(
record pair.json python3 -B reports/codex_review/batch7_14/pair.py
for i in 14 09 10 11 12 13; do record v$i.json python3 -B reports/codex_review/batch7_$i/verify.py;done
record anchor.log python3 -B reports/codex_review/batch7_10/anchor.py
record history.json python3 -B reports/codex_review/batch7_13/history_probe.py
)&
record target.log python3 -B -m pytest -p no:cacheprovider -q --tb=short --junitxml="$R/target.xml" tests/unit/A09 tests/unit/A15 tests/unit/A16 tests/unit/A11/test_a11_batch5_integration.py
wait
cat "$R/exit.log"
