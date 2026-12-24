"""Split conformal calibration of lower and upper PM2.5 quantiles."""

from math import ceil

import numpy as np

from .spatial import BOUNDS

TARGET = 0.80
DISTANCE_SCALE_KM = 10.0


def distance_scale(frame):
    """Known stations use distance zero. Inflate the spatial spread with distance."""
    distance = frame["nearest_km"]
    if (distance < 0).any() or not np.isfinite(distance.dropna()).all():
        raise ValueError("Invalid distance to nearest reporting station")
    return 1 + distance / DISTANCE_SCALE_KM


def interval(frame, radius):
    """Use the same distance adjustment for calibration, evaluation and map cells."""
    if not np.isfinite(radius) or radius < 0:
        raise ValueError("Expected a nonnegative calibration radius")
    scale = distance_scale(frame)
    centre = frame.estimate
    low = centre - (centre - frame.lower + radius) * scale
    high = centre + (frame.upper - centre + radius) * scale
    return low.clip(lower=0), high


def calibration_radius(calibration, target=TARGET):
    """Fit a conservative, widening-only CQR correction for ONE horizon."""
    if not 0 < target < 1:
        raise ValueError("Coverage target must lie between zero and one")
    rows = calibration.dropna(subset=BOUNDS + ["nearest_km", "actual"])
    if "horizon" in rows and rows.horizon.nunique() > 1:
        raise ValueError("Calibrate each forecast horizon separately")
    values = rows[BOUNDS + ["actual"]].to_numpy(dtype=float)
    if (not np.isfinite(values).all() or (values < 0).any()
            or (np.diff(values[:, :3], axis=1) < 0).any()):
        raise ValueError("Invalid calibration targets or quantiles")
    rank = ceil((len(rows) + 1) * target)
    if rank > len(rows):
        raise ValueError("Too few calibration examples for this coverage target")
    low, high = interval(rows, 0)
    miss = np.maximum(low - rows.actual, rows.actual - high)
    scores = (miss.clip(lower=0) / distance_scale(rows)).to_numpy()
    return float(np.partition(scores, rank - 1)[rank - 1])


def interval_metrics(frame):
    """Compare raw and calibrated intervals on identical, scorable readings."""
    rows = frame.dropna(subset=["actual", *BOUNDS, "nearest_km", "cal_lower", "cal_upper"])
    result = {"eligible": int(frame.actual.notna().sum()), "scored": len(rows)}
    variants = {
        "raw": (rows.lower, rows.upper),
        "distance": interval(rows, 0),
        "cal": (rows.cal_lower, rows.cal_upper),
    }
    for prefix, (lo, hi) in variants.items():
        result[prefix + "_coverage"] = rows.actual.between(lo, hi).mean()
        result[prefix + "_width"] = (hi - lo).mean()
    return result
