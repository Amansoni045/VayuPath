# VayuPath

Would a ten-minute detour through Delhi NCR lower your estimated exposure to PM2.5? Would leaving later help more? VayuPath aims to compare those choices using air-quality forecasts, travel time and uncertainty. The planned exposure index is an estimate, not a medical dose.

The hourly collector stores pollution and weather snapshots. Offline experiments use a separate historical dataset to forecast station readings and estimate PM2.5 between monitors. The [Delhi planner](https://amansoni045.github.io/VayuPath/) compares departure times and routes and flags possible severe episodes.

## Delhi NCR forecast preview

![Four PM2.5 forecasts for 22 November 2026. The highest grid estimates are near Punjabi Bagh and DTU.](docs/figures/pm25.png)

**Historical replay · 21 November 2026, 23:00 IST.** Using forecasts from 53 stations, VayuPath estimated PM2.5 at 5,861 of 7,392 grid points spaced about 1 km apart. The 1,531 hatched points are over 20 km from a reporting station. Blank areas have no estimate.

The 3-hour forecast peaked near Punjabi Bagh at **239 µg/m³**, with a prediction interval of **141–409 µg/m³**. [Compare interval widths](docs/figures/uncertainty.png) or [review the held-out station results](docs/03-spatial.md). The wide range matters when comparing routes.

[Seasonal patterns](docs/figures/monthly.png) · [Station correlations](docs/figures/distance.png) · [Figure sources and dates](docs/figures/README.md)

## Cloud forecasts

After successful collection on main, GitHub Actions downloads the [versioned planner assets](https://github.com/Amansoni045/VayuPath/releases/tag/planner-assets-v1), verifies the archive, reads Neon and runs 12 trained LightGBM models. GitHub Pages serves the planner, roads and four forecast horizons. A failed job leaves the previous deployment intact. The browser uses a fresh standby forecast when inputs expire early. Historical replay is opt-in. See [input limitations](docs/04-routing.md#model-limitations) before interpreting any estimate.

## Week 0 · Hourly collector

GitHub Actions requests collection at :17 and :41 UTC (:47 and :11 IST). Each run checks the actual UTC hour and fetches only missing city batches. Both triggers can be delayed or skipped.

Read [the first lesson](docs/01-snapshots.md) alongside the code. Nothing needs to run for this walkthrough.

| File | Responsibility |
| --- | --- |
| [sources.py](vayupath/sources.py) | Discover OpenAQ monitors, fetch PM2.5, CPCB fallback and weather |
| [quality.py](vayupath/quality.py) | Validate fields, convert times and count rejected records |
| [schema.sql](sql/schema.sql) | Keep raw snapshots and typed records in PostgreSQL |
| [collect.py](vayupath/collect.py) | Coordinate one collection batch and isolate failures by city and source |
| [test_quality.py](tests/test_quality.py), [test_openaq.py](tests/test_openaq.py) | Check readings, weather hours and fallback behaviour |
| [test_schedule.py](tests/test_schedule.py) | Check that retries skip completed batches |
| [collect.yml](.github/workflows/collect.yml) | Hourly collection with a manual run option |

The first six cities are Delhi, Noida, Greater Noida, Ghaziabad, Gurugram and Faridabad. Each gets one approximate weather reference point. This does not cover all of NCR or capture street-level weather.

## Data and validation

- [CPCB via data.gov.in](https://www.data.gov.in/resource/real-time-air-quality-index-various-locations) supplies fallback averages. Check a real response for city filters, timestamp format, station coordinates, pollutant units and averaging window before modelling. An hourly refresh alone cannot establish an hourly concentration.
- [Open-Meteo](https://open-meteo.com/en/docs) supplies weather forecasts. Store the next 24 whole UTC hours separately for each retrieval.
- [OpenAQ](https://docs.openaq.org/) is the primary source. Discover fixed CPCB monitors in the NCR bounding box, match city labels in station names, then join latest records to PM2.5 sensor IDs. Unrecognised city labels are skipped. Both delivery channels can share upstream failures.
- [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) provide the road network and map data used in the land-use pilot.

## Choosing the air source

Keep the newest valid OpenAQ reading per location, in µg/m³, at most three hours old. A partial city stays on OpenAQ. If readings will expire within an hour, the collector also tries to save one CPCB backup for that city and slot. The forecast uses backup locations if no fresh OpenAQ remains in a city, or to supplement Delhi when it has fewer than five fresh monitors. Each source keeps its own timestamps and duplicate check. If discovery fails or a city has no valid fresh readings, try data.gov.in for that city. If both fail, flag that batch and continue. Never substitute CPCB averages for verified PM2.5 concentrations in training.

The station registry holds metadata for accepted locations. The snapshot stores the selected PM2.5 payloads and discovery metadata, including stale stations. Query `first_seen_pm25` for OpenAQ and `first_seen_air` for CPCB only. Filter by `available_at` when rebuilding features. A latest reading is not necessarily a one-hour mean.

## Running locally

Once ready to run, use Python 3.12 and install requirements.txt in an isolated environment. Run `python -m unittest discover -s tests` first. Review the source fields with a sample before connecting storage. Apply sql/schema.sql to a dedicated PostgreSQL database. Supply OPENAQ_API_KEY, DATA_GOV_IN_API_KEY and DATABASE_URL through environment variables or GitHub Actions secrets. The example file only lists names. No .env loader is included.

One invocation of `python -m vayupath.collect` attempts one batch. Same-hour retries skip existing snapshots. Monitor storage growth and plan retention and archival. No paid services are required to study the code.

## Week 1 · Historical PM2.5 and exploratory analysis

The annual notebook covers December 2025 through November 2026 UTC. The hourly workflow stays separate. Read these files in order.

1. [history.py](vayupath/history.py) freezes the six-city sensor registry and downloads [OpenAQ hourly measurements](https://docs.openaq.org/api/operations/sensor_hourly_measurements_get_v3_sensors__sensors_id__hours_get) in 28-day chunks. Every completed sensor chunk is cached as compressed JSON. Retries reuse completed files, including empty responses. For refreshed upstream data, use a new output folder.
2. [clean_history.py](vayupath/clean_history.py) rebuilds hourly.csv and quality.json from those local files. An hour belongs to the interval containing its UTC start. The right boundary is exclusive. Gaps stay missing. A conflicting duplicate keeps the first valid value and gets a flag. Six equal readings in a row trigger review. A missing chunk stops the build.
3. [test_history.py](tests/test_history.py) checks time windows, missing readings, sensor flags and reproducible rebuilds with synthetic data.
4. [requirements-eda.txt](requirements-eda.txt) keeps notebook dependencies out of the hourly job.
5. [The EDA notebook](notebooks/01_air_quality_eda.ipynb) reads local files, displays IST patterns and compares station pairs using overlapping hours.

The example below uses the annual dataset. Keep shorter pilots in a separate folder such as data/history. Set OPENAQ_API_KEY in the environment before downloading.

```sh
python -m pip install -r requirements-eda.txt
python -m unittest discover -s tests
python -m vayupath.history --start 2025-12-01 --end 2026-12-01 --output data/history_12m
python -m vayupath.clean_history data/history_12m
python -m jupyter lab notebooks/01_air_quality_eda.ipynb
```

**Interpretation.** Today's registry may miss retired stations. Full-window missingness includes inactive periods. Check interior gaps separately. Archived values may have been revised and their original availability times are unknown. Keep these separate from live snapshots when evaluating leakage. The notebook's exploratory 250 µg/m³ cutoff is adjustable and has no official AQI interpretation.

**Annual EDA.** Of 61 registered sensors, 55 reported. The main analysis retained 299,791 unflagged station-hours from 406,957 accepted readings. The median across city medians was 134.6 µg/m³ in winter and 36.5 in monsoon. Median pairwise correlation fell from 0.855 within 5 km to 0.485 beyond 40 km. These observations motivate testing neighbour features. They do not establish predictive accuracy.

## Week 2 · Station forecasting

The [forecasting walkthrough](docs/02-forecasting.md) follows one prediction from the latest available reading to its evaluation. Weekly backtests compare persistence, seasonal naive, Ridge and LightGBM at 1, 3, 6 and 24 hours. The [seasonal comparison](vayupath/ml/seasonal.py) repeats the experiment with monthly splits and measures the effect of removing weather or neighbour features.

## Week 3 · Estimates between stations

The [spatial walkthrough](docs/03-spatial.md) explains how to hide entire groups of monitors, predict their readings and measure uncertainty. The grid exporter uses historical forecasts and leaves cells blank beyond 20 km from a reporting station. The 80% interval coverage is a target to check on held-out readings.

## Week 4 · Routing prototype

The [routing walkthrough](docs/04-routing.md) covers browser Dijkstra, a time versus exposure slider and 12 candidate departure hours. The [six-city planner](docs/05-frontend.md) loads walking or driving tiles as needed. The original routing evaluation covers Central Delhi. The walkthrough includes historical estimates for walking and driving. Phone performance measurements remain pending.

## Severe pollution and live accuracy

The [live planner](docs/05-frontend.md) shows the chance of severe PM₂.₅ at a nearby station. [Station risk](vayupath/ml/live_risk.py) uses separate calibrated models for one-hour and two-hour reporting delays. [Training](vayupath/ml/train_risk.py) writes candidates outside the application. The [accuracy job](vayupath/ml/live_accuracy.py) checks published station intervals and simulated warning episodes against verified OpenAQ readings. See [evaluation and setup](docs/08-episodes.md).

Earlier [spike experiments](docs/06-spikes.md) and [severe classifier comparisons](docs/07-severe.md) document how the model was chosen.

[Automated monitoring](docs/08-episodes.md#automated-monitoring) checks model drift, forecast errors, source freshness and pipeline health. See the [latest checks](https://github.com/Amansoni045/VayuPath/actions/workflows/monitor.yml).
