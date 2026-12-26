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
5. Keep the chosen path fixed and score 12 hourly departures from the forecast issue time. A grid ending at midnight covers 23:00–00:00. Only offsets 0, 2 and 5 use direct forecasts. The other nine use linear interpolation between adjacent forecast horizons. The long 6–24 h gap can hide spikes. An asterisk identifies these exploratory values. Missing endpoints block interpolation.

The prototype applies the departure-hour field throughout the trip. It can miss spatial variation along long roads and changes during longer trips. The summed lower and upper values are scenarios with no validated route-level coverage. The severe upper bound is separate. Compare trips within one mode. No breathing rate, cabin filtration or medical dose is assumed. The demo is unsuitable for turn-by-turn navigation.

## Later practical session

Use the project virtual environment and Node.js with the built-in test runner. The graph build downloads public road data. Replace RUN_ID with a completed Week 3 run containing the four exported grids.

```sh
python -m unittest discover -s tests -p test_roads.py
node --test routing/test-routing.mjs
python -m pip install -r requirements-routing.txt
python -m vayupath.roads data/history_12m/experiments/RUN_ID/grid
python -m http.server 8000 --bind 127.0.0.1 --directory routing
```

Open [the local preview](http://127.0.0.1:8000) in a browser supporting gzip DecompressionStream. Use `--grids-only` to refresh forecasts without downloading roads again. Before reporting results, verify both sample trips in both modes, inspect snapped points and measure compressed size, device memory and search latency on a phone. The timer covers the searches and exposure sums only.
