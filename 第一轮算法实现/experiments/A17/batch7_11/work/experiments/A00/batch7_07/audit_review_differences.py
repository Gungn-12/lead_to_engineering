#!/usr/bin/env python3
from __future__ import annotations
import json
from pathlib import Path
D=Path(__file__).resolve().parent; R=D.parents[2]/'reports/codex_review/batch7_07'
compare=json.loads((R/'compare.json').read_text())
a=compare['A00']['hundred_sessions_summary.json']
probes=[json.loads((R/f'probe{i}.json').read_text()) for i in range(1,5)]
rows=[]
for pos,i in enumerate([24,27,30]):
    payloads=[p[pos]['payload'] for p in probes]
    labels_ok=all([x['predicted_class'] for x in pay]==[x['predicted_class'] for x in payloads[0]] for pay in payloads)
    status_ok=all([x['status'] for x in pay]==[x['status'] for x in payloads[0]] for pay in payloads)
    maxspread=max((max(conf)-min(conf)) for conf in zip(*[[x['confidence'] for x in pay] for pay in payloads]))
    rows.append({'index':i,'distinct_hashes':len({p[pos]['h'] for p in probes}),'labels_same':labels_ok,'status_same':status_ok,'max_confidence_spread':maxspread,'sampled_probe_summary':next(x for x in compare['confidence_sample'] if x['index']==i)})
out={
 'schema_version':'a00.batch7_07.review38_probe_audit.v1',
 'source':'reports/codex_review/batch7_07/compare.json + probe1..4.json (reviewer pre-fix)',
 'review_38':{'n_changed':a['n_changed'],'changed_ids':a['changed_ids'],'aggregate_equal':a['aggregate_equal'],'apart_from_classification_digest':a['apart_from_classification_digest'],'bytes_equal':a['bytes_equal'],'json_equal':a['json_equal']},
 'probes':rows,
 'probe_conclusion':'Across four subprocess replays of sampled indices 24/27/30, labels and statuses were equal; only confidence varied by <=2.22e-16 (4/2/4 distinct hashes). Existing reviewer evidence does not save all per-event old classification floats for all 38; exact full identity is not claimed.',
 'after_fix_new_detail':'experiments/A00/batch7_07/hundred_sessions_classifications.json: 100 sessions, 3165 per-event classification items; paths all imu9_bp, statuses all available; labels same aggregate as reviewer; all visible_time status unknown; all have source_ids.',
 'identity_claim':False,
}
(D/'review38_probe_audit.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
print(json.dumps({'n_changed':a['n_changed'],'probe_max':max(x['max_confidence_spread'] for x in rows)},ensure_ascii=False))
