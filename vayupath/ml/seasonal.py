"""Compare feature sets on complete target months using expanding training windows."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path

import mlflow
import pandas as pd

from .backtest import evaluate
from .evaluation import HIGH_PM, metrics
from .features import (DEFAULT_DELAY, HORIZONS, HOUR, LABEL_LOOKAHEAD,
                       examples_for_horizon, hourly_panels, lag_features, load_air)
from .models import SEED
from .weather import ROOT, load_weather

SEASONS = {"winter": (1, 2), "summer": (3, 4, 5), "monsoon": (6, 7, 8, 9)}
VARIANTS = ("full", "no_weather", "no_neighbours")


def month_windows(times, year, horizon):
    """Match the EDA's UTC interval-start months. December provides initial history."""
    months = pd.date_range(f"{year}-01-01", periods=10, freq="MS", tz="UTC")
    offset = times[0] - times[0].floor("h")
    # A target interval starts at issue + (horizon - 1) hours.
    edges = months + offset - (horizon - 1) * HOUR
    if edges[0] - times[0] < 30 * 24 * HOUR or times[-1] < months[-1] + offset:
        raise ValueError("Need 30 days before first issue and targets through September")
    return list(zip(edges[:-1], edges[1:]))


def score_seasons(predictions, horizon):
    starts = pd.to_datetime(predictions.target_end, utc=True) - HOUR
    if not starts.dt.month.eq(predictions.fold).all():
        raise ValueError("Test fold and target month disagree")
    parts = []
    for season, months in SEASONS.items():
        scores = metrics(predictions.loc[starts.dt.month.isin(months)])
        parts.append(scores.assign(season=season, horizon=horizon))
    return pd.concat(parts, ignore_index=True)


def run(root, year, variant):
    air, meta = load_air(root)
    history, labels = hourly_panels(air)
    weather = None if variant == "no_weather" else load_weather(root)
    lags = lag_features(history, meta, DEFAULT_DELAY, variant != "no_neighbours")
    windows = {h: month_windows(history.index, year, h) for h in HORIZONS}
    base = root / "experiments"
    base.mkdir(exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(base / 'tracking.db').resolve()}")
    experiment = "vayupath-seasonal"
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=(base / "artifacts").resolve().as_uri())
    mlflow.set_experiment(experiment)
    with mlflow.start_run(run_name=f"{year}-{variant}") as active:
        output = base / active.info.run_id
        output.mkdir()
        config = {
            "year": year, "variant": variant, "target_months_utc": SEASONS,
            "folds": 9, "refit": "monthly", "horizons": list(HORIZONS),
            "weather": weather is not None, "neighbours": "neighbour_pm" in lags,
            "delay_hours": DEFAULT_DELAY, "label_lookahead_hours": LABEL_LOOKAHEAD,
            "seed": SEED, "high_pm": HIGH_PM,
            **{pkg: version(pkg) for pkg in ("pandas", "numpy", "scikit-learn", "lightgbm")},
        }
        mlflow.log_params(config)
        (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        print(variant, output)
        folds, summaries, seasons = [], [], []
        for horizon in HORIZONS:
            info, x = examples_for_horizon(history, labels, meta, lags, horizon, DEFAULT_DELAY, weather)
            by_month, pooled = evaluate(info, x, windows[horizon], horizon, output)
            del info, x
            folds.append(by_month)
            summaries.append(pooled)
            predictions = pd.read_csv(output / f"predictions_{horizon}h.csv.gz", float_precision="round_trip")
            scores = score_seasons(predictions, horizon)
            seasons.append(scores)
            scores.to_csv(output / f"seasonal_{horizon}h.csv", index=False)
            mlflow.log_metrics({f"{r.season}_h{horizon}_{r.model}_mae": r.mae
                                for r in scores.itertuples() if pd.notna(r.mae)})
        for name, parts in [("folds", folds), ("summary", summaries), ("seasonal", seasons)]:
            pd.concat(parts, ignore_index=True).to_csv(output / f"{name}.csv", index=False)
            mlflow.log_artifact(str(output / f"{name}.csv"))
        mlflow.log_artifact(str(output / "config.json"))
        print("Saved", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument("--variant", choices=VARIANTS, required=True)
    args = parser.parse_args()
    run(args.root, args.year, args.variant)
