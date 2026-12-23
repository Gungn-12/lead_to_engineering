"""Create a disposable local copy for the two pytest runs. From E only."""
import os,json,hashlib,shutil
from pathlib import Path
e=Path.cwd()
r=Path(__file__).resolve().parent
assert r==e/'reports/codex_review/batch7_16'
m=r/'check'
dest=m/e.name
assert not m.exists()
def ignore(folder,names):
    omit={'tmp','.ruff_cache','.mypy_cache','__pycache__','.DS_Store','.pytest_cache'}
    if Path(folder)==r.parent:omit|={r.name,'repair15_status'}
    if Path(folder) in [e/'experiments/A17'/f'batch7_{i}' for i in (10,11)]:
        omit|={'work','05_训练数据与评估'}
    return omit.intersection(names)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
shutil.copytree(e,dest,symlinks=True,ignore=ignore)
links={}
for f in dest.rglob('*'):
    if f.is_symlink():
        src=e/f.relative_to(dest)
        intended=dest/src.resolve(strict=True).relative_to(e)
        f.unlink()
        f.symlink_to(os.path.relpath(intended,f.parent))
        links[str(f.relative_to(dest))]=str(intended.relative_to(dest))
assets=Path('工程文档/1. 软件部分/SmartMuscle-source/assets/studio')
for path in (Path('05_训练数据与评估/五动作成品数据与评估'),Path('06_算法研究与复算'),assets):
    shutil.copytree(e.parent/path,m/path,symlinks=True)
for f in m.rglob('*'):
    if f.is_symlink():assert f.resolve(strict=True).is_relative_to(m),f
live=json.loads((r/'delivered.json').read_text())
diff=[]
n=0
for p in dest.rglob('*'):
    if p.is_symlink() or not p.is_file():continue
    n+=1
    k=str(p.relative_to(dest))
    if sha(p)!=live.get(k):diff.append(k)
required=[x[66:] for x in (r/'reviewed.sha256').read_text().splitlines()]
for k in required:
    assert sha(dest/k)==sha(e/k)==live[k],k
for f in ('batch7_14/pair.py','batch7_14/verify.py','batch7_15/extra.py','batch7_15/verify.py'):
    assert (dest/'reports/codex_review'/f).is_file()
print(json.dumps(dict(copied_verified=n,reviewed=len(required),diff=diff,links=links,
                       local_only=True,filter_js=sha(e.parent/assets/'filters.js')),indent=2,ensure_ascii=False))
assert not diff
