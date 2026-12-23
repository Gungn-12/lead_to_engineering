import unittest
import pandas as pd
import torch
from smnet.joint_validation import paired, Joint, across_days
from smnet.blind_compare import agreement,compare


class JointTests(unittest.TestCase):
    def test_independent_matching(self):
        result=agreement([100,240],[90,160,1000])
        self.assertEqual(result["matches"],2)
        self.assertAlmostEqual(result["f1"],.8)
        self.assertIsNone(agreement([], [200])["mae_ms"])
        a=pd.DataFrame([dict(who="a",kind="ecc",ms=100,key="P1")])
        with self.assertRaises(ValueError): compare(a,a)

    def record(self):
        return dict(schema="pose1",subject="A",visit="1",quality="acceptable",
                    sync_markers=[[0,500],[6300,6800]],frames=[
                    dict(ms=i*100,joints=[[.5,.5,0,1]]*33,valid=True,
                         sensor=[i*100+500,20+i,30+i,400+i]) for i in range(64)])

    def test_sync_guards(self):
        r=self.record()
        paired(r)
        r["frames"][2]["valid"]=False
        with self.assertRaises(ValueError): paired(r)
        r=self.record()
        r["sync_markers"]=[[0,1000],[6300,7300]]
        with self.assertRaises(ValueError): paired(r)
        r.pop("sync_markers")
        with self.assertRaises(ValueError): paired(r)

    def test_modalities(self):
        model=Joint().eval()
        x=torch.randn(2,4,64,33)
        s=torch.randn(2,3,64,requires_grad=True)
        for mode in "HIJ":
            model.zero_grad()
            s.grad=None
            model(x,s,mode).sum().backward()
            self.assertTrue(model.pose.head.weight.grad is not None)
            if mode=="H": self.assertIsNone(s.grad)
            elif mode=="I": self.assertEqual(s.grad[:,2].abs().sum().item(),0)
            else: self.assertTrue((s.grad.abs().sum((0,2))>0).all())

    def test_no_future_leakage(self):
        df=pd.DataFrame([dict(subject=i,exercise="curl",kg=3,set=1,date=f"2026-12-0{day}",
             rpe=10+i+day,rms=20+i,mdf=70+i,speed=2+i,flex=200+i)
             for day in [1,2] for i in range(4)])
        a=across_days(df)
        self.assertEqual(len(a),4)
        df.loc[df.date=="2026-12-02","rpe"]=18
        b=across_days(df)
        self.assertTrue(a.personal.equals(b.personal))
        with self.assertRaises(ValueError): across_days(df.iloc[:4])
        with self.assertRaises(ValueError): across_days(df.assign(date="2026-12-01"))
