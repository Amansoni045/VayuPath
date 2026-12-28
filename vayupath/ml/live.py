"""Refresh the browser forecast from Neon without exposing credentials."""

import argparse
import gzip
import json
import os
from pathlib import Path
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
from .live_calibration import calibrate
from .live_model import apply_cpcb, features, predict
from .live_risk import station_risk
from .spatial import interpolate, xy

ROUTE_INTERVALS = json.loads(Path(__file__).with_name("route_intervals.json").read_text())

# Keep the CPCB index separate from measured PM2.5.
AIR = """
WITH recent AS (
    SELECT id, city, source, raw, fetched_at FROM snapshots
    WHERE source IN ('openaq','cpcb') AND fetched_at BETWEEN %s AND %s
), latest AS (
    SELECT DISTINCT ON (city, source) id, city, source, raw
    FROM recent WHERE source = 'cpcb'
    ORDER BY city, source, fetched_at DESC
), monitors AS (
    SELECT DISTINCT ON (p.location_id) r.city, p.location_id, p.measured_at, p.pm25_ug_m3
    FROM recent r JOIN openaq_pm25 p ON p.snapshot_id = r.id
    WHERE p.measured_at <= r.fetched_at
    ORDER BY p.location_id, p.measured_at DESC, r.fetched_at DESC
)
SELECT p.city, s.latitude::text, s.longitude::text, p.measured_at, p.pm25_ug_m3, NULL
FROM monitors p JOIN openaq_stations s USING (location_id)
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


def read_inputs(db, now, valid_for=pd.Timedelta(0)):
    window = (now - MAX_AGE, now)
    air = db.execute(AIR, window).fetchall()
    stations = pd.DataFrame(air, columns=["city", "latitude", "longitude", "observed", "last_pm", "cpcb_avg"])
    for name in ["latitude", "longitude", "last_pm", "cpcb_avg"]:
        stations[name] = pd.to_numeric(stations[name], errors="coerce")
    locations = stations[stations.latitude.between(SOUTH, NORTH) & stations.longitude.between(WEST, EAST)]
    cutoff = now + valid_for - MAX_AGE
    stations = locations[locations.observed.between(cutoff, now)]
    primary = stations[stations.last_pm.notna()]
    backup = stations[stations.last_pm.isna()]
    # One ageing monitor can expire the entire map before the next refresh.
    if not valid_for and not primary.empty:
        newest_by_city = primary.groupby("city")["observed"].max()
        threshold = min(cutoff + HOUR / 3, newest_by_city.min())
        lasting = primary[primary.observed >= threshold]
        if (lasting.city == "Delhi").sum() >= 5:
            primary = lasting
    covered = set(primary.city)
    if (primary.city == "Delhi").sum() < 5:
        covered.discard("Delhi")
    backup = backup[~backup.city.isin(covered)]
    stations = pd.concat([primary, backup]).drop_duplicates(["latitude", "longitude"]).reset_index(drop=True)
    if valid_for and (len(stations) < 5 or "Delhi" not in stations.city.values):
        # Coordinates are static. Discard expiring measurements before using weather alone.
        coords = locations[["city", "latitude", "longitude"]].drop_duplicates(["latitude", "longitude"])
        coords = coords.assign(observed=pd.Series(pd.NaT, index=coords.index, dtype="datetime64[ns, UTC]"),
                               last_pm=np.nan, cpcb_avg=np.nan)
        stations = pd.concat([stations, coords], ignore_index=True).drop_duplicates(["latitude", "longitude"])
    weather = db.execute(WEATHER, (cutoff, now)).fetchall()
    return stations, pd.DataFrame(weather, columns=["city", "valid", "fetched", "values"])


def severe_cells(sites, layout):
    west, south = layout["origin_lon_lat"]
    dx, dy = layout["step_lon_lat"]
    warnings = {}
    for site in sites[sites.last_pm >= HIGH_PM].itertuples():
        x = int(np.floor((site.longitude - west) / dx + 0.5))
        y = int(np.floor((site.latitude - south) / dy + 0.5))
        if 0 <= x < layout["width"] and 0 <= y < layout["height"]:
            cell = y * layout["width"] + x
            warnings[cell] = (site.observed + MAX_AGE).isoformat()
    return warnings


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
    calibrated = calibrate(bounds, sites, horizon)
    forecasts = interpolate(xy(sites), calibrated, points)
    cells = []
    for row in forecasts.itertuples():
        if pd.isna(row.estimate):
            cells.append(None)
        else:
            cells.append([round(v, 2) for v in (row.estimate, row.lower, row.upper, row.nearest_km)])
    oldest = min(sites.fetched.min(), sites.observed.min()) if sites.observed.notna().any() else sites.fetched.min()
    source = "openaq" if sites.last_pm.notna().any() else "weather"
    severe = {"threshold": HIGH_PM}
    if horizon == 1:
        severe["persistence"] = severe_cells(sites.sort_values("observed"), layout)
    return {
        "route_factors": None if cpcb_count else ROUTE_INTERVALS[source],
        "mode": "live", "issue_utc": issue.isoformat(), "horizon_hours": horizon,
        "expires_utc": (oldest + MAX_AGE).isoformat(), "oldest_input_utc": oldest.isoformat(),
        "monitors": len(sites), "pm_inputs": int(sites.last_pm.count()),
        "cpcb_inputs": cpcb_count,
        "grid": layout, "cells": cells, "severe": severe,
    }


def forecast_bundle(db, issue):
    stations, weather = read_inputs(db, issue)
    grids = [build_grid(stations, weather, issue, h) for h in HORIZONS]
    expires = min(pd.Timestamp(grid["expires_utc"]) for grid in grids)
    if expires < issue + HOUR:
        backup, weather = read_inputs(db, issue, valid_for=HOUR)
        try:
            standby = [build_grid(backup, weather, issue, h) for h in HORIZONS]
        except ValueError as error:
            print("Standby unavailable:", error)
        else:
            for grid, spare in zip(grids, standby):
                grid["standby"] = spare
    return grids


def refresh():
    issue = pd.Timestamp.now(tz="UTC").floor("min")
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as db:
        db.read_only = True
        grids = forecast_bundle(db, issue)
        hour = issue.tz_convert("Asia/Kolkata").floor("h").tz_convert("UTC")
        windows = []
        for start in (hour, hour + HOUR):
            try:
                risk = station_risk(db, start, issue, track=True)
                if risk and risk["stations"]:
                    windows.append(risk)
                    print("Severe risk", start, len(risk["stations"]), "stations, delay", risk["stations"][0]["delay"])
            except Exception as error:
                print("Station risk unavailable", type(error).__name__)
        if windows:
            grids[0]["severe"]["windows"] = windows
            if "standby" in grids[0]:
                grids[0]["standby"]["severe"]["windows"] = windows
    print("CPCB corrections by horizon", {g["horizon_hours"]: g["cpcb_inputs"] for g in grids})
    OUTPUT.mkdir(parents=True, exist_ok=True)
    path = OUTPUT / "live.json.gz"
    temp = path.with_suffix(".part")
    with gzip.open(temp, "wt", encoding="utf-8") as stream:
        json.dump(grids, stream, allow_nan=False, separators=(",", ":"))
    temp.replace(path)
    print(issue, grids[0]["monitors"], "monitors, standby:", "standby" in grids[0], flush=True)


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
