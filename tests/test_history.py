"""Synthetic hourly data only. No API, secrets or database required."""

import csv
import json
import unittest
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from vayupath.clean_history import HOUR, build, clean_chunk, flag_runs
from vayupath.history import raw_path, windows, write_json

START = datetime(2024, 1, 1, tzinfo=UTC)


def reading(hour, value=10):
    start = START + hour * HOUR
    return {
        "parameter": {"name": "pm25", "units": "µg/m³"},
        "period": {"datetimeFrom": {"utc": start.isoformat()},
                   "datetimeTo": {"utc": (start + HOUR).isoformat()}},
        "value": value,
    }


class HistoryTests(unittest.TestCase):
    def test_windows_cover_range_once(self):
        middle = START + timedelta(days=28)
        end = middle + HOUR
        self.assertEqual(list(windows(START, end)), [(START, middle), (middle, end)])

    def test_zero_peak_padding_and_duplicate(self):
        counts = Counter()
        rows = clean_chunk([reading(-1), reading(0, 0), reading(0, 3), reading(1, 800),
                            reading(2, None), reading(3, -1), reading(4)],
                           START, START + 4 * HOUR, counts)
        self.assertEqual([r["pm25_ug_m3"] for r in rows.values()], [0, 800])
        self.assertIn("conflict", rows[START]["flags"])
        self.assertEqual((counts["padding"], counts["duplicate"], counts["negative"],
                          counts["invalid_record"]), (2, 1, 1, 1))

    def test_units_interval_and_partial_hour(self):
        bad = reading(0)
        bad["parameter"]["units"] = "ppm"
        short = reading(1)
        short["period"]["datetimeTo"]["utc"] = (START + HOUR).isoformat()
        partial = dict(reading(2), coverage={"percentComplete": 75})
        rows = clean_chunk([bad, short, partial], START, START + 3 * HOUR, Counter())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[START + 2 * HOUR]["flags"], ["partial"])

    def test_flat_run_stops_at_gap(self):
        rows = clean_chunk([reading(i) for i in [0, 1, 2, 3, 4, 5, 7]],
                           START, START + 8 * HOUR, Counter())
        flag_runs(list(rows.values()))
        self.assertEqual(sum("flat_run" in r["flags"] for r in rows.values()), 6)

    def test_offline_rebuild_includes_empty_sensor(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "registry.json", {
                "start": START.isoformat(), "end": (START + 3 * HOUR).isoformat(),
                "sensors": [{"sensor_id": 1}, {"sensor_id": 2}],
            })
            for sid, rows in [(1, [reading(0), reading(2)]), (2, [])]:
                write_json(raw_path(root, sid, START), {"sensor_id": sid, "results": rows})
            build(root)
            build(root)
            reports = json.loads((root / "quality.json").read_text())
            self.assertEqual(reports[0]["interior_gaps"], 1)
            self.assertEqual(reports[1]["missing_hours"], 3)
            with (root / "hourly.csv").open() as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 2)
