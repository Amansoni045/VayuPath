import unittest

import numpy as np
import pandas as pd

from vayupath.ml.severe import DELAY, TEST, TUNE, choose_threshold, metrics, probability, split


class SevereTests(unittest.TestCase):
    def test_delay_keeps_unreleased_labels_out(self):
        hour = pd.Timedelta(1, unit="h")
        rows = pd.DataFrame({
            "issue": [TUNE - DELAY - 2 * hour, TUNE - DELAY - hour, TUNE, TEST - DELAY - hour, TEST],
        })
        rows["target_end"] = rows.issue + hour
        calibration, tuning = split(rows)
        self.assertEqual(calibration.tolist(), [True, False, False, False, False])
        self.assertEqual(tuning.tolist(), [False, False, True, False, False])

    def test_probability_and_threshold(self):
        scores = probability(np.array([-1000, 0, 1000]), {"slope": 1., "intercept": 0.})
        np.testing.assert_allclose(scores, [0., .5, 1.], atol=1e-12)
        self.assertEqual(choose_threshold([0, 1, 1], [.1, .4, .8]), .4)
        with self.assertRaises(ValueError):
            choose_threshold([0, 0], [.1, .2])

    def test_new_spikes_exclude_already_severe_readings(self):
        rows = pd.DataFrame({
            "last_pm": [220, 250, 100], "actual": [250, 300, 200],
            "estimate": [240, 240, 260], "probability": [.4, .3, .1], "threshold": .4,
        })
        rows["previous"] = rows["upper"] = rows.estimate
        result = metrics(rows).set_index("method")
        self.assertEqual(result.loc["live_point", "false_alarms"], 1)
        self.assertEqual(result.loc["classifier_f1", "misses"], 1)
        self.assertEqual(result.loc["classifier_f1", "missed_onsets"], 0)
        self.assertEqual(result.loc["classifier_50", "missed_onsets"], 1)


class CalibrationReplayTests(unittest.TestCase):
    def test_ranking_keeps_onset_slots_even_when_labels_are_missing(self):
        from vayupath.ml.severe_calibration import rank_alerts
        batch = pd.DataFrame({"issue": [1, 1, 1, 2], "location_id": [1, 2, 3, 1],
                              "last_pm": [50, 100, 300, 50], "old_alert": [True, False, True, False]})
        risk = pd.Series({1: .1, 2: .5, 3: .2})
        alerts = rank_alerts(batch, np.array([.3, .1, -.2, 1.]), risk)
        self.assertEqual(alerts.tolist(), [False, True, True, False])

    def test_test_label_cannot_change_same_day_forecasts(self):
        from vayupath.ml.severe_calibration import JANUARY, replay
        times = [JANUARY.calibrate, JANUARY.tune, JANUARY.test]
        rows = pd.DataFrame({"issue": np.repeat(times, 4), "actual": [50, 125, 250, 270] * 3,
                             "logit": [-1., -.1, .4, 1.1] * 3, "last_pm": [50, 150, 170, 280] * 3})
        rows["location_id"] = [1, 2, 3, 4] * 3
        rows["target_end"] = rows.issue + pd.Timedelta(1, unit="h")
        for name in ["near0", "ncr0", "change", "regional_change", "hour_sin", "hour_cos"]:
            rows[name] = 0.
        expected = replay(rows, JANUARY)
        rows.loc[rows.issue >= JANUARY.test, "actual"] = 999.
        changed = replay(rows, JANUARY)
        for column in ["before", "after", "old_alert", "new_alert"]:
            pd.testing.assert_series_equal(expected[column], changed[column])
