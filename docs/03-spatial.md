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
6. **Adjust each side separately.** For each side, floor the raw half-width at 10 µg/m³ and take its square root. Divide the outward error by this scale. Estimate a factor from the sorted scores at rank `ceil((n + 1) × p)` and multiply it by the same scale at prediction time. Clamp the factor and final lower endpoint at zero. At a fixed factor, a fourfold change in raw spread doubles the correction. This limits how strongly a single wide forecast affects the final interval.
7. **Compare matched rows.** The grouped v1 baseline (`previous_`) uses the full half-width and probabilities 0.85 below and 0.95 above, rising to 0.98 above for elevated risk. Grouped v2 (`cal_`) uses 0.92 on each side and 0.94 above for elevated risk. The tail budgets imply nominal 84% and 86% coverage under exchangeability. The extra margin over the 80% empirical goal allows for shifts like those seen in October. Neither temporal dependence nor transfer to hidden sites guarantees that margin. Only evaluation uses an actual reading ≥250 µg/m³ to identify high PM.
8. **Check sharpness.** For an 80% interval, the interval score is its width plus ten times the distance of the observation outside the interval (zero inside). Lower is better. Report coverage and width separately too. The `old_` fields retain the original trend-plus-residual baseline with a distance multiplier. Both grouped methods share the same simple IDW forecast, so calibration changes leave point MAE unchanged.

The separate station benchmark uses all locations with a temporal holdout. Its calibration profile is specific to monitored sites. The grid uses the all-station forecasts plus a pooled spatial correction from held-out calibration locations. The pooled correction is for the example map only. Each spatial test fold uses its own calibration group.

## Reproduce the backtests

Use the Week 2 environment and the local annual files. The default backtest plans 72 quantile fits across four horizons, five spatial folds and one all-station fit per horizon. No new API keys or packages are required.

```sh
.venv/bin/python -m unittest discover -s tests_ml -v
# First issue at midnight IST. Omit --test-start for the latest eligible week.
for start in 2026-03-08 2026-05-08 2026-07-08 2026-11-15; do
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

## Grouped calibration v2 vs v1 · 2026

These four new 7-day spatial test windows were chosen before fitting v2. Each used 28 prior days of calibration and the same IDW point predictions for both methods. All 95,459 scored forecasts at hidden stations count equally. The previous 78.19% figure came from different weeks. The matched baseline here is 74.78%.

| Issue dates (IST) | Forecasts | Coverage v1 → v2 | Width v1 → v2 (µg/m³) | 80% interval score v1 → v2 | High PM coverage v1 → v2 | High PM count |
|---|---:|---:|---:|---:|---:|---:|
| Mar 8–14 | 18,978 | 74.45% → 79.78% | 159.14 → 117.86 | 229.50 → 187.99 | 10.06% → 0.32% | 308 |
| May 8–14 | 22,150 | 84.48% → 88.24% | 121.18 → 97.41 | 151.49 → 125.52 | 0% → 0% | 19 |
| Jul 8–14 | 24,973 | 76.03% → 81.13% | 85.09 → 69.97 | 128.87 → 117.01 | 1.01% → 0% | 99 |
| Nov 15–21 | 29,358 | 66.61% → 78.00% | 240.42 → 197.07 | 340.47 → 265.35 | 67.36% → 50.74% | 1,817 |
| Pooled | 95,459 | 74.78% → 81.55% | 155.96 → 124.95 | 219.20 → 178.72 | 56.00% → 41.15% | 2,243 |

**Limitations.** Spatial coverage at 1, 3, 6 and 24 hours was 81.52%, 81.05%, 79.97% and 83.67%. At 10–20 km it was 75.47%. V2 reduced misses below the lower bound from 20.22% to 11.21%, but misses above the upper bound rose from 5.01% to 7.25%. Only 923 of 2,243 high-PM forecasts were covered. Do not use the pooled result to claim reliable coverage for high-pollution alerts. Across the four windows, 621 of 672 issue hours contributed at least one scored spatial forecast. These are retrospective checks on dependent observations from the same annual archive.

The MLflow run IDs in date order are `41a7d970c450457e8b73bc28e5c16350`, `21bde95cbb034d2eb7cd5c830bcbc9e5`, `5b83ea45b1ad4b53b2ed56363dfb9e2e`, `b609778f08b04a349f4cf70ca4f4374c`.

## Earlier residual vs grouped v1 spatial results · 2026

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
