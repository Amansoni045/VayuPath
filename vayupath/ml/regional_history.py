"""Historical one-hour warning comparison with simulated reporting delays."""

import numpy as np
import pandas as pd

from .calibrate_live import DELAY, ROOT as DECEMBER
from .evaluation import HIGH_PM
from .features import HOUR, hourly_panels, load_air, weather_features
from .live_calibration import apply_radius, fit_radius
from .live_model import LEVELS, features, predict
from .models import quantile
from .regional import FRESH, warnings
from .spatial import K, MAX_DISTANCE_KM, xy
from .weather import ROOT, load_weather


def nearby_changes(history, meta):
    previous = history.shift()
    hours = pd.DataFrame(1., index=history.index, columns=history.columns)
    for age in (2, 3):
        hours = hours.mask(previous.isna(), age)
        previous = previous.fillna(history.shift(age))
    rates = (history - previous) / hours
    coords = xy(meta.loc[history.columns])
    distances = np.linalg.norm(coords[:, None] - coords, axis=2)
    np.fill_diagonal(distances, np.inf)
    result = pd.DataFrame(np.nan, index=history.index, columns=history.columns)
    for station, distance in zip(history.columns, distances):
        order = np.argsort(distance, kind="stable")
        local = rates.iloc[:, order[distance[order] <= MAX_DISTANCE_KM]]
        keep = local.notna().cumsum(axis=1) <= K
        nearest = local.where(keep)
        result[station] = nearest.median(axis=1).where(nearest.count(axis=1) >= 3)
    return result


def prepare(root):
    frame, meta = load_air(root)
    return prepare_inputs(frame, meta, load_weather(root))


def prepare_inputs(frame, meta, forecasts):
    history, labels = hourly_panels(frame)
    nearby = nearby_changes(history, meta)
    rows = labels.shift(-1).stack().rename("actual").reset_index()
    rows = rows.rename(columns={"end": "issue"}).join(meta, on="location_id")
    rows["target_end"] = rows.issue + HOUR
    rows["outage"] = rows.issue.isin(history.index[::5])
    keys = pd.MultiIndex.from_frame(rows[["issue", "location_id"]])
    for delay in (1, 2, 3):
        rows[f"pm{delay}"] = history.shift(delay).stack().reindex(keys).to_numpy()
        rows[f"near{delay}"] = nearby.shift(delay).stack().reindex(keys).to_numpy()
    weather = weather_features(rows, forecasts, 1)
    x = features(rows.assign(last_pm=rows.pm1), rows.target_end, weather)
    x.loc[rows.outage, "last_pm"] = np.nan
    return rows, x


def evaluate(rows, x, start, stop, frozen=False, model_dir=None):
    calibration = start - 7 * 24 * HOUR
    train = rows.target_end + DELAY < calibration
    models = []
    if not frozen:
        for level in LEVELS:
            fitted = quantile(level / 100).fit(x.loc[train], rows.actual[train])
            if model_dir is not None:
                fitted.booster_.save_model(str(model_dir / f"quantile_{level}.txt"))
            models.append(fitted)
    selected = rows.issue.between(calibration, stop, inclusive="left")
    results = []
    for delay in (1, 2, 3):
        sample = rows[selected & rows[f"pm{delay}"].notna()].copy()
        sample["last_pm"] = sample[f"pm{delay}"]
        sample["nearby"] = sample[f"near{delay}"]
        inputs = x.loc[sample.index].assign(last_pm=sample.last_pm)
        if frozen:
            bounds = predict(inputs, 1)
        else:
            predictions = np.column_stack([model.predict(inputs) for model in models])
            bounds = np.sort(predictions, axis=1).clip(min=0)
        past = sample.target_end + DELAY < start
        radius = fit_radius(bounds[past], sample.actual[past])
        if model_dir is not None:
            (model_dir / f"radius_{delay}h.txt").write_text(str(radius))
        sample["upper"] = apply_radius(bounds, radius)[:, 2]
        sample["estimate"] = bounds[:, 1]
        test = sample[sample.issue >= start].copy()
        test["baseline"] = warnings(test, False, False)
        test["neighbours"] = warnings(test, False, True)
        results.append(test.assign(delay=delay, frozen=frozen))
    return pd.concat(results)


def metrics(rows):
    severe = rows.actual >= HIGH_PM
    base, near = rows.baseline, rows.neighbours
    return pd.Series(dict(n=len(rows), severe=severe.sum(), crossings=(severe & (rows.last_pm < HIGH_PM)).sum(),
                          missed=(severe & ~base).sum(), new_missed=(severe & ~near).sum(),
                          false=(~severe & base).sum(), new_false=(~severe & near).sum(),
                          recovered=(severe & ~base & near).sum(), lost=(severe & base & ~near).sum()))


def episode_starts(rows):
    ordered = rows.sort_values(["location_id", "issue"])
    previous = ordered.groupby("location_id")[["actual", "issue"]].shift()
    consecutive = ordered.issue - previous.issue == HOUR
    crossing = (previous.actual < HIGH_PM) & (ordered.actual >= HIGH_PM)
    return ordered[consecutive & crossing]


def run():
    rows, x = prepare(ROOT)
    dates = pd.to_datetime(["2026-01-01", "2026-04-01", "2026-07-01", "2026-10-01", "2026-12-01"], utc=True)
    folds = []
    for start, stop in zip(dates, dates[1:]):
        print("Testing", start, flush=True)
        folds.append(evaluate(rows, x, start, stop))
    rows, x = prepare(DECEMBER)
    folds.append(evaluate(rows, x, pd.Timestamp("2026-12-08", tz="UTC"), rows.issue.max() + HOUR, True))
    results = pd.concat(folds, ignore_index=True)
    FRESH.mkdir(parents=True, exist_ok=True)
    results.to_csv(FRESH / "historical.csv.gz", index=False, compression={"method": "gzip", "compresslevel": 1})
    for keys in [["delay"], ["delay", "frozen"]]:
        print(results.groupby(keys).apply(metrics, include_groups=False).to_string())
    primary = results[results.delay == 2]
    print("Confirmed onset hours", metrics(episode_starts(primary)).to_dict())
    print(primary.groupby(primary.issue.dt.month).apply(metrics, include_groups=False).to_string())


if __name__ == "__main__":
    run()
