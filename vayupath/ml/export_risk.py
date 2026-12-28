"""Package the January 2026 severe onset model without shipping station data."""

import json
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .evaluation import HIGH_PM
from .risk_features import calibration_inputs


def fit_calibration(prior):
    model = make_pipeline(SimpleImputer(), StandardScaler(), LogisticRegression())
    model.fit(calibration_inputs(prior), prior.actual >= HIGH_PM)
    fill, scale, regression = model
    weights = regression.coef_[0] / scale.scale_
    settings = dict(fill=fill.statistics_.tolist(), weights=weights.tolist(),
                    intercept=float(regression.intercept_[0] - scale.mean_ @ weights))
    return settings


def export():
    source = Path("data/winter_weights")
    output = Path(__file__).parent
    prior = pd.read_csv(source / "2026-01-01_prior.csv")
    settings = fit_calibration(prior)
    for month in ("10", "11"):
        saved = pd.read_csv(source / f"2026-{month}_forward_calibrated.csv")
        x = calibration_inputs(saved).fillna(dict(zip(calibration_inputs(saved).columns, settings["fill"])))
        probability = 1 / (1 + np.exp(-(x @ settings["weights"] + settings["intercept"])))
        np.testing.assert_allclose(probability, saved.calibrated, atol=1e-8)
        print(month, len(saved), "probabilities matched")
    (output / "risk_calibration.json").write_text(json.dumps(settings, indent=2) + "\n")
    copyfile(source / "2026-01-01_weight4.txt", output / "risk_model.txt")


if __name__ == "__main__":
    export()
