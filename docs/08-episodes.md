# Station warning episodes

## Forward validation plan, fixed 28 December 2026

Reserve 1–31 January 2027 IST by forecast issue time. Keep this month out of model fitting, calibration and rule selection. Use the January 2026 4× classifier, calibration and forecast pipeline from the October–November replay. Freeze the conservative filter at 0.025 outside 10–16 IST and 0.05 during those hours. Keep one-hour forecasts and the one-hour simulated reporting delay. Score only after the last target and quality checks are available. Report missing hours and evaluate persistence on the same rows. No results from this window are available yet.

## Protocol

For each station, notify on the first warning. Rearm after three consecutive hours with no warning and a reported PM2.5 below 250 µg/m³. A gap breaks the sequence. Never replace the hourly warning shown to a user with the notification flag.

Report hourly errors separately from notifications. A false notification predicts a non-severe first target hour. A false warning episode has no severe target among any of its warned hours. An episode can therefore start with a false notification and contain a later correct warning. Gaps can split episodes. The last episode may be incomplete.

Count severe crossings only with a known, consecutive below-threshold previous hour. Also report distinct starts following three consecutive below-threshold hours. For both, count missed hourly warnings, and separately count starts with a warning but no new notification. Do not credit an old notification as a correct one-hour prediction. Compare against the last reported measurement at issue time. These are station simulations, not measured user notification rates.

## Primary evaluation

Use a separate sequence for each station. A severe event starts at a severe target hour and rearms after three consecutive observed hours below 250. Missing hours break both sequences. Within a continuous sequence, match a warning and a severe episode at the first shared hour with both a warning and a severe target. Count each episode at most once. Unmatched notifications include any duplicate matches. Precision is matched pairs divided by notifications. Recall is matched pairs divided by observed severe episodes. This measures overlap, not timely first notification.

For confirmed onsets require three known consecutive non-severe hours immediately before the severe hour. Report the number with a warning and the subset with a new notification. Events at the beginning of a series or after a gap may lack a confirmed onset. Treat hourly scores as diagnostics only.

## Development replay

Run `python -m vayupath.ml.episodes` with the October–November 2026 score archives. The primary candidate uses neighbour warnings with the existing calibrated 4× classifier and conservative filter. The adaptive rolling threshold is disabled. Compare with neighbour warnings alone and persistence. Results are exploratory. The development loader excludes the reserved window and any targets overlapping its start.

| Method | Events detected out of 969 | Unmatched notifications | Precision | Recall |
|---|---:|---:|---:|---:|
| Persistence | 635 | 269 | 70.2% | 65.5% |
| Neighbours | 837 | 1,138 | 42.4% | 86.4% |
| Neighbours with calibrated 4× classifier and conservative filter | 850 | 1,141 | 42.7% | 87.7% |

The primary candidate issued 1,991 notifications. Of 413 confirmed starts, 299 had a warning, 76 received a new notification and 223 had an existing alert. The other 114 lacked a warning. The first notification was wrong for its target hour in 1,357 cases, including 216 episodes with a later hit.

Freeze the model and comparison plan before a single final evaluation on the reserved month. Once inspected, retire that holdout from future independent comparisons. Use another untouched period for subsequent changes.

## Combined weather, transport and fire replay

The [archived experiment](https://github.com/Amansoni045/VayuPath/tree/cc7db1770dd639e5a7ac76e58c7051b8bf18bed6/vayupath/ml/fire_validation.py) ran with the existing extended station, weather, GFS and November 2025 score caches. The replay checks the original 4× classifier against saved logits, uses the prior 28 days for calibration and evaluates November 3–30, 2025 UTC. This is exploratory because earlier filter selection used this period. Keep January 2027 reserved.

Features include six-hour-lagged GFS boundary layer height, direction and distance weighted upwind PM with a one-hour reporting delay, and [FIRMS Suomi NPP India](https://firms.modaps.eosdis.nasa.gov/data/country/viirs-snpp/2025/viirs-snpp_2025_India.csv) vegetation detections. Count nominal and high confidence pixels in a regional box (28.9–32.6° N, 73.8–77.6° E) 24–48 hours before issue. These are neither distinct fires nor confirmed crop burning. The 24-hour release delay is assumed. Final archive revisions and partial satellite coverage may differ from live inputs. Days with no India records leave affected windows missing.

Across 16,932 station-hours, the fixed neighbour filter missed 123 of 1,733 episodes and produced 766 unmatched notifications. Combined features missed 149 and produced 693 unmatched notifications. Missed confirmed starts increased from 104 to 123 out of 207. Keep the existing model.

## Rebuilding the two classifiers

Run `python -m vayupath.ml.train_risk` with the cleaned station archives and weather caches in `data/extended25`, `data/prior_oct25`, `data/unseen_nov25` and `data/history_12m`. The script trains both classifiers on pre-2026 labels, calibrates the one-hour model with a December 2025 split and the two-hour model with January–September 2026. It checks probability error on October–November 2026. Candidate files go to `data/risk_models/`. The deployed files in `vayupath/ml/` remain unchanged.

## Live accuracy

Apply [the tracking table](../sql/live_accuracy.sql) once when provisioning Neon. The accuracy job runs after successful Pages deployments. Open the workflow run summary for rolling 30-day results. To reconcile pending observations and print the same summary locally, run `python -m vayupath.ml.live_accuracy` with the normal Neon and OpenAQ credentials.

- Freeze the first published forecast per station, IST hour and model delay. Combined results use the earliest publication across both delays. Report advance forecasts separately because a forecast published during its target hour has less lead time.
- Coverage is the fraction of verified hourly PM₂.₅ averages inside the inclusive station bounds. The live one-hour quantile model and its OpenAQ calibration supply these bounds alongside each risk forecast. This measures station intervals, not interpolated map cells or personal exposure.
- The website displays a probability or an already severe reading. Brier scores use only probabilities. Missed and unmatched episodes simulate the frozen neighbour warning rule, not actual notifications. Count each event once using three clear hours to rearm. Gaps, model changes within a single-model series and the 30-day boundary can split events.
- Match OpenAQ hourly records by sensor and exact period after at least eight hours from the end. Check up to 15 sensors per run, retry missing observations for seven days, and exclude incomplete, flagged, conflicting and flat readings. Missing observations remain unverified. January 2027 IST is excluded from scoring.
