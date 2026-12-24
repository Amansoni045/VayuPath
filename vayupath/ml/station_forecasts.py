import numpy as np
import pandas as pd

from .features import (
    DEFAULT_DELAY, HORIZONS, HOUR, LABEL_LOOKAHEAD, examples_for_horizon, lag_features,
)
from .models import quantile
from .spatial import BOUNDS


def time_windows(clock, calibration_days=28, test_days=7):
    if min(calibration_days, test_days) < 1:
        raise ValueError("Both windows must contain at least one day")

    label_delay = (max(HORIZONS) + DEFAULT_DELAY + LABEL_LOOKAHEAD) * HOUR
    last_test_issue = clock.max() - label_delay
    test = pd.date_range(end=last_test_issue, periods=test_days * 24, freq="h")

    last_calibration_issue = test[0] - label_delay - HOUR
    calibration = pd.date_range(end=last_calibration_issue, periods=calibration_days * 24, freq="h")
    if calibration[0] - clock.min() < pd.Timedelta(30, unit="D"):
        raise ValueError("Need at least 30 days before calibration")
    return calibration, test


def donor_examples(history, labels, meta, donors, weather, horizon):
    donor_history = history.loc[:, donors]
    donor_labels = labels.loc[:, donors]
    donor_stations = meta.loc[donors]
    lags = lag_features(donor_history, donor_stations, delay=DEFAULT_DELAY)
    return examples_for_horizon(
        donor_history, donor_labels, donor_stations, lags, horizon, DEFAULT_DELAY, weather
    )


def fit_forecasts(info, x, calibration, test):
    calibration_ready = info.loc[info.issue.isin(calibration), "label_ready"]
    if calibration_ready.ge(test[0]).any():
        raise ValueError("Calibration labels must be ready before testing")

    available = info.persistence.notna()
    train = available & info.actual.notna() & info.label_ready.lt(calibration[0])
    predict = available & info.issue.isin(calibration.union(test))
    if not train.any() or not predict.any():
        raise ValueError("No eligible train or prediction rows")

    x_train = x.loc[train]
    y_train = info.loc[train, "actual"]
    x_future = x.loc[predict]
    predictions = []
    for level in (0.1, 0.5, 0.9):
        model = quantile(level).fit(x_train, y_train)
        predictions.append(model.predict(x_future).clip(min=0))
    if not np.isfinite(predictions).all():
        raise ValueError("Non-finite station prediction")

    result = info.loc[predict, ["issue", "location_id"]].copy()
    result["lower"] = np.min(predictions, axis=0)
    result["estimate"] = predictions[1]
    result["upper"] = np.max(predictions, axis=0)
    return result.set_index(["issue", "location_id"], verify_integrity=True)[BOUNDS]
