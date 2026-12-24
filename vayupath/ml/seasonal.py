"""Compare feature sets on complete target months using expanding training windows."""

import argparse
from itertools import pairwise
from pathlib import Path

import mlflow
import pandas as pd

from .backtest import evaluate_with_predictions, save_run_config, setup_tracking
from .evaluation import metrics
from .features import (
    DEFAULT_DELAY, HORIZONS, HOUR,
    examples_for_horizon, hourly_panels, lag_features, load_air,
)
from .weather import ROOT, load_weather

SEASONS = {"winter": (1, 2), "summer": (3, 4, 5), "monsoon": (6, 7, 8, 9)}
VARIANTS = ("full", "no_weather", "no_neighbours")


def month_windows(times, year, horizon):
    months = pd.date_range(f"{year}-01-01", periods=10, freq="MS", tz="UTC")
    clock_offset = times[0] - times[0].floor("h")
    target_starts = months + clock_offset
    issue_boundaries = target_starts - (horizon - 1) * HOUR

    history_length = issue_boundaries[0] - times[0]
    if history_length < pd.Timedelta(30, unit="D") or times[-1] < target_starts[-1]:
        raise ValueError("Need 30 days before first issue and targets through September")
    return list(pairwise(issue_boundaries))


def score_seasons(predictions, horizon):
    target_start = pd.to_datetime(predictions.target_end, utc=True) - HOUR
    target_month = target_start.dt.month
    if not target_month.eq(predictions.fold).all():
        raise ValueError("Test fold and target month disagree")

    season_scores = []
    for season, months in SEASONS.items():
        rows = predictions.loc[target_month.isin(months)]
        scores = metrics(rows).assign(season=season, horizon=horizon)
        season_scores.append(scores)
    return pd.concat(season_scores, ignore_index=True)


def _save_season_scores(output, horizon, predictions):
    scores = score_seasons(predictions, horizon)
    scores.to_csv(output / f"seasonal_{horizon}h.csv", index=False)

    seasonal_mae = {}
    for row in scores.itertuples():
        if pd.notna(row.mae):
            seasonal_mae[f"{row.season}_h{horizon}_{row.model}_mae"] = row.mae
    mlflow.log_metrics(seasonal_mae)
    return scores


def run(root, year, variant):
    air, stations = load_air(root)
    history, labels = hourly_panels(air)
    weather = None if variant == "no_weather" else load_weather(root)
    use_neighbours = variant != "no_neighbours"
    lags = lag_features(history, stations, DEFAULT_DELAY, neighbours=use_neighbours)
    windows = {
        horizon: month_windows(history.index, year, horizon)
        for horizon in HORIZONS
    }

    experiments = setup_tracking(root, "vayupath-seasonal")
    with mlflow.start_run(run_name=f"{year}-{variant}") as active:
        output = experiments / active.info.run_id
        save_run_config(output, {
            "year": year,
            "variant": variant,
            "target_months_utc": SEASONS,
            "folds": 9,
            "refit": "monthly",
            "weather": weather is not None,
            "neighbours": "neighbour_pm" in lags,
            "delay_hours": DEFAULT_DELAY,
        })
        print(variant, output)

        results = {"folds": [], "summary": [], "seasonal": []}
        for horizon in HORIZONS:
            info, features = examples_for_horizon(
                history, labels, stations, lags, horizon, DEFAULT_DELAY, weather
            )
            monthly, summary, predictions = evaluate_with_predictions(
                info, features, windows[horizon], horizon, output
            )
            del info, features
            results["folds"].append(monthly)
            results["summary"].append(summary)
            results["seasonal"].append(_save_season_scores(output, horizon, predictions))
            del predictions

        for name, tables in results.items():
            path = output / f"{name}.csv"
            pd.concat(tables, ignore_index=True).to_csv(path, index=False)
            mlflow.log_artifact(str(path))
        mlflow.log_artifact(str(output / "config.json"))
        print("Saved", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument("--variant", choices=VARIANTS, required=True)
    args = parser.parse_args()
    run(args.root, args.year, args.variant)
