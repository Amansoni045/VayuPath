"""Replay one combined feature set on November 2025 station episodes."""

import numpy as np
import pandas as pd

from .alert_filter import load_scores
from .atmosphere import CACHE
from .atmosphere_validation import predict, prepare
from .episodes import development_rows, event_metrics, neighbour_alerts, replay
from .unseen_validation import START, STOP
from .winter_weights import train
from ..sources import client

FOLDER = CACHE / "firms"
URL = "https://firms.modaps.eosdis.nasa.gov/data/country/viirs-snpp/2025/viirs-snpp_2025_India.csv"
DAY = pd.Timedelta(24, unit="h")


def archive():
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / "2025.csv"
    if not path.exists():
        with client() as session:
            response = session.get(URL, timeout=120)
            response.raise_for_status()
            if not response.content.startswith(b"latitude,longitude,"):
                raise ValueError("Expected a FIRMS CSV")
            path.write_bytes(response.content)
    return pd.read_csv(path, dtype={"acq_time": str})


def fire_counts(issue, fires):
    day = pd.to_datetime(fires.acq_date, utc=True)
    clock = fires.acq_time.astype(str).str.zfill(4)
    acquired = pd.to_datetime(fires.acq_date + clock, format="%Y-%m-%d%H%M", utc=True)
    if acquired.isna().any() or not fires.satellite.eq("N").all():
        raise ValueError("Expected dated Suomi NPP detections")
    regional = (fires.latitude.between(28.9, 32.6) & fires.longitude.between(73.8, 77.6)
                & fires.type.eq(0) & fires.confidence.isin(["n", "h"]))
    times = pd.DatetimeIndex(acquired[regional]).sort_values()
    end = issue - DAY
    start = end - DAY
    counts = times.searchsorted(end) - times.searchsorted(start)
    covered = start.dt.normalize().isin(day) & (end - pd.Timedelta(1, unit="ns")).dt.normalize().isin(day)
    return pd.Series(counts, index=issue.index, name="fires_24h").where(covered)


def run():
    test = development_rows(load_scores(["2025-11-03"]))
    if test.empty or test.issue.min() < START or test.target_end.max() >= STOP:
        raise ValueError("Unexpected evaluation dates")
    test["specific"] = test.neighbours
    rows, base, movement, layers = prepare(forward=False)
    keys = ["issue", "location_id"]
    indices = pd.MultiIndex.from_frame(rows[keys]).get_indexer(pd.MultiIndex.from_frame(test[keys]))
    if (indices < 0).any():
        raise ValueError("Missing station-hour")
    np.testing.assert_allclose(rows.actual.iloc[indices], test.actual)
    np.testing.assert_allclose(base.pm.iloc[indices], test.last_pm)
    extra = layers[["mixing_height"]].join(movement.upwind_pm)
    extra["fires_24h"] = fire_counts(rows.issue, archive())
    if extra.fires_24h.iloc[indices].isna().any():
        raise ValueError("Incomplete FIRMS coverage during evaluation")
    print(len(test), "test rows", extra.iloc[indices].describe(), flush=True)
    baseline = train(rows, base, START, 4)
    logits = baseline.predict(base.iloc[indices], raw_score=True)
    np.testing.assert_allclose(logits, test.logit, atol=1e-8)
    scores = predict("fires", rows, base.join(extra), test, indices, cutoff=START)
    pd.testing.assert_frame_equal(scores[keys], test[keys])
    results = {}
    for name, frame in [("neighbour_filtered", test), ("combined", scores)]:
        results[name] = event_metrics(replay(frame, neighbour_alerts(frame)))
    report = pd.DataFrame(results)
    report.to_csv(FOLDER / "episodes.csv")
    print(report.to_string())


if __name__ == "__main__":
    run()
