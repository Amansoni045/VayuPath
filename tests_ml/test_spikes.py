import unittest

import pandas as pd

from vayupath.ml.spikes import HOUR, context, risk_estimate


class SpikeTests(unittest.TestCase):
    def test_future_station_values_are_invisible(self):
        times = pd.date_range("2026-12-01", periods=30, freq="h", tz="UTC")
        history = pd.DataFrame({1: range(30), 2: range(30)}, index=times)
        meta = pd.DataFrame({"latitude": [28.6, 28.7], "longitude": [77.1, 77.2]}, index=[1, 2])
        rows = pd.DataFrame({"issue": [times[26]], "location_id": [1]})
        before = context(history, meta, rows, 24)
        history.iloc[26:] = 999
        pd.testing.assert_frame_equal(before, context(history, meta, rows, 24))
        self.assertEqual(before.station0.iloc[0], 25)

    def test_only_released_labels_change_the_blend(self):
        day = pd.Timestamp("2026-12-17", tz="UTC")
        rows = pd.DataFrame(dict(issue=day - 48 * HOUR, target_end=day - 47 * HOUR,
                                 estimate=200., actual=100., q50=100., q75=120., regional_pm=100.),
                            index=range(103))
        rows.loc[100:, "issue"] = day
        rows.loc[100:, "target_end"] = day + HOUR
        rows.loc[100:, "q75"] = 320.
        rows.loc[101:, "regional_pm"] = 210.
        rows.loc[102, "actual"] = 500.
        self.assertEqual(risk_estimate(rows).tail(3).tolist(), [200., 265., 265.])
        rows.loc[:99, "target_end"] = day - HOUR
        self.assertTrue(risk_estimate(rows).eq(rows.estimate).all())
