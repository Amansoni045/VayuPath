import unittest

import pandas as pd

from vayupath.ml.regional_history import nearby_changes, episode_starts
from vayupath.ml.regional import HOUR, station_changes, trends, warnings


class RegionalTests(unittest.TestCase):
    def test_changes_ignore_late_and_old_reports(self):
        issue = pd.Timestamp("2026-12-27T05:30Z")
        air = pd.DataFrame([
            (1, issue - 4 * HOUR, issue, 120),
            (1, issue - 2 * HOUR, issue, 140),
            (1, issue - HOUR, issue + HOUR, 400),
            (2, issue - 6 * HOUR, issue, 100),
            (2, issue - HOUR, issue, 200),
        ], columns=["location_id", "observed", "arrived", "last_pm"])
        self.assertEqual(station_changes(air, issue).to_dict(), {1: 10})

    def test_nearby_excludes_target_and_distant_station(self):
        issue = pd.Timestamp("2026-12-27T05:30Z")
        meta = pd.DataFrame(dict(latitude=28.6, longitude=[77, 77.01, 77.02, 77.03, 77.5]))
        rows = meta.iloc[:1].assign(location_id=0, issue=issue)
        reports = []
        for site, change in enumerate([200, 10, 20, 30, 200]):
            reports.append((site, issue - 2 * HOUR, issue, 100))
            reports.append((site, issue - HOUR, issue, 100 + change))
        air = pd.DataFrame(reports, columns=["location_id", "observed", "arrived", "last_pm"])
        result = trends(rows, air, meta)
        self.assertEqual(result.nearby.iloc[0], 20)
        self.assertTrue(result.regional.isna().all())

    def test_agreement_required_and_direct_warnings_preserved(self):
        rows = pd.DataFrame(dict(regional=[5, -5, -6, -6, None, 7],
                                 nearby=[10, -10, -15, -14, -20, -12],
                                 upper=[245, 255, 255, 255, 255, 245],
                                 estimate=[200, 200, 200, 250, 200, 200],
                                 last_pm=[190, 190, 250, 190, 190, 190]))
        self.assertEqual(warnings(rows).tolist(), [True, False, True, True, True, False])
        self.assertEqual(warnings(rows, False, False).tolist(), [False, True, True, True, True, False])

    def test_archive_uses_hourly_rate_and_only_past_neighbours(self):
        meta = pd.DataFrame(dict(latitude=28.6, longitude=[77, 77.01, 77.02, 77.03]))
        history = pd.DataFrame([[100, 100, 100, 100], [100, None, 100, 100],
                                [500, 140, 110, 130], [500, 500, 500, 500]])
        rates = nearby_changes(history, meta)
        self.assertTrue(pd.isna(rates.iloc[1, 0]))
        self.assertEqual(rates.iloc[2, 0], 20)

    def test_episode_requires_consecutive_hours_at_same_station(self):
        times = pd.date_range("2026-01-01", periods=6, freq="h")
        rows = pd.DataFrame(dict(location_id=[1, 1, 1, 1, 1, 2], issue=times[[0, 1, 2, 3, 5, 4]],
                                 actual=[240, 250, 290, 220, 300, 310]))
        self.assertEqual(episode_starts(rows).index.tolist(), [1])
