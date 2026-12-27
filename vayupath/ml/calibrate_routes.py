"""Replay Central Delhi trips against time-weighted station estimates."""

import json
import subprocess
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd

from .calibrate_live import BOUNDS, DELAY, ROOT, forecasts, radius
from .conformal import TARGET
from .features import HOUR, HORIZONS, hourly_panels, load_air
from .grid import grid_points
from .live_calibration import apply_radius
from .spatial import interpolate, xy
from .weather import load_weather

WINDOW = 24
MODES = ("walk", "drive")


def sample_routes():
    layout, points = grid_points()
    paths = json.loads(subprocess.check_output(["node", "routing/sample-trips.mjs", json.dumps(layout)]))
    cells = sorted({cell for pair in paths for path in pair for cell, minutes in path})
    if min(cells) < 0:
        raise ValueError("Trip outside grid")
    weights = np.zeros((2, len(paths) * 2, len(cells)))
    for i, pair in enumerate(paths):
        for j, path in enumerate(pair):
            elapsed = 0
            for cell, minutes in path:
                first = min(minutes, max(0, 60 - elapsed))
                weights[:, 2*i+j, cells.index(cell)] += [first, minutes - first]
                elapsed += minutes
    return weights, points[cells]


def observed_routes(labels, meta, weights, points):
    actual = {}
    for end, row in labels.iterrows():
        values = row.dropna()
        if len(values) >= 10:
            bounds = np.repeat(values.to_numpy()[:, None], 3, axis=1)
            actual[end] = interpolate(xy(meta.loc[values.index]), bounds, points).estimate.to_numpy()
    issues = pd.DatetimeIndex([
        t for t in labels.index if t >= pd.Timestamp("2026-12-08", tz="UTC")
        and t + 24*HOUR <= labels.index.max() and all(t+k*HOUR in actual for k in range(1, 14))
    ])
    truth = np.array([[weights[0] @ actual[t+k*HOUR] + weights[1] @ actual[t+(k+1)*HOUR]
                       for k in range(1, 13)] for t in issues])
    return issues, truth


def replay(base, labels, weather, issues, points, minutes, source):
    grids = []
    for h in HORIZONS:
        rows = base[base.issue + h*HOUR <= labels.index.max()].copy()
        rows["target_end"] = rows.issue + h*HOUR
        keys = pd.MultiIndex.from_frame(rows[["target_end", "location_id"]])
        rows["actual"] = labels.stack().reindex(keys).to_numpy()
        pred = forecasts(rows, weather, h, source)
        valid = pred.dropna(subset=["actual", "last_pm"] if source == "openaq" else ["actual"])
        test = pred[pred.issue.isin(issues)]
        routes = {}
        for day, block in test.groupby(test.issue.dt.floor("D")):
            past = valid[valid.target_end + DELAY < day]
            if len(past) < 100 or past.issue.nunique() < 3:
                raise ValueError("Insufficient station calibration data")
            r = radius(past)
            for t, sites in block.groupby("issue"):
                bounds = apply_radius(sites[BOUNDS].to_numpy(), r)
                field = interpolate(xy(sites), bounds, points)
                routes[t] = minutes @ np.round(field[BOUNDS].to_numpy(), 2)
        grids.append(np.stack([routes[t] for t in issues]))
    hourly = []
    for k in range(1, 13):
        right = max(1, np.searchsorted(HORIZONS, k))
        left = right - 1
        fraction = (k - HORIZONS[left]) / (HORIZONS[right] - HORIZONS[left])
        hourly.append(grids[left] + fraction * (grids[right] - grids[left]))
    return np.stack(hourly, axis=1)


def factors(scores):
    recent = scores[-WINDOW:]
    if len(recent) < WINDOW:
        raise ValueError("Need 24 distinct forecast times")
    result = {}
    for j, mode in enumerate(MODES):
        result[mode] = []
        for group in (recent[:, :1, j::2], recent[:, 1:, j::2]):
            rank = ceil(TARGET * (group.size + 1))
            factor = np.partition(group.ravel(), rank - 1)[rank - 1]
            result[mode].append(round(float(np.clip(factor, 0.85, 1.10)), 6))
    return result


def evaluate(issues, truth, predictions):
    lower, median, upper = np.moveaxis(predictions, -1, 0)
    scale = np.where(truth < median, median - lower, upper - median)
    scores = abs(truth - median) / np.maximum(scale, 1e-9)
    if not np.isfinite(scores).all():
        raise ValueError("Incomplete route data")
    adjustment = np.full_like(scores, np.nan)
    for day in issues.floor("D").unique():
        past = scores[issues + 13*HOUR + DELAY < day]
        if len(past) < WINDOW:
            continue
        profile = factors(past)
        for j, mode in enumerate(MODES):
            now, later = profile[mode]
            adjustment[issues.floor("D") == day, :, j::2] = np.array([now] + [later]*11)[:, None]

    test = np.isfinite(adjustment[:, 0, 0])
    print(len(issues[test]), issues[test].min(), issues[test].max())
    best = median.argmin(axis=1, keepdims=True)
    for name, factor in [("before", 1), ("after", adjustment)]:
        low = (median - factor * (median - lower)).clip(min=0)
        high = median + factor * (upper - median)
        hit = (low <= truth) & (truth <= high)
        selected = np.take_along_axis(hit, best, axis=1)
        for metric, values in [("all", hit), ("now", hit[:, 0]), ("best", selected), ("width", high-low)]:
            print(name, metric, values[test].reshape(-1, 2).mean(axis=0))
    return factors(scores)


def run():
    data, meta = load_air(ROOT)
    history, labels = hourly_panels(data)
    weather = load_weather(ROOT)
    weights, points = sample_routes()
    issues, truth = observed_routes(labels, meta, weights, points)
    base = history.shift(1).stack(future_stack=True).rename("last_pm").reset_index()
    base = base.rename(columns={"end": "issue"}).join(meta, on="location_id")
    profiles = {}
    for source in ("openaq", "weather"):
        print(source, MODES)
        predictions = replay(base, labels, weather, issues, points, weights.sum(axis=0), source)
        profiles[source] = evaluate(issues, truth, predictions)
    Path(__file__).with_name("route_intervals.json").write_text(json.dumps(profiles, indent=2) + "\n")


if __name__ == "__main__":
    run()
