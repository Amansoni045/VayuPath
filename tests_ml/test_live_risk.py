import unittest
from unittest.mock import Mock, patch

import pandas as pd

from vayupath.ml.live_risk import HOUR, station_risk, station_inputs, UNITS


class RiskTests(unittest.TestCase):
    def setUp(self):
        self.issue = pd.Timestamp("2026-12-28T11:30Z")
        self.rows = [(i, str(i), "Delhi", 28.6, 77 + i / 100, self.issue - h * HOUR, 250 - i, 100 + i)
                     for i in range(12) for h in range(1, 5)]
        self.db = Mock()
        self.db.execute.return_value.fetchall.return_value = self.rows

    def test_stale_or_sparse_readings_do_not_generate_probabilities(self):
        self.rows[:] = self.rows[:4]
        self.assertIsNone(station_risk(self.db, self.issue, self.issue))
        self.rows.clear()
        self.assertIsNone(station_risk(self.db, self.issue, self.issue))

    def test_future_hour_uses_only_available_inputs(self):
        now = self.issue - HOUR / 4
        x = station_inputs(self.db, self.issue, now)
        self.assertEqual(self.db.execute.call_args.args[1][1], now)
        self.assertEqual(x.loc[1, "growth"], 0)
        self.assertEqual(x.loc[1, "hour"], 17)

    def test_late_delivery_keeps_original_measurement_cutoff(self):
        now = self.issue + HOUR / 4
        station_inputs(self.db, self.issue, now)
        params = self.db.execute.call_args.args[1]
        self.assertEqual(params[1], now)
        self.assertEqual(params[3], self.issue - HOUR)

    @patch("vayupath.ml.live_risk.previous_weather")
    def test_measured_severe_is_not_an_onset_probability(self, weather):
        keys = pd.MultiIndex.from_tuples([("Delhi", self.issue + HOUR / 2)])
        weather.return_value = pd.DataFrame({k + "_previous_day1": [2.] for k in UNITS}, index=keys)
        result = station_risk(self.db, self.issue, self.issue)
        sites = sorted(result["stations"], key=lambda site: int(site["name"]))
        self.assertEqual(len(sites), 12)
        self.assertEqual(sites[0]["measured"], 250)
        self.assertNotIn("probability", sites[0])
        self.assertTrue(all(0 <= site["probability"] <= 1 for site in sites[1:]))

    def test_delay_only_used_when_fresh_group_is_missing(self):
        fresh = station_inputs(self.db, self.issue, self.issue)
        self.assertTrue(fresh.delay.eq(1).all())
        self.rows[:] = [row for row in self.rows if row[5] < self.issue - HOUR or row[0] == 1]
        delayed = station_inputs(self.db, self.issue, self.issue)
        self.assertEqual(len(delayed), 11)
        self.assertNotIn(1, delayed.index)
        self.assertTrue(delayed.delay.eq(2).all())
        self.assertTrue(delayed.time.eq(self.issue - 2 * HOUR).all())

    def test_expired_and_three_hour_reports_are_rejected(self):
        self.rows[:] = [r for r in self.rows if r[5] <= self.issue - 2 * HOUR]
        self.assertTrue(station_inputs(self.db, self.issue, self.issue + HOUR).empty)
        self.rows[:] = [r for r in self.rows if r[5] <= self.issue - 3 * HOUR]
        self.assertTrue(station_inputs(self.db, self.issue, self.issue).empty)

    @patch("vayupath.ml.live_risk.previous_weather")
    def test_delayed_probability_has_its_own_expiry(self, weather):
        self.rows[:] = [r for r in self.rows if r[5] <= self.issue - 2 * HOUR]
        keys = pd.MultiIndex.from_tuples([("Delhi", self.issue + HOUR / 2)])
        weather.return_value = pd.DataFrame({k + "_previous_day1": [2.] for k in UNITS}, index=keys)
        result = station_risk(self.db, self.issue, self.issue)
        forecasts = [s for s in result["stations"] if "probability" in s]
        self.assertEqual(len(forecasts), 11)
        for site in forecasts:
            self.assertEqual(site["delay"], 2)
            self.assertEqual(pd.Timestamp(site["expires"]), self.issue + HOUR)
            self.assertTrue(0 <= site["probability"] <= 1)
