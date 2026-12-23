#!/bin/bash
# A00 repair16 retry entry. Run only after experiments/A09/batch7_16 and
# experiments/A15/batch7_16 both have their own file_manifest.sha256.
set -uo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
E="$(cd "$D/../../.." && pwd)"
cd "$E" || exit 2
if [ ! -f experiments/A09/batch7_16/file_manifest.sha256 ] || [ ! -f experiments/A15/batch7_16/file_manifest.sha256 ]; then
  echo 'BLOCKED: both A09 and A15 batch7_16 file_manifest.sha256 are required' >&2
  exit 2
fi
shasum -a 256 -c experiments/A09/batch7_16/file_manifest.sha256 > "$D/deliveries_a09_manifest_check.txt" 2>&1 || exit 3
shasum -a 256 -c experiments/A15/batch7_16/file_manifest.sha256 > "$D/deliveries_a15_manifest_check.txt" 2>&1 || exit 4
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$D/tmp"
/opt/anaconda3/bin/python3 -B -m pytest tests/pipeline/test_pairing_order_16.py -q --tb=short -p no:cacheprovider > "$D/pytest_after.log" 2> "$D/pytest_after.err"; echo $? > "$D/pytest_after.exit"
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_14/pair.py > "$D/pair_after.json" 2> "$D/pair_after.err"; echo $? > "$D/pair_after.exit"
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_15/verify.py > "$D/verify15_after.json" 2> "$D/verify15_after.err"; echo $? > "$D/verify15_after.exit"
/opt/anaconda3/bin/python3 -B -m pytest tests/unit/A09 tests/unit/A15 -q --tb=short -p no:cacheprovider > "$D/targeted_after.log" 2> "$D/targeted_after.err"; echo $? > "$D/targeted_after.exit"
/opt/anaconda3/bin/python3 -B "$D/run_joint_validation.py" > "$D/joint_validation.json" 2> "$D/joint_validation.err"; echo $? > "$D/joint_validation.exit"
shasum -a 256 smartmuscle/repetitions/ledger.py smartmuscle/coordination/state.py smartmuscle/repetitions/evidence.py smartmuscle/pipeline/pairing_order_16.py tests/pipeline/test_pairing_order_16.py docs/integration/pairing_order_16.md > "$D/source_after.sha256"
echo 'A00 repair16 rerun complete; inspect exit files and results' >&2
