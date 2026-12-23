import sys,hashlib,json,xml.etree.ElementTree as ET
from pathlib import Path
from collections import Counter
r=Path(__file__).resolve().parent
old=r.parent/'batch7_06'
def read(p):return json.loads(p.read_text())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def paths(p):return {s[66:]:s[:64] for s in (p/'reviewed.sha256').read_text().splitlines()}
def failures(p):return sorted(x.split(' - ')[0] for x in (p/'pytest.log').read_text().splitlines() if x.startswith('FAILED '))
a,b=paths(old),paths(r)
res=dict(new=sorted(b.keys()-a.keys()),deleted=sorted(a.keys()-b.keys()),changed=sorted(k for k in a.keys()&b.keys() if a[k]!=b[k]),failed_same=failures(old)==failures(r),failed=failures(r),shadow_same=read(old/'replay100.json')==read(r/'replay100.json'),mirror_verify=read(r/'v06.json')==read(r/'mirror_results.json'))
j=ET.parse(r/'full.xml')
res['tests']=dict(Counter('.'.join(x.get('classname').split('.')[:3]) for x in j.iter('testcase')))
d=Path('experiments/A11/batch7_06')
first=read(d/'upstream_snapshot_start.json')['roles']
last=read(d/'upstream_snapshot.json')['roles']
res['A11']={}
for role,row in last.items():
 files={Path(x['path']):x['sha256'] for x in row['files']}
 actual=set(p for parent in {f.parent for f in files if f.suffix=='.py'} for p in parent.rglob('*.py'))
 res['A11'][role]=dict(n=len(files),start_equal=(first[role]['files']==row['files'] if role in first else None),mismatched=[str(f) for f,h in files.items() if digest(f)!=h],extra_py=sorted(map(str,actual-files.keys())))
d=Path('experiments/A00/batch7_06')
res['A00']={p.name:dict(bytes_equal=digest(d/p.name)==digest(p),json_equal=read(p)==read(d/p.name)) for p in (r/'a00').glob('*.json')}
s,c=[read(r/'a00'/(i+'_session_result.json')) for i in ('single','chunks')]
def minus(rows,key):return [{k:v for k,v in x.items() if k!=key} for x in rows]
res['chunks']={'classification':s['classification']==c['classification'],'digest_same':s['candidates']['sha256']==c['candidates']['sha256'],'candidate_times_both_exported':all('candidate_times' in m['detector'] for m in (s,c))}
for key,field,idkey in [('events','snapshot','id'),('phase','summary','rep_id')]:
 x,y=[v[key][field] for v in (s,c)]
 res['chunks'][key]=dict(same=x==y,apart_from_id=minus(x,idkey)==minus(y,idkey),diff_ids=sum(i[idkey]!=j[idkey] for i,j in zip(x,y)))
for i,v in enumerate((s,c)):
 res['chunks'][v['via']+'_phase_links']= [x['rep_id'] for x in v['phase']['summary']]==[x['id'] for x in v['events']['snapshot']]
for i in ('single_session_result.json','chunks_session_result.json'):
 res['A00'][i]['normalized_project_root_equal']=json.loads((r/'a00'/i).read_text().replace(str(r/'check'),str(Path.cwd().parent)))==read(d/i)
name='hundred_sessions_summary.json'
u,v=[read(x/name) for x in (r/'a00',d)]
delta=[x['session_id'] for x,y in zip(u['rows'],v['rows']) if x['classification_sha256']!=y['classification_sha256']]
res['A00'][name].update(aggregate_equal=u['aggregate']==v['aggregate'],apart_from_classification_digest={**u,'rows':minus(u['rows'],'classification_sha256')}=={**v,'rows':minus(v['rows'],'classification_sha256')},n_changed=len(delta),changed_ids=delta)
res['confidence_sample']=[]
for arr in zip(*(read(r/f'probe{i}.json') for i in range(1,5))):
 rows=[x['payload'] for x in arr]
 res['confidence_sample'].append(dict(index=arr[0]['i'],distinct_hashes=len({x['h'] for x in arr}),apart_from_confidence=all(minus(x,'confidence')==minus(rows[0],'confidence') for x in rows),max_spread=max(max(x['confidence'] for x in group)-min(x['confidence'] for x in group) for group in zip(*rows))))
print(json.dumps(res,indent=2,ensure_ascii=False))
