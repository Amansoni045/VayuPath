"""Offline spatial checks. No network calls or historical files required."""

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
            "location_id": [10, 20, 30, 40, 50], "city": "Delhi",
            "longitude": [77.1, 77.1, 77.2, 77.3, 77.4], "latitude": 28.6,
        }).set_index("location_id")
        self.times = pd.date_range("2026-01-01 00:30", periods=96, freq="h", tz="UTC")
        self.air = pd.DataFrame({i: np.arange(96, dtype=float) + i for i in self.meta.index},
                                index=self.times)

    def test_trend_and_exact_match(self):
        sites = [[0, 0], [10, 0], [0, 10]]
        forecasts = [[5, 10, 15], [15, 20, 25], [25, 30, 35]]
        out = interpolate(sites, forecasts, [[2, 2], [10, 0]])
        self.assertAlmostEqual(out.estimate.iloc[0], 16)
        self.assertNotAlmostEqual(out.idw.iloc[0], 16)
        np.testing.assert_allclose(out.loc[1, BOUNDS], forecasts[1])

    def test_missing_donors_coincident_sites_and_distance_limit(self):
        forecasts = [[5, 10, 15], [15, 20, 25], [np.nan] * 3]
        out = interpolate([[0, 0], [0, 0], [24, 0]], forecasts, [[0, 0], [24, 0]])
        self.assertEqual(out.estimate.iloc[0], 15)
        self.assertEqual(out.nearest_km.iloc[1], 24)
        self.assertTrue(out.loc[1, BOUNDS].isna().all())
        empty = interpolate([[0, 0]], [[np.nan] * 3], [[1, 1]])
        self.assertTrue(empty.isna().all().all())

    def test_block_roles_never_overlap(self):
        groups = station_groups(self.meta, folds=3)
        self.assertEqual(groups[10], groups[20])
        seen = []
        for _, donors, cal, held in partitions(groups):
            self.assertFalse(set(donors) & (set(cal) | set(held)))
            self.assertFalse(set(cal) & set(held))
            seen.extend(held)
        self.assertCountEqual(seen, self.meta.index)

    def test_hidden_sensor_cannot_enter_neighbour_features(self):
        donors = self.meta.index[2:]
        changed = self.air.copy()
        changed[[10, 20]] = 999.0
        before = donor_examples(self.air, self.air, self.meta, donors, None, 6)
        after = donor_examples(changed, changed, self.meta, donors, None, 6)
        for a, b in zip(before, after):
            pd.testing.assert_frame_equal(a, b)

    def test_windows_leave_label_availability_gap(self):
        clock = pd.date_range("2026-01-01", periods=90 * 24, freq="h", tz="UTC")
        cal, test = time_windows(clock)
        delay = (max(HORIZONS) + DEFAULT_DELAY + LABEL_LOOKAHEAD) * HOUR
        self.assertLess(cal[-1] + delay, test[0])
        self.assertLessEqual(test[-1] + delay, clock[-1])
        with self.assertRaises(ValueError):
            time_windows(self.times)

    @patch("vayupath.ml.station_forecasts.quantile")
    def test_hidden_values_do_not_set_their_own_spatial_calibration(self, quantile):
        meta = self.meta.assign(longitude=[77.1, 77.1, 77.14, 77.14, 77.18])
        groups = pd.Series([0, 0, 1, 1, 2], index=meta.index)
        windows = self.times[48:56], self.times[80:82]
        quantile.return_value.fit.return_value.predict.side_effect = lambda frame: frame.last_pm.to_numpy()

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
        info, x = donor_examples(self.air, self.air, self.meta, donors, None, 6)
        cal, test = self.times[48:52], self.times[80:82]
        info.loc[info.issue.isin(test), "actual"] = np.nan
        quantile.return_value.fit.return_value.predict.side_effect = lambda frame: np.ones(len(frame))
        predictions = fit_forecasts(info, x, cal, test)
        train_x, _ = quantile.return_value.fit.call_args.args
        self.assertTrue(info.loc[train_x.index, "label_ready"].lt(cal[0]).all())
        self.assertEqual(len(predictions), (len(cal) + len(test)) * len(donors))
        result = target_rows(predictions, self.meta, self.air, donors, self.meta.index[:2], test, 6, True)
        self.assertEqual(result.actual.iloc[0], self.air.loc[self.times[86], 10])
        self.assertEqual(result.estimate.iloc[0], 1)
        with self.assertRaises(ValueError):
            fit_forecasts(info, x, cal, self.times[53:55])

    def test_grid_files_use_forecasts_and_one_common_issue(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.meta.to_csv(folder / "stations.csv")
            config = {"horizons": list(HORIZONS), "target_coverage": TARGET, "neighbours": K,
                      "distance_scale_km": DISTANCE_SCALE_KM, "max_distance_km": MAX_DISTANCE_KM}
            (folder / "config.json").write_text(json.dumps(config))
            radii = {h: {"station": 1, "spatial": 2} for h in HORIZONS}
            (folder / "radii.json").write_text(json.dumps(radii))
            rows = [
                {"issue": t, "location_id": station, "kind": "station", "horizon": h,
                 "lower": 5, "estimate": 10, "upper": 15, "actual": 999}
                for h in HORIZONS for t in self.times[:1 if h == 24 else 2] for station in self.meta.index
            ]
            pd.DataFrame(rows).to_csv(folder / "predictions.csv.gz", index=False)
            export(folder)
            for h in HORIZONS:
                path = folder / "grid" / f"grid_{h}h.json"
                payload = json.loads(path.read_text())
                self.assertEqual(payload["issue_utc"], self.times[0].isoformat())
                self.assertEqual(payload["horizon_hours"], h)
                self.assertNotIn("actual", payload["stations"][0])
                self.assertEqual(len(payload["cells"]), payload["grid"]["width"] * payload["grid"]["height"])
                self.assertIn(None, payload["cells"])
                self.assertTrue(any(row is not None for row in payload["cells"]))
