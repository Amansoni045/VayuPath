"""Historical replay using newly trained classifiers, without changing live forecasts."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from .severe import DELAY, HIGH_PM, HORIZONS, TRAIN, choose_threshold, examples, new_classifier


@dataclass(frozen=True)
class Window:
    output: Path
    calibrate: pd.Timestamp
    tune: pd.Timestamp
    test: pd.Timestamp
    end: pd.Timestamp


def utc(day):
    return pd.Timestamp(day, tz="UTC")


NOVEMBER = Window(TRAIN.parent / "severe_replay", utc("2026-10-23"), utc("2026-11-08"),
                  utc("2026-11-18"), utc("2026-12-01"))
JANUARY = Window(TRAIN.parent / "winter_replay", utc("2026-01-01"), utc("2026-01-08"),
                 utc("2026-01-15"), utc("2026-02-01"))
FEBRUARY = Window(TRAIN.parent / "february_replay", utc("2026-01-08"), utc("2026-01-22"),
                  utc("2026-02-01"), utc("2026-03-01"))
MARCH = Window(TRAIN.parent / "march_replay", utc("2026-02-01"), utc("2026-02-16"),
               utc("2026-03-01"), utc("2026-04-01"))


def prepare(horizon, window):
    rows, _, x = examples(TRAIN, horizon, include_unlabelled=True)
    train = (rows.target_end + DELAY < window.calibrate) & rows.actual.notna()
    replay = (rows.issue >= window.calibrate) & (rows.target_end < window.end)

    window.output.mkdir(parents=True, exist_ok=True)
    path = window.output / f"{horizon}h.txt"
    classifier = new_classifier()
    classifier.fit(x.loc[train], rows.actual[train] >= HIGH_PM)
    classifier.booster_.save_model(str(path))
    model = classifier.booster_
    result = rows.loc[replay].copy()
    result["logit"] = model.predict(x.loc[replay], raw_score=True, num_threads=2, validate_features=True)
    for name in ["near0", "ncr0", "change", "regional_change", "hour_sin", "hour_cos"]:
        result[name] = x.loc[replay, name]
    result.to_csv(window.output / f"{horizon}h.csv", index=False)
    print(horizon, "hours", train.sum(), "training rows", flush=True)


def signals(rows):
    x = rows[["logit", "hour_sin", "hour_cos"]].copy()
    for col in ["last_pm", "near0", "ncr0", "change", "regional_change"]:
        x[col] = rows[col].fillna(0).clip(-500, 500) / 100
    return x


def fit(rows, x, mask):
    return LogisticRegression(max_iter=500).fit(x.loc[mask], rows.actual[mask] >= HIGH_PM)


def baseline(rows, window):
    ready = rows.target_end + DELAY
    calibration = (ready < window.tune) & rows.actual.notna()
    tuning = (rows.issue >= window.tune) & (ready < window.test) & rows.actual.notna()
    x = rows[["logit"]]
    model = fit(rows, x, calibration)
    prob = model.predict_proba(x)[:, 1]
    cutoff = choose_threshold(rows.actual[tuning] >= HIGH_PM, prob[tuning])
    return prob, prob >= cutoff


def station_risk(past):
    counts = (past.actual >= HIGH_PM).groupby(past.location_id).agg(["sum", "size"])
    return (counts["sum"] + 5) / (counts["size"] + 100)


def rank_alerts(batch, logits, risk):
    # Keep the original number of alerts separately for new and ongoing spikes.
    groups = [batch.issue, batch.last_pm < HIGH_PM]
    slots = batch.old_alert.groupby(groups).transform("sum")
    priority = logits + np.log(batch.location_id.map(risk).fillna(0.05))
    return priority.groupby(groups).rank(method="first", ascending=False) <= slots


def replay(rows, window):
    rows = rows[(rows.issue >= window.calibrate) & (rows.target_end < window.end)].reset_index(drop=True)
    rows["before"], rows["old_alert"] = baseline(rows, window)
    x = signals(rows)
    ready = rows.target_end + DELAY
    risk = station_risk(rows[(ready < window.test) & rows.actual.notna()])
    results = []
    for day, batch in rows[rows.issue >= window.test].groupby(rows.issue.dt.floor("D")):
        past = (ready < day) & rows.actual.notna()
        model = fit(rows, x, past)
        current = x.loc[batch.index]
        alerts = rank_alerts(batch, model.decision_function(current), risk)
        results.append(batch.assign(after=model.predict_proba(current)[:, 1], new_alert=alerts))
    # Label availability is unknown when ranking stations.
    return pd.concat(results).dropna(subset=["actual"])


def metrics(rows):
    actual = rows.actual >= HIGH_PM
    onset = actual & (rows.last_pm < HIGH_PM)
    result = []
    for name, alert in [("before", rows.old_alert), ("after", rows.new_alert)]:
        prob = rows[name]
        bins = (prob * 10).astype(int).clip(upper=9)
        gap = (prob - actual.astype(float)).groupby(bins).transform("mean").abs()
        result.append(dict(model=name, n=len(rows), severe=actual.sum(), onsets=onset.sum(),
                           misses=(actual & ~alert).sum(), missed_onsets=(onset & ~alert).sum(),
                           false_alarms=(~actual & alert).sum(), brier=((prob - actual.astype(float))**2).mean(),
                           ece=gap.mean(), probability=prob.mean(), rate=actual.mean()))
    return pd.DataFrame(result)


def score(window):
    results = []
    for h in HORIZONS:
        rows = pd.read_csv(window.output / f"{h}h.csv", parse_dates=["issue", "target_end"])
        results.append(replay(rows, window).assign(horizon=h))
    scores = pd.concat(results, ignore_index=True)
    scores["ranked_alert"] = scores.new_alert
    scores["new_alert"] = scores.ranked_alert.where(scores.horizon == 6, scores.old_alert)
    scores.to_csv(window.output / "probabilities.csv", index=False)
    summary = [metrics(group).assign(horizon=h) for h, group in scores.groupby("horizon")]
    summary.append(metrics(scores).assign(horizon="all"))
    report = pd.concat(summary, ignore_index=True)
    report.to_csv(window.output / "comparison.csv", index=False)
    print(report.round(4).to_string(index=False))


if __name__ == "__main__":
    for window in [NOVEMBER, JANUARY, FEBRUARY, MARCH]:
        for h in HORIZONS:
            prepare(h, window)
        score(window)
