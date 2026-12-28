import unittest

import pandas as pd

from vayupath.ml.alert_backtest import choose_threshold, guarded_warnings
from vayupath.ml.live import HOUR, severe_cells
from vayupath.ml.reporting import available


class ReportingTests(unittest.TestCase):
    def test_late_expired_and_superseded_readings(self):
        issue = pd.Timestamp("2026-12-25T05:30Z")
        air = pd.DataFrame([
            (1, issue - HOUR, issue, 120),
            (1, issue - 2 * HOUR, issue, 310),
            (2, issue - HOUR, issue + HOUR, 320),
            (3, issue - 4 * HOUR, issue, 330),
        ], columns=["location_id", "observed", "arrived", "last_pm"])
        self.assertEqual(available(air, issue, "arrived").last_pm.tolist(), [120])

    def test_only_severe_monitor_cells_receive_expiry(self):
        issue = pd.Timestamp("2026-12-25T05:30Z")
        layout = dict(origin_lon_lat=[77, 28], step_lon_lat=[0.01, 0.01], width=3, height=2)
        sites = pd.DataFrame(dict(longitude=[77, 77.011, 77.02, 77.03], latitude=28.01,
                                  observed=issue - HOUR, last_pm=[249, 250, None, 300]))
        self.assertEqual(severe_cells(sites, layout), {4: (issue + 2 * HOUR).isoformat()})

    def test_filter_preserves_direct_alerts_and_unseen_winds(self):
        rows = pd.DataFrame(dict(last_pm=[250, 200, 200, 200], estimate=[220, 250, 220, 220],
                                 upper=270, risk=0.001, wind_speed_10m=[1, 1, 1, 3]))
        alerts = guarded_warnings(rows, rows.iloc[:3], 0.01)
        self.assertEqual(alerts.tolist(), [True, True, False, True])

    def test_no_filter_if_even_lowest_cutoff_drops_a_severe_case(self):
        rows = pd.DataFrame(dict(last_pm=180, estimate=200, upper=260,
                                 risk=[0.001, 0.003], pm25_ug_m3=[190, 250]))
        self.assertEqual(choose_threshold(rows), 0)
