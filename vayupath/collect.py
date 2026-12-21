"""Collect one batch on explicit invocation. Importing this module does no I/O."""

import os
from datetime import UTC, datetime

import psycopg
from psycopg.types.json import Jsonb

from .quality import MAX_AGE, clean_air, clean_openaq, clean_weather
from .sources import CITIES, air_snapshot, client, discover_stations, openaq_snapshot, weather_snapshot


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
        if source == "openaq":
            cursor.executemany("""
                INSERT INTO openaq_stations (location_id, station, city, latitude, longitude)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (location_id) DO UPDATE SET station = excluded.station,
                    city = excluded.city, latitude = excluded.latitude, longitude = excluded.longitude
            """, [(loc, name, city, lat, lon) for loc, name, lat, lon, *_ in rows])
            cursor.executemany("""
                INSERT INTO openaq_pm25
                    (snapshot_id, location_id, sensor_id, measured_at, pm25_ug_m3)
                VALUES (%s, %s, %s, %s, %s)
            """, [(snapshot_id, loc, sensor, ts, value)
                  for loc, _, _, _, sensor, ts, value in rows])
        elif source == "cpcb":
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


def collect_air(session, city, stations, openaq_key, cpcb_key):
    """Fallback per city only when no eligible primary reading remains."""
    primary = {"discovery_failed": True}
    if stations is not None:
        raw = openaq_snapshot(session, openaq_key, stations)
        fetched = datetime.now(UTC)
        rows, primary = clean_openaq(raw, city, fetched)
        if rows:
            return "openaq", fetched, raw, primary, rows

    print(city, "switching to CPCB", primary)
    raw = air_snapshot(session, cpcb_key, city)
    fetched = datetime.now(UTC)
    rows, report = clean_air(raw, city, fetched)
    fresh = [row for row in rows if fetched - row[1] <= MAX_AGE]
    if len(fresh) < len(rows):
        report["rejected"]["stale"] = len(rows) - len(fresh)
    report.update(openaq=primary, accepted=len(fresh), stations=len({r[0] for r in fresh}))
    return "cpcb", fetched, raw, report, fresh


def pending_batches(db, slot):
    """A committed air snapshot from either provider covers that city for the hour."""
    saved = db.execute("SELECT city, source FROM snapshots WHERE slot = %s", (slot,))
    done = {(city, "air" if source in ("openaq", "cpcb") else source)
            for city, source in saved}
    return [(city, kind) for city in CITIES for kind in ("air", "open_meteo")
            if (city, kind) not in done]


def main():
    openaq_key = os.environ.get("OPENAQ_API_KEY")
    key = os.environ["DATA_GOV_IN_API_KEY"]
    slot = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    failures = 0
    with client() as session, psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        pending = pending_batches(db, slot)
        print(slot.isoformat(), len(pending), "pending batches")
        if not pending:
            return
        stations = {}
        if any(kind == "air" for _, kind in pending):
            try:
                stations = discover_stations(session, openaq_key)
            except Exception as exc:
                print("OpenAQ discovery failed", type(exc).__name__)
        for city, source in pending:
            try:
                if source == "air":
                    source, fetched, raw, report, rows = collect_air(
                        session, city, stations.get(city), openaq_key, key
                    )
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
