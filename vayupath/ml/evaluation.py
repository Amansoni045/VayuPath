import numpy as np
import pandas as pd

POINT_MODELS = ("persistence", "seasonal_naive", "ridge", "lightgbm")
HIGH_PM = 250.0


def rolling_windows(end, folds, days=7):
    if folds < 1 or days < 1:
        raise ValueError("Use positive fold count and duration")
    step = pd.Timedelta(days=days)
    for folds_back in range(folds, 0, -1):
        start = end - folds_back * step
        yield start, start + step


def split(info, left, right):
    has_label = info.actual.notna()
    usable = has_label & info.persistence.notna()
    train = usable & info.label_ready.lt(left)
    window = info.issue.between(left, right, inclusive="left")
    test = usable & window
    if not train.any() or not test.any():
        raise ValueError(f"No eligible training or test rows at {left}")
    counts = {
        "train_rows": int(train.sum()),
        "test_rows": int(test.sum()),
        "observed_targets": int((window & has_label).sum()),
        "test_grid_rows": int(window.sum()),
    }
    return train, test, counts


def _interval_metrics(sample):
    quantiles = sample[["q10", "lightgbm", "q90"]].to_numpy()
    if not np.isfinite(quantiles).all():
        raise ValueError("Non-finite interval")

    crossed = (sample.q10 > sample.lightgbm) | (sample.lightgbm > sample.q90)
    lower, _, upper = np.sort(quantiles, axis=1).T
    return {
        "crossing_rate": crossed.mean(),
        "coverage_80": sample.actual.between(lower, upper).mean(),
        "mean_width": (upper - lower).mean(),
    }


def metrics(predictions):
    results = []
    for model in POINT_MODELS:
        available = predictions[model].notna()
        if model != "seasonal_naive" and not available.all():
            raise ValueError(f"Missing {model} predictions")

        sample = predictions.loc[available]
        values = sample[["actual", model, "persistence"]]
        if not np.isfinite(values.to_numpy()).all():
            raise ValueError("Non-finite forecasts or targets")

        error = sample[model] - sample.actual
        absolute_error = error.abs()
        baseline_error = (sample.persistence - sample.actual).abs()
        high_pollution = sample.actual >= HIGH_PM
        mae = absolute_error.mean()
        baseline_mae = baseline_error.mean()

        score = {
            "model": model,
            "n": len(sample),
            "high_n": int(high_pollution.sum()),
            "mae": mae,
            "rmse": np.sqrt((error ** 2).mean()),
            "bias": error.mean(),
            "high_mae": absolute_error[high_pollution].mean(),
            "high_baseline_mae": baseline_error[high_pollution].mean(),
            "baseline_mae": baseline_mae,
            "skill_pct": 100 * (1 - mae / baseline_mae) if baseline_mae > 0 else np.nan,
        }
        if model == "lightgbm":
            score.update(_interval_metrics(sample))
        results.append(score)
    return pd.DataFrame(results)
