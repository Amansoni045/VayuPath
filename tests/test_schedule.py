import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from vayupath.collect import pending_batches, refresh_cities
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

    def test_refresh_only_expiring_or_fallback_cities_after_cooldown(self):
        db = Mock()
        slot = datetime(2026, 1, 1, 11, tzinfo=UTC)
        now = slot + timedelta(minutes=27)
        db.execute.return_value = [
            ("Delhi", slot, now - timedelta(hours=2.5)),
            ("Noida", slot, None),
            ("Ghaziabad", slot, now - timedelta(hours=1)),
            ("Faridabad", now - timedelta(minutes=5), None),
        ]
        self.assertEqual(refresh_cities(db, slot, slot), [])
        self.assertEqual(refresh_cities(db, slot, now), ["Delhi", "Noida"])

    def test_refresh_after_ninety_minutes_in_new_bucket(self):
        db = Mock()
        slot = datetime(2026, 1, 1, 11, tzinfo=UTC)
        now = slot + timedelta(minutes=41)
        db.execute.return_value = [
            ("Delhi", slot, now - timedelta(minutes=91)),
            ("Noida", slot, now - timedelta(minutes=90)),
            ("Ghaziabad", now - timedelta(minutes=12), now - timedelta(hours=2)),
        ]
        self.assertEqual(refresh_cities(db, slot, now), ["Delhi"])
        self.assertEqual(db.execute.call_args.args[1][-1], slot + timedelta(minutes=40))
