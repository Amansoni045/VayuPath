import { MinQueue } from "./queue.mjs"
import { exposure } from "./forecast.mjs"

export function shortestPath(graph, start, end, edgeCost, visit) {
  const costs = new Float64Array(graph.nodes.length).fill(Infinity)
  const previous = new Array(graph.nodes.length)
  const queue = new MinQueue()
  costs[start] = 0
  queue.push(start, 0)

  while (queue.items.length) {
    const { node, cost } = queue.pop()
    if (cost > costs[node]) continue
    visit?.(node, cost)
    if (node === end) break
    for (const edge of graph.outgoing[node]) {
      const next = cost + edgeCost(edge)
      if (next >= costs[edge.to]) continue
      costs[edge.to] = next
      previous[edge.to] = edge
      queue.push(edge.to, next)
    }
  }
  if (!Number.isFinite(costs[end])) return null
  const edges = []
  let minutes = 0
  for (let node = end; node !== start;) {
    const edge = previous[node]
    edges.push(edge)
    minutes += edge.minutes
    node = edge.from
  }
  return { edges: edges.reverse(), minutes }
}

export function fastestRoute(graph, start, end) {
  if (!graph.nodes[start] || !graph.nodes[end]) throw new Error("No road within 500 m")
  if (start === end) throw new Error("Choose two different road nodes")
  const fastest = shortestPath(graph, start, end, edge => edge.minutes)
  if (!fastest) throw new Error("No connected route in this direction")
  return fastest
}

export function compareRoutes(graph, start, end, forecast, preference = 1, path = fastestRoute(graph, start, end)) {
  if (!(preference >= 0 && preference <= 1)) throw new Error("Invalid route preference")
  const fastest = { ...path, exposure: exposure(path, forecast) }

  const alternative = preference === 0 ? fastest : shortestPath(graph, start, end, edge => {
    const air = forecast.cells[edge.cell]
    if (!air) return Infinity
    return edge.minutes * (1 - preference + preference * air.estimate / 100)
  })
  if (alternative) alternative.exposure = exposure(alternative, forecast)
  const baseline = fastest.exposure?.estimate
  const savedPercent = baseline > 0 && alternative?.exposure
    ? 100 * (baseline - alternative.exposure.estimate) / baseline : null
  const extraMinutes = alternative ? alternative.minutes - fastest.minutes : null
  return { fastest, alternative, extraMinutes, savedPercent }
}

export function differentRoute(graph, start, end, fastest, forecast) {
  const original = new Set(fastest.edges)
  const candidate = shortestPath(graph, start, end, edge => {
    if (!forecast.cells[edge.cell]) return Infinity
    return edge.minutes * (original.has(edge) ? 1.35 : 1)
  })
  if (!candidate || candidate.minutes > fastest.minutes * 1.35) return null
  const shared = candidate.edges.reduce((sum, edge) =>
    sum + (original.has(edge) ? edge.minutes : 0), 0)
  if (shared > fastest.minutes * 0.8) return null
  return { ...candidate, exposure: exposure(candidate, forecast) }
}
