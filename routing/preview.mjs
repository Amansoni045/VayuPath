import { buildGraph, nearestNode } from "./graph.mjs"
import { forecastAt, departureOptions, forecastAge, pollutionAlert, activeForecast } from "./forecast.mjs"
import { compareRoutes, fastestRoute } from "./routes.mjs"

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
  const version = name === "live" ? "?minute=" + Math.floor(Date.now() / 60000) : ""
  const response = await fetch("./data/" + name + ".json.gz" + version, { cache: "no-store" })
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

function showRoute(route, name, color, width, forecast) {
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
      Math.round(air.upper) +
      (live ? "" : " · Severe upper " + Math.round(air.severe))
    : "Exposure unavailable along part of this route"
  card.append(title, detail)
  const warning = document.createElement("div")
  warning.className = "warning"
  warning.textContent = pollutionAlert(route, forecast)
  card.append(warning)
  get("results").append(card)
}

function label(row) {
  return time.format(row.departure) + (row.interpolated ? "*" : "")
}

function showHours({ options, best, savedPercent }) {
  const baseline = options[0]
  const available = options.filter(row => row.exposure)
  const maximum = Math.max(1, ...available.map(row => row.exposure.estimate))
  get("best").textContent = best ? label(best) + " IST" : "No recommendation"
  if (!best) {
    get("saving").textContent = "Missing exposure at your preferred time. Try another departure."
  } else if (available.length < 2) {
    get("best").textContent = "No comparison"
    get("saving").textContent = "Only one time has data. Try an earlier start."
  } else if (best.delay === 0) {
    get("saving").textContent = "Keep your preferred time. Waiting shows no estimated benefit."
  } else {
    const percent = savedPercent < 0.1 ? "<0.1" : savedPercent.toFixed(1)
    get("saving").textContent = best.delay + " min later · " + percent +
      "% lower estimated exposure than at " + label(baseline)
    if (best.exposure.upper >= baseline.exposure.lower) {
      get("confidence").textContent = "Exposure ranges overlap. The benefit of waiting is uncertain."
    }
  }
  for (const row of options) {
    const item = document.createElement("div")
    item.className = row === best && available.length > 1 ? "hour winner" : "hour"
    const bar = document.createElement("div")
    bar.className = "bar"
    bar.style.width = 100 * (row.exposure?.estimate ?? 0) / maximum + "%"
    const value = document.createElement("span")
    value.textContent = row.exposure ? Math.round(row.exposure.estimate) : "N/A"
    item.append(label(row), bar, value)
    if (row.alert) {
      const warning = document.createElement("small")
      warning.className = "warning"
      warning.textContent = row.alert
      item.append(warning)
    }
    get("hours").append(item)
  }
}

