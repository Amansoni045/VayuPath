"""Offline OpenAQ spike experiment. Does not overwrite deployed models or radii."""

import pandas as pd

from .calibrate_live import BOUNDS, DELAY, ROOT as VALIDATION, backtest
from .evaluation import HIGH_PM
from .features import HORIZONS, HOUR, hourly_panels, load_air, neighbour_mean, weather_features
from .live_model import features, predict
from .models import quantile
from .weather import ROOT as TRAIN, load_weather

TEST_START = pd.Timestamp("2026-12-17", tz="UTC")


def context(history, meta, rows, horizon):
    released = history.shift(1)
    nearby = neighbour_mean(released, meta)
    keys = pd.MultiIndex.from_frame(rows[["issue", "location_id"]])
    x = pd.DataFrame(index=rows.index)
    for name, readings in [("station", released), ("near", nearby)]:
        for lag in (0, 1, 3, 24):
            x[f"{name}{lag}"] = readings.shift(lag).stack().reindex(keys).values

    regional = released.median(axis=1)
    for lag in (0, 1, 3, 6, 12, 24):
        x[f"ncr{lag}"] = rows.issue.map(regional.shift(lag))
    previous_hour = 23 - horizon if horizon < 24 else 23
    x["yesterday"] = rows.issue.map(regional.shift(previous_hour))
    x["change"] = x.station0 - x.station3
    x["delta"] = x.station0 - x.near0
    x["regional_change"] = x.ncr0 - x.ncr3
    return x


def examples(root, horizon, include_unlabelled=False):
    data, meta = load_air(root)
    history, labels = hourly_panels(data)
    actual = labels.shift(-horizon).stack().rename("actual")
    latest = history.shift(1).stack().rename("last_pm")
    required = ["last_pm"] if include_unlabelled else ["last_pm", "actual"]
    rows = pd.concat([actual, latest], axis=1).dropna(subset=required).reset_index()
    rows = rows.rename(columns={"end": "issue"}).join(meta, on="location_id")
    rows["target_end"] = rows.issue + horizon * HOUR
    weather = weather_features(rows, load_weather(root), horizon)
    base = features(rows, rows.target_end, weather)
    extended = pd.concat([base, context(history, meta, rows, horizon)], axis=1)
    return rows, base, extended


def train_and_predict(horizon):
    train, _, x = examples(TRAIN, horizon)
    rows, base, test = examples(VALIDATION, horizon)
    if train.target_end.max() >= rows.issue.min():
        raise ValueError("Training and validation overlap")
    rows[BOUNDS] = predict(base, horizon)
    rows["regional_pm"] = test[["near0", "ncr0"]].mean(axis=1)
    for level in (50, 75):
        model = quantile(level / 100).fit(x, train.actual)
        rows[f"q{level}"] = model.predict(test)
    return rows


def blend_weight(past):
    normal = past[past.actual < HIGH_PM]
    if len(normal) < 100:
        return None
    baseline = (normal.estimate - normal.actual).abs().mean()
    for weight in (0.75, 0.625, 0.5, 0.375, 0.25, 0.125, 0):
        prediction = normal.q50 + weight * (normal.q75 - normal.q50)
        if (prediction - normal.actual).abs().mean() <= 0.9 * baseline:
            return weight
    return None


def risk_estimate(rows):
    result = rows.estimate.copy()
    for day, batch in rows.groupby(rows.issue.dt.floor("D")):
        past = rows[rows.target_end + DELAY < day]
        weight = blend_weight(past)
        if weight is not None:
            result.loc[batch.index] = batch.q50 + weight * (batch.q75 - batch.q50)
    new_alert = (result >= HIGH_PM) & (rows.estimate < HIGH_PM)
    return result.mask(new_alert & (~rows.regional_pm.ge(180)), rows.estimate)


def evaluate(rows, horizon):
    results = []
    baseline = backtest(rows, "openaq")
    baseline = baseline.loc[baseline.issue >= TEST_START].copy()
    candidate = baseline.copy()
    candidate["estimate"] = risk_estimate(rows).loc[candidate.index]
    # Keep baseline intervals and extend only when the new estimate falls outside.
    candidate["cal_lower"] = candidate[["cal_lower", "estimate"]].min(axis=1)
    candidate["cal_upper"] = candidate[["cal_upper", "estimate"]].max(axis=1)
    candidate["cal_width"] = candidate.cal_upper - candidate.cal_lower
    candidate["cal_coverage"] = candidate.actual.between(candidate.cal_lower, candidate.cal_upper)
    for name, scored in [("baseline", baseline), ("candidate", candidate)]:
        scored["error"] = scored.estimate - scored.actual
        scored["mae"] = scored.error.abs()
        scored["severe"] = scored.actual >= HIGH_PM
        scored["false_alarm"] = (scored.estimate >= HIGH_PM) & ~scored.severe
        scored["miss"] = (scored.estimate < HIGH_PM) & scored.severe
        results.append(scored.assign(model=name, horizon=horizon))
    return pd.concat(results)


def summary(scores):
    return scores.groupby(["horizon", "model", "severe"]).agg(
        count=("actual", "size"), mae=("mae", "mean"), bias=("error", "mean"),
        coverage=("cal_coverage", "mean"), width=("cal_width", "mean"),
        false_alarms=("false_alarm", "sum"), misses=("miss", "sum")
    )


def run():
    scores = pd.concat([evaluate(train_and_predict(h), h) for h in HORIZONS])
    scores = scores.reset_index(drop=True)
    rising = scores[scores.severe & (scores.last_pm < HIGH_PM)]
    print(rising.groupby("model").agg(onset_mae=("mae", "mean"), misses=("miss", "sum")))
    days = scores.target_end.dt.tz_convert("Asia/Kolkata").dt.date
    normal = ~scores.groupby(["location_id", days]).severe.transform("any")
    print(scores[normal].groupby("model").agg(day_mae=("mae", "mean"), false_alarms=("false_alarm", "sum")))
    result = pd.concat([summary(scores), summary(scores.assign(horizon="all"))])
    print(result.round(3).to_string())
    result.to_csv(VALIDATION / "spike_backtest.csv")


if __name__ == "__main__":
    run()
