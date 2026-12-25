"""Offline station and spatial interval evaluation. Each spatial fold refits Week 2."""

import argparse
import json
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd

from .backtest import log_metrics, setup_tracking
from .conformal import (
    CALIBRATION_METHOD, PREVIOUS_METHOD, DISTANCE_SCALE_KM, TARGET, RISK_UPPER, MIN_GROUP,
    LOWER_QUANTILE, UPPER_QUANTILE, ELEVATED_UPPER_QUANTILE,
    calibrated_interval, calibration_radius, fit_intervals, interval, interval_metrics,
    MIN_SEVERE, SEVERE_QUANTILE, TAIL_QUANTILE, fit_severe, severe_risk, severe_upper,
)
from .evaluation import HIGH_PM
from .features import DEFAULT_DELAY, HORIZONS, HOUR, LABEL_LOOKAHEAD, hourly_panels, load_air
from .models import SEED
from .spatial import BLOCK_KM, BOUNDS, K, LOCAL_KM, MAX_DISTANCE_KM, interpolate, station_groups, xy
from .station_forecasts import donor_examples, fit_forecasts, time_windows
from .weather import ROOT, load_weather


def partitions(groups):
    fold_count = groups.nunique()
    for fold in range(fold_count):
        calibration_fold = (fold + 1) % fold_count
        test_sites = groups.index[groups == fold]
        calibration_sites = groups.index[groups == calibration_fold]
        donors = groups.index.difference(test_sites.union(calibration_sites))
        yield fold, donors, calibration_sites, test_sites


def _spatial_rows(forecasts, meta, donors, targets, times):
    if not donors.intersection(targets).empty:
        raise ValueError("Hidden stations cannot be interpolation donors")

    donor_points = xy(meta.loc[donors])
    target_points = xy(meta.loc[targets])
    donor_index = pd.MultiIndex.from_product([times, donors], names=["issue", "location_id"])
    values = forecasts.reindex(donor_index)[BOUNDS].to_numpy()
    hourly_forecasts = values.reshape(len(times), len(donors), len(BOUNDS))
    estimates = [
        interpolate(donor_points, forecast, target_points)
        for forecast in hourly_forecasts
    ]
    return pd.concat(estimates, ignore_index=True)


def target_rows(forecasts, meta, labels, donors, targets, times, horizon, spatial):
    index = pd.MultiIndex.from_product([times, targets], names=["issue", "location_id"])
    if spatial:
        rows = _spatial_rows(forecasts, meta, donors, targets, times)
        rows.index = index
    else:
        rows = forecasts.reindex(index).copy()
        rows["nearest_km"] = 0.0

    target_times = times + horizon * HOUR
    actual = labels.reindex(index=target_times, columns=targets)
    rows["horizon"] = horizon
    rows["actual"] = actual.to_numpy().ravel()
    return rows.reset_index()


def _residual_rows(rows):
    return rows.assign(estimate=rows.residual, lower=rows.residual_lower, upper=rows.residual_upper)


def apply_calibration(calibration, test, kind, fold):
    old_calibration, old_test = calibration, test
    if kind == "spatial":
        old_calibration = _residual_rows(calibration)
        old_test = _residual_rows(test)
    old_low, old_high = interval(old_test, calibration_radius(old_calibration))
    previous = fit_intervals(calibration, PREVIOUS_METHOD)
    previous_low, previous_high = calibrated_interval(test, previous)
    lower, upper = calibrated_interval(test, fit_intervals(calibration))
    severe = fit_severe(calibration)
    extra_upper = severe_upper(test, upper, severe)
    return test.assign(kind=kind, fold=fold, cal_lower=lower, cal_upper=upper,
                       severe_risk=severe_risk(test), severe_upper=extra_upper,
                       severe_source=severe["source"], severe_margin=severe["margin"],
                       previous_lower=previous_low, previous_upper=previous_high,
                       old_lower=old_low, old_upper=old_high)


