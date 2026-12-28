import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from vayupath.ml.live import HOUR, VARIABLES, build_grid, read_inputs, forecast_bundle, severe_cells
from vayupath.ml.calibrate_live import backtest
from vayupath.ml.live_calibration import apply_radius, calibrate, fit_radius
from vayupath.ml.live_model import apply_cpcb


class LiveTests(unittest.TestCase):
    def test_only_severe_monitor_cells_receive_expiry(self):
        issue = pd.Timestamp("2026-12-25T05:30Z")
        layout = dict(origin_lon_lat=[77, 28], step_lon_lat=[0.01, 0.01], width=3, height=2)
        sites = pd.DataFrame(dict(longitude=[77, 77.011, 77.02, 77.03], latitude=28.01,
                                  observed=issue - HOUR, last_pm=[249, 250, None, 300]))
        self.assertEqual(severe_cells(sites, layout), {4: (issue + 2 * HOUR).isoformat()})

    def setUp(self):
        self.now = pd.Timestamp("2026-12-27T01:15:00Z")
        self.db = Mock()
        self.air = [("Delhi", 28.6, 77 + i / 100, self.now - HOUR, None, None) for i in range(5)]
        self.weather = [("Delhi", self.now.floor("h"), self.now - HOUR, dict.fromkeys(VARIABLES, 5))]

    def inputs(self):
        self.db.execute.side_effect = [Mock(fetchall=lambda: self.air), Mock(fetchall=lambda: self.weather)]
        return read_inputs(self.db, self.now)

    def test_near_expiry_monitor_does_not_expire_a_well_covered_map(self):
        self.air = [(*row[:-2], 100, None) for row in self.air]
        self.air.append(("Delhi", 28.6, 77.2, self.now - 2.9 * HOUR, 40, None))
        self.assertEqual(len(self.inputs()[0]), 5)
        self.air.append(("Noida", 28.6, 77.4, self.now - 2.8 * HOUR, 40, None))
        sites, _ = self.inputs()
        self.assertIn("Noida", sites.city.values)
        self.assertEqual(len(sites), 6)

    def test_exclude_stale_future_and_invalid_locations(self):
        self.air = [("Noida", *row[1:]) for row in self.air]
        self.air.extend([
            ("Delhi", 28.6, 77.2, self.now - 4 * HOUR, 100, None),
            ("Delhi", 28.6, 77.3, self.now + HOUR, 100, None),
            ("Delhi", None, 77.4, self.now, 100, None),
            ("Delhi", 28.6, 77.5, self.now, 42, None),
        ])
        sites, _ = self.inputs()
        self.assertEqual(len(sites), 6)
        self.assertEqual(sites.last_pm.dropna().tolist(), [42])

    @patch("vayupath.ml.live.predict")
    def test_weather_only_uses_missing_pm_and_expires(self, predict):
        predict.return_value = np.tile([5, 10, 15], (5, 1))
        grid = build_grid(*self.inputs(), self.now, 1)
        self.assertTrue(predict.call_args.args[0].last_pm.isna().all())
        self.assertEqual(grid["pm_inputs"], 0)
        self.assertEqual(grid["expires_utc"], (self.now + 2 * HOUR).isoformat())
        self.assertTrue(any(cell and cell[0] == 10 for cell in grid["cells"]))

    def test_missing_weather_blocks_incomplete_grid(self):
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            build_grid(*self.inputs(), self.now, 24)

    def test_fallback_is_selected_city_by_city(self):
        self.air = [
            ("Delhi", 28.6, 77.2, self.now - HOUR, 90, None),
            ("Delhi", 28.6, 77.2, self.now, None, 212),
            ("Noida", 28.5, 77.4, self.now - 4 * HOUR, 110, None),
            ("Noida", 28.5, 77.4, self.now, None, 320),
            ("Noida", 28.5, 77.5, self.now - 4 * HOUR, None, 245),
        ]
        sites, _ = self.inputs()
        self.assertEqual(len(sites), 2)
        self.assertEqual(sites.last_pm.dropna().tolist(), [90])
        self.assertEqual(sites.cpcb_avg.dropna().tolist(), [320])

    def test_cpcb_adjusts_only_short_horizon_fallback(self):
        sites = pd.DataFrame({"last_pm": [np.nan, 42, np.nan, np.nan],
                              "cpcb_avg": [300, 300, np.nan, 501]})
        bounds = np.tile([160., 200., 240.], (4, 1))
        for h, expected in [(1, 142.89), (3, 135.50), (6, 134.42)]:
            adjusted, count = apply_cpcb(bounds, sites, h)
            self.assertEqual(count, 1)
            self.assertAlmostEqual(adjusted[0, 1], expected, places=2)
            self.assertLessEqual(adjusted[0, 0], adjusted[0, 1])
            self.assertEqual(adjusted[0, 2], 240)
            np.testing.assert_array_equal(adjusted[1:], bounds[1:])
        unchanged, count = apply_cpcb(bounds, sites, 24)
        self.assertEqual(count, 0)
        np.testing.assert_array_equal(unchanged, bounds)

    @patch("vayupath.ml.live.predict")
    def test_cpcb_never_replaces_last_pm(self, predict):
        self.air = [(*row[:-1], 100) for row in self.air]
        predict.return_value = np.tile([5., 10., 15.], (5, 1))
        grid = build_grid(*self.inputs(), self.now, 1)
        self.assertTrue(predict.call_args.args[0].last_pm.isna().all())
        self.assertEqual(grid["cpcb_inputs"], 5)
        self.assertTrue(all(cell is None or cell[0] == 0 for cell in grid["cells"]))

    def test_sparse_delhi_keeps_fresh_monitor_and_adds_backup_sites(self):
        self.air = [(*row[:-1], 320) for row in self.air]
        self.air.append(("Delhi", 28.6, 77, self.now, 120, None))
        sites, _ = self.inputs()
        self.assertEqual(len(sites), 5)
        self.assertEqual(sites.last_pm.count(), 1)
        self.assertEqual(sites.cpcb_avg.count(), 4)

    @patch("vayupath.ml.live.predict")
    def test_expiring_openaq_gets_fresh_standby_without_reusing_old_pm(self, predict):
        predict.return_value = np.tile([50., 160., 250.], (5, 1))
        old = [("Delhi", 28.6, 77 + i / 100, self.now - 2.5 * HOUR, 120, None) for i in range(5)]
        backup = [(*row[:-1], 300) for row in self.air]
        weather = [("Delhi", self.now.floor("h") + (h - 1) * HOUR, self.now - HOUR,
                    dict.fromkeys(VARIABLES, 5)) for h in (1, 3, 6, 24)]
        for extra in [backup, []]:
            self.db.execute.side_effect = [Mock(fetchall=lambda: old + extra),
                                           Mock(fetchall=lambda: weather)] * 2
            grids = forecast_bundle(self.db, self.now)
            for grid in grids:
                self.assertEqual(grid["pm_inputs"], 5)
                spare = grid["standby"]
                self.assertEqual(spare["pm_inputs"], 0)
                self.assertEqual(spare["cpcb_inputs"], len(extra) if grid["horizon_hours"] != 24 else 0)
                self.assertEqual(spare["expires_utc"], (self.now + 2 * HOUR).isoformat())


