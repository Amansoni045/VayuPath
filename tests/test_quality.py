import unittest
from datetime import UTC, datetime, timedelta

from vayupath.quality import clean_air, clean_weather
from vayupath.sources import VARIABLES

FETCHED = datetime(2026, 1, 1, 3, 40, tzinfo=UTC)
ROW = {
    "city": "Delhi", "station": "Example", "pollutant_id": "PM2.5",
    "last_update": "01-01-2026 09:00:00", "pollutant_avg": "120",
}


def weather_fixture():
    start = FETCHED.replace(minute=0)
    times = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(26)]
    return {
        "utc_offset_seconds": 0, "hourly_units": VARIABLES.copy(),
        "hourly": {"time": times, **{field: [10] * 26 for field in VARIABLES}},
    }


class QualityTests(unittest.TestCase):
    def test_ist_and_duplicate(self):
        rows, report = clean_air([ROW, ROW], "Delhi", FETCHED)
        self.assertEqual(rows, [("Example", FETCHED - timedelta(minutes=10), 120.0)])
        self.assertEqual(report["rejected"], {"duplicate": 1})

    def test_missing_is_different_from_zero(self):
        raw = [dict(ROW, pollutant_avg=x) for x in [None, "NA", "-1", "NaN", "inf", "0"]]
        rows, report = clean_air(raw, "Delhi", FETCHED)
        self.assertEqual(rows[0][-1], 0)
        self.assertEqual(report["rejected"]["invalid_average"], 5)

    def test_future_and_wrong_pollutant(self):
        raw = [dict(ROW, last_update="01-01-2026 10:00:00"), dict(ROW, pollutant_id="PM10")]
        rows, report = clean_air(raw, "Delhi", FETCHED)
        self.assertFalse(rows)
        self.assertEqual(report["rejected"], {"future_update": 1, "wrong_city_or_pollutant": 1})

    def test_only_next_24_hours(self):
        rows = clean_weather(weather_fixture(), FETCHED)
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows[0][0], FETCHED.replace(hour=4, minute=0))

    def test_bad_wind_unit(self):
        payload = weather_fixture()
        payload["hourly_units"]["wind_speed_10m"] = "km/h"
        with self.assertRaises(ValueError):
            clean_weather(payload, FETCHED)

    def test_missing_hour(self):
        payload = weather_fixture()
        payload["hourly"]["time"][5] = payload["hourly"]["time"][6]
        with self.assertRaises(ValueError):
            clean_weather(payload, FETCHED)
