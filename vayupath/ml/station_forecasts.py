"""Build fresh station predictions for the Week 3 calibration and test windows."""

import numpy as np
import pandas as pd

from .features import (DEFAULT_DELAY, HORIZONS, HOUR, LABEL_LOOKAHEAD,
                       examples_for_horizon, lag_features)
from .models import quantile
from .spatial import BOUNDS


def time_windows(clock, calibration_days=28, test_days=7):
    """Reserve time for pollutant publication and retrospective sensor checks."""
    if min(calibration_days, test_days) < 1:
        raise ValueError("Both windows must contain at least one day")
    gap = (max(HORIZONS) + DEFAULT_DELAY + LABEL_LOOKAHEAD) * HOUR
    last = clock.max() - gap
    test = pd.date_range(end=last, periods=test_days * 24, freq="h")
    calibration = pd.date_range(end=test[0] - gap - HOUR, periods=calibration_days * 24, freq="h")
    if calibration[0] - clock.min() < 30 * 24 * HOUR:
        raise ValueError("Need at least 30 days before calibration")
    return calibration, test


def donor_examples(history, labels, meta, donors, weather, horizon):
    """Remove hidden columns BEFORE computing lags or neighbour features."""
    known = history.loc[:, donors]
    metadata = meta.loc[donors]
    lags = lag_features(known, metadata, delay=DEFAULT_DELAY)
    return examples_for_horizon(known, labels.loc[:, donors], metadata, lags,
                                horizon, DEFAULT_DELAY, weather)


def fit_forecasts(info, x, calibration, test):
    """Fit once before calibration. A missing future target never removes a donor."""
    if info.loc[info.issue.isin(calibration), "label_ready"].ge(test[0]).any():
        raise ValueError("Calibration labels must be ready before testing")
    available = info.persistence.notna()
    train = available & info.actual.notna() & info.label_ready.lt(calibration[0])
    predict = available & info.issue.isin(calibration.union(test))
    if not train.any() or not predict.any():
        raise ValueError("No eligible train or prediction rows")
    x_train, y_train = x.loc[train], info.loc[train, "actual"]
    x_future = x.loc[predict]
    raw = []
    for level in (0.1, 0.5, 0.9):
        model = quantile(level).fit(x_train, y_train)
        raw.append(model.predict(x_future).clip(min=0))
    if not np.isfinite(raw).all():
        raise ValueError("Non-finite station prediction")
    # Keep the median model's point estimate even when quantiles cross.
    result = info.loc[predict, ["issue", "location_id"]].copy()
    result["lower"] = np.min(raw, axis=0)
    result["estimate"] = raw[1]
    result["upper"] = np.max(raw, axis=0)
    return result.set_index(["issue", "location_id"], verify_integrity=True)[BOUNDS]
