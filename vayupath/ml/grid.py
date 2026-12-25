"""Export one historical forecast time as four compact, offline map files."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..sources import NCR_BBOX
from .conformal import (
    CALIBRATION_METHOD, PREVIOUS_METHOD, DISTANCE_SCALE_KM, MIN_GROUP, RISK_UPPER, TARGET,
    calibrated_interval, interval, severe_risk, severe_upper,
)
from .evaluation import HIGH_PM
from .features import HORIZONS, HOUR
from .spatial import BOUNDS, K, KM_PER_DEGREE, LOCAL_KM, MAX_DISTANCE_KM, ORIGIN, interpolate, xy


def grid_points():
    west, south, east, north = map(float, NCR_BBOX.split(","))
    southwest = np.array([west, south])
    northeast = np.array([east, north])
    extent_km = (northeast - southwest) * KM_PER_DEGREE
    width, height = np.floor(extent_km).astype(int) + 1

    x, y = np.meshgrid(np.arange(width), np.arange(height))
    offset_km = (southwest - ORIGIN) * KM_PER_DEGREE
    points = np.column_stack([x.ravel(), y.ravel()]) + offset_km
    layout = {
        "origin_lon_lat": southwest.tolist(),
        "step_lon_lat": (1 / KM_PER_DEGREE).tolist(),
        "width": int(width),
        "height": int(height),
        "spacing_km": 1,
        "order": "west to east, then south to north",
    }
    return layout, points


def _grid_cells(forecasts, profile):
    if isinstance(profile, dict):
        lower, upper = calibrated_interval(forecasts, profile)
    else:
        forecasts = forecasts.assign(estimate=forecasts.residual, lower=forecasts.residual_lower,
                                     upper=forecasts.residual_upper)
        lower, upper = interval(forecasts, profile)
    cells = []
    for estimate, low, high, distance in zip(forecasts.estimate, lower, upper, forecasts.nearest_km):
        if pd.isna(estimate):
            cells.append(None)
        else:
            cells.append([round(value, 2) for value in (estimate, low, high, distance)])
    return cells, upper


def map_payload(issue, horizon, stations, radii):
    layout, points = grid_points()
    forecasts = interpolate(xy(stations), stations[BOUNDS].to_numpy(), points)
    cells, grid_upper = _grid_cells(forecasts, radii["spatial"])
    grouped = isinstance(radii["spatial"], dict)
    bounds = calibrated_interval if grouped else interval
    lower, upper = bounds(stations.assign(nearest_km=0.0), radii["station"])
    markers = stations.assign(lower=lower, upper=upper)
    marker_fields = ["location_id", "city", "longitude", "latitude", *BOUNDS]
    payload = {
        "mode": "historical_replay",
        "method": radii["spatial"].get("method", PREVIOUS_METHOD) if grouped else "residual_v1",
        "issue_utc": issue.isoformat(),
        "horizon_hours": horizon,
        "target_end_utc": (issue + horizon * HOUR).isoformat(),
        "unit": "µg/m³",
        "target_coverage": TARGET,
        "max_distance_km": MAX_DISTANCE_KM,
        "sources": ["OpenAQ / CPCB", "Open-Meteo Previous Runs"],
        "grid": layout,
        "cell_fields": ["estimate", "lower", "upper", "nearest_km"],
        "cells": cells,
        "stations": markers[marker_fields].to_dict("records"),
    }
    if "severe" in radii:
        profiles = radii["severe"]
        cell_limits = severe_upper(forecasts, grid_upper, profiles["spatial"])
        station_limits = severe_upper(stations, upper, profiles["station"])
        payload["severe"] = {
            "threshold": HIGH_PM,
            "cell_upper": {int(i): round(value, 2)
                           for i, value in cell_limits[severe_risk(forecasts)].items()},
            "station_upper": {int(stations.at[i, "location_id"]): round(value, 2)
                              for i, value in station_limits[severe_risk(stations)].items()},
        }
    return payload


def _latest_common_issue(forecasts):
    counts = forecasts.groupby(["issue", "horizon"]).location_id.nunique().unstack()
    enough_stations = counts.reindex(columns=HORIZONS).ge(3)
    ready = enough_stations.all(axis=1)
    if not ready.any():
        raise ValueError("No shared forecast time with at least three stations per horizon")
    return counts.index[ready].max()


def export(run_dir):
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    radii = json.loads((run_dir / "radii.json").read_text(encoding="utf-8"))
    expected = {
        "horizons": list(HORIZONS),
        "target_coverage": TARGET,
        "neighbours": K,
        "distance_scale_km": DISTANCE_SCALE_KM,
        "max_distance_km": MAX_DISTANCE_KM,
    }
    grouped = "method" in config
    if grouped:
        if config["method"] not in (PREVIOUS_METHOD, CALIBRATION_METHOD):
            raise ValueError("Unknown grid calibration method")
        expected.update(risk_upper=RISK_UPPER, min_group=MIN_GROUP)
    if "severe_threshold" in config:
        expected.update(severe_threshold=HIGH_PM, local_km=LOCAL_KM)
    for horizon in HORIZONS:
        if ("severe" in radii[str(horizon)]) != ("severe_threshold" in config):
            raise ValueError("Missing or unexpected severe calibration")
        for kind in ("spatial", "station"):
            profile = radii[str(horizon)][kind]
            if isinstance(profile, dict) != grouped:
                raise ValueError("Interval profile does not match the calibration run")
            if grouped and profile.get("method", PREVIOUS_METHOD) != config["method"]:
                raise ValueError("Interval profile does not match the calibration run")
    if any(config.get(key) != value for key, value in expected.items()):
        raise ValueError("Grid settings differ from the calibration run")

    meta = pd.read_csv(run_dir / "stations.csv")
    predictions = pd.read_csv(
        run_dir / "predictions.csv.gz",
        usecols=["kind", "issue", "location_id", "horizon", *BOUNDS],
    )
    forecasts = predictions.loc[predictions.kind == "station"].dropna(subset=BOUNDS).copy()
    forecasts["issue"] = pd.to_datetime(forecasts.issue, utc=True)
    issue = _latest_common_issue(forecasts)
    latest = forecasts.loc[forecasts.issue == issue]

    folder = run_dir / "grid"
    folder.mkdir(exist_ok=True)
    for horizon in HORIZONS:
        sample = latest.loc[latest.horizon == horizon]
        stations = sample.merge(meta, on="location_id", how="left", validate="one_to_one")
        payload = map_payload(issue, horizon, stations, radii[str(horizon)])
        path = folder / f"grid_{horizon}h.json"
        partial_file = path.with_suffix(".part")
        contents = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        partial_file.write_text(contents, encoding="utf-8")
        partial_file.replace(path)
        print(path, issue, len(stations), "stations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    export(parser.parse_args().run_dir)
