import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from vayupath.ml.live import HOUR, VARIABLES, build_grid, read_inputs


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.now = pd.Timestamp("2026-12-27T01:15:00Z")
        self.db = Mock()
        self.air = [("Delhi", 28.6, 77 + i / 100, self.now - HOUR, None) for i in range(5)]
        self.weather = [("Delhi", self.now.floor("h"), self.now - HOUR, dict.fromkeys(VARIABLES, 5))]

    def inputs(self):
        self.db.execute.side_effect = [Mock(fetchall=lambda: self.air), Mock(fetchall=lambda: self.weather)]
        return read_inputs(self.db, self.now)

    def test_exclude_stale_future_and_invalid_locations(self):
        self.air.extend([
            ("Delhi", 28.6, 77.2, self.now - 4 * HOUR, 100),
            ("Delhi", 28.6, 77.3, self.now + HOUR, 100),
            ("Delhi", None, 77.4, self.now, 100),
            ("Delhi", 28.6, 77.5, self.now, 42),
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
