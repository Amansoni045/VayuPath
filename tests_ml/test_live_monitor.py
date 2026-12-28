import unittest
from datetime import UTC, datetime
from unittest.mock import Mock

import pandas as pd

from vayupath.alerts import forecast_check, pipeline_check, sync_issues
from vayupath.ml.monitor import CITIES, DAY, HOUR, check_model, freshness, psi

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


def batch(age):
    return pd.DataFrame([
        dict(location_id=station, issue=NOW - age - hour * HOUR, actual=100.,
             last_pm=100., lower_pm=50., upper_pm=150., probability=.01, warning=False)
        for station in range(10) for hour in range(30)
    ])


class MonitorTests(unittest.TestCase):
    def test_small_batches_never_trigger_or_clear_model_alerts(self):
        rows = batch(2 * DAY).head(100).assign(actual=300.)
        checks = check_model(rows, NOW, "Fresh")
        self.assertTrue(all(state is None for state, _ in checks.values()))
        repeated = batch(2 * DAY).assign(issue=NOW-2*DAY)
        self.assertIsNone(check_model(repeated, NOW, "Fresh")["Fresh · Interval coverage"][0])

    def test_healthy_or_shifted_probability_and_pm(self):
        old = batch(12 * DAY)
        new = batch(2 * DAY)
        self.assertEqual(psi(old.last_pm, new.last_pm, [0, 150, 250]), 0)
        checks = check_model(pd.concat([old, new], ignore_index=True), NOW, "Fresh")
        self.assertFalse(any(state for state, _ in checks.values()))
        new = new.assign(last_pm=220., probability=.8, lower_pm=130.)
        checks = check_model(pd.concat([old, new], ignore_index=True), NOW, "Fallback")
        for name in ["PM2.5 drift", "Probability drift", "Probability error", "Interval coverage"]:
            self.assertTrue(checks["Fallback · " + name][0])

    def test_missed_episodes_and_false_alerts_use_events(self):
        rows = batch(2 * DAY)
        rows.loc[rows.index % 10 == 0, "actual"] = 300.
        rows.loc[rows.index % 10 == 5, "warning"] = True
        checks = check_model(rows, NOW, "Fresh")
        self.assertTrue(checks["Fresh · Missed episodes"][0])
        self.assertTrue(checks["Fresh · False alerts"][0])

    def test_pending_labels_and_recent_forecasts(self):
        rows = batch(2 * DAY).assign(actual=None)
        checks = check_model(rows, NOW, "Fresh")
        self.assertTrue(checks["Fresh · Missing labels"][0])
        self.assertIsNone(checks["Fresh · Interval coverage"][0])
        early = batch(HOUR)
        self.assertIsNone(check_model(early, NOW, "Fresh")["Fresh · Missing labels"][0])

    def test_missing_city_and_stale_inputs(self):
        cities = {city: (NOW, NOW) for city in CITIES}
        self.assertFalse(any(bad for bad, _ in freshness(cities, NOW, NOW).values()))
        cities["Delhi"] = (NOW - 4 * HOUR, NOW)
        cities.pop("Noida")
        checks = freshness(cities, None, NOW)
        self.assertIn("Delhi", checks["OpenAQ"][1])
        self.assertNotIn("Delhi", checks["Weather"][1])
        self.assertIn("Noida", checks["Weather"][1])
        self.assertTrue(checks["Station forecasts"][0])

    def test_failed_or_missing_heartbeat(self):
        run = dict(status="completed", run_number=1, created_at=NOW.isoformat(), conclusion="success")
        self.assertFalse(pipeline_check([run], NOW)[0])
        self.assertTrue(pipeline_check([run], NOW + 3 * HOUR)[0])
        self.assertTrue(pipeline_check([dict(run, conclusion="failure")], NOW)[0])
        self.assertTrue(pipeline_check([], NOW)[0])

    def test_website_can_switch_to_standby_but_cannot_reuse_expired_grids(self):
        grids = []
        for horizon in (1, 3, 6, 24):
            grid = dict(issue_utc=NOW.isoformat(), mode="live", horizon_hours=horizon,
                        expires_utc=(NOW+2*HOUR).isoformat(), cells=[None], grid=dict(width=1, height=1))
            grids.append(dict(grid, expires_utc=NOW.isoformat(), standby=grid))
        self.assertFalse(forecast_check(grids, NOW)[0])
        self.assertTrue(forecast_check(grids, NOW+HOUR)[0])
        grids[0]["standby"]["cells"] = []
        self.assertTrue(forecast_check(grids, NOW)[0])

    def test_alert_lifecycle(self):
        api = Mock(return_value=[])
        checks = {"Weather": (True, "Missing Delhi")}
        sync_issues(api, checks, "link")
        self.assertEqual(api.call_args.args, ("POST", "issues"))
        issue = dict(api.call_args.kwargs, number=9, user={"login": "github-actions[bot]"})
        api.return_value = [issue]
        for state in [True, None]:
            api.reset_mock()
            sync_issues(api, {"Weather": (state, "Missing Delhi")}, "link")
            self.assertEqual(api.call_count, 1)
        sync_issues(api, {"Weather": (True, "Missing Noida")}, "link")
        self.assertEqual(api.call_args.args, ("PATCH", "issues/9"))
        sync_issues(api, {"Weather": (False, "OK")}, "link")
        self.assertEqual(api.call_args.kwargs["state"], "closed")
