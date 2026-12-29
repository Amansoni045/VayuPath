# VayuPath technical case study

## Why departure time comes first

VayuPath started with a routing question. Could a slightly longer road through Delhi NCR reduce estimated exposure to PM₂.₅? The first working planner often returned the same path twice. Investigating that result changed the product.

In a [Central Delhi replay](04-routing.md#changing-departure-time-versus-changing-routes), 980 origin–destination pairs across 36 nights and two travel modes produced 70,560 comparisons. On winter walks starting at 23:00 IST, changing roads reduced estimated exposure by **0.72%** on average. Keeping the fastest path and allowing up to two hours of flexibility reduced it by **7.41%**.

The planner now compares departure times first. It keeps the path fixed, includes leaving immediately and then lets users compare routes at the chosen time. That separates the effect of timing from the effect of a detour. The replay assumed fixed speeds, excluded exposure while waiting and used forecasts as a proxy for what people breathed.

[Live planner](https://amansoni045.github.io/VayuPath/) · [Architecture](figures/architecture.svg) · [Model card](../MODEL_CARD.md)

## 1. Was the routing algorithm broken?

The [route search](../routing/routes.mjs) uses Dijkstra twice. The first search minimizes travel time. At the cleanest slider setting, the second minimizes the sum of **segment minutes × estimated PM₂.₅**. If concentration is constant, both objectives rank paths identically. Even a cleaner road can lose its advantage if it takes longer.

The [November replay](04-routing.md#why-the-estimated-savings-are-small) examined individual junctions. On the 1 km grid, **89.49% of walking junctions** with multiple destinations assigned the same concentration to every outgoing road. Three experiments tested whether changing the model would change the route.

| Experiment | Evidence | Decision |
| --- | --- | --- |
| Update pollution as the hour changes | Mean walking savings moved from 1.36% to 1.34%. In 22 cases, the preferred route became worse than the fastest path. | Keep the departure-time estimate and flag long trips as a limitation. |
| Reduce grid spacing to 250 m | Tied walking junctions fell to 63.95%. Reselecting paths on the finer grid yielded 1.16% estimated savings. | Keep the 1 km grid. Both maps relied on the same 53 monitors. |
| Add road density, road class, industrial land and green cover | Across 136,947 matched predictions, all four features raised mean absolute error from 38.999 to 39.186 µg/m³. Density alone reduced it to 38.902. | Retain inverse distance weighting. Reoptimising on the density-adjusted field gained less than 0.001 percentage points per mode. |

The [land-use pilot](04-routing.md#land-use-pilot) reused validation windows. Independent roadside measurements would be needed to establish whether a finer map captures real street-level differences.

## 2. What happens when a monitor stops reporting?

An hourly job can retrieve an old observation. The [collector](../vayupath/collect.py) stores measurement and retrieval times separately and skips completed city batches on retries. The forecast pipeline checks input age again before publication.

Neon lacked continuous station histories for the full set of research features. The [deployed LightGBM models](../vayupath/ml/live_model.py) therefore use weather, location, time and the last available reading. Training hides that reading every fifth hour to simulate outages. In the December replay, removing it increased one-hour mean absolute error (MAE) from **29.0 to 76.7 µg/m³**.

CPCB averages have a different time basis from hourly observations. A separate Ridge model learned a correction to the weather-based median. In a [small archive comparison](04-routing.md#model-limitations), it reduced six-hour MAE from 72.8 to 35.0 µg/m³ but increased 24-hour MAE from 73.5 to 77.7. The pipeline applies the correction only at 1, 3 and 6 hours. Each horizon had just seven to nine test times, so the result needs validation in other seasons.

## 3. Historical backtest — did the forecast beat persistence?

Only at one hour in the [December 2026 comparison](../MODEL_CARD.md#historical-station-performance). Persistence repeats the last available reading. On matched station-hours, the model achieved **29.0 versus 29.8 µg/m³** at one hour, but **61.8 versus 57.1** at six hours. Fresh readings clearly helped relative to an outage. The comparison with persistence showed how much value the model added beyond the reading itself.

[Rolling backtests](02-forecasting.md) respect time order. [Spatial folds](03-spatial.md) hide entire stations to test estimates away from monitors. For interval evaluation, each day's calibration used earlier targets with a seven-hour allowance for reporting and quality checks. The final calibration used December data, so this replay cannot establish future coverage for those frozen settings.

## 4. Why measure severe episodes separately?

In the December 2026 historical backtest, the one-hour interval contained **75.1%** of observations overall and only **56.6%** during hours at or above 250 µg/m³. In those severe hours the model underestimated concentration by 50.9 µg/m³ on average. Widening an interval can improve coverage while leaving that bias intact.

The app displays a calibrated probability for a nearby station when inputs support it. A separate [warning simulation](08-episodes.md#primary-evaluation) groups repeated warnings into episodes. It rearms after three consecutive hours below the threshold without a warning. Gaps break the sequence.

**Detection can come late.** In the October–November 2026 development replay, the filtered neighbour rule detected 850 of 969 episodes and produced 1,141 unmatched notifications. Recall was 87.7% and precision was 42.7%. Among 413 confirmed starts, 76 received a new notification, 223 already had an active warning and 114 had no warning. Counting any overlap as detection can hide missed beginnings.

**Why reject a model with fewer false alarms?** In a separate [November 2025 experiment](08-episodes.md#combined-weather-transport-and-fire-replay), adding boundary layer height, wind-weighted upwind readings and NASA FIRMS fire detections reduced unmatched notifications from 766 to 693. Missed episodes rose from 123 to 149. Avoiding additional misses took priority, so the existing model stayed.

These simulations measure warning behaviour. They cannot establish the calibration of the displayed probability or the number of alerts users received.

## 5. How does routing scale without an always-on server?

[GitHub Actions](../.github/workflows/collect.yml) publishes forecasts and prepared road tiles. The browser loads a corridor between stops. If an unexplored road could still beat the fastest path under the speed assumptions, the [tile loader](../routing/tiles.mjs) expands the search and reuses the graph already in memory.

The stopping rule bounds **travel time**. A slower, cleaner path could still exist outside the loaded tiles. The route comparison therefore covers the available network. For timing, the browser interpolates only cells touched by the fastest path, avoiding repeated work across the full grid.

## 6. Live monitoring — how much warning did people have?

The [29 December snapshot](../MODEL_CARD.md#live-evidence-and-limits) showed **78.8% coverage across 340 verified station-hours** using the first publication for each. Fresh inputs covered 86.7% of 158 observations and delayed inputs covered 79.3% of 246. Some station-hours appeared in both groups.

Publication time changed the interpretation. Only **159** scored forecasts were available by the start of the target hour. All used two-hour-old readings. That subset covered 89.9% of observations and produced zero simulated false alerts. Including forecasts published during the hour brought the simulated false alert count to 12. With no verified severe episodes, this snapshot cannot tell us how often the system would miss a spike.

## 7. Offline experiments — what did wider intervals buy?

A [27–29 December replay](../MODEL_CARD.md#experimental-calibration) held 1,302 station-hours fixed and tested a separate interval adjustment for two-hour-old readings. Coverage rose from **75.3% to 84.3%**, while mean width grew from **84.7 to 103.5 µg/m³**. The point forecast stayed the same. We kept the production adjustment because the short replay did not establish that the extra width would be worthwhile across seasons.

**PM10 quality check.** A separate diagnostic flagged hours when observed PM₂.₅ exceeded twice the same station’s PM10. We retained the readings and compared severe coverage with and without flagged hours. Missing PM10 left the hour unchecked. The flag identifies a mismatch for review. Using a measurement from the target hour as a forecast input would leak future information.

## What would justify a model change?

Freeze the candidate before testing on an untouched period. Compare it with persistence on identical station-hours, report interval width alongside coverage and count missed starts separately from missed episodes. The [live scoring job](../vayupath/ml/live_accuracy.py) separates predictions published before the target hour from those published during it. That distinction matters when the goal is to give someone enough time to change a trip.
