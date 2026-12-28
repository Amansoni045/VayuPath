import unittest
from unittest.mock import patch

import pandas as pd

from vayupath.ml.features import HOUR
from vayupath.ml.train_risk import DELAY, START, calibration_window, risk_inputs, train


class RiskTrainingTests(unittest.TestCase):
    @patch("vayupath.ml.train_risk.new_classifier")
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

    def test_calibration_waits_for_labels(self):
        rows = pd.DataFrame(dict(issue=[START - DELAY - 2 * HOUR, START - DELAY - HOUR]))
        rows["target_end"] = rows.issue + HOUR
        mask = calibration_window(rows, pd.DataFrame(dict(pm=[180, 180])), rows.issue.min(), START)
        self.assertEqual(mask.tolist(), [True, False])

    def test_delay_uses_correct_station_and_timestamp(self):
        rows = pd.DataFrame(dict(issue=[START], location_id=[3]))
        index = pd.MultiIndex.from_product([[START - lag * HOUR for lag in range(4)], [3, 4]])
        context = pd.DataFrame(dict(pm=[300, 0, 220, 0, 160, 0, 110, 0]), index=index)
        weather = pd.DataFrame(dict(hour=[5]))
        for delay, expected in enumerate([220, 160, 110], 1):
            self.assertEqual(risk_inputs(rows, weather, context, delay).pm.iloc[0], expected)
