import unittest
import numpy as np
import torch

from smnet.pose_train import sample, STGCN
from smnet.retest import icc


class TestPose(unittest.TestCase):
    def test_unlabeled_refused(self):
        with self.assertRaises(ValueError):
            sample(dict(schema='pose1',subject='A',visit=1,quality=None))

    def test_backward(self):
        frames=[dict(ms=i*100,joints=np.ones((33,4)).tolist()) for i in range(40)]
        data=sample(dict(schema='pose1',subject='A',visit=1,quality='acceptable',frames=frames))
        model=STGCN()
        out=model(torch.tensor(data[None]))
        self.assertEqual(tuple(out.shape),(1,2))
        out.sum().backward()
        self.assertTrue(torch.isfinite(model.head.weight.grad).all())

    def test_agreement(self):
        self.assertAlmostEqual(icc([[1,1],[2,2],[3,3]]),1)
        self.assertLess(icc([[1,3],[2,4],[3,5]]),1)
        with self.assertRaises(ValueError):
            icc([[1,np.nan],[2,2]])
