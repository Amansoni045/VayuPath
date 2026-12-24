import unittest

import numpy as np
import pandas as pd

from vayupath.ml.conformal import calibration_radius, interval, interval_metrics


class ConformalTests(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame({
            "lower": 10.0,
            "estimate": 15.0,
            "upper": 20.0,
            "nearest_km": 0.0,
            "actual": [15.0, 21.0, 8.0, 24.0],
            "horizon": 6,
        })

    def test_finite_sample_rank_and_coverage(self):
        radius = calibration_radius(self.rows)
        self.assertEqual(radius, 4)
        low, high = interval(self.rows, radius)
        calibrated = self.rows.assign(cal_lower=low, cal_upper=high)
        scores = interval_metrics(calibrated)
        self.assertEqual(scores["raw_coverage"], 0.25)
        self.assertEqual(scores["cal_coverage"], 1.0)
        self.assertEqual(scores["cal_width"], 18)

    def test_widening_only_nonnegative_and_distance_aware(self):
        self.assertEqual(calibration_radius(self.rows.assign(actual=15.0)), 0)
        distances = self.rows.assign(nearest_km=[0, 5, 10, 20])
        low, high = interval(distances, 2)
        self.assertTrue((high - low).is_monotonic_increasing)
        self.assertEqual(low.iloc[-1], 0)
        ten_km_away = self.rows.assign(nearest_km=10.0, actual=33.0)
        self.assertEqual(calibration_radius(ten_km_away), 4)

    def test_missing_and_invalid_calibration(self):
        missing_target = self.rows.copy()
        missing_target.loc[0, "actual"] = np.nan
        with self.assertRaises(ValueError):
            calibration_radius(missing_target)
        with self.assertRaises(ValueError):
            calibration_radius(self.rows.assign(horizon=[1, 1, 6, 6]))
        with self.assertRaises(ValueError):
            calibration_radius(self.rows.assign(upper=9))

    def test_evaluation_labels_do_not_set_interval_width(self):
        radius = calibration_radius(self.rows)
        original = interval(self.rows, radius)
        changed = interval(self.rows.assign(actual=999), radius)
        for original_bound, changed_bound in zip(original, changed):
            pd.testing.assert_series_equal(original_bound, changed_bound)
