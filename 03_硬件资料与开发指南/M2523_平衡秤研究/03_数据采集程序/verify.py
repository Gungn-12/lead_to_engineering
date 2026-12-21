"""Cross-check the saved CSV against notifications and audit the inventory."""
import json,csv,hashlib
from analysis import out, folder, info
from collections import Counter,defaultdict
raw=(folder/'events.jsonl').read_bytes()
events=[json.loads(line) for line in raw.splitlines()]
summary=json.loads((out/'summary.json').read_text())
assert hashlib.sha256(raw).hexdigest()==summary['source_sha256']
packets=[(e,e['hex'][i:i+38])for e in events if e['event']=='data' for i in range(0,len(e['hex']),38)]
rows=list(csv.DictReader((out/'frames.csv').open(encoding='utf-8-sig')))
assert len(rows)==len(packets)==summary['total']
for i,(r,(e,h)) in enumerate(zip(rows,packets),1):
    assert int(r['frame_index'])==i
    b=bytes([2,17])+int(r['device_ms']).to_bytes(4,'big')+b''.join((int(r[f'S{j}'])&0xffffff).to_bytes(3,'big') for j in range(1,5))+bytes([int(r['status'])])
    assert b.hex().upper()==h==r['raw_hex']
    assert r['condition']==e['condition'] and float(r['host_s'])==e['t'] and int(r['segment'])==e['segment']
gatt=json.loads((info/'gatt.json').read_text())
segments={e['segment'] for e in events if e['event']=='connected'}
for s in sorted(segments):
    seg=[e for e in gatt if e['segment']==s]
    chars={e['key'] for e in seg if e['event']=='characteristic'}
    readable={e['key'] for e in seg if e['event']=='characteristic' and e['props']&2}
    success={e['key'] for e in seg if e['event']=='read' and not e['error']}
    desc={(e['key'],v) for e in seg if e['event']=='descriptors' for v in e['uuids']}
    seen={(e['key'],e['uuid'])for e in seg if e['event']=='descriptor' and not e['error']}
    print('segment',s,'characteristics',len(chars),'read',len(success),'descriptors',len(seen),'missing',readable-success,desc-seen)
    if s==1:assert readable==success and desc==seen and len(chars)==14
assert all(e['hex'] in ('0200','0300') for e in events if e['event']=='write')
print('Verified',len(rows),'frames',summary['source_sha256'])
print('status',summary['status'],'responses',Counter(e['hex'] for e in events if e['event']=='response'))
print('isolated / followed by long interval',sum(bool(r['isolated_step']) for r in rows),sum(bool(r['isolated_step']) and float(n['dt_ms'] or 0)>156 for r,n in zip(rows,rows[1:])))
