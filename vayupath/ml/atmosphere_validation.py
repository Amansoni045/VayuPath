"""Compare 4x station alerts on the same October-November 2026 cases."""

import numpy as np
import pandas as pd

from .alert_filter import filter_alerts, load_scores
from .atmosphere import CACHE, load_archive, mixing, transport
from .episodes import metrics, replay
from .features import HOUR, hourly_panels, load_air, weather_features
from .freshness import signals
from .unseen_validation import archive, risk_inputs
from .weather import ROOT, load_weather
from .winter_calibration import calibration_window, evaluate
from .winter_validation import START, STOP
from .winter_weights import JANUARY, OUTPUT, train


def replay_inputs(forward=True, validation_start=START):
    frame, meta, weather = archive(extended=True)
    if forward:
        extra, sites = load_air(ROOT)
        frame = pd.concat([frame, extra[extra.end < STOP]], ignore_index=True)
        meta = meta.combine_first(sites)
        weather = pd.concat([weather, load_weather(ROOT)])
        weather = weather[~weather.index.duplicated(keep="last")]
    history, labels = hourly_panels(frame)
    rows = labels.shift(-1).stack().rename("actual").reset_index().rename(columns={"end": "issue"})
    rows = rows[(rows.issue < JANUARY) | (rows.issue >= validation_start)].reset_index(drop=True)
    rows = rows.join(meta[["city", "latitude", "longitude"]], on="location_id")
    rows["target_end"] = rows.issue + HOUR
    wind = weather_features(rows, weather, 1)
    base = rows[["latitude", "longitude"]].join(wind)
    base["hour"] = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    return rows, base, history, meta, weather


def prepare(forward=True):
    rows, base, history, meta, weather = replay_inputs(forward)
    previous = weather_features(rows.assign(target_end=rows.issue), weather, 1)
    inputs = risk_inputs(rows, base, signals(history, meta), 1)
    movement = transport(rows, base, previous, history, meta)
    layers = mixing(rows, load_archive())
    if layers.isna().any().any():
        raise ValueError("Missing GFS coverage")
    print("Feature availability", movement.join(layers).notna().mean().round(3))
    return rows, inputs, movement, layers


def predict(name, rows, inputs, test, indices, cutoff=JANUARY):
    start = cutoff - 28 * 24 * HOUR
    early = train(rows, inputs, start, 4)
    mask = calibration_window(rows, inputs, start, cutoff)
    prior = inputs[mask].copy()
    prior["actual"] = rows.actual[mask]
    prior["issue"] = rows.issue[mask]
    prior["logit"] = early.predict(inputs[mask], raw_score=True)
    model = train(rows, inputs, cutoff, 4)
    model.booster_.save_model(str(CACHE / f"{name}.txt"))
    logits = model.predict(inputs.iloc[indices], raw_score=True)
    if name == "base":
        np.testing.assert_allclose(logits, test.logit, atol=1e-8)
    output = "atmosphere_" + name
    evaluate(prior, test.assign(logit=logits), cutoff, output_name=output)
    return load_scores([output])


def run():
    test = load_scores(["2026-10_forward", "2026-11_forward"])
    rows, base, movement, layers = prepare()
    keys = ["issue", "location_id"]
    indices = pd.MultiIndex.from_frame(rows[keys]).get_indexer(pd.MultiIndex.from_frame(test[keys]))
    if (indices < 0).any():
        raise ValueError("Missing forecast keys")
    np.testing.assert_allclose(rows.actual.iloc[indices], test.actual)
    np.testing.assert_allclose(base.pm.iloc[indices], test.last_pm)
    baseline = filter_alerts(test, 0.025, 0.05)
    results = []
    for name, inputs in [("base", base), ("wind", base.join(movement)),
                         ("all", base.join(movement).join(layers))]:
        scores = predict(name, rows, inputs, test, indices)
        alerts = filter_alerts(scores, 0.025, 0.05)
        if name == "base":
            np.testing.assert_array_equal(alerts, baseline)
        data = replay(test, alerts)
        for period, group in [("total", data), *data.groupby(data.issue.dt.month)]:
            results.append(dict(model=name, period=period, **metrics(group)))
        severe = test.actual >= 250
        print(name, results[-3], "lost", (severe & baseline & ~alerts).sum(),
              "recovered", (severe & ~baseline & alerts).sum(), flush=True)
    pd.DataFrame(results).to_csv(CACHE / "comparison.csv", index=False)


if __name__ == "__main__":
    run()
