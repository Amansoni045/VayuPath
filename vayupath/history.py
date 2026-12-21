"""Download an explicit UTC date range into a resumable, local research dataset."""

import argparse
import gzip
import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from time import sleep

from .sources import CITIES, client, discover_stations, openaq_pages


def windows(start, end):
    """Half-open chunks small enough for one 1,000-row page of hourly values."""
    while start < end:
        stop = min(start + timedelta(days=28), end)
        yield start, stop
        start = stop


def raw_path(root, sensor_id, start):
    return root / "raw" / str(sensor_id) / f"{start.date()}.json.gz"


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".part")
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(temp, "wt", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    temp.replace(path)


def registry(session, key, start, end):
    sensors = []
    for city, locations in discover_stations(session, key).items():
        for station in locations.values():
            for sensor in station["sensors"]:
                sensors.append({
                    "city": city, "location_id": station["id"], "station": station["name"],
                    "sensor_id": sensor["id"], "unit": sensor["parameter"]["units"],
                    "latitude": station["coordinates"]["latitude"],
                    "longitude": station["coordinates"]["longitude"],
                })
    missing = set(CITIES) - {s["city"] for s in sensors}
    if missing:
        raise ValueError(f"Discovery missed cities: {sorted(missing)}")
    if len({s["sensor_id"] for s in sensors}) != len(sensors):
        raise ValueError("Conflicting sensor IDs in station registry")
    return {"start": start.isoformat(), "end": end.isoformat(), "sensors": sensors,
            "discovered_at": datetime.now(UTC).isoformat()}


def download(root, start, end, key):
    if not key or not start < end <= datetime.now(UTC):
        raise ValueError("Provide OPENAQ_API_KEY and a completed UTC date range")
    manifest = root / "registry.json"
    failures = []
    with client() as session:
        if not manifest.exists():
            write_json(manifest, registry(session, key, start, end))
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if (data["start"], data["end"]) != (start.isoformat(), end.isoformat()):
            raise ValueError("Use a separate folder for each date range")
        for sensor in data["sensors"]:
            sid = sensor["sensor_id"]
            for left, right in windows(start, end):
                path = raw_path(root, sid, left)
                if path.exists():
                    continue
                # Leave headroom for the hourly collector sharing the API key.
                sleep(2.2)
                try:
                    # Pad edges because providers may filter on the interval end.
                    rows = list(openaq_pages(
                        session, key, f"sensors/{sid}/hours",
                        datetime_from=(left - timedelta(hours=1)).isoformat(),
                        datetime_to=(right + timedelta(hours=1)).isoformat(),
                    ))
                except Exception as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    if status in (401, 403, 429):
                        raise RuntimeError(f"OpenAQ HTTP {status}. Resume later.") from None
                    failures.append((sid, str(left.date()), type(exc).__name__))
                    if len(failures) >= 5:
                        raise RuntimeError(f"Download paused. Retry missing chunks: {failures}") from None
                    continue
                write_json(path, {"sensor_id": sid, "retrieved_at": datetime.now(UTC).isoformat(),
                                  "results": rows})
                print(sensor["city"], sid, left.date(), len(rows), "raw rows")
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
