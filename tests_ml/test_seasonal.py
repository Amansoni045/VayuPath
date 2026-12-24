import unittest

import pandas as pd

from vayupath.ml.seasonal import HORIZONS, HOUR, month_windows, score_seasons


class SeasonalTests(unittest.TestCase):
    def setUp(self):
        self.times = pd.date_range("2025-12-01 01:30", "2026-10-01 00:30", freq="h", tz="UTC")

    def test_every_target_hour_once_for_each_horizon(self):
        expected = pd.date_range("2026-01-01 00:30", "2026-09-30 23:30", freq="h", tz="UTC")
        for horizon in HORIZONS:
            monthly_targets = []
            windows = month_windows(self.times, 2026, horizon)
            for month, (start, stop) in enumerate(windows, 1):
                issues = self.times[(self.times >= start) & (self.times < stop)]
                target_starts = issues + (horizon - 1) * HOUR
                self.assertTrue((target_starts.month == month).all())
                monthly_targets.append(target_starts)
            all_targets = monthly_targets[0].append(monthly_targets[1:])
            self.assertTrue(all_targets.equals(expected))

    def test_short_history_or_missing_final_target_is_rejected(self):
        for times in (self.times[1:], self.times[:-1]):
            with self.assertRaises(ValueError):
                month_windows(times, 2026, 24)

    def test_pool_station_hours_and_reject_mislabeled_month(self):
        months = [1, 1, 2, 3, 6]
        rows = pd.DataFrame({
            "fold": months,
            "target_end": [f"2026-{month:02d}-02 00:30" for month in months],
            "actual": 10,
            "persistence": 15,
            "seasonal_naive": 16,
            "ridge": 14,
            "lightgbm": [10, 10, 19, 12, 11],
            "q10": 5,
            "q90": 20,
        })
        scores = score_seasons(rows, 6)
        in_memory = rows.assign(target_end=pd.to_datetime(rows.target_end, utc=True))
        pd.testing.assert_frame_equal(scores, score_seasons(in_memory, 6))
        lightgbm_scores = scores.loc[scores.model == "lightgbm"]
        mae = lightgbm_scores.set_index("season").mae
        self.assertEqual(mae.to_dict(), {"winter": 3, "summer": 2, "monsoon": 1})
        rows.loc[0, "fold"] = 2
        with self.assertRaises(ValueError):
            score_seasons(rows, 6)
