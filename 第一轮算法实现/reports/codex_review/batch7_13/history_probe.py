import json,sys
from pathlib import Path
sys.path.insert(0,'.')
from tests.integration.a18_acceptance.batch6 import _probe_known_defects
root=Path.cwd()
data=json.loads(Path('tests/fixtures/acceptance/batch6/expected.v1.json').read_text())
defects,_=_probe_known_defects(root,data)
print(json.dumps([{k:v for k,v in d.items() if k in ['defect_id','id','source_lines','actual','status','first_bilateral_groups','after_revision_bilateral_groups','a15_new_match','rejected_reasons','missing_leaf_fields']} for d in defects],indent=2))
