import unittest

import numpy as np
import pandas as pd

from vayupath.ml.conformal import (
    CALIBRATION_METHOD, PREVIOUS_METHOD, calibrated_interval, calibration_radius,
    fit_intervals, fit_severe, interval, interval_metrics, severe_risk, severe_upper,
)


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

    def test_group_calibration_uses_distance_and_forecast_risk_only(self):
        near = pd.concat([self.rows] * 25, ignore_index=True).assign(actual=25)
        far = near.assign(nearest_km=12, actual=35)
        elevated = near.assign(lower=100, estimate=125, upper=150, actual=175)
        elevated.loc[97:, "actual"] = 225
        calibration = pd.concat([near, far, elevated], ignore_index=True)
        profile = fit_intervals(calibration)
        targets = calibration.iloc[[0, 100, 200]]
        low, high = calibrated_interval(targets.drop(columns="actual"), profile)
        np.testing.assert_allclose(high, [25, 35, 175])
        previous = fit_intervals(calibration, PREVIOUS_METHOD)
        np.testing.assert_allclose(calibrated_interval(targets, previous)[1], [25, 35, 225])
        self.assertTrue((low <= targets.estimate).all())
        changed = calibrated_interval(targets.assign(actual=999), profile)
        pd.testing.assert_series_equal(high, changed[1])

    def test_sparse_groups_use_pooled_calibration(self):
        rows = pd.concat([self.rows] * 25, ignore_index=True)
        profile = fit_intervals(rows)
        self.assertNotIn("elevated_far", profile["factors"])
        target = rows.assign(nearest_km=15, upper=150)
        low, high = calibrated_interval(target, profile)
        self.assertTrue((low <= target.estimate).all())
        self.assertTrue((high >= target.estimate).all())
        self.assertEqual(fit_intervals(self.rows), {"method": CALIBRATION_METHOD, "fallback": 4})
        with self.assertRaises(ValueError):
            fit_intervals(rows.assign(nearest_km=-1))

    def test_refined_intervals_dampen_extreme_spreads(self):
        calibration = pd.concat([self.rows] * 25, ignore_index=True).assign(actual=25)
        target = self.rows.assign(upper=55)
        profile = fit_intervals(calibration)
        previous = fit_intervals(calibration, PREVIOUS_METHOD)
        _, upper = calibrated_interval(target, profile)
        _, old_upper = calibrated_interval(target, previous)
        np.testing.assert_allclose(upper, 35)
        np.testing.assert_allclose(old_upper, 55)
        _, legacy = calibrated_interval(target, {"factors": previous["factors"]})
        pd.testing.assert_series_equal(legacy, old_upper)

    def test_refined_lower_tail_catches_more_low_readings(self):
        calibration = pd.concat([self.rows] * 25, ignore_index=True).assign(actual=15)
        calibration.loc[:9, "actual"] = 5
        low, _ = calibrated_interval(self.rows, fit_intervals(calibration))
        previous = fit_intervals(calibration, PREVIOUS_METHOD)
        old_low, _ = calibrated_interval(self.rows, previous)
        np.testing.assert_allclose(low, 5)
        np.testing.assert_allclose(old_low, 15)

    def test_severe_limit_only_uses_forecast_signals(self):
        calibration = pd.concat([self.rows] * 10, ignore_index=True).assign(upper=150, actual=300)
        profile = fit_severe(calibration)
        self.assertEqual(profile, {"source": "severe", "n": 40, "margin": 50})
        rows = self.rows.assign(upper=[149, 150, 140, 180], nearby_upper=[249, 200, 250, 300])
        base = pd.Series([175, 200, 180, 350], dtype=float)
        result = severe_upper(rows, base, profile)
        np.testing.assert_allclose(result, [175, 300, 300, 350])
        np.testing.assert_allclose(base, [175, 200, 180, 350])
        pd.testing.assert_series_equal(result, severe_upper(rows.drop(columns="actual"), base, profile))

    def test_sparse_severe_samples_and_missing_forecasts(self):
        calibration = pd.concat([self.rows] * 25, ignore_index=True).assign(upper=150, actual=170)
        profile = fit_severe(calibration)
        self.assertEqual(profile, {"source": "tail", "n": 100, "margin": 20})
        scarce = fit_severe(calibration.head(5))
        self.assertEqual(scarce["source"], "none")
        rows = self.rows.assign(estimate=np.nan, upper=np.nan, nearby_upper=300)
        self.assertFalse(severe_risk(rows).any())
        self.assertTrue(severe_upper(rows, rows.upper, profile).isna().all())
        pd.testing.assert_series_equal(calibration.upper, severe_upper(calibration, calibration.upper, scarce))
