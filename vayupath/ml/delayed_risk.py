"""Train and chronologically evaluate a separate two-hour reporting delay model."""

import json
from pathlib import Path

import numpy as np
from scipy.special import expit

from .atmosphere_validation import replay_inputs
from .export_risk import fit_calibration
from .risk_features import calibration_inputs, signals
from .unseen_validation import risk_inputs
from .winter_calibration import calibration_window
from .winter_validation import START, STOP
from .winter_weights import HIGH_PM, JANUARY, train


def run():
    rows, base, history, meta, _ = replay_inputs(validation_start=JANUARY)
    context = signals(history, meta)
    delayed = risk_inputs(rows, base, context, 2)
    model = train(rows, delayed, JANUARY, 4)
    mask = calibration_window(rows, delayed, JANUARY, START) & delayed.regional.notna()
    prior = delayed[mask].copy()
    prior["logit"] = model.predict(prior, raw_score=True)
    prior["actual"] = rows.actual[mask]
    params = fit_calibration(prior)
    test = (rows.issue >= START) & (rows.target_end < STOP)
    eligible = test & (delayed.pm < HIGH_PM) & delayed.regional.notna()
    features = delayed[eligible]
    logits = model.predict(features, raw_score=True)
    x = calibration_inputs(features.assign(logit=logits))
    x = x.fillna(dict(zip(x.columns, params["fill"])))
    p = expit(x @ params["weights"] + params["intercept"])
    y = (rows.actual[eligible] >= HIGH_PM).astype(float)
    baseline = prior.actual.ge(HIGH_PM).mean()
    fresh = risk_inputs(rows, base, context, 1).loc[eligible]
    for label, group in [("all", y.index), ("missing fresh", y.index[fresh.pm.isna()]),
                         *y.groupby(rows.issue.dt.month).groups.items()]:
        actual, prob = y.loc[group], p.loc[group]
        print(label, len(group), "observed", actual.mean(), "predicted", prob.mean(),
              "Brier", ((actual-prob)**2).mean(), "prior", ((actual-baseline)**2).mean(),
              "constant", actual.var(ddof=0))
    if not np.isfinite(p).all() or ((p-y)**2).mean() >= y.var(ddof=0):
        raise ValueError("No skill over constant probability")
    folder = Path(__file__).parent
    model.booster_.save_model(str(folder / "risk_model_2h.txt"))
    (folder / "risk_calibration_2h.json").write_text(json.dumps(params, indent=2) + "\n")


if __name__ == "__main__":
    run()
