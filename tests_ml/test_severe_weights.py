import unittest

import numpy as np
import pandas as pd

from vayupath.ml.severe_weights import weights


class SevereWeightTests(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame({"actual": [80, 120, 249, 220, 250, 300],
                                  "last_pm": [50, 260, 245, 160, 249, 250]})

    def test_balanced_classes_have_equal_total_weight(self):
        costs = weights(self.rows)
        self.assertEqual(costs["balanced"][:4].sum(), costs["balanced"][4:].sum())
        np.testing.assert_allclose(costs["cost_sensitive"][4:], np.sqrt(2))

    def test_onset_gets_higher_cost_than_persistent_pollution(self):
        np.testing.assert_array_equal(weights(self.rows)["onset_weighted"], [1, 1, 1, 1, 8, 2])

    def test_single_class_rejected(self):
        with self.assertRaises(ValueError):
            weights(self.rows.iloc[:4])

    def test_extra_alert_cutoff_ignores_future_labels(self):
        from vayupath.ml.severe_weights import MARCH, extra_alerts

        rows = pd.DataFrame({"issue": [MARCH.tune] * 42 + [MARCH.test] * 2,
                             "old_alert": [True] * 40 + [False] * 4,
                             "last_pm": 100, "actual": 50,
                             "score": [0.] * 40 + [1., 2., 1.5, 2.5]})
        rows["target_end"] = rows.issue + pd.Timedelta(1, unit="h")
        alerts = extra_alerts(rows, MARCH, "score")
        self.assertEqual(alerts.tail(2).tolist(), [False, True])
        rows.loc[42:, "actual"] = 300
        pd.testing.assert_series_equal(alerts, extra_alerts(rows, MARCH, "score"))
