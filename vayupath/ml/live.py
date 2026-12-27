"""Refresh the browser forecast from Neon without exposing credentials."""

import argparse
import gzip
import json
import os
from time import sleep

import numpy as np
import pandas as pd
import psycopg
from dotenv import load_dotenv

from ..quality import MAX_AGE, WEST, EAST, SOUTH, NORTH
from ..roads import OUTPUT
from ..sources import VARIABLES
from .evaluation import HIGH_PM
from .features import HORIZONS, HOUR, wind_components
from .grid import grid_points
from .live_model import apply_cpcb, features, predict
from .spatial import interpolate, xy

# Keep the CPCB index separate from measured PM2.5.
AIR = """
WITH latest AS (
    SELECT DISTINCT ON (city, source) id, city, source, raw
    FROM snapshots
    WHERE source IN ('openaq','cpcb') AND fetched_at BETWEEN %s AND %s
    ORDER BY city, source, fetched_at DESC
)
SELECT l.city, s.latitude::text, s.longitude::text, p.measured_at, p.pm25_ug_m3, NULL
FROM latest l JOIN openaq_pm25 p ON p.snapshot_id = l.id
JOIN openaq_stations s USING (location_id)
UNION ALL
SELECT l.city, r->>'latitude', r->>'longitude', a.updated_at, NULL, a.reported_avg
FROM latest l JOIN cpcb_averages a ON a.snapshot_id = l.id
CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN l.source = 'cpcb' THEN l.raw ELSE '[]'::jsonb END) r
WHERE trim(r->>'station') = a.station AND r->>'pollutant_id' = 'PM2.5'
"""

WEATHER = """
SELECT DISTINCT ON (city, valid_at) city, valid_at, fetched_at, variables
FROM weather_forecasts JOIN snapshots ON snapshots.id = snapshot_id
WHERE fetched_at BETWEEN %s AND %s
ORDER BY city, valid_at, fetched_at DESC
"""


def read_inputs(db, now):
    window = (now - MAX_AGE, now)
    air = db.execute(AIR, window).fetchall()
    stations = pd.DataFrame(air, columns=["city", "latitude", "longitude", "observed", "last_pm", "cpcb_avg"])
    for name in ["latitude", "longitude", "last_pm", "cpcb_avg"]:
        stations[name] = pd.to_numeric(stations[name], errors="coerce")
    valid = (stations.latitude.between(SOUTH, NORTH) & stations.longitude.between(WEST, EAST)
             & stations.observed.between(*window))
    stations = stations[valid]
    primary = stations[stations.last_pm.notna()]
    backup = stations[stations.last_pm.isna()]
    covered = set(primary.city)
    if (primary.city == "Delhi").sum() < 5:
        covered.discard("Delhi")
    backup = backup[~backup.city.isin(covered)]
    stations = pd.concat([primary, backup]).drop_duplicates(["latitude", "longitude"]).reset_index(drop=True)
    weather = db.execute(WEATHER, window).fetchall()
    return stations, pd.DataFrame(weather, columns=["city", "valid", "fetched", "values"])


def build_grid(stations, weather, issue, horizon):
    end = issue + horizon * HOUR
    valid = (end - HOUR / 2).floor("h")
    batch = weather[weather.valid == valid]
    sites = stations.merge(batch, on="city", validate="many_to_one")
    if len(sites) < 5 or "Delhi" not in sites.city.values:
        raise ValueError("Insufficient fresh Delhi coverage")
    fields = pd.DataFrame(sites["values"].tolist())[list(VARIABLES)].astype(float)
    if not np.isfinite(fields.to_numpy()).all():
        raise ValueError("Invalid weather")
    x = features(sites, pd.Series(end, index=sites.index), wind_components(fields))
    layout, points = grid_points()
    bounds, cpcb_count = apply_cpcb(predict(x, horizon), sites, horizon)
    forecasts = interpolate(xy(sites), bounds, points)
    cells = []
    for row in forecasts.itertuples():
        if pd.isna(row.estimate):
            cells.append(None)
        else:
            cells.append([round(v, 2) for v in (row.estimate, row.lower, row.upper, row.nearest_km)])
    oldest = min(sites.observed.min(), sites.fetched.min())
    return {
        "mode": "live", "issue_utc": issue.isoformat(), "horizon_hours": horizon,
        "expires_utc": (oldest + MAX_AGE).isoformat(), "oldest_input_utc": oldest.isoformat(),
        "monitors": len(sites), "pm_inputs": int(sites.last_pm.count()),
        "cpcb_inputs": cpcb_count,
        "grid": layout, "cells": cells, "severe": {"threshold": HIGH_PM},
    }


def refresh():
    issue = pd.Timestamp.now(tz="UTC").floor("min")
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as db:
        db.read_only = True
        stations, weather = read_inputs(db, issue)
    grids = [build_grid(stations, weather, issue, h) for h in HORIZONS]
    print("CPCB corrections by horizon", {g["horizon_hours"]: g["cpcb_inputs"] for g in grids})
    OUTPUT.mkdir(parents=True, exist_ok=True)
    path = OUTPUT / "live.json.gz"
    temp = path.with_suffix(".part")
    with gzip.open(temp, "wt", encoding="utf-8") as stream:
        json.dump(grids, stream, allow_nan=False, separators=(",", ":"))
    temp.replace(path)
    print(issue, len(stations), "monitors,", stations.last_pm.count(), "OpenAQ inputs", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    load_dotenv()
    while True:
        try:
            refresh()
        except Exception as error:
            print("Live forecast unavailable:", type(error).__name__, flush=True)
            if not args.watch:
                raise SystemExit(1)
        if not args.watch:
            break
        sleep(600)
