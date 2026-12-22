"""Rolling time splits and scores on station-hours in µg/m³."""

import numpy as np
import pandas as pd

POINT_MODELS = ("persistence", "seasonal_naive", "ridge", "lightgbm")
HIGH_PM = 250.0  # Exploratory cutoff from Week 1.


def rolling_windows(end, folds, days=7):
    """Generate non-overlapping issue-time windows. End is exclusive."""
    if folds < 1 or days < 1:
        raise ValueError("Use positive fold count and duration")
    step = pd.Timedelta(days=days)
    for i in range(folds, 0, -1):
        left = end - i * step
        yield left, left + step


def split(info, left, right):
    """Expanding training set, with a purge for target availability and screening."""
    has_label = info.actual.notna()
    usable = has_label & info.persistence.notna()
    train = usable & info.label_ready.lt(left)
    window = info.issue.ge(left) & info.issue.lt(right)
    test = usable & window
    if not train.any() or not test.any():
        raise ValueError(f"No eligible training or test rows at {left}")
    return train, test, {
        "train_rows": int(train.sum()), "test_rows": int(test.sum()),
        "observed_targets": int((window & has_label).sum()),
        "test_grid_rows": int(window.sum()),
    }


def metrics(predictions):
    """Pair each model with persistence on exactly the same observations."""
    results = []
    for name in POINT_MODELS:
        mask = predictions[name].notna()
        sample = predictions.loc[mask]
        if name != "seasonal_naive" and not mask.all():
            raise ValueError(f"Missing {name} predictions")
        if not np.isfinite(sample[["actual", name, "persistence"]].to_numpy()).all():
            raise ValueError("Non-finite forecasts or targets")
        error = sample[name] - sample.actual
        base = (sample.persistence - sample.actual).abs()
        high = sample.actual >= HIGH_PM
        mae = error.abs().mean()
        score = {
            "model": name, "n": len(sample), "high_n": int(high.sum()),
            "mae": mae, "rmse": np.sqrt((error ** 2).mean()), "bias": error.mean(),
            "high_mae": error[high].abs().mean(), "high_baseline_mae": base[high].mean(),
            "baseline_mae": base.mean(),
            "skill_pct": 100 * (1 - mae / base.mean()) if base.mean() > 0 else np.nan,
        }
        if name == "lightgbm":
            lower, upper = sample.q10, sample.q90
            if not np.isfinite(sample[["q10", "q90"]].to_numpy()).all():
                raise ValueError("Non-finite interval")
            crossed = (lower > sample.lightgbm) | (sample.lightgbm > upper)
            # Report crossings before repairing the ordering for interval scoring.
            ordered = np.sort(sample[["q10", "lightgbm", "q90"]].to_numpy(), axis=1)
            score.update(
                crossing_rate=crossed.mean(),
                coverage_80=sample.actual.between(ordered[:, 0], ordered[:, 2]).mean(),
                mean_width=(ordered[:, 2] - ordered[:, 0]).mean(),
            )
        results.append(score)
    return pd.DataFrame(results)
