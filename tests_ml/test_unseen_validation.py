import unittest
from unittest.mock import patch

import pandas as pd

from vayupath.ml.unseen_validation import DELAY, HOUR, START, compare, compare_training, fit_risk, matched, risk_inputs


class HoldoutTests(unittest.TestCase):
    def test_delay_uses_correct_station_and_timestamp(self):
        rows = pd.DataFrame(dict(issue=[START], location_id=[3]))
        index = pd.MultiIndex.from_product([[START - lag * HOUR for lag in range(4)], [3, 4]])
        context = pd.DataFrame(dict(pm=[300, 0, 220, 0, 160, 0, 110, 0]), index=index)
        weather = pd.DataFrame(dict(hour=[5]))
        for delay, expected in enumerate([220, 160, 110], 1):
            self.assertEqual(risk_inputs(rows, weather, context, delay).pm.iloc[0], expected)

    @patch("vayupath.ml.unseen_validation.new_classifier")
    def test_fit_excludes_unreleased_labels_and_persistent_severe_cases(self, classifier):
        rows = pd.DataFrame(dict(target_end=[START - DELAY - HOUR, START - DELAY,
                                             START - DELAY - HOUR, START + HOUR],
                                 actual=[260, 100, 300, 250]))
        inputs = pd.DataFrame(dict(pm=[220, 230, 260, 180]))
        fit_risk(rows, inputs, START)
        x, y = classifier.return_value.fit.call_args.args
        self.assertEqual(x.index.tolist(), [0])
        self.assertEqual(y.tolist(), [True])

    def test_pairing_and_error_counts(self):
        rows = pd.DataFrame(dict(issue=START, location_id=[1, 1, 1, 2], delay=[1, 2, 3, 1],
                                 actual=[260, 260, 260, 100], specific=False, refined=True, onset=True))
        result = compare(matched(rows))
        self.assertEqual(result.hours.tolist(), [1, 1, 1])
        self.assertEqual(result.gained.sum(), 3)
        self.assertEqual(result.new_false.sum(), 0)
        with self.assertRaises(ValueError):
            matched(pd.concat([rows, rows.iloc[:1]]))

    def test_training_comparison_aligns_cases_before_counting(self):
        old = pd.DataFrame(dict(issue=START, location_id=1, delay=[1, 2, 3],
                                actual=270, refined=[True, False, False], onset=True))
        new = old.assign(refined=[False, True, False]).iloc[::-1]
        result = compare_training(old, new)
        self.assertEqual(result.lost.tolist(), [1, 0, 0])
        self.assertEqual(result.gained.tolist(), [0, 1, 0])
        with self.assertRaises(ValueError):
            compare_training(old, new.assign(actual=220))
        with self.assertRaises(ValueError):
            compare_training(old, new.iloc[:2])
