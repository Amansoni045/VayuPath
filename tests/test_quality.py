import unittest
from datetime import UTC, datetime, timedelta

from vayupath.quality import clean_air, clean_weather
from vayupath.sources import VARIABLES

FETCHED_AT = datetime(2026, 1, 1, 3, 40, tzinfo=UTC)
CPCB_ROW = {
    "city": "Delhi", "station": "Example", "pollutant_id": "PM2.5",
    "last_update": "01-01-2026 09:00:00", "pollutant_avg": "120",
}


def weather_fixture():
    start = FETCHED_AT.replace(minute=0)
    times = [(start + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M") for hour in range(26)]
    return {
        "utc_offset_seconds": 0, "hourly_units": VARIABLES.copy(),
        "hourly": {"time": times, **{field: [10] * 26 for field in VARIABLES}},
    }


class QualityTests(unittest.TestCase):
    def test_ist_and_duplicate(self):
        rows, report = clean_air([CPCB_ROW, CPCB_ROW], "Delhi", FETCHED_AT)
        self.assertEqual(rows, [("Example", FETCHED_AT - timedelta(minutes=10), 120.0)])
        self.assertEqual(report["rejected"], {"duplicate": 1})

    def test_missing_is_different_from_zero(self):
        averages = [None, "NA", "-1", "NaN", "inf", "0"]
        raw = [dict(CPCB_ROW, pollutant_avg=value) for value in averages]
        rows, report = clean_air(raw, "Delhi", FETCHED_AT)
        self.assertEqual(rows[0][-1], 0)
        self.assertEqual(report["rejected"]["invalid_average"], 5)

    def test_cpcb_fallback_filters_stale_rows_after_deduplication(self):
        cutoff = dict(CPCB_ROW, last_update="01-01-2026 06:10:00")
        stale = dict(CPCB_ROW, station="Old", last_update="01-01-2026 06:09:00")
        raw = [cutoff, stale, stale]
        all_rows, _ = clean_air(raw, "Delhi", FETCHED_AT)
        fresh, report = clean_air(raw, "Delhi", FETCHED_AT, fresh_only=True)

        self.assertEqual(len(all_rows), 2)
        self.assertEqual(fresh, [all_rows[0]])
        self.assertEqual(report["stations"], 1)
        self.assertEqual(report["oldest_update_minutes"], 181)
        self.assertEqual(report["rejected"], {"stale": 1, "duplicate": 1})

    def test_future_and_wrong_pollutant(self):
        future_row = dict(CPCB_ROW, last_update="01-01-2026 10:00:00")
        pm10_row = dict(CPCB_ROW, pollutant_id="PM10")
        raw = [future_row, pm10_row]
        rows, report = clean_air(raw, "Delhi", FETCHED_AT)
        self.assertFalse(rows)
        self.assertEqual(report["rejected"], {"future_update": 1, "wrong_city_or_pollutant": 1})

    def test_only_next_24_hours(self):
        rows = clean_weather(weather_fixture(), FETCHED_AT)
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows[0][0], FETCHED_AT.replace(hour=4, minute=0))

    def test_bad_wind_unit(self):
        payload = weather_fixture()
        payload["hourly_units"]["wind_speed_10m"] = "km/h"
        with self.assertRaises(ValueError):
            clean_weather(payload, FETCHED_AT)

    def test_missing_hour(self):
        payload = weather_fixture()
        payload["hourly"]["time"][5] = payload["hourly"]["time"][6]
        with self.assertRaises(ValueError):
            clean_weather(payload, FETCHED_AT)
