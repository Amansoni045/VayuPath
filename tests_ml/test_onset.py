import unittest

import numpy as np
import pandas as pd

from vayupath.ml.onset import WINDOWS, summary, threshold, upwind


class OnsetTests(unittest.TestCase):
    def test_wind_direction_calm_missing_and_distance(self):
        meta = pd.DataFrame({"longitude": [77., 76.95, 77.05, 76.5], "latitude": [28.6] * 4})
        rows = pd.DataFrame({"location_id": [0] * 4, "issue": range(4)})
        readings = pd.DataFrame([[30., 300., 80., 999.]] * 4)
        readings.loc[3, 1] = np.nan
        wind = pd.DataFrame({"wind_east": [1., -1., 0., 2.], "wind_north": [0.] * 4})
        np.testing.assert_allclose(upwind(rows, wind, readings, meta), [300., 80., np.nan, np.nan])

    def test_threshold_ignores_test_labels_and_existing_severe_readings(self):
        window = WINDOWS[0]
        rows = pd.DataFrame({"issue": [window.tune] * 3 + [window.test],
                             "target_end": [window.tune] * 3 + [window.test],
                             "actual": [100.] * 4, "last_pm": [100., 100., 250., 100.],
                             "old_alert": [True, False, False, False],
                             "chance": [.5, .2, .7, .9]})
        self.assertEqual(threshold(rows, window), .2)

    def test_missed_and_recovered_crossings(self):
        rows = pd.DataFrame({"actual": [250., 300., 200.], "previous": [True, False, False],
                             "independent": [False, True, True], "same_count": [True, False, False]})
        result = summary(rows).set_index("model").loc["independent"]
        self.assertEqual(result.missed, 1)
        self.assertEqual(result.recovered, 1)
        self.assertEqual(result.lost, 1)
        self.assertEqual(result.false_alarms, 1)
