import pathlib as p,shutil,json
P=p.Path
e=P.cwd()
r=P(__file__).resolve().parent
m=r/'check'
dest=m/e.name
shutil.copytree(e,dest,symlinks=True,ignore=lambda folder, names: ({'work','05_训练数据与评估'} if P(folder) in (e/'experiments/A17/batch7_10',e/'experiments/A17/batch7_11') else set()) | shutil.ignore_patterns('codex_review','tmp','.ruff_cache','.mypy_cache','__pycache__','.DS_Store')(folder,names))
for f in dest.rglob('*'):
    if f.is_symlink():
        orig=f.resolve()
        new=dest/orig.relative_to(e)
        f.unlink()
        f.symlink_to(new)
files={P(i['path']) for i in json.load(open('tests/fixtures/acceptance/expected/baseline_golden.v1.json'))['inputs'].values()}
files.update(P('工程文档/1. 软件部分/SmartMuscle-source/assets/studio')/i for i in ['index.src.html','transport.js','advice.js','filters.js','engine.js','camera.js','smartmuscle-protocol.js'])
def copyitem(path):
    src=e.parent/path
    to=m/path
    if path in files: shutil.copyfile(src,to)
    elif any(path in i.parents for i in files):
        to.mkdir()
        for child in src.iterdir(): copyitem(path/child.name)
    else: to.symlink_to(src)
for root in {P(f.parts[0]) for f in files}: copyitem(root)
shutil.copytree(r.parent/'batch7_01',dest/'reports/codex_review/batch7_01')
shutil.copytree(r.parent/'batch7_02',dest/'reports/codex_review/batch7_02')
shutil.copytree(r.parent/'batch7_03',dest/'reports/codex_review/batch7_03')
shutil.copytree(r.parent/'batch7_04',dest/'reports/codex_review/batch7_04')
shutil.copytree(r.parent/'batch7_06',dest/'reports/codex_review/batch7_06')
shutil.copytree(r.parent/'batch7_07',dest/'reports/codex_review/batch7_07')
shutil.copytree(r.parent/'batch7_08',dest/'reports/codex_review/batch7_08')
shutil.copytree(r.parent/'batch7_09',dest/'reports/codex_review/batch7_09')

shutil.copytree(r.parent/'batch7_10',dest/'reports/codex_review/batch7_10')

shutil.copytree(r.parent/'batch7_11',dest/'reports/codex_review/batch7_11')

shutil.copytree(r.parent/'batch7_12',dest/'reports/codex_review/batch7_12')
shutil.copytree(r.parent/'batch7_13',dest/'reports/codex_review/batch7_13')
shutil.copytree(r.parent/'batch7_14',dest/'reports/codex_review/batch7_14')
