from pathlib import Path
import json,hashlib,re
r=Path(__file__).resolve().parent
base=r.parent/'batch7_15'
d=Path('experiments/A09/batch7_15')
def load(p):return json.loads(p.read_text())
def manifest(f):
    out={}
    for line in f.read_text().splitlines():
        s,p=re.fullmatch(r'([0-9A-Fa-f]{64}) [ *](.+)',line).groups()
        assert p not in out and Path(p).resolve().is_relative_to(Path.cwd()) and not Path(p).is_absolute()
        out[p]=s.lower()
    return out
initial,live=map(load,(r/'initial.json',r/'delivered.json'))
prev=manifest(base/'reviewed.sha256')
assert len(prev)==598 and all(initial[k]==v for k,v in prev.items())
new=manifest(d/'file_manifest.sha256')
changed=sorted(k for k in initial if live.get(k)!=initial[k])
added=sorted(live.keys()-initial.keys())
added_external=[k for k in added if not k.startswith(str(d)+'/')]
missing=sorted(k for k in (added+changed) if k not in new and k!=str(d/'file_manifest.sha256') and 'tmp' not in Path(k).parts)
reviewed=set(prev)|set(added_external)
(r/'reviewed.sha256').write_text(''.join(f'{live[k]}  {k}\n' for k in sorted(reviewed) if k in live))
prefix={}
for k in changed:
    p=r/'tmp/initial'/k
    if p.is_file():
        b=p.read_bytes()
        prefix[k]=Path(k).read_bytes().startswith(b)
        if prefix[k] and k.endswith('.md'):
            (r/(Path(k).stem+'.added.md')).write_bytes(Path(k).read_bytes()[len(b):])
mismatch=[k for k,v in new.items() if live.get(k)!=v]
out=dict(entries=len(new),mismatch=mismatch,not_listed=missing,added_external=added_external,
         changed=changed,removed=sorted(initial.keys()-live.keys()),
         prior_changed=[k for k in prev if live.get(k)!=prev[k]],prior_count=len(prev),
         reviewed=len(reviewed),prefix=prefix,ledger=live['smartmuscle/repetitions/ledger.py'],state=live['smartmuscle/coordination/state.py'])
for label,s in [('before',initial),('after',live)]:
    path=d/f'source_sha_{label}.json'
    if path.exists():
        items=load(path)['files']
        out[label]=dict(n=len(items),mismatch=[k for k,v in items.items() if v['sha256']!=s.get(k)])
print(json.dumps(out,ensure_ascii=False,indent=2))
