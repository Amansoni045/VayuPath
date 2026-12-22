"""Cache Open-Meteo Previous Runs monthly. Download only on explicit invocation."""

import argparse
import json
from pathlib import Path
from time import sleep

import numpy as np
import pandas as pd

from ..history import write_json
from ..sources import CITIES, VARIABLES, client, fetch

ROOT = Path("data/history_12m")
URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
UNITS = {**VARIABLES, "surface_pressure": "hPa"}
FIELDS = {f"{field}_previous_day{day}": unit
          for day in (1, 2) for field, unit in UNITS.items()}


def chunks(root):
    """Include the final day if an OpenAQ interval ends after the UTC cutoff."""
    registry = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    start = pd.Timestamp(registry["start"]).floor("D")
    end = pd.Timestamp(registry["end"]).floor("D") + pd.Timedelta(days=1)
    while start < end:
        stop = min(start + pd.offsets.MonthBegin(1), end)
        for city, (lat, lon) in CITIES.items():
            params = {
                "latitude": lat, "longitude": lon, "timezone": "GMT",
                "start_date": str(start.date()), "end_date": str((stop - pd.Timedelta(days=1)).date()),
                "hourly": ",".join(FIELDS), "wind_speed_unit": "ms",
            }
            path = root / "weather" / city / f"{start.date()}_{stop.date()}.json"
            yield path, city, params
        start = stop


def parse(payload, params):
    """A missing weather value stays missing. A different time axis is an error."""
    if payload["utc_offset_seconds"] != 0:
        raise ValueError("Expected GMT timestamps")
    series = payload["hourly"]
    times = pd.to_datetime(series["time"], utc=True)
    expected = pd.date_range(params["start_date"], params["end_date"], freq="D", tz="UTC")
    expected = pd.date_range(expected[0], periods=len(expected) * 24, freq="h")
    if not times.equals(expected):
        raise ValueError("Unexpected weather hours")
    for name, unit in FIELDS.items():
        if payload["hourly_units"].get(name) != unit or len(series[name]) != len(times):
            raise ValueError(f"Wrong units or length for {name}")
    frame = pd.DataFrame({k: series[k] for k in FIELDS}, index=times, dtype=float)
    if np.isinf(frame.to_numpy()).any():
        raise ValueError("Non-finite weather values")
    return frame


def load_weather(root):
    """Offline only. Never start a download as a side effect of training."""
    pieces = []
    for path, city, params in chunks(root):
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached["params"] != params or cached["url"] != URL:
            raise ValueError(f"Archive configuration changed: {path}")
        frame = parse(cached["response"], params)
        pieces.append(frame.rename_axis("valid_at").assign(city=city))
    weather = pd.concat(pieces).reset_index().set_index(["city", "valid_at"], verify_integrity=True)
    if weather.isna().all().any():
        raise ValueError("At least one archived forecast field is completely missing")
    return weather.sort_index()


def download(root):
    with client() as session:
        for path, city, params in chunks(root):
            if path.exists():
                continue
            sleep(1)
            response = fetch(session, URL, params)
            frame = parse(response, params)
            write_json(path, {"url": URL, "params": params, "response": response,
                              "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat()})
            print(city, params["start_date"], len(frame), "hours")
    weather = load_weather(root)
    print("Missing fraction by variable")
    print(weather.isna().mean().round(3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    download(parser.parse_args().root)
