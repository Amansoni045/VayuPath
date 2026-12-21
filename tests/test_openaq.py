import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from vayupath.collect import collect_air
from vayupath.quality import clean_openaq, IST
from vayupath.sources import station_city, discover_stations


def sample(age=1, value=0, unit="µg/m³"):
    station = {
        "id": 2, "name": "Example, New Delhi - DPCC",
        "coordinates": {"latitude": 28.6, "longitude": 77.2},
        "sensors": [{"id": 3, "parameter": {"name": "pm25", "units": unit}}],
    }
    ts = datetime.now(UTC) - timedelta(hours=age)
    return {"station": station, "readings": [{
        "locationsId": 2, "sensorsId": 3, "datetime": {"utc": ts.isoformat()}, "value": value
    }]}


class OpenAQTests(unittest.TestCase):
    def test_city_labels(self):
        self.assertEqual(station_city("Park, Greater Noida - UPPCB"), "Greater Noida")
        self.assertEqual(station_city("Sector - 62, Noida, UP - IMD"), "Noida")
        self.assertIsNone(station_city("Near Delhi, Khora - UPPCB"))

    @patch("vayupath.sources.openaq_pages")
    def test_discovery(self, pages):
        station = dict(sample()["station"], country={"code": "IN"}, provider={"name": "CPCB"},
                       isMobile=False, isMonitor=True)
        pages.return_value = [station, station, dict(station, id=4, isMobile=True)]
        self.assertEqual(list(discover_stations(None, "test")["Delhi"]), [2])

    def test_validation(self):
        items = [sample(2), sample(), sample(-1), sample(4), sample(value=-2),
                 sample(unit="ppm"), sample(value="NaN")]
        rows, report = clean_openaq(items, "Delhi", datetime.now(UTC))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][-1], 0)
        self.assertEqual(report["rejected"], {"duplicate_location": 1, "future": 1,
                         "stale": 1, "invalid_record": 2, "wrong_parameter_or_unit": 1})

    @patch("vayupath.collect.air_snapshot")
    @patch("vayupath.collect.openaq_snapshot")
    def test_primary_then_fallback(self, primary, fallback):
        primary.return_value = [sample(), {"error": "Timeout", "readings": []}]
        self.assertEqual(collect_air(None, "Delhi", {}, "", "")[0], "openaq")
        fallback.assert_not_called()
        primary.return_value = [sample(5)]
        now = datetime.now(IST)
        row = {"station": "Example", "city": "Delhi", "pollutant_id": "PM2.5",
               "avg_value": "15", "last_update": now.strftime("%d-%m-%Y %H:%M:%S")}
        fallback.return_value = [row, dict(row, last_update=(now - timedelta(hours=4)).strftime(
            "%d-%m-%Y %H:%M:%S"))]
        source, _, _, report, rows = collect_air(None, "Delhi", {}, "", "")
        self.assertEqual((source, len(rows), report["rejected"]["stale"]), ("cpcb", 1, 1))
        fallback.return_value = []
        self.assertEqual(collect_air(None, "Delhi", None, "", "")[-1], [])
