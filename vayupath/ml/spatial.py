import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

ORIGIN = np.array([77.0, 28.5])
KM_PER_DEGREE = np.array([111.195 * np.cos(np.radians(ORIGIN[1])), 111.195])
MAX_DISTANCE_KM = 20.0
BLOCK_KM = 5.0
K = 5
LOCAL_KM = 10.0
BOUNDS = ["lower", "estimate", "upper"]


def xy(stations):
    coordinates = stations[["longitude", "latitude"]].to_numpy(dtype=float)
    if not np.isfinite(coordinates).all():
        raise ValueError("Missing station coordinates")
    return (coordinates - ORIGIN) * KM_PER_DEGREE


def station_groups(meta, folds=5):
    tiles = np.floor(xy(meta) / BLOCK_KM).astype(int)
    unique_tiles, tile_ids = np.unique(tiles, axis=0, return_inverse=True)
    if not meta.index.is_unique or not 3 <= folds <= len(unique_tiles):
        raise ValueError("Need unique stations and at least one distinct tile per fold")

    groups = pd.Series(-1, index=meta.index, name="group")
    splits = GroupKFold(folds).split(tiles, groups=tile_ids.ravel())
    for fold, (_, held_out) in enumerate(splits):
        groups.iloc[held_out] = fold
    return groups


def _neighbour_weights(sites, targets):
    distances = np.linalg.norm(targets[:, None] - sites, axis=2)
    nearest = distances.argsort(axis=1, kind="stable")[:, :K]
    distances_km = np.take_along_axis(distances, nearest, axis=1)

    weights = 1 / np.maximum(distances_km, 0.001) ** 2
    exact_matches = distances_km == 0
    has_match = exact_matches.any(axis=1)
    weights[has_match] = exact_matches[has_match]
    weights /= weights.sum(axis=1, keepdims=True)
    return nearest, distances_km, weights


def _regional_trend(sites, targets, median):
    design = np.column_stack([np.ones(len(sites)), sites])
    coefficients, _, rank, _ = np.linalg.lstsq(design, median, rcond=None)
    if rank < 3:
        coefficients = np.array([median.mean(), 0.0, 0.0])

    station_trend = design @ coefficients
    target_trend = coefficients[0] + targets @ coefficients[1:]
    return station_trend, target_trend


def interpolate(sites, forecasts, targets):
    sites = np.asarray(sites, dtype=float)
    targets = np.asarray(targets, dtype=float)
    forecasts = np.asarray(forecasts, dtype=float)
    if (
        sites.shape != (len(sites), 2)
        or targets.shape != (len(targets), 2)
        or forecasts.shape != (len(sites), len(BOUNDS))
    ):
        raise ValueError("Expected two coordinates and three forecast values per site")
    if not np.isfinite(sites).all() or not np.isfinite(targets).all():
        raise ValueError("Non-finite coordinates")

    valid = np.isfinite(forecasts).all(axis=1)
    sites = sites[valid]
    forecasts = forecasts[valid]
    if len(sites) == 0:
        columns = BOUNDS + ["nearest_km", "nearby_upper", "nearest", "residual", "residual_lower", "residual_upper"]
        return pd.DataFrame(np.nan, index=range(len(targets)), columns=columns)
    if (forecasts < 0).any() or (np.diff(forecasts, axis=1) < 0).any():
        raise ValueError("Expected nonnegative ordered forecast bounds")

    nearest, distances_km, weights = _neighbour_weights(sites, targets)

    def weighted_mean(values):
        return (weights * values[nearest]).sum(axis=1)

    lower, median, upper = forecasts.T
    local_upper = np.where(distances_km <= LOCAL_KM, upper[nearest], np.nan)
    station_trend, target_trend = _regional_trend(sites, targets, median)
    residuals = median - station_trend
    residual = (target_trend + weighted_mean(residuals)).clip(median.min(), median.max())

    result = pd.DataFrame({
        "lower": weighted_mean(lower),
        "estimate": weighted_mean(median),
        "upper": weighted_mean(upper),
        "nearest_km": distances_km[:, 0],
        "nearby_upper": np.fmax.reduce(local_upper, axis=1),
        "nearest": median[nearest[:, 0]],
        "residual": residual,
        "residual_lower": np.maximum(0, residual - weighted_mean(median - lower)),
        "residual_upper": residual + weighted_mean(upper - median),
    })
    too_far = result.nearest_km > MAX_DISTANCE_KM
    result.loc[too_far, result.columns != "nearest_km"] = np.nan
    return result
