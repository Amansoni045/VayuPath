import unittest
from datetime import UTC, datetime
from unittest.mock import Mock

from vayupath.collect import pending_batches
from vayupath.sources import CITIES


class ScheduleTests(unittest.TestCase):
    def pending(self, saved_batches):
        db = Mock()
        db.execute.return_value = saved_batches
        slot = datetime(2026, 1, 1, 11, tzinfo=UTC)
        pending = pending_batches(db, slot)
        self.assertEqual(db.execute.call_args.args[1], (slot,))
        return pending

    def test_new_hour(self):
        self.assertEqual(len(self.pending([])), 2 * len(CITIES))

    def test_full_hour(self):
        saved_batches = [(city, source) for city in CITIES for source in ("openaq", "open_meteo")]
        self.assertEqual(self.pending(saved_batches), [])

    def test_partial_hour_with_fallback(self):
        saved_batches = [(city, source) for city in CITIES for source in ("cpcb", "open_meteo")]
        saved_batches.remove(("Delhi", "open_meteo"))
        saved_batches.remove(("Noida", "cpcb"))
        self.assertCountEqual(self.pending(saved_batches), [("Delhi", "open_meteo"), ("Noida", "air")])
