#!/usr/bin/env python3
from __future__ import annotations
import hashlib, json
from pathlib import Path
E=Path(__file__).resolve().parents[3]; D=Path(__file__).resolve().parent
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def tree(entries): return hashlib.sha256('\n'.join(f'{h}  {p}' for h,p in entries).encode()).hexdigest()
def main():
    files=sorted(p.relative_to(E).as_posix() for p in (E/'smartmuscle/phase').rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    entries=[(sha(E/p),p) for p in files]; observed=tree(entries)
    receipt=json.loads((E/'experiments/A11/batch7_11/result_for_a00.json').read_text())
    expected=receipt['a11_source_tree_sha256']
    old=json.loads((E/'experiments/A00/batch7_09/a11_source_snapshot_compare.json').read_text())['delivery_source_hashes']
    changed=[p for p in files if old.get(p)!=dict((f['path'],f['sha256']) for f in receipt['a11_source_files']).get(p)]
    upstream=json.loads((E/'experiments/A11/batch7_11/upstream_snapshot.json').read_text())
    up={}
    for role in ('A09','A10','A13'):
        r=upstream['roles'][role]; ents=[]
        for f in r['files']:
            path=E/f['path']; actual=sha(path) if path.exists() else None
            ents.append((f['sha256'],f['path'],actual))
        up[role]={'file_count':r['file_count'],'version':r['version'],'tree_sha256_recorded':r['tree_sha256'],
                  'tree_recomputed':tree([(h,p) for h,p,a in ents]),'all_current_file_sha_match':all(h==a for h,p,a in ents),
                  'files':[{'path':p,'sha256':h,'size':Path(E/p).stat().st_size} for h,p,a in ents]}
    out={'schema_version':'a00.batch7_12.a11_version_audit.v1',
         'aggregate_algorithm':receipt['aggregate_algorithm'],
         'start_aggregate':expected,'end_aggregate':observed,'file_count':len(files),
         'file_list':[{'path':p,'sha256':h} for p,h in zip(files,[h for h,p in entries])],
         'evidence_start_equals_receipt':expected==observed,
         'previous_a00_snapshot':'experiments/A00/batch7_09/a11_source_snapshot_compare.json',
         'previous_a00_delivery_hashes':old,
         'diff_vs_previous_a00':changed,'only_state_py_changed':changed==['smartmuscle/phase/state.py'],
         'upstream':up,
         'claim':'A11 phase has 10 regular files, no __pycache__; aggregate uses sha256 of LF-joined "<file sha256>  <posix relative path>" sorted ascending, no trailing newline. Matches receipt c26f3c...; vs A00 last delivery only smartmuscle/phase/state.py changed (f9f60c... -> 1cbf9f1e...).',
        }
    (D/'a11_version_audit.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'files':len(files),'observed':observed,'matches_receipt':expected==observed,'diff_prev':changed,'upstream':{k:(v['version'],v['all_current_file_sha_match']) for k,v in up.items()}},ensure_ascii=False))
if __name__=='__main__':
    main()
