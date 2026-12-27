# Week 4 · Route choice and departure time

## Reading order

| File | Main question |
|---|---|
| [roads.py](../vayupath/roads.py) | How do OSM intersections and road segments become a compressed directed graph? |
| [forecast.mjs](../routing/forecast.mjs) | Which cell and forecast hour apply to a road? |
| [graph.mjs](../routing/graph.mjs) | How do endpoints snap to nearby road nodes? |
| [queue.mjs](../routing/queue.mjs) | How does a min-heap find the cheapest pending node? |
| [routes.mjs](../routing/routes.mjs) | How does changing the cost change the path? |
| [index.html](../routing/index.html), [style.css](../routing/style.css), [preview.mjs](../routing/preview.mjs) | How does the browser compare paths and departure hours? |
| [test_roads.py](../tests/test_roads.py), [test-routing.mjs](../routing/test-routing.mjs) | What can go wrong with missing data, directed roads and time alignment? |
| [requirements-routing.txt](../requirements-routing.txt) | Which dependency is needed only for the offline graph build? |

## Follow a trip

1. The Python builder prepares separate walk and drive networks from [OpenStreetMap](https://www.openstreetmap.org/copyright). It writes gzip files under the ignored `routing/data/` directory. The default box covers central Delhi for a small first download. A custom box accepts west, south, east and north coordinates. Check graph size and memory before expanding coverage.
2. The browser loads the chosen network. Each road stores its start, end, length in metres, assumed speed in km/h, road class, midpoint and intermediate bends. Walking uses 4.8 km/h. Driving speeds vary by road class. These are estimates without traffic or turn delays. Node snapping searches nearby coordinate buckets up to 500 m. Trips exclude the walk from a selected point to its snapped node.
3. Convert the road midpoint to a grid index. The first Dijkstra search minimizes minutes. The second uses `minutes × ((1 − p) + p × PM2.5 / 100)`. The slider sets p from 0 to 1. At 1 the result minimizes estimated cumulative exposure on supported roads. The 100 is a scaling choice for intermediate preferences. The slider does not enforce a hard detour limit.
4. In a synthetic example, two minutes at 200 gives an index of 400. Three minutes at 50 gives 150. The extra minute reduces this example's index by 62.5%. The two paths can also coincide. Missing cells exclude a road from pollution-based search. The fastest route still uses all roads, and a missing estimate suppresses the percentage comparison.
5. Pick a preferred departure and allow 30, 60 or 120 minutes of delay. Score the fastest path every 30 minutes, including the preferred time. The full replay option samples hourly from the selected start. Stop at the 12-hour boundary. Ties favour leaving earlier. A missing baseline prevents a recommendation. Overlapping exposure ranges flag uncertainty, without assigning a probability to the savings.
6. Compare routes at the recommended time. Changing the slider affects only the route comparison. The timing percentage compares against the preferred departure on the fastest path. The routing percentage compares against the fastest path at the selected time. Waiting exposure is excluded.

A grid ending at midnight covers 23:00–00:00. Only offsets 0, 2 and 5 use direct forecasts. The other nine use linear interpolation between adjacent forecast horizons. The long 6–24 h gap can hide spikes. An asterisk identifies these exploratory values. Missing endpoints block interpolation.

The prototype applies the departure-hour field throughout the trip. It can miss spatial variation along long roads and changes during longer trips. The summed lower and upper values are scenarios with no validated route-level coverage. The severe upper bound is separate. Compare trips within one mode. No breathing rate, cabin filtration or medical dose is assumed. The demo is unsuitable for turn-by-turn navigation.

## Replay alerts and freshness

The issue time and age refer to the forecast file. They do not measure collector uptime or the age of station readings. The browser updates the age every minute. All alerts are in-app replay examples.

For each departure, check each road segment on the fastest path. At the recommended time also check the alternative route. A peak PM₂.₅ estimate of at least 250 µg/m³ triggers the project's severe warning. If only the standard upper bound reaches that threshold, show “possible”. The separate experimental scenario and the cumulative exposure index do not trigger alerts. Missing cells prevent complete assessment. This is not a regulatory AQI classification.

## Historical evaluation

These results summarise completed offline experiments. The one-off scripts and raw outputs are no longer part of the project.

The browser search agreed with NetworkX on optimal cost or unreachability for 5,000 cases across 100 synthetic directed graphs and five slider settings.

### Central Delhi trip sample

Seed 42 samples 1,000 distinct ordered pairs of coordinates shared by both networks. Each pair gets the same three departures in each mode, using direct +1 h, +3 h and +6 h forecasts. The slider is set to 100. For each departure, compare the lowest estimated exposure path against the fastest path within that mode. Average the individual percentage reductions and extra minutes, including zero savings. If either mode lacks a valid comparison, exclude that pair and departure from both averages.

These trips sample road nodes uniformly. They do not represent actual travel demand. Forecasts stay fixed at departure values even on long trips, and road speeds are assumed.

### Historical replay, 21–22 November 2026

The 23:00 IST snapshot supplied departures at 23:00, 01:00 and 04:00. The graphs shared 13,257 coordinates. Driving was unreachable for 20 of the 1,000 pairs, leaving 980 pairs and 2,940 comparisons per mode.

| Mode | Mean estimated reduction | Median reduction | Mean extra time | Cases saving at least 5% |
|---|---:|---:|---:|---:|
| Walk | 1.36% | 0.26% | 1.18 min | 213 (7.24%) |
| Drive | 1.14% | 0.00% | 0.27 min | 228 (7.76%) |

The fastest walk averaged 90.4 minutes. In 2,100 of the 2,940 walking cases it exceeded one hour, so the fixed departure forecast is a significant limitation.

### Why the estimated savings are small

The following checks used the same 2,940 paired departures per mode.

| Diagnostic | Walk | Drive |
|---|---:|---:|
| Mean reduction in time-weighted PM₂.₅ concentration | 2.44% | 2.34% |
| Mean travel time increase | 1.18% | 1.33% |
| Junctions with identical outgoing estimates, 1 km | 89.49% | 89.50% |
| Junctions with identical outgoing estimates, 250 m | 63.95% | 62.75% |
| Exposure savings on original routes, scored hourly at 1 km | 1.34% | 1.14% |
| Exposure savings on original routes, scored at 250 m | 0.78% | 0.98% |
| Exposure savings after selecting routes at 250 m | 1.16% | 1.12% |

The junction check covers nodes with at least two distinct outgoing destinations, averaged over the three departures. Roads inherit their midpoint's forecast. Road class affects speed, but there is no local traffic pollution term. The finer grid uses the same 53 station forecasts and five-neighbour IDW. The last two rows use the same 250 m field to isolate the effect of changing routes. Only roadside observations could establish whether the extra detail improves accuracy.

The hourly check holds both original paths fixed and splits road time at hour boundaries. It interpolates between available forecast horizons, including the long +6 h to +24 h gap. In 22 walking cases the previously preferred path scored worse than the fastest path. All drives finished within the first forecast hour. These are separate sensitivity checks on one historical issue. The browser still uses the original 1 km departure-hour field.

## Seasonal route comparison

The seasonal replay used these settings.

- Use the same 980 origin–destination pairs across all months. Each issue has three departures at 23:00, 01:00 and 04:00 IST, matching the direct +1 h, +3 h and +6 h forecasts. Keep the forecast fixed throughout each trip for consistency with the original comparison.
- Sample 12 nights per season in 2026. Winter covers January–February, summer March–May and monsoon June–September. Space the choices evenly through eligible nights within each month. Exclude month-end issues so all departures fall in the same local month. Require available lag inputs from at least 35 stations overall and three in the road network's bounding box.
- Fit the full median LightGBM model each month for each of the three horizons, using only labels ready before the monthly test window. The earlier station accuracy reports required a recorded target. Here a station can contribute a forecast even if its future observation is missing. This matters especially at 23:00, when the winter sample lacks corresponding +1 h observations for verification.
- Use the same 1 km grid, five-neighbour IDW and road speeds as the original comparison. Cache the fastest path within each batch. Run the project's Dijkstra again for each pollution field to minimise estimated exposure. Include unchanged routes in every mean.

### Seasonal results for 2026

Each season and mode has 35,280 comparisons (980 pairs × 12 nights × 3 departures). The same locations recur across dates. Each percentage compares estimated exposure against the fastest route for that trip.

| Season | Walking reduction | Extra walking time | Driving reduction | Extra driving time |
|---|---:|---:|---:|---:|
| Winter | 0.55% | 30.4 s | 0.31% | 4.3 s |
| Summer | 0.48% | 28.9 s | 0.29% | 3.7 s |
| Monsoon | 0.43% | 25.2 s | 0.28% | 4.1 s |

Excluding 23:00 lowered estimated savings in every group but preserved the ordering. Winter, summer and monsoon averaged 0.46%, 0.40% and 0.35% on foot, and 0.25%, 0.24% and 0.23% by car. Nightly ranges overlap across seasons. These are model estimates for the sampled nights with fixed travel speeds, so the differences alone cannot establish a seasonal effect or predict daytime commute savings.

## Local preview

Use the project virtual environment and Node.js with the built-in test runner. The graph build downloads public road data. Replace RUN_ID with a completed Week 3 run containing the four exported grids.

```sh
python -m unittest discover -s tests -p test_roads.py
node --test routing/test-routing.mjs
python -m pip install -r requirements-routing.txt
python -m vayupath.roads data/history_12m/experiments/RUN_ID/grid
python -m http.server 8000 --bind 127.0.0.1 --directory routing
```

Open [the local preview](http://127.0.0.1:8000) in a browser supporting gzip DecompressionStream. Use `--grids-only` to refresh forecasts without downloading roads again. Before reporting results, verify all three sample trips in both modes, inspect snapped points and measure compressed size, device memory and search latency on a phone.

## Land-use pilot

The pilot used the January 2026 [Northern Zone](https://download.geofabrik.de/asia/india/northern-zone/) and [Central Zone](https://download.geofabrik.de/asia/india/central-zone/) extracts from Geofabrik. Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL.

Within 500 m of each station and road midpoint (road locations rounded to 100 m), measure motor-road length per km², the share of road length classified as motorway through secondary, and mapped industrial and green area fractions. Union polygons within each class to avoid double counting. Green includes mapped parks and gardens and is a proxy for vegetation. Imported polygons are repaired before clipping. These features do not measure traffic or emissions directly.

For each spatial fold, fit Ridge on donor stations only. The target is each station's typical log PM₂.₅ deviation from the simultaneous donor median over 28 prior days, respecting the label availability delay. Multiply the existing IDW prediction by the exponential of the local fitted score minus the weighted donor score. This is an experimental point correction. Intervals have not been recalibrated.

Across six weekly holdouts, 55 sites and 136,947 matched predictions, MAE in µg/m³ was 38.999 for IDW, 38.902 for road density, 39.004 for major road share, 39.189 for industrial share, 39.071 for green share and 39.186 for all four. Density improved five of six weeks. These are exploratory comparisons on reused validation windows.

The route pilot sampled every fifth matched pair (196 pairs, three departures, two modes) from 21–22 November. Estimated walk/drive savings were 1.302%/1.365% for IDW, 1.302%/1.364% for density and 1.297%/1.264% for all four. Scoring both paths on the density field, reoptimising improved savings by less than 0.001 percentage points in each mode. Retain IDW pending independent roadside measurements and fresh test dates.

## Changing departure time versus changing routes

The departure study used monthly +24 h median forecasts to extend the comparison.

The same 980 pairs × 36 nights × two modes give 70,560 comparisons. Both strategies start with the fastest path at 23:00 IST. Change only the route at 23:00, or keep that path and choose the lowest estimated exposure among hourly departures through 10:00. Include the option to leave immediately.

| Season | Mode | Route only | Up to 2 h later | All 12 options | Mean delay with 12 options |
|---|---|---:|---:|---:|---:|
| Winter | Walk | 0.72% | 7.41% | 14.76% | 4.25 h |
| Winter | Drive | 0.42% | 7.52% | 14.94% | 4.27 h |
| Summer | Walk | 0.65% | 3.48% | 4.57% | 1.57 h |
| Summer | Drive | 0.40% | 3.53% | 4.63% | 1.63 h |
| Monsoon | Walk | 0.58% | 2.74% | 20.17% | 4.66 h |
| Monsoon | Drive | 0.39% | 2.77% | 20.26% | 4.67 h |

On a fixed route with constant speeds, linearly interpolating total exposure is equivalent to interpolating each segment. Only 23:00, 01:00 and 04:00 are direct predictions. Later hours interpolate towards +24 h. The two-hour and five-hour results were checked against the stored direct forecasts. These estimates exclude waiting exposure and use the same forecasts to select and score departures. They do not establish realised savings. Winter 23:00 forecasts lack matching observations.

## Morning and evening departures

The commute study used separate monthly +1, +2 and +3 hour median models. The +2 h model was experimental.

Use the same 980 paths per mode. Start at 07:00, 08:00, 17:00 or 18:00 IST and allow departure up to 30, 60 or 120 minutes later, including leaving immediately. Require coverage at all four starts (35 stations overall and three local). This leaves 37 winter, 66 summer and 97 monsoon dates in 2026. Entries below are mean estimated percentage savings for walking / driving relative to leaving immediately.

| Season | Period | 30 min | 60 min | 120 min |
|---|---|---:|---:|---:|
| Winter | Morning | 1.06 / 1.07 | 2.12 / 2.13 | 2.65 / 2.67 |
| Winter | Evening | 0.85 / 0.83 | 1.69 / 1.67 | 1.70 / 1.67 |
| Summer | Morning | 0.95 / 0.96 | 1.91 / 1.92 | 6.63 / 6.67 |
| Summer | Evening | 0.73 / 0.72 | 1.46 / 1.44 | 1.84 / 1.80 |
| Monsoon | Morning | 1.85 / 1.86 | 3.71 / 3.72 | 5.87 / 5.90 |
| Monsoon | Evening | 1.48 / 1.45 | 2.96 / 2.90 | 2.99 / 2.92 |

With fixed travel times and a single departure-hour pollution field throughout the trip, half-hour interpolation yields exactly half the 60-minute savings at 30 minutes. These are same-forecast comparisons excluding waiting exposure. Actual conditions and traffic can change during the trip.

## Local forecasts from Neon

Keep the hourly collector running. Use the existing road files, historical replay, 12-month hourly CSV and archived weather cache. Install `requirements-ml.txt` and put `DATABASE_URL` in the project-root `.env`. Run these from the repository root.

```sh
.venv/bin/python -m vayupath.ml.live_model
.venv/bin/python -m vayupath.ml.live --watch
```

Train once. The watcher reads Neon in a read-only transaction every ten minutes and replaces `routing/data/live.json.gz` only after all four horizons succeed. Omit `--watch` for one update. In another terminal, serve only the public folder.

```sh
.venv/bin/python -m http.server 8000 --bind 127.0.0.1 --directory routing
```

Open [the planner](http://127.0.0.1:8000/) or [the historical replay](http://127.0.0.1:8000/?replay). The browser checks once a minute. If any input expires within an hour of issue, the pipeline also builds a standby forecast using only inputs that stay valid for the full hour. It can reuse station coordinates with weather alone, without expired measurements. The browser switches all horizons together on expiry. If both forecasts expire or are missing, recommendations pause until fresh data arrives. Replay is only available by explicit selection. The local forecast process needs the computer on. The cloud collector runs independently.

### Model limitations

The live model uses the same LightGBM quantiles and IDW as the research pipeline with fewer inputs because Neon lacks continuous hourly lags. It trains on the historical hourly series with a one-hour lag and hides that lag every fifth hour to simulate outages. Live OpenAQ latest measurements and current weather forecasts can differ from those hourly values and archived forecast vintages. When a city has no usable OpenAQ reading, its fresh CPCB averages can adjust the weather-based median at 1, 3 and 6 hours. At 24 hours the fallback uses weather, location and time only. Both sources expire after three hours. The browser lists hours using CPCB.

The slopes and intercepts in `cpcb_ridge.json` come from a separate Ridge regression per horizon (standardized CPCB average, alpha 10). The target is measured PM₂.₅ minus the weather-only prediction. The live calculation adds the fitted residual to the median and clips at zero. The original bounds expand if needed to contain the adjusted median. This produces the raw CPCB bounds used in calibration below.

The [archived CPCB snapshots](https://github.com/HalcyonVector/AQI-Network-Integrity-System/tree/076c6b8ef9020b7f1b3d83c9408caf432c4ef8f6/data/raw) were paired with clean OpenAQ hourly targets at unique same-city monitors within 150 m. Forecasts used the first half-past UTC hour at or after retrieval and archived Open-Meteo weather. Training targets ended before 13 December 2026 UTC. Test issues started 14 December. Across nine test times, MAE changed from 68.48 to 47.34 at 1h, 74.05 to 55.11 at 3h and 72.78 to 35.00 at 6h. The 24h experiment worsened MAE from 73.46 to 77.68, so that correction is excluded. This small winter sample informed model selection. It is not independent evidence of year-round performance.

## Live station calibration

Run `.venv/bin/python -m vayupath.ml.calibrate_live` with the frozen November models, the December hourly observations and archived weather under `data/live_validation_dec26`, and the December [archive CSVs](https://github.com/HalcyonVector/AQI-Network-Integrity-System/tree/076c6b8ef9020b7f1b3d83c9408caf432c4ef8f6/data/raw) under `data/cpcb_validation_dec26/076c6b8e`. It writes `interval_backtest.csv` beside the hourly data and refits `live_intervals.json` on all eligible observations for future use.

At each UTC midnight the backtest uses only earlier targets with a seven-hour allowance for reporting and flat-run detection. Each source and horizon needs 100 calibration rows across at least three issue times. OpenAQ and simulated outages use the same station-hours with a one-hour lag or masked input, starting tests on December 8. CPCB uses post-Ridge-training observations from December 14 and tests from December 17.

The score is absolute median error divided by the square root of the raw interval width (minimum width 10). The radius uses rank ceil(0.8 × (n + 1)). Multiply by the same scale at inference, keep the median fixed and clip the lower bound at zero. A first pass narrowed CPCB intervals too far, so CPCB also retains the original bounds. This rule was selected on these dates and needs independent validation.

December station coverage increased from 56.4% to 81.3% across 105,681 scenario predictions. Mean width rose from 158.6 to 196.8 µg/m³. The pooled result depends on the simulated outage mix. The 24-hour result was 77.7%. The CPCB subset spans only four to five test times per horizon. These are retrospective station results. Coverage for future dates, unmonitored grid cells, interpolated departures and complete routes remains unverified.

### Route interval replay

Run `.venv/bin/python -m vayupath.ml.calibrate_routes` with Node, the road graphs and the December station and weather data above. This rewrites `route_intervals.json`. The live generator publishes the saved factors with new grids. They stay fixed until refitted.

For 200 seeded pairs of fastest paths per mode, compare predicted exposure against clean hourly monitor readings interpolated to road cells. Split travel time at the hour boundary. These are proxy exposures, with shared stations and spatial smoothing on both sides. They cannot establish personal exposure coverage.

Each UTC day uses the last 24 eligible forecast times with 13 hours for all trips to finish plus the station reporting delay. Fit the finite-sample 80th percentile of absolute error divided by the corresponding side of the interval, separately by mode, source and immediate versus later departure. Limit factors to 0.85–1.10 to moderate swings across correlated trips. Leave CPCB, half-hour offsets and trips outside 2–120 minutes unchanged. Alternative paths use the same factors but were not evaluated separately.

After warm-up, December 12–22 had 84 complete issue times and 12 hourly departures per trip. OpenAQ scenario coverage changed from 83.58% to 79.96% walking and 83.86% to 80.25% driving. Mean widths fell 4.2% and 4.5%. Weather-only coverage changed from 91.03% to 82.79% and 91.09% to 83.05%. These dates informed the adjustment limits. The comparison evaluates rolling refits, not the final frozen factors on independent dates.
