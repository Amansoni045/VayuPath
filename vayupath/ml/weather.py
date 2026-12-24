"""Cache monthly Open-Meteo forecasts for each city."""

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
ONE_DAY = pd.Timedelta(1, unit="D")
FIELDS = {
    f"{field}_previous_day{day}": unit
    for day in (1, 2)
    for field, unit in UNITS.items()
}


def chunks(root):
    registry = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    start = pd.Timestamp(registry["start"]).floor("D")
    end = pd.Timestamp(registry["end"]).floor("D") + ONE_DAY
    while start < end:
        stop = min(start + pd.offsets.MonthBegin(1), end)
        last_date = (stop - ONE_DAY).date()
        for city, (latitude, longitude) in CITIES.items():
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "timezone": "GMT",
                "start_date": str(start.date()),
                "end_date": str(last_date),
                "hourly": ",".join(FIELDS),
                "wind_speed_unit": "ms",
            }
            path = root / "weather" / city / f"{start.date()}_{stop.date()}.json"
            yield path, city, params
        start = stop


def parse(payload, params):
    if payload["utc_offset_seconds"] != 0:
        raise ValueError("Expected GMT timestamps")
    series = payload["hourly"]
    times = pd.to_datetime(series["time"], utc=True)
    start = pd.Timestamp(params["start_date"], tz="UTC")
    end_exclusive = pd.Timestamp(params["end_date"], tz="UTC") + ONE_DAY
    expected_hours = pd.date_range(start, end_exclusive, freq="h", inclusive="left")
    if not times.equals(expected_hours):
        raise ValueError("Unexpected weather hours")
    for name, unit in FIELDS.items():
        if payload["hourly_units"].get(name) != unit or len(series[name]) != len(times):
            raise ValueError(f"Wrong units or length for {name}")
    frame = pd.DataFrame({field: series[field] for field in FIELDS}, index=times, dtype=float)
    if np.isinf(frame.to_numpy()).any():
        raise ValueError("Non-finite weather values")
    return frame


def load_weather(root):
    monthly_frames = []
    for path, city, params in chunks(root):
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached["params"] != params or cached["url"] != URL:
            raise ValueError(f"Archive configuration changed: {path}")
        frame = parse(cached["response"], params)
        monthly_frames.append(frame.rename_axis("valid_at").assign(city=city))
    weather = pd.concat(monthly_frames).reset_index()
    weather = weather.set_index(["city", "valid_at"], verify_integrity=True)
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
            write_json(path, {
                "url": URL,
                "params": params,
                "response": response,
                "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
            })
            print(city, params["start_date"], len(frame), "hours")
    weather = load_weather(root)
    print("Missing fraction by variable")
    print(weather.isna().mean().round(3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    download(parser.parse_args().root)