def evaluate_horizon(history, labels, meta, weather, groups, windows, horizon):
    calibration_times, test_times = windows
    test_results = []
    spatial_calibrations = []

    def forecast(donors):
        info, features = donor_examples(history, labels, meta, donors, weather, horizon)
        return fit_forecasts(info, features, calibration_times, test_times)

    for fold, donors, calibration_sites, test_sites in partitions(groups):
        predictions = forecast(donors)
        calibration = target_rows(
            predictions, meta, labels, donors, calibration_sites, calibration_times, horizon, spatial=True
        )
        test = target_rows(
            predictions, meta, labels, donors, test_sites, test_times, horizon, spatial=True
        )
        test_results.append(apply_calibration(calibration, test, "spatial", fold))
        spatial_calibrations.append(calibration)
        print(f"+{horizon}h fold {fold + 1} · {len(donors)} donors, {len(test_sites)} held out")

    stations = meta.index
    predictions = forecast(stations)
    calibration = target_rows(
        predictions, meta, labels, stations, stations, calibration_times, horizon, spatial=False
    )
    test = target_rows(
        predictions, meta, labels, stations, stations, test_times, horizon, spatial=False
    )
    test_results.append(apply_calibration(calibration, test, "station", -1))

    map_calibration = pd.concat(spatial_calibrations, ignore_index=True)
    radii = {
        "station": fit_intervals(calibration),
        "spatial": fit_intervals(map_calibration),
        "severe": {"station": fit_severe(calibration), "spatial": fit_severe(map_calibration)},
    }
    return pd.concat(test_results, ignore_index=True), radii


def score(rows):
    result = interval_metrics(rows)
    matched = rows.dropna(subset=["actual", "estimate"])
    error = matched.estimate - matched.actual
    high_pollution = matched.actual >= HIGH_PM
    for prefix in ("old", "previous", "cal"):
        lower, upper = matched[f"{prefix}_lower"], matched[f"{prefix}_upper"]
        covered = matched.actual.between(lower, upper)
        result[f"{prefix}_coverage"] = covered.mean()
        width = upper - lower
        miss = (lower - matched.actual).clip(lower=0) + (matched.actual - upper).clip(lower=0)
        result[f"{prefix}_width"] = width.mean()
        result[f"{prefix}_interval_score"] = (width + 2 * miss / (1 - TARGET)).mean()
        result[f"{prefix}_high_coverage"] = covered[high_pollution].mean()
    if "severe_upper" in matched:
        flagged = matched.severe_risk
        expanded = matched.actual.between(matched.cal_lower, matched.severe_upper)
        result.update(
            severe_high_coverage=expanded[high_pollution].mean(),
            severe_high_recall=flagged[high_pollution].mean(),
            severe_precision=high_pollution[flagged].mean(),
            severe_flag_rate=flagged.mean(),
            severe_extra_width=(matched.severe_upper - matched.cal_upper).mean(),
            severe_expanded_coverage=expanded.mean(),
        )
    result.update(
        mae=error.abs().mean(),
        rmse=np.sqrt((error ** 2).mean()),
        bias=error.mean(),
        high_n=int(high_pollution.sum()),
        high_mae=error[high_pollution].abs().mean(),
    )
    if rows.kind.iloc[0] == "spatial":
        for method in ("nearest", "residual"):
            result[f"{method}_mae"] = (matched[method] - matched.actual).abs().mean()
    return result


def report(predictions, by):
    records = []
    for keys, rows in predictions.groupby(by, observed=True):
        record = dict(zip(by, keys))
        record.update(score(rows))
        records.append(record)
    return pd.DataFrame(records)


