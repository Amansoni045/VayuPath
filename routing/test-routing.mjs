import test from "node:test"
import assert from "node:assert/strict"
import { exposure, nearbyRisk, chanceLabel, cellIndex, departureOffsets, departureOptions, hourlyForecast, forecastAt, forecastAge, pollutionAlert, liveReady, activeForecast } from "./forecast.mjs"
import { buildGraph, nearestNode } from "./graph.mjs"
import { MinQueue } from "./queue.mjs"
import { compareRoutes, differentRoute } from "./routes.mjs"
import { loadTripGraph, nearbyKeys, tileKey } from "./tiles.mjs"

const layout = { origin_lon_lat: [77, 28], step_lon_lat: [0.01, 0.01], width: 2, height: 1 }
const nodes = [[77, 28], [77.005, 28], [77.01, 28]]
const roads = [
  [0, 2, 1000, 30, "primary", nodes[0], []],
  [0, 1, 750, 30, "secondary", nodes[2], []],
  [1, 2, 750, 30, "secondary", nodes[2], []]
]
const graph = buildGraph({ nodes, roads }, layout)

function grids() {
  return [1, 3, 6, 24].map((hour, i) => {
    const value = [50, 30, 40, 76][i]
    return {
      issue_utc: "2026-11-21T17:30:00Z",
      horizon_hours: hour,
      cells: [[200, 150, 250, 1], [value, value - 10, value + 10, 2]],
      severe: { cell_upper: { 1: 300 } }
    }
  })
}

test("lowest cost leaves the queue first", () => {
  const queue = new MinQueue()
  for (const value of [5, 2, 9, 1, 4, 1]) queue.push(value, value)
  assert.deepEqual(Array.from({ length: 6 }, () => queue.pop().cost), [1, 1, 2, 4, 5, 9])
})

test("snap nearby points and reject distant ones", () => {
  assert.equal(nearestNode(graph, [77.0099, 28]), 2)
  assert.equal(nearestNode(graph, [77.2, 28]), null)
  assert.equal(cellIndex(layout, nodes[2]), 1)
  assert.equal(cellIndex(layout, [78, 28]), -1)
})

test("one extra minute saves 62.5 percent in the synthetic network", () => {
  const air = hourlyForecast(grids(), 0)
  const result = compareRoutes(graph, 0, 2, air)
  assert.equal(result.fastest.minutes, 2)
  assert.equal(result.fastest.exposure.estimate, 400)
  assert.equal(result.extraMinutes, 1)
  assert.equal(result.savedPercent, 62.5)
  assert.deepEqual(result.alternative.exposure, { estimate: 150, lower: 120, upper: 180, severe: 900 })
  assert.equal(compareRoutes(graph, 0, 2, air, 0.1).extraMinutes, 0)
  assert.equal(compareRoutes(graph, 0, 2, air, 0).savedPercent, 0)
})

test("respect one-way edges and invalid endpoints", () => {
  const air = hourlyForecast(grids(), 0)
  assert.throws(() => compareRoutes(graph, 2, 0, air), /connected/)
  assert.throws(() => compareRoutes(graph, 0, 0, air), /different/)
  assert.throws(() => compareRoutes(graph, null, 2, air), /500 m/)
})

test("missing air is never free exposure", () => {
  const air = hourlyForecast(grids(), 0)
  air.cells[0] = null
  const result = compareRoutes(graph, 0, 2, air)
  assert.equal(result.fastest.exposure, null)
  assert.equal(result.savedPercent, null)
  assert.equal(result.alternative.minutes, 3)
  air.cells[1] = null
  assert.equal(compareRoutes(graph, 0, 2, air).alternative, null)
})

test("compare twelve departure hours on the same route across midnight", () => {
  const maps = grids()
  const route = compareRoutes(graph, 0, 2, hourlyForecast(maps, 0)).alternative
  const { best, options } = departureOptions(route, maps)
  assert.equal(options.length, 12)
  assert.equal(best, options[2])
  assert.equal(best.departure.toISOString(), "2026-11-21T19:30:00.000Z")
  assert.equal(best.interpolated, false)
  assert.equal(options[1].interpolated, true)
  assert.equal(options[1].exposure.estimate, 120)
  assert.equal(options[11].exposure.estimate, 156)
})

