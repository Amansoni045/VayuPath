"""Replay the January 4x classifier and fixed calibration on October and November."""

import numpy as np
import pandas as pd
from lightgbm import Booster

from .unseen_validation import archive
from .winter_calibration import evaluate
from .winter_weights import JANUARY, OUTPUT, ROOT, load_air, load_weather, prepare

START = pd.Timestamp("2026-10-01", tz="UTC")
STOP = pd.Timestamp("2026-12-01", tz="UTC")


def forward_scores():
    frame, meta, weather = archive(extended=True)
    extra, sites = load_air(ROOT)
    frame = pd.concat([frame, extra[extra.end < STOP]], ignore_index=True)
    weather = pd.concat([weather, load_weather(ROOT)])
    weather = weather[~weather.index.duplicated(keep="last")]
    _, _, test, features, common = prepare(frame, meta.combine_first(sites), weather, JANUARY, STOP)
    model = Booster(model_file=str(OUTPUT / "2026-01-01_weight4.txt"))
    test["logit"] = model.predict(features, raw_score=True, validate_features=True, num_threads=2)
    test["common"] = common
    for col in ["near", "growth", "near_growth", "regional_growth", "hour"]:
        test[col] = features[col].to_numpy()
    keys = ["issue", "location_id"]
    saved = pd.read_csv(OUTPUT / "2026-01-01_scores.csv", parse_dates=["issue"]).set_index(keys)
    replay = test[test.issue < "2026-02-01"].set_index(keys).reindex(saved.index)
    for col in ["estimate", "upper", "logit"]:
        np.testing.assert_allclose(replay[col], saved[col], atol=1e-8)
    return test[test.issue.between(START, STOP, inclusive="left")].copy()


def run():
    test = forward_scores()
    prior = pd.read_csv(OUTPUT / "2026-01-01_prior.csv", parse_dates=["issue"])
    if test.empty or test.duplicated(["issue", "location_id"]).any():
        raise ValueError("Expected unique forward station-hours")
    results = []
    for month, sample in test.groupby(test.issue.dt.strftime("%Y-%m")):
        scores = evaluate(prior, sample, JANUARY, output_name=month + "_forward")
        results.extend(dict(row, month=month) for row in scores)
    report = pd.DataFrame(results)
    report.to_csv(OUTPUT / "forward_results.csv", index=False)
    print(report.to_string(index=False))


if __name__ == "__main__":
    run()
