from pathlib import Path
import json,xml.etree.ElementTree as ET,hashlib
from collections import Counter,defaultdict
r=Path(__file__).resolve().parent
o=r.parent/'batch7_16'
d=Path('experiments/A09/batch7_15')
def load(p):return json.loads(p.read_text())
def cases(root,xml):
    byname={}
    for x in ET.parse(root/xml).iter('testcase'):
        key=x.get('classname')+'::'+x.get('name')
        assert key not in byname,key
        byname[key]=next(((t,x.find(t).get('message'),x.find(t).text) for t in ['failure','error','skipped'] if x.find(t) is not None),('pass',None,None))
    return byname
results={}
for xml in ['target.xml','full.xml']:
    prev,now=cases(o,xml),cases(r,xml)
    added=sorted(now.keys()-prev.keys())
    results[xml]=dict(prior=len(prev),total=len(now),status=Counter(x[0] for x in now.values()),
                      groups=Counter(k.split('.')[2] for k in now if k.startswith('tests.unit.')),
                      added=len(added),added_cases=added,removed=sorted(prev.keys()-now.keys()),
                      changed_status=sorted(k for k in prev.keys()&now.keys() if prev[k][0]!=now[k][0]),
                      failure_trace_changed=sorted(k for k in prev.keys()&now.keys() if prev[k]!=now[k]),
                      new_nonpass=[k for k in added if now[k][0]!='pass'],
                      failures={k:v[1] for k,v in now.items() if v[0]!='pass'})
def lines(root,prefix):return sorted(l for l in (root/'pytest.log').read_text().splitlines() if l.startswith(prefix))
results['log_equal']={t:lines(r,t)==lines(o,t) for t in ['E ','FAILED ','tests/']}
e=load(r/'extra.json')
rows=defaultdict(list)
for x in e['rows']:rows[x['case']].append(x)
summary={}
for name,group in rows.items():
    assert len(group)==4 and {(x['api'],x['reverse']) for x in group}=={(a,b) for a in ('replan','replace') for b in (True,False)}
    negative=name not in ['replay','current_unpaired','valid_unpaired','legit_empty_trace','empty_memberless','empty_withdraw']
    ok=sum(x['ok'] and (not negative or (x['unchanged'] and not x['accepted'] and not x['changed'] and x['prior_units']==x['units']==1 and x['groups']==x['prior_groups'] and any('reject' in n for n in x['notes']))) for x in group)
    summary[name]=dict(ok=ok,rejection_expected=negative,notes=sorted({n for x in group for n in x['notes']}))
results['extra']=summary
results['checks']=load(r/'verify.json')
results['prior']=load(r/'v14.json')
results["pair_watermarks"]=[dict(api=t["api"],seen=t["seen"],reverse=t["reverse"],units=[t["before"]["units"],t["after"]["units"]],same=t["unchanged"],changed=t["late_changed"],notes=t["late_notes"],accepted=t["accepted"]) for t in load(r/"pair.json")["delayed"] if t["vector"]=="watermark"]
results['external_filter_unchanged']=hashlib.sha256(Path('../工程文档/1. 软件部分/SmartMuscle-source/assets/studio/filters.js').read_bytes()).hexdigest()==load(r/'isolate.json')['filter_js']
print(json.dumps(results,ensure_ascii=False,indent=2))