class LiveCalibrationTests(unittest.TestCase):
    def test_finite_sample_rank_and_median(self):
        bounds = np.tile([20., 30., 40.], (5, 1))
        radius = fit_radius(bounds, [31, 32, 33, 34, 80])
        calibrated = apply_radius(bounds, radius)
        np.testing.assert_allclose(calibrated, np.tile([0., 30., 80.], (5, 1)))
        with self.assertRaises(ValueError):
            fit_radius(bounds[:2], [31, 32])

    def test_mixed_sources_and_weather_only_at_24h(self):
        sites = pd.DataFrame({"last_pm": [30., np.nan, np.nan], "cpcb_avg": [np.nan, 210., np.nan]})
        raw = np.tile([20., 30., 100.], (3, 1))
        adjusted = calibrate(raw, sites, 1)
        np.testing.assert_array_equal(adjusted[:, 1], raw[:, 1])
        self.assertLessEqual(adjusted[1, 0], raw[1, 0])
        self.assertGreaterEqual(adjusted[1, 2], raw[1, 2])
        self.assertNotEqual(adjusted[0, 2], adjusted[2, 2])
        day = calibrate(raw, sites, 24)
        np.testing.assert_array_equal(day[1], day[2])

    def test_future_labels_do_not_change_earlier_bounds(self):
        times = pd.date_range("2026-12-01", periods=200, freq="h", tz="UTC")
        rows = pd.DataFrame({"issue": times, "target_end": times + 24 * HOUR,
                             "lower": 10., "estimate": 20., "upper": 30., "actual": 24.})
        before = backtest(rows, "weather")
        rows.loc[rows.target_end >= pd.Timestamp("2026-12-08", tz="UTC"), "actual"] = 500
        after = backtest(rows, "weather")
        pd.testing.assert_series_equal(before.cal_upper, after.cal_upper)
