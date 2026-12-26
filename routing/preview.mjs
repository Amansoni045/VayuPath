import { buildGraph, nearestNode } from "./graph.mjs"
import { hourlyForecast, departureOptions } from "./forecast.mjs"
import { compareRoutes } from "./routes.mjs"

const get = id => document.getElementById(id)
const canvas = get("map")
const ctx = canvas.getContext("2d")
const samples = [
  [[77.2167, 28.6315], [77.2295, 28.6129]],
  [[77.1907, 28.644], [77.234, 28.6259]],
  [[77.2167, 28.6315], [77.2457, 28.6132]]
]
const blue = "#355bb2"
const green = "#007353"
const time = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit"
})
let grids, graph, bounds, points, firstPoint
let loading = false

async function load(name) {
  const response = await fetch("./data/" + name + ".json.gz")
  if (!response.ok) throw new Error("Cannot load data/" + name + ".json.gz. Run the road data setup in docs/04-routing.md and refresh.")
  const stream = response.body.pipeThrough(new DecompressionStream("gzip"))
  return new Response(stream).json()
}

function project([lon, lat]) {
  const [west, south, east, north] = bounds
  return [900 * (lon - west) / (east - west), 900 * (north - lat) / (north - south)]
}

function drawEdge(edge) {
  ctx.moveTo(...project(graph.nodes[edge.from]))
  for (const bend of edge.bends) ctx.lineTo(...project(bend))
  ctx.lineTo(...project(graph.nodes[edge.to]))
}

function drawRoads() {
  ctx.clearRect(0, 0, 900, 900)
  ctx.beginPath()
  for (const edges of graph.outgoing) {
    for (const edge of edges) drawEdge(edge)
  }
  ctx.strokeStyle = "#b3c4c8"
  ctx.lineWidth = 1.2
  ctx.stroke()
}

function showRoute(route, name, color, width) {
  if (!route) return
  ctx.beginPath()
  for (const edge of route.edges) drawEdge(edge)
  ctx.strokeStyle = color
  ctx.lineWidth = width
  ctx.stroke()
  const card = document.createElement("article")
  card.style.borderColor = color
  const title = document.createElement("strong")
  title.textContent = name + " · " + route.minutes.toFixed(1) + " min"
  const detail = document.createElement("div")
  const air = route.exposure
  detail.textContent = air
    ? "Index " + Math.round(air.estimate) + " · Range " + Math.round(air.lower) + "–" +
      Math.round(air.upper) + " · Severe upper " + Math.round(air.severe)
    : "Exposure unavailable along part of this route"
  card.append(title, detail)
  get("results").append(card)
}

function showHours(route) {
  const { options, best } = departureOptions(route, grids)
  if (!best) return
  const maximum = Math.max(1, ...options.map(row => row.exposure?.estimate ?? 0))
  const label = row => time.format(row.departure) + (row.interpolated ? "*" : "")
  get("best").textContent = "Lowest estimated index on this path · " + label(best) + " IST"
  for (const row of options) {
    const item = document.createElement("div")
    item.className = row === best ? "hour winner" : "hour"
    const bar = document.createElement("div")
    bar.className = "bar"
    bar.style.width = 100 * (row.exposure?.estimate ?? 0) / maximum + "%"
    const value = document.createElement("span")
    value.textContent = row.exposure ? Math.round(row.exposure.estimate) : "N/A"
    item.append(label(row), bar, value)
    get("hours").append(item)
  }
}

function clearResults() {
  for (const id of ["results", "best", "hours"]) get(id).replaceChildren()
}

function comparisonMessage({ fastest, alternative, extraMinutes, savedPercent }) {
  if (savedPercent === null) return "No reliable percentage comparison for this trip"
  if (fastest.edges.length === alternative.edges.length &&
      fastest.edges.every((edge, i) => edge === alternative.edges[i])) {
    return "Same route selected · No estimated exposure savings"
  }
  const timeAdded = extraMinutes < 0.05 ? "<0.05" : extraMinutes.toFixed(1)
  const saving = savedPercent > 0 && savedPercent < 0.1 ? "<0.1" : savedPercent.toFixed(1)
  return timeAdded + " extra min · " + saving + "% estimated exposure saved"
}

function render() {
  if (!graph || loading) return
  clearResults()
  drawRoads()
  try {
    const [start, end] = points.map(point => nearestNode(graph, point))
    const weight = Number(get("preference").value) / 100
    const forecast = hourlyForecast(grids, Number(get("hour").value))
    const before = performance.now()
    const comparison = compareRoutes(graph, start, end, forecast, weight)
    const elapsed = performance.now() - before
    const { fastest, alternative } = comparison
    showRoute(fastest, "Fastest", blue, 12)
    showRoute(alternative, weight === 1 ? "Lowest estimated exposure" : "Selected trade-off", green, 6)
    for (const id of [start, end]) {
      const [x, y] = project(graph.nodes[id])
      ctx.fillStyle = "#162e34"
      ctx.beginPath()
      ctx.arc(x, y, 18, 0, Math.PI * 2)
      ctx.fill()
      ctx.fillStyle = "white"
      ctx.font = "bold 20px system-ui"
      ctx.textAlign = "center"
      ctx.fillText(id === start ? "A" : "B", x, y + 7)
    }
    get("status").textContent = comparisonMessage(comparison) + " · Search " + elapsed.toFixed(1) + " ms"
    showHours(alternative ?? fastest)
  } catch (error) {
    get("status").textContent = error.message
  }
}

async function loadMode() {
  loading = true
  graph = null
  firstPoint = null
  get("mode").disabled = true
  clearResults()
  ctx.clearRect(0, 0, 900, 900)
  get("status").textContent = "Loading roads…"
  try {
    const network = await load(get("mode").value)
    bounds = network.bbox
    graph = buildGraph(network, grids[0].grid)
  } catch (error) {
    get("status").textContent = error.message
  } finally {
    loading = false
    get("mode").disabled = false
  }
  render()
}

canvas.onclick = event => {
  if (!graph) return
  const rect = canvas.getBoundingClientRect()
  const [west, south, east, north] = bounds
  const point = [west + (event.clientX - rect.left) / rect.width * (east - west),
    north - (event.clientY - rect.top) / rect.height * (north - south)]
  if (!firstPoint) {
    firstPoint = point
    clearResults()
    drawRoads()
    ctx.fillStyle = blue
    ctx.fillRect(...project(point), 12, 12)
    get("status").textContent = "Choose the destination"
    return
  }
  points = [firstPoint, point]
  firstPoint = null
  get("trip").selectedIndex = samples.length
  render()
}

async function start() {
  grids = await load("forecasts")
  const issued = new Date(grids[0].issue_utc)
  get("issue").textContent = "Issued " + issued.toLocaleString("en-GB", { timeZone: "Asia/Kolkata" }) + " IST"
  for (let offset = 0; offset < 12; offset++) {
    const forecast = hourlyForecast(grids, offset)
    const label = time.format(forecast.departure) + (forecast.interpolated ? "*" : "")
    get("hour").add(new Option(label, String(offset)))
  }
  points = samples[get("trip").selectedIndex]
  get("trip").onchange = () => {
    firstPoint = null
    points = samples[get("trip").selectedIndex]
    render()
  }
  get("mode").onchange = loadMode
  get("hour").onchange = render
  get("preference").oninput = render
  await loadMode()
}

start().catch(error => { get("status").textContent = error.message })
