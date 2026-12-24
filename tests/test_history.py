import csv
import json
import unittest
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from vayupath.clean_history import HOUR, build, clean_chunk, flag_runs
from vayupath.history import download, raw_path, windows, write_json

START = datetime(2024, 1, 1, tzinfo=UTC)


def reading(hour, value=10):
    start = START + hour * HOUR
    return {
        "parameter": {"name": "pm25", "units": "µg/m³"},
        "period": {
            "datetimeFrom": {"utc": start.isoformat()},
            "datetimeTo": {"utc": (start + HOUR).isoformat()},
        },
        "value": value,
    }


class HistoryTests(unittest.TestCase):
    def test_windows_cover_range_once(self):
        middle = START + timedelta(days=28)
        end = middle + HOUR
        self.assertEqual(list(windows(START, end)), [(START, middle), (middle, end)])

    @patch("vayupath.history.sleep")
    @patch("vayupath.history.openaq_pages", return_value=[])
    def test_resume_skips_cached_empty_chunks(self, pages, sleep):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            end = START + timedelta(days=29)
            write_json(root / "registry.json", {
                "start": START.isoformat(),
                "end": end.isoformat(),
                "sensors": [{"sensor_id": 1, "city": "Delhi"}],
            })
            write_json(raw_path(root, 1, START), {"sensor_id": 1, "results": []})
            download(root, START, end, "test")
            download(root, START, end, "test")

            pages.assert_called_once()
            sleep.assert_called_once()
            self.assertTrue(raw_path(root, 1, START + timedelta(days=28)).exists())

    def test_zero_peak_padding_and_duplicate(self):
        counts = Counter()
        readings = [
            reading(-1),
            reading(0, 0),
            reading(0, 3),
            reading(1, 800),
            reading(2, None),
            reading(3, -1),
            reading(4),
        ]
        rows = clean_chunk(readings, START, START + 4 * HOUR, counts)
        self.assertEqual([row["pm25_ug_m3"] for row in rows.values()], [0, 800])
        self.assertIn("conflict", rows[START]["flags"])
        self.assertEqual(counts["padding"], 2)
        self.assertEqual(counts["duplicate"], 1)
        self.assertEqual(counts["negative"], 1)
        self.assertEqual(counts["invalid_record"], 1)

    def test_units_interval_and_partial_hour(self):
        wrong_unit = reading(0)
        wrong_unit["parameter"]["units"] = "ppm"
        zero_duration = reading(1)
        zero_duration["period"]["datetimeTo"]["utc"] = (START + HOUR).isoformat()
        partial = dict(reading(2), coverage={"percentComplete": 75})
        rows = clean_chunk([wrong_unit, zero_duration, partial], START, START + 3 * HOUR, Counter())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[START + 2 * HOUR]["flags"], ["partial"])

    def test_flat_run_stops_at_gap(self):
        readings = [reading(hour) for hour in [0, 1, 2, 3, 4, 5, 7]]
        rows = clean_chunk(readings, START, START + 8 * HOUR, Counter())
        flag_runs(list(rows.values()))
        flagged = [hour for hour, row in rows.items() if "flat_run" in row["flags"]]
        self.assertEqual(flagged, [START + hour * HOUR for hour in range(6)])

    def test_flat_run_resets_when_value_changes(self):
        readings = [reading(hour, 10) for hour in range(5)]
        readings.extend(reading(hour, 20) for hour in range(5, 12))
        rows = clean_chunk(readings, START, START + 12 * HOUR, Counter())
        flag_runs(list(rows.values()))
        for hour, row in enumerate(rows.values()):
            expected = ["flat_run"] if hour >= 5 else []
            self.assertEqual(row["flags"], expected)

    def test_offline_rebuild_includes_empty_sensor(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            write_json(root / "registry.json", {
                "start": START.isoformat(), "end": (START + 3 * HOUR).isoformat(),
                "sensors": [{"sensor_id": 1}, {"sensor_id": 2}],
            })
            for sensor_id, rows in [(1, [reading(0), reading(2)]), (2, [])]:
                write_json(raw_path(root, sensor_id, START), {"sensor_id": sensor_id, "results": rows})
            csv_path = root / "hourly.csv"
            report_path = root / "quality.json"
            build(root)
            first_csv = csv_path.read_bytes()
            first_report = report_path.read_bytes()

            build(root)
            self.assertEqual(csv_path.read_bytes(), first_csv)
            self.assertEqual(report_path.read_bytes(), first_report)

            reports = json.loads(first_report)
            self.assertEqual(reports[0]["interior_gaps"], 1)
            self.assertEqual(reports[1]["missing_hours"], 3)
            with csv_path.open() as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 2)
