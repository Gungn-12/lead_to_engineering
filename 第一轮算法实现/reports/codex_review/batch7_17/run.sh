#!/bin/bash
set -eu
N="$(cd "$(dirname "$0")" && pwd)"
P=/opt/anaconda3/bin/python3
export TMPDIR="$N/tmp" PYTHONDONTWRITEBYTECODE=1 PATH="/opt/anaconda3/bin:$PATH"
test -f "$N/delivered.json"
test ! -e "$N/exit.log"
record_result(){
 local file="$1" result=0
 shift
 printf '%s  %s  %s\n' "$(date '+%F %T')" "$PWD" "$*" >> "$N/commands.log"
 "$@" > "$N/$file" 2> "$N/$file.err" || result=$?
 echo "$file $result" | tee -a "$N/exit.log"
 return "$result"
}
record_result pair.json "$P" -B reports/codex_review/batch7_14/pair.py || :
record_result extra.json "$P" -B reports/codex_review/batch7_15/extra.py || :
record_result verify.json "$P" -B reports/codex_review/batch7_15/verify.py || :
record_result v14.json "$P" -B reports/codex_review/batch7_14/verify.py || :
record_result variants.json "$P" -B reports/codex_review/batch7_16/variants.py || :
record_result fields.json "$P" -B reports/codex_review/batch7_16/fields.py || :
record_result state_check.json "$P" -B reports/codex_review/batch7_16/state_check.py || :
record_result raw.json "$P" -B "$N/raw.py" || :
record_result boundaries.json "$P" -B "$N/boundaries.py" || :
record_result isolate.json "$P" -B "$N/isolate.py"
cd "$N/check/第一轮算法实现"
record_result target.log "$P" -B -m pytest -p no:cacheprovider -q --tb=short --junitxml="$N/target.xml" tests/unit/A09 tests/unit/A15 tests/unit/A16 tests/unit/A11/test_a11_batch5_integration.py tests/pipeline/test_pairing_order_16.py || :
record_result pytest.log "$P" -B -m pytest -p no:cacheprovider -q --tb=short --junitxml="$N/full.xml" || :
