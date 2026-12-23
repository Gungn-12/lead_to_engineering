#!/usr/bin/env python3
"""Read old A16 anchor and the new repaired evidence side by side; keep old gold."""
import hashlib,json,sys
from pathlib import Path
E=Path(__file__).resolve().parents[3]
if str(E) not in sys.path: sys.path.insert(0,str(E))
sys.path.insert(0,str(E/'experiments/A00/batch7_prepare'))
import verify_batch7_prepare as v
p=E/'experiments/A00/batch7_prepare/python_expected_outputs.v1.json'
e=json.loads(p.read_text())['nodes']['downstream_anchors']['a16_prompt_reference_write_order']
a=v._norm(v.B.anchor_summaries())['a16_prompt_reference_write_order']
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
diff=[
 {'key':k,'old_expected':e.get(k),'current_actual':a.get(k)}
 for k in sorted(set(e)|set(a)) if e.get(k)!=a.get(k)
]
out={
 'schema_version':'a00.batch7_06.old_a16_anchor_bypass.v1',
 'old_expected_path':'experiments/A00/batch7_prepare/python_expected_outputs.v1.json',
 'old_expected_sha256':sha(p),'old_expectation_kept':True,
 'new_evidence':'experiments/A16/round2/round2_integration_evidence.json',
 'new_evidence_sha256':sha(E/'experiments/A16/round2/round2_integration_evidence.json'),
 'diff_fields':diff,
 'other_fields_equal':len(diff)==2 and all(x['key'] in ('source_round2_evidence_sha256','round2_versions') for x in diff),
 'conclusion':'old A16 anchor records A16-B6-R2 source sha 8c98...; current repaired source is A16-B7FIX-R5 sha 00f5.... All non-version anchor fields match; keep old expectation and do not rewrite to pass.',
}
(E/'experiments/A00/batch7_06/old_anchor_bypass_comparison.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
print(json.dumps({'diff_fields':[x['key'] for x in diff],'other_fields_equal':out['other_fields_equal']},ensure_ascii=False))
