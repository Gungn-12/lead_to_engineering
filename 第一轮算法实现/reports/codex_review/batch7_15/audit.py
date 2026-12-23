from pathlib import Path
import json,hashlib,xml.etree.ElementTree as ET
from collections import Counter
R=Path(__file__).resolve().parent
O=R.parent/'batch7_14'
def read(p):return json.loads(p.read_text())
def digest(b):return hashlib.sha256(b).hexdigest()
def sha(p):return digest(p.read_bytes())
def manifest(p):return {s[66:]:s[:64] for s in p.read_text().splitlines()}
def tests(root,name='full.xml'):
 return {x.get('classname')+'::'+x.get('name'):('fail' if x.find('failure') is not None else 'error' if x.find('error') is not None else 'skip' if x.find('skipped') is not None else 'pass') for x in ET.parse(root/name).iter('testcase')}
def errors(r):return sorted(l for l in (r/'pytest.log').read_text().splitlines() if l.startswith('E '))
prev,now=[manifest(r/'reviewed.sha256') for r in (O,R)]
a,b=tests(O),tests(R)
out=dict(added_files=sorted(now.keys()-prev.keys()),removed_files=sorted(prev.keys()-now.keys()),changed=sorted(k for k in prev.keys()&now.keys() if prev[k]!=now[k]),test_outcomes=Counter(b.values()),added=Counter(k.split('::')[0] for k in b.keys()-a.keys()),removed=sorted(a.keys()-b.keys()),new_nonpass=[k for k in b.keys()-a.keys() if b[k]!='pass'],changed_status=[k for k in a.keys()&b.keys() if a[k]!=b[k]],failures=sorted(k for k,v in b.items() if v=='fail'),error_lines_same=errors(O)==errors(R),target=Counter(k.split('.')[2] for k in tests(R,'target.xml')),anchor_same=(R/'anchor.log').read_bytes()==(O/'anchor.log').read_bytes(),history_same=read(R/'history.json')==read(O/'history.json'))
out['checks']={i:sum(read(R/f'v{i:02d}.json')['checks'].values()) for i in range(9,15)}
out['artifacts']={}
for k in ['A09','A15']:
 base=Path('experiments')/k/'batch7_14'
 path=base/'file_manifest.sha256'
 m=manifest(path)
 actual={str(p) for p in base.rglob('*') if p.is_file() and 'tmp' not in p.parts and p!=path}
 def snap(t):
  if k=='A09':return {f:v['sha256'] for f,v in read(base/f'source_sha_{t}.json')['files'].items()}
  return read(base/f'input_sha256_{t}.json')['sha256']
 start,end=snap('before'),snap('after')
 h='reports/handoff/'+k+'_交接报告.md'
 def prefix(f):
  bb=Path(f).read_bytes()
  return any(digest(bb[:i])==prev[f] for i in range(len(bb)-1,0,-1) if bb[i-1]==10 and (bb[i:i+1]==b'#' or bb[i:i+1]==b'\n' or bb[i:i+3]==b'---'))
 out['artifacts'][k]=dict(entries=len(m),not_listed=sorted(actual-m.keys()),mismatches=[p for p in m if sha(Path(p))!=m[p]],prior_handoff_preserved=prefix(h),start_diff_from_codex=[x for x in start if x in prev and start[x]!=prev[x]],end_diff_from_current=[x for x in end if not Path(x).exists() or end[x]!=sha(Path(x))],verify_equal=read(R/'v14.json')==read(base/('verify_after.stdout.json' if k=='A09' else 'after_R_verify.stdout.txt')),pair_equal=read(R/'pair.json')==read(base/('pair_after.stdout.json' if k=='A09' else 'after_R_pair.stdout.txt')))
out['prior_A09_tests_preserved']=prefix('tests/unit/A09/test_pairing_revision.py')
out['extra_failures']=Counter(x['case'] for x in read(R/'extra.json')['rows'] if not x['ok'])
print(json.dumps(out,ensure_ascii=False,indent=2))
