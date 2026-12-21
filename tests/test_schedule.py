import unittest
from datetime import UTC, datetime
from unittest.mock import Mock

from vayupath.collect import pending_batches
from vayupath.sources import CITIES


class ScheduleTests(unittest.TestCase):
    def pending(self, rows):
        db = Mock()
        db.execute.return_value = rows
        slot = datetime(2026, 1, 1, 11, tzinfo=UTC)
        result = pending_batches(db, slot)
        self.assertEqual(db.execute.call_args.args[1], (slot,))
        return result

    def test_new_hour(self):
        self.assertEqual(len(self.pending([])), 2 * len(CITIES))

    def test_full_hour(self):
        rows = [(city, src) for city in CITIES for src in ("openaq", "open_meteo")]
        self.assertEqual(self.pending(rows), [])

    def test_partial_hour_with_fallback(self):
        rows = [(city, src) for city in CITIES for src in ("cpcb", "open_meteo")]
        rows.remove(("Delhi", "open_meteo"))
        rows.remove(("Noida", "cpcb"))
        self.assertCountEqual(self.pending(rows), [("Delhi", "open_meteo"), ("Noida", "air")])
