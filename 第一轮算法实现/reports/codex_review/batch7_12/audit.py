from pathlib import Path
from datetime import datetime
from hashlib import sha256
import json
r=Path(__file__).resolve().parent
def digest(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
d=Path('experiments/A11/batch7_11')
a=read(d/'result_for_a00.json')
files={str(p):digest(p) for p in sorted(Path('smartmuscle/phase').rglob('*')) if p.is_file() and '__pycache__' not in p.parts}
agg=sha256('\n'.join(f'{v}  {k}' for k,v in files.items()).encode()).hexdigest()
summary={'a11_source_files':len(files),'exact_match':files=={x['path']:x['sha256'] for x in a['a11_source_files']},'aggregate':agg,'aggregate_match':agg==a['a11_source_tree_sha256']}
for k in ('order','seq','start','clock'):
 rows=read(r/(k+'.json'))
 summary[k]={'n':len(rows),'passed':sum(x.get('ok',x.get('equal_candidates')) for x in rows)}
for k in ('A11','A17'):
 lines=(r/(k+'_sha.log')).read_text().splitlines()
 summary[k]=dict(n=len(lines),bad=[x for x in lines if not x.endswith(': OK')])
d=Path('experiments/A17/batch7_11')
before=read(d/'before/scratch_snapshot_before.json')
now={str(p):dict(size=p.stat().st_size,mtime_ns=p.stat().st_mtime_ns,sha256=digest(p)) for group in ('repair1','round2','round3') for p in (d.parent/group/'test_scratch').rglob('*') if p.is_file()}
diff=[k for k in sorted(now.keys()|before.keys()) if now.get(k)!=before.get(k)]
targets=read(d/'after/isolation_preflight.json')['targets']
bad_targets=[k for k,v in targets.items() if not (Path(v['path']).is_dir() and Path(v['path']).resolve().is_relative_to(d.resolve()/'work') and not Path(v['path']).is_symlink())]
prior=read(r.parent/'batch7_11/audit.json')['scratch']
diff_prior=[k for k,v in prior.items() if k not in now or v['sha256']!=now[k]['sha256'] or datetime.fromtimestamp(Path(k).stat().st_mtime).isoformat()!=v['mtime']]
summary['isolation']=dict(before=len(before),actual=len(now),changed_or_new_or_deleted=diff,prior=len(prior),prior_mismatch=diff_prior,targets=len(targets),outside_or_linked=bad_targets)
summary['agent_work_vs_actual']=[str(k) for k in (Path('deployment/src/detector_stream.mjs'),*Path('deployment/tests').glob('*.test.mjs'),*Path('tests/unit/A17').glob('*.py')) if not (d/'work'/k).exists() or digest(k)!=digest(d/'work'/k)]
summary['delivered_matches_live']={stem:read(path)==read(r/(stem+'.json')) for stem,path in [('history',Path('experiments/A11/batch7_11/after_history.json')),('time',d/'after/time_after.json'),('gap',d/'after/gap_after.json'),('replay100',d/'after/replay100_after.json')]}
def events(q):
    return [(x['mode'],x['offset'],x['delta'],x['swap'],s['i'],e) for x in q for s in x['steps'] for e in s['events'] if e['status']=='interrupted']
old=events(read(r.parent/'batch7_11/time.json'))
new=events(read(r/'time.json'))
changed=[(x,y) for x,y in zip(old,new,strict=True) if x!=y]
summary['time']=dict(n=len(new),changed=len(changed),only_available_time_changed=all(x[:5]==y[:5] and {**x[5],'available_at_ms':y[5]['available_at_ms']}==y[5] for x,y in changed),backwards=sum(y[5]['available_at_ms']<x[5]['available_at_ms'] for x,y in changed),examples=[dict(mode=x[0],offset=x[1],delta=x[2],swap=x[3],event=y[5]['event_time_ms'],end=y[5]['end_ms'],before=x[5]['available_at_ms'],after=y[5]['available_at_ms']) for x,y in changed if not x[3]])
summary['cli']={}
for p in sorted(r.glob('run_*.log')):
    item=read(p)
    checks=item.get('summary',item)
    summary['cli'][p.stem]=[checks['passed'],checks['total_checks']]
summary['verify']={k:dict(passed=sum(read(r/(k+'.json'))['checks'].values()),total=len(read(r/(k+'.json'))['checks'])) for k in ['v03','v04','v06','v07','v08','v09','v10','v11','check']}
print(json.dumps(summary,ensure_ascii=False,indent=2))
