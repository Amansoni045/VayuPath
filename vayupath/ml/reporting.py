"""Replay one-hour station warnings with actual OpenAQ arrival times."""

import os
from pathlib import Path

import pandas as pd
import psycopg
from dotenv import load_dotenv

from ..quality import MAX_AGE
from ..sources import VARIABLES
from .calibrate_live import ROOT, DELAY, forecasts, radius
from .evaluation import HIGH_PM
from .features import HOUR, hourly_panels, load_air, wind_components
from .live_calibration import apply_radius
from .live_model import features, predict
from .weather import load_weather

OUTPUT = Path("data/delay")


def snapshots():
    load_dotenv()
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as db:
        db.read_only = True
        readings = db.execute("""
            SELECT location_id, measured_at, available_at, pm25_ug_m3
            FROM first_seen_pm25 WHERE measured_at <= available_at
        """).fetchall()
        weather = db.execute("""
            SELECT city, valid_at, fetched_at, variables
            FROM weather_forecasts JOIN snapshots ON snapshots.id = snapshot_id
            WHERE valid_at BETWEEN fetched_at AND fetched_at + interval '4 hours'
        """).fetchall()
    air = pd.DataFrame(readings, columns=["location_id", "observed", "arrived", "last_pm"])
    fields = pd.DataFrame([dict(values, city=city, valid=valid, fetched=fetched)
                           for city, valid, fetched, values in weather])
    return air, fields


def available(air, issue, arrival):
    fresh = air.observed.between(issue - MAX_AGE, issue)
    known = air[fresh & (air[arrival] <= issue)]
    return known.sort_values("observed").drop_duplicates("location_id", keep="last")


def cases(air, weather, labels, arrival):
    batches = []
    for end, group in labels.groupby("end"):
        issue = end - HOUR
        inputs = available(air, issue, arrival)
        valid = (end - HOUR / 2).floor("h")
        recent = weather[(weather.valid == valid) & weather.fetched.between(issue - MAX_AGE, issue)]
        latest = recent.sort_values("fetched").drop_duplicates("city", keep="last")
        batch = group.merge(inputs, on="location_id").merge(latest, on="city")
        if not batch.empty:
            batches.append(batch.assign(issue=issue))
    if not batches:
        raise ValueError("No overlapping fresh readings, hourly labels and weather")
    return pd.concat(batches, ignore_index=True).set_index(["issue", "location_id"])


def earlier_radius(frame, meta, cutoff):
    history, labels = hourly_panels(frame)
    pairs = pd.concat([labels.shift(-1).stack().rename("actual"),
                       history.shift(1).stack().rename("last_pm")], axis=1).dropna()
    rows = pairs.reset_index().rename(columns={"end": "issue"}).join(meta, on="location_id")
    rows["target_end"] = rows.issue + HOUR
    past = rows[rows.target_end + DELAY < cutoff].copy()
    return radius(forecasts(past, load_weather(ROOT), 1, "openaq"))


def score(rows, margin):
    rows = rows.reset_index()
    weather = wind_components(rows[list(VARIABLES)].astype(float))
    bounds = predict(features(rows, rows.end, weather), 1)
    rows["estimate"] = bounds[:, 1]
    rows["upper"] = apply_radius(bounds, margin)[:, 2]
    severe = rows.pm25_ug_m3 >= HIGH_PM
    persistence = rows.last_pm >= HIGH_PM
    print(len(rows), "station-hours,", severe.sum(), "severe,", rows.issue.nunique(), "issues")
    for column in ["estimate", "upper"]:
        warning = rows[column] >= HIGH_PM
        for name, alert in [("base", warning), ("persistence", warning | persistence)]:
            print(column, name, "missed", (severe & ~alert).sum(), "false", (~severe & alert).sum())
    return rows


def run():
    air, weather = snapshots()
    air["assumed"] = air.observed + HOUR
    frame, meta = load_air(ROOT)
    recent, _ = load_air(Path("data/severe_dec27"))
    labels = pd.concat([frame, recent]).drop_duplicates(["end", "location_id"], keep="last")
    labels = labels[(labels.end > air.observed.min()) & labels["flags"].eq("")]
    real = cases(air, weather, labels, "arrived")
    assumed = cases(air, weather, labels, "assumed")
    common = real.index.intersection(assumed.index)
    margin = earlier_radius(frame, meta, real.index.get_level_values("issue").min())
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, batch in [("fixed", assumed.loc[common]), ("actual", real.loc[common]), ("all", real)]:
        print(name)
        rows = score(batch, margin)
        rows.to_csv(OUTPUT / f"{name}.csv", index=False)
    print(rows.issue.min(), rows.issue.max(), rows.city.nunique(), "cities")
    print("Median delay (minutes)", (rows.arrived - rows.observed).dt.total_seconds().median() / 60)


if __name__ == "__main__":
    run()
