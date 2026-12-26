import { cellIndex } from "./forecast.mjs"

const bucketSize = 0.01

export function buildGraph(network, layout) {
  const { nodes, roads } = network
  const outgoing = nodes.map(() => [])
  const buckets = new Map()
  nodes.forEach(([lon, lat], id) => {
    const key = [Math.floor(lon / bucketSize), Math.floor(lat / bucketSize)].join(",")
    if (!buckets.has(key)) buckets.set(key, [])
    buckets.get(key).push(id)
  })
  for (const [from, to, metres, kmh, highway, middle, bends] of roads) {
    const minutes = metres * 0.06 / kmh
    if (!Number.isFinite(minutes) || minutes <= 0) throw new Error("Invalid road time")
    outgoing[from].push({ from, to, metres, minutes, highway, bends, cell: cellIndex(layout, middle) })
  }
  return { nodes, outgoing, buckets }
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
