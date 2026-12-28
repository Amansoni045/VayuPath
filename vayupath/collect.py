import os
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from .quality import MAX_AGE, clean_air, clean_openaq, clean_weather
from .sources import CITIES, air_snapshot, client, discover_stations, openaq_snapshot, weather_snapshot


def _save_openaq(cursor, snapshot_id, city, rows):
    stations = []
    measurements = []
    for location_id, name, latitude, longitude, sensor_id, measured_at, pm25 in rows:
        stations.append((location_id, name, city, latitude, longitude))
        measurements.append((snapshot_id, location_id, sensor_id, measured_at, pm25))

    cursor.executemany("""
        INSERT INTO openaq_stations (location_id, station, city, latitude, longitude)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (location_id) DO UPDATE SET
            station = excluded.station,
            city = excluded.city,
            latitude = excluded.latitude,
            longitude = excluded.longitude
    """, stations)
    cursor.executemany("""
        INSERT INTO openaq_pm25 (snapshot_id, location_id, sensor_id, measured_at, pm25_ug_m3)
        VALUES (%s, %s, %s, %s, %s)
    """, measurements)


def save(db, source, city, slot, fetched_at, raw, report, rows):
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
            _save_openaq(cursor, snapshot_id, city, rows)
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
                [(snapshot_id, valid_at, Jsonb(values)) for valid_at, values in rows],
            )
    return "stored"


def collect_air(session, city, stations, openaq_key, cpcb_key):
    if stations is None:
        openaq_report = {"discovery_failed": True}
    else:
        raw = openaq_snapshot(session, openaq_key, stations)
        fetched_at = datetime.now(UTC)
        rows, openaq_report = clean_openaq(raw, city, fetched_at)
        if rows:
            return "openaq", fetched_at, raw, openaq_report, rows

    print(city, "switching to CPCB", openaq_report)
    return collect_cpcb(session, city, cpcb_key, openaq_report)


def collect_cpcb(session, city, cpcb_key, openaq_report):
    try:
        raw = air_snapshot(session, cpcb_key, city)
        fetched_at = datetime.now(UTC)
        rows, report = clean_air(raw, city, fetched_at, fresh_only=True)
    except (RuntimeError, KeyError, TypeError, ValueError) as exc:
        rows = []
        report = {"error": type(exc).__name__}

    if not rows:
        city_report = report
        print(city, "retrying CPCB by state", city_report)
        raw = air_snapshot(session, cpcb_key, city, by_state=True)
        fetched_at = datetime.now(UTC)
        rows, report = clean_air(raw, city, fetched_at, fresh_only=True)
        report["city_attempt"] = city_report
    report["openaq"] = openaq_report
    return "cpcb", fetched_at, raw, report, rows


def _collect_weather(session, city):
    raw = weather_snapshot(session, city)
    fetched_at = datetime.now(UTC)
    rows = clean_weather(raw, fetched_at)
    report = {"hours": len(rows), "requested_lat_lon": CITIES[city]}
    return fetched_at, raw, report, rows


def pending_batches(db, slot):
    saved = db.execute("SELECT city, source FROM snapshots WHERE slot = %s", (slot,))
    completed = set()
    for city, source in saved:
        kind = "air" if source in ("openaq", "cpcb") else source
        completed.add((city, kind))

    pending = []
    for city in CITIES:
        for kind in ("air", "open_meteo"):
            if (city, kind) not in completed:
                pending.append((city, kind))
    return pending


