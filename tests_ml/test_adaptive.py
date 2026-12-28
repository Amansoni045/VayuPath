import unittest

import pandas as pd

from vayupath.ml.adaptive import adaptive, guarded, rolling, supported_rolling


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame(dict(
            issue=pd.to_datetime(["2026-11-01 11:30", "2026-11-01 10:30"], utc=True),
            last_pm=160, region=150, nearby=2, estimate=180, upper=255))

    def test_evening_uses_ist_and_protects_rising_risk(self):
        self.assertEqual(adaptive(self.rows, evening=True).tolist(), [True, False])
        self.assertEqual(adaptive(self.rows.assign(upper=245), evening=True).tolist(), [True, False])

    def test_direct_and_persistent_alerts_survive(self):
        rows = self.rows.assign(estimate=[250, 190], last_pm=[160, 250], nearby=-15)
        self.assertTrue(adaptive(rows).all())
        self.assertTrue(adaptive(rows, evening=True).all())

    def test_missing_neighbours_preserve_standard_threshold(self):
        rows = self.rows.assign(nearby=float("nan"), upper=[249, 250])
        self.assertEqual(adaptive(rows).tolist(), [False, True])
        self.assertEqual(adaptive(rows, evening=True).tolist(), [False, True])

    def test_rolling_waits_for_completed_days(self):
        rows = pd.DataFrame(dict(issue=pd.to_datetime(["2026-01-01 05:30", "2026-01-01 06:30",
                                                       "2026-01-02 05:30"], utc=True),
                                 location_id=1, estimate=190, last_pm=170, upper=252,
                                 nearby=0, neighbours=True, actual=[180, 180, 300]))
        self.assertEqual(rolling(rows).tolist(), [True, True, False])
        rows.loc[0, "actual"] = 300
        self.assertTrue(rolling(rows).all())

    def test_strict_rule_requires_enough_past_false_alarms(self):
        rows = pd.DataFrame(dict(issue=pd.to_datetime(["2026-01-01 05:30", "2026-01-02 05:30"], utc=True),
                                 location_id=1, estimate=190, last_pm=170, upper=252,
                                 nearby=0, neighbours=True, actual=180))
        self.assertTrue(rolling(rows, strict=True).all())

    def test_guard_preserves_alerts_when_region_is_elevated_or_unknown(self):
        rows = self.rows.assign(region=[150, float("nan")], nearby=-4)
        self.assertTrue(guarded(rows).all())

    def test_guard_only_suppresses_weak_daytime_alerts(self):
        rows = self.rows.assign(region=140, nearby=[1, 0])
        self.assertEqual(guarded(rows).tolist(), [True, False])
        self.assertTrue(guarded(rows.assign(nearby=0, upper=270)).all())
        self.assertTrue(guarded(rows.assign(nearby=0, estimate=250)).all())
        self.assertTrue(guarded(rows.assign(nearby=0, last_pm=250)).all())
        self.assertTrue(guarded(rows.assign(issue=pd.Timestamp("2026-11-01 12:30Z"))).all())

    def test_sparse_history_preserves_alerts_and_excludes_same_day(self):
        rows = pd.DataFrame(dict(issue=pd.to_datetime(["2026-11-01 05:30"] * 50 +
                                                      ["2026-11-02 05:30"], utc=True),
                                 region=160, estimate=200, last_pm=190, nearby=1, upper=255,
                                 neighbours=True, rolling=False))
        alerts = supported_rolling(rows)
        self.assertTrue(alerts.iloc[:50].all())
        self.assertFalse(alerts.iloc[50])

    def test_evening_recoveries_are_retained(self):
        rows = self.rows.assign(neighbours=False, rolling=True, upper=245)
        self.assertTrue(supported_rolling(rows).all())
