"""Record the workspace outside this review. Do not follow symlinks."""
from pathlib import Path
import sys, os, hashlib, json, datetime
r=Path(__file__).resolve().parent
rel=r.relative_to(Path.cwd())
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def inventory():
    for folder,dirs,files in os.walk('.'):
        p=Path(folder)
        for name in dirs.copy():
            f=p/name
            if f==rel: dirs.remove(name)
            elif f.is_symlink(): dirs.remove(name); files.append(name)
        for name in files:
            f=p/name
            yield str(f), 'link:'+os.readlink(f) if f.is_symlink() else sha(f)
label=sys.argv[1]
files=dict(inventory())
with (r/(label+'.json')).open('x') as out:
    json.dump(files,out,sort_keys=True,ensure_ascii=False,indent=1)
print(datetime.datetime.now().astimezone().isoformat(),len(files))
if label=='initial':
    for s in files:
        if s.startswith('tests/unit/A09/') or s in ('smartmuscle/repetitions/ledger.py','docs/modules/A09.md','reports/handoff/A09_交接报告.md'):
            f=Path(s)
            dest=r/'tmp'/'initial'/f
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(f.read_bytes())
            assert sha(dest)==files[s]
else:
    old=json.loads((r/(sys.argv[2]+'.json')).read_text())
    print('changed',[s for s in old if s in files and old[s]!=files[s]])
    print('removed',sorted(old.keys()-files.keys()))
    print('added',sorted(files.keys()-old.keys()))
