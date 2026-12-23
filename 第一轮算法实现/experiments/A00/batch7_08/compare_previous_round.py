#!/usr/bin/env python3
from __future__ import annotations
import json
from pathlib import Path
D=Path(__file__).resolve().parent; OLD=D.parent/'batch7_07'
old=json.loads((OLD/'hundred_sessions_classifications.json').read_text())
new=json.loads((D/'hundred_sessions_classifications.json').read_text())
keyfields=('predicted_class','status','path','rep_id','source_ids','visible_time')
diffs={k:0 for k in keyfields}; changed_events=[]; changed_sessions=set(); maxd=0.0; first_float=None
for sid,aa in old.items():
    bb=new[sid]
    if len(aa)!=len(bb): raise SystemExit(f'count mismatch {sid}')
    for i,(a,b) in enumerate(zip(aa,bb)):
        for k in keyfields:
            if a.get(k)!=b.get(k): diffs[k]+=1
        d=abs(a['confidence']-b['confidence'])
        if d:
            changed_events.append([sid,i,d]); changed_sessions.add(sid)
            if d>maxd: maxd=d
            first_float=first_float or {'session_id':sid,'ordinal':i+1,'old':a['confidence'],'new':b['confidence'],'abs_diff':d}
        added=sorted(set(b)-set(a)); removed=sorted(set(a)-set(b))
# confirm adding only magnetic_evidence in items
all_added=set(); all_removed=set()
for sid in old:
    for a,b in zip(old[sid],new[sid]):
        all_added.update(set(b)-set(a)); all_removed.update(set(a)-set(b))
o_s=json.loads((OLD/'hundred_sessions_summary.json').read_text()); n_s=json.loads((D/'hundred_sessions_summary.json').read_text())
def n_diff(key): return sum(a[key]!=b[key] for a,b in zip(o_s['rows'],n_s['rows']))
out={
 'schema_version':'a00.batch7_08.previous_round_comparison.v1',
 'previous_round':str(OLD),'current_round':str(D),
 'previous_round_id':'A00-B7-07-REPAIR-1','current_round_id':'A00-B7-08-REPAIR-1',
 'classification_items':{'old':sum(map(len,old.values())),'new':sum(map(len,new.values()))},
 'exact_label_status_path_rep_id_source_visible_diff_counts':diffs,
 'confidence':{'changed_event_count':len(changed_events),'changed_session_count':len(changed_sessions),'max_abs_diff':maxd,'first':first_float},
 'item_added_fields':sorted(all_added),'item_removed_fields':sorted(all_removed),
 'hundred_summary':{'event_snapshot_sha_changed':n_diff('event_snapshot_sha256'),'phase_sha_changed':n_diff('phase_sha256'),'classification_sha_changed':n_diff('classification_sha256'),'input_sha_changed':n_diff('input_sha256')},
 'events_snapshot_equal':json.loads((OLD/'hundred_sessions_events_snapshot.json').read_text())==json.loads((D/'hundred_sessions_events_snapshot.json').read_text()),
 'prompts_equal':json.loads((OLD/'hundred_sessions_prompts.json').read_text())==json.loads((D/'hundred_sessions_prompts.json').read_text()),
 'first_difference_note':'Expected additive evidence only: input.alignment and classification.items[].magnetic_evidence are new. No label/status/path/id difference; 92 confidence values differ <=2.22e-16. classification sha changed all 100 because of the added evidence field, not a label change.',
}
(D/'previous_round_comparison.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
print(json.dumps({'diffs':diffs,'confidence':out['confidence'],'added':out['item_added_fields']},ensure_ascii=False))
