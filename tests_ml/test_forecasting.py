"""Synthetic data only. Kept outside the hourly collector's test directory."""

import unittest

import numpy as np
import pandas as pd

from vayupath.ml.evaluation import metrics, rolling_windows, split
from vayupath.ml.features import (HOUR, examples_for_horizon, hourly_panels,
                                  lag_features, neighbour_mean, weather_features)
from vayupath.ml.models import predict_fold
from vayupath.ml.weather import FIELDS, parse


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.hours = pd.date_range("2026-01-01 00:30", periods=96, freq="h", tz="UTC")
        self.air = pd.DataFrame({10: np.arange(96, dtype=float)}, index=self.hours)
        self.meta = pd.DataFrame({"city": ["Delhi"], "latitude": [28.6],
                                  "longitude": [77.2]}, index=[10])

    def examples(self, air, horizon):
        lags = lag_features(air, self.meta, delay=2, neighbours=False)
        return examples_for_horizon(air, air, self.meta, lags, horizon, delay=2)

    def test_direct_targets_and_delayed_persistence(self):
        info, x = self.examples(self.air, 6)
        self.assertEqual(info.loc[48, "actual"], 54)
        self.assertEqual(info.loc[48, "persistence"], 46)
        self.assertEqual(info.loc[48, "seasonal_naive"], 30)
        self.assertFalse({"actual", "label_ready", "target_end"} & set(x))

    def test_day_ahead_seasonal_value_was_available(self):
        info, _ = self.examples(self.air, 24)
        self.assertEqual(info.loc[48, "seasonal_naive"], 24)

    def test_future_edits_do_not_change_features(self):
        original, x = self.examples(self.air, 1)
        changed = self.air.copy()
        changed.iloc[47:] = 888
        other, y = self.examples(changed, 1)
        pd.testing.assert_series_equal(x.loc[48], y.loc[48])
        self.assertNotEqual(original.loc[48, "actual"], other.loc[48, "actual"])

    def test_missing_clock_hour_and_flat_run(self):
        raw = pd.DataFrame({"end": self.hours[:8], "location_id": 10,
                            "flags": ["flat_run"] * 6 + ["", ""], "pm25_ug_m3": 100.0})
        history, labels = hourly_panels(raw.drop(index=6))
        self.assertEqual(history.iloc[4, 0], 100)
        self.assertTrue(pd.isna(history.iloc[5, 0]))
        self.assertTrue(pd.isna(history.iloc[6, 0]))
        self.assertTrue(labels.iloc[:7].isna().all().all())
        self.assertEqual(labels.iloc[7, 0], 100)

    def test_neighbour_mean_excludes_self_and_missing_values(self):
        meta = pd.concat([self.meta, self.meta.rename(index={10: 20})])
        air = pd.DataFrame({10: [5, 10], 20: [15, np.nan]})
        result = neighbour_mean(air, meta)
        self.assertEqual(result.iloc[0, 0], 15)
        self.assertEqual(result.iloc[1, 1], 10)
        self.assertTrue(pd.isna(result.iloc[1, 0]))

    def test_fold_boundaries_and_purge(self):
        left = self.hours[48]
        windows = list(rolling_windows(left + 24 * HOUR, 2, days=1))
        self.assertEqual(windows[0][1], windows[1][0])
        info, _ = self.examples(self.air, 6)
        train, test, _ = split(info, *windows[1])
        self.assertTrue(info.loc[train, "label_ready"].lt(left).all())
        self.assertFalse(train[35])  # 35 + 6 + 2 + 5 = 48
        self.assertEqual(test.sum(), 24)
        self.assertFalse(test[72])

    def test_weather_uses_target_midpoint_and_older_forecast_for_24h(self):
        info, _ = self.examples(self.air, 24)
        row = info.iloc[[48]]
        key = pd.MultiIndex.from_tuples([("Delhi", self.hours[72].floor("h"))],
                                        names=["city", "valid_at"])
        data = pd.DataFrame({k: [2 if k.endswith("day2") else 1] for k in FIELDS}, index=key)
        out = weather_features(row, data, 24)
        self.assertEqual(out.loc[48, "temperature_2m"], 2)

    def test_weather_rejects_missing_hour(self):
        params = {"start_date": "2026-01-01", "end_date": "2026-01-01"}
        payload = {"utc_offset_seconds": 0, "hourly": {"time": ["2026-01-01T00:00"]}}
        with self.assertRaises(ValueError):
            parse(payload, params)

    def test_skill_and_sparse_seasonal_baseline(self):
        predictions = pd.DataFrame({
            "actual": [100, 300], "persistence": [90, 270], "seasonal_naive": [95, np.nan],
            "ridge": [95, 285], "lightgbm": [105, 300], "q10": [90, 290], "q90": [110, 310],
        })
        table = metrics(predictions).set_index("model")
        self.assertEqual(table.loc["ridge", "skill_pct"], 50)
        self.assertEqual(table.loc["seasonal_naive", "baseline_mae"], 10)
        self.assertEqual(table.loc["ridge", "high_mae"], 15)
        self.assertEqual(table.loc["lightgbm", "coverage_80"], 1)

    def test_small_end_to_end_fit(self):
        info, x = self.examples(self.air, 3)
        train, test, _ = split(info, self.hours[72], self.hours[80])
        result = predict_fold(x.loc[train], info.loc[train, "actual"], x.loc[test], info.loc[test])
        self.assertTrue(result.index.equals(info.index[test]))
        self.assertTrue(np.isfinite(result[["ridge", "lightgbm", "q10", "q90"]]).all().all())
