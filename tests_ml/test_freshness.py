import unittest

import pandas as pd

from vayupath.ml.freshness import refine, signals


class FreshnessTests(unittest.TestCase):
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

    def test_protect_direct_and_regional_warnings(self):
        rows = pd.DataFrame(dict(last_pm=[250, 150, 150, 150, 150, 150], estimate=[180, 250, 180, 180, 180, 180],
                                 region=[130, 130, 175, 130, 130, None], specific=[True]*4 + [False, True],
                                 risk=[0, 0, 0, 0, 0.35, 0]))
        self.assertEqual(refine(rows).tolist(), [True, True, True, False, True, True])
