"""Audit only, from E. Verify only manifests confined to the work tree."""
import re,sys,json,hashlib,difflib
from pathlib import Path
r=Path(__file__).resolve().parent
old=r.parent/'batch7_16'
def load(p):return json.loads(p.read_text())
def entries(path):
    out={}
    for line in path.read_text().splitlines():
        digest,k=re.fullmatch(r'([0-9a-fA-F]{64}) [ *](.+)',line).groups()
        assert k not in out and not Path(k).is_absolute() and Path(k).resolve().is_relative_to(Path.cwd())
        out[k]=digest.lower()
    return out
prev=entries(old/'reviewed.sha256')
start=load(r/'initial.json')
end=load(r/'delivered.json')
assert all(start[k]==v for k,v in prev.items())
changed=sorted(k for k in start if start[k]!=end.get(k))
added=sorted(end.keys()-start.keys())
def source(k):return not k.startswith('experiments/')
new=[k for k in added if source(k)]
reviewed=sorted(set(prev)|set(new)|set(changed))
(r/'reviewed.sha256').write_text(''.join(f'{end[k]}  {k}\n' for k in reviewed if k in end))
out=dict(prior=len(prev),reviewed=len(reviewed),removed=sorted(start.keys()-end.keys()),changed=changed,
         new=new,nonproject_added=[k for k in added if not source(k) and not re.match('experiments/(A00|A09|A15)/batch7_16/',k)],
         old_test_changes=[k for k in changed if k.startswith('tests/')],roles={},prefix={})
folder=r/'diff'
folder.mkdir(exist_ok=True)
for k in changed+new:
    a=r/'tmp/initial'/k
    b=Path(k)
    if not b.is_file():continue
    if a.is_file():out['prefix'][k]=b.read_bytes().startswith(a.read_bytes())
    if b.suffix in ['.md','.py'] and (a.is_file() or k in new):
        d=folder/(k.replace('/','_')+'.diff')
        d.write_text(''.join(difflib.unified_diff(a.read_text().splitlines(True) if a.is_file() else [],b.read_text().splitlines(True),fromfile='old/'+k,tofile='new/'+k)))
listed=set()
for role in ('A00','A09','A15'):
    root=Path('experiments')/role/'batch7_16'
    m=root/'file_manifest.sha256'
    q=entries(m)
    summary=load(root/'result_for_codex.json')
    out['roles'][role]=dict(entries=len(q),mismatches=[k for k,h in q.items() if end.get(k)!=h],
      not_listed=sorted(str(f) for f in root.rglob('*') if f.is_file() and 'tmp' not in f.parts and f!=m and str(f) not in q),
      external=sorted(k for k in q if not k.startswith(str(root)+'/')),
      fields_missing=sorted(set('role batch status passed failed blocked uncovered evidence commands next_owner'.split())-summary.keys()),
      status=summary.get('status'),handoff_append=out['prefix'].get('reports/handoff/'+role+'_交接报告.md'))
    listed.update(q)
out['source_unlisted']=sorted(set(changed+new)-listed)
print(json.dumps(out,ensure_ascii=False,indent=2))
