"""Train a compact model for hourly snapshots, including monitor outages."""

import numpy as np
import pandas as pd
from lightgbm import Booster

from .features import HORIZONS, HOUR, _add_time_features, hourly_panels, load_air, weather_features
from .models import quantile
from .weather import ROOT, load_weather

MODELS = ROOT / "live_models"
LEVELS = (10, 50, 90)


def features(stations, target_end, weather):
    x = stations[["latitude", "longitude", "last_pm"]].copy()
    _add_time_features(x, target_end)
    return pd.concat([x, weather.drop(columns="surface_pressure", errors="ignore")], axis=1)


def train():
    frame, meta = load_air(ROOT)
    history, labels = hourly_panels(frame)
    weather = load_weather(ROOT)
    MODELS.mkdir(exist_ok=True)
    for horizon in HORIZONS:
        rows = labels.shift(-horizon).stack().rename("actual").reset_index()
        rows = rows.rename(columns={"end": "issue"}).join(meta, on="location_id")
        rows["target_end"] = rows.issue + horizon * HOUR
        keys = pd.MultiIndex.from_frame(rows[["issue", "location_id"]])
        rows["last_pm"] = history.shift(1).stack().reindex(keys).to_numpy()
        # Simulate whole-network outages on a subset of historical hours.
        rows.loc[rows.issue.isin(history.index[::5]), "last_pm"] = np.nan
        x = features(rows, rows.target_end, weather_features(rows, weather, horizon))
        for level in LEVELS:
            model = quantile(level / 100).fit(x, rows.actual)
            model.booster_.save_model(str(MODELS / f"{horizon}-{level}.txt"))
        print(horizon, "hours:", len(x), "examples", flush=True)


def predict(x, horizon):
    estimates = []
    for level in LEVELS:
        model = Booster(model_file=str(MODELS / f"{horizon}-{level}.txt"))
        estimates.append(model.predict(x, validate_features=True, num_threads=2))
    return np.sort(np.column_stack(estimates), axis=1).clip(min=0)


if __name__ == "__main__":
    train()
