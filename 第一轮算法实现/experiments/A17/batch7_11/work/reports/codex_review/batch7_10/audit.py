from pathlib import Path
import json,hashlib
r=Path(__file__).resolve().parent
def read(p): return json.loads(Path(p).read_text())
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
a=read('experiments/A00/batch7_09/a11_source_snapshot_compare.json')
b=read('experiments/A11/batch7_09/result_for_a00.json')
current={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(Path('smartmuscle/phase').glob('*.py'))}
tree=digest('\n'.join(f'{h}  {k}' for k,h in current.items()))
y={'a11_delivery_files':len(current),'a11_receipt_files_match':current==a['delivery_source_hashes']=={'smartmuscle/phase/'+k:v for k,v in b['A11_source_file_sha256'].items()},'a11_start_matches':all(f'{v}  {k}' in (r.parent/'batch7_09/reviewed.sha256').read_text() for k,v in a['start_hashes'].items()),'a11_tree_recomputed':tree,'a11_tree_in_receipt':b['source_tree_sha256']['A11'],'a00_tree_in_report':a['delivery_tree_digest']}
for f in ['order','seq','clock','start']:
 z=read(r/(f+'.json'))
 w=read(r.parent/'batch7_09'/(f+'.json'))
 y[f]=dict(n=len(z),preserved=sum(a['ordered']==b['ordered'] for a,b in zip(z,w)),matches=sum(a.get('equal_candidates',a.get('ok')) for a in z))
y['aggregate']=read(r/'a00/hundred_sessions_summary.json')['aggregate']
y['same_v09']=read(r/'v09.json')==read(r/'v09_saved.json')
print(json.dumps(y,ensure_ascii=False,indent=2))
