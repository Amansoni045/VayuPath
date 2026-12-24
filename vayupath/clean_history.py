"""Rebuild hourly PM2.5 and coverage reports offline from frozen OpenAQ files."""

import argparse
import csv
import gzip
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

from .history import raw_path, windows, write_json
from .quality import number

HOUR = timedelta(hours=1)
FLAT_RUN_HOURS = 6
FIELDS = [
    "sensor_id", "location_id", "city", "station", "latitude", "longitude",
    "start_utc", "end_utc", "pm25_ug_m3", "coverage_pct", "flags",
]


def timestamp(value):
    parsed_time = datetime.fromisoformat(value)
    if parsed_time.tzinfo is None:
        raise ValueError("Missing timezone")
    return parsed_time.astimezone(UTC)


def _coverage_and_flags(raw):
    coverage = (raw.get("coverage") or {}).get("percentComplete")
    flags = []
    if coverage is not None:
        coverage = number(coverage)
        if not 0 <= coverage <= 100:
            raise ValueError
        if coverage < 100:
            flags.append("partial")
    if (raw.get("flagInfo") or {}).get("hasFlags"):
        flags.append("provider")
    return coverage, flags


def clean_chunk(rows, left, right, counts):
    readings_by_hour = {}
    for raw in rows:
        counts["raw_rows"] += 1
        try:
            period = raw["period"]
            start = timestamp(period["datetimeFrom"]["utc"])
            stop = timestamp(period["datetimeTo"]["utc"])
            if not left <= start < right:
                counts["padding"] += 1
                continue
            if stop - start != HOUR:
                counts["invalid_interval"] += 1
                continue
            parameter = raw["parameter"]
            if parameter["name"] != "pm25" or parameter["units"] != "µg/m³":
                counts["wrong_parameter_or_unit"] += 1
                continue
            value = number(raw["value"])
            if value < 0:
                counts["negative"] += 1
                continue
            coverage, flags = _coverage_and_flags(raw)
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            counts["invalid_record"] += 1
            continue
        previous = readings_by_hour.get(start)
        if previous is not None:
            counts["duplicate"] += 1
            if previous["pm25_ug_m3"] != value:
                previous["flags"].append("conflict")
            continue
        readings_by_hour[start] = {
            "start_utc": start,
            "end_utc": stop,
            "pm25_ug_m3": value,
            "coverage_pct": coverage,
            "flags": flags,
        }
    return readings_by_hour


def flag_runs(rows):
    run = []
    for row in rows:
        if run:
            previous = run[-1]
            consecutive = row["start_utc"] - previous["start_utc"] == HOUR
            same_value = row["pm25_ug_m3"] == previous["pm25_ug_m3"]
            if not consecutive or not same_value:
                run = []

        run.append(row)
        if len(run) == FLAT_RUN_HOURS:
            for reading in run:
                reading["flags"].append("flat_run")
        elif len(run) > FLAT_RUN_HOURS:
            row["flags"].append("flat_run")


def _load_sensor_rows(root, sensor_id, start, end, counts):
    rows = []
    for chunk_start, chunk_end in windows(start, end):
        path = raw_path(root, sensor_id, chunk_start)
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            chunk = json.load(stream)
        if chunk["sensor_id"] != sensor_id or not isinstance(chunk["results"], list):
            raise ValueError(f"Invalid cache for sensor {sensor_id}")

        cleaned = clean_chunk(chunk["results"], chunk_start, chunk_end, counts)
        rows.extend(cleaned.values())

    rows.sort(key=lambda row: row["start_utc"])
    return rows


def _count_gaps(rows, sensor_id):
    missing_hours = 0
    for previous, current in pairwise(rows):
        gap = current["start_utc"] - previous["end_utc"]
        if gap < timedelta(0):
            raise ValueError(f"Overlapping hourly periods for sensor {sensor_id}")
        missing_hours += gap // HOUR
    return missing_hours


def _write_sensor(writer, sensor, rows, counts):
    station_fields = {name: value for name, value in sensor.items() if name in FIELDS}
    for row in rows:
        flags = sorted(set(row["flags"]))
        counts.update(flags)
        writer.writerow({**station_fields, **row, "flags": "|".join(flags)})


def build(root):
    registry = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    start = timestamp(registry["start"])
    end = timestamp(registry["end"])
    expected_hours = (end - start) // HOUR
    report = []
    partial_csv = root / "hourly.csv.part"

    with partial_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for sensor in registry["sensors"]:
            sensor_id = sensor["sensor_id"]
            counts = Counter()
            rows = _load_sensor_rows(root, sensor_id, start, end, counts)
            interior_gaps = _count_gaps(rows, sensor_id)
            flag_runs(rows)
            _write_sensor(writer, sensor, rows, counts)

            report.append({
                **sensor,
                "expected_hours": expected_hours,
                "accepted": len(rows),
                "missing_hours": expected_hours - len(rows),
                "interior_gaps": interior_gaps,
                "first_hour": rows[0]["start_utc"].isoformat() if rows else None,
                "last_hour": rows[-1]["start_utc"].isoformat() if rows else None,
                "counts": dict(counts),
            })

    partial_csv.replace(root / "hourly.csv")
    write_json(root / "quality.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    build(parser.parse_args().folder)
