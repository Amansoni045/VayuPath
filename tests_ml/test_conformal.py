"""Small hand-calculated checks for the 80% conformal interval."""

import unittest

import numpy as np
import pandas as pd

from vayupath.ml.conformal import calibration_radius, interval, interval_metrics


class ConformalTests(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame({
            "lower": 10.0, "estimate": 15.0, "upper": 20.0, "nearest_km": 0.0,
            "actual": [15.0, 21.0, 8.0, 24.0], "horizon": 6,
        })

    def test_finite_sample_rank_and_coverage(self):
        # Misses 0, 1, 2, 4. For n=4 the 80% rank is 4, not a linear percentile.
        radius = calibration_radius(self.rows)
        self.assertEqual(radius, 4)
        low, high = interval(self.rows, radius)
        scores = interval_metrics(self.rows.assign(cal_lower=low, cal_upper=high))
        self.assertEqual(scores["raw_coverage"], 0.25)
        self.assertEqual(scores["cal_coverage"], 1.0)
        self.assertEqual(scores["cal_width"], 18)

    def test_widening_only_nonnegative_and_distance_aware(self):
        self.assertEqual(calibration_radius(self.rows.assign(actual=15.0)), 0)
        data = self.rows.assign(nearest_km=[0, 5, 10, 20])
        low, high = interval(data, 2)
        self.assertTrue((high - low).is_monotonic_increasing)
        self.assertEqual(low.iloc[-1], 0)
        # At 10 km the spread doubles. An 8-unit miss needs radius 4.
        far = self.rows.assign(nearest_km=10.0, actual=33.0)
        self.assertEqual(calibration_radius(far), 4)

    def test_missing_and_invalid_calibration(self):
        bad = self.rows.copy()
        bad.loc[0, "actual"] = np.nan
        with self.assertRaises(ValueError):
            calibration_radius(bad)
        with self.assertRaises(ValueError):
            calibration_radius(self.rows.assign(horizon=[1, 1, 6, 6]))
        with self.assertRaises(ValueError):
            calibration_radius(self.rows.assign(upper=9))

    def test_test_labels_do_not_set_interval_width(self):
        radius = calibration_radius(self.rows)
        a = interval(self.rows, radius)
        b = interval(self.rows.assign(actual=999), radius)
        for first, second in zip(a, b):
            pd.testing.assert_series_equal(first, second)
