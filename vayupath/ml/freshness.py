"""One-hour severe warning replay using the station measurements available at issue time."""

import numpy as np
import pandas as pd

from .adaptive import HOLDOUT, add_region, rolling, supported_rolling
from .calibrate_live import DELAY
from .delay_warnings import delay_alert, select_rule
from .evaluation import HIGH_PM
from .features import HOUR, hourly_panels, load_air, neighbour_mean, weather_features
from .regional_history import DECEMBER, FRESH, ROOT, episode_starts
from .severe import new_classifier
from .weather import load_weather


def signals(history, meta):
    nearby = neighbour_mean(history, meta)
    median = history.median(axis=1).where(history.count(axis=1) >= 10)
    result = pd.DataFrame({
        "pm": history.stack(),
        "growth": history.diff().stack(),
        "growth_3h": history.diff(3).stack(),
        "recent_peak": history.rolling(3, min_periods=2).max().stack(),
        "near": nearby.stack(),
        "near_growth": nearby.diff().stack(),
        "local_gap": (history - nearby).stack(),
    })
    observed = result.index.get_level_values("end")
    result["regional"] = observed.map(median)
    result["regional_growth"] = observed.map(median.diff())
    return result


def dataset():
    roots = [ROOT, DECEMBER, FRESH]
    frames = [load_air(root)[0] for root in roots]
    frame = pd.concat(frames).drop_duplicates(["end", "location_id"], keep="last")
    meta = frame.drop_duplicates("location_id").set_index("location_id")
    history, labels = hourly_panels(frame)
    context = signals(history, meta)
    forecast = pd.concat([load_weather(root) for root in roots])
    forecast = forecast[~forecast.index.duplicated(keep="last")]
    rows = labels.shift(-1).stack().rename("actual").reset_index().rename(columns={"end": "issue"})
    rows = rows.join(meta[["city", "latitude", "longitude"]], on="location_id")
    rows["target_end"] = rows.issue + HOUR
    weather = weather_features(rows, forecast, 1)
    x = rows[["latitude", "longitude"]].join(weather)
    x["hour"] = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    return rows, x, context


def predict_risk(rows, x, context, delay):
    keys = pd.MultiIndex.from_arrays([rows.issue - delay * HOUR, rows.location_id])
    inputs = x.join(context.reindex(keys).reset_index(drop=True))
    below = inputs.pm < HIGH_PM
    scores = []
    for start, stop in [(HOLDOUT, pd.Timestamp("2026-12-01", tz="UTC")),
                        (pd.Timestamp("2026-12-01", tz="UTC"), rows.issue.max() + HOUR)]:
        train = below & (rows.target_end + DELAY < start)
        test = rows.issue.between(start, stop, inclusive="left") & inputs.pm.notna()
        model = new_classifier().fit(inputs[train], rows.actual[train] >= HIGH_PM)
        risk = model.predict_proba(inputs[test])[:, 1]
        scores.append(rows.loc[test, ["issue", "location_id"]].assign(risk=risk, pm=inputs.pm[test]))
    return pd.concat(scores)


def refine(rows):
    direct = (rows.last_pm >= HIGH_PM) | (rows.estimate >= HIGH_PM)
    keep = (rows.risk >= 0.15) | (rows.region >= 175) | rows.region.isna() | rows.risk.isna()
    return direct | (rows.specific & keep) | (rows.risk >= 0.30)


def report(rows):
    severe = rows.actual >= HIGH_PM
    print(len(rows), "station-hours", severe.sum(), "severe")
    for name in ["baseline", "specific", "refined"]:
        alert = rows[name]
        print(name, "missed", (severe & ~alert).sum(), "false", (~severe & alert).sum(),
              "missed starts", (rows.onset & ~alert).sum(),
              "lost", (severe & rows.specific & ~alert).sum(),
              "recovered", (severe & ~rows.specific & alert).sum())


def run():
    rows, x, context = dataset()
    columns = ["issue", "location_id", "actual", "last_pm", "upper", "estimate", "delay",
               "baseline", "neighbours", "nearby", "region"]
    old = pd.read_csv(FRESH / "historical.csv.gz", usecols=columns[:-1], parse_dates=["issue"])
    add_region(old)
    forward = pd.read_csv(FRESH / "forward.csv", parse_dates=["issue"])
    results = []
    for delay, past in old.groupby("delay"):
        rule = select_rule(past)
        complete = pd.concat([past[columns], forward[forward.delay == delay][columns]], ignore_index=True)
        complete["rolling"] = rolling(complete)
        complete["updated"] = supported_rolling(complete)
        complete["specific"] = delay_alert(complete, rule)
        sample = complete[complete.issue >= HOLDOUT]
        scores = predict_risk(rows, x, context, delay)
        sample = sample.merge(scores, on=["issue", "location_id"], how="left", validate="one_to_one")
        if not np.allclose(sample.pm, sample.last_pm):
            raise ValueError("Station history mismatch")
        sample["refined"] = refine(sample)
        sample["onset"] = sample.index.isin(episode_starts(sample).index)
        results.append(sample)
        print("Finished", delay, flush=True)
    combined = pd.concat(results, ignore_index=True)
    combined.to_csv(FRESH / "risk.csv", index=False)
    for name, period in [("Historical", combined[combined.issue < forward.issue.min()]),
                         ("December replay", combined[combined.issue >= forward.issue.min()])]:
        matched = period.groupby(["issue", "location_id"]).delay.transform("size") == 3
        for delay, group in period.groupby("delay"):
            print(name, delay)
            report(group)
            print("Matched", delay)
            report(group[matched.loc[group.index]])


if __name__ == "__main__":
    run()
