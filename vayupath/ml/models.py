"""Direct models, fitted independently on each horizon and training fold."""

from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 42


def baselines(info):
    """The last available value and the most recent eligible same-hour daily lag."""
    return info[["persistence", "seasonal_naive"]].copy()


def ridge():
    # Fit all transformations inside the training window only.
    return make_pipeline(
        SimpleImputer(strategy="median", add_indicator=True),
        StandardScaler(),
        Ridge(alpha=10.0),
    )


def quantile(alpha):
    from lightgbm import LGBMRegressor

    return LGBMRegressor(
        objective="quantile", alpha=alpha, n_estimators=150,
        learning_rate=0.05, num_leaves=31, min_child_samples=60,
        n_jobs=2, random_state=SEED, verbosity=-1,
    )


def predict_fold(x_train, y_train, x_test, info_test):
    """LightGBM handles missing features directly. Targets are never imputed."""
    predictions = baselines(info_test)
    predictions["ridge"] = ridge().fit(x_train, y_train).predict(x_test).clip(min=0)
    for level, name in [(0.1, "q10"), (0.5, "lightgbm"), (0.9, "q90")]:
        model = quantile(level).fit(x_train, y_train)
        predictions[name] = model.predict(x_test).clip(min=0)
    return predictions
