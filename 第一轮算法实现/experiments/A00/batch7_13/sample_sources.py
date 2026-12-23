#!/usr/bin/env python3
"""Read live source bytes and record the exact A11 aggregate algorithm and 4 role trees."""
from __future__ import annotations
import hashlib, json, sys
from datetime import datetime
from pathlib import Path
D=Path(__file__).resolve().parent; E=D.parents[2]
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def agg(entries):
    # entries are (relative POSIX path, sha256); sorted by POSIX path; two spaces; LF; no trailing newline
    return hashlib.sha256('\n'.join(f'{h}  {p}' for p,h in sorted((p,h) for p,h in entries)).encode()).hexdigest()
def phase_snapshot():
    files=sorted(p.relative_to(E).as_posix() for p in (E/'smartmuscle/phase').rglob('*')
                 if p.is_file() and '__pycache__' not in p.parts)
    entries=[(p,sha(E/p)) for p in files]
    return {'file_count':len(files),'files':[{'path':p,'sha256':h,'size':(E/p).stat().st_size} for p,h in entries],
            'aggregate':agg(entries),'aggregate_algorithm':{
              'line_format':'<file_sha256>  <relative_path> (two spaces)','line_separator':'LF','trailing_newline':False,
              'sort':'POSIX relative path ascending (Unicode codepoint)',
              'digest':'SHA-256 of UTF-8 bytes of joined lines','file_selection':'all regular files recursively under smartmuscle/phase, excluding __pycache__'}}
def roles_snapshot():
    snap=json.loads((E/'experiments/A11/batch7_11/upstream_snapshot.json').read_text())
    out={}
    for role in ('A09','A10','A11','A13'):
        r=snap['roles'][role]
        actual=[]
        for f in r['files']:
            p=E/f['path']; actual_h=sha(p) if p.is_file() else None
            actual.append((f['path'],actual_h,f.get('sha256'),actual_h==f.get('sha256'),p.stat().st_size if p.is_file() else None))
        ac=agg([(p,h) for p,h,_,_,_ in actual if h is not None])
        root=E/r['root']
        extra=sorted(p.relative_to(E).as_posix() for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.relative_to(E).as_posix() not in {x['path'] for x in r['files']})
        out[role]={'version':r['version'],'file_count':len(r['files']),'recorded_tree':r['tree_sha256'],'actual_tree':ac,
                   'matches_recorded_tree':ac==r['tree_sha256'],'all_recorded_file_sha_match':all(x[3] for x in actual),
                   'files':[{'path':p,'recorded_sha256':rh,'actual_sha256':h,'matches':m,'size':sz} for p,h,rh,m,sz in actual],
                   'extra_current_files_not_in_snapshot':extra}
    return {'scope_source':'experiments/A11/batch7_11/upstream_snapshot.json roles A09,A10,A11,A13',
            'roles':out,'a03_in_this_scope':False,
            'note':'actual_tree is recomputed from freshly read files; recorded_sha256/tree are comparison-only. A03 is not in the A11 receipt scope.'}
def main():
    kind=sys.argv[1] if len(sys.argv)>1 else 'start'
    out={'schema_version':'a00.batch7_13.source_sample.v1','kind':kind,'sampled_at':datetime.now().astimezone().isoformat(timespec='seconds'),
         'cwd':str(E),'phase':phase_snapshot(),'upstream_roles':roles_snapshot()}
    (D/(kind+'.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'kind':kind,'sampled_at':out['sampled_at'],'phase':out['phase']['aggregate'],'phase_n':out['phase']['file_count'],
         'roles':{k:(v['file_count'],v['actual_tree'],v['matches_recorded_tree'],v['all_recorded_file_sha_match'],len(v['extra_current_files_not_in_snapshot'])) for k,v in out['upstream_roles']['roles'].items()}},ensure_ascii=False))
if __name__=='__main__': main()
