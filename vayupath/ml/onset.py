"""Offline station-level prediction of crossings from below 250 µg/m³."""

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from .features import hourly_panels, load_air, weather_features
from .severe import DELAY, HIGH_PM, HORIZONS, TRAIN, examples, new_classifier
from .severe_calibration import Window, baseline, fit, rank_alerts, signals, station_risk, utc
from .weather import load_weather

OUTPUT = TRAIN.parent / "onset"
WINDOWS = [
    Window(OUTPUT / "summer", utc("2026-03-16"), utc("2026-04-01"),
           utc("2026-05-01"), utc("2026-07-01")),
    Window(OUTPUT / "october", utc("2026-08-15"), utc("2026-09-01"),
           utc("2026-10-01"), utc("2026-11-01")),
]


def upwind(rows, wind, released, meta):
    result = pd.Series(np.nan, index=rows.index)
    for station, batch in rows.groupby("location_id"):
        site = meta.loc[station]
        east = (site.longitude - meta.longitude) * 97.7
        north = (site.latitude - meta.latitude) * 111.2
        km = np.hypot(east, north)
        donors = km[(km > 0) & (km <= 20)].index
        if not len(donors):
            continue
        flow = wind.loc[batch.index]
        speed = np.hypot(flow.wind_east, flow.wind_north).to_numpy()[:, None]
        along = (np.outer(flow.wind_east, east[donors]) +
                 np.outer(flow.wind_north, north[donors]))
        distance = km[donors].to_numpy()
        cosine = along / (distance * np.maximum(speed, 0.01))
        weights = np.where((speed >= 0.5) & (cosine >= 0.5), cosine / distance, 0)
        pm = released.loc[batch.issue, donors].to_numpy()
        weights[~np.isfinite(pm)] = 0
        total = weights.sum(axis=1)
        result.loc[batch.index] = np.nansum(pm * weights, axis=1) / np.where(total > 0, total, np.nan)
    return result


def onset_features(rows, x, horizon):
    air, meta = load_air(TRAIN)
    history, _ = hourly_panels(air)
    now = weather_features(rows.assign(target_end=rows.issue), load_weather(TRAIN), 1)
    extra = pd.DataFrame(index=rows.index)
    for lag in [1, 3]:
        extra[f"growth_{lag}h"] = (rows.last_pm - x[f"station{lag}"]) / lag
    extra["growth_change"] = extra.growth_1h - extra.growth_3h
    for col in ["wind_east", "wind_north", "wind_speed_10m"]:
        extra[col + "_change"] = (x[col] - now[col]) / horizon
    extra["upwind_pm"] = upwind(rows, now, history.shift(1), meta)
    extra["upwind_gap"] = extra.upwind_pm - rows.last_pm
    return pd.concat([x, extra], axis=1)


def prepare(horizon):
    rows, _, x = examples(TRAIN, horizon, include_unlabelled=True)
    keep = rows.target_end < WINDOWS[-1].end
    rows, x = rows.loc[keep], x.loc[keep]
    extended = onset_features(rows, x, horizon)
    for window in WINDOWS:
        window.output.mkdir(parents=True, exist_ok=True)
        train = (rows.target_end + DELAY < window.calibrate) & rows.actual.notna()
        replay = (rows.issue >= window.calibrate) & (rows.target_end < window.end)
        out = rows.loc[replay].copy()
        for col in ["near0", "ncr0", "change", "regional_change", "hour_sin", "hour_cos"]:
            out[col] = x.loc[replay, col]
        for name, inputs in [("logit", x), ("onset", extended)]:
            use = train if name == "logit" else train & (rows.last_pm < HIGH_PM)
            model = new_classifier()
            model.fit(inputs.loc[use], rows.actual[use] >= HIGH_PM)
            model.booster_.save_model(str(window.output / f"{name}_{horizon}h.txt"))
            out[name] = model.predict(inputs.loc[replay], raw_score=True)
        out.to_csv(window.output / f"{horizon}h.csv", index=False)
        print(horizon, window.output.name, int(use.sum()), "training rows", flush=True)


def threshold(rows, window):
    tuning = rows[(rows.issue >= window.tune) & (rows.target_end + DELAY < window.test)]
    negatives = tuning[(tuning.actual < HIGH_PM) & (tuning.last_pm < HIGH_PM)]
    budget = int(negatives.old_alert.sum() * 1.05)
    if budget >= len(negatives):
        raise ValueError("No useful false alarm limit")
    return negatives.chance.nlargest(budget + 1).min()


def evaluate(window, horizon):
    rows = pd.read_csv(window.output / f"{horizon}h.csv", parse_dates=["issue", "target_end"])
    rows["before"], rows["old_alert"] = baseline(rows, window)
    ready = rows.target_end + DELAY
    calibration = (ready < window.tune) & (rows.last_pm < HIGH_PM) & rows.actual.notna()
    model = LogisticRegression().fit(rows.loc[calibration, ["onset"]], rows.actual[calibration] >= HIGH_PM)
    rows["chance"] = model.predict_proba(rows[["onset"]])[:, 1]
    cutoff = threshold(rows, window)
    test = rows[rows.issue >= window.test].copy()
    test["previous"] = test.old_alert
    if horizon == 6:
        x = signals(rows)
        risk = station_risk(rows[(ready < window.test) & rows.actual.notna()])
        for day, batch in test.groupby(test.issue.dt.floor("D")):
            past = (ready < day) & rows.actual.notna()
            prior = fit(rows, x, past)
            scores = prior.decision_function(x.loc[batch.index])
            test.loc[batch.index, "previous"] = rank_alerts(batch, scores, risk)

    test = test[test.last_pm < HIGH_PM].copy()
    test["independent"] = test.chance > cutoff
    slots = test.groupby("issue").previous.transform("sum")
    test["same_count"] = test.groupby("issue").chance.rank(ascending=False, method="first") <= slots
    test["cutoff"] = cutoff
    test["horizon"] = horizon
    return test.dropna(subset=["actual"])


def summary(rows):
    actual = rows.actual >= HIGH_PM
    results = []
    for name in ["previous", "independent", "same_count"]:
        alerts = rows[name]
        results.append(dict(model=name, n=len(rows), spikes=actual.sum(), missed=(actual & ~alerts).sum(),
                            false_alarms=(~actual & alerts).sum(), recall=alerts[actual].mean(),
                            recovered=(actual & alerts & ~rows.previous).sum(),
                            lost=(actual & ~alerts & rows.previous).sum()))
    return pd.DataFrame(results)


def score(window):
    rows = pd.concat([evaluate(window, h) for h in HORIZONS], ignore_index=True)
    rows.to_csv(window.output / "predictions.csv", index=False)
    report = [summary(batch).assign(horizon=h) for h, batch in rows.groupby("horizon")]
    report.append(summary(rows).assign(horizon="all"))
    results = pd.concat(report, ignore_index=True)
    results.to_csv(window.output / "metrics.csv", index=False)
    print(window.output.name, results.round(4).to_string(index=False), flush=True)
    return rows


if __name__ == "__main__":
    for horizon in HORIZONS:
        prepare(horizon)
    totals = summary(pd.concat([score(window) for window in WINDOWS], ignore_index=True))
    totals.to_csv(OUTPUT / "summary.csv", index=False)
    print(totals)
