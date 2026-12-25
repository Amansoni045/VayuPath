import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from vayupath.ml.conformal import DISTANCE_SCALE_KM, TARGET
from vayupath.ml.features import HORIZONS, HOUR, DEFAULT_DELAY, LABEL_LOOKAHEAD
from vayupath.ml.grid import export
from vayupath.ml.spatial import BOUNDS, K, MAX_DISTANCE_KM, interpolate, station_groups
from vayupath.ml.spatial_backtest import evaluate_horizon, partitions, target_rows
from vayupath.ml.station_forecasts import donor_examples, fit_forecasts, time_windows


class SpatialTests(unittest.TestCase):
    def setUp(self):
        self.meta = pd.DataFrame({
            "location_id": [10, 20, 30, 40, 50],
            "city": "Delhi",
            "longitude": [77.1, 77.1, 77.2, 77.3, 77.4],
            "latitude": 28.6,
        }).set_index("location_id")
        self.times = pd.date_range("2026-01-01 00:30", periods=96, freq="h", tz="UTC")
        hourly_values = np.arange(96, dtype=float)
        self.air = pd.DataFrame({
            station: hourly_values + station for station in self.meta.index
        }, index=self.times)

    def test_trend_and_exact_match(self):
        sites = [[0, 0], [10, 0], [0, 10]]
        forecasts = [[5, 10, 15], [15, 20, 25], [25, 30, 35]]
        result = interpolate(sites, forecasts, [[2, 2], [10, 0]])
        self.assertAlmostEqual(result.residual.iloc[0], 16)
        self.assertAlmostEqual(result.estimate.iloc[0], 90 / 7)
        np.testing.assert_allclose(result.loc[1, BOUNDS], forecasts[1])

    def test_missing_donors_coincident_sites_and_distance_limit(self):
        forecasts = [[5, 10, 15], [15, 20, 25], [np.nan] * 3]
        result = interpolate([[0, 0], [0, 0], [24, 0]], forecasts, [[0, 0], [24, 0]])
        self.assertEqual(result.estimate.iloc[0], 15)
        self.assertEqual(result.nearest_km.iloc[1], 24)
        self.assertTrue(result.loc[1, BOUNDS].isna().all())
        empty = interpolate([[0, 0]], [[np.nan] * 3], [[1, 1]])
        self.assertTrue(empty.isna().all().all())

    def test_distance_limit_includes_exactly_twenty_km(self):
        targets = [[20, 0], [20.01, 0]]
        result = interpolate([[0, 0]], [[5, 10, 15]], targets)
        self.assertEqual(result.loc[0, "estimate"], 10)
        self.assertTrue(result.loc[1, BOUNDS].isna().all())
        self.assertAlmostEqual(result.loc[1, "nearest_km"], 20.01)

    def test_block_roles_never_overlap(self):
        groups = station_groups(self.meta, folds=3)
        self.assertEqual(groups[10], groups[20])
        tested_sites = []
        for _, donors, calibration, test_sites in partitions(groups):
            self.assertFalse(set(donors) & (set(calibration) | set(test_sites)))
            self.assertFalse(set(calibration) & set(test_sites))
            tested_sites.extend(test_sites)
        self.assertCountEqual(tested_sites, self.meta.index)

    def test_hidden_sensor_cannot_enter_neighbour_features(self):
        donors = self.meta.index[2:]
        changed = self.air.copy()
        changed[[10, 20]] = 999.0
        before = donor_examples(self.air, self.air, self.meta, donors, None, 6)
        after = donor_examples(changed, changed, self.meta, donors, None, 6)
        for original, modified in zip(before, after):
            pd.testing.assert_frame_equal(original, modified)

    def test_windows_leave_label_availability_gap(self):
        clock = pd.date_range("2026-01-01", periods=90 * 24, freq="h", tz="UTC")
        calibration, test = time_windows(clock)
        delay = (max(HORIZONS) + DEFAULT_DELAY + LABEL_LOOKAHEAD) * HOUR
        self.assertLess(calibration[-1] + delay, test[0])
        self.assertLessEqual(test[-1] + delay, clock[-1])
        with self.assertRaises(ValueError):
            time_windows(self.times)

    @patch("vayupath.ml.station_forecasts.quantile")
    def test_hidden_values_do_not_set_their_own_spatial_calibration(self, quantile):
        meta = self.meta.assign(longitude=[77.1, 77.1, 77.14, 77.14, 77.18])
        groups = pd.Series([0, 0, 1, 1, 2], index=meta.index)
        windows = self.times[48:56], self.times[80:82]
        model = quantile.return_value.fit.return_value
        model.predict.side_effect = lambda frame: frame.last_pm.to_numpy()

        def held_out(air):
            result, _ = evaluate_horizon(air, air, meta, None, groups, windows, 6)
            self.assertEqual(len(result), 2 * len(meta) * len(windows[1]))
            return result[result.fold == 0]

        before = held_out(self.air)
        changed = self.air.copy()
        changed[[10, 20]] = 999.0
        after = held_out(changed)
        self.assertTrue(before.actual.ne(after.actual).all())
        pd.testing.assert_frame_equal(before.drop(columns="actual"), after.drop(columns="actual"))

    @patch("vayupath.ml.station_forecasts.quantile")
    def test_predict_without_future_labels_and_purge_training(self, quantile):
        donors = self.meta.index[2:]
        info, features = donor_examples(self.air, self.air, self.meta, donors, None, 6)
        calibration, test = self.times[48:52], self.times[80:82]
        info.loc[info.issue.isin(test), "actual"] = np.nan
        model = quantile.return_value.fit.return_value
        model.predict.side_effect = lambda frame: np.ones(len(frame))
        predictions = fit_forecasts(info, features, calibration, test)
        training_features, _ = quantile.return_value.fit.call_args.args
        self.assertTrue(info.loc[training_features.index, "label_ready"].lt(calibration[0]).all())
        self.assertEqual(len(predictions), (len(calibration) + len(test)) * len(donors))
        hidden_sites = self.meta.index[:2]
        result = target_rows(
            predictions, self.meta, self.air, donors, hidden_sites, test, 6, spatial=True
        )
        self.assertEqual(result.actual.iloc[0], self.air.loc[self.times[86], 10])
        self.assertEqual(result.estimate.iloc[0], 1)
        with self.assertRaises(ValueError):
            fit_forecasts(info, features, calibration, self.times[53:55])

    def _write_grid_inputs(self, folder):
        self.meta.to_csv(folder / "stations.csv")
        config = {
            "horizons": list(HORIZONS),
            "target_coverage": TARGET,
            "neighbours": K,
            "distance_scale_km": DISTANCE_SCALE_KM,
            "max_distance_km": MAX_DISTANCE_KM,
        }
        (folder / "config.json").write_text(json.dumps(config))
        radii = {horizon: {"station": 1, "spatial": 2} for horizon in HORIZONS}
        (folder / "radii.json").write_text(json.dumps(radii))

        rows = []
        for horizon in HORIZONS:
            issues = self.times[:1] if horizon == 24 else self.times[:2]
            for issue in issues:
                for station in self.meta.index:
                    rows.append({
                        "issue": issue,
                        "location_id": station,
                        "kind": "station",
                        "horizon": horizon,
                        "lower": 5,
                        "estimate": 10,
                        "upper": 15,
                        "actual": 999,
                    })
        pd.DataFrame(rows).to_csv(folder / "predictions.csv.gz", index=False)

    def test_grid_files_use_forecasts_and_one_common_issue(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self._write_grid_inputs(folder)
            export(folder)

            for horizon in HORIZONS:
                path = folder / "grid" / f"grid_{horizon}h.json"
                payload = json.loads(path.read_text())
                self.assertEqual(payload["issue_utc"], self.times[0].isoformat())
                self.assertEqual(payload["horizon_hours"], horizon)
                marker = payload["stations"][0]
                self.assertNotIn("actual", marker)
                self.assertEqual(marker["estimate"], 10)
                self.assertEqual(marker["lower"], 4)
                self.assertEqual(marker["upper"], 16)

                grid = payload["grid"]
                cells = payload["cells"]
                self.assertEqual(len(cells), grid["width"] * grid["height"])
                self.assertIn(None, cells)
                self.assertTrue(any(cell is not None for cell in cells))

    def test_grouped_grid_uses_separate_spatial_and_station_profiles(self):
        from vayupath.ml.grid import map_payload

        stations = self.meta.reset_index().assign(lower=5, estimate=10, upper=15)
        profiles = {"station": {"factors": {"all": [0.5, 1]}},
                    "spatial": {"factors": {"all": [0.8, 2]}}}
        payload = map_payload(self.times[0], 6, stations, profiles)
        cell = next(cell for cell in payload["cells"] if cell is not None)
        self.assertEqual(cell[:3], [10, 2, 30])
        self.assertEqual(payload["stations"][0]["upper"], 20)
        self.assertIn(None, payload["cells"])

    def test_interval_score_charges_for_width_and_misses(self):
        from vayupath.ml.spatial_backtest import score

        rows = pd.DataFrame({
            "kind": "station", "nearest_km": 0, "actual": [10, 24],
            "estimate": 15, "lower": 10, "upper": 20,
            "old_lower": 10, "old_upper": 20,
            "previous_lower": 10, "previous_upper": 20,
            "cal_lower": 10, "cal_upper": 24,
        })
        metrics = score(rows)
        self.assertAlmostEqual(metrics["previous_interval_score"], 30)
        self.assertAlmostEqual(metrics["cal_interval_score"], 14)
        self.assertEqual(metrics["previous_coverage"], 0.5)
        self.assertEqual(metrics["cal_coverage"], 1)

    def test_only_nearby_reporting_donors_can_signal_a_spike(self):
        sites = [[0, 0], [10, 0], [10.01, 0], [1, 0]]
        forecasts = [[5, 10, 15], [15, 20, 250], [10, 25, 400], [np.nan] * 3]
        result = interpolate(sites, forecasts, [[0, 0], [50, 0]])
        self.assertEqual(result.nearby_upper.iloc[0], 250)
        self.assertEqual(result.upper.iloc[0], 15)
        self.assertTrue(pd.isna(result.nearby_upper.iloc[1]))

    def test_grid_exports_severe_bounds_separately(self):
        from vayupath.ml.grid import map_payload

        stations = self.meta.reset_index().assign(lower=50, estimate=100, upper=160)
        base = {"factors": {"all": [1, 1]}}
        profiles = {"station": base, "spatial": base}
        original = map_payload(self.times[0], 6, stations, profiles)
        severe = {"source": "severe", "margin": 50}
        profiles["severe"] = {"station": severe, "spatial": severe}
        updated = map_payload(self.times[0], 6, stations, profiles)
        limits = updated.pop("severe")
        self.assertEqual(original, updated)
        self.assertEqual(limits["station_upper"][10], 300)
        self.assertTrue(limits["cell_upper"])
        for index, upper in limits["cell_upper"].items():
            self.assertIsNotNone(original["cells"][index])
            self.assertEqual(upper, 300)
