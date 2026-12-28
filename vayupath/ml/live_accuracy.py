"""Score first published station predictions against complete OpenAQ hours."""

import gzip
import json
import os
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep

import pandas as pd
import psycopg
from dotenv import load_dotenv

from ..clean_history import clean_chunk, flag_runs, timestamp
from ..history import _fetch_hours
from ..sources import client
from .episodes import HOLDOUT_START, HOLDOUT_END, event_metrics, replay
from .evaluation import HIGH_PM

HOUR = timedelta(hours=1)
INSERT = """
INSERT INTO live_predictions
(location_id, sensor_id, target_start, issued_at, published_at, delay, revision,
 last_pm, probability, lower_pm, upper_pm, warning)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON CONFLICT (target_start, location_id, delay) DO NOTHING
"""


def records(grid, published, revision):
    if grid["mode"] != "live" or grid["horizon_hours"] != 1:
        raise ValueError("Expected the live one-hour grid")
    issued = timestamp(grid["issue_utc"])
    for window in grid["severe"].get("windows", []):
        start = timestamp(window["start"])
        if timestamp(window["end"]) != start + HOUR or published >= start + HOUR:
            continue
        for station in window["stations"]:
            if published >= timestamp(station["expires"]):
                continue
            yield (station["location_id"], station["sensor_id"], start, issued, published,
                   station["delay"], revision, station["last_pm"], station.get("probability"),
                   station["lower"], station["upper"], station["warning"])


def verified_hours(raw, left, right):
    rows = clean_chunk(raw, left - 5 * HOUR, right + 5 * HOUR, Counter())
    flag_runs([rows[t] for t in sorted(rows)])
    return {t: row["pm25_ug_m3"] for t, row in rows.items()
            if left <= t < right and not row["flags"] and row["coverage_pct"] == 100}


def reconcile(db, now, key):
    pending = db.execute("""
        SELECT sensor_id, min(target_start), max(target_start)
        FROM live_predictions
        WHERE actual IS NULL AND target_start BETWEEN %s AND %s
          AND (checked_at IS NULL OR checked_at < %s)
          AND NOT (target_start >= %s AND target_start < %s)
        GROUP BY sensor_id ORDER BY min(target_start), sensor_id
        LIMIT 15
    """, (now - 7 * 24 * HOUR, now - 9 * HOUR, now - 4 * HOUR, HOLDOUT_START, HOLDOUT_END)).fetchall()
    with client() as session:
        for sensor, left, last in pending:
            end = last + HOUR
            sleep(1.1)
            try:
                raw = _fetch_hours(session, key, sensor, left - 5 * HOUR, end + 5 * HOUR)
                truth = verified_hours(raw, left, end)
            except Exception as error:
                print("OpenAQ hourly lookup failed", sensor, type(error).__name__)
                truth = {}
            with db.transaction():
                db.execute("""UPDATE live_predictions SET checked_at=%s
                              WHERE sensor_id=%s AND target_start BETWEEN %s AND %s AND actual IS NULL""",
                           (now, sensor, left, last))
                with db.cursor() as cur:
                    cur.executemany("""UPDATE live_predictions SET actual=%s
                                       WHERE sensor_id=%s AND target_start=%s AND actual IS NULL""",
                                    [(value, sensor, t) for t, value in truth.items()])


def metrics(group):
    valid = group.dropna(subset=["actual"]).copy()
    stats = dict(saved=len(group), pending=len(group)-len(valid), scored=len(valid))
    if valid.empty:
        return stats
    valid["actual"] = valid.actual.astype(float)
    covered = valid.actual.between(valid.lower_pm, valid.upper_pm)
    events = event_metrics(replay(valid, valid.warning))
    probabilities = valid.dropna(subset=["probability"])
    outcome = probabilities.actual.ge(HIGH_PM).astype(float)
    stats.update(coverage=covered.mean(), severe_coverage=covered[valid.actual >= HIGH_PM].mean(),
                 observed=events["observed_episodes"], missed=events["missed"],
                 alerts=events["notifications"], false=events["unmatched_alerts"],
                 brier=((probabilities.probability - outcome)**2).mean())
    return stats


def report(db):
    cursor = db.execute("""
        SELECT location_id, target_start AS issue, published_at, delay, actual,
               lower_pm, upper_pm, probability, warning, last_pm
        FROM live_predictions WHERE target_start >= now() - interval '30 days'
          AND NOT (target_start >= %s AND target_start < %s)
        ORDER BY location_id, target_start, published_at
    """, (HOLDOUT_START, HOLDOUT_END))
    rows = pd.DataFrame(cursor.fetchall(), columns=[c.name for c in cursor.description])
    lines = ["### Live station accuracy · 30 days",
             "80% interval target. PM₂.₅ ≥ 250 µg/m³. Unverified hours are excluded.",
             "", "|Model|Saved|Unverified|Scored|Coverage|Severe coverage|Episodes|Missed|Alerts|False|Brier|",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    first = rows.drop_duplicates(["location_id", "issue"])
    for name, group in [("Combined", first), ("Fresh", rows[rows.delay == 1]),
                        ("Fallback", rows[rows.delay == 2])]:
        for label, batch in [(name, group), (name + " · before hour", group[group.published_at <= group.issue])]:
            stats = metrics(batch)
            cells = [label]
            for field in ("saved", "pending", "scored", "coverage", "severe_coverage",
                          "observed", "missed", "alerts", "false", "brier"):
                value = stats.get(field)
                if pd.isna(value):
                    cells.append("—")
                elif "coverage" in field:
                    cells.append(f"{value:.1%}")
                elif field == "brier":
                    cells.append(f"{value:.4f}")
                else:
                    cells.append(str(value))
            lines.append("|" + "|".join(cells) + "|")
    lines.extend(["", "Combined uses the first prediction per station-hour across both models.",
                  "Totals include forecasts published during the hour. Before-hour rows are a subset.",
                  "Alerts simulate the fixed neighbour rule. Gaps split episodes. January 2027 IST is reserved."])
    return "\n".join(lines)


def main():
    load_dotenv()
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        if "PUBLISHED_AT" in os.environ:
            with gzip.open("routing/data/live.json.gz", "rt") as stream:
                grid = json.load(stream)[0]
            batch = list(records(grid, timestamp(os.environ["PUBLISHED_AT"]), os.environ["GITHUB_SHA"]))
            with db.transaction(), db.cursor() as cur:
                cur.executemany(INSERT, batch)
                print("New station predictions", cur.rowcount)
        reconcile(db, datetime.now(UTC), os.environ["OPENAQ_API_KEY"])
        result = report(db)
        print(result)
        if "GITHUB_STEP_SUMMARY" in os.environ:
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as stream:
                print(result, file=stream)


if __name__ == "__main__":
    main()
