from pathlib import Path
import json,re,hashlib
r=Path(__file__).resolve().parent
d=Path('experiments/A09/batch7_15')
read=lambda f:json.loads(f.read_text())
summary=read(d/'result_for_codex.json')
cmds=read(d/'commands.json')['commands']
actual=read(r/'delivered.json')
base=read(r/'initial.json')
for row in cmds:
    assert Path(row['cwd'])==Path.cwd()
    for key in ['stdout','stderr','exit_code_path']:
        if row[key]:assert Path(row[key]).is_file()
    if row['exit_code_path']:
        assert row['exit_code']==int(Path(row['exit_code_path']).read_text())
for row in summary['changed_files']:
    if 'sha256_before' in row:
        assert row['sha256_after']==actual[row['path']] and row['sha256_before']==base[row['path']]
for key,v in summary['evidence'].items():assert Path(v).exists(),key
copies=[p for group in ['before','after'] for p in (d/group).glob('*') if p.is_file()]
assert all(p.read_bytes()==(d/p.name).read_bytes() for p in copies)
ledger=actual['smartmuscle/repetitions/ledger.py']
report=Path('reports/handoff/A09_交接报告.md')
texts=[d/'README.md',r/'A09_交接报告.added.md']
notes={f.name:[{'digest':s,'length':len(s),'matches':s==ledger} for s in re.findall('1ab5e[0-9a-f]+',f.read_text())] for f in texts}
old_tests=[s for s in base if s.startswith('tests/unit/A09/') and s.endswith('.py')]
print(json.dumps(dict(raw_copies=len(copies),command_codes={x['id']:x['exit_code'] for x in cmds},
    evidence_links=len(summary['evidence']),text_hashes=notes,actual=ledger,
    all_old_A09_files=len(old_tests),old_A09_prefixes_changed=[s for s in old_tests if not Path(s).read_bytes().startswith((r/'tmp/initial'/s).read_bytes())]),ensure_ascii=False,indent=2))
