"""Wait for a recorder timestamp, surfacing disruptions immediately."""
import time,json,sys
from pathlib import Path
p=sorted((Path(__file__).resolve().parents[1]/'04_原始实验数据').glob('20*/events.jsonl'))[-1]
limit=float(sys.argv[1])
while True:
    with p.open('rb') as f:
        f.seek(max(0,p.stat().st_size-4096))
        e=json.loads(f.read().splitlines()[-1])
    if e['t']>=limit or time.time()-e['unix']>8 or e['event']=='disconnected':
        print(e['event'],round(e['t'],2),e["segment"],e["condition"]);break
    time.sleep(min(2,max(.1,limit-e['t'])))
