"""One-hour station warning experiment. Keep live warnings unchanged."""

import pandas as pd

from .calibrate_live import DELAY, ROOT
from .evaluation import HIGH_PM
from .features import HOUR, hourly_panels, load_air, weather_features, wind_components
from .live_model import features
from .reporting import OUTPUT
from .severe import new_classifier
from .weather import load_weather
from ..sources import VARIABLES

SPLIT = pd.Timestamp("2026-12-25", tz="Asia/Kolkata")


def train(cutoff):
    frame, meta = load_air(ROOT)
    history, labels = hourly_panels(frame)
    weather = load_weather(ROOT)
    samples = []
    for age in (1, 2, 3):
        pairs = pd.concat([labels.shift(-1).stack().rename("actual"),
                           history.shift(age).stack().rename("last_pm")], axis=1).dropna()
        rows = pairs.reset_index().rename(columns={"end": "issue"}).join(meta, on="location_id")
        rows["target_end"] = rows.issue + HOUR
        rows = rows[rows.target_end + DELAY < cutoff].copy()
        x = features(rows, rows.target_end, weather_features(rows, weather, 1))
        samples.append(x.assign(age=age, severe=rows.actual >= HIGH_PM))
    training = pd.concat(samples, ignore_index=True)
    severe = training.pop("severe")
    return new_classifier().fit(training, severe)


def warnings(rows, threshold):
    direct = (rows.last_pm >= HIGH_PM) | (rows.estimate >= HIGH_PM)
    possible = (rows.upper >= HIGH_PM) & (rows.risk >= threshold)
    return direct | possible


def choose_threshold(rows):
    severe = rows.pm25_ug_m3 >= HIGH_PM
    baseline = warnings(rows, 0)
    for threshold in (0.10, 0.05, 0.02, 0.01):
        removed = baseline & ~warnings(rows, threshold)
        if removed.any() and not (removed & severe).any():
            return threshold
    return 0


def guarded_warnings(rows, tuning, threshold):
    weak = warnings(tuning, 0) & (tuning.estimate < HIGH_PM) & (tuning.last_pm < HIGH_PM)
    winds = tuning.loc[weak, "wind_speed_10m"]
    supported = rows.wind_speed_10m.between(winds.min(), winds.max())
    return warnings(rows, threshold).where(supported, warnings(rows, 0))


def run():
    rows = pd.read_csv(OUTPUT / "all.csv", parse_dates=["issue", "observed", "end"])
    model = train(rows.issue.min())
    weather = wind_components(rows[list(VARIABLES)].astype(float))
    x = features(rows, rows.end, weather)
    x["age"] = (rows.issue - rows.observed) / HOUR
    rows["risk"] = model.predict_proba(x)[:, 1]
    tuning = rows[rows.end + DELAY < SPLIT]
    threshold = choose_threshold(tuning)
    print("Threshold", threshold)
    for name, sample in [("tuning", tuning), ("test", rows[rows.issue >= SPLIT]), ("combined", rows)]:
        severe = sample.pm25_ug_m3 >= HIGH_PM
        for limit, alert in [("baseline", warnings(sample, 0)),
                             ("filtered", warnings(sample, threshold)),
                             ("guarded", guarded_warnings(sample, tuning, threshold))]:
            print(name, len(sample), limit, "misses", (severe & ~alert).sum(),
                  "false alarms", (~severe & alert).sum())
    rows.assign(before=warnings(rows, 0), filtered=warnings(rows, threshold), after=guarded_warnings(rows, tuning, threshold)).to_csv(
        OUTPUT / "warnings.csv", index=False)


if __name__ == "__main__":
    run()
