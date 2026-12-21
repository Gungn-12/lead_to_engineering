"""Connection lifecycle and acknowledgement timings in the host monotonic clock."""
from analysis import folder, out, table, save, stat
import json
events=[json.loads(l)for l in (folder/'events.jsonl').read_text().splitlines()]
pairs=[];last=None
def delay(a,b):
    return round(1000*(b-a),3) if a is not None and b is not None else None
for i in sorted({e['segment'] for e in events if e['segment']}):
    ev=[e for e in events if e['segment']==i]
    def when(k,hexval=None):
        return next((e['t'] for e in ev if e['event']==k and (hexval is None or e.get('hex')==hexval)),None)
    start=when('connect');ready=when('connected');notify=when('notify');send=when('write','0200');first=when('data')
    stop=when('write','0300');ack=when('response','030100');end=when('disconnected')
    if end is not None:
        ack=next((e['t'] for e in reversed(ev) if e['event']=='response' and e['hex']=='030100'),None)
        stop=next((e['t'] for e in reversed(ev) if e['event']=='write' and e['hex']=='0300'),None)
    state=next((e['state'] for e in ev if e['event']=='disconnected'),'')
    data=[e['t'] for e in ev if e['event']=='data']
    pairs.append(dict(segment=i,requested_s=start,connected_s=ready,first_frame_s=first,notifications=len(data),
        prev_disconnected_to_request_ms=delay(last,start),connect_to_connected_ms=delay(start,ready),
        connected_to_notify_ms=delay(ready,notify),start_to_first_ms=delay(send,first),
        prev_disconnected_to_first_ms=delay(last,first),stop_to_ack_ms=delay(stop,ack),
        stop_ack_to_disconnected_ms=delay(ack,end),end_state=state))
    if end is not None and ready is not None:last=end
table(out/'connection_tests.csv',pairs)
for r in pairs:
    print(r['segment'],r['notifications'],r['connect_to_connected_ms'],r['prev_disconnected_to_first_ms'],r['stop_to_ack_ms'],r['end_state'])

controls=[]
for j,e in enumerate(events):
    if e['event']!='write':continue
    following=[]
    for r in events[j+1:]:
        if r['event'] in ('write','disconnected'):break
        following.append(r)
    reply=next((r for r in following if r['event']=='response'),{})
    first=next((r for r in following if r['event']=='data'),{})
    controls.append(dict(segment=e['segment'],command=e['hex'],host_s=e['t'],condition=e['condition'],response=reply.get('hex',''),response_ms=delay(e['t'],reply.get('t')),start_to_data_ms=delay(e['t'],first.get('t')) if e['hex']=='0200' else None))
table(out/'control_tests.csv',controls)
