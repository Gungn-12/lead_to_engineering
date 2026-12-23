#!/usr/bin/env python3
from __future__ import annotations
import hashlib, json
from pathlib import Path
from collections import Counter
D=Path(__file__).resolve().parent; P=D.parent/'batch7_09'; E=D.parents[2]; R=E/'reports/codex_review/batch7_12/a00'

def read(p): return json.loads(Path(p).read_text())

def classdiff(x,y):
    assert x.keys()==y.keys() and all(len(v)==len(y[k]) for k,v in x.items())
    changes=Counter(); conf=[]
    for k,z in x.items():
        for a,b in zip(z,y[k]):
            changes.update(f for f in a.keys()|b.keys() if f not in a or f not in b or a[f]!=b[f])
            conf.append(abs(a['confidence']-b['confidence']))
    return {'n':sum(len(v) for v in x.values()),'diff_fields':dict(changes),'max_abs_confidence_delta':max(conf)}
out={}
single=read(D/'single_session_result.json'); chunks=read(D/'chunks_session_result.json')
for key,fn in [('single', 'single_session_result.json'),('chunks','chunks_session_result.json')]:
    cur=read(D/fn); old=read(P/fn); rev=read(R/fn)
    norm=cur
    rev_norm=json.loads((R/fn).read_text().replace(str(R.parent/'check'),str(E.parent)))
    out[key]={'byte_equal_previous': (D/fn).read_bytes()==(P/fn).read_bytes(),
              'json_equal_previous':cur==old,
              'reviewer_normalized_to_project_root_equal':norm==rev_norm,
              'byte_equal_reviewer': (D/fn).read_bytes()==(R/fn).read_bytes()}
out['event_snapshot_previous_equal']=read(D/'hundred_sessions_events_snapshot.json')==read(P/'hundred_sessions_events_snapshot.json')
out['event_snapshot_reviewer_equal']=read(D/'hundred_sessions_events_snapshot.json')==read(R/'hundred_sessions_events_snapshot.json')
out['prompt_previous_equal']=read(D/'hundred_sessions_prompts.json')==read(P/'hundred_sessions_prompts.json')
out['prompt_reviewer_equal']=read(D/'hundred_sessions_prompts.json')==read(R/'hundred_sessions_prompts.json')
out['classes_current_vs_previous']=classdiff(read(P/'hundred_sessions_classifications.json'),read(D/'hundred_sessions_classifications.json'))
out['classes_current_vs_reviewer']=classdiff(read(R/'hundred_sessions_classifications.json'),read(D/'hundred_sessions_classifications.json'))
out['classes_reviewer_vs_previous']=classdiff(read(P/'hundred_sessions_classifications.json'),read(R/'hundred_sessions_classifications.json'))
out['rows_changed_sha_current_vs_previous']=sum(a['classification_sha256']!=b['classification_sha256'] for a,b in zip(read(P/'hundred_sessions_summary.json')['rows'],read(D/'hundred_sessions_summary.json')['rows']))
out['rows_changed_sha_current_vs_reviewer']=sum(a['classification_sha256']!=b['classification_sha256'] for a,b in zip(read(R/'hundred_sessions_summary.json')['rows'],read(D/'hundred_sessions_summary.json')['rows']))
out['reviewer_compare_summary']=read('reports/codex_review/batch7_12/compare.json')['classes']
out['run_summary_previous_bytes_equal']=(D/'run_summary.json').read_bytes()==(P/'run_summary.json').read_bytes()
out['run_summary_reviewer_bytes_equal']=(D/'run_summary.json').read_bytes()==(R/'run_summary.json').read_bytes()
(D/'archive_comparison.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
print(json.dumps(out,ensure_ascii=False)[:3000])
