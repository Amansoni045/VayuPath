"""Collect one batch on explicit invocation. Importing this module does no I/O."""

import os
from datetime import UTC, datetime

import psycopg
from psycopg.types.json import Jsonb

from .quality import clean_air, clean_weather
from .sources import CITIES, air_snapshot, client, weather_snapshot


def save(db, source, city, slot, fetched_at, raw, report, rows):
    # A retry cannot replace an earlier forecast with information learned later.
    with db.transaction(), db.cursor() as cursor:
        cursor.execute("""
            INSERT INTO snapshots (source, city, slot, fetched_at, raw, quality)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (source, city, slot) DO NOTHING RETURNING id
        """, (source, city, slot, fetched_at, Jsonb(raw), Jsonb(report)))
        result = cursor.fetchone()
        if result is None:
            return "already stored"
        snapshot_id = result[0]
        if source == "cpcb":
            cursor.executemany(
                "INSERT INTO cpcb_averages (snapshot_id, station, updated_at, reported_avg) "
                "VALUES (%s, %s, %s, %s)",
                [(snapshot_id, *row) for row in rows],
            )
        else:
            cursor.executemany(
                "INSERT INTO weather_forecasts (snapshot_id, valid_at, variables) "
                "VALUES (%s, %s, %s)",
                [(snapshot_id, time, Jsonb(values)) for time, values in rows],
            )
    return "stored"


def main():
    key = os.environ["DATA_GOV_IN_API_KEY"]
    slot = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    failures = 0
    with client() as session, psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        for city in CITIES:
            for source in ("cpcb", "open_meteo"):
                try:
                    if source == "cpcb":
                        raw = air_snapshot(session, key, city)
                        fetched = datetime.now(UTC)
                        rows, report = clean_air(raw, city, fetched)
                    else:
                        raw = weather_snapshot(session, city)
                        fetched = datetime.now(UTC)
                        rows = clean_weather(raw, fetched)
                        report = {"hours": len(rows), "requested_lat_lon": CITIES[city]}
                    if not rows:
                        print(city, source, "no usable rows", report)
                        failures += 1
                        continue
                    status = save(db, source, city, slot, fetched, raw, report, rows)
                    print(city, source, status, report)
                except Exception as exc:
                    # Isolate failures without sending request URLs or database details to CI.
                    print(city, source, "failed", type(exc).__name__)
                    failures += 1
    if failures:
        raise SystemExit(f"{failures} source/city batches failed")


if __name__ == "__main__":
    main()
