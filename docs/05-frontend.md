# Week 5 · Departure planner

The Next.js app lives in `frontend/`. The collector workflow builds the static frontend under `/VayuPath` and publishes `frontend/out` with the four public data bundles. The new UI does not need a database connection or API keys.

**From → Use my current location** requests one browser location fix over HTTPS or localhost. The planner requests nearby road tiles and checks accuracy and distance locally. Tile requests reveal the approximate area to the host. It keeps the selected point in page memory and does not save it to Neon. Users can always search or pick a pin instead.

## Reading order

| File | What to understand |
| --- | --- |
| [app/page.jsx](../frontend/app/page.jsx) | How mode, map points, departure, flexibility and the slider update the planner |
| [components/TripForm.jsx](../frontend/components/TripForm.jsx) | Where users choose landmarks, map pins and time preferences |
| [components/Delhi.jsx](../frontend/components/Delhi.jsx) | The original vector illustration of Delhi |
| [lib/usePlannerData.js](../frontend/lib/usePlannerData.js) | How the browser reads compressed public files, refreshes live data and handles expiry |
| [lib/planner.js](../frontend/lib/planner.js) | How the existing road graph, departure search and route comparison connect |
| [components/Results.jsx](../frontend/components/Results.jsx) | How the fastest path determines the suggested time and why the slider only changes route choice |
| [lib/airLayer.js](../frontend/lib/airLayer.js) | How forecast cells become a transparent colour overlay |
| [lib/mapLayers.js](../frontend/lib/mapLayers.js) | How the street map and route lines are styled |
| [components/TripMap.jsx](../frontend/components/TripMap.jsx) | How MapLibre draws the map, handles clicks and updates layers |
| [components/Guide.jsx](../frontend/components/Guide.jsx) | Where people can check sources, limitations and replay data |
| [app/layout.jsx](../frontend/app/layout.jsx) and [app/globals.css](../frontend/app/globals.css) | Page metadata, global styles and mobile layout |

## Data flow

The browser loads nearby road tiles and fetches `live.json.gz` from the forecast directory. Replay explicitly loads `forecasts.json.gz`. MapLibre draws the OpenFreeMap Positron map based on OpenStreetMap. Route calculations use the existing modules in `routing/`.

The map starts at the recommended departure. Choosing a time previews that forecast. The departure chart divides the exposure index by trip minutes to show time-weighted PM₂.₅. Switch to Compare routes to include differences in trip length. PM₂.₅ colours represent estimated concentrations in µg/m³. An uncoloured cell has no estimate. The route index also accounts for travel duration. Forecast coverage and road coverage can differ.

## Local development

Run `npm ci` and `npm run dev` inside `frontend/`. Open [localhost](http://localhost:3000). By default the app reads deployed forecasts. For a local snapshot, follow [Local forecasts from Neon](04-routing.md#local-forecasts-from-neon).

## Configuration

`NEXT_PUBLIC_DATA_URL` optionally overrides the public data directory. Use a URL without a trailing slash and allow cross-origin reads if the data and app use different hosts. `NEXT_PUBLIC_BASE_PATH` optionally sets a deployment subpath such as `/VayuPath`. The build uses local road tiles when both manifests are present. Otherwise it loads roads from GitHub Pages, including on Vercel. Set `NEXT_PUBLIC_ROADS_URL` to override the road directory without a trailing slash. These settings are public. Keep all private credentials outside the frontend.

## Checks for the practical session

- Verify the static export and loading of the shared routing modules.
- Compare both modes against the existing planner with identical trips, forecasts and departure times.
- Check map attribution, missing cells, invalid endpoints and mobile performance.
- Check standby, expiry, manual replay and recovery when live data returns.

## Locating stops

Select From or To to search landmarks and roads, or enter latitude, longitude. A road search suggests one point along that road. Drag the marker before confirming to choose the exact spot. A direct map click can set either stop. The pin stays where you put it. The confirmation card moves out of the way, and Fit trip restores the route view on request. Coordinates stay internal. A nearby street name is a reference, not a verified postal address. Routing still snaps to a road node within 500 m.

The street index in `frontend/lib/streets.json` contains public road names and geometry derived from © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). To regenerate it from the OSMnx Central Delhi downloads in `cache/`, run `python -m vayupath.street_names`. Location queries run in the browser. No external address search key is needed.

The live header shows the forecast issue time in IST. The station card shows the observation time separately because readings can arrive late. Replay uses its historical timestamp.

## Comparing distinct routes

When the lowest-exposure path matches the fastest path at full preference, the planner tries a second search with a 35% penalty on shared edges. It shows a dashed comparison route only if at least 20% of the fastest path by time is avoided and the detour takes at most 35% longer. These are display heuristics. Both durations and exposure use the original, unpenalized minutes. The comparison can show higher exposure. The suggested departure still uses the fastest path.

## Six-city road tiles

Run `node routing/partition.mjs` from the project root with the combined walking and driving graphs in `data/ncr_roads/combined`. Then build the frontend. The generated `frontend/public/roads` directory is ignored by Git. Restore it before a fresh build with `tar -xf data/ncr_roads/roads-v2.tar -C frontend/public` after creating that directory. The Pages workflow verifies and restores [the archive](https://github.com/Amansoni045/VayuPath/releases/download/road-assets-v2/roads-v2.tar) before building Next.js. The original planner archive only has Central Delhi.

Each directed road belongs to its start tile. Border nodes keep the same ID across files. The browser loads a corridor first, then checks whether a missing tile could offer a faster path. This lower bound uses regional distance scales and the current speed caps (4.8 and 60 km/h). Revisit those assumptions before changing regions or speeds. Exposure comparisons search only the roads loaded for that trip. Street-name search remains concentrated in Central Delhi. The city shortcuts are sample points.

Run `node --test routing/test-routing.mjs`. The [archived tile benchmark](https://github.com/Amansoni045/VayuPath/tree/cc7db1770dd639e5a7ac76e58c7051b8bf18bed6/routing/benchmark-tiles.mjs) uses the same historical forecast for both graphs. Local file timings exclude network and rendering. The full build excludes route search, while the tiled time includes fastest-path search.

## Live browser monitoring

[Live browser checks](https://github.com/Amansoni045/VayuPath/actions/workflows/browser.yml) opens Pages and Vercel in headless Chrome. It searches for Barakhamba Road, confirms the map pin and plans a trip to India Gate. For walking and driving it compares the 30-minute and two-hour windows, verifies that the recommended row has the lowest displayed PM₂.₅, previews a later departure and checks route duration and exposure ranges. A valid backup forecast is accepted. Historical replay cannot pass this check.

To run against both public sites with Node.js 22 and Google Chrome installed, use `cd tests_browser && npm ci && npm test`. These checks exercise a single trip. They do not validate forecast accuracy or every road in NCR.

The external scheduler dispatches the workflow every 15 minutes, with a GitHub cron backup. Failed tests get one retry. The [Vercel health endpoint](https://vayupathncr.vercel.app/api/browser-health) reports HTTP 503 when the latest completed main run failed, started over 45 minutes ago or cannot be verified. The endpoint reads public GitHub run metadata without credentials. A separate cron-job.org check polls it every five minutes and emails the account owner on failure and recovery. An outage of GitHub or Vercel can also trigger the alert.

For an alert drill, manually run the workflow with `simulate_outage` checked. This blocks the driving manifest only inside the Pages test browser. Wait for the failure email, then run again with the box unchecked to verify recovery. If an unexpected alert arrives, open the failed run and check which site and step failed before changing the application.