test("missing anchors block interpolation and invalid intervals are rejected", () => {
  const maps = grids()
  maps[1].cells[1] = null
  assert.equal(hourlyForecast(maps, 1).cells[1], null)
  assert.equal(hourlyForecast(maps, 2).cells[1], null)
  assert.equal(hourlyForecast(maps, 0).cells[1].estimate, 50)
  maps[0].cells[0][1] = 300
  assert.throws(() => hourlyForecast(maps, 0), /Invalid pollution/)
})

test("empty heap can be reused after removing its only entry", () => {
  const queue = new MinQueue()
  assert.equal(queue.pop(), undefined)
  for (const node of [7, 9]) {
    queue.push(node, 0)
    assert.deepEqual(queue.pop(), { node, cost: 0 })
    assert.equal(queue.pop(), undefined)
  }
})

test("snapping includes exactly 500 metres but rejects 501 metres", () => {
  const isolated = buildGraph({ nodes: [[0, 0]], roads: [] }, layout)
  assert.equal(nearestNode(isolated, [0, 500 / 111195]), 0)
  assert.equal(nearestNode(isolated, [0, 501 / 111195]), null)
})

test("invalid road times cannot enter the graph", () => {
  for (const speed of [0, -1, NaN]) {
    const road = [0, 1, 500, speed, "primary", nodes[0], []]
    assert.throws(() => buildGraph({ nodes, roads: [road] }, layout), /Invalid road time/)
  }
})

test("equal travel times still allow the lower exposure path", () => {
  const direct = [0, 2, 1500, 30, "primary", nodes[0], []]
  const tied = buildGraph({ nodes, roads: [direct, ...roads.slice(1)] }, layout)
  const result = compareRoutes(tied, 0, 2, hourlyForecast(grids(), 0))
  assert.equal(result.fastest.minutes, 3)
  assert.equal(result.extraMinutes, 0)
  assert.equal(result.alternative.exposure.estimate, 150)
  assert.deepEqual(result.alternative.edges.map(edge => edge.to), [1, 2])
})

test("Dijkstra improves a tentative path and skips the stale entry", () => {
  const network = buildGraph({
    nodes: [...nodes, [77.011, 28]],
    roads: [
      [0, 2, 2000, 30, "primary", nodes[0], []],
      ...roads.slice(1),
      [2, 3, 1000, 30, "primary", nodes[2], []]
    ]
  }, layout)
  const result = compareRoutes(network, 0, 3, hourlyForecast(grids(), 0))
  assert.equal(result.fastest.minutes, 5)
  assert.deepEqual(result.fastest.edges.map(edge => edge.to), [1, 2, 3])
})

test("reject invalid slider weights and departure offsets", () => {
  const air = hourlyForecast(grids(), 0)
  for (const weight of [-0.1, 1.1, NaN]) {
    assert.throws(() => compareRoutes(graph, 0, 2, air, weight), /Invalid route preference/)
  }
  for (const offset of [-1, 0.5, 12]) {
    assert.throws(() => hourlyForecast(grids(), offset), /departure offset/)
  }
})

test("zero exposure is valid but cannot be a percentage denominator", () => {
  const maps = grids()
  maps[0].cells[0] = [0, 0, 0, 1]
  const result = compareRoutes(graph, 0, 2, hourlyForecast(maps, 0))
  assert.equal(result.fastest.exposure.estimate, 0)
  assert.equal(result.alternative.exposure.estimate, 0)
  assert.equal(result.savedPercent, null)
})

test("no departure recommendation when the entire route lacks forecasts", () => {
  const maps = grids()
  const route = compareRoutes(graph, 0, 2, hourlyForecast(maps, 0)).fastest
  for (const grid of maps) grid.cells[0] = null
  const { options, best } = departureOptions(route, maps)
  assert.equal(best, null)
  assert.equal(options.length, 12)
  assert.ok(options.every(option => option.exposure === null))
})

test("delay stays within the selected window on the fixed path", () => {
  const path = { edges: [{ cell: 1, minutes: 3 }] }
  for (const minutes of [30, 60, 120]) {
    const { options, best, savedPercent } = departureOptions(path, grids(), 0, minutes)
    assert.equal(options.length, minutes / 30 + 1)
    assert.equal(best.delay, minutes)
    assert.equal(savedPercent, minutes / 3)
    assert.equal(options[1].exposure.estimate, 135)
    assert.equal(options[1].interpolated, true)
  }
})

