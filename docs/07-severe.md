# Predicting severe PM₂.₅

These experiments are archived. The commands below refer to the [research snapshot](https://github.com/Amansoni045/VayuPath/tree/cc7db1770dd639e5a7ac76e58c7051b8bf18bed6). See [station alerts](08-episodes.md) for the deployed approach.

Run `.venv/bin/python -m vayupath.ml.severe` after preparing the three datasets. Use `--score-only` to reuse saved models. The experiment writes local files under `data/severe_dec27` and leaves the live site unchanged.

- Fit one binary LightGBM per horizon (1, 3, 6, 24 hours) using the 12-month archive. A positive label means the target station-hour is at least 250 µg/m³. A new spike also requires the latest available reading to be below 250. This does not predict every crossing between issue and target.
- Use December 2026 observations in `data/live_validation_dec26` to calibrate log odds on labels available before December 16 UTC. Choose each F1 threshold on issues from December 16 with labels available before December 26. Allow seven hours for label quality checks and reporting. Also score a fixed 50% cutoff.
- Download December 23 to December 27 18:00 UTC with the same OpenAQ registry, clean hourly readings and fetch previous-run weather into `data/severe_dec27`. The earlier hours supply lag features. Score issues from December 26 UTC only. Forecast inputs assume a one-hour PM reporting lag and archived weather availability. Only stations with valid inputs and observed targets are scored.
- Compare the frozen point forecast, upper interval bound, previous spike experiment and classifier on identical rows. The prior experiment is retrained with the training boundary embargo. Its rolling blend can use earlier labels only after the same delay. The upper bound approximates a possible-severe warning at a station. A route alert can aggregate many cells and is not evaluated here.
- The probability file contains the calibrated chance of exceedance, not a certainty. F1 balances precision and recall and does not cap false alarms. Counts pool overlapping horizons and monitors. A short new sample cannot validate performance across seasons.

## Fresh replay, December 26–27, 2026 UTC

OpenAQ had long gaps. There were 1,038 scored predictions, 339 severe outcomes and 99 upward crossings. The 24-hour comparison had just 42 scored predictions. F1 thresholds for 1, 3, 6 and 24 hours were 21.95%, 10.81%, 10.95% and 5.80%.

| Station rule | Severe misses | Missed crossings | False positives |
|---|---:|---:|---:|
| Frozen point | 146 | 87 | 60 |
| Frozen upper range | 3 | 3 | 318 |
| Previous experiment | 125 | 69 | 82 |
| Probability ≥50% | 230 | 94 | 33 |
| F1 cutoff | 97 | 56 | 104 |

The Brier score was 0.1839. Mean probability was only 16.26% versus 32.66% observed. Keep the classifier offline until calibration and the precision/recall trade-off are tested across more independent episodes.

## Rolling calibration experiment

Run `python -m vayupath.ml.severe_calibration` on the annual archive. Each window rebuilds all four classifiers with only labels available before calibration. A seven-hour delay applies to labels. The reference uses logistic calibration and a fixed F1 threshold from earlier observations. The candidate updates the probability mapping daily using released outcomes, regional and nearby PM₂.₅, recent changes and time of day.

January 15–31, February and November 18–30, 2026 informed model selection. January has gaps. An initial 30% minimum cutoff increased missed onsets in January. Ranking all horizons increased false alarms in February. Only 6-hour ranking improved both counts in all three development windows. The final rule keeps the baseline decisions at 1, 3 and 24 hours. For 6 hours it redistributes the same number of alerts per issue time and per group (latest PM₂.₅ below or above the cutoff), using updated log odds plus the log of a smoothed station exceedance rate. All stations with inputs are ranked before excluding unavailable labels, so scored alert totals may differ. This rule cannot issue a warning if the original system allocated none.

March 2026 was reserved for checking the chosen rule. These are retrospective station forecasts from retrained models, not additional days after December 27. No live changes were made. Each folder contains per-horizon model files, probabilities and comparison.csv. The calibration metric is expected calibration error using ten equal-width probability bins. Brier score is the mean squared probability error. Lower is better for both.

In March, on 66,804 scored station-horizon rows, false positives fell from 915 to 902, severe misses from 507 to 492, and missed new spikes from 426 to 413. Of 489 upward crossings, only 76 were detected. Aggregate Brier score moved from 0.0095 to 0.0087. Calibration error improved overall but worsened slightly at 1 and 3 hours. The alert improvement is small and does not establish reliable detection.

## Class imbalance and alert costs

Run `python -m vayupath.ml.severe_weights`. Each window trains four LightGBM variants per horizon on earlier data. Balanced weighting uses the negative-to-positive ratio, cost-sensitive weighting its square root, and onset weighting assigns 8 to new spikes, 2 to ongoing severe pollution and 1 otherwise. These weights affect training only. The unweighted control uses the same new ranking procedure. All variants retain existing ongoing alerts.

January–March contained 2,526 new crossings in 151,571 scored forecasts. The previous rule missed 1,675 and produced 8,351 false positives. Ranking by cost-sensitive scores missed 1,650 with 8,367 false positives. The unweighted control missed 1,644 with 8,376 false positives. April was held out for the first comparison. Cost-sensitive ranking missed 630 of 671 spikes, identical to the previous total, with 400 versus 404 false positives. It recovered six but lost six others. In 508 of 671 cases, the baseline had no new-spike alert slot for that hour and horizon.

Supplemental alerts preserve all existing decisions. A cutoff targeting 5% extra false positives on earlier data exceeded the 5% test limit. Halving the tuning budget after seeing April was exploratory. Balanced supplemental alerts then recovered 17 spikes for 360 extra false alarms in January–March and one for 12 extra in April. Neither result establishes reliable improvement from weighting. No live change.

## Dedicated onset model

Run `python -m vayupath.ml.onset`. The two replays retrain the previous classifier and onset model on data available before March 16 and August 15, 2026, respectively. Historical test windows are May–June and October. These dates are held out within each replay. Only the onset model excludes already-severe inputs during training. Both are scored on the same below-threshold inputs with valid targets.

The additional features are one- and three-hour PM growth, growth change, forecast wind vector and speed changes, and inverse-distance weighted readings from monitors up to 20 km upwind within 60 degrees of the airflow direction. Wind below 0.5 m/s produces no upwind estimate. Wind is city-level. Upwind alignment is an approximation. Forecast weather is archived, and station readings assume a one-hour lag.

The independent threshold targets at most 5% more false alarms during earlier tuning, without a guarantee during testing. The alternative reallocates existing alerts by onset probability before discarding missing labels. Across 230,307 forecast rows, there were 557 positive targets. The previous classifier missed 440 with 3,096 false positives. Independent onset alerts missed 463 with 3,113 false positives. Reallocation missed 445 with 3,091 false positives. These are station-horizon cases, not unique episodes. No deployment.
