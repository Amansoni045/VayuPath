"""Compare station forecasts on rolling weekly windows."""

import argparse
import json
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import mlflow
import pandas as pd

from .evaluation import HIGH_PM, metrics, rolling_windows, split
from .features import (
    DEFAULT_DELAY, HORIZONS, HOUR, LABEL_LOOKAHEAD,
    examples_for_horizon, hourly_panels, lag_features, load_air,
)
from .models import SEED, predict_fold
from .weather import ROOT, load_weather

FOLD_DAYS = 7
FORECAST_COLUMNS = ["location_id", "city", "issue", "target_end", "actual"]


def setup_tracking(root, experiment):
    folder = root / "experiments"
    folder.mkdir(exist_ok=True)
    database = (folder / "tracking.db").resolve()
    mlflow.set_tracking_uri(f"sqlite:///{database}")
    if mlflow.get_experiment_by_name(experiment) is None:
        artifacts = (folder / "artifacts").resolve().as_uri()
        mlflow.create_experiment(experiment, artifact_location=artifacts)
    mlflow.set_experiment(experiment)
    return folder


def save_run_config(output, config):
    output.mkdir()
    config.update(
        horizons=list(HORIZONS),
        label_lookahead_hours=LABEL_LOOKAHEAD,
        high_pm=HIGH_PM,
        seed=SEED,
    )
    for package in ("pandas", "numpy", "scikit-learn", "lightgbm"):
        config[package] = version(package)
    mlflow.log_params(config)
    (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")


def log_metrics(prefix, scores):
    metrics_to_log = {
        f"{prefix}_{name}": float(value)
        for name, value in scores.items()
        if pd.notna(value)
    }
    mlflow.log_metrics(metrics_to_log)


def evaluate_with_predictions(info, features, windows, horizon, output):
    fold_predictions = []
    fold_scores = []
    for fold, (start, stop) in enumerate(windows, start=1):
        train, test, counts = split(info, start, stop)
        predictions = predict_fold(
            x_train=features.loc[train],
            y_train=info.loc[train, "actual"],
            x_test=features.loc[test],
            info_test=info.loc[test],
        )
        details = info.loc[test, FORECAST_COLUMNS].copy()
        details["fold"] = fold
        details["horizon"] = horizon
        details = details.join(predictions, validate="one_to_one")
        fold_predictions.append(details)

        scores = metrics(details).assign(
            fold=fold, horizon=horizon, start=start, stop=stop, **counts
        )
        fold_scores.append(scores)
        print(f"+{horizon}h fold {fold}: {counts['test_rows']} forecasts")

    pooled = pd.concat(fold_predictions, ignore_index=True)
    if pooled.duplicated(["issue", "location_id"]).any():
        raise ValueError("A forecast was evaluated twice")
    pooled.to_csv(output / f"predictions_{horizon}h.csv.gz", index=False)
    summary = metrics(pooled).assign(horizon=horizon)
    for row in summary.to_dict("records"):
        model = row.pop("model")
        log_metrics(f"h{horizon}_{model}", row)
    return pd.concat(fold_scores, ignore_index=True), summary, pooled


def evaluate(info, x, windows, horizon, output):
    scores, summary, _ = evaluate_with_predictions(info, x, windows, horizon, output)
    return scores, summary


def run(args):
    air, stations = load_air(args.root)
    history, labels = hourly_panels(air)
    weather = None if args.no_weather else load_weather(args.root)
    use_neighbours = not args.no_neighbours
    lags = lag_features(history, stations, args.delay, neighbours=use_neighbours)

    last_issue = labels.index.max() - max(HORIZONS) * HOUR
    stop = last_issue + HOUR
    windows = list(rolling_windows(stop, args.folds, days=FOLD_DAYS))
    first_issue = windows[0][0]
    if first_issue - history.index.min() < pd.Timedelta(30, unit="D"):
        raise ValueError("Leave at least 30 calendar days before the first test fold")

    experiments = setup_tracking(args.root, "vayupath-stations")
    run_name = datetime.now(UTC).strftime("annual-%Y%m%d-%H%M%S")
    with mlflow.start_run(run_name=run_name) as active:
        output = experiments / active.info.run_id
        save_run_config(output, {
            "folds": args.folds,
            "days_per_fold": FOLD_DAYS,
            "delay_hours": args.delay,
            "neighbours": use_neighbours,
            "weather": not args.no_weather,
            "first_issue": str(first_issue),
            "end_exclusive": str(stop),
            "python": platform.python_version(),
        })

        fold_scores = []
        summaries = []
        for horizon in HORIZONS:
            info, features = examples_for_horizon(
                history, labels, stations, lags, horizon, args.delay, weather
            )
            folds, summary = evaluate(info, features, windows, horizon, output)
            fold_scores.append(folds)
            summaries.append(summary)
            del info, features

        summary = pd.concat(summaries, ignore_index=True)
        summary.to_csv(output / "summary.csv", index=False)
        pd.concat(fold_scores, ignore_index=True).to_csv(output / "folds.csv", index=False)
        for name in ("summary.csv", "folds.csv", "config.json"):
            mlflow.log_artifact(str(output / name))
        print(summary[["horizon", "model", "n", "mae", "high_mae", "skill_pct"]].round(2))
        print("Local results", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--folds", type=int, default=4, help="Number of trailing weekly test windows")
    parser.add_argument("--delay", type=int, default=DEFAULT_DELAY, help="Assumed PM publication lag in hours")
    parser.add_argument("--no-weather", action="store_true")
    parser.add_argument("--no-neighbours", action="store_true")
    run(parser.parse_args())
