from pathlib import Path
import json,hashlib
r=Path(__file__).resolve().parent
old=r.parent/'batch7_12'
d=Path('experiments/A00/batch7_12')
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def tree(mapping):
 return hashlib.sha256('\n'.join(f'{mapping[p]}  {p}' for p in sorted(mapping)).encode()).hexdigest()
def manifest(p):return {line[66:]:line[:64] for line in (p/'reviewed.sha256').read_text().splitlines()}
out={}
snap=read(Path('experiments/A11/batch7_11/upstream_snapshot.json'))['roles']
out['trees']={}
for role,info in snap.items():
 files={f['path']:f['sha256'] for f in info['files']}
 actual={k:sha(k) for k in files}
 t=out['trees'][role]=dict(count=len(files),actual=tree(actual),recorded=info['tree_sha256'],mismatched=[k for k in files if files[k]!=actual[k]])
 for name,p in [('prior_codex',old),('current_codex',r)]:
  m=manifest(p)
  t[name+'_mismatched_or_missing']=[k for k in actual if m.get(k)!=actual[k]]
phase={str(k):sha(k) for k in Path('smartmuscle/phase').rglob('*') if k.is_file() and '__pycache__' not in k.parts}
previous=read(d.parent/'batch7_09/a11_source_snapshot_compare.json')['delivery_source_hashes']
out['phase']=dict(n=len(phase),actual=tree(phase),receipt=read(Path('experiments/A11/batch7_11/result_for_a00.json'))['a11_source_tree_sha256'],changed=[k for k in previous.keys()|phase.keys() if previous.get(k)!=phase.get(k)])
out['invalid_command_paths']={}
for x in read(d/'command_records.json')['commands']:
 for path in x['command'].split():
  if path.endswith(('.py','.mjs')) and not Path(path).is_file():
   correct='reports/codex_review/batch7_'+x['name'][6:8]+'/verify.py'
   out['invalid_command_paths'][x['name']]=dict(recorded=path,available=correct,exists=Path(correct).is_file())
out['reproduction']={key:read(r/(key+'.json'))==read(d/(key.replace('v','verify',1)+'_after.json' if key.startswith('v') else key+'_after.json')) for key in ('v09','v10','v11','v12','revisions','clock_bounds')}
def collect(obj):
 if isinstance(obj,dict):
  if 'path' in obj and 'sha256' in obj:yield obj
  for x in obj.values():yield from collect(x)
 if isinstance(obj,list):
  for x in obj:yield from collect(x)
refs=list(collect(read(Path('experiments/A00/batch7_integration/batch8_baseline_digest.v1.json'))))
out['baseline']=dict(refs=len(refs),diff=[dict(path=x['path'],expected=x['sha256'],actual=sha(x['path'])) for x in refs if sha(x['path'])!=x['sha256']])
a=read(Path('configs/A16/coaching.v1.json'))
cfg=read(Path('configs/A17/7c.config.json'))
expect=read(Path('tests/fixtures/acceptance/batch7_7c/expected.v1.json'))['7C-01']
th=cfg['thresholds_from_a16']
values=dict(a16_config_sha256=sha('configs/A16/coaching.v1.json'),a16_config_version=a['config_version'],a16_algorithm_version=a['algorithm_version'],thresholds=th,thresholds_equal_a16=all(a['values'][k]==v for k,v in th.items()),qualified_takeover_paths=cfg['qualified_takeover_paths'])
out['7C-01']=dict(current=values,expected_differences={k:expect[k] for k in values if values[k]!=expect[k]})
def comp(p,q):
 x,y=[read(f/'hundred_sessions_classifications.json') for f in (p,q)]
 assert x.keys()==y.keys() and all(len(x[k])==len(y[k]) for k in x)
 diff=[(k,i,abs(a['confidence']-b['confidence'])) for k in x for i,(a,b) in enumerate(zip(x[k],y[k]),1) if a!=b]
 assert all({**a,'confidence':0}=={**b,'confidence':0} for k in x for a,b in zip(x[k],y[k]))
 return dict(count=len(diff),max_delta=max([x[2] for x in diff],default=0),first=diff[:1],snapshot_equal={n:sha(p/n)==sha(q/n) for n in ('hundred_sessions_events_snapshot.json','hundred_sessions_prompts.json')})
out['classes']={k:comp(x,y) for k,x,y in [('agent_vs_old',d,d.parent/'batch7_09'),('agent_vs_previous_codex',d,old/'a00'),('new_vs_agent',r/'a00',d),('new_vs_previous_codex',r/'a00',old/'a00')]}
print(json.dumps(out,ensure_ascii=False,indent=2))
