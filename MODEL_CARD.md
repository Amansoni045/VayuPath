# VayuPath model card

**Reviewed 28 December 2026 · [Code revision 0556384](https://github.com/Amansoni045/VayuPath/tree/0556384) · [Live planner](https://amansoni045.github.io/VayuPath/)**

VayuPath estimates outdoor PM₂.₅ to help people compare departure times and walking or driving routes in Delhi, Noida, Greater Noida, Ghaziabad, Gurugram and Faridabad.

**Main finding.** In the December station backtest, the one-hour model slightly improved on carrying the last reading forward. That simple baseline had lower error at 3, 6 and 24 hours. During severe pollution, the one-hour interval covered only **56.6%** of readings against an 80% target. Treat suggested savings as estimates, especially during spikes.

## What the planner predicts

| Output | How it works |
| --- | --- |
| Hourly PM₂.₅ in µg/m³ | LightGBM estimates the 10th, 50th and 90th percentiles at 1, 3, 6 and 24 hours. The median is the point estimate. Calibration adjusts interval bounds by horizon and input source. |
| Missing pollution readings | The model can use weather, time and location alone. Where eligible, a Ridge regression uses a CPCB average to correct the median at 1, 3 and 6 hours. CPCB averages are distinct from hourly observations. |
| Severe pollution risk | Separate LightGBM classifiers estimate the chance of hourly PM₂.₅ reaching **250 µg/m³ or more** at a station within 5 km of the starting point. They use one- or two-hour reporting delays and logistic calibration. The app shows a recent severe measurement when available and omits unsupported probabilities. |
| Map and trips | A 1 km grid uses inverse squared distance to the five nearest monitors. Cells beyond 20 km from the nearest monitor remain blank. The planner estimates exposure by summing concentration × travel minutes across road segments. |

The [forecast training pipeline](vayupath/ml/live_model.py) uses data from December 2025 through November 2026. The archive contains 299,791 unflagged station-hours from 55 reporting locations. Training pairs OpenAQ readings with archived Open-Meteo forecasts, coordinates and time features. It hides the one-hour pollution lag every fifth hour to simulate network outages. The [risk classifiers](vayupath/ml/train_risk.py) have separate training and calibration windows.

## Historical station performance

**December 2026, UTC.** Forecasts were evaluated from 8 December using observations available through 25 December. The last eligible issue varies by horizon. Each horizon uses a separate set of eligible station-hours. All 12 local LightGBM files matched the [deployed release](https://github.com/Amansoni045/VayuPath/releases/tag/planner-assets-v1) byte for byte.

Mean absolute error (MAE) is the average absolute difference from the observed concentration in µg/m³. Lower is better. Each row compares the same station-hours. Persistence repeats the last available reading. The outage test masks that reading and uses no CPCB correction.

| Horizon | Station-hours | OpenAQ MAE | Persistence MAE | Outage MAE |
| --- | ---: | ---: | ---: | ---: |
| 1 h | 13,903 | 29.0 | 29.8 | 76.7 |
| 3 h | 13,410 | 47.0 | 46.8 | 77.3 |
| 6 h | 12,753 | 61.8 | 57.1 | 78.9 |
| 24 h | 12,506 | 56.8 | 50.1 | 79.9 |

### How often did the intervals contain the reading?

The [rolling calibration backtest](vayupath/ml/calibrate_live.py) refit the interval adjustment each UTC day using earlier targets with a seven-hour reporting and quality-check allowance. Coverage is the share of observations inside the interval. Width is the average upper bound minus lower bound in µg/m³.

| Horizon | OpenAQ coverage | OpenAQ width | Severe hours | OpenAQ severe coverage | Outage coverage | Outage width |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 h | 75.1% | 78.7 | 1,260 | 56.6% | 84.8% | 244.7 |
| 3 h | 79.7% | 143.8 | 1,321 | 68.4% | 84.8% | 249.9 |
| 6 h | 83.0% | 198.2 | 1,362 | 76.2% | 87.0% | 261.3 |
| 24 h | 76.9% | 167.2 | 1,239 | 67.5% | 78.5% | 235.0 |

On severe hours, one-hour forecasts with OpenAQ averaged **50.9 µg/m³ below** observations. Outage intervals often covered more readings because they were much wider. These results evaluate rolling calibration. The final deployed adjustments were fitted using the December data.

### Did CPCB help during outages?

A [separate December archive comparison](docs/04-routing.md) matched CPCB snapshots to same-city OpenAQ monitors within 150 m. Test issues began on 14 December after Ridge training. This sample guided model selection.

| Horizon | Issue times | Station-hours | Weather-only MAE | With CPCB MAE | Decision |
| --- | ---: | ---: | ---: | ---: | --- |
| 1 h | 8 | 330 | 68.5 | 47.3 | Use correction |
| 3 h | 9 | 373 | 74.1 | 55.1 | Use correction |
| 6 h | 8 | 327 | 72.8 | 35.0 | Use correction |
| 24 h | 7 | 289 | 73.5 | 77.7 | Keep weather-only fallback |

The small number of distinct issue times limits confidence across seasons. Compare columns within this table only.

The station tables use the December calibration replay in `data/live_validation_dec26`. The CPCB comparison uses `data/cpcb_validation_dec26/archive_holdout.csv`. These local datasets are excluded from the repository.

## Severe episodes and route estimates

- **Station warnings.** In the [October–November 2026 development replay](docs/08-episodes.md), the filtered neighbour rule detected 850 of 969 severe episodes, missed 119 and produced 1,141 unmatched notifications. Recall was 87.7% and precision was 42.7%. Persistence detected 635 episodes with 269 unmatched notifications. Matching requires overlap and can credit a late warning. These figures describe a simulated rule, separate from the probability displayed to users.
- **Route intervals.** In the [12–22 December route replay](docs/04-routing.md), OpenAQ-based intervals covered 79.96% of walking and 80.25% of driving exposure estimates. The reference used interpolated monitor observations. Both sides share spatial smoothing, and these dates informed calibration choices. Personal exposure remains unverified.

## Live evidence and limits

At **20:01 UTC on 28 December 2026**, the [live station report](vayupath/ml/live_accuracy.py) contained 264 distinct station-hours, 48 with a one-hour reporting delay and 216 with a two-hour delay. **None had verified outcomes yet.** Live coverage, missed episodes, false alarms and probability error were therefore unknown. The two-hour risk model is separate from the CPCB and weather fallbacks for concentration forecasts.

The [monitor](vayupath/ml/monitor.py) checks freshness, pipeline failures, distribution shifts and accuracy as verified observations arrive. January 2027 IST is [reserved for forward validation](docs/08-episodes.md). No results from that window are included.

Station readings can arrive late or be revised. A kilometre-scale map can miss roadside peaks, and nearby streets may share the same estimate. The route index cannot establish inhaled dose, a safe travel time or a health benefit.
