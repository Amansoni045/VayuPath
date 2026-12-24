"""Download an explicit UTC date range into a resumable, local research dataset."""

import argparse
import gzip
import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from time import sleep

from .sources import CITIES, client, discover_stations, openaq_pages

CHUNK_SIZE = timedelta(days=28)
PADDING = timedelta(hours=1)
REQUEST_DELAY_SECONDS = 2.2
MAX_FAILURES = 5


def windows(start, end):
    while start < end:
        stop = min(start + CHUNK_SIZE, end)
        yield start, stop
        start = stop


def raw_path(root, sensor_id, start):
    return root / "raw" / str(sensor_id) / f"{start.date()}.json.gz"


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial_file = path.with_suffix(".part")
    open_file = gzip.open if path.suffix == ".gz" else open
    with open_file(partial_file, "wt", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    partial_file.replace(path)


def registry(session, key, start, end):
    sensors = []
    stations_by_city = discover_stations(session, key)
    for city, locations in stations_by_city.items():
        for station in locations.values():
            for sensor in station["sensors"]:
                sensors.append({
                    "city": city,
                    "location_id": station["id"],
                    "station": station["name"],
                    "sensor_id": sensor["id"],
                    "unit": sensor["parameter"]["units"],
                    "latitude": station["coordinates"]["latitude"],
                    "longitude": station["coordinates"]["longitude"],
                })

    missing_cities = set(CITIES) - {sensor["city"] for sensor in sensors}
    if missing_cities:
        raise ValueError(f"Discovery missed cities: {sorted(missing_cities)}")
    sensor_ids = {sensor["sensor_id"] for sensor in sensors}
    if len(sensor_ids) != len(sensors):
        raise ValueError("Conflicting sensor IDs in station registry")
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "sensors": sensors,
        "discovered_at": datetime.now(UTC).isoformat(),
    }


def _load_sensors(session, key, root, start, end):
    path = root / "registry.json"
    if not path.exists():
        data = registry(session, key, start, end)
        write_json(path, data)
        return data["sensors"]

    data = json.loads(path.read_text(encoding="utf-8"))
    if data["start"] != start.isoformat() or data["end"] != end.isoformat():
        raise ValueError("Use a separate folder for each date range")
    return data["sensors"]


def _fetch_hours(session, key, sensor_id, start, end):
    readings = openaq_pages(
        session,
        key,
        f"sensors/{sensor_id}/hours",
        datetime_from=(start - PADDING).isoformat(),
        datetime_to=(end + PADDING).isoformat(),
    )
    return list(readings)


def _pending_chunks(root, sensors, start, end):
    for sensor in sensors:
        for chunk_start, chunk_end in windows(start, end):
            path = raw_path(root, sensor["sensor_id"], chunk_start)
            if not path.exists():
                yield sensor, chunk_start, chunk_end, path


def download(root, start, end, key):
    if not key or not start < end <= datetime.now(UTC):
        raise ValueError("Provide OPENAQ_API_KEY and a completed UTC date range")
    failures = []
    with client() as session:
        sensors = _load_sensors(session, key, root, start, end)
        for sensor, chunk_start, chunk_end, path in _pending_chunks(root, sensors, start, end):
            sensor_id = sensor["sensor_id"]
            sleep(REQUEST_DELAY_SECONDS)
            try:
                rows = _fetch_hours(session, key, sensor_id, chunk_start, chunk_end)
            except Exception as exc:
                response = getattr(exc, "response", None)
                status = getattr(response, "status_code", None)
                if status in (401, 403, 429):
                    raise RuntimeError(f"OpenAQ HTTP {status}. Resume later.") from None
                failures.append((sensor_id, str(chunk_start.date()), type(exc).__name__))
                if len(failures) >= MAX_FAILURES:
                    raise RuntimeError(f"Download paused. Retry missing chunks: {failures}") from None
                continue

            write_json(path, {
                "sensor_id": sensor_id,
                "retrieved_at": datetime.now(UTC).isoformat(),
                "results": rows,
            })
            print(sensor["city"], sensor_id, chunk_start.date(), len(rows), "raw rows")
    if failures:
        raise RuntimeError(f"Retry missing chunks: {failures}")


def midnight(value):
    return datetime.combine(date.fromisoformat(value), datetime.min.time(), tzinfo=UTC)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=midnight, required=True)
    parser.add_argument("--end", type=midnight, required=True, help="Exclusive UTC date")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    download(args.output, args.start, args.end, os.environ.get("OPENAQ_API_KEY"))
