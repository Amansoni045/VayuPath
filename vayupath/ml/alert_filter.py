"""Frozen station warning policy used for live accuracy tracking."""

import pandas as pd

from .evaluation import HIGH_PM


def warnings(rows, use_region=True, use_nearby=True, extra_threshold=0):
    signals = []
    if use_region:
        signals.append(rows.regional / 5)
    if use_nearby:
        signals.append(rows.nearby / 10)
    threshold = pd.Series(HIGH_PM, index=rows.index)
    if signals:
        rates = pd.concat(signals, axis=1)
        threshold[(rates >= 1).all(axis=1)] -= 10
        threshold[(rates <= -1).all(axis=1)] += 10
    return (rows.last_pm >= HIGH_PM) | (rows.estimate >= HIGH_PM) | (rows.upper >= threshold + extra_threshold)


def refine(rows):
    direct = (rows.last_pm >= HIGH_PM) | (rows.estimate >= HIGH_PM)
    keep = (rows.risk >= 0.15) | (rows.region >= 175) | rows.region.isna() | rows.risk.isna()
    return direct | (rows.specific & keep) | (rows.risk >= 0.30)


def guarded(test, original, probability):
    weak = (test.hour.between(10, 16) & (test.region < 175)
            & (test.last_pm < 200) & (test.estimate < HIGH_PM))
    return original & ~(weak & (probability < 0.10))


def range_alerts(rows):
    return (rows.guarded & rows.specific & (rows.last_pm < HIGH_PM)
            & (rows.estimate < HIGH_PM))


def filter_alerts(rows, default, daytime):
    threshold = pd.Series(default, index=rows.index, dtype=float)
    threshold.loc[rows.hour.between(10, 16)] = daytime
    return rows.guarded & ~(range_alerts(rows) & (rows.calibrated < threshold))
