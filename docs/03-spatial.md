# Week 3 · PM2.5 between stations

The default predictor uses simple IDW. Each spatial fold also scores the previous residual interpolation and calibration on the same station-hours.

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
4. **Estimate between stations.** Average each of Q10, Q50 and Q90 using the same inverse-square distance weights for up to five stations. The median forecast is the point estimate. Keep nearest-station and regional-trend plus residual IDW as benchmarks. A cell stays blank if no valid forecast is within 20 km.
5. **Calibrate each horizon.** Use the raw upper forecast to flag elevated risk (at least 150 µg/m³). Within each risk level, group by nearest distance (up to 5, 5–10, over 10 km). Below 100 calibration examples, fall back to the broader risk group and then the whole fold. For a whole fold with fewer than 100 rows use the previous scalar radius rule.
6. **Adjust each side separately.** Divide the signed error on each side by its forecast spread, floored at 10 µg/m³. Learn the factor at rank `ceil((n+1) × p)` with p = 0.85 for the lower side and 0.95 for the upper side (0.98 for elevated risk). Clamp factors at zero. This allocates more protection to upper misses. The nominal coverage goals are 80% and 83% respectively under exchangeability. Actual readings ≥250 µg/m³ define the high-pollution evaluation subset only. These conditional results can fall below 80%, especially under seasonal shifts.
7. **Compare matched rows.** In spatial reports `mae` uses IDW and `residual_mae` uses the old method. Compare `old_coverage`, `old_width`, `old_high_coverage` with the corresponding `cal_` fields. The old pipeline applies the previous distance multiplier and radius to residual forecasts. The new one uses grouped calibration on IDW. This comparison measures their combined effect.

The separate station benchmark uses all locations with a temporal holdout. Its calibration profile is specific to monitored sites. The grid uses the all-station forecasts plus a pooled spatial correction from held-out calibration locations. The pooled correction is for the example map only. Each spatial test fold uses its own calibration group.

## Reproduce the backtests

Use the Week 2 environment and the local annual files. The default backtest plans 72 quantile fits across four horizons, five spatial folds and one all-station fit per horizon. No new API keys or packages are required.

```sh
.venv/bin/python -m unittest discover -s tests_ml -v
# First issue at midnight IST. Omit --test-start for the latest eligible week.
for start in 2026-02-08 2026-10-24 2026-11-07; do
    .venv/bin/python -m vayupath.ml.spatial_backtest --test-start "$start"
done
# Replace RUN_ID with the directory printed by the completed run.
.venv/bin/python -m vayupath.ml.grid data/history_12m/experiments/RUN_ID
```

Check the local MLflow experiment `vayupath-spatial` and the run folder.

- `stations.csv`, `config.json`, `radii.json` — station groups, time cutoffs and calibration corrections.
- `predictions.csv.gz` — matching station and hidden-site forecasts, labels, interval endpoints and fold-specific corrections.
- `summary.csv`, `folds.csv`, `distance.csv` — errors, high-PM errors, bounds and counts. Compare scored vs eligible rows before interpreting MAE. A missing score can mean there were no usable forecasts or no high-PM readings.
- `grid/grid_1h.json`, `grid_3h.json`, `grid_6h.json`, `grid_24h.json` — historical replay at the latest common issue with at least three forecasts per horizon. Each cell contains estimate, lower, upper and nearest distance. Cells over 20 km from the closest available station are null.

Grid spacing is approximately 1 km using a local projection. The 5 km blocks, risk threshold, distance bands and 20 km cutoff are starting choices to evaluate. Check coverage by distance, the effect of missing stations and whether residual interpolation beats plain IDW before using the grid for routing.

## Matched spatial results · 2026

Each row compares the previous residual + distance calibration with simple IDW + grouped calibration on identical hidden station, issue and horizon combinations. The three weeks differ from the original late-November spatial test. This is a retrospective check on the same annual dataset. Each week uses earlier observations for training and calibration. The pooled result weights each scored forecast equally.

| Issue dates (IST) | Scored issue hours / 168 | Forecasts | MAE, old → IDW | Coverage, old → grouped | High PM coverage, old → grouped | High PM count | Mean width, old → grouped |
|---|---:|---:|---:|---:|---:|---:|---:|
| Feb 8–14 | 136 | 19,263 | 45.40 → 45.39 | 82.80% → 82.49% | 29.67% → 59.68% | 873 | 171.48 → 219.64 |
| Oct 24–30 | 81 | 13,878 | 34.28 → 34.05 | 78.67% → 68.76% | 21.70% → 33.02% | 106 | 136.18 → 140.78 |
| Nov 7–13 | 161 | 28,797 | 72.42 → 72.08 | 85.78% → 79.85% | 67.69% → 84.45% | 7,217 | 270.48 → 307.52 |
| Pooled | 378 / 504 | 61,938 | 55.47 → 55.26 | 83.26% → 78.19% | 63.04% → 81.15% | 8,196 | 209.60 → 242.83 |

MAE and width are in µg/m³. A scored issue hour has at least one evaluable hidden forecast. November accounts for 88% of high-PM cases. The grouped intervals missed the 80% overall target despite being wider on average. In October 27.75% of scored observations fell below the lower bound. Preserve these results as a holdout comparison and evaluate any further tuning on different dates.

| Nearest distance | Scored | MAE, old → IDW | Coverage, old → grouped | Mean width, old → grouped |
|---|---:|---:|---:|---:|
| 0–2 km | 4,020 | 52.48 → 52.16 | 68.88% → 82.91% | 128.59 → 226.33 |
| 2–5 km | 24,375 | 54.24 → 54.15 | 78.42% → 76.61% | 180.76 → 252.29 |
| 5–10 km | 25,451 | 58.01 → 57.82 | 86.48% → 79.43% | 225.02 → 243.04 |
| 10–20 km | 8,092 | 52.66 → 52.10 | 94.87% → 76.69% | 288.23 → 221.85 |

MLflow run IDs in date order are `3ed0392c4b8c4e0a84d7873be81621c8`, `389725a7578a495b923b6b8e34c2e65a` and `78a0c5d9562147f7af57f5bf1117fa5b`.
