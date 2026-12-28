import unittest

import pandas as pd

from vayupath.ml.alert_filter import START, filter_alerts, select_limits


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame(dict(hour=[12, 19, 12, 12, 12, 12], last_pm=[180]*5+[250],
                                      estimate=[180]*4+[250, 180], guarded=True,
                                      specific=[True, True, True, False, True, True],
                                      calibrated=[.04, .04, .05, .01, .01, .01],
                                      actual=[120, 260, 260, 120, 120, 120],
                                      target_end=pd.Timestamp("2026-01-01", tz="UTC")))

    def test_preserves_direct_classifier_and_threshold_cases(self):
        self.assertEqual(filter_alerts(self.rows, .025, .05).tolist(), [False] + [True]*5)

    def test_selection_keeps_every_prior_severe_warning(self):
        alerts = filter_alerts(self.rows, *select_limits(self.rows))
        self.assertTrue(alerts[self.rows.actual >= 250].all())
        self.assertFalse(alerts.iloc[0])

    def test_rejects_future_labels(self):
        with self.assertRaises(ValueError):
            select_limits(self.rows.assign(target_end=START))
