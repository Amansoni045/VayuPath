"""Backtest frozen models on December 2026 then export station calibration radii."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .features import HOUR, HORIZONS, LABEL_LOOKAHEAD, DEFAULT_DELAY, hourly_panels, load_air, weather_features
from .live_calibration import PROFILE, apply_radius, fit_radius
from .live_model import apply_cpcb, features, predict
from .weather import load_weather

ROOT = Path("data/live_validation_dec26")
CPCB = Path("data/cpcb_validation_dec26")
BOUNDS = ["lower", "estimate", "upper"]
DELAY = (LABEL_LOOKAHEAD + DEFAULT_DELAY) * HOUR


def cpcb_rows(meta, labels):
    # Match the coordinates used for the archived Ridge experiment.
    raw = pd.concat(pd.read_csv(path) for path in (CPCB / "076c6b8e").glob("*.csv"))
    raw = raw[raw.city.isin(meta.city)].dropna(subset=["PM2.5", "latitude", "longitude"]).copy()
    raw["seen"] = pd.to_datetime(raw.fetched_at_utc, utc=True)
    raw["issue"] = (raw.seen - HOUR / 2).dt.ceil("h") + HOUR / 2
    raw["observed"] = pd.to_datetime(raw.last_update, format="%d-%m-%Y %H:%M:%S").dt.tz_localize("Asia/Kolkata").dt.tz_convert("UTC")
    raw = raw[raw.observed.between(raw.issue - 3 * HOUR, raw.seen)]
    raw = raw.sort_values("seen").drop_duplicates(["city", "station", "observed"])
    coords = raw[["city", "latitude", "longitude"]].drop_duplicates()
    matches = coords.merge(meta.reset_index(), on="city", suffixes=("", "_aq"))
    distance = np.hypot((matches.latitude - matches.latitude_aq) * 111,
                        (matches.longitude - matches.longitude_aq) * 98)
    matches = matches[distance <= 0.15].drop_duplicates(list(coords.columns), keep=False)
    raw = raw.merge(matches).sort_values("seen").drop_duplicates(["issue", "location_id"], keep="last")
    # Ridge training targets ended before 13 December.
    rows = raw[raw.issue >= pd.Timestamp("2026-12-14", tz="UTC")].copy()
    rows = rows.rename(columns={"PM2.5": "cpcb_avg"})
    observed = labels.stack()
    samples = {}
    for h in (1, 3, 6):
        end = rows.issue + h * HOUR
        keys = pd.MultiIndex.from_arrays([end, rows.location_id])
        rows_h = rows.assign(target_end=end, actual=observed.reindex(keys).to_numpy())
        samples[h] = rows_h.dropna(subset=["actual"])
    return samples


def forecasts(rows, weather, horizon, source):
    rows = rows.reset_index(drop=True)
    if source != "openaq":
        rows["last_pm"] = np.nan
    x = features(rows, rows.target_end, weather_features(rows, weather, horizon))
    bounds = predict(x, horizon)
    if source == "cpcb":
        bounds, _ = apply_cpcb(bounds, rows, horizon)
    rows[BOUNDS] = bounds
    return rows


def radius(rows):
    return fit_radius(rows[BOUNDS].to_numpy(), rows.actual)


def backtest(rows, source):
    start = "2026-12-17" if source == "cpcb" else "2026-12-08"
    tests = []
    for day, test in rows.groupby(rows.issue.dt.floor("D")):
        if day < pd.Timestamp(start, tz="UTC"):
            continue
        past = rows[rows.target_end + DELAY < day]
        if len(past) < 100 or past.issue.nunique() < 3:
            continue
        adjusted = apply_radius(test[BOUNDS].to_numpy(), radius(past), preserve=source == "cpcb")
        tests.append(test.assign(cal_lower=adjusted[:, 0], cal_upper=adjusted[:, 2]))
    result = pd.concat(tests)
    for prefix, lower, upper in [("raw", result.lower, result.upper),
                                 ("cal", result.cal_lower, result.cal_upper)]:
        result[prefix + "_coverage"] = result.actual.between(lower, upper)
        result[prefix + "_width"] = upper - lower
    return result


def run():
    data, meta = load_air(ROOT)
    history, labels = hourly_panels(data)
    if history.index.min() <= pd.Timestamp("2026-12-01 00:30", tz="UTC"):
        raise ValueError("Validation overlaps model training")
    weather = load_weather(ROOT)
    cpcb = cpcb_rows(meta, labels)
    profiles = {}
    results = []
    for horizon in HORIZONS:
        pairs = pd.concat([labels.shift(-horizon).stack().rename("actual"),
                           history.shift(1).stack().rename("last_pm")], axis=1).dropna()
        rows = pairs.reset_index().rename(columns={"end": "issue"}).join(meta, on="location_id")
        rows["target_end"] = rows.issue + horizon * HOUR
        samples = {"openaq": rows, "weather": rows}
        if horizon != 24:
            samples["cpcb"] = cpcb[horizon]
        profiles[horizon] = {}
        for source, sample in samples.items():
            predicted = forecasts(sample, weather, horizon, source)
            tested = backtest(predicted, source)
            results.append(tested.assign(source=source, horizon=horizon))
            profiles[horizon][source] = radius(predicted)

    scores = pd.concat(results, ignore_index=True)
    columns = ["raw_coverage", "cal_coverage", "raw_width", "cal_width"]
    groups = scores.groupby(["source", "horizon"])
    summary = groups[columns].mean().assign(n=groups.size(), issues=groups.issue.nunique())
    print(summary.round(4).to_string())
    print(scores.groupby("horizon")[columns].mean().round(4))
    print(scores.groupby("source")[columns].mean().round(4))
    print(scores[columns].mean(), len(scores))
    summary.to_csv(ROOT / "interval_backtest.csv")
    PROFILE.write_text(json.dumps(profiles, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    run()
