"""Compare four methods on identical time windows. This module never fetches data."""

import argparse
import json
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import mlflow
import pandas as pd

from .evaluation import HIGH_PM, metrics, rolling_windows, split
from .features import (DEFAULT_DELAY, HORIZONS, HOUR, LABEL_LOOKAHEAD,
                       examples_for_horizon, hourly_panels, lag_features, load_air)
from .models import SEED, predict_fold
from .weather import ROOT, load_weather


def evaluate(info, x, windows, horizon, output):
    parts, scores = [], []
    for fold, (left, right) in enumerate(windows, start=1):
        train, test, counts = split(info, left, right)
        fitted = predict_fold(x.loc[train], info.loc[train, "actual"], x.loc[test], info.loc[test])
        detail = info.loc[test, ["location_id", "city", "issue", "target_end", "actual"]].copy()
        detail["fold"] = fold
        detail["horizon"] = horizon
        detail = detail.join(fitted, validate="one_to_one")
        parts.append(detail)
        scores.append(metrics(detail).assign(
            fold=fold, horizon=horizon, start=left, stop=right, **counts
        ))
        print(f"+{horizon}h fold {fold}: {counts['test_rows']} forecasts")
    pooled = pd.concat(parts, ignore_index=True)
    if pooled.duplicated(["issue", "location_id"]).any():
        raise ValueError("A forecast was evaluated twice")
    pooled.to_csv(output / f"predictions_{horizon}h.csv.gz", index=False)
    summary = metrics(pooled).assign(horizon=horizon)
    # Score pooled observations directly. Small folds get proportionally less weight.
    for row in summary.to_dict("records"):
        name = row.pop("model")
        mlflow.log_metrics({f"h{horizon}_{name}_{k}": float(v)
                            for k, v in row.items() if pd.notna(v)})
    return pd.concat(scores, ignore_index=True), summary


def run(args):
    frame, meta = load_air(args.root)
    history, labels = hourly_panels(frame)
    weather = None if args.no_weather else load_weather(args.root)
    lags = lag_features(history, meta, args.delay, not args.no_neighbours)
    # All horizons share issue times, including the last complete +24h prediction.
    stop = labels.index.max() + HOUR - max(HORIZONS) * HOUR
    windows = list(rolling_windows(stop, args.folds))
    if windows[0][0] - history.index.min() < pd.Timedelta(days=30):
        raise ValueError("Leave at least 30 calendar days before the first test fold")

    base = args.root / "experiments"
    base.mkdir(exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(base / 'tracking.db').resolve()}")
    experiment = "vayupath-stations"
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=(base / "artifacts").resolve().as_uri())
    mlflow.set_experiment(experiment)
    with mlflow.start_run(run_name=datetime.now(UTC).strftime("annual-%Y%m%d-%H%M%S")) as active:
        output = base / active.info.run_id
        output.mkdir()
        config = {
            "folds": args.folds, "days_per_fold": 7, "delay_hours": args.delay,
            "label_lookahead_hours": LABEL_LOOKAHEAD, "high_pm": HIGH_PM,
            "neighbours": not args.no_neighbours, "weather": not args.no_weather,
            "horizons": list(HORIZONS), "seed": SEED,
            "first_issue": str(windows[0][0]), "end_exclusive": str(stop),
            "python": platform.python_version(),
            **{pkg: version(pkg) for pkg in ("pandas", "numpy", "scikit-learn", "lightgbm")},
        }
        mlflow.log_params(config)
        (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        fold_scores, summaries = [], []
        for horizon in HORIZONS:
            info, x = examples_for_horizon(history, labels, meta, lags, horizon, args.delay, weather)
            folds, summary = evaluate(info, x, windows, horizon, output)
            fold_scores.append(folds)
            summaries.append(summary)
            del info, x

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
