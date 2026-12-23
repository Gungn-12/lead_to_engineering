"""Fast structural and causality tests (CPU only, synthetic tensors)."""

import sys
import unittest
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from smnet.models import (  # noqa: E402
    CausalMSTCNPlusPlus,
    QualityAwareCrossModalNet,
    ResidualTCN,
    TinyCausalTCN,
)
from smnet.metrics import boundary_counts, classification_from_cm, confusion_counts  # noqa: E402


class TestCausality(unittest.TestCase):
    def setUp(self):
        torch.manual_seed(0)
        self.B, self.T, self.F = 2, 48, 13
        self.x = torch.randn(self.B, self.T, self.F)
        self.cut = 30

    def _check_early(self, model):
        model.eval()
        with torch.no_grad():
            a = model(self.x)
            x2 = self.x.clone()
            x2[:, self.cut :] += 20.0
            b = model(x2)
        self.assertTrue(torch.allclose(a[..., : self.cut], b[..., : self.cut], atol=1e-5))
        self.assertTrue(torch.isfinite(a).all())

    def test_tiny_is_causal(self):
        self._check_early(TinyCausalTCN(self.F))

    def test_residual_is_causal(self):
        self._check_early(ResidualTCN(self.F, channels=16, n_layers=3))

    def test_mstcn_stages_and_causality(self):
        m = CausalMSTCNPlusPlus(self.F, channels=16, n_layers=3, n_stages=3)
        m.eval()
        with torch.no_grad():
            all_a = m(self.x, return_all=True)
            self.assertEqual(len(all_a), 3)
            self.assertEqual(tuple(all_a[-1].shape), (self.B, 3, self.T))
            x2 = self.x.clone()
            x2[:, self.cut :] += 20.0
            all_b = m(x2, return_all=True)
        for a, b in zip(all_a, all_b):
            self.assertTrue(torch.allclose(a[..., : self.cut], b[..., : self.cut], atol=1e-5))

    def test_quality_aware_cross_modal_is_causal_and_respects_missing(self):
        dims = [3, 8, 2]
        m = QualityAwareCrossModalNet(dims, channels=16, encoder_layers=2, attention_layers=1, heads=4)
        m.eval()
        slices = [slice(0, 3), slice(3, 11), slice(11, 13)]
        xs = {k: self.x[:, :, sl] for k, sl in zip(("emg", "imu", "flex"), slices)}
        avail = torch.ones(self.B, 3)
        with torch.no_grad():
            a = m(xs, avail)
            xs2 = {k: v.clone() for k, v in xs.items()}
            for v in xs2.values():
                v[:, self.cut :] += 20.0
            b = m(xs2, avail)
            missing = avail.clone()
            missing[:, 0] = 0.0
            xs3 = {k: v.clone() for k, v in xs.items()}
            xs3["emg"].zero_()
            out = m(xs3, missing, return_aux=True)
        self.assertTrue(torch.allclose(a[..., : self.cut], b[..., : self.cut], atol=1e-5))
        self.assertTrue(torch.isfinite(out["logits"]).all())
        self.assertTrue((out["quality"][:, :, 0] == 0).all())


class TestMetrics(unittest.TestCase):
    def test_confusion_metrics(self):
        y = np.array([0, 0, 1, 1, 2, 2])
        p = np.array([0, 1, 1, 1, 2, 0])
        cm = confusion_counts(y, p)
        self.assertEqual(cm.sum(), len(y))
        m = classification_from_cm(cm)
        self.assertTrue(0 <= m["macro_f1"] <= 1)

    def test_boundary_counts_perfect_and_shifted(self):
        y = np.array([0, 0, 1, 1, 1, 2, 2, 2, 0, 0])
        self.assertEqual(boundary_counts(y, y, 1)["tp"], 3)
        shifted = np.roll(y, 1)
        self.assertEqual(boundary_counts(y, shifted, 1)["tp"], 3)
        self.assertEqual(boundary_counts(y, shifted, 0)["tp"], 0)


if __name__ == "__main__":
    unittest.main()