function clearResults() {
  for (const id of ["results", "alert", "best", "hours", "saving", "confidence", "difference", "status"]) {
    get(id).replaceChildren()
  }
  get("compare").textContent = "Compare routes"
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
  if (!grids || !graph || loading || firstPoint) return
  clearResults()
  drawRoads()
  try {
    const [start, end] = points.map(point => nearestNode(graph, point))
    const path = fastestRoute(graph, start, end)
    const minutes = Number(get("hour").value)
    const flex = get("flex").value
    const mode = get("mode").value
    const plan = departureOptions(path, grids, minutes, flex === "all" ? flex : Number(flex), mode)
    showHours(plan)
    if (flex !== "all" && minutes + Number(flex) >= 720) {
      get("status").textContent = "The forecast window ends early. Showing only available departure times."
    }
    const selected = plan.best ?? plan.options[0]
    get("alert").textContent = selected.alert ? (live ? "Forecast · " : "Replay · ") + label(selected) + " IST · " + selected.alert : ""
    get("compare").textContent = "Compare routes at " + label(selected) + " IST"
    const forecast = forecastAt(grids, minutes + selected.delay, mode)
    const weight = Number(get("preference").value) / 100
    const comparison = compareRoutes(graph, start, end, forecast, weight, path)
    const { fastest, alternative } = comparison
    showRoute(fastest, "Fastest", blue, 12, forecast)
    showRoute(alternative, weight === 1 ? "Lowest estimated exposure" : "Selected trade-off", green, 6, forecast)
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
    get("difference").textContent = comparisonMessage(comparison)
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
    if (!grids) return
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
  if (!graph || !grids) return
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

const replay = new URLSearchParams(location.search).has("replay")
const live = !replay
let bundle, expiryTimer

function showTimes() {
  const issue = grids[0].issue_utc
  const issued = new Date(issue)
  const age = Math.max(0, Math.floor((Date.now() - issued) / 60000))
  get("age").textContent = (live ? "Forecast · " : "Historical forecast · ") + forecastAge(issue)
  get("issue").textContent = "Issued " + issued.toLocaleString("en-GB", { timeZone: "Asia/Kolkata" }) + " IST"
  const hour = get("hour")
  const preferred = hour.selectedOptions[0]?.dataset.time
  hour.replaceChildren()
  const first = live ? age : 0
  const next = first + 30 - (issued.getUTCMinutes() + first) % 30
  const offsets = [first]
  for (let minutes = next; minutes < 720; minutes += 30) offsets.push(minutes)
  for (const minutes of offsets) {
    const departure = new Date(issued.getTime() + minutes * 60000)
    const clock = time.format(departure)
    const interpolated = ![0, 120, 300].includes(minutes)
    const option = new Option(clock + (interpolated ? "*" : ""), String(minutes))
    option.dataset.time = clock
    hour.add(option)
    if (option.dataset.time === preferred) option.selected = true
  }
}

function showForecast() {
  clearTimeout(expiryTimer)
  grids = replay ? bundle : activeForecast(bundle)
  get("planning").hidden = !grids
  if (!grids) {
    clearResults()
    get("source").textContent = "WAITING FOR LIVE DATA"
    get("age").textContent = "No current forecast"
    get("issue").textContent = ""
    get("inputs").textContent = "Recommendations paused. Checking again every minute."
    return
  }
  if (live) {
    const expires = Math.min(Date.parse(grids[0].issue_utc) + 3600000,
      ...grids.map(grid => Date.parse(grid.expires_utc)))
    expiryTimer = setTimeout(showForecast, Math.max(0, expires - Date.now()))
  }
  const first = grids[0]
  if (!Number.isFinite(Date.parse(first.issue_utc)) || grids.some(g => g.issue_utc !== first.issue_utc)) {
    throw new Error("Forecast timestamps missing or inconsistent.")
  }
  get("source").textContent = live ? "LIVE INPUTS · EXPERIMENTAL" : "HISTORICAL REPLAY"
  get("switch").href = live ? "?replay" : "./"
  get("switch").textContent = live ? "Open historical replay" : "Check live forecast"
  if (live) {
    const sources = [grids === bundle ? "Weather" : "Backup forecast · Weather"]
    if (first.pm_inputs) sources.push(first.pm_inputs + " OpenAQ monitors")
    const fallback = grids.filter(grid => grid.cpcb_inputs > 0)
    if (fallback.length) {
      const hours = fallback.map(grid => grid.horizon_hours + "h").join(", ")
      sources.push("CPCB fallback (" + hours + ") · 24h fallback uses weather only")
    }
    if (!first.pm_inputs) sources.push("No OpenAQ inputs used")
    const inputs = sources.join(" · ")
    const oldest = Math.min(...grids.map(grid => Date.parse(grid.oldest_input_utc)))
    get("inputs").textContent = inputs + " · Oldest input " + forecastAge(new Date(oldest).toISOString())
  } else {
    get("inputs").textContent = "Replay only"
  }
  showTimes()
  if (!graph && !loading) loadMode()
  else render()
}

async function refresh() {
  if (replay) {
    bundle = await load("forecasts")
  } else {
    const latest = await load("live").catch(() => null)
    if (activeForecast(latest) && (!bundle || Date.parse(latest[0].issue_utc) >= Date.parse(bundle[0].issue_utc))) {
      bundle = latest
    }
  }
  showForecast()
}

async function start() {
  points = samples[get("trip").selectedIndex]
  get("trip").onchange = () => {
    firstPoint = null
    points = samples[get("trip").selectedIndex]
    render()
  }
  get("mode").onchange = loadMode
  get("hour").onchange = render
  get("flex").onchange = render
  get("preference").oninput = render
  if (live) {
    setInterval(refresh, 60000)
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) {
        showForecast()
        refresh()
      }
    })
  }
  await refresh()
}

start().catch(error => { get("status").textContent = error.message })
