from pathlib import Path
import hashlib,json
r=Path(__file__).resolve().parent
root=Path.cwd()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
files=[]
for name in ['smartmuscle','tests','configs','deployment','contracts','evaluation','00_任务管理']:
 files.extend(p for p in Path(name).rglob('*') if p.is_file() and not p.name.startswith('.') and p.suffix!='.pyc')
files.extend(Path(p) for p in ['pyproject.toml','experiments/A00/batch7_retry1_freeze/freeze_manifest.json','experiments/A17/round3/round3_inputs.v1.json','experiments/A11/batch7_01/upstream_snapshot.json','experiments/A18/batch7_retry1/test_summary.json'])
files.extend(Path('reports/handoff').glob('A*_交接报告.md'))
mirror=r/'check'/root.name
diff=[str(p) for p in files if sha(p)!=sha(mirror/p)]
previous=json.loads(Path('experiments/A11/batch7_11/upstream_snapshot.json').read_text())['roles']
changed={k:[o['path'] for o in v['files'] if sha(Path(o['path']))!=o['sha256']] for k,v in previous.items()}
print(json.dumps(dict(n_files=len(files),mirror_diff=diff,changed_since_A11=changed),ensure_ascii=False,indent=2))
(r/'reviewed.sha256').write_text(''.join(f'{sha(p)}  {p}\n' for p in sorted(files)))
