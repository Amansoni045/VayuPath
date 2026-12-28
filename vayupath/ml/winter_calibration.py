"""Calibrate 4x severe-onset scores on a prior chronological window."""

import numpy as np
import pandas as pd
from lightgbm import Booster
from scipy.special import expit
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .features import HOUR
from .winter_weights import DELAY, HIGH_PM, OUTPUT, periods, prepare, refine, score, train


def calibration_window(rows, inputs, start, stop):
    ready = rows.target_end + DELAY < stop
    return (rows.issue >= start) & ready & (inputs.pm < HIGH_PM)


def predict_period(frame, meta, weather, cutoff):
    rows, inputs, test, features, common = prepare(frame, meta, weather, cutoff)
    start = cutoff - 28 * 24 * HOUR
    early = train(rows, inputs, start, 4)
    mask = calibration_window(rows, inputs, start, cutoff)
    prior = inputs[mask].copy()
    prior["actual"] = rows.actual[mask]
    prior["logit"] = early.predict(inputs[mask], raw_score=True)
    prior["issue"] = rows.issue[mask]
    model = Booster(model_file=str(OUTPUT / f"{cutoff.date()}_weight4.txt"))
    test["logit"] = model.predict(features, raw_score=True, validate_features=True, num_threads=2)
    test["common"] = common
    for col in ["near", "growth", "near_growth", "regional_growth", "hour"]:
        test[col] = features[col].to_numpy()
    return prior, test


def calibration_inputs(rows):
    fields = rows.rename(columns={"last_pm": "pm", "region": "regional"})
    x = fields[["logit", "pm", "regional", "near", "growth", "near_growth", "regional_growth"]].copy()
    x["sin"] = np.sin(rows.hour * np.pi / 12)
    x["cos"] = np.cos(rows.hour * np.pi / 12)
    return x


def guarded(test, original, probability):
    weak = (test.hour.between(10, 16) & (test.region < 175)
            & (test.last_pm < 200) & (test.estimate < HIGH_PM))
    return original & ~(weak & (probability < 0.10))


def evaluate(prior, test, cutoff, output_name=None):
    if (pd.to_datetime(prior.issue, utc=True) + HOUR + DELAY >= cutoff).any():
        raise ValueError("Calibration includes unavailable labels")
    model = make_pipeline(SimpleImputer(), StandardScaler(), LogisticRegression())
    model.fit(calibration_inputs(prior), prior.actual >= HIGH_PM)
    calibrated = model.predict_proba(calibration_inputs(test))[:, 1]
    raw = expit(test.logit)
    original = refine(test.assign(risk=raw))
    warnings = guarded(test, original, calibrated)
    results = []
    for group, mask in [("matched", test.common), ("all", test.actual.notna())]:
        eligible = mask & (test.last_pm < HIGH_PM)
        actual = (test.actual[eligible] >= HIGH_PM).astype(float)
        for name, alerts, risk in [("raw", original, raw), ("guarded", warnings, calibrated)]:
            metrics = score(test[mask], alerts[mask], original[mask])
            brier = np.mean((risk[eligible] - actual)**2)
            results.append(dict(month=cutoff.date(), sample=group, method=name, brier=brier, **metrics))
    test.assign(calibrated=calibrated, original=original, guarded=warnings).to_csv(
        OUTPUT / f"{output_name or cutoff.date()}_calibrated.csv", index=False)
    return results


if __name__ == "__main__":
    results = []
    for period in periods():
        cutoff = period[-1]
        prior, test = predict_period(*period)
        results.extend(evaluate(prior, test, cutoff))
    report = pd.DataFrame(results)
    report.to_csv(OUTPUT / "calibration.csv", index=False)
    print(report.to_string(index=False))
