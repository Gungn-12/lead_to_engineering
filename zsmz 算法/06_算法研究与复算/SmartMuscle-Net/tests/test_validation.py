import unittest

import numpy as np

from smnet.ablate import MODES, mask_for
from smnet.data import load_rep_table
from smnet.early_rpe import prefix_features
from smnet.validate_events import match, metrics


class ValidationTests(unittest.TestCase):
    def test_seven_masks(self):
        self.assertEqual([int(mask_for(k).sum()) for k in MODES], [3,8,2,11,5,10,13])
        self.assertEqual(len(set(tuple(mask_for(k)) for k in MODES)), 7)

    def test_duplicate_and_missing(self):
        counts = match([1000., 3000., 5000.], [900, 1099, 3500])
        self.assertEqual(counts, (3,3,1,2,599))
        scores = metrics(np.array(counts))
        self.assertEqual(scores["mae500_ms"], 299.5)
        self.assertAlmostEqual(scores["penalized_ms"], 1099/3)
        self.assertAlmostEqual(scores["f1_100"], 1/3)

    def test_no_detection(self):
        values = metrics(np.array(match([1000.], [])))
        self.assertTrue(np.isnan(values["mae500_ms"]))
        self.assertEqual(values["penalized_ms"], 500)
        self.assertEqual(values["f1_100"], 0)

    def test_future_reps_irrelevant(self):
        raw = load_rep_table()
        original = prefix_features(raw)
        raw.loc[raw.rep > 5, ["MDF","gyro","flex","RMS","period"]] = 1e6
        self.assertTrue(original.equals(prefix_features(raw)))
