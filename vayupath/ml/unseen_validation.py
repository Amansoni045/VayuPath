"""Replay fixed warning rules on the unused November 2025 station archive."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .adaptive import rolling, supported_rolling
from .calibrate_live import DELAY
from .delay_warnings import delay_alert
from .evaluation import HIGH_PM
from .features import HOUR, hourly_panels, load_air, weather_features
from .freshness import dataset, refine, signals
from .regional_history import episode_starts, evaluate, prepare_inputs
from .severe import new_classifier
from .weather import load_weather

EXTENDED = Path("data/extended25")
PRIOR = Path("data/prior_oct25")
UNSEEN = Path("data/unseen_nov25")
START = pd.Timestamp("2025-11-03", tz="UTC")
STOP = pd.Timestamp("2025-12-01", tz="UTC")
RULES = {1: (20, 10), 2: (20, 20), 3: (0, 0)}


def risk_inputs(rows, weather, context, delay):
    observed = rows.issue - delay * HOUR
    keys = pd.MultiIndex.from_arrays([observed, rows.location_id])
    inputs = context.reindex(keys)
    inputs.index = rows.index
    return weather.join(inputs)


def fit_risk(rows, inputs, cutoff):
    ready = rows.target_end + DELAY < cutoff
    train = ready & (inputs.pm < HIGH_PM)
    return new_classifier().fit(inputs[train], rows.actual[train] >= HIGH_PM)


def saved_recipe():
    # Reproduce the December classifier fit without including the holdout archive.
    rows, weather, context = dataset()
    if rows.issue.min() < STOP:
        raise ValueError("Risk training overlaps validation")
    cutoff = pd.Timestamp("2026-12-01", tz="UTC")
    return {delay: fit_risk(rows, risk_inputs(rows, weather, context, delay), cutoff)
            for delay in RULES}


def archive(extended=False):
    prior, old_meta = load_air(PRIOR)
    sources = [PRIOR, UNSEEN]
    if extended:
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


def replay(models=None, extended=False):
    if extended and models is not None:
        raise ValueError("Extended validation trains only on earlier dates")
    frame, meta, forecast = archive(extended)
    model_dir = EXTENDED / "models" if extended else None
    if extended:
        model_dir.mkdir(parents=True, exist_ok=True)
    history, _ = hourly_panels(frame)
    rows, x = prepare_inputs(frame, meta, forecast)
    context = signals(history, meta)
    weather = rows[["latitude", "longitude"]].join(weather_features(rows, forecast, 1))
    weather["hour"] = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    scores = evaluate(rows, x, START, STOP, frozen=models is not None, model_dir=model_dir)
    if scores.empty or scores.issue.min() < START or scores.target_end.max() >= STOP:
        raise ValueError("Invalid test interval")
    results = []
    for delay, group in scores.groupby("delay"):
        sample = group.copy()
        inputs = risk_inputs(rows, weather, context, delay)
        model = models[delay] if models else fit_risk(rows, inputs, START)
        if extended:
            model.booster_.save_model(str(model_dir / f"risk_{delay}h.txt"))
            trained = rows[(rows.target_end + DELAY < START) & (inputs.pm < HIGH_PM)]
            print(delay, "hour delay:", len(trained), "training rows,",
                  (trained.actual >= HIGH_PM).sum(), "severe targets, last", trained.target_end.max())
        test = inputs.loc[sample.index]
        if not np.allclose(test.pm, sample.last_pm):
            raise ValueError("Different station inputs for the two methods")
        sample["region"] = test.regional
        sample["risk"] = model.predict_proba(test)[:, 1]
        sample["rolling"] = rolling(sample)
        sample["updated"] = supported_rolling(sample)
        sample["specific"] = delay_alert(sample, RULES[delay])
        sample["refined"] = refine(sample)
        sample["onset"] = sample.index.isin(episode_starts(sample).index)
        results.append(sample)
    return pd.concat(results, ignore_index=True)


def matched(rows):
    keys = ["issue", "location_id"]
    if not rows.delay.isin(RULES).all():
        raise ValueError("Unexpected reporting delay")
    if rows.duplicated(keys + ["delay"]).any():
        raise ValueError("Duplicate delay within station-hour")
    if rows.groupby(keys).actual.nunique().max() != 1:
        raise ValueError("Conflicting validation labels")
    return rows[rows.groupby(keys).delay.transform("size") == len(RULES)]


def compare(rows):
    results = []
    for delay, sample in rows.groupby("delay"):
        severe = sample.actual >= HIGH_PM
        old = sample.specific
        new = sample.refined
        results.append(dict(delay=delay, hours=len(sample), severe=severe.sum(),
                            old_miss=(~old & severe).sum(), new_miss=(~new & severe).sum(),
                            old_false=(old & ~severe).sum(), new_false=(new & ~severe).sum(),
                            missed_before=(~old & sample.onset).sum(), missed_after=(~new & sample.onset).sum(),
                            lost=(old & ~new & severe).sum(), gained=(~old & new & severe).sum()))
    return pd.DataFrame(results)


def run():
    models = saved_recipe()
    for name, fitted in [("retrospective", models), ("chronological", None)]:
        rows = replay(fitted)
        rows.to_csv(UNSEEN / f"{name}.csv", index=False)
        common = matched(rows)
        print(name, common.issue.min(), common.issue.max(), common.city.nunique(), "cities",
              common.location_id.nunique(), "stations", flush=True)
        for label, data in [("all", rows), ("matched", common)]:
            result = compare(data)
            result.to_csv(UNSEEN / f"{name}_{label}.csv", index=False)
            print(label, result.to_string(index=False), flush=True)


def compare_training(short, long):
    keys = ["delay", "issue", "location_id"]
    previous = matched(short).set_index(keys).sort_index()
    current = matched(long).set_index(keys).sort_index()
    if previous.empty or not previous.actual.equals(current.actual):
        raise ValueError("The two training windows must use identical test cases and labels")
    paired = current.reset_index()
    paired["specific"] = previous.refined.to_numpy()
    return compare(paired).rename(columns={"old_miss": "short_miss", "new_miss": "long_miss",
                                          "old_false": "short_false", "new_false": "long_false"})


def run_extended():
    short = replay()
    long = replay(extended=True)
    results = compare_training(short, long)
    print("Improved model with 28 vs 252 days of history")
    print(results.to_string(index=False))
    results.to_csv(EXTENDED / "training_comparison.csv", index=False)
    long.to_csv(EXTENDED / "predictions.csv.gz", index=False)
    for name, sample in [("all", long), ("matched", matched(long))]:
        summary = compare(sample)
        print(name, "delay-specific vs improved")
        print(summary.to_string(index=False))
        summary.to_csv(EXTENDED / f"chronological_{name}.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="Compare 28 and 252 days of training history")
    if parser.parse_args().extended:
        run_extended()
    else:
        run()
