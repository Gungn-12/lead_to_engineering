set -eu
F=reports/codex_review/batch7_17/preflight
P=/opt/anaconda3/bin/python3
run_probe() {
 local name="$1" status=0
 shift
 printf '%s %s %s\n' "$(date '+%F %T')" "$PWD" "$*" >> "$F/commands.log"
 "$@" > "$F/$name" 2> "$F/$name.err" || status=$?
 echo "$name $status" | tee -a "$F/exit.log"
}
run_probe waiting.log "$P" -B -c "from tests.pipeline.test_pairing_order_16 import init,state,submit_pairing_snapshot; a,b=init();before=state(b);out=submit_pairing_snapshot(b,a.snapshot());print(before['counts'],before['revisions'],a.snapshot().finalized_pairing,out.status,state(b)==before)"
run_probe joint.log "$P" -B -m pytest -p no:cacheprovider -q --tb=short tests/pipeline/test_pairing_order_16.py
run_probe legacy.log "$P" -B -m pytest -p no:cacheprovider -q --tb=short tests/unit/A09 tests/unit/A15
run_probe verify.json "$P" -B reports/codex_review/batch7_15/verify.py
