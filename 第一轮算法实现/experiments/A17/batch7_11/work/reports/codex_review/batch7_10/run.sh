set -u
R="$(cd "$(dirname "$0")" && pwd)"
cd "$R/check/第一轮算法实现" || exit
export PATH="/opt/anaconda3/bin:$PATH" TMPDIR="$R/tmp" PYTHONDONTWRITEBYTECODE=1
P=reports/codex_review
record(){ local log="$1"; shift; "$@" > "$R/$log" 2> "$R/$log.err"; echo "$log $?" >> "$R/exit.log"; }
(
record a00/replay.log python3 -B -u -c "import sys,pathlib;sys.path.insert(0,'experiments/A00/batch7_09');import run_offline_assembly as runner;runner.OUT=pathlib.Path(sys.argv.pop());runner.main()" "$R/a00"
)&
(
record node.log node --test deployment/tests/*.test.mjs
for n in run_parity_7a run_7b_parity run_7c_parity run_7c_mode_check run_round2_parity run_round3_chain;do
mkdir -p "$R/cli/$n"
A17_EVIDENCE_DIR="$R/cli/$n" record "$n.log" node deployment/cli/"$n".mjs
done
record replay100.json node "$P/batch7_01/replay100.mjs"
)&
(
record target.log python3 -B -m pytest -p no:cacheprovider -q --tb=short tests/unit/A11 tests/unit/A17 tests/pipeline/test_offline_assembly.py tests/pipeline/test_candidate_assembly.py
record pytest.log python3 -B -m pytest -p no:cacheprovider -q --tb=short --junitxml="$R/full.xml"
)&
record v09.json python3 -B "$P/batch7_09/verify.py"
record guard.json python3 -B "$R/guard.py"
record session.json python3 -B "$R/session.py"
record old09/insert.jsonl python3 -B "$R/old09/insert.py"
record old09/replace.jsonl python3 -B "$R/old09/replace.py"
record order.json node "$R/old09/order.mjs"
record v09_saved.json python3 -B "$R/verify09.py" --saved
record anchor.log python3 -B "$R/anchor.py"
for i in 07 06 04 03; do record "v$i.json" python3 -B "$P/batch7_$i/verify.py";done
record boundaries.json python3 -B "$R/boundaries.py"
record seq.json node "$R/seq.mjs"
record extended.json python3 -B "$R/verify08.py" --saved
record edge.json python3 -B "$P/batch7_07/edge.py"
record start.json node "$P/batch7_07/start.mjs"
record clock.json node "$P/batch7_06/clock.mjs"
wait
cat "$R/exit.log"
