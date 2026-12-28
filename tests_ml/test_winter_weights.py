import unittest
from unittest.mock import patch

import pandas as pd

from vayupath.ml.features import HOUR
from vayupath.ml.winter_weights import DELAY, START, score, train


class WinterWeightTests(unittest.TestCase):
    @patch("vayupath.ml.winter_weights.new_classifier")
    def test_only_pre_cutoff_crossings_get_positive_weight(self, classifier):
        earlier = START - DELAY - HOUR
        rows = pd.DataFrame(dict(target_end=[earlier, earlier, earlier, START - DELAY],
                                 actual=[250, 120, 300, 310]))
        inputs = pd.DataFrame(dict(pm=[249, 150, 250, 180]))
        train(rows, inputs, START, 4)
        classifier.return_value.set_params.assert_called_once_with(scale_pos_weight=4)
        x, severe = classifier.return_value.fit.call_args.args
        self.assertEqual(x.index.tolist(), [0, 1])
        self.assertEqual(severe.tolist(), [True, False])

    def test_net_improvement_does_not_hide_new_misses(self):
        cases = pd.DataFrame(dict(actual=[280, 270, 260, 210], onset=[True, False, True, False]))
        result = score(cases, pd.Series([True, True, False, True]), pd.Series([False, False, True, False]))
        self.assertEqual(result["recovered"], 2)
        self.assertEqual(result["lost"], 1)
        self.assertEqual(result["false_alarms"], 1)
        self.assertEqual(result["missed"], 1)

    def test_calibration_guard_keeps_severe_and_night_alerts(self):
        from vayupath.ml.winter_calibration import guarded
        rows = pd.DataFrame(dict(hour=[12, 19, 12, 12, 12], region=[120, 120, 175, 120, 120],
                                 last_pm=[150, 150, 150, 250, 150], estimate=[180, 180, 180, 180, 250]))
        alerts = guarded(rows, pd.Series(True, index=rows.index), pd.Series(0.05, index=rows.index))
        self.assertEqual(alerts.tolist(), [False, True, True, True, True])

    def test_calibration_waits_for_labels(self):
        from vayupath.ml.winter_calibration import calibration_window
        rows = pd.DataFrame(dict(issue=[START - DELAY - 2 * HOUR, START - DELAY - HOUR]))
        rows["target_end"] = rows.issue + HOUR
        mask = calibration_window(rows, pd.DataFrame(dict(pm=[180, 180])), rows.issue.min(), START)
        self.assertEqual(mask.tolist(), [True, False])
