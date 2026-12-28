import { buildGraph, nearestNode } from "../../routing/graph.mjs"
import { loadTripGraph, nearbyKeys } from "../../routing/tiles.mjs"

const base = process.env.NEXT_PUBLIC_ROADS_URL + "/"
const manifests = new Map()
const roadTiles = new Map()

async function download(name) {
  const response = await fetch(base + name, { signal: AbortSignal.timeout(30000) })
  if (!response.ok) throw new Error("Road data unavailable")
  if (name.endsWith(".json")) return response.json()
  return new Uint8Array(await response.arrayBuffer())
}

async function readTile(name) {
  const bytes = await cached(roadTiles, name)
  try {
    if (bytes[0] !== 31) return JSON.parse(new TextDecoder().decode(bytes))
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))
    return await new Response(stream).json()
  } catch (error) {
    roadTiles.delete(name)
    throw error
  }
}

function cached(cache, name) {
  if (!cache.has(name)) {
    if (cache.size >= 32) cache.delete(cache.keys().next().value)
    cache.set(name, download(name).catch(error => {
      cache.delete(name)
      throw error
    }))
  }
  return cache.get(name)
}

async function tiles(mode) {
  const { keys, version } = await cached(manifests, mode + ".json")
  return { keys, read: key => readTile(version + "-" + key + ".json.gz") }
}

export async function tripGraph(mode, points, layout, signal) {
  const { keys, read } = await tiles(mode)
  return loadTripGraph(mode, points, layout, keys, read, signal)
}

export async function nearbyRoad(mode, point) {
  const { keys, read } = await tiles(mode)
  const parts = await Promise.all(nearbyKeys(keys, point).map(read))
  const nodes = parts.flatMap(tile => Object.values(tile.nodes))
  const graph = buildGraph({ nodes, roads: [] })
  return nodes[nearestNode(graph, point)]?.join(",") ?? null
}

export function stopRoad(graph, point) {
  return graph.nodes[nearestNode(graph, point)]?.join(",")
}
