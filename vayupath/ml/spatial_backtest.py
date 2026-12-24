"""Offline station and spatial interval evaluation. Each spatial fold refits Week 2."""

import argparse
import json
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd

from .conformal import (DISTANCE_SCALE_KM, TARGET, calibration_radius, interval,
                        interval_metrics)
from .evaluation import HIGH_PM
from .features import (DEFAULT_DELAY, HORIZONS, HOUR, LABEL_LOOKAHEAD,
                       hourly_panels, load_air)
from .models import SEED
from .spatial import BLOCK_KM, BOUNDS, K, MAX_DISTANCE_KM, interpolate, station_groups, xy
from .station_forecasts import donor_examples, fit_forecasts, time_windows
from .weather import ROOT, load_weather


def partitions(groups):
    """Rotate test and calibration blocks. Every other station supplies forecasts."""
    count = groups.nunique()
    for fold in range(count):
        held = groups.index[groups == fold]
        calibration = groups.index[groups == (fold + 1) % count]
        donors = groups.index.difference(held.union(calibration))
        yield fold, donors, calibration, held


def target_rows(forecasts, meta, labels, donors, targets, times, horizon, spatial):
    """Construct forecasts first, then look up evaluation labels on the same clock."""
    index = pd.MultiIndex.from_product([times, targets], names=["issue", "location_id"])
    if spatial:
        if len(donors.intersection(targets)):
            raise ValueError("Hidden stations cannot be interpolation donors")
        sites, points = xy(meta.loc[donors]), xy(meta.loc[targets])
        keys = pd.MultiIndex.from_product([times, donors], names=index.names)
        cube = forecasts.reindex(keys)[BOUNDS].to_numpy().reshape(len(times), len(donors), 3)
        rows = pd.concat([interpolate(sites, values, points) for values in cube], ignore_index=True)
        rows.index = index
    else:
        rows = forecasts.reindex(index).copy()
        rows["nearest_km"] = 0.0
    rows["horizon"] = horizon
    rows["actual"] = labels.reindex(index=times + horizon * HOUR, columns=targets).to_numpy().ravel()
    return rows.reset_index()


def apply_calibration(calibration, test, kind, fold):
    radius = calibration_radius(calibration)
    low, high = interval(test, radius)
    return test.assign(kind=kind, fold=fold, radius=radius, cal_lower=low, cal_upper=high)


def evaluate_horizon(history, labels, meta, weather, groups, windows, horizon):
    cal_times, test_times = windows
    tests, calibration_parts = [], []

    def forecast(ids):
        info, x = donor_examples(history, labels, meta, ids, weather, horizon)
        return fit_forecasts(info, x, cal_times, test_times)

    for fold, donors, cal_sites, held in partitions(groups):
        predictions = forecast(donors)
        cal = target_rows(predictions, meta, labels, donors, cal_sites, cal_times, horizon, True)
        test = target_rows(predictions, meta, labels, donors, held, test_times, horizon, True)
        tests.append(apply_calibration(cal, test, "spatial", fold))
        calibration_parts.append(cal)
        print(f"+{horizon}h fold {fold + 1} · {len(donors)} donors, {len(held)} held out")

    # Independent all-station fit for monitored locations and an offline example map.
    ids = meta.index
    predictions = forecast(ids)
    cal = target_rows(predictions, meta, labels, ids, ids, cal_times, horizon, False)
    test = target_rows(predictions, meta, labels, ids, ids, test_times, horizon, False)
    tests.append(apply_calibration(cal, test, "station", -1))
    # Pooled pre-test spatial scores are for map export only. Each validation fold
    # above used its own disjoint calibration sites, never this pooled correction.
    spatial_cal = pd.concat(calibration_parts, ignore_index=True)
    radii = {"station": calibration_radius(cal), "spatial": calibration_radius(spatial_cal)}
    return pd.concat(tests, ignore_index=True), radii


