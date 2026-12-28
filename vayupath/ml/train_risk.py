"""Rebuild fresh and delayed severe-risk models from the historical archives."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from scipy.special import expit
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .calibrate_live import DELAY
from .evaluation import HIGH_PM
from .features import HOUR, hourly_panels, load_air, weather_features
from .risk_features import calibration_inputs, signals
from .weather import ROOT, load_weather

EXTENDED = Path("data/extended25")
PRIOR = Path("data/prior_oct25")
UNSEEN = Path("data/unseen_nov25")
START = pd.Timestamp("2025-11-03", tz="UTC")
STOP = pd.Timestamp("2025-12-01", tz="UTC")
JANUARY = pd.Timestamp("2026-01-01", tz="UTC")
OCTOBER = pd.Timestamp("2026-10-01", tz="UTC")
DECEMBER = pd.Timestamp("2026-12-01", tz="UTC")


def archive():
    prior, old_meta = load_air(PRIOR)
    sources = [PRIOR, UNSEEN]
    early, early_meta = load_air(EXTENDED)
    if early.end.max() >= prior.end.min():
        raise ValueError("Overlapping training archives")
    prior = pd.concat([early, prior], ignore_index=True)
    old_meta = old_meta.combine_first(early_meta)
    sources.insert(0, EXTENDED)
    recent, meta = load_air(UNSEEN)
    if prior.end.max() > START + HOUR or recent.end.min() < START:
        raise ValueError("Unexpected station archive dates")
    frame = pd.concat([prior, recent[recent.end < STOP]], ignore_index=True)
    if frame.duplicated(["location_id", "end"]).any():
        raise ValueError("Duplicate station-hour")
    weather = pd.concat([load_weather(root) for root in sources])
    return frame, old_meta.combine_first(meta), weather[~weather.index.duplicated(keep="last")]


def training_data():
    frame, meta, weather = archive()
    extra, sites = load_air(ROOT)
    frame = pd.concat([frame, extra[extra.end < DECEMBER]], ignore_index=True)
    meta = meta.combine_first(sites)
    weather = pd.concat([weather, load_weather(ROOT)])
    weather = weather[~weather.index.duplicated(keep="last")]
    history, labels = hourly_panels(frame)
    rows = labels.shift(-1).stack().rename("actual").reset_index().rename(columns={"end": "issue"})
    rows = rows.join(meta[["city", "latitude", "longitude"]], on="location_id")
    rows["target_end"] = rows.issue + HOUR
    base = rows[["latitude", "longitude"]].join(weather_features(rows, weather, 1))
    base["hour"] = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    return rows, base, signals(history, meta)


def risk_inputs(rows, weather, context, delay):
    observed = rows.issue - delay * HOUR
    keys = pd.MultiIndex.from_arrays([observed, rows.location_id])
    inputs = context.reindex(keys)
    inputs.index = rows.index
    return weather.join(inputs)


def new_classifier():
    return LGBMClassifier(n_estimators=150, learning_rate=0.05, num_leaves=31,
                          min_child_samples=60, n_jobs=2, random_state=42, verbosity=-1)


def train(rows, inputs, cutoff, weight):
    eligible = (rows.target_end + DELAY < cutoff) & (inputs.pm < HIGH_PM)
    severe = rows.actual[eligible] >= HIGH_PM
    if not severe.any() or severe.all():
        raise ValueError("Need severe and non-severe examples")
    model = new_classifier()
    if weight != 1:
        model.set_params(scale_pos_weight=weight)
    return model.fit(inputs[eligible], severe)


def calibration_window(rows, inputs, start, stop):
    ready = rows.target_end + DELAY < stop
    return (rows.issue >= start) & ready & (inputs.pm < HIGH_PM)


def fit_calibration(prior):
    model = make_pipeline(SimpleImputer(), StandardScaler(), LogisticRegression())
    model.fit(calibration_inputs(prior), prior.actual >= HIGH_PM)
    fill, scale, regression = model
    weights = regression.coef_[0] / scale.scale_
    settings = dict(fill=fill.statistics_.tolist(), weights=weights.tolist(),
                    intercept=float(regression.intercept_[0] - scale.mean_ @ weights))
    return settings


def fit(rows, inputs, delay):
    model = train(rows, inputs, JANUARY, 4)
    if delay == 1:
        start = JANUARY - 28 * 24 * HOUR
        early = train(rows, inputs, start, 4)
        mask = calibration_window(rows, inputs, start, JANUARY)
    else:
        early = model
        mask = calibration_window(rows, inputs, JANUARY, OCTOBER) & inputs.regional.notna()
    prior = inputs[mask].copy()
    prior["logit"] = early.predict(prior, raw_score=True)
    prior["actual"] = rows.actual[mask]
    return model, fit_calibration(prior)


def run(folder=Path("data/risk_models")):
    rows, base, context = training_data()
    folder.mkdir(parents=True, exist_ok=True)
    for delay, suffix in [(1, ""), (2, "_2h")]:
        inputs = risk_inputs(rows, base, context, delay)
        model, params = fit(rows, inputs, delay)
        test = (rows.issue >= OCTOBER) & (rows.target_end < DECEMBER)
        eligible = test & (inputs.pm < HIGH_PM) & inputs.regional.notna()
        features = inputs[eligible]
        logits = model.predict(features, raw_score=True)
        x = calibration_inputs(features.assign(logit=logits))
        x = x.fillna(dict(zip(x.columns, params["fill"])))
        p = expit(x @ params["weights"] + params["intercept"])
        y = (rows.actual[eligible] >= HIGH_PM).astype(float)
        brier = ((p - y) ** 2).mean()
        if y.empty or not np.isfinite(p).all() or brier >= y.var(ddof=0):
            raise ValueError("No skill over constant probability")
        print(delay, "hour delay", len(y), "examples, Brier", brier)
        model.booster_.save_model(str(folder / f"risk_model{suffix}.txt"))
        (folder / f"risk_calibration{suffix}.json").write_text(json.dumps(params, indent=2) + "\n")


if __name__ == "__main__":
    run()
