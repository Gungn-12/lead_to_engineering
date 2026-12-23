from pathlib import Path
import json,hashlib
def sha(f):
 p=Path(f)
 return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
def load(p):return json.loads(Path(p).read_text())
def walk(o):
 if isinstance(o,dict):
  yield o
  for v in o.values():yield from walk(v)
 if isinstance(o,list):
  for v in o:yield from walk(v)
out={}
def check(group,items):
 items=dict(items)
 out[group]=dict(files=len(items),failed=[p for p,s in items.items() if sha(p)!=s])
a='experiments/A00/batch7_integration/batch8_baseline_digest.v1.json'
b=load(a)
out['a00_digest']=sha(a)
out['matches_a18_record']=sha(a)=='1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e'
check('a00_references',[(x['path'],x['sha256']) for x in walk(b) if 'path' in x and 'sha256' in x])
check('contract',b['contract']['key_files'])
for kind in ['card','weight']:
 check(kind,[(x[kind+'_path'],x[kind+'_sha256']) for x in walk(load('experiments/A00/batch7_prepare/frozen_source_models.v1.json')) if kind+'_sha256' in x and kind+'_path' in x])
ix=load('models/bundles/bundle_index.json')
check('bundles',[('models/bundles/'+x['path']+'/'+t+'.json',x[t+'_sha256']) for x in ix['exported_bundles'] for t in ('manifest','forest')])
check('app', [('../工程文档/1. 软件部分/SmartMuscle-source/'+k[2:],v['sha256_7a']) for k,v in load('experiments/A17/7c/w_unchanged_7c.json')['w_files'].items()])
check('7c_manifest',[(l.split('  ',1)[1],l.split('  ',1)[0]) for l in Path('experiments/A17/7c/file_manifest_7c.sha256').read_text().splitlines() if l.strip()])
print(json.dumps(out,ensure_ascii=False,indent=2))
