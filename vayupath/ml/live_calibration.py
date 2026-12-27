"""Calibrate live station intervals by input source and forecast horizon."""

import json
from math import ceil
from pathlib import Path

import numpy as np

from .conformal import TARGET, MIN_SPREAD

PROFILE = Path(__file__).with_name("live_intervals.json")


def spread(bounds):
    return np.sqrt(np.maximum(bounds[:, 2] - bounds[:, 0], MIN_SPREAD))


def fit_radius(bounds, actual):
    errors = np.abs(np.asarray(actual) - bounds[:, 1]) / spread(bounds)
    rank = ceil((len(errors) + 1) * TARGET)
    if rank > len(errors) or not np.isfinite(errors).all():
        raise ValueError("Not enough valid calibration scores")
    return float(np.partition(errors, rank - 1)[rank - 1])


def apply_radius(bounds, radius, preserve=False):
    margin = spread(bounds) * radius
    median = bounds[:, 1]
    lower = (median - margin).clip(min=0)
    upper = median + margin
    # The sparse CPCB correction only fits a median. Retain its original bounds too.
    lower = np.where(preserve, np.minimum(lower, bounds[:, 0]), lower)
    upper = np.where(preserve, np.maximum(upper, bounds[:, 2]), upper)
    return np.column_stack([lower, median, upper])


def calibrate(bounds, sites, horizon):
    radii = json.loads(PROFILE.read_text())[str(horizon)]
    radius = np.full(len(sites), radii["weather"], dtype=float)
    cpcb = sites.last_pm.isna() & sites.cpcb_avg.between(0, 500) & ("cpcb" in radii)
    if cpcb.any():
        radius[cpcb] = radii["cpcb"]
    radius[sites.last_pm.notna()] = radii["openaq"]
    return apply_radius(bounds, radius, preserve=cpcb)
