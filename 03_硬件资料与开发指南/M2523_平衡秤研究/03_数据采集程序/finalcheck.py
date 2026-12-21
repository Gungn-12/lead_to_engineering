from analysis import folder,out,info
from pathlib import Path
import csv,json
import numpy as np
def read(file):
    return list(csv.DictReader(file.open(encoding='utf-8-sig')))
r=read(out/'frames.csv')
c=read(out/'corners.csv')
a=read(out/'steps.csv')
assert len(c)==20 and len(a)==10
assert all(e['exclude_reason'] for e in r if e['condition']=='E04')
assert all(not e['exclude_reason'] for e in r if e['condition']=='E04_retry')
assert len({e['position'] for e in c})==4
assert all(int(t['frame_index']) in range(1,len(r)+1) for t in read(out/'isolated_steps.csv'))
for e in read(out/'connection_tests.csv'):print(e['segment'],e['notifications'],e['end_state'])
s=json.loads((out/'summary.json').read_text())
print('main',s['timing']['1_ALL'])
print('RSSI',s['rssi_dBm'])
print('events',s['events'])
print('inventory read failures',sum(bool(e['error']) for e in read(info/'read_history.csv')))
print('Archive counts validated')
