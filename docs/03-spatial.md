# Week 3 · PM2.5 between stations

**Status** — Code and synthetic tests prepared. No Week 3 fits, maps or measured coverage yet.

## Reading order

| File | Interview question |
| --- | --- |
| [spatial.py](../vayupath/ml/spatial.py) | Monitor ke bina kisi location par estimate kaise banega? |
| [conformal.py](../vayupath/ml/conformal.py) | 80% range ko kaise adjust aur verify karenge? |
| [station_forecasts.py](../vayupath/ml/station_forecasts.py) | Hidden station ka data training mein kaise rokoge? |
| [spatial_backtest.py](../vayupath/ml/spatial_backtest.py) | Calibration aur final test ko alag kyun rakhna hai? |
| [grid.py](../vayupath/ml/grid.py) | Map mein kaunse cells blank rehne chahiye? |
| [test_spatial.py](../tests_ml/test_spatial.py) | Hidden station ki readings badalne par uska estimate badla? |
| [test_conformal.py](../tests_ml/test_conformal.py) | Chhote calibration sample mein kaunsa rank choose karoge? |

## Follow one forecast

Imagine a 6-hour forecast at 09:00 IST. The target is the hourly mean ending at 15:00.

1. **Split stations.** Keep monitors in the same 5 km square together. Distribute squares across five groups. For each fold, reserve one group for testing and the next for calibration. Only the remaining three groups supply model inputs and training labels. Each station takes a turn as a hidden test site.
2. **Split time.** Fit on labels ready before a 28-day calibration period. Leave enough time for the 24-hour target, two hours of reporting delay and five hours of sensor screening. Evaluate the frozen models on a later seven-day period. Windows and delays use UTC. The spatial folds rotate locations over the same dates.
3. **Forecast at available stations.** Rebuild the Week 2 lags and neighbour averages after removing the hidden stations. Fit Q10, Q50 and Q90 LightGBM models per horizon. A station can supply a forecast even if its future reading is missing. Week 2 prediction CSVs already used the full network and would leak hidden-site information.
4. **Estimate between stations.** Fit a plane through the available median forecasts to represent the regional trend. A residual is the station forecast minus that trend at the station. Add the inverse-distance-squared average of up to five nearby residuals to the trend at the target. The residuals require no future observations. Bound estimates by the available station range. Compare against the nearest forecast and plain inverse distance weighting (IDW).
5. **Adjust uncertainty.** Interpolate the lower and upper spreads separately. The initial distance multiplier is `1 + nearest_km / 10`. Measure how far each calibration reading fell outside those bounds, divide by its multiplier and floor at zero. Use the sorted score at rank `ceil((n + 1) × 0.80)`, counting from one. Widen each side by that score times the target multiplier. The lower bound stops at zero. This conservative form of conformalized quantile regression only widens intervals.
6. **Check the result.** Compare raw, distance-adjusted and calibrated coverage and mean width on the same test observations. The 80% level is a target. Shared weather, changing seasons and correlated station-hours limit the usual exchangeability assumption. The spatial experiment measures transfer to hidden monitors, not accuracy on every street.

The separate station benchmark uses all locations with a temporal holdout. Its calibration radius is specific to monitored sites. The grid uses the all-station forecasts plus a pooled spatial correction from held-out calibration locations. The pooled correction is for the example map only. Each spatial test fold uses its own calibration group.

## Practical session later

Use the Week 2 environment and the local annual files. The default backtest plans 72 quantile fits across four horizons, five spatial folds and one all-station fit per horizon. No new API keys or packages are required.

```sh
.venv/bin/python -m unittest discover -s tests_ml -v
.venv/bin/python -m vayupath.ml.spatial_backtest
# Replace RUN_ID with the directory printed by the completed run.
.venv/bin/python -m vayupath.ml.grid data/history_12m/experiments/RUN_ID
```

Check the local MLflow experiment `vayupath-spatial` and the run folder.

- `stations.csv`, `config.json`, `radii.json` — station groups, time cutoffs and calibration corrections.
- `predictions.csv.gz` — matching station and hidden-site forecasts, labels, interval endpoints and fold-specific corrections.
- `summary.csv`, `folds.csv`, `distance.csv` — errors, high-PM errors, bounds and counts. Compare scored vs eligible rows before interpreting MAE. A missing score can mean there were no usable forecasts or no high-PM readings.
- `grid/grid_1h.json`, `grid_3h.json`, `grid_6h.json`, `grid_24h.json` — historical replay at the latest common issue with at least three forecasts per horizon. Each cell contains estimate, lower, upper and nearest distance. Cells over 20 km from the closest available station are null.

Grid spacing is approximately 1 km using a local projection. The 5 km blocks, 10 km uncertainty scale and 20 km cutoff are starting choices to evaluate. Check coverage by distance, the effect of missing stations and whether residual interpolation beats plain IDW before using the grid for routing.
