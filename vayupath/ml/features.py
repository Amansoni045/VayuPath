from math import ceil

import numpy as np
import pandas as pd

from ..clean_history import FLAT_RUN_HOURS
from .weather import UNITS

HORIZONS = (1, 3, 6, 24)
HOUR = pd.Timedelta(1, unit="h")
DEFAULT_DELAY = 2
LABEL_LOOKAHEAD = FLAT_RUN_HOURS - 1
EARTH_RADIUS_KM = 6371


def load_air(root):
    frame = pd.read_csv(root / "hourly.csv", keep_default_na=False)
    frame["end"] = pd.to_datetime(frame.end_utc, utc=True)
    start = pd.to_datetime(frame.start_utc, utc=True)
    if not (frame.end - start).eq(HOUR).all():
        raise ValueError("Expected hourly PM2.5 intervals")
    if not np.isfinite(frame.pm25_ug_m3).all() or frame.pm25_ug_m3.lt(0).any():
        raise ValueError("Invalid PM2.5 concentration")
    if frame.duplicated(["location_id", "end"]).any():
        raise ValueError("Resolve multiple sensors per station-hour before forecasting")
    meta = frame[["location_id", "city", "latitude", "longitude"]].drop_duplicates()
    meta = meta.set_index("location_id", verify_integrity=True).sort_index()
    return frame, meta


def hourly_panels(frame):
    times = pd.date_range(frame.end.min(), frame.end.max(), freq="h", name="end")
    if not frame.end.isin(times).all():
        raise ValueError("Inconsistent hourly clock alignment")

    readings = frame[["end", "location_id"]].copy()
    readings["labels"] = frame.pm25_ug_m3.where(frame["flags"].eq(""))
    readings["history"] = frame.pm25_ug_m3.where(frame["flags"].isin(["", "flat_run"]))
    panels = readings.pivot(index="end", columns="location_id").reindex(times)
    labels = panels["labels"].sort_index(axis=1)
    history = panels["history"].sort_index(axis=1)
    trailing = history.rolling(FLAT_RUN_HOURS, min_periods=FLAT_RUN_HOURS)
    flat_run_detected = trailing.min().eq(trailing.max())
    return history.mask(flat_run_detected), labels


def _station_distances_km(coordinates):
    latitude, longitude = np.radians(coordinates).T
    latitude_gap = latitude[:, None] - latitude
    longitude_gap = longitude[:, None] - longitude
    latitude_factor = np.outer(np.cos(latitude), np.cos(latitude))
    haversine = np.sin(latitude_gap / 2) ** 2 + latitude_factor * np.sin(longitude_gap / 2) ** 2
    half_angle = np.arcsin(np.sqrt(np.clip(haversine, 0, 1)))
    return 2 * EARTH_RADIUS_KM * half_angle


def neighbour_mean(released, meta, k=5):
    coordinates = meta.loc[released.columns, ["latitude", "longitude"]].to_numpy(dtype=float)
    if not np.isfinite(coordinates).all():
        raise ValueError("Invalid station coordinates")

    distances = _station_distances_km(coordinates)
    np.fill_diagonal(distances, np.inf)
    neighbour_count = min(k, len(coordinates) - 1)
    nearest = np.argsort(distances, axis=1)[:, :neighbour_count]
    weights = np.zeros_like(distances)
    station_rows = np.arange(len(coordinates))[:, None]
    nearest_distances = distances[station_rows, nearest]
    weights[station_rows, nearest] = 1 / np.maximum(nearest_distances, 1)

    weighted_sum = released.fillna(0).to_numpy() @ weights.T
    available_weight = released.notna().to_numpy(dtype=float) @ weights.T
    available_weight[available_weight == 0] = np.nan
    averages = weighted_sum / available_weight
    return pd.DataFrame(averages, index=released.index, columns=released.columns)


def lag_features(history, meta, delay=DEFAULT_DELAY, neighbours=True):
    if delay < 0:
        raise ValueError("Reporting delay must be nonnegative")
    released = history.shift(delay)
    features = {
        "last_pm": released.ffill(limit=1),
        "missed_release": released.isna().astype(float),
    }
    for lag in (1, 2, 3, 6, 12, 24):
        features[f"lag_{lag}"] = released.shift(lag)
    for width in (3, 6, 24):
        features[f"mean_{width}"] = released.rolling(width, min_periods=2).mean()
        features[f"count_{width}"] = released.rolling(width, min_periods=1).count()
    features["change_3"] = released - features["lag_3"]
    if neighbours:
        features["neighbour_pm"] = neighbour_mean(released, meta)
    return features


def weather_features(examples, weather, horizon):
    target_midpoint = examples.target_end - HOUR / 2
    valid_at = target_midpoint.dt.floor("h")
    days_back = 2 if horizon == 24 else 1
    forecast_time = valid_at - 24 * days_back * HOUR
    if (forecast_time > examples.issue).any():
        raise ValueError("Weather forecast postdates issue time")

    keys = pd.MultiIndex.from_arrays([examples.city, valid_at], names=["city", "valid_at"])
    fields = [f"{field}_previous_day{days_back}" for field in UNITS]
    result = weather[fields].reindex(keys)
    result.columns = list(UNITS)
    result.index = examples.index
    if result.isna().all().all():
        raise ValueError("No matching weather for this horizon")

    return wind_components(result)


def wind_components(result):
    angle = np.radians(result.pop("wind_direction_10m"))
    speed = result["wind_speed_10m"]
    result["wind_east"] = -speed * np.sin(angle)
    result["wind_north"] = -speed * np.cos(angle)
    return result


def _add_time_features(features, target_end):
    local_start = target_end.dt.tz_convert("Asia/Kolkata") - HOUR
    cycles = [
        ("hour", local_start.dt.hour, 24),
        ("weekday", local_start.dt.dayofweek, 7),
        ("month", local_start.dt.month - 1, 12),
    ]
    for name, values, period in cycles:
        angle = 2 * np.pi * values / period
        features[f"{name}_sin"] = np.sin(angle)
        features[f"{name}_cos"] = np.cos(angle)


def examples_for_horizon(history, labels, meta, lags, horizon, delay, weather=None):
    if horizon not in HORIZONS:
        raise ValueError("Unsupported forecast horizon")
    index = pd.MultiIndex.from_product(
        [history.index, history.columns], names=["issue", "location_id"]
    )
    info = index.to_frame(index=False)
    info["target_end"] = info.issue + horizon * HOUR
    info["city"] = info.location_id.map(meta.city)
    info["actual"] = labels.shift(-horizon).to_numpy().ravel()
    info["label_ready"] = info.target_end + (delay + LABEL_LOOKAHEAD) * HOUR
    info["persistence"] = lags["last_pm"].to_numpy().ravel()

    days_back = ceil((horizon + delay) / 24)
    seasonal = history.shift(24 * days_back - horizon)
    info["seasonal_naive"] = seasonal.to_numpy().ravel()

    features = pd.DataFrame({
        name: values.to_numpy().ravel() for name, values in lags.items()
    })
    for coordinate in ("latitude", "longitude"):
        features[coordinate] = info.location_id.map(meta[coordinate])
    _add_time_features(features, info.target_end)
    if weather is not None:
        forecasts = weather_features(info, weather, horizon)
        features = pd.concat([features, forecasts], axis=1)
    return info, features
