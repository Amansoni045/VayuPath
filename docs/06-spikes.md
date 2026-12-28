# Severe PM₂.₅ experiment

These experiments are archived. The commands below refer to the [research snapshot](https://github.com/Amansoni045/VayuPath/tree/cc7db1770dd639e5a7ac76e58c7051b8bf18bed6). See [station alerts](08-episodes.md) for the deployed approach.

Run `python -m vayupath.ml.spikes` with the existing historical data, December validation data and frozen live models. The output is `data/live_validation_dec26/spike_backtest.csv`. This experiment does not change the deployed forecasts.

## What went wrong

The live model sees one PM₂.₅ reading per site plus location, weather and calendar features. It has no direct signal for the recent rise at that station or surrounding monitors. A median prediction can miss an abrupt change. In the December 17–25 UTC issue window, 2,061 of 4,005 severe outcomes had a last reading below 250. This includes long horizons, so a threshold crossing does not necessarily mean a sudden jump.

## What changed

Two LightGBM models per horizon learn the median and 75th percentile from 12 months through November. Inputs include station changes, nearby readings and regional trends. The replay assumes hourly measurements available with a one-hour lag. It uses the same archived weather forecasts as the baseline. Each UTC day, only labels past the existing seven-hour quality and reporting delay can select the blend. A new point prediction crossing 250 requires the average of nearby and regional PM₂.₅ to reach 180. A localised spike can fail this check.

## Exploratory results

The same 23,186 OpenAQ station and horizon observations were scored for both models. We inspected these dates while choosing the blend and regional threshold. Validate on new episodes before deployment. The cutoff of 250 µg/m³ is the project threshold. Counts refer to point forecasts, not the website's range-based warnings.

| Group | Baseline MAE | Candidate MAE |
| --- | ---: | ---: |
| Below 250 | 46.89 | 41.35 |
| At least 250 | 81.85 | 76.56 |
| Crossed up from below 250 | 99.34 | 95.07 |
| Station-days with no severe observations in the scored sample, IST | 43.98 | 38.96 |

Severe misses fell from 2,002 to 1,865, but 1,634 of 2,061 upward crossings were still missed. Total false positives fell from 1,333 to 1,324, while 1-hour and 3-hour false positives rose from 198 to 272 and 348 to 373. At 24 hours, misses increased from 552 to 572. The standard intervals are retained and only extended to include an outlying point estimate. Severe coverage remained about 64.8%. No route ranking, fallback model or live deployment was evaluated here.
