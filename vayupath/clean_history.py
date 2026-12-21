"""Rebuild hourly PM2.5 and coverage reports offline from frozen OpenAQ files."""

import argparse
import csv
import gzip
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import groupby
from pathlib import Path

from .history import raw_path, windows, write_json
from .quality import number

HOUR = timedelta(hours=1)
FIELDS = ["sensor_id", "location_id", "city", "station", "latitude", "longitude",
          "start_utc", "end_utc", "pm25_ug_m3", "coverage_pct", "flags"]


def timestamp(value):
    ts = datetime.fromisoformat(value)
    if ts.tzinfo is None:
        raise ValueError("Missing timezone")
    return ts.astimezone(UTC)


def clean_chunk(rows, left, right, counts):
    """Reject malformed rows, keep zero and unusual peaks, trim padded boundaries."""
    result = {}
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
            param = raw["parameter"]
            if param["name"] != "pm25" or param["units"] != "µg/m³":
                counts["wrong_parameter_or_unit"] += 1
                continue
            value = number(raw["value"])
            if value < 0:
                counts["negative"] += 1
                continue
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
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            counts["invalid_record"] += 1
            continue
        if start in result:
            counts["duplicate"] += 1
            if result[start]["pm25_ug_m3"] != value:
                result[start]["flags"].append("conflict")
            continue
        result[start] = {"start_utc": start, "end_utc": stop, "pm25_ug_m3": value,
                         "coverage_pct": coverage, "flags": flags}
    return result


def flag_runs(rows):
    """Six identical consecutive hours is a review heuristic. Gaps break a run."""
    indexed = enumerate(rows)
    for _, group in groupby(indexed, lambda pair: (
        pair[1]["pm25_ug_m3"], pair[1]["start_utc"] - pair[0] * HOUR
    )):
        run = list(group)
        if len(run) >= 6:
            for _, row in run:
                row["flags"].append("flat_run")


def build(root):
    data = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    start, end = timestamp(data["start"]), timestamp(data["end"])
    expected = (end - start) // HOUR
    report = []
    temp = root / "hourly.csv.part"
    with temp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for sensor in data["sensors"]:
            sid = sensor["sensor_id"]
            counts = Counter()
            rows = []
            for left, right in windows(start, end):
                with gzip.open(raw_path(root, sid, left), "rt", encoding="utf-8") as src:
                    chunk = json.load(src)
                if chunk["sensor_id"] != sid or not isinstance(chunk["results"], list):
                    raise ValueError(f"Invalid cache for sensor {sid}")
                rows.extend(clean_chunk(chunk["results"], left, right, counts).values())
            rows.sort(key=lambda r: r["start_utc"])
            if any(a["end_utc"] > b["start_utc"] for a, b in zip(rows, rows[1:])):
                raise ValueError(f"Overlapping hourly periods for sensor {sid}")
            flag_runs(rows)
            for row in rows:
                flags = sorted(set(row["flags"]))
                counts.update(flags)
                writer.writerow({**{k: v for k, v in sensor.items() if k in FIELDS},
                                 **row, "flags": "|".join(flags)})
            gaps = sum((b["start_utc"] - a["end_utc"]) // HOUR
                       for a, b in zip(rows, rows[1:]))
            report.append({**sensor, "expected_hours": expected, "accepted": len(rows),
                           "missing_hours": expected - len(rows), "interior_gaps": gaps,
                           "first_hour": rows[0]["start_utc"].isoformat() if rows else None,
                           "last_hour": rows[-1]["start_utc"].isoformat() if rows else None,
                           "counts": dict(counts)})
    temp.replace(root / "hourly.csv")
    write_json(root / "quality.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    build(parser.parse_args().folder)
