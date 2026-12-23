from pathlib import Path
import json,hashlib,xml.etree.ElementTree as ET
from collections import Counter
R=Path(__file__).resolve().parent
O=R.parent/'batch7_13'
def read(p):return json.loads(p.read_text())
def d(k):return Path('experiments')/k/'batch7_13'
def digest(b):return hashlib.sha256(b).hexdigest()
def sha(p):return digest(p.read_bytes())
def manifest(p):return {s[66:]:s[:64] for s in p.read_text().splitlines()}
def testset(root):
 return {x.get('classname')+'::'+x.get('name'):('fail' if x.find('failure') is not None else 'ok') for x in ET.parse(root/'full.xml').iter('testcase')}
def ids(r):return sorted(l[7:].split(' - ')[0] for l in (r/'pytest.log').read_text().splitlines() if l.startswith('FAILED '))
def err(r):return [l for l in (r/'pytest.log').read_text().splitlines() if l.startswith('E ')]
prev,now=[manifest(r/'reviewed.sha256') for r in (O,R)]
result=dict(new=sorted(now.keys()-prev.keys()),deleted=sorted(prev.keys()-now.keys()),changed=sorted(k for k in now if now[k]!=prev.get(k)),tests=Counter(testset(R).values()),exact_cases_and_results_match=testset(O)==testset(R),error_order_same=err(O)==err(R),error_lines_equal_ignoring_order=sorted(err(O))==sorted(err(R)),failures_same=ids(O)==ids(R),failures_match_A18=ids(R)==sorted(x['test'] for x in read(d('A18')/'historical_matrix.json')['rows']),target_groups=Counter(x.get('classname').split('.')[2] for x in ET.parse(R/'target.xml').iter('testcase')))
result['artifacts']={}
for k in ['A00','A16','A18','A09','A15']:
 base=d(k);path=base/'file_manifest.sha256'
 m={((base if k=='A09' else Path('.'))/f):h for f,h in manifest(path).items()}
 actual={p for p in base.rglob('*') if p.is_file() and 'tmp' not in p.parts and p!=path}
 h=Path('reports/handoff')/(k+'_交接报告.md')
 b=h.read_bytes()
 idx=b.rfind(b'batch7_13')
 cut=next((i for i in range(len(b)-1,0,-1) if b[i]==10 and b[i+1:i+2]==b'#' and b'batch7_13' in b[i:].split(b'\n')[1]),None)
 prefixes=[i for i in range(max((cut or idx)-64,0),(cut or idx)+2) if digest(b[:i])==prev[str(h)]]
 result['artifacts'][k]=dict(entries=len(m),not_listed=sorted(map(str,actual-m.keys())),mismatches=[str(p) for p in m if sha(p)!=m[p]],prior_report_preserved_as_prefix=bool(prefixes))
s,e=[read(d('A00')/(key+'.json')) for key in ['start','end']]
result['samples']=[s['sampled_at'],e['sampled_at']]
result['source_trees']={}
for role,ref in read(Path('experiments/A11/batch7_11/upstream_snapshot.json'))['roles'].items():
 actual={v['path']:sha(Path(v['path'])) for v in ref['files']}
 tree=digest('\n'.join(f'{actual[k]}  {k}' for k in sorted(actual)).encode())
 good=all(x['upstream_roles']['roles'][role]['actual_tree']==tree and {item['path']:item['actual_sha256'] for item in x['upstream_roles']['roles'][role]['files']}==actual for x in [s,e])
 result['source_trees'][role]=dict(n=len(actual),tree=tree,samples_match=good,receipt_match=tree==ref['tree_sha256'])
result['A00_reproduced']={str(i):read(R/f'v{i:02d}.json')==read(d('A00')/f'current_verify{i:02d}.json') for i in range(9,14)}
result['anchor_same']=(R/'anchor.log').read_text()==(O/'anchor.log').read_text()
result['history_same']=read(R/'history.json')==read(O/'history_probe.json')
a=read(d('A09')/'pairing_trace.json')['scenarios']['leaf_then_snapshot']
b=next(x['steps'] for x in read(d('A15')/'pairing_trace.json')['cases'] if x['case']=='leaf_then_snapshot')
z=read(R/'pair.json')['normal'][0]
result['comparison']={}
for n,j,key in [(1,7,'initial'),(3,9,'middle'),(4,11,'after')]:
 def common(x):
  return dict(units=x['counts']['event_units'],complete=x['counts']['completed_roundtrip'],groups=[i['member_ids'] for i in x['active_groups']],ids=[i['id'] for i in x['active_groups']],old=[i['member_ids'] for i in x['retired_groups']],notices=len(x['notices']))
 result['comparison'][key]=dict(matched=common(a[n])==common(b[j])=={k:z[key][k] for k in common(a[n])},A09=common(a[n]),A15=common(b[j]))
result['final_version_match']=z['A15']['version']==a[4]['pairing_version']==b[11]['finalized_pairing_version']
result['final_receipts_match']=z['A15']['ids']==sorted(a[4]['input_receipt_ids'])==sorted(b[11]['input_receipt_ids'])
print(json.dumps(result,ensure_ascii=False,indent=2))
