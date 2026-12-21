# VayuPath

Would a ten-minute detour through Delhi NCR lower your estimated exposure to PM2.5? Would leaving later help more? VayuPath aims to compare those choices using air-quality forecasts, travel time and uncertainty. The planned exposure index is an estimate, not a medical dose.

**Week 0 · Hourly collector.** Live OpenAQ discovery and transactional writes tested. GitHub Actions requests collection at :17 and :41 UTC (:47 and :11 IST). Each run checks the actual UTC hour and fetches only missing city batches. Both triggers can be delayed or skipped. Forecasting and routing are planned.

## Start here

Read [the first lesson](docs/01-snapshots.md) alongside the code. Nothing needs to run for this walkthrough.

| File | Responsibility |
| --- | --- |
| [sources.py](vayupath/sources.py) | Discover OpenAQ monitors, fetch PM2.5, CPCB fallback and weather |
| [quality.py](vayupath/quality.py) | Validate fields, convert times and count rejected records |
| [schema.sql](sql/schema.sql) | Keep raw snapshots and typed records in PostgreSQL |
| [collect.py](vayupath/collect.py) | Coordinate one collection batch and isolate failures by city and source |
| [test_quality.py](tests/test_quality.py) | Describe expected behaviour with synthetic inputs |
| [collect.yml](.github/workflows/collect.yml) | Hourly collection with a manual run option |

The first six cities are Delhi, Noida, Greater Noida, Ghaziabad, Gurugram and Faridabad. Each gets one approximate weather reference point. This does not cover all of NCR or capture street-level weather.

## Data and validation

- [CPCB via data.gov.in](https://www.data.gov.in/resource/real-time-air-quality-index-various-locations) supplies fallback averages. Check a real response for city filters, timestamp format, station coordinates, pollutant units and averaging window before modelling. An hourly refresh alone cannot establish an hourly concentration.
- [Open-Meteo](https://open-meteo.com/en/docs) supplies weather forecasts. Store the next 24 whole UTC hours separately for each retrieval.
- [OpenAQ](https://docs.openaq.org/) is the primary source. Discover fixed CPCB monitors in the NCR bounding box, match city labels in station names, then join latest records to PM2.5 sensor IDs. Unrecognised city labels are skipped. Both delivery channels can share upstream failures.
- [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) are the planned source for roads and land use.

## Choosing the air source

Keep the newest valid OpenAQ reading per location, in µg/m³, at most three hours old. A partial city stays on OpenAQ. If discovery fails or a city has no valid fresh readings, try data.gov.in for that city. If both fail, flag that batch and continue. Never substitute CPCB averages for verified PM2.5 concentrations in training.

The station registry holds metadata for accepted locations. The snapshot stores the selected PM2.5 payloads and discovery metadata, including stale stations. Query `first_seen_pm25` for OpenAQ and `first_seen_air` for CPCB only. Filter by `available_at` when rebuilding features. A latest reading is not necessarily a one-hour mean.

## Running locally

Once ready to run, use Python 3.12 and install requirements.txt in an isolated environment. Run `python -m unittest discover -s tests` first. Review the source fields with a sample before connecting storage. Apply sql/schema.sql to a dedicated PostgreSQL database. Supply OPENAQ_API_KEY, DATA_GOV_IN_API_KEY and DATABASE_URL through environment variables or GitHub Actions secrets. The example file only lists names. No .env loader is included.

One invocation of `python -m vayupath.collect` attempts one batch. Use [verify_batch.sql](sql/verify_batch.sql) to check the newest slot. Same-hour retries skip existing snapshots. Monitor storage growth and plan retention and archival. No paid services are required to study the code.

## Week 1 · Historical PM2.5 and exploratory analysis

**Draft, unexecuted.** No historical readings, charts or accuracy claims yet. The hourly workflow stays separate. Read these files in order.

1. [history.py](vayupath/history.py) freezes the six-city sensor registry and downloads [OpenAQ hourly measurements](https://docs.openaq.org/api/operations/sensor_hourly_measurements_get_v3_sensors__sensors_id__hours_get) in 28-day chunks. Every completed sensor chunk is cached as compressed JSON. Retries reuse completed files, including empty responses. For refreshed upstream data, use a new output folder.
2. [clean_history.py](vayupath/clean_history.py) rebuilds hourly.csv and quality.json from those local files. An hour belongs to the interval containing its UTC start. The right boundary is exclusive. Gaps stay missing. A conflicting duplicate keeps the first valid value and gets a flag. Six equal readings in a row trigger review. A missing chunk stops the build.
3. [test_history.py](tests/test_history.py) describes five offline checks using synthetic readings.
4. [requirements-eda.txt](requirements-eda.txt) keeps notebook dependencies out of the hourly job.
5. [The EDA notebook](notebooks/01_air_quality_eda.ipynb) reads local files, displays IST patterns and compares station pairs using overlapping hours.

**For later execution only.** Start with a short pilot to inspect real hourly boundaries, units, coverage and API usage. Use a fresh dataset folder for a longer seasonal study. These example dates cover 14 complete UTC days. Set OPENAQ_API_KEY in the environment first. The notebook defaults to data/history.

```sh
python -m pip install -r requirements-eda.txt
python -m unittest discover -s tests
python -m vayupath.history --start 2026-11-01 --end 2026-11-15 --output data/history
python -m vayupath.clean_history data/history
python -m jupyter lab notebooks/01_air_quality_eda.ipynb
```

**Interpretation.** Today's registry may miss retired stations. Full-window missingness includes inactive periods. Check interior gaps separately. Archived values may have been revised and their original availability times are unknown. Keep these separate from live snapshots when evaluating leakage. The notebook's exploratory 250 µg/m³ cutoff is adjustable and has no official AQI interpretation.

**Findings pending.** After execution, record the date range, station counts, missingness, daily and seasonal patterns, episode frequency and correlation by distance. A two-week pilot cannot establish seasonal effects.

## Build order

1. Verify collection, map station identities, load history and study gaps and sensor anomalies.
2. Compare persistence, seasonal naive, ridge and LightGBM at 1, 3, 6 and 24 hours using rolling time splits. Report MAE by horizon and during severe episodes.
3. Hold out entire stations, evaluate spatial interpolation and calibrate uncertainty intervals. Measure coverage and width.
4. Publish static forecast grids. Compare fastest and lower-exposure routes in the browser and evaluate departure times over 12 hours. Intermediate departure hours will require additional forecasts or validated interpolation.
5. Build the Next.js and MapLibre interface, monitor live errors and publish a model card and user testing results.

After the MVP, explore saved-route alerts, explanations grounded in model inputs and a contextual bandit for route preferences.
