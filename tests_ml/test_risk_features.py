import unittest

import pandas as pd

from vayupath.ml.risk_features import nearby_changes, signals


class RiskFeatureTests(unittest.TestCase):
    def test_future_readings_cannot_change_previous_features(self):
        times = pd.date_range("2026-01-01", periods=6, freq="h", name="end")
        meta = pd.DataFrame({"latitude": [28.6] * 10, "longitude": [77 + i / 100 for i in range(10)]})
        history = pd.DataFrame(100., index=times, columns=meta.index)
        history.columns.name = "location_id"
        history.iloc[3, 0] = 140
        before = signals(history, meta).loc[times[3]]
        history.iloc[4:] = 400
        pd.testing.assert_frame_equal(before, signals(history, meta).loc[times[3]])
        self.assertEqual(before.loc[0, "growth_3h"], 40)
        self.assertAlmostEqual(before.loc[0, "local_gap"], 40)

    def test_archive_uses_hourly_rate_and_only_past_neighbours(self):
        meta = pd.DataFrame(dict(latitude=28.6, longitude=[77, 77.01, 77.02, 77.03]))
        history = pd.DataFrame([[100, 100, 100, 100], [100, None, 100, 100],
                                [500, 140, 110, 130], [500, 500, 500, 500]])
        rates = nearby_changes(history, meta)
        self.assertTrue(pd.isna(rates.iloc[1, 0]))
        self.assertEqual(rates.iloc[2, 0], 20)
