# Run from E, using only synthetic test fixtures.
from pathlib import Path
import sys,json
sys.path[:0]=[str(Path.cwd()),'tests/unit/A16','tests/unit/A11']
import test_a16_review as t
out={}
for case in ('control','load','time','unit','duplicate'):
    prompt=t._prompt()
    post=t._post()
    if case=='load':
        for rep in prompt['pre_reps']:rep['conditions']['load_kg']=99
    if case=='time':
        for i,rep in enumerate(post):rep['available_at_ms']=8500+i*1000
    if case=='unit':
        for rep in post:rep['metrics']['trunk_lean_back_deg'].update(value=0.4,unit='rad')
    if case=='duplicate':post[1]=post[0]
    x=t.review_response(prompt,post)
    out[case]=dict(status=x.status,improved=x.improved,reasons=x.reasons,changes=x.changes)
print(json.dumps(out,indent=2))
