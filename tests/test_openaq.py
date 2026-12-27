import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

from vayupath.collect import collect_air, refresh_openaq
from vayupath.quality import clean_openaq, IST
from vayupath.sources import station_city, discover_stations


def sample(age=1, value=0, unit="µg/m³", fetched_at=None):
    station = {
        "id": 2, "name": "Example, New Delhi - DPCC",
        "coordinates": {"latitude": 28.6, "longitude": 77.2},
        "sensors": [{"id": 3, "parameter": {"name": "pm25", "units": unit}}],
    }
    measured_at = (fetched_at or datetime.now(UTC)) - timedelta(hours=age)
    reading = {
        "locationsId": 2,
        "sensorsId": 3,
        "datetime": {"utc": measured_at.isoformat()},
        "value": value,
    }
    return {"station": station, "readings": [reading]}


class OpenAQTests(unittest.TestCase):
    @patch("vayupath.collect.save")
    @patch("vayupath.collect.openaq_snapshot")
    def test_refresh_saves_only_newer_measurements(self, snapshot, save):
        now = datetime.now(UTC)
        db = Mock()
        db.execute.return_value = [(2, now - timedelta(hours=1))]
        snapshot.return_value = [sample(fetched_at=now)]
        refresh_openaq(db, None, "Delhi", {}, "test", now)
        save.assert_not_called()
        snapshot.return_value = [sample(age=0.5, fetched_at=now)]
        refresh_openaq(db, None, "Delhi", {}, "test", now)
        self.assertEqual(len(save.call_args.args[-1]), 1)

    def test_city_labels(self):
        self.assertEqual(station_city("Park, Greater Noida - UPPCB"), "Greater Noida")
        self.assertEqual(station_city("Sector - 62, Noida, UP - IMD"), "Noida")
        self.assertIsNone(station_city("Near Delhi, Khora - UPPCB"))

    @patch("vayupath.sources.openaq_pages")
    def test_discovery(self, mock_pages):
        station = dict(sample()["station"], country={"code": "IN"}, provider={"name": "CPCB"},
                       isMobile=False, isMonitor=True)
        mock_pages.return_value = [station, station, dict(station, id=4, isMobile=True)]
        self.assertEqual(list(discover_stations(None, "test")["Delhi"]), [2])

    def test_validation(self):
        snapshot = [
            sample(age=2, value=95),
            sample(),
            sample(age=-1),
            sample(age=4),
            sample(value=-2),
            sample(unit="ppm"),
            sample(value="NaN"),
        ]
        rows, report = clean_openaq(snapshot, "Delhi", datetime.now(UTC))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].pm25, 0)
        self.assertEqual(report["rejected"], {
            "duplicate_location": 1,
            "future": 1,
            "stale": 1,
            "invalid_record": 2,
            "wrong_parameter_or_unit": 1,
        })

    def test_newest_valid_reading_wins_across_sensors(self):
        fetched_at = datetime(2026, 1, 1, 12, tzinfo=UTC)
        item = sample(age=1, value=40, fetched_at=fetched_at)
        station = item["station"]
        station["sensors"].append(dict(station["sensors"][0], id=4))
        older = sample(age=2, value=70, fetched_at=fetched_at)["readings"][0]
        item["readings"].append(dict(older, sensorsId=4))

        rows, report = clean_openaq([item], "Delhi", fetched_at)
        newest_time = fetched_at - timedelta(hours=1)
        self.assertEqual(rows, [(2, station["name"], 28.6, 77.2, 3, newest_time, 40)])
        self.assertEqual(report["rejected"], {"duplicate_location": 1})

    def test_three_hour_cutoff(self):
        fetched_at = datetime(2026, 1, 1, 12, tzinfo=UTC)
        snapshot = [sample(age=3, fetched_at=fetched_at)]
        rows, report = clean_openaq(snapshot, "Delhi", fetched_at)
        self.assertEqual(len(rows), 1)
        self.assertEqual(report["oldest_update_minutes"], 180)

        one_second_later = fetched_at + timedelta(seconds=1)
        rows, report = clean_openaq(snapshot, "Delhi", one_second_later)
        self.assertEqual(rows, [])
        self.assertEqual(report["rejected"], {"stale": 1})
        self.assertEqual(report["newest_measurement_utc"], (fetched_at - timedelta(hours=3)).isoformat())

    @patch("vayupath.sources.fetch")
    def test_empty_city_retries_state_and_keeps_only_requested_city(self, fetch):
        now = datetime.now(IST)
        row = {"station": "A", "city": "Noida", "pollutant_id": "PM2.5",
               "avg_value": "45", "last_update": now.strftime("%d-%m-%Y %H:%M:%S")}
        fetch.side_effect = [
            {"total": 0, "records": []},
            {"total": 2, "records": [dict(row, city="Greater Noida"), row]},
        ]
        source, _, raw, report, rows = collect_air(None, "Noida", None, "", "")
        self.assertEqual(source, "cpcb")
        self.assertEqual(raw, [row])
        self.assertEqual(len(rows), 1)
        self.assertEqual(report["city_attempt"]["received"], 0)
        params = fetch.call_args.args[2]
        self.assertEqual(params["filters[state]"], "Uttar Pradesh")
        self.assertNotIn("filters[city]", params)

    @patch("vayupath.collect.air_snapshot")
    def test_state_retry_after_city_error_still_rejects_stale_data(self, snapshot):
        old = datetime.now(IST) - timedelta(hours=4)
        row = {"station": "A", "city": "Delhi", "pollutant_id": "PM2.5",
               "avg_value": "45", "last_update": old.strftime("%d-%m-%Y %H:%M:%S")}
        snapshot.side_effect = [RuntimeError(), [row]]
        _, _, _, report, rows = collect_air(None, "Delhi", None, "", "")
        self.assertEqual(rows, [])
        self.assertEqual(report["rejected"], {"stale": 1})
        self.assertEqual(report["city_attempt"]["error"], "RuntimeError")

    @patch("vayupath.collect.air_snapshot")
    @patch("vayupath.collect.openaq_snapshot")
    def test_primary_then_fallback(self, mock_openaq, mock_cpcb):
        mock_openaq.return_value = [sample(), {"error": "Timeout", "readings": []}]
        self.assertEqual(collect_air(None, "Delhi", {}, "", "")[0], "openaq")
        mock_cpcb.assert_not_called()
        mock_openaq.return_value = [sample(5)]
        now = datetime.now(IST)
        row = {"station": "Example", "city": "Delhi", "pollutant_id": "PM2.5",
               "avg_value": "15", "last_update": now.strftime("%d-%m-%Y %H:%M:%S")}
        stale_time = now - timedelta(hours=4)
        stale_row = dict(row, last_update=stale_time.strftime("%d-%m-%Y %H:%M:%S"))
        mock_cpcb.return_value = [row, stale_row]
        source, _, _, report, rows = collect_air(None, "Delhi", {}, "", "")
        self.assertEqual(source, "cpcb")
        self.assertEqual(len(rows), 1)
        self.assertEqual(report["rejected"]["stale"], 1)

        mock_cpcb.return_value = []
        self.assertEqual(collect_air(None, "Delhi", None, "", "")[-1], [])
