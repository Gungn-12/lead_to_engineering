import sys
sys.path.insert(0,'experiments/A00/batch7_prepare')
import verify_batch7_prepare as v
def walk(x,y,k=""):
 if x==y:return
 if type(x)==type(y)==dict:
  for f in sorted(set(x)|set(y)):walk(x.get(f),y.get(f),k+'.'+f)
 else:print(k,x,y)
walk(v._norm(v.B.anchor_summaries()),v._load('python_expected_outputs.v1.json')['nodes']['downstream_anchors'])