test("midnight and half-hour starts use the preferred time as baseline", () => {
  const path = { edges: [{ cell: 1, minutes: 3 }] }
  const plan = departureOptions(path, grids(), 90, 120)
  assert.equal(plan.options[0].exposure.estimate, 105)
  assert.equal(plan.best.delay, 30)
  assert.equal(plan.best.departure.toISOString(), "2026-11-21T19:30:00.000Z")
  assert.equal(plan.savedPercent, 100 * 15 / 105)
})

test("equal estimates keep the earliest time and stop at the replay boundary", () => {
  const path = { edges: [{ cell: 0, minutes: 1 }] }
  const plan = departureOptions(path, grids(), 660, 120)
  assert.equal(plan.best.delay, 0)
  assert.equal(plan.savedPercent, 0)
  assert.equal(plan.options.length, 2)
})

test("missing baseline prevents a savings claim even if a later estimate exists", () => {
  const maps = grids()
  maps[0].cells[1] = null
  const plan = departureOptions({ edges: [{ cell: 1, minutes: 1 }] }, maps, 0, 120)
  assert.equal(plan.options.at(-1).exposure.estimate, 30)
  assert.equal(plan.best, null)
  assert.equal(plan.savedPercent, null)
})

test("forecast age uses elapsed time and rejects invalid or future timestamps", () => {
  const issue = "2026-11-21T17:30:00Z"
  const start = Date.parse(issue)
  assert.equal(forecastAge(issue, start + 30 * 60000), "30 min old")
  assert.equal(forecastAge(issue, start + 3600000), "1 h old")
  assert.equal(forecastAge(issue, start + 86400000), "1 day old")
  assert.equal(forecastAge(issue, start - 1), "Unknown forecast age")
  assert.equal(forecastAge("invalid", start), "Unknown forecast age")
})

test("a severe segment triggers an alert even on a short trip", () => {
  const maps = grids()
  maps[0].cells[0] = [250, 180, 310]
  const path = { edges: [{ cell: 0, minutes: 0.1 }, { cell: 1, minutes: 1 }] }
  const { options } = departureOptions(path, maps, 0, 30)
  assert.match(options[0].alert, /^Estimated peak PM₂.₅/)
  assert.match(options[1].alert, /^PM₂.₅ forecast upper bound/)
})

test("scenario upper and cumulative exposure alone do not trigger alerts", () => {
  const forecast = hourlyForecast(grids(), 0)
  const path = { edges: [{ cell: 1, minutes: 60 }] }
  assert.equal(pollutionAlert(path, forecast), "")
  path.edges.push({ cell: 0, minutes: 1 })
  assert.match(pollutionAlert(path, forecast), /^PM₂.₅ forecast upper bound/)
  forecast.cells[0] = null
  assert.match(pollutionAlert(path, forecast), /Incomplete/)
})

test("live mode requires four fresh, consistent grids and unexpired inputs", () => {
  const maps = grids()
  const now = Date.parse(maps[0].issue_utc)
  for (const grid of maps) {
    grid.mode = "live"
    grid.grid = layout
    grid.expires_utc = new Date(now + 7200000).toISOString()
  }
  assert.equal(liveReady(maps, now), true)
  assert.equal(liveReady(maps, now - 1), false)
  assert.equal(liveReady(maps, now + 3600000), false)
  assert.equal(liveReady(maps.slice(1), now), false)
  maps[2].expires_utc = new Date(now).toISOString()
  assert.equal(liveReady(maps, now), false)
})

test("switch all horizons at input expiry without extending forecast age", () => {
  const maps = grids()
  const issue = Date.parse(maps[0].issue_utc)
  const expiry = issue + 600000
  for (const grid of maps) {
    grid.mode = "live"
    grid.grid = layout
    grid.expires_utc = new Date(issue + 7200000).toISOString()
    grid.standby = { ...grid }
  }
  maps[1].expires_utc = new Date(expiry).toISOString()
  assert.equal(activeForecast(maps, expiry - 1), maps)
  assert.equal(activeForecast(maps, expiry)[0], maps[0].standby)
  assert.equal(activeForecast(maps, issue + 3600000), null)
  delete maps[3].standby
  assert.equal(activeForecast(maps, expiry), null)
  assert.equal(activeForecast(null, expiry), null)
})

