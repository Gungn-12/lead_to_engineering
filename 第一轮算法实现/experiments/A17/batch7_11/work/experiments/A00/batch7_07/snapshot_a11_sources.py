#!/usr/bin/env python3
from __future__ import annotations
import hashlib,json
from pathlib import Path
E=Path(__file__).resolve().parents[3]
D=Path(__file__).resolve().parent
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
reviewed={}
for line in (E/'reports/codex_review/batch7_07/reviewed.sha256').read_text().splitlines():
    if 'smartmuscle/phase/' in line:
        h,p=line.split(None,1); reviewed[p.strip()]=h
now={str(p.relative_to(E)):sha(p) for p in sorted((E/'smartmuscle/phase').glob('*.py'))}
def tree(d):
    text='\n'.join(f'{k}  {v}' for k,v in sorted(d.items()))+'\n'
    return hashlib.sha256(text.encode()).hexdigest()
out={'schema_version':'a00.batch7_07.a11_source_snapshot.v1',
 'start_baseline':'reports/codex_review/batch7_07/reviewed.sha256 (review baseline; captured before A11 parallel repair)',
 'start_hashes':reviewed,'delivery_source_hashes':now,
 'changed':sorted(k for k in reviewed if now.get(k)!=reviewed[k]),
 'added':sorted(set(now)-set(reviewed)),'removed':sorted(set(reviewed)-set(now)),
 'start_tree_digest':tree(reviewed),'delivery_tree_digest':tree(now),
 'note':'A11 changed resolver.py/types.py and added nextrep.py after the review baseline; current version A11-B7-R1. Single/chunks/100 and after verify were rerun after the observed change.'}
(D/'a11_source_snapshot_compare.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
print(out['changed'],out['added'],out['start_tree_digest'],out['delivery_tree_digest'])
