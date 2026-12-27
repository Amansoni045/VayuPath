import { readFileSync } from "node:fs"
import { gunzipSync } from "node:zlib"
import assert from "node:assert/strict"
import { buildGraph, nearestNode } from "./graph.mjs"
import { loadTripGraph } from "./tiles.mjs"
import { fastestRoute, compareRoutes } from "./routes.mjs"
import { forecastAt } from "./forecast.mjs"

const read = path => JSON.parse(gunzipSync(readFileSync(path)))
const grids = read("routing/data/forecasts.json.gz")
const points = [[77.2167,28.6315],[77.2295,28.6129],[77.326,28.57],[77.508,28.467],
  [77.438,28.669],[77.072,28.472],[77.315,28.408]]
const folder = "frontend/public/roads"
for (const mode of ["walk", "drive"]) {
  const forecast = forecastAt(grids, 60, mode)
  const start = performance.now()
  const full = buildGraph(read("data/ncr_roads/combined/" + mode + ".json.gz"), grids[0].grid)
  console.log(mode, "full build ms", Math.round(performance.now()-start))
  const manifest = readFileSync(folder + "/" + mode + ".json")
  const {version,keys} = JSON.parse(manifest)
  for (const [i,j] of [[0,1],[0,2],[2,3],[4,2],[5,6],[0,5]]) {
    const pair = [points[i],points[j]]
    let bytes = manifest.length, count = 0
    const begin = performance.now()
    const local = await loadTripGraph(mode,pair,grids[0].grid,keys,key=>{
      const raw = readFileSync(folder + "/" + version + "-" + key + ".json.gz")
      bytes += raw.length
      count++
      return JSON.parse(gunzipSync(raw))
    })
    const time = Math.round(performance.now()-begin)
    const [a,b] = [full,local].map(graph=>{
      const [from,to] = pair.map(point => nearestNode(graph,point))
      return compareRoutes(graph,from,to,forecast,1,graph.fastest ?? fastestRoute(graph,from,to))
    })
    assert(Math.abs(a.fastest.minutes - b.fastest.minutes)<1e-6)
    const fullExposure = a.alternative?.exposure?.estimate
    const tileExposure = b.alternative?.exposure?.estimate
    console.log({ mode, i, j, count, MiB: bytes / 1048576, time, fullExposure, tileExposure })
  }
}
