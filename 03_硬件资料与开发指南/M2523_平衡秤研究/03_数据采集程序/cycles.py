"""Run controlled stop, disconnect, scan, reconnect and resume cycles after main tests."""
import json,time,sys,os
from pathlib import Path
p=sorted((Path(__file__).resolve().parents[1]/'04_原始实验数据').glob('20*/events.jsonl'))[-1]
def change(s):
    q=p.parent/'control.tmp'
    q.write_text(s+'\n');q.replace(q.with_name('control'))
def tail():
    with p.open('rb') as f:
        f.seek(max(0,p.stat().st_size-6000))
        return [json.loads(l) for l in f.read().splitlines()[1:] if l.endswith(b'}')]
if __name__=='__main__':
    count=int(sys.argv[1])
    for i in range(count):
        prior=tail()
        assert time.time()-prior[-1]['unix']<4 and prior[-1]['segment'] and any(x['event']=='data' for x in prior)
        s=prior[-1]['segment']
        print('cycle',i+1,'from',s,flush=True)
        change('CYCLE')
        start=time.monotonic()
        while time.monotonic()-start<40:
            time.sleep(.5)
            ev=tail()
            if any(x['event']=='disconnected' and x['segment']==s for x in ev):
                change('E06_'+str(i+1))
            if len([x for x in ev if x['event']=='data' and x['segment']>s])>=17:
                change('E06_'+str(i+1));print('resumed',ev[-1]['segment'],flush=True);break
        else:raise SystemExit('Check device wakefulness and connection')
        time.sleep(1)
