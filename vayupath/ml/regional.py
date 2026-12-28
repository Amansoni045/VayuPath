"""Replay one-hour warnings using only station changes reported by issue time."""

from pathlib import Path

import numpy as np
import pandas as pd

from .evaluation import HIGH_PM
from .features import HOUR, load_air
from .reporting import OUTPUT, ROOT, available, cases, earlier_radius, score, snapshots
from .spatial import K, MAX_DISTANCE_KM, xy

FRESH = Path("data/regional")


def station_changes(air, issue):
    latest = available(air, issue, "arrived").set_index("location_id")
    known = air[(air.arrived <= issue) & (air.observed >= issue - 6 * HOUR)].copy()
    known["hours"] = (known.location_id.map(latest.observed) - known.observed) / HOUR
    previous = known[known.hours.between(0.75, 3)].sort_values("hours")
    previous = previous.drop_duplicates("location_id").set_index("location_id")
    return ((latest.last_pm - previous.last_pm) / previous.hours).dropna()


def trends(rows, air, meta):
    batches = []
    for issue, group in rows.groupby("issue"):
        changes = station_changes(air, issue)
        donors = meta.join(changes.rename("change"), how="inner")
        distances = np.linalg.norm(xy(group)[:, None] - xy(donors), axis=2)
        regional, nearby = [], []
        for location, distance in zip(group.location_id, distances):
            others = donors.index != location
            region = donors.change[others]
            local = others & (distance <= MAX_DISTANCE_KM)
            nearest_ids = pd.Series(distance[local], index=donors.index[local]).nsmallest(K).index
            nearest = donors.change.loc[nearest_ids]
            regional.append(region.median() if len(region) >= 10 else np.nan)
            nearby.append(nearest.median() if len(nearest) >= 3 else np.nan)
        batches.append(group.assign(regional=regional, nearby=nearby))
    return pd.concat(batches)


def warnings(rows, use_region=True, use_nearby=True, extra_threshold=0):
    signals = []
    if use_region:
        signals.append(rows.regional / 5)
    if use_nearby:
        signals.append(rows.nearby / 10)
    threshold = pd.Series(HIGH_PM, index=rows.index)
    if signals:
        rates = pd.concat(signals, axis=1)
        threshold[(rates >= 1).all(axis=1)] -= 10
        threshold[(rates <= -1).all(axis=1)] += 10
    return (rows.last_pm >= HIGH_PM) | (rows.estimate >= HIGH_PM) | (rows.upper >= threshold + extra_threshold)


def compare(rows):
    severe = rows.pm25_ug_m3 >= HIGH_PM
    print(len(rows), "station-hours", severe.sum(), "severe", rows.issue.nunique(), "issues")
    base = warnings(rows, False, False)
    onset = severe & (rows.last_pm < HIGH_PM)
    print("New crossings", onset.sum(), "both signals available", rows[["regional", "nearby"]].notna().all(axis=1).sum())
    for name, region, near in [("baseline", False, False), ("region", True, False),
                               ("neighbours", False, True), ("both", True, True)]:
        alert = warnings(rows, region, near)
        print(name, "missed", (severe & ~alert).sum(), "false", (~severe & alert).sum(),
              "new misses", (severe & base & ~alert).sum(), "recovered", (severe & ~base & alert).sum())


def run():
    old = pd.read_csv(OUTPUT / "all.csv", parse_dates=["issue"])
    frame, meta = load_air(ROOT)
    labels, recent = load_air(FRESH)
    margin = earlier_radius(frame, meta, old.issue.min())
    meta = recent.combine_first(meta)
    air, weather = snapshots()
    labels = labels[(labels.end - HOUR > old.issue.max()) & labels["flags"].eq("")]
    fresh = cases(air, weather, labels, "arrived")
    rows = score(fresh, margin)
    result = trends(rows, air, meta)
    result["baseline"] = warnings(result, False, False)
    result["regional_alert"] = warnings(result, True, False)
    result["nearby_alert"] = warnings(result, False, True)
    result["combined"] = warnings(result)
    result.to_csv(FRESH / "predictions.csv", index=False)
    dates = result.issue.dt.tz_convert("Asia/Kolkata")
    print(dates.min(), dates.max(), result.city.nunique(), "cities")
    for day, group in result.groupby(dates.dt.date):
        print(day)
        compare(group)
    print("Combined")
    compare(result)


if __name__ == "__main__":
    run()
