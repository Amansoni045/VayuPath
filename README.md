# VayuPath

**Would leaving 30 minutes later reduce pollution exposure on your Delhi NCR commute?**

VayuPath compares estimated PM₂.₅ exposure across departure times, then shows how much extra travel time a different route would cost. Plan a walk or drive in Delhi, Noida, Greater Noida, Ghaziabad, Gurugram or Faridabad.

**[Open the live planner](https://amansoni045.github.io/VayuPath/)** · [Vercel mirror](https://vayupathncr.vercel.app/) · [Technical case study](docs/technical-writeup.md) · [Model card](MODEL_CARD.md) · [Run locally](#run-locally)

[![VayuPath comparing five departure times for a walk from Connaught Place to India Gate, with the route on a Delhi map](docs/figures/departure-planner.png)](https://amansoni045.github.io/VayuPath/)

*Connaught Place → India Gate, on foot. In this live snapshot, leaving immediately had the lowest estimated exposure. Waiting did not help.*

## Try a trip

1. Pick two landmarks or place pins on the map. Choose **Walk** or **Drive**.
2. Set **Leave at** and **Can wait**. Departure times are compared on the fastest path so you can see the effect of timing alone.
3. Select **Compare routes** at your chosen time. Move the slider toward **Lower exposure**. The solid green line shows the fastest route. A dashed purple line marks an alternative when available. Check whether the detour increases or reduces exposure.

![Driving from Connaught Place to Ghaziabad with the PM₂.₅ layer on, showing the fastest route and a lower-exposure alternative](docs/figures/route-comparison.png)

*In this example, the alternative added 1.3 minutes for an estimated 2.2% reduction. The prediction ranges overlap, so the difference is uncertain. Both screenshots show the 29 December 2026 interface, before the feedback update.*

## What users told us

In the first usability survey, **8 of 9 respondents** found the suggested departure time very useful, but only **4 of 9** compared routes without help. The average rating was **4.22/5**.

The planner now puts route comparison beside the departure recommendation, shows average PM₂.₅ alongside travel time and explains severe pollution probabilities in terms of similar hours. It also distinguishes the forecast issue time from the station reading time. [Survey findings and design decisions](docs/technical-writeup.md#8-what-changed-after-user-testing) describe what still needs retesting.

## Why departure time comes first

In a [historical replay](docs/04-routing.md#changing-departure-time-versus-changing-routes) of 980 Central Delhi trips across 36 nights, changing departure time reduced estimated exposure more on average than changing routes in all three seasons.

| Season | Change route only | Leave up to 2 hours later |
| --- | ---: | ---: |
| Winter | 0.72% | 7.41% |
| Summer | 0.65% | 3.48% |
| Monsoon | 0.58% | 2.74% |

These are mean reductions in **estimated walking exposure** relative to the fastest path at 23:00 IST. The timing comparison kept that path fixed and included leaving immediately. The study assumed fixed travel speeds and excluded exposure while waiting. [Driving and daytime commute results](docs/04-routing.md#morning-and-evening-departures) vary by time and season.

The exposure index sums **PM₂.₅ concentration × minutes** over road segments. Nearby streets can share a 1 km grid cell. Traffic, breathing rate and cabin filtration can change real exposure. Use the planner for comparisons, not medical advice or turn-by-turn navigation.

## Forecast performance

### Historical backtest · December 2026

The training archive covers December 2025 through November 2026, with **299,791 unflagged station-hours across 55 reporting locations**. The December 2026 backtest below compared the deployed LightGBM models with persistence, which repeats the last available reading.

| Forecast horizon | Station-hours | Model MAE ↓ | Persistence MAE ↓ | Interval coverage |
| --- | ---: | ---: | ---: | ---: |
| 1 hour | 13,903 | **29.0** | 29.8 | 75.1% |
| 3 hours | 13,410 | 47.0 | **46.8** | 79.7% |
| 6 hours | 12,753 | 61.8 | **57.1** | 83.0% |
| 24 hours | 12,506 | 56.8 | **50.1** | 76.9% |

MAE is mean absolute error in µg/m³. Lower is better. Coverage measures how often the calibrated interval contained the observed value, with a target of 80%. The model beat persistence only at one hour in this winter sample.

**Severe pollution remains the main limitation.** When observed PM₂.₅ reached 250 µg/m³ or more, one-hour coverage fell to **56.6%**. The separate probability shown in the app describes severe pollution at a nearby monitor. It does not estimate the chance that a particular route is safe.

### Live monitoring · 29 December 2026, 13:34 UTC

The first published forecast for each of **340 verified station-hours** covered the observed PM₂.₅ value **78.8%** of the time. Coverage was **86.7%** with one-hour-old OpenAQ inputs and **79.3%** with two-hour-old inputs. These groups overlap and include forecasts published during the target hour. No severe episodes were verified, so live severe-event performance remains unknown.

### Experimental calibration · offline only

In a [matched replay](MODEL_CARD.md#experimental-calibration), a separate adjustment for two-hour-old readings raised coverage from 75.3% to 84.3% but widened intervals by 22%. The live planner still uses the original adjustment.

[Model card and fallback results](MODEL_CARD.md) · [Forecast maps and station analysis](docs/figures/README.md) · [Live monitoring runs](https://github.com/Amansoni045/VayuPath/actions/workflows/monitor.yml)

## System architecture

[![Hourly air and weather data flow through Neon and trained models to a static planner. The browser calculates trips and a separate job monitors forecast accuracy.](docs/figures/architecture.svg)](docs/figures/architecture.svg)

The [hourly workflow](.github/workflows/collect.yml) verifies versioned [forecast assets](https://github.com/Amansoni045/VayuPath/releases/tag/planner-assets-v1) and [road tiles](https://github.com/Amansoni045/VayuPath/releases/tag/road-assets-v2) before publishing. The browser fetches nearby tiles and computes routes locally. It switches to a valid standby forecast if inputs expire early. Historical replay is opt-in.

### Can a visitor complete a trip?

Every 15 minutes, cron-job.org triggers [Playwright checks](https://github.com/Amansoni045/VayuPath/actions/workflows/browser.yml) on GitHub Pages and Vercel. Chrome searches for Barakhamba Road, plans a walk and a drive to India Gate, and checks the suggested time and route estimates.

Every five minutes, cron-job.org checks site and data availability and polls the [browser test status](https://vayupathncr.vercel.app/api/browser-health). The maintainer receives failure and recovery emails. A [controlled road data failure](docs/technical-writeup.md#9-how-do-we-detect-a-broken-trip) verified both notifications.

### Tech stack

| Layer | Tools and responsibilities |
| --- | --- |
| [Data pipeline](vayupath/collect.py) | Python, Psycopg and Neon PostgreSQL store timestamped observations and reject duplicate batches. |
| [Forecasting](vayupath/ml/live_model.py) | LightGBM quantiles, Ridge fallback corrections and conformal calibration estimate PM₂.₅ and uncertainty. |
| [Evaluation](docs/02-forecasting.md) | pandas, scikit-learn and MLflow support chronological backtests, feature comparisons and held-out station tests. |
| [Mapping and routing](docs/04-routing.md) | OSMnx builds road graphs. JavaScript runs Dijkstra on demand. Next.js, React and MapLibre render the planner. |
| [Operations](.github/workflows/monitor.yml) | GitHub Actions, Pages, Vercel and GitHub Issues handle publishing, data freshness, model drift and failure alerts. |

## Run locally

### Planner only

Use Node.js 22 and npm. A fresh checkout reads public forecasts and road tiles over the internet. You can try the planner without API keys, a database or model training.

```sh
git clone https://github.com/Amansoni045/VayuPath.git
cd VayuPath/frontend
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000). For a production build, stop the dev server and run `npm run build` in `frontend/`. The static export goes to `frontend/out/`. See [frontend configuration](docs/05-frontend.md) for local data overrides.

<details>
<summary><strong>Python environment and tests</strong></summary>

Run the following from the repository root with Python 3.12 and Node.js 22. The commands use a macOS or Linux shell. On macOS, LightGBM may need the OpenMP runtime from `brew install libomp`.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ml.txt -r requirements-routing.txt
python -m unittest discover -s tests
python -m unittest discover -s tests_ml
node --test routing/test-routing.mjs
```

The test suites use local fixtures and synthetic examples. The offline road builder needs OSMnx, while the browser only needs the prepared road tiles.

</details>

<details>
<summary><strong>Run the live browser checks</strong></summary>

With Node.js 22 and Google Chrome installed, run these commands from the repository root.

```sh
cd tests_browser
npm ci
npm test
```

The tests use both public deployments. Set `MOBILE=yes` to repeat the trip at a phone-sized viewport. See [browser monitoring](docs/05-frontend.md#live-browser-monitoring) for the alert drill.

</details>

<details>
<summary><strong>Collect live data in your own PostgreSQL database</strong></summary>

Use a dedicated PostgreSQL database and the `psql` client. The collector alone needs only `python -m pip install -r requirements.txt` in the activated environment.

Export `DATABASE_URL`, `OPENAQ_API_KEY` and `DATA_GOV_IN_API_KEY` in your shell. See [.env.example](.env.example) for the names. The collector reads process environment variables directly. Keep credentials out of Git and the frontend.

```sh
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f sql/schema.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f sql/live_accuracy.sql
python -m vayupath.collect
```

This writes one collection batch. Same-hour retries skip saved batches. For historical feature reconstruction, filter the `first_seen_pm25` and `first_seen_air` views by `available_at`. [Local forecast generation](docs/04-routing.md#local-forecasts-from-neon) requires trained models and additional data.

</details>

<details>
<summary><strong>Rebuild the research dataset and run a backtest</strong></summary>

With the Python environment active and `OPENAQ_API_KEY` exported, run from the repository root. The annual download makes many API requests. Completed 28-day sensor batches are cached, so rerunning the same command resumes the download.

```sh
python -m pip install -r requirements-eda.txt
python -m vayupath.history --start 2025-12-01 --end 2026-12-01 --output data/history_12m
python -m vayupath.clean_history data/history_12m
python -m vayupath.ml.weather
python -m vayupath.ml.backtest --folds 4
```

Explore the data with `python -m jupyter lab notebooks/01_air_quality_eda.ipynb`. The [cleaner](vayupath/clean_history.py) preserves missing hours and flags conflicting duplicates and flat sensor runs. Archive revisions and changes to the station registry can affect results.

This runs the offline research comparison. The December station table above uses a separate [calibration replay](docs/04-routing.md#live-station-calibration) with frozen models and additional December inputs.

</details>

## Data sources and further reading

- [OpenAQ](https://docs.openaq.org/) provides primary PM₂.₅ readings. [CPCB via data.gov.in](https://www.data.gov.in/resource/real-time-air-quality-index-various-locations) provides fallback averages for eligible forecasts at 1, 3 and 6 hours. Both channels can share upstream outages.
- [Open-Meteo](https://open-meteo.com/en/docs) supplies weather forecasts at one reference point per city. [OpenFreeMap](https://openfreemap.org/) serves the base map. Road and map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL.
- **Engineering notes** · [Data collection](docs/01-snapshots.md) · [Spatial validation](docs/03-spatial.md) · [Routing](docs/04-routing.md) · [Frontend](docs/05-frontend.md)
- **Severe pollution studies** · [Spike analysis](docs/06-spikes.md) · [Classifier evaluation](docs/07-severe.md) · [Episode scoring and monitoring](docs/08-episodes.md)
