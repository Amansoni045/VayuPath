"""Lagged GFS mixing and inversion features for the one-hour warning replay."""

from pathlib import Path
from time import sleep

import numpy as np
import pandas as pd

from ..sources import CITIES, client
from .features import HOUR
from .onset import upwind

CACHE = Path("data/atmosphere")
URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
FIELDS = {"boundary_layer_height": "m", "temperature_2m": "°C", "temperature_100m": "°C"}


def download():
    CACHE.mkdir(parents=True, exist_ok=True)
    with client() as session:
        for city, (lat, lon) in CITIES.items():
            for start, end in [("2025-02-22", "2025-12-31"), ("2026-01-01", "2026-11-30")]:
                path = CACHE / f"{city}_{start}.csv"
                if path.exists():
                    continue
                params = dict(latitude=lat, longitude=lon, start_date=start, end_date=end,
                              models="gfs_global", hourly=",".join(FIELDS), timezone="GMT")
                sleep(1)
                response = session.get(URL, params=params, timeout=90)
                response.raise_for_status()
                data = response.json()
                if any(data["hourly_units"][k] != unit for k, unit in FIELDS.items()):
                    raise ValueError("Unexpected forecast units")
                frame = pd.DataFrame(data["hourly"])
                expected = pd.date_range(start, end, freq="h", inclusive="left").size + 24
                if len(frame) != expected or frame.time.duplicated().any():
                    raise ValueError("Invalid hourly archive")
                print(city, start, frame.isna().sum().to_dict(), flush=True)
                frame.assign(city=city).to_csv(path, index=False)


if __name__ == "__main__":
    download()


def load_archive():
    files = [CACHE / f"{city}_{day}.csv" for city in CITIES for day in ("2025-02-22", "2026-01-01")]
    data = pd.concat(pd.read_csv(path) for path in files)
    data["time"] = pd.to_datetime(data.time, utc=True)
    return data.set_index(["city", "time"], verify_integrity=True)


def mixing(rows, archive):
    valid = rows.issue.dt.floor("h") - 6 * HOUR
    fields = archive.reindex(pd.MultiIndex.from_arrays([rows.city, valid]))
    fields.index = rows.index
    return pd.DataFrame({
        "mixing_height": fields.boundary_layer_height,
        "inversion_proxy": fields.temperature_100m - fields.temperature_2m,
    })


def wind_changes(current, previous):
    speed = current.wind_speed_10m
    prior = previous.wind_speed_10m
    east = current.wind_east
    north = current.wind_north
    dot = east * previous.wind_east + north * previous.wind_north
    cosine = dot / (speed * prior).where((speed >= 0.5) & (prior >= 0.5))
    return pd.DataFrame({
        "wind_speed_change": speed - prior,
        "wind_turn_degrees": np.degrees(np.arccos(cosine.clip(-1, 1))),
    })


def transport(rows, wind, previous, history, meta):
    features = wind_changes(wind, previous)
    features["upwind_pm"] = upwind(rows, wind, history.shift(1), meta.loc[history.columns])
    return features
