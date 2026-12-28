"""Compare severe-class weights for one-hour reporting and prediction delays."""

from pathlib import Path

import numpy as np
import pandas as pd

from .calibrate_live import DELAY
from .delay_warnings import delay_alert
from .evaluation import HIGH_PM
from .features import hourly_panels, load_air, weather_features
from .freshness import refine, signals
from .regional_history import ROOT, episode_starts, evaluate, prepare_inputs
from .severe import new_classifier
from .unseen_validation import EXTENDED, RULES, START, archive, matched, risk_inputs
from .weather import load_weather

OUTPUT = Path("data/winter_weights")
JANUARY = pd.Timestamp("2026-01-01", tz="UTC")
FEBRUARY = pd.Timestamp("2026-02-01", tz="UTC")


def train(rows, inputs, cutoff, weight):
    eligible = (rows.target_end + DELAY < cutoff) & (inputs.pm < HIGH_PM)
    severe = rows.actual[eligible] >= HIGH_PM
    if not severe.any() or severe.all():
        raise ValueError("Need severe and non-severe examples")
    model = new_classifier()
    if weight != 1:
        model.set_params(scale_pos_weight=weight)
    return model.fit(inputs[eligible], severe)


def score(test, warning, original):
    severe = test.actual >= HIGH_PM
    return dict(hours=len(test), severe=severe.sum(), missed=(severe & ~warning).sum(),
                false_alarms=(~severe & warning).sum(), onset_missed=(test.onset & ~warning).sum(),
                recovered=(severe & warning & ~original).sum(), lost=(severe & ~warning & original).sum())


def prepare(frame, meta, weather, cutoff, stop=FEBRUARY):
    history, _ = hourly_panels(frame)
    rows, x = prepare_inputs(frame, meta, weather)
    base = rows[["latitude", "longitude"]].join(weather_features(rows, weather, 1))
    base["hour"] = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    inputs = risk_inputs(rows, base, signals(history, meta), 1)
    train_rows = rows[(rows.target_end + DELAY < cutoff) & (inputs.pm < HIGH_PM)]
    print(cutoff, "training", len(train_rows), "severe", (train_rows.actual >= HIGH_PM).sum(), flush=True)
    if cutoff == START:
        scores = pd.read_csv(EXTENDED / "predictions.csv.gz", parse_dates=["issue"])
    else:
        scores = evaluate(rows, x, cutoff, stop)
        scores["region"] = inputs.regional.reindex(scores.index).to_numpy()
        scores["specific"] = delay_alert(scores, RULES[1])
    common = matched(scores)
    test = scores[scores.delay == 1].copy()
    test["onset"] = test.index.isin(episode_starts(test).index)
    keys = ["issue", "location_id"]
    use = pd.MultiIndex.from_frame(test[keys]).isin(pd.MultiIndex.from_frame(common[keys]))
    indices = pd.MultiIndex.from_frame(rows[keys]).get_indexer(pd.MultiIndex.from_frame(test[keys]))
    if (indices < 0).any():
        raise ValueError("Missing forecast inputs")
    features = inputs.iloc[indices]
    np.testing.assert_allclose(features.pm, test.last_pm)
    np.testing.assert_allclose(rows.actual.iloc[indices], test.actual)
    return rows, inputs, test, features, use


def experiment(frame, meta, weather, cutoff):
    rows, inputs, test, features, use = prepare(frame, meta, weather, cutoff)
    results = []
    for weight in (1, 2, 4, 8):
        model = train(rows, inputs, cutoff, weight)
        risk = model.predict_proba(features)[:, 1]
        warning = refine(test.assign(risk=risk))
        if weight == 1:
            original = warning
            if cutoff == START:
                np.testing.assert_allclose(test.risk, risk, atol=1e-10)
        model.booster_.save_model(str(OUTPUT / f"{cutoff.date()}_weight{weight}.txt"))
        for name, mask in [("matched", use), ("all", np.ones(len(test), dtype=bool))]:
            metrics = score(test[mask], warning[mask], original[mask])
            results.append(dict(month=cutoff.date(), sample=name, weight=weight, **metrics))
            if name == "matched":
                print(weight, metrics, flush=True)
    return results


def periods():
    frame, meta, weather = archive(extended=True)
    yield frame, meta, weather, START
    extra, sites = load_air(ROOT)
    frame = pd.concat([frame, extra[extra.end < FEBRUARY]], ignore_index=True)
    weather = pd.concat([weather, load_weather(ROOT)])
    weather = weather[~weather.index.duplicated(keep="last")]
    yield frame, meta.combine_first(sites), weather, JANUARY


def run():
    OUTPUT.mkdir(exist_ok=True, parents=True)
    results = []
    for period in periods():
        results.extend(experiment(*period))
    pd.DataFrame(results).to_csv(OUTPUT / "results.csv", index=False)


if __name__ == "__main__":
    run()
