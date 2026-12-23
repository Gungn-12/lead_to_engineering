#!/usr/bin/env python3
from pathlib import Path
import json
D=Path(__file__).resolve().parent
v9=json.loads((D/'verify09_after.json').read_text())
expected={'half_offline','half_chunks','nonfinite_offline','nonfinite_chunks','right_nan_offline','right_nan_chunks'}
assert set(v9['synthetic_A00_rejected'])==expected and all(v9['synthetic_A00_rejected'][k] is True for k in expected)
v10=json.loads((D/'verify10_after.json').read_text())
assert v10['advisories']['A00.channel_named'] is True
out={'verify09_synthetic_A00_rejected':v9['synthetic_A00_rejected'],'verify10_A00.channel_named':v10['advisories']['A00.channel_named'],'all_expected':True}
(D/'review_fields_assertions.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
print(json.dumps(out))
