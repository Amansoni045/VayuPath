"""Check seasonal splits and scoring on a synthetic UTC clock."""

import unittest

import pandas as pd

from vayupath.ml.seasonal import HORIZONS, HOUR, month_windows, score_seasons


class SeasonalTests(unittest.TestCase):
    def setUp(self):
        self.times = pd.date_range("2025-12-01 01:30", "2026-10-01 00:30", freq="h", tz="UTC")

    def test_every_target_hour_once_for_each_horizon(self):
        expected = pd.date_range("2026-01-01 00:30", "2026-09-30 23:30", freq="h", tz="UTC")
        for horizon in HORIZONS:
            parts = []
            for month, (left, right) in enumerate(month_windows(self.times, 2026, horizon), 1):
                issues = self.times[(self.times >= left) & (self.times < right)]
                starts = issues + (horizon - 1) * HOUR
                self.assertTrue((starts.month == month).all())
                parts.append(starts)
            self.assertTrue(parts[0].append(parts[1:]).equals(expected))

    def test_short_history_or_missing_final_target_is_rejected(self):
        for times in (self.times[1:], self.times[:-1]):
            with self.assertRaises(ValueError):
                month_windows(times, 2026, 24)

    def test_pool_station_hours_and_reject_mislabeled_month(self):
        months = [1, 1, 2, 3, 6]
        rows = pd.DataFrame({
            "fold": months, "target_end": [f"2026-{m:02d}-02 00:30" for m in months],
            "actual": 10, "persistence": 15, "seasonal_naive": 16,
            "ridge": 14, "lightgbm": [10, 10, 19, 12, 11], "q10": 5, "q90": 20,
        })
        scores = score_seasons(rows, 6)
        mae = scores.loc[scores.model == "lightgbm"].set_index("season").mae
        self.assertEqual(mae.to_dict(), {"winter": 3, "summer": 2, "monsoon": 1})
        rows.loc[0, "fold"] = 2
        with self.assertRaises(ValueError):
            score_seasons(rows, 6)