def _save_reports(output, results, radii):
    if results.duplicated(["kind", "horizon", "issue", "location_id"]).any():
        raise ValueError("Repeated test prediction")
    results.to_csv(output / "predictions.csv.gz", index=False)
    summary = report(results, ["kind", "horizon"])
    summary.to_csv(output / "summary.csv", index=False)

    hidden = results[results.kind == "spatial"].copy()
    distance_bands = pd.cut(
        hidden.nearest_km,
        [-np.inf, 2, 5, 10, MAX_DISTANCE_KM, np.inf],
        labels=["0-2", "2-5", "5-10", "10-20", "beyond support"],
    )
    hidden["distance_band"] = distance_bands.astype("object").fillna("no donors")
    report(hidden, ["horizon", "distance_band"]).to_csv(output / "distance.csv", index=False)
    report(hidden, ["horizon", "fold"]).to_csv(output / "folds.csv", index=False)
    (output / "radii.json").write_text(json.dumps(radii, indent=2, allow_nan=False), encoding="utf-8")
    return summary


def _log_reports(output, summary):
    for record in summary.to_dict("records"):
        prefix = f"{record.pop('kind')}_h{record.pop('horizon')}"
        log_metrics(prefix, record)
    for path in output.iterdir():
        if path.name != "predictions.csv.gz":
            mlflow.log_artifact(str(path))


def run(root, folds=5, calibration_days=28, test_days=7, test_start=None):
    air, meta = load_air(root)
    history, labels = hourly_panels(air)
    weather = load_weather(root)
    groups = station_groups(meta, folds)
    if test_start:
        start = pd.Timestamp(test_start, tz="Asia/Kolkata").tz_convert("UTC")
        stop = start + (24 * test_days - 1 + max(HORIZONS) + DEFAULT_DELAY + LABEL_LOOKAHEAD) * HOUR
        if start not in history.index or stop not in history.index:
            raise ValueError("Test window outside hourly data")
        history, labels = history.loc[:stop], labels.loc[:stop]
    windows = time_windows(history.index, calibration_days, test_days)
    calibration, test = windows

    experiments = setup_tracking(root, "vayupath-spatial")
    with mlflow.start_run(run_name="blocked-stations") as active:
        output = experiments / active.info.run_id
        output.mkdir()
        config = {
            "horizons": list(HORIZONS),
            "seed": SEED,
            "method": CALIBRATION_METHOD,
            "previous_method": PREVIOUS_METHOD,
            "lower_quantile": LOWER_QUANTILE,
            "upper_quantile": UPPER_QUANTILE,
            "elevated_upper_quantile": ELEVATED_UPPER_QUANTILE,
            "risk_upper": RISK_UPPER,
            "severe_threshold": HIGH_PM,
            "severe_quantile": SEVERE_QUANTILE,
            "min_severe": MIN_SEVERE,
            "tail_quantile": TAIL_QUANTILE,
            "local_km": LOCAL_KM,
            "min_group": MIN_GROUP,
            "target_coverage": TARGET,
            "folds": folds,
            "block_km": BLOCK_KM,
            "neighbours": K,
            "max_distance_km": MAX_DISTANCE_KM,
            "distance_scale_km": DISTANCE_SCALE_KM,
            "delay_hours": DEFAULT_DELAY,
            "label_lookahead_hours": LABEL_LOOKAHEAD,
            "calibration_first": calibration[0].isoformat(),
            "calibration_last": calibration[-1].isoformat(),
            "test_first": test[0].isoformat(),
            "test_last": test[-1].isoformat(),
        }
        mlflow.log_params(config)
        (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        meta.assign(group=groups).to_csv(output / "stations.csv")

        predictions = []
        radii = {}
        for horizon in HORIZONS:
            rows, horizon_radii = evaluate_horizon(
                history, labels, meta, weather, groups, windows, horizon
            )
            predictions.append(rows)
            radii[horizon] = horizon_radii

        results = pd.concat(predictions, ignore_index=True)
        summary = _save_reports(output, results, radii)
        _log_reports(output, summary)
        print(summary.round(3).to_string(index=False))
        print("Local results", output)
        return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--calibration-days", type=int, default=28)
    parser.add_argument("--test-days", type=int, default=7)
    parser.add_argument("--test-start", help="First forecast date, YYYY-MM-DD in India")
    args = parser.parse_args()
    run(args.root, args.folds, args.calibration_days, args.test_days, args.test_start)
