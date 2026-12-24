"""Export one historical forecast time as four compact, offline map files."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..sources import NCR_BBOX
from .conformal import DISTANCE_SCALE_KM, TARGET, interval
from .features import HORIZONS, HOUR
from .spatial import BOUNDS, K, KM_PER_DEGREE, MAX_DISTANCE_KM, ORIGIN, interpolate, xy


def grid_points():
    """1 km spacing, starting in the southwest. Longitude changes fastest."""
    west, south, east, north = map(float, NCR_BBOX.split(","))
    origin = np.array([west, south])
    extent = (np.array([east, north]) - origin) * KM_PER_DEGREE
    width, height = np.floor(extent).astype(int) + 1
    x, y = np.meshgrid(np.arange(width), np.arange(height))
    points = np.column_stack([x.ravel(), y.ravel()]) + (origin - ORIGIN) * KM_PER_DEGREE
    layout = {
        "origin_lon_lat": origin.tolist(), "step_lon_lat": (1 / KM_PER_DEGREE).tolist(),
        "width": int(width), "height": int(height), "spacing_km": 1,
        "order": "west to east, then south to north",
    }
    return layout, points


def map_payload(issue, horizon, stations, radii):
    layout, points = grid_points()
    spatial = interpolate(xy(stations), stations[BOUNDS].to_numpy(), points)
    low, high = interval(spatial, radii["spatial"])
    cells = []
    for centre, lo, hi, distance in zip(spatial.estimate, low, high, spatial.nearest_km):
        if pd.isna(centre):
            cells.append(None)
        else:
            cells.append([round(v, 2) for v in (centre, lo, hi, distance)])
    # Display model forecasts at the monitors, never their future observations.
    low, high = interval(stations.assign(nearest_km=0.0), radii["station"])
    markers = stations.assign(lower=low, upper=high)
    return {
        "mode": "historical_replay", "issue_utc": issue.isoformat(), "horizon_hours": horizon,
        "target_end_utc": (issue + horizon * HOUR).isoformat(), "unit": "µg/m³",
        "target_coverage": TARGET, "max_distance_km": MAX_DISTANCE_KM,
        "sources": ["OpenAQ / CPCB", "Open-Meteo Previous Runs"],
        "grid": layout, "cell_fields": ["estimate", "lower", "upper", "nearest_km"],
        "cells": cells,
        "stations": markers[["location_id", "city", "longitude", "latitude", *BOUNDS]].to_dict("records"),
    }


def export(run_dir):
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    radii = json.loads((run_dir / "radii.json").read_text(encoding="utf-8"))
    expected = {"horizons": list(HORIZONS), "target_coverage": TARGET, "neighbours": K,
                "distance_scale_km": DISTANCE_SCALE_KM, "max_distance_km": MAX_DISTANCE_KM}
    if any(config.get(key) != value for key, value in expected.items()):
        raise ValueError("Grid settings differ from the calibration run")
    meta = pd.read_csv(run_dir / "stations.csv")
    data = pd.read_csv(run_dir / "predictions.csv.gz",
                       usecols=["kind", "issue", "location_id", "horizon", *BOUNDS])
    data = data.loc[data.kind == "station"].dropna(subset=BOUNDS).copy()
    data["issue"] = pd.to_datetime(data.issue, utc=True)
    counts = data.groupby(["issue", "horizon"]).location_id.nunique().unstack()
    ready = counts.reindex(columns=HORIZONS).ge(3).all(axis=1)
    if not ready.any():
        raise ValueError("No shared forecast time with at least three stations per horizon")
    issue = counts.index[ready].max()
    folder = run_dir / "grid"
    folder.mkdir(exist_ok=True)
    for horizon in HORIZONS:
        sample = data.loc[(data.issue == issue) & (data.horizon == horizon)]
        stations = sample.merge(meta, on="location_id", how="left", validate="one_to_one")
        payload = map_payload(issue, horizon, stations, radii[str(horizon)])
        path = folder / f"grid_{horizon}h.json"
        temp = path.with_suffix(".part")
        temp.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                        encoding="utf-8")
        temp.replace(path)
        print(path, issue, len(stations), "stations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    export(parser.parse_args().run_dir)