def score(rows):
    result = interval_metrics(rows)
    matched = rows.dropna(subset=["actual", "estimate"])
    error = matched.estimate - matched.actual
    high = matched.actual >= HIGH_PM
    result.update(mae=error.abs().mean(), rmse=np.sqrt((error ** 2).mean()),
                  bias=error.mean(), high_n=int(high.sum()), high_mae=error[high].abs().mean())
    if rows.kind.iloc[0] == "spatial":
        for method in ("nearest", "idw"):
            result[method + "_mae"] = (matched[method] - matched.actual).abs().mean()
    return result


def report(predictions, by):
    return pd.DataFrame([
        {**dict(zip(by, keys)), **score(part)}
        for keys, part in predictions.groupby(by, observed=True)
    ])


def run(root, folds=5, calibration_days=28, test_days=7):
    air, meta = load_air(root)
    history, labels = hourly_panels(air)
    weather = load_weather(root)
    groups = station_groups(meta, folds)
    windows = time_windows(history.index, calibration_days, test_days)
    calibration, test = windows
    base = root / "experiments"
    base.mkdir(exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(base / 'tracking.db').resolve()}")
    name = "vayupath-spatial"
    if mlflow.get_experiment_by_name(name) is None:
        mlflow.create_experiment(name, artifact_location=(base / "artifacts").resolve().as_uri())
    mlflow.set_experiment(name)
    with mlflow.start_run(run_name="blocked-stations") as active:
        output = base / active.info.run_id
        output.mkdir()
        config = {
            "horizons": list(HORIZONS), "seed": SEED, "target_coverage": TARGET,
            "folds": folds, "block_km": BLOCK_KM, "neighbours": K,
            "max_distance_km": MAX_DISTANCE_KM, "distance_scale_km": DISTANCE_SCALE_KM,
            "delay_hours": DEFAULT_DELAY, "label_lookahead_hours": LABEL_LOOKAHEAD,
            "calibration_first": calibration[0].isoformat(), "calibration_last": calibration[-1].isoformat(),
            "test_first": test[0].isoformat(), "test_last": test[-1].isoformat(),
        }
        mlflow.log_params(config)
        (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        meta.assign(group=groups).to_csv(output / "stations.csv")
        tests, radii = [], {}
        for horizon in HORIZONS:
            rows, radii[horizon] = evaluate_horizon(history, labels, meta, weather, groups, windows, horizon)
            tests.append(rows)
        results = pd.concat(tests, ignore_index=True)
        if results.duplicated(["kind", "horizon", "issue", "location_id"]).any():
            raise ValueError("Repeated test prediction")
        results.to_csv(output / "predictions.csv.gz", index=False)
        summary = report(results, ["kind", "horizon"])
        summary.to_csv(output / "summary.csv", index=False)
        hidden = results[results.kind == "spatial"].copy()
        hidden["distance_band"] = pd.cut(
            hidden.nearest_km, [-np.inf, 2, 5, 10, MAX_DISTANCE_KM, np.inf],
            labels=["0-2", "2-5", "5-10", "10-20", "beyond support"],
        ).astype("object").fillna("no donors")
        report(hidden, ["horizon", "distance_band"]).to_csv(output / "distance.csv", index=False)
        report(hidden, ["horizon", "fold"]).to_csv(output / "folds.csv", index=False)
        (output / "radii.json").write_text(json.dumps(radii, indent=2, allow_nan=False), encoding="utf-8")
        for record in summary.to_dict("records"):
            prefix = f"{record.pop('kind')}_h{record.pop('horizon')}"
            mlflow.log_metrics({f"{prefix}_{k}": float(v) for k, v in record.items() if pd.notna(v)})
        for path in output.iterdir():
            if path.name != "predictions.csv.gz":
                mlflow.log_artifact(str(path))
        print(summary.round(3).to_string(index=False))
        print("Local results", output)
        return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--calibration-days", type=int, default=28)
    parser.add_argument("--test-days", type=int, default=7)
    args = parser.parse_args()
    run(args.root, args.folds, args.calibration_days, args.test_days)
