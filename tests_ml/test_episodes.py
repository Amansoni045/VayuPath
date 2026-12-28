import unittest

import pandas as pd

from vayupath.ml.episodes import HOUR, development_rows, event_metrics, metrics, notification_ids, replay


class EpisodeTests(unittest.TestCase):
    def rows(self, warnings):
        return pd.DataFrame(dict(issue=pd.date_range("2026-10-01", periods=len(warnings), freq="h"),
                                 location_id=1, actual=100, last_pm=100, warning=warnings))

    def test_six_false_hours_are_one_notification(self):
        rows = self.rows([True] * 6)
        counts = metrics(replay(rows, rows.warning))
        self.assertEqual(counts["false_hours"], 6)
        self.assertEqual(counts["false_notifications"], 1)
        self.assertEqual(counts["false_episodes"], 1)

    def test_only_three_consecutive_clear_hours_rearm(self):
        rows = self.rows([True, False, False, True, False, False, False, True])
        self.assertEqual(notification_ids(rows).tolist(), [1, 0, 0, 1, 0, 0, 0, 2])
        rows.loc[5, "last_pm"] = 250
        self.assertEqual(notification_ids(rows).iloc[-1], 1)

    def test_gap_and_station_change_break_episode(self):
        rows = self.rows([True] * 4).drop(index=1)
        rows.loc[3, "location_id"] = 2
        self.assertEqual(notification_ids(rows).tolist(), [1, 2, 3])
        with self.assertRaises(ValueError):
            notification_ids(pd.concat([rows, rows]))

    def test_later_hit_does_not_erase_false_initial_notification(self):
        rows = self.rows([True] * 4)
        rows.loc[3, "actual"] = 250
        data = replay(rows, rows.warning)
        counts = metrics(data)
        self.assertEqual(counts["false_notifications"], 1)
        self.assertEqual(counts["false_episodes"], 0)
        self.assertEqual(counts["start_suppressed"], 1)
        self.assertEqual(counts["crossing_missed"], 0)
        rows["actual"] = 0
        self.assertTrue(data.notify.equals(replay(rows, rows.warning).notify))

    def test_one_long_alert_only_matches_one_severe_episode(self):
        rows = self.rows([True] * 8)
        rows["actual"] = [100, 100, 100, 270, 200, 190, 180, 280]
        result = event_metrics(replay(rows, rows.warning))
        self.assertEqual(result["observed_episodes"], 2)
        self.assertEqual(result["detected"], 1)
        self.assertEqual(result["missed"], 1)
        self.assertEqual(result["start_notification"], 0)

    def test_two_notifications_cannot_double_count_one_episode(self):
        rows = self.rows([True, False, False, False, True])
        rows["actual"] = 300
        result = event_metrics(replay(rows, rows.warning))
        self.assertEqual(result["detected"], 1)
        self.assertEqual(result["unmatched_alerts"], 1)

    def test_holdout_excludes_midnight_ist_and_overlapping_targets(self):
        rows = self.rows([True] * 3)
        rows["issue"] = pd.date_range("2026-12-31 16:30", periods=3, freq="h", tz="UTC")
        rows["target_end"] = rows.issue + HOUR
        self.assertEqual(development_rows(rows).index.tolist(), [0])
