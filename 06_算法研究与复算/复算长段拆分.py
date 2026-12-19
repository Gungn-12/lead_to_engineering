"""用原按人留一预测作离线二次分析。仅依赖 Python 3 标准库。可传入原「评估」目录。"""
import csv
import sys
from pathlib import Path
from collections import Counter, defaultdict

src = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'05_训练数据与评估/五动作成品数据与评估/评估'
def read(file):
    with (src/file).open(encoding='utf-8-sig') as f:
        yield from csv.DictReader(f)

tri = 'EMG+IMU+FLEX'
pred = defaultdict(lambda: defaultdict(list))
ref = defaultdict(list)
for r in read('事件匹配明细.csv'):
    key = r['subject'], r['exercise']
    mode = r['mode']
    if r['pred_on_ms']:
        pred[key][mode].append((int(r['pred_on_ms']), int(r['pred_off_ms'])))
    if mode == tri and r['ref_on_ms']:
        ref[key].append((int(r['ref_on_ms']), int(r['ref_off_ms'])))

def split(main, helpers):
    # 在主检测段内找其他检测器给出的完整间歇。两侧各至少留出原检测器规定的 500 ms。
    gaps = sorted((t,u) for seq in helpers for (_,t),(u,_) in zip(seq,seq[1:]) if t<u)
    result = []
    for a,b in main:
        for t,u in gaps:
            if a+500 <= t < u <= b-500:
                result.append((a,t))
                a = u
        result.append((a,b))
    return result

def score(truth, out):
    pairs = sorted((abs(a-c),i,j) for i,(a,_) in enumerate(truth)
                   for j,(c,_) in enumerate(out) if abs(a-c)<=500)
    seen, used = set(), set()
    errors = []
    for _,i,j in pairs:
        if i not in seen and j not in used:
            seen.add(i)
            used.add(j)
            errors.append(abs(truth[i][1]-out[j][1]))
    return Counter(n=len(truth),p=len(out),tp=len(errors),good=sum(e<=500 for e in errors),
                   tail=sum(e>1000 for e in errors),count_err=abs(len(out)-len(truth)))

fields = '方案,参照数,预测数,漏检,误检,事件F1,双边界F1,终点偏差超1秒,每场计数MAE'.split(',')
rows = []
for main, extra in [('FLEX',[]),('IMU',[]),(tri,[]),(tri,['FLEX']),(tri,['IMU']),(tri,['FLEX','IMU'])]:
    total = Counter()
    for k,d in pred.items():
        events = split(sorted(d[main]), [sorted(d[m]) for m in extra])
        total.update(score(sorted(ref[k]), events))
    n,p,tp = (total[x] for x in ['n','p','tp'])
    name = main + (' 用'+'和'.join(extra)+'拆分' if extra else '')
    rows.append([name,n,p,n-tp,p-tp,round(2*tp/(n+p),6),round(2*total['good']/(n+p),6),
                 total['tail'],total['count_err']/len(pred)])
assert len(pred)==100 and rows[2][1:5]==[3173,3079,94,0] and rows[2][7]==84
for row in [fields]+rows:
    print(*row)
with Path(__file__).with_name('长段拆分对照.csv').open('w',encoding='utf-8-sig',newline='') as f:
    csv.writer(f).writerows([fields]+rows)
for r in read('五动作混淆矩阵.csv'):
    if r['mode']=='IMU' and r['actual']!=r['predicted'] and int(r['count']):
        print(r['actual'],'->',r['predicted'],r['count'])
