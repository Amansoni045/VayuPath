import { buildGraph, nearestNode } from "./graph.mjs"
import { shortestPath } from "./routes.mjs"

const scale = 20

export function tileKey([lon, lat]) {
  return Math.floor(lon * scale) + "_" + Math.floor(lat * scale)
}

function distance(a, b) {
  return Math.hypot((a[0] - b[0]) * 96, (a[1] - b[1]) * 110)
}

export function nearbyKeys(keys, [lon, lat]) {
  return keys.filter(key => {
    const [x, y] = key.split("_").map(Number)
    return Math.abs(lon * scale - x - 0.5) <= 0.61 && Math.abs(lat * scale - y - 0.5) <= 0.61
  })
}

function corridor(keys, [a, b]) {
  const length = distance(a, b)
  return keys.filter(key => {
    const [x, y] = key.split("_").map(Number)
    const center = [(x + 0.5) / scale, (y + 0.5) / scale]
    return distance(a, center) + distance(b, center) <= length * 1.12 + 9
  })
}

export function mergeTiles(tiles) {
  const ids = new Map()
  const nodes = []
  const roads = []
  for (const tile of tiles) {
    for (const key in tile.nodes) {
      const id = Number(key)
      if (!ids.has(id)) {
        ids.set(id, nodes.length)
        nodes.push(tile.nodes[key])
      }
    }
    for (const [a, b, metres, speed, type, middle, bends] of tile.roads) {
      roads.push([ids.get(a), ids.get(b), metres, speed, type, middle, bends])
    }
  }
  return { nodes, roads }
}

export async function loadTripGraph(mode, points, layout, keys, readTile, signal) {
  const loaded = new Map()
  let next = corridor(keys, points)
  const maxSpeed = mode === "walk" ? 4.8 : 60
  while (true) {
    for (let i = 0; i < next.length; i += 6) {
      signal?.throwIfAborted()
      const batch = next.slice(i, i + 6)
      const tiles = await Promise.all(batch.map(readTile))
      batch.forEach((key, j) => loaded.set(key, tiles[j]))
    }
    signal?.throwIfAborted()
    const graph = buildGraph(mergeTiles(loaded.values()), layout)
    const [from, to] = points.map(point => nearestNode(graph, point))
    if (from === null || to === null || from === to) return graph

    // An unseen shortcut must first reach a node whose outgoing roads are missing.
    const bounds = new Map()
    const path = shortestPath(graph, from, to, edge => edge.minutes, (id, minutes) => {
      if (graph.outgoing[id].length) return
      const key = tileKey(graph.nodes[id])
      if (loaded.has(key)) return
      const earliest = minutes + 60 * distance(graph.nodes[id], graph.nodes[to]) / maxSpeed
      if (!bounds.has(key) || earliest < bounds.get(key)) bounds.set(key, earliest)
    })
    next = [...bounds.keys()].filter(key => keys.includes(key) && (!path || bounds.get(key) < path.minutes))
    if (!next.length) {
      graph.fastest = path
      return graph
    }
  }
}
