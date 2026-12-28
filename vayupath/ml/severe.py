"""Train and backtest station-level PM2.5 exceedance probabilities offline."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import Booster, LGBMClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_curve

from .calibrate_live import DELAY
from .evaluation import HIGH_PM
from .features import HORIZONS
from .live_calibration import calibrate
from .live_model import predict
from .models import quantile
from .spikes import TRAIN, VALIDATION, examples, risk_estimate

ROOT = Path("data/severe_dec27")
TUNE = pd.Timestamp("2026-12-16", tz="UTC")
TEST = pd.Timestamp("2026-12-26", tz="UTC")


def split(rows):
    ready = rows.target_end + DELAY
    calibration = ready < TUNE
    tuning = (rows.issue >= TUNE) & (ready < TEST)
    return calibration, tuning


def probability(logits, settings):
    score = settings["slope"] * logits + settings["intercept"]
    return 1 / (1 + np.exp(-np.clip(score, -50, 50)))


def choose_threshold(actual, probabilities):
    if len(np.unique(actual)) != 2:
        raise ValueError("Need both classes for threshold selection")
    precision, recall, thresholds = precision_recall_curve(actual, probabilities)
    f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-12)
    return float(thresholds[np.argmax(f1[:-1])])


def new_classifier():
    return LGBMClassifier(n_estimators=150, learning_rate=0.05, num_leaves=31,
                          min_child_samples=60, n_jobs=2, random_state=42, verbosity=-1)


def train(horizon):
    train_rows, _, x = examples(TRAIN, horizon)
    rows, base, inputs = examples(VALIDATION, horizon)
    if train_rows.target_end.max() + DELAY >= rows.issue.min():
        train_rows = train_rows[train_rows.target_end + DELAY < rows.issue.min()]
        x = x.loc[train_rows.index]
    folder = ROOT / f"{horizon}h"
    folder.mkdir(parents=True, exist_ok=True)
    classifier = new_classifier()
    classifier.fit(x, train_rows.actual >= HIGH_PM)
    classifier.booster_.save_model(str(folder / "classifier.txt"))
    logits = classifier.predict(inputs, raw_score=True)
    labels = rows.actual >= HIGH_PM
    calibration, tuning = split(rows)
    platt = LogisticRegression().fit(logits[calibration, None], labels[calibration])
    settings = {"slope": float(platt.coef_[0, 0]), "intercept": float(platt.intercept_[0])}
    settings["threshold"] = choose_threshold(labels[tuning], probability(logits[tuning], settings))
    (folder / "settings.json").write_text(json.dumps(settings, indent=2))
    print(horizon, "hours", len(x), "training rows", settings, flush=True)

    rows["estimate"] = predict(base, horizon)[:, 1]
    rows["regional_pm"] = inputs[["near0", "ncr0"]].mean(axis=1)
    for level in (50, 75):
        model = quantile(level / 100).fit(x, train_rows.actual)
        model.booster_.save_model(str(folder / f"q{level}.txt"))
        rows[f"q{level}"] = model.predict(inputs)
    rows[rows.target_end + DELAY < TEST].to_csv(folder / "past.csv", index=False)


def score(horizon):

    folder = ROOT / f"{horizon}h"
    settings = json.loads((folder / "settings.json").read_text())
    rows, base, inputs = examples(ROOT, horizon)
    keep = rows.issue >= TEST
    rows = rows.loc[keep].copy()
    inputs = inputs.loc[keep]
    if rows.empty:
        raise ValueError(f"No fresh observations at {horizon}h")

    def forecast(name, raw=False):
        model = Booster(model_file=str(folder / f"{name}.txt"))
        return model.predict(inputs, raw_score=raw, validate_features=True, num_threads=2)

    bounds = predict(base.loc[keep], horizon)
    rows["estimate"] = bounds[:, 1]
    rows["upper"] = calibrate(bounds, rows.assign(cpcb_avg=np.nan), horizon)[:, 2]
    rows["regional_pm"] = inputs[["near0", "ncr0"]].mean(axis=1)
    rows["q50"] = forecast("q50")
    rows["q75"] = forecast("q75")
    past = pd.read_csv(folder / "past.csv", parse_dates=["issue", "target_end"])
    if (past.target_end + DELAY >= TEST).any():
        raise ValueError("Validation labels not available before test")
    joined = pd.concat([past, rows], ignore_index=True)
    rows["previous"] = risk_estimate(joined).tail(len(rows)).to_numpy()
    rows["probability"] = probability(forecast("classifier", raw=True), settings)
    rows["threshold"] = settings["threshold"]
    rows["horizon"] = horizon
    return rows


def metrics(rows):
    actual = rows.actual >= HIGH_PM
    onset = actual & (rows.last_pm < HIGH_PM)
    alerts = {
        "live_point": rows.estimate >= HIGH_PM,
        "live_upper": rows.upper >= HIGH_PM,
        "previous_experiment": rows.previous >= HIGH_PM,
        "classifier_50": rows.probability >= 0.5,
        "classifier_f1": rows.probability >= rows.threshold,
    }
    return pd.DataFrame([{
        "method": name,
        "n": len(rows),
        "severe": actual.sum(),
        "misses": (actual & ~alert).sum(),
        "false_alarms": (~actual & alert).sum(),
        "onsets": onset.sum(),
        "missed_onsets": (onset & ~alert).sum(),
        "precision": actual[alert].mean(),
        "recall": alert[actual].mean(),
    } for name, alert in alerts.items()])


def run(train_models):
    if train_models:
        for horizon in HORIZONS:
            train(horizon)
    rows = pd.concat([score(h) for h in HORIZONS], ignore_index=True)
    rows.to_csv(ROOT / "probabilities.csv", index=False)
    results = [metrics(group).assign(horizon=h) for h, group in rows.groupby("horizon")]
    results.append(metrics(rows).assign(horizon="all"))
    summary = pd.concat(results, ignore_index=True)
    summary.to_csv(ROOT / "comparison.csv", index=False)
    print(summary.round(3).to_string(index=False))
    actual = rows.actual >= HIGH_PM
    print("Brier score", ((rows.probability - actual.astype(float)) ** 2).mean())
    print("Mean probability", rows.probability.mean(), "observed rate", actual.mean())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--score-only", action="store_true")
    run(not parser.parse_args().score_only)
