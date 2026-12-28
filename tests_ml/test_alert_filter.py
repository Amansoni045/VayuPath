import unittest

import pandas as pd

from vayupath.ml.alert_filter import filter_alerts, guarded, refine, warnings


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

    def test_protect_direct_and_regional_warnings(self):
        rows = pd.DataFrame(dict(last_pm=[250, 150, 150, 150, 150, 150], estimate=[180, 250, 180, 180, 180, 180],
                                 region=[130, 130, 175, 130, 130, None], specific=[True]*4 + [False, True],
                                 risk=[0, 0, 0, 0, 0.35, 0]))
        self.assertEqual(refine(rows).tolist(), [True, True, True, False, True, True])

    def test_agreement_required_and_direct_warnings_preserved(self):
        rows = pd.DataFrame(dict(regional=[5, -5, -6, -6, None, 7],
                                 nearby=[10, -10, -15, -14, -20, -12],
                                 upper=[245, 255, 255, 255, 255, 245],
                                 estimate=[200, 200, 200, 250, 200, 200],
                                 last_pm=[190, 190, 250, 190, 190, 190]))
        self.assertEqual(warnings(rows).tolist(), [True, False, True, True, True, False])
        self.assertEqual(warnings(rows, False, False).tolist(), [False, True, True, True, True, False])

    def test_calibration_guard_keeps_severe_and_night_alerts(self):
        rows = pd.DataFrame(dict(hour=[12, 19, 12, 12, 12], region=[120, 120, 175, 120, 120],
                                 last_pm=[150, 150, 150, 250, 150], estimate=[180, 180, 180, 180, 250]))
        alerts = guarded(rows, pd.Series(True, index=rows.index), pd.Series(0.05, index=rows.index))
        self.assertEqual(alerts.tolist(), [False, True, True, True, True])
