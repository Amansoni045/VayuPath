import test from "node:test"
import assert from "node:assert/strict"
import { cellIndex, departureOptions, hourlyForecast } from "./forecast.mjs"
import { buildGraph, nearestNode } from "./graph.mjs"
import { MinQueue } from "./queue.mjs"
import { compareRoutes } from "./routes.mjs"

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
