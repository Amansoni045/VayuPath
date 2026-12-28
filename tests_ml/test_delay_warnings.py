import unittest

import pandas as pd

from vayupath.ml.delay_warnings import alert, delay_alert, select_rule


class DelayWarningTests(unittest.TestCase):
    def test_preserves_direct_severe_and_missing_signals(self):
        rows = pd.DataFrame(dict(issue=pd.Timestamp("2026-01-01 05:30Z"), last_pm=[250, 160, 150, 150],
                                 region=130, nearby=[0, 0, None, 0], estimate=[200, 250, 180, 180], upper=255))
        self.assertEqual(alert(rows, 10, 5).tolist(), [True, True, True, False])

    def test_rising_requires_elevated_concentration(self):
        rows = pd.DataFrame(dict(issue=pd.Timestamp("2026-01-01 05:30Z"), last_pm=[175, 120, 170],
                                 region=[140, 130, 180], nearby=10, estimate=200, upper=245))
        self.assertEqual(alert(rows, 10, 5).tolist(), [True, False, True])

    def test_selection_excludes_unreleased_and_future_labels(self):
        rows = pd.DataFrame(dict(issue=pd.to_datetime(["2026-01-01 05:30Z", "2026-10-01 05:30Z"]),
                                 last_pm=150, region=130, nearby=0, estimate=180,
                                 upper=255, actual=[160, 280], baseline=True))
        self.assertEqual(select_rule(rows), (10, 0))
        rows.loc[0, "actual"] = 280
        self.assertEqual(select_rule(rows), (0, 0))

    def test_no_improving_rule_keeps_adaptive_warning(self):
        rows = pd.DataFrame(dict(updated=[True, False], baseline=[False, True]))
        self.assertEqual(delay_alert(rows, (0, 0)).tolist(), [True, False])
