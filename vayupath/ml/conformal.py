from math import ceil

import numpy as np

from .spatial import BOUNDS

TARGET = 0.80
DISTANCE_SCALE_KM = 10.0


def distance_scale(frame):
    distance = frame["nearest_km"]
    if (distance < 0).any() or not np.isfinite(distance.dropna()).all():
        raise ValueError("Invalid distance to nearest reporting station")
    return 1 + distance / DISTANCE_SCALE_KM


def _scaled_bounds(frame, radius, scale):
    estimate = frame.estimate
    lower_spread = (estimate - frame.lower + radius) * scale
    upper_spread = (frame.upper - estimate + radius) * scale
    lower = (estimate - lower_spread).clip(lower=0)
    upper = estimate + upper_spread
    return lower, upper


def interval(frame, radius):
    if not np.isfinite(radius) or radius < 0:
        raise ValueError("Expected a nonnegative calibration radius")
    return _scaled_bounds(frame, radius, distance_scale(frame))


def calibration_radius(calibration, target=TARGET):
    if not 0 < target < 1:
        raise ValueError("Coverage target must lie between zero and one")
    rows = calibration.dropna(subset=BOUNDS + ["nearest_km", "actual"])
    if "horizon" in rows and rows.horizon.nunique() > 1:
        raise ValueError("Calibrate each forecast horizon separately")
    values = rows[BOUNDS + ["actual"]].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Invalid calibration targets or quantiles")
    if (np.diff(values[:, :len(BOUNDS)], axis=1) < 0).any():
        raise ValueError("Invalid calibration targets or quantiles")

    rank = ceil((len(rows) + 1) * target)
    if rank > len(rows):
        raise ValueError("Too few calibration examples for this coverage target")

    scale = distance_scale(rows)
    lower, upper = _scaled_bounds(rows, 0, scale)
    miss = np.maximum(lower - rows.actual, rows.actual - upper)
    scores = (miss.clip(lower=0) / scale).to_numpy()
    position = rank - 1
    return float(np.partition(scores, position)[position])


def interval_metrics(frame):
    rows = frame.dropna(subset=["actual", *BOUNDS, "nearest_km", "cal_lower", "cal_upper"])
    result = {"eligible": int(frame.actual.notna().sum()), "scored": len(rows)}
    variants = {
        "raw": (rows.lower, rows.upper),
        "distance": interval(rows, 0),
        "cal": (rows.cal_lower, rows.cal_upper),
    }
    for prefix, (lower, upper) in variants.items():
        result[f"{prefix}_coverage"] = rows.actual.between(lower, upper).mean()
        result[f"{prefix}_width"] = (upper - lower).mean()
    return result
