import { cellIndex } from "./forecast.mjs"

const bucketSize = 0.01

export function addNode(graph, point) {
  const [lon, lat] = point
  const id = graph.nodes.length
  const key = [Math.floor(lon / bucketSize), Math.floor(lat / bucketSize)].join(",")
  if (!graph.buckets.has(key)) graph.buckets.set(key, [])
  graph.buckets.get(key).push(id)
  graph.nodes.push(point)
  graph.outgoing.push([])
  return id
}

export function addRoad(graph, layout, from, to, metres, kmh, highway, middle, bends) {
  if (!graph.nodes[from] || !graph.nodes[to]) throw new Error("Missing road node")
  const minutes = metres * 0.06 / kmh
  if (!Number.isFinite(minutes) || minutes <= 0 || kmh <= 0) throw new Error("Invalid road time")
  graph.outgoing[from].push({ from, to, metres, minutes, highway, bends, cell: cellIndex(layout, middle) })
}

export function buildGraph(network, layout) {
  const graph = { nodes: [], outgoing: [], buckets: new Map() }
  for (const point of network.nodes) addNode(graph, point)
  for (const road of network.roads) addRoad(graph, layout, ...road)
  return graph
}

export function nearestNode(graph, [lon, lat]) {
  const x = Math.floor(lon / bucketSize)
  const y = Math.floor(lat / bucketSize)
  const metresPerDegree = 111195
  const longitudeScale = Math.cos(lat * Math.PI / 180)
  let closest = null
  let limit = 500
  for (let i = x - 1; i <= x + 1; i++) {
    for (let j = y - 1; j <= y + 1; j++) {
      const ids = graph.buckets.get([i, j].join(",")) ?? []
      for (const id of ids) {
        const [a, b] = graph.nodes[id]
        const distance = metresPerDegree * Math.hypot((a - lon) * longitudeScale, b - lat)
        if (distance <= limit) {
          closest = id
          limit = distance
        }
      }
    }
  }
  return closest
}
