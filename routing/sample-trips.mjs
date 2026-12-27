import { readFileSync } from "node:fs"
import { gunzipSync } from "node:zlib"
import { buildGraph, nearestNode } from "./graph.mjs"
import { fastestRoute } from "./routes.mjs"

const layout = JSON.parse(process.argv[2])
const graphs = ["walk", "drive"].map(mode => {
  const file = readFileSync(new URL("./data/" + mode + ".json.gz", import.meta.url))
  return buildGraph(JSON.parse(gunzipSync(file)), layout)
})

let seed = 42
function point() {
  seed = (Math.imul(1664525, seed) + 1013904223) >>> 0
  const nodes = graphs[0].nodes
  return nodes[Math.floor(seed / 2 ** 32 * nodes.length)]
}

const pairs = []
for (let i = 0; i < 5000 && pairs.length < 200; i++) {
  const start = point()
  const end = point()
  try {
    const paths = graphs.map(g => fastestRoute(g, nearestNode(g, start), nearestNode(g, end)))
    if (paths.every(p => p.minutes >= 2 && p.minutes <= 120)) {
      pairs.push(paths.map(p => p.edges.map(edge => [edge.cell, edge.minutes])))
    }
  } catch (error) {
    if (!/No road|two different|No connected/.test(error.message)) throw error
  }
}
if (pairs.length !== 200) throw new Error("Not enough connected trips")
console.log(JSON.stringify(pairs))
