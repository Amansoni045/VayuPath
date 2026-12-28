import unittest
from datetime import UTC, datetime
from unittest.mock import Mock, patch

import pandas as pd

from vayupath.ml.live_accuracy import HOUR, metrics, records, verified_hours
from vayupath.ml.live_risk import station_risk, UNITS

START = datetime(2026, 12, 28, 10, 30, tzinfo=UTC)


def reading(t, value=100, coverage=100):
    return {"period": {"datetimeFrom": {"utc": t.isoformat()},
                       "datetimeTo": {"utc": (t + HOUR).isoformat()}},
            "parameter": {"name": "pm25", "units": "µg/m³"},
            "value": value, "coverage": {"percentComplete": coverage}}


class AccuracyTests(unittest.TestCase):
    def test_only_valid_complete_ground_truth(self):
        raw = [reading(START), reading(START + HOUR, coverage=75),
               reading(START + 2 * HOUR), reading(START + 2 * HOUR, 101)]
        self.assertEqual(verified_hours(raw, START, START + 3 * HOUR), {START: 100})

    def test_flat_runs_use_surrounding_hours(self):
        raw = [reading(START + h * HOUR) for h in range(6)]
        self.assertFalse(verified_hours(raw, START, START + HOUR))

    def test_never_score_pending_as_zero(self):
        self.assertEqual(metrics(pd.DataFrame({"actual": [None]})), dict(saved=1, pending=1, scored=0))

    def test_coverage_and_three_clear_hours(self):
        data = pd.DataFrame(dict(issue=pd.date_range(START, periods=9, freq="h"), location_id=1,
                                 last_pm=50, probability=0.1, lower_pm=50, upper_pm=250,
                                 actual=[50, 50, 60, 60, 60, 250, 300, 50, None],
                                 warning=[True, True, False, False, False, False, False, False, False]))
        result = metrics(data)
        self.assertEqual(result["coverage"], 7 / 8)
        self.assertEqual(result["severe_coverage"], 0.5)
        self.assertEqual((result["observed"], result["missed"]), (1, 1))
        self.assertEqual((result["alerts"], result["false"]), (1, 1))
        self.assertEqual(result["pending"], 1)

    @patch("vayupath.ml.live_model.predict")
    @patch("vayupath.ml.live_risk.previous_weather")
    def test_both_models_record_same_hour_before_expiry(self, weather, predict):
        import numpy as np
        issue = pd.Timestamp(START)
        keys = pd.MultiIndex.from_tuples([("Delhi", issue + HOUR / 2)])
        weather.return_value = pd.DataFrame({k + "_previous_day1": [2.] for k in UNITS}, index=keys)
        predict.return_value = np.tile([50., 100., 150.], (12, 1))
        for delay in (1, 2):
            db = Mock()
            db.execute.return_value.fetchall.return_value = [
                (i, str(i), "Delhi", 28.6, 77 + i / 100, issue - h * HOUR, 250 - i, 100 + i)
                for i in range(12) for h in range(delay, 5)]
            window = station_risk(db, issue, issue, track=True)
            grid = dict(mode="live", horizon_hours=1, issue_utc=issue.isoformat(), severe={"windows": [window]})
            batch = list(records(grid, START, "test"))
            self.assertEqual(len(batch), 12)
            self.assertTrue(all(row[5] == delay and row[9] < row[10] for row in batch))
            self.assertEqual(sum(row[8] is None for row in batch), 1)
            self.assertEqual(list(records(grid, START + HOUR, "test")), [])