test("route factors change only live hourly bounds for the selected mode", () => {
  const maps = grids()
  const path = { minutes: 10, edges: [{ cell: 1, minutes: 10 }] }
  const plan = mode => departureOptions(path, maps, 0, 60, mode)
  maps[0].route_factors = { walk: [0.9, 1.1], drive: [1.1, 0.9] }
  assert.equal(plan("walk").options[0].exposure.lower, 400)
  maps[0].mode = "live"
  const walk = plan("walk")
  assert.deepEqual(walk.options.map(row => row.exposure.lower), [410, 350, 290])
  assert.equal(walk.best.delay, plan().best.delay)
  assert.equal(walk.savedPercent, plan().savedPercent)
  assert.equal(plan("drive").options[0].exposure.upper, 610)
  maps[0].route_factors = null
  assert.equal(plan("drive").options[0].exposure.upper, 600)
})

test("off-clock issues keep calibrated hours alongside regular departure slots", () => {
  assert.deepEqual(departureOffsets(4, 53, true).slice(0, 5), [4, 7, 37, 60, 67])
  assert.deepEqual(departureOffsets(4, 53, false).slice(0, 4), [4, 7, 37, 67])
  assert.deepEqual(departureOffsets(0, 30, true).slice(0, 4), [0, 30, 60, 90])
})

test("a faster detour outside the initial tiles is loaded, unrelated roads stay unloaded", async () => {
  const a = [77.021, 28.02], b = [77.024, 28.02], c = [77.081, 28.02]
  const start = tileKey(a), detour = tileKey(c)
  const tiles = {
    [start]: { nodes: { 10:a, 20:b, 30:c }, roads: [
      [10,20,20000,30,"primary",a,[]], [10,30,6200,60,"primary",a,[]]
    ] },
    [detour]: { nodes: { 30:c, 20:b }, roads: [[30,20,6200,60,"primary",c,[]]] }
  }
  const requests = []
  const graph = await loadTripGraph("drive", [a,b], layout, [start,detour,"1550_570"], key => {
    requests.push(key)
    return tiles[key]
  })
  assert.deepEqual(requests,[start,detour])
  assert.equal(graph.nodes.length,3)
  assert.equal(graph.fastest.edges.length,2)
  assert.equal(graph.outgoing[nearestNode(graph,b)].length,0)
})

test("snapping near a tile corner checks roads on all four sides", () => {
  const keys = ["1539_559","1540_559","1539_560","1540_560"]
  assert.deepEqual(nearbyKeys([...keys,"1541_560"],[77,28]), keys)
})

test("missing tiles fail explicitly and cancelled trips stop loading", async () => {
  const key = tileKey(nodes[0])
  const args = ["walk",nodes.slice(0,2),layout,[key]]
  await assert.rejects(loadTripGraph(...args, () => Promise.reject(new Error("offline"))), /offline/)
  await assert.rejects(loadTripGraph(...args, () => assert.fail(), AbortSignal.abort()), {name:"AbortError"})
})

test("recent severe readings only warn for matching live cells before expiry in the first hour", () => {
  const data = grids()
  const path = { edges: [{ cell: 1 }] }
  data[0].severe.persistence = { 1: "2026-11-21T18:00:00Z" }
  const alert = minutes => pollutionAlert(path, forecastAt(data, minutes))
  assert.equal(alert(0), "")
  data[0].mode = "live"
  assert.match(alert(20), /may persist/)
  assert.equal(alert(31), "")
  data[0].severe.persistence[1] = "2026-11-21T20:00:00Z"
  assert.equal(alert(60), "")
  assert.equal(forecastAt(data, 0).cells[1].estimate, 50)
  assert.match(pollutionAlert({ edges: [{ cell: 0 }] }, forecastAt(data, 0)), /^PM₂.₅ forecast upper bound/)
})

