from pathlib import Path
from datetime import datetime
from hashlib import sha256
import json
r=Path(__file__).resolve().parent
def digest(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
d=Path('experiments/A11/batch7_10')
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
out={}
for p in sorted(Path('experiments/A17').glob('*/test_scratch/**/*.json')):
 if p.stat().st_mtime>Path('reports/repair10/a17.md').stat().st_mtime:
  out[str(p)]=dict(mtime=datetime.fromtimestamp(p.stat().st_mtime).isoformat(),sha256=digest(p))
summary['scratch_newer']=len(out)
summary['linked']={str(f):str(f.resolve()) for f in Path('experiments/A17/batch7_10/work/experiments/A17').iterdir() if f.name in ['round2','round3'] and f.is_symlink()}
prev={line[66:]:line[:64] for line in next(Path('experiments/A17/batch7_09').glob('file*sha256')).read_text().splitlines()}
summary['scratch_different_from_prior']=[p for p,v in out.items() if prev.get(p)!=v['sha256']]
summary['scratch']=out
print(json.dumps(summary,ensure_ascii=False,indent=2))
