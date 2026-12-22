"""Build direct, station-level examples on the exact UTC hour grid."""

import numpy as np
import pandas as pd

from .weather import UNITS

HORIZONS = (1, 3, 6, 24)
HOUR = pd.Timedelta(hours=1)
# The archive does not provide original publication timestamps.
DEFAULT_DELAY = 2
# clean_history marks all six hours once a flat run is recognised.
LABEL_LOOKAHEAD = 5


def load_air(root):
    frame = pd.read_csv(root / "hourly.csv", keep_default_na=False)
    frame["end"] = pd.to_datetime(frame.end_utc, utc=True)
    if not (frame.end - pd.to_datetime(frame.start_utc, utc=True)).eq(HOUR).all():
        raise ValueError("Expected hourly PM2.5 intervals")
    if not np.isfinite(frame.pm25_ug_m3).all() or frame.pm25_ug_m3.lt(0).any():
        raise ValueError("Invalid PM2.5 concentration")
    if frame.duplicated(["location_id", "end"]).any():
        raise ValueError("Resolve multiple sensors per station-hour before forecasting")
    # Preserve distinct locations even when coordinates coincide.
    meta = frame[["location_id", "city", "latitude", "longitude"]].drop_duplicates()
    meta = meta.set_index("location_id", verify_integrity=True).sort_index()
    return frame, meta


def hourly_panels(frame):
    """Return separate panels for causal inputs and retrospectively screened labels."""
    times = pd.date_range(frame.end.min(), frame.end.max(), freq="h", name="end")
    if not frame.end.isin(times).all():
        raise ValueError("Inconsistent hourly clock alignment")

    def panel(mask):
        values = frame.pm25_ug_m3.where(mask)
        return frame.assign(value=values).pivot(
            index="end", columns="location_id", values="value"
        ).reindex(times).sort_index(axis=1)

    labels = panel(frame["flags"].eq(""))
    # The first five observations of a flat run could not have been flagged yet.
    history = panel(frame["flags"].isin(["", "flat_run"]))
    trailing = history.rolling(6, min_periods=6)
    history = history.mask(trailing.min().eq(trailing.max()))
    return history, labels


def neighbour_mean(released, meta, k=5):
    """Inverse-distance weighted PM2.5 of up to k other sites at the same hour."""
    coords = meta.loc[released.columns, ["latitude", "longitude"]].to_numpy(dtype=float)
    if not np.isfinite(coords).all():
        raise ValueError("Invalid station coordinates")
    lat, lon = np.radians(coords).T
    dlat = lat[:, None] - lat
    dlon = lon[:, None] - lon
    h = np.sin(dlat / 2)**2 + np.outer(np.cos(lat), np.cos(lat)) * np.sin(dlon / 2)**2
    km = 12742 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))
    np.fill_diagonal(km, np.inf)
    nearest = np.argsort(km, axis=1)[:, :min(k, len(coords) - 1)]
    weights = np.zeros_like(km)
    rows = np.arange(len(coords))[:, None]
    # A floor limits the influence of near-coincident monitors.
    weights[rows, nearest] = 1 / np.maximum(km[rows, nearest], 1)
    num = released.fillna(0).to_numpy() @ weights.T
    den = released.notna().to_numpy(dtype=float) @ weights.T
    return pd.DataFrame(num, index=released.index, columns=released.columns).div(
        np.where(den > 0, den, np.nan)
    )


def lag_features(history, meta, delay=DEFAULT_DELAY, neighbours=True):
    """All lags refer to elapsed hours from the latest eligible interval end."""
    if delay < 0:
        raise ValueError("Reporting delay must be nonnegative")
    released = history.shift(delay)
    # Allow a single missed release. Other lags stay missing at exact clock gaps.
    features = {
        "last_pm": released.ffill(limit=1),
        "missed_release": released.isna().astype(float),
    }
    for lag in (1, 2, 3, 6, 12, 24):
        features[f"lag_{lag}"] = released.shift(lag)
    for width in (3, 6, 24):
        features[f"mean_{width}"] = released.rolling(width, min_periods=2).mean()
        features[f"count_{width}"] = released.rolling(width, min_periods=1).count()
    features["change_3"] = released - released.shift(3)
    if neighbours:
        features["neighbour_pm"] = neighbour_mean(released, meta)
    return features


def weather_features(examples, weather, horizon):
    """Use forecasts for the nearest preceding UTC hour to the target midpoint."""
    valid = examples.target_end - HOUR / 2
    valid = valid.dt.floor("h")
    day = 2 if horizon == 24 else 1
    if (valid - 24 * day * HOUR > examples.issue).any():
        raise ValueError("Weather forecast postdates issue time")
    keys = pd.MultiIndex.from_arrays([examples.city, valid], names=["city", "valid_at"])
    selected = weather.reindex(keys)
    result = pd.DataFrame(index=examples.index)
    for field in UNITS:
        result[field] = selected[f"{field}_previous_day{day}"].to_numpy()
    if result.isna().all(axis=1).all():
        raise ValueError("No matching weather for this horizon")
    angle = np.radians(result.pop("wind_direction_10m"))
    speed = result["wind_speed_10m"]
    result["wind_east"] = -speed * np.sin(angle)
    result["wind_north"] = -speed * np.cos(angle)
    return result


def examples_for_horizon(history, labels, meta, lags, horizon, delay, weather=None):
    """Keep raw timestamps, labels and IDs separate from the model features."""
    if horizon not in HORIZONS:
        raise ValueError("Unsupported forecast horizon")
    times, locations = history.index, history.columns
    index = pd.MultiIndex.from_product([times, locations], names=["issue", "location_id"])
    info = index.to_frame(index=False)
    info["target_end"] = info.issue + horizon * HOUR
    info["city"] = info.location_id.map(meta.city)
    info["actual"] = labels.shift(-horizon).to_numpy().ravel()
    # The last valid training label must be fully screened before the test starts.
    info["label_ready"] = info.target_end + (delay + LABEL_LOOKAHEAD) * HOUR
    info["persistence"] = lags["last_pm"].to_numpy().ravel()
    # For +24h with delayed readings, yesterday's target is not yet available.
    days_back = (horizon + delay + 23) // 24
    seasonal = history.shift(24 * days_back - horizon)
    info["seasonal_naive"] = seasonal.to_numpy().ravel()

    x = pd.DataFrame({key: values.to_numpy().ravel() for key, values in lags.items()})
    for col in ("latitude", "longitude"):
        x[col] = info.location_id.map(meta[col])
    local = info.target_end.dt.tz_convert("Asia/Kolkata") - HOUR
    for name, values, period in [
        ("hour", local.dt.hour, 24), ("weekday", local.dt.dayofweek, 7),
        ("month", local.dt.month - 1, 12),
    ]:
        x[name + "_sin"] = np.sin(2 * np.pi * values / period)
        x[name + "_cos"] = np.cos(2 * np.pi * values / period)
    if weather is not None:
        x = pd.concat([x, weather_features(info, weather, horizon)], axis=1)
    return info, x
