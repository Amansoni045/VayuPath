from math import ceil

import numpy as np

from .evaluation import HIGH_PM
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


def _valid_rows(calibration):
    rows = calibration.dropna(subset=BOUNDS + ["nearest_km", "actual"])
    if "horizon" in rows and rows.horizon.nunique() > 1:
        raise ValueError("Calibrate each forecast horizon separately")
    values = rows[BOUNDS + ["actual"]].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Invalid calibration targets or quantiles")
    if (np.diff(values[:, :len(BOUNDS)], axis=1) < 0).any():
        raise ValueError("Invalid calibration targets or quantiles")

    distance_scale(rows)
    return rows


def calibration_radius(calibration, target=TARGET):
    if not 0 < target < 1:
        raise ValueError("Coverage target must lie between zero and one")
    rows = _valid_rows(calibration)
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


RISK_UPPER = 150.0
MIN_GROUP = 100
MIN_SPREAD = 10.0
PREVIOUS_METHOD = "idw_grouped_v1"
CALIBRATION_METHOD = "idw_grouped_v2"
LOWER_QUANTILE = 0.92
UPPER_QUANTILE = 0.92
ELEVATED_UPPER_QUANTILE = 0.94


def _groups(rows):
    risk = rows.upper.ge(RISK_UPPER).map({True: "elevated", False: "normal"})
    band = np.select([rows.nearest_km <= 5, rows.nearest_km <= 10], ["near", "mid"], "far")
    return risk, risk + "_" + band


def _spreads(rows, method):
    lower = (rows.estimate - rows.lower).clip(lower=MIN_SPREAD)
    upper = (rows.upper - rows.estimate).clip(lower=MIN_SPREAD)
    if method == CALIBRATION_METHOD:
        return np.sqrt(lower), np.sqrt(upper)
    if method != PREVIOUS_METHOD:
        raise ValueError("Unsupported calibration method")
    return lower, upper


def _factor(scores, probability):
    rank = ceil((len(scores) + 1) * probability)
    return max(0.0, float(np.partition(scores, rank - 1)[rank - 1]))


def fit_intervals(calibration, method=CALIBRATION_METHOD):
    rows = _valid_rows(calibration)
    if len(rows) < MIN_GROUP:
        return {"method": method, "fallback": calibration_radius(rows)}

    risk, groups = _groups(rows)
    factors = {}
    for name, sample in [("all", rows), *rows.groupby(risk), *rows.groupby(groups)]:
        if len(sample) < MIN_GROUP:
            continue
        lower, upper = _spreads(sample, method)
        error = sample.actual - sample.estimate
        elevated = name.startswith("elevated")
        lower_probability = LOWER_QUANTILE
        upper_probability = ELEVATED_UPPER_QUANTILE if elevated else UPPER_QUANTILE
        if method == PREVIOUS_METHOD:
            lower_probability = 0.85
            upper_probability = 0.98 if elevated else 0.95
        factors[name] = [
            _factor(-error / lower, lower_probability),
            _factor(error / upper, upper_probability),
        ]
    return {"method": method, "factors": factors}


def calibrated_interval(rows, profile):
    if "fallback" in profile:
        return interval(rows, profile["fallback"])

    risk, groups = _groups(rows)
    factors = profile["factors"]
    selected = [factors.get(group, factors.get(level, factors["all"]))
                for level, group in zip(risk, groups)]
    low_factor, high_factor = np.asarray(selected).reshape(-1, 2).T
    lower, upper = _spreads(rows, profile.get("method", PREVIOUS_METHOD))
    return (rows.estimate - lower * low_factor).clip(lower=0), rows.estimate + upper * high_factor


SEVERE_QUANTILE = 0.90
MIN_SEVERE = 30
TAIL_QUANTILE = 0.98


def severe_risk(rows):
    risk = rows.upper.ge(RISK_UPPER)
    if "nearby_upper" in rows:
        risk |= rows.nearby_upper.ge(HIGH_PM)
    return risk & rows.estimate.notna()


def fit_severe(calibration):
    rows = _valid_rows(calibration)
    flagged = rows.loc[severe_risk(rows)]
    severe = flagged.loc[flagged.actual >= HIGH_PM]
    if len(severe) >= MIN_SEVERE:
        excess = severe.actual - severe.upper.clip(lower=HIGH_PM)
        return {"source": "severe", "n": len(severe), "margin": _factor(excess, SEVERE_QUANTILE)}
    if len(flagged) >= MIN_GROUP:
        excess = flagged.actual - flagged.upper
        return {"source": "tail", "n": len(flagged), "margin": _factor(excess, TAIL_QUANTILE)}
    return {"source": "none", "n": len(flagged), "margin": 0.0}


def severe_upper(rows, base_upper, profile):
    if profile["source"] == "none":
        return base_upper.copy()
    anchor = rows.upper
    if profile["source"] == "severe":
        anchor = anchor.clip(lower=HIGH_PM)
    candidate = anchor + profile["margin"]
    return base_upper.where(~severe_risk(rows), np.maximum(base_upper, candidate))
