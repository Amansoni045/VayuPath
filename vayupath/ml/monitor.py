"""Read-only live checks. None means insufficient evidence, not recovery."""

import os
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import psycopg
from dotenv import load_dotenv

from ..quality import MAX_AGE
from ..sources import CITIES
from .episodes import HOLDOUT_END, HOLDOUT_START
from .live_accuracy import metrics

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


def enough(rows):
    return len(rows) >= 200 and rows.issue.nunique() >= 24


def psi(previous, current, edges):
    """Population stability index with half a count per bin for empty bins."""
    def proportions(values):
        counts = np.histogram(values, bins=edges)[0] + 0.5
        return counts / counts.sum()

    old, new = proportions(previous), proportions(current)
    return float(np.sum((new - old) * np.log(new / old)))


def check_model(rows, now, name):
    checks = {}
    boundary = now - 7 * DAY
    current = rows[rows.issue >= boundary]
    previous = rows[(rows.issue >= boundary - 21 * DAY) & (rows.issue < boundary)]
    for column, bins, label in [
        ("last_pm", [0, 30, 60, 100, 150, 200, 250, 350, np.inf], "PM2.5 drift"),
        ("probability", [0, .01, .025, .05, .1, .25, .5, .75, 1], "Probability drift"),
    ]:
        a, b = previous.dropna(subset=[column]), current.dropna(subset=[column])
        if enough(a) and enough(b):
            value = psi(a[column], b[column], bins)
            checks[label] = (value >= .25, f"PSI {value:.3f}")
        else:
            checks[label] = (None, f"{len(a)} reference and {len(b)} recent rows")

    # Allow time for the hourly labels and flat-sensor quality checks to arrive.
    mature = rows[rows.issue <= now - DAY]
    recent = mature[mature.issue >= now - 8 * DAY]
    prior = mature[mature.issue < now - 8 * DAY]
    scored = recent.dropna(subset=["actual"])
    checks["Missing labels"] = (len(scored) < len(recent) / 2 if enough(recent) else None,
                                f"{len(scored)} of {len(recent)} mature rows scored")
    stats = metrics(scored) if enough(scored) else {}
    for field, label, minimum, limit in [("missed", "Missed episodes", 20, .2),
                                         ("false", "False alerts", 30, .7)]:
        count = stats.get("observed" if field == "missed" else "alerts", 0)
        checks[label] = (stats[field] / count > limit, f"{stats[field]} of {count}") if count >= minimum else (
            None, f"Need {minimum} events")
    checks["Interval coverage"] = (
        (stats["coverage"] < .70, f'{stats["coverage"]:.1%} of {len(scored)} verified rows')
        if stats else (None, f"{len(scored)} verified rows"))
    previous_scores = prior.dropna(subset=["actual", "probability"])
    if enough(scored.dropna(subset=["probability"])) and enough(previous_scores):
        old = metrics(previous_scores)["brier"]
        new = stats["brier"]
        checks["Probability error"] = (new > max(old * 1.25, old + .01), f"Brier {old:.4f} to {new:.4f}")
    else:
        checks["Probability error"] = (None, "Waiting for verified probabilities")
    return {f"{name} · {key}": value for key, value in checks.items()}


def freshness(cities, latest_prediction, now):
    checks = {}
    for index, source in enumerate(["OpenAQ", "Weather"]):
        stale = []
        for city in CITIES:
            stamp = cities.get(city, (None, None))[index]
            if stamp is None or not now - MAX_AGE <= stamp <= now:
                stale.append(city)
        checks[source] = (bool(stale), "Missing or stale in " + ", ".join(stale) if stale else "All six cities fresh")
    late = latest_prediction is None or latest_prediction < now - 3 * HOUR
    checks["Station forecasts"] = (late, "No new forecast in 3 hours" if late else "Recent predictions available")
    return checks


def database_checks(db, now):
    rows = db.execute("""
        SELECT s.city, max(p.measured_at), max(s.fetched_at) FILTER (WHERE w.valid_at IS NOT NULL)
        FROM snapshots s
        LEFT JOIN openaq_pm25 p ON p.snapshot_id=s.id AND p.measured_at <= s.fetched_at
        LEFT JOIN weather_forecasts w ON w.snapshot_id=s.id AND w.valid_at BETWEEN %s AND %s
        WHERE s.fetched_at BETWEEN %s AND %s GROUP BY s.city
    """, (now, now + 2 * HOUR, now - MAX_AGE, now))
    cities = {city: (air, weather) for city, air, weather in rows}
    latest = db.execute("SELECT max(published_at) FROM live_predictions").fetchone()[0]
    checks = freshness(cities, latest, now)
    cursor = db.execute("""
        SELECT location_id, target_start AS issue, delay, actual, last_pm,
               lower_pm, upper_pm, warning, probability
        FROM live_predictions WHERE target_start BETWEEN %s AND %s
          AND NOT (target_start >= %s AND target_start < %s)
        ORDER BY location_id, target_start
    """, (now - 29 * DAY, now, HOLDOUT_START, HOLDOUT_END))
    predictions = pd.DataFrame(cursor.fetchall(), columns=[c.name for c in cursor.description])
    for delay, name in [(1, "Fresh"), (2, "Fallback")]:
        checks.update(check_model(predictions[predictions.delay == delay], now, name))
    return checks


def run():
    load_dotenv()
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as db:
        db.read_only = True
        return database_checks(db, datetime.now(UTC))


if __name__ == "__main__":
    for label, (failed, detail) in run().items():
        print(label, "waiting" if failed is None else "alert" if failed else "ok", detail)
