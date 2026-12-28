import numpy as np
import pandas as pd

from .features import neighbour_mean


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
