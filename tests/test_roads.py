import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from vayupath.roads import read_grids, road_speed


class RoadTests(unittest.TestCase):
    def test_walk_and_drive_assumptions(self):
        self.assertEqual(road_speed("footway", "walk"), 4.8)
        self.assertEqual(road_speed("primary_link", "drive"), 35)
        self.assertEqual(road_speed("unknown", "drive"), 20)

    def test_mixed_issue_times_are_rejected(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            grid = {
                "grid": {"width": 1, "height": 1},
                "cells": [None],
                "cell_fields": ["estimate", "lower", "upper", "nearest_km"],
                "unit": "µg/m³",
                "mode": "historical_replay",
                "method": "idw_grouped_v2",
                "issue_utc": "2026-11-21T17:30:00Z",
            }
            for horizon in (1, 3, 6, 24):
                grid["horizon_hours"] = horizon
                path = folder / f"grid_{horizon}h.json"
                path.write_text(json.dumps(grid))
            self.assertEqual(len(read_grids(folder)), 4)
            grid["issue_utc"] = "2026-11-21T18:30:00Z"
            path.write_text(json.dumps(grid))
            with self.assertRaisesRegex(ValueError, "issue_utc"):
                read_grids(folder)
