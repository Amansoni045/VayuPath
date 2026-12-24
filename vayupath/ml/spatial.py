"""Delhi NCR geometry and interpolation of same-issue station forecasts."""

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

# Local equirectangular coordinates. All distances below are approximate km.
KM_PER_DEGREE = np.array([111.195 * np.cos(np.radians(28.5)), 111.195])
ORIGIN = np.array([77.0, 28.5])  # longitude, latitude
MAX_DISTANCE_KM = 20.0
BLOCK_KM = 5.0
K = 5
BOUNDS = ["lower", "estimate", "upper"]


def xy(stations):
    coordinates = stations[["longitude", "latitude"]].to_numpy(dtype=float)
    if not np.isfinite(coordinates).all():
        raise ValueError("Missing station coordinates")
    return (coordinates - ORIGIN) * KM_PER_DEGREE


def station_groups(meta, folds=5):
    """Keep all monitors in the same 5 km tile together, including co-located IDs."""
    tiles = np.floor(xy(meta) / BLOCK_KM).astype(int)
    _, blocks = np.unique(tiles, axis=0, return_inverse=True)
    blocks = blocks.ravel()
    if not meta.index.is_unique or not 3 <= folds <= len(np.unique(blocks)):
        raise ValueError("Need unique stations and at least one distinct tile per fold")
    groups = pd.Series(-1, index=meta.index, name="group")
    for fold, (_, held) in enumerate(GroupKFold(folds).split(tiles, groups=blocks)):
        groups.iloc[held] = fold
    return groups.astype(int)


def interpolate(sites, forecasts, targets):
    """One issue and horizon. Inputs are xy in km and [lower, median, upper]."""
    sites, forecasts, targets = (np.asarray(a, dtype=float) for a in (sites, forecasts, targets))
    if (sites.shape != (len(sites), 2) or targets.shape != (len(targets), 2)
            or forecasts.shape != (len(sites), 3)):
        raise ValueError("Expected two coordinates and three forecast values per site")
    if not np.isfinite(sites).all() or not np.isfinite(targets).all():
        raise ValueError("Non-finite coordinates")
    valid = np.isfinite(forecasts).all(axis=1)
    sites, forecasts = sites[valid], forecasts[valid]
    columns = BOUNDS + ["nearest_km", "nearest", "idw"]
    if not len(sites):
        return pd.DataFrame(np.nan, index=range(len(targets)), columns=columns)
    if (forecasts < 0).any() or (np.diff(forecasts, axis=1) < 0).any():
        raise ValueError("Expected nonnegative ordered forecast bounds")

    distances = np.linalg.norm(targets[:, None] - sites, axis=2)
    indices = distances.argsort(axis=1, kind="stable")[:, :K]
    km = np.take_along_axis(distances, indices, axis=1)
    exact = km == 0
    weights = 1 / np.maximum(km, 0.001) ** 2
    weights = np.where(exact.any(axis=1, keepdims=True), exact, weights)
    weights /= weights.sum(axis=1, keepdims=True)

    def weighted(values):
        return (weights * values[indices]).sum(axis=1)

    lower, median, upper = forecasts.T
    # Fit a broad geographic trend to the available *forecasts*. Future PM2.5
    # observations never enter this calculation. Interpolate local departures.
    design = np.column_stack([np.ones(len(sites)), sites])
    coef, _, rank, _ = np.linalg.lstsq(design, median, rcond=None)
    if rank < 3:
        coef = np.array([median.mean(), 0.0, 0.0])
    residual = median - design @ coef
    trend = coef[0] + targets @ coef[1:]
    estimate = (trend + weighted(residual)).clip(median.min(), median.max())
    result = pd.DataFrame({
        "lower": np.maximum(0, estimate - weighted(median - lower)),
        "estimate": estimate,
        "upper": estimate + weighted(upper - median),
        "nearest_km": km[:, 0],
        "nearest": median[indices[:, 0]],
        "idw": weighted(median),
    })
    # Preserve the distance for coverage reporting even when we abstain.
    result.loc[result.nearest_km > MAX_DISTANCE_KM, BOUNDS + ["nearest", "idw"]] = np.nan
    return result
