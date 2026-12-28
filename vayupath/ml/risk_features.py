import numpy as np
import pandas as pd

from .features import neighbour_mean
from .spatial import K, MAX_DISTANCE_KM, xy


def signals(history, meta):
    nearby = neighbour_mean(history, meta)
    median = history.median(axis=1).where(history.count(axis=1) >= 10)
    result = pd.DataFrame({
        "pm": history.stack(),
        "growth": history.diff().stack(),
        "growth_3h": history.diff(3).stack(),
        "recent_peak": history.rolling(3, min_periods=2).max().stack(),
        "near": nearby.stack(),
        "near_growth": nearby.diff().stack(),
        "local_gap": (history - nearby).stack(),
    })
    observed = result.index.get_level_values("end")
    result["regional"] = observed.map(median)
    result["regional_growth"] = observed.map(median.diff())
    return result


def calibration_inputs(rows):
    fields = rows.rename(columns={"last_pm": "pm", "region": "regional"})
    x = fields[["logit", "pm", "regional", "near", "growth", "near_growth", "regional_growth"]].copy()
    x["sin"] = np.sin(rows.hour * np.pi / 12)
    x["cos"] = np.cos(rows.hour * np.pi / 12)
    return x


def nearby_changes(history, meta):
    previous = history.shift()
    hours = pd.DataFrame(1., index=history.index, columns=history.columns)
    for age in (2, 3):
        hours = hours.mask(previous.isna(), age)
        previous = previous.fillna(history.shift(age))
    rates = (history - previous) / hours
    coords = xy(meta.loc[history.columns])
    distances = np.linalg.norm(coords[:, None] - coords, axis=2)
    np.fill_diagonal(distances, np.inf)
    result = pd.DataFrame(np.nan, index=history.index, columns=history.columns)
    for station, distance in zip(history.columns, distances):
        order = np.argsort(distance, kind="stable")
        local = rates.iloc[:, order[distance[order] <= MAX_DISTANCE_KM]]
        keep = local.notna().cumsum(axis=1) <= K
        nearest = local.where(keep)
        result[station] = nearest.median(axis=1).where(nearest.count(axis=1) >= 3)
    return result