test("station chance uses only nearby live data for the chosen hour", () => {
  const start = "2026-12-28T11:30:00Z"
  const end = "2026-12-28T12:30:00Z"
  const stations = [
    { point: nodes[1], probability: 0.7 },
    { point: nodes[0], probability: 0.05 }
  ]
  const grid = { mode: "live", severe: { threshold: 250, windows: [{ start, end, stations }] } }
  const now = new Date(start)
  assert.equal(nearbyRisk(grid, nodes[0], now).probability, 0.05)
  assert.equal(nearbyRisk(grid, nodes[1], now).probability, 0.7)
  assert.equal(nearbyRisk(grid, nodes[0], new Date(end)), null)
  assert.equal(nearbyRisk(grid, [78, 29], now), null)
  assert.equal(nearbyRisk({ ...grid, mode: "replay" }, nodes[0], now), null)
  assert.equal(nearbyRisk({ mode: "live" }, nodes[0], now), null)
  stations[0] = { point: nodes[1], measured: 265, observed: start }
  assert.equal(nearbyRisk(grid, nodes[1], now).measured, 265)
})

test("rounded probabilities avoid false certainty", () => {
  assert.equal(chanceLabel(0.002), "<1%")
  assert.equal(chanceLabel(0.999), ">99%")
  assert.equal(chanceLabel(0.652), "65%")
})

test("delayed risk expires even while the forecast hour is active", () => {
  const start = "2026-12-28T11:30:00Z"
  const end = "2026-12-28T12:30:00Z"
  const expires = "2026-12-28T12:15:00Z"
  const stations = [{ point: nodes[0], delay: 2, probability: 0.2, expires }]
  const grid = { mode: "live", severe: { threshold: 250, windows: [{ start, end, stations }] } }
  assert.equal(nearbyRisk(grid, nodes[0], new Date(start)).delay, 2)
  assert.equal(nearbyRisk(grid, nodes[0], new Date(expires)), null)
})

test("route-only forecasts match the full map at every departure", () => {
  const data = grids()
  const route = { edges: [graph.outgoing[0][1], graph.outgoing[1][0]], minutes: 3 }
  const { options } = departureOptions(route, data, 17, "all", "walk")
  for (const option of options) {
    const full = forecastAt(data, 17 + option.delay, "walk")
    assert.deepEqual(option.exposure, exposure(route, full))
    assert.equal(option.alert, pollutionAlert(route, full))
  }
})

test("cancelled downloads stop before parsing a stale trip", async () => {
  const controller = new AbortController()
  const read = () => {
    controller.abort()
    return null
  }
  await assert.rejects(loadTripGraph("walk", nodes.slice(0, 2), layout,
    [tileKey(nodes[0])], read, controller.signal), { name: "AbortError" })
})

test("invalid road endpoints and negative speed cannot enter a graph", () => {
  const broken = road => buildGraph({ nodes, roads: [road] }, layout)
  assert.throws(() => broken([0, 9, 10, 30]), /Missing road node/)
  assert.throws(() => broken([0, 1, -10, -30]), /Invalid road time/)
})

test("a trip entirely outside coverage loads no road tiles", async () => {
  const outside = [[72, 21], [72.01, 21]]
  const empty = await loadTripGraph("drive", outside, layout, [tileKey(nodes[0])], () => assert.fail())
  assert.equal(nearestNode(empty, outside[0]), null)
})

test("a different road can be slower and have higher exposure", () => {
  const air = forecastAt(grids(), 0)
  const network = buildGraph({ nodes, roads: [roads[0], ...roads.slice(1).map(road =>
    [road[0], road[1], 550, 30, "secondary", nodes[0], []])] }, layout)
  const { fastest } = compareRoutes(network, 0, 2, air)
  const other = differentRoute(network, 0, 2, fastest, air)
  assert.deepEqual(other.edges.map(edge => edge.to), [1, 2])
  assert.ok(other.exposure.estimate > fastest.exposure.estimate)
  assert.equal(other.minutes, 2.2)
})

test("skip long detours, identical routes and roads without forecast data", () => {
  const air = forecastAt(grids(), 0)
  const { fastest } = compareRoutes(graph, 0, 2, air)
  assert.equal(differentRoute(graph, 0, 2, fastest, air), null)
  const network = buildGraph({ nodes, roads: [roads[0]] }, layout)
  const only = compareRoutes(network, 0, 2, air).fastest
  assert.equal(differentRoute(network, 0, 2, only, air), null)
  assert.equal(differentRoute(network, 0, 2, only, { cells: [] }), null)
})