def refresh_bucket(slot, now):
    return slot + timedelta(minutes=20 * (now.minute // 20))


def refresh_cities(db, slot, now):
    if now < slot + timedelta(minutes=20):
        return []
    rows = db.execute("""
        WITH latest AS (
            SELECT s.city, p.location_id, max(s.fetched_at) AS fetched,
                   max(p.measured_at) AS measured, max(s.slot) AS last_slot
            FROM snapshots s LEFT JOIN openaq_pm25 p ON p.snapshot_id = s.id
            WHERE s.slot BETWEEN %s AND %s AND s.source IN ('openaq','cpcb')
            GROUP BY s.city, p.location_id
        )
        SELECT city, max(fetched), min(measured)
        FROM latest GROUP BY city
        HAVING max(last_slot) < %s
    """, (slot, now, refresh_bucket(slot, now)))
    cutoff = now - timedelta(minutes=90)
    return [city for city, fetched, oldest in rows
            if city in CITIES and now - fetched >= timedelta(minutes=15)
            and (oldest is None or oldest < cutoff)]


def refresh_openaq(db, session, city, stations, key, slot):
    raw = openaq_snapshot(session, key, stations)
    fetched = datetime.now(UTC)
    rows, report = clean_openaq(raw, city, fetched)
    previous = dict(db.execute("""
        SELECT p.location_id, max(p.measured_at)
        FROM openaq_pm25 p JOIN snapshots s ON s.id = p.snapshot_id
        WHERE s.city = %s AND s.fetched_at >= %s GROUP BY p.location_id
    """, (city, fetched - MAX_AGE)))
    updates = [r for r in rows if r.location_id not in previous or r.measured_at > previous[r.location_id]]
    if not updates:
        return "no newer measurements"
    report["new_readings"] = len(updates)
    return save(db, "openaq", city, slot, fetched, raw, report, updates)


def backup_cities(db, slot):
    # Prepare a backup before OpenAQ readings expire between hourly runs.
    cutoff = datetime.now(UTC) - MAX_AGE + timedelta(hours=1)
    rows = db.execute("""
        SELECT DISTINCT s.city FROM snapshots s
        JOIN openaq_pm25 p ON p.snapshot_id = s.id
        WHERE s.slot >= %s AND p.measured_at < %s
          AND NOT EXISTS (
              SELECT 1 FROM snapshots b
              WHERE b.city = s.city AND b.slot = date_trunc('hour', s.slot) AND b.source = 'cpcb'
          )
    """, (slot, cutoff))
    return [city for city, in rows]


def main():
    openaq_key = os.environ.get("OPENAQ_API_KEY")
    cpcb_key = os.environ["DATA_GOV_IN_API_KEY"]
    now = datetime.now(UTC)
    slot = now.replace(minute=0, second=0, microsecond=0)
    failures = 0
    with client() as session, psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        pending = pending_batches(db, slot)
        print(slot.isoformat(), len(pending), "pending batches")

        refresh = refresh_cities(db, slot, now)
        stations_by_city = {}
        if refresh or any(kind == "air" for _, kind in pending):
            try:
                stations_by_city = discover_stations(session, openaq_key)
            except Exception as exc:
                print("OpenAQ discovery failed", type(exc).__name__)

        for city, source in pending:
            try:
                if source == "air":
                    source, fetched_at, raw, report, rows = collect_air(
                        session, city, stations_by_city.get(city), openaq_key, cpcb_key
                    )
                else:
                    fetched_at, raw, report, rows = _collect_weather(session, city)

                if not rows:
                    print(city, source, "no usable rows", report)
                    failures += 1
                    continue
                status = save(db, source, city, slot, fetched_at, raw, report, rows)
                print(city, source, status, report)
            except Exception as exc:
                print(city, source, "failed", type(exc).__name__)
                failures += 1

        refresh_slot = refresh_bucket(slot, now)
        for city in refresh:
            if stations_by_city.get(city):
                try:
                    status = refresh_openaq(db, session, city, stations_by_city[city], openaq_key, refresh_slot)
                    print(city, "OpenAQ refresh", status)
                except Exception as exc:
                    print(city, "OpenAQ refresh failed", type(exc).__name__)

        for city in backup_cities(db, slot):
            try:
                source, fetched_at, raw, report, rows = collect_cpcb(
                    session, city, cpcb_key, {"backup": True}
                )
                if rows:
                    print(city, "CPCB backup", save(db, source, city, slot, fetched_at, raw, report, rows))
                else:
                    print(city, "CPCB backup unavailable")
            except Exception as exc:
                print(city, "CPCB backup failed", type(exc).__name__)
    if failures:
        raise SystemExit(f"{failures} source/city batches failed")


if __name__ == "__main__":
    main()
