# Week 2 · Forecasting at monitoring stations

## Read in this order

| File | Interview question |
| --- | --- |
| [weather.py](../vayupath/ml/weather.py) | Prediction ke waqt kaunsa weather forecast available tha? |
| [features.py](../vayupath/ml/features.py) | Missing hour hone par 24-hour lag kaise correct rakhenge? |
| [models.py](../vayupath/ml/models.py) | Persistence ko beat karna kyun important hai? |
| [evaluation.py](../vayupath/ml/evaluation.py) | Train aur test ke beech gap kyun chahiye? |
| [backtest.py](../vayupath/ml/backtest.py) | Same experiment repeat aur compare kaise karenge? |
| [seasonal.py](../vayupath/ml/seasonal.py) | Winter, summer aur monsoon mein weather aur neighbours ka effect kaise compare karenge? |
| [test_forecasting.py](../tests_ml/test_forecasting.py) | Future reading badalne par past features change toh nahi ho rahe? |
| [test_seasonal.py](../tests_ml/test_seasonal.py) | Har target hour sahi month mein exactly ek baar count hua? |
| [requirements-ml.txt](../requirements-ml.txt) | Hourly collector mein ML packages install kyun nahi karte? |

## Walk through one prediction

Suppose the issue time is 09:00 IST and the horizon is 3 hours.

- **Target** — Predict the average PM2.5 for 11:00–12:00 IST at one station. The target is indexed by the end of the interval.
- **Availability assumption** — The archive has no original arrival times. With the initial two-hour delay, the latest eligible reading covers 06:00–07:00. If missing, persistence can use the reading ending at 06:00. If both are missing we abstain. Test other delays before drawing conclusions.
- **Seasonal naive** — Use yesterday's reading ending at 12:00 if available. For +24h the previous day's matching reading ends at issue time and is still delayed. The baseline therefore looks back two days from the target. Missing exact seasonal lags are left missing.
- **Weather** — Match the forecast valid at the target interval midpoint, 11:30 IST or 06:00 UTC. [Open-Meteo Previous Runs](https://open-meteo.com/en/docs/previous-runs-api) supplies archived forecasts at fixed lead times. Use day 1 for +1, +3 and +6, day 2 for +24. These older forecasts approximate information available at issue time. Verify equivalence against saved live forecasts before deployment.
- **Neighbours** — Use the five closest other monitors with weights proportional to inverse distance, floored at 1 km. Missing neighbours get no weight. The registry is a current snapshot and may miss relocated or retired stations.

## Leakage checks

The PM grid has a row for every elapsed hour, including gaps. A one-row shift therefore means one hour. PM lags are relative to the release cutoff. Neither input nor label gaps are filled with future values.

Week 1 marks all six hours of a repeated sequence retrospectively. At hour one, we could not know that the next five values would be identical. Inputs therefore recompute this flag using only trailing history. Labels use the original unflagged observations. Training excludes labels whose end time plus reporting delay plus five screening hours reaches the test window. Final archive revisions remain a limitation.

Train-only median imputation, missing indicators and scaling live inside the Ridge pipeline. LightGBM handles missing predictors. Each horizon and fold gets new estimators. Report coverage alongside error because dropping flagged targets and stale inputs can underrepresent difficult periods, especially overnight.

## How to interpret an experiment

The default is an expanding training window and four consecutive one-week tests near the end of the annual dataset. A fold trains once, then issues hourly forecasts using the observations released by each new issue time. This evaluates repeated hourly decisions. Four weeks cannot establish performance across seasons. Use more folds for a longer evaluation.

- **MAE and RMSE** measure errors in µg/m³. Positive bias means overprediction.
- **Skill** is 100 × (1 − model MAE / persistence MAE) on matching rows. A negative result means persistence won. A zero denominator yields an undefined score. Check sample counts, especially for seasonal naive.
- **High MAE** uses observed concentrations at or above 250 µg/m³. This is an exploratory subset. An empty subset has no score.
- **Intervals** come from three independent LightGBM quantile models. Use the fitted median for the point forecast. Report crossing frequency before sorting the triplets for interval scoring. Compare empirical coverage and width with the nominal 80% target. Conformal calibration and station holdouts belong to Week 3.
- **Experiment tracking** uses local MLflow with SQLite. Each run writes configuration, fold scores, a pooled summary and compressed row-level predictions under `data/history_12m/experiments/<run_id>/`. Compare the same folds with weather or neighbours removed. This experiment does not promote or deploy a model.

## Seasonal comparison

December supplies the initial training history. The monthly backtest assigns an hour to the UTC month when the target interval starts. It pools January–February as winter, March–May as summer and June–September as monsoon. The EDA notebook includes December in winter and calls March–May pre-monsoon.

Compare the three variants on the same horizon, season and test rows. A higher MAE after removing a feature group suggests that group helped on those rows.

## Running locally

Review the files before using these commands. Work from the repository root in the project environment. The historical weather cache is separate from both Neon and the PM2.5 archive.

```sh
python -m pip install -r requirements-ml.txt
python -m unittest discover -s tests_ml -v
python -m vayupath.ml.weather
python -m vayupath.ml.backtest --folds 4
python -m vayupath.ml.backtest --folds 4 --no-weather
python -m vayupath.ml.backtest --folds 4 --no-neighbours
python -m vayupath.ml.seasonal --year 2026 --variant full
python -m vayupath.ml.seasonal --year 2026 --variant no_weather
python -m vayupath.ml.seasonal --year 2026 --variant no_neighbours
```

A no-weather run can use the existing PM files alone. Other runs require a complete local weather cache. The downloader also requests the day after the UTC range to cover intervals crossing the last midnight. The first practical session should verify units, timezone alignment and one cached response before interpreting scores.

The current dataset covers PM2.5. PM10, wind-selected neighbours and road or land-use features remain future experiments. Do not claim model improvements until backtests have actually run.
