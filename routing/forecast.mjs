export function cellIndex(layout, [lon, lat]) {
  const [west, south] = layout.origin_lon_lat
  const [dx, dy] = layout.step_lon_lat
  const x = Math.round((lon - west) / dx)
  const y = Math.round((lat - south) / dy)
  if (x < 0 || y < 0 || x >= layout.width || y >= layout.height) return -1
  return y * layout.width + x
}

function reading(grid, index) {
  const cell = grid.cells[index]
  if (!cell) return null
  const [estimate, lower, upper] = cell
  const severe = grid.severe?.cell_upper?.[index] ?? upper
  if (![estimate, lower, upper, severe].every(Number.isFinite) ||
      lower < 0 || lower > estimate || estimate > upper || upper > severe) {
    throw new Error("Invalid pollution interval")
  }
  return { estimate, lower, upper, severe }
}

export function hourlyForecast(grids, offset) {
  if (!Number.isInteger(offset) || offset < 0 || offset >= 12) {
    throw new Error("Expected a departure offset from 0 to 11 hours")
  }
  return forecastAt(grids, offset * 60)
}

export function forecastAt(grids, minutes, mode, indices) {
  if (!Number.isInteger(minutes) || minutes < 0 || minutes >= 720) {
    throw new Error("Departure outside the 12-hour forecast window")
  }
  const offset = minutes / 60
  // A +1h grid describes the hour starting at forecast issue time.
  const hour = offset + 1
  const right = grids.find(grid => grid.horizon_hours >= hour)
  const left = [...grids].reverse().find(grid => grid.horizon_hours <= hour)
  if (!left || !right) throw new Error("Missing forecast horizon")
  const interpolated = left !== right
  const fraction = interpolated ? (hour - left.horizon_hours) / (right.horizon_hours - left.horizon_hours) : 0
  function estimateCell(index) {
    const a = reading(left, index)
    if (!interpolated) return a
    const b = reading(right, index)
    if (!a || !b) return null
    const result = {}
    for (const key of Object.keys(a)) result[key] = a[key] + fraction * (b[key] - a[key])
    return result
  }
  const cells = []
  for (const index of indices ?? left.cells.keys()) cells[index] = estimateCell(index)
  const departure = new Date(Date.parse(left.issue_utc) + offset * 3600000)
  const threshold = left.severe?.threshold ?? 250
  const first = grids[0]
  const factors = first.mode === "live" && minutes % 60 === 0 ? first.route_factors?.[mode] : null
  const factor = factors?.[minutes === 0 ? 0 : 1] ?? 1
  const persistence = first.mode === "live" && minutes < 60 ? first.severe?.persistence : undefined
  return { departure, interpolated, cells, threshold, factor, persistence }
}

export function departureOffsets(first, issueMinute, includeHourly) {
  const offsets = new Set([first])
  const next = first + 30 - (issueMinute + first) % 30
  for (let minutes = next; minutes < 720; minutes += 30) offsets.add(minutes)
  if (includeHourly) {
    for (let minutes = 60; minutes < 720; minutes += 60) {
      if (minutes >= first) offsets.add(minutes)
    }
  }
  return [...offsets].sort((a, b) => a - b)
}

export function forecastAge(issue, now = Date.now()) {
  const minutes = Math.floor((now - Date.parse(issue)) / 60000)
  if (!Number.isFinite(minutes) || minutes < 0) return "Unknown forecast age"
  if (minutes < 60) return minutes + " min old"
  if (minutes < 1440) return Math.floor(minutes / 60) + " h old"
  const days = Math.floor(minutes / 1440)
  return days + (days === 1 ? " day old" : " days old")
}

export function pollutionAlert(route, forecast) {
  let peak = 0
  let upper = 0
  let persistent = false
  let missing = false
  for (const edge of route.edges) {
    const air = forecast.cells[edge.cell]
    if (!air) {
      missing = true
      continue
    }
    const expiry = forecast.persistence?.[edge.cell]
    if (expiry && forecast.departure <= Date.parse(expiry)) persistent = true
    peak = Math.max(peak, air.estimate)
    upper = Math.max(upper, air.upper)
  }
  const threshold = forecast.threshold
  if (peak >= threshold) return "Estimated peak PM₂.₅ · " + Math.round(peak) + " µg/m³"
  if (persistent) return "Recent severe PM₂.₅ reading along this route · High levels may persist"
  if (upper >= threshold) return "PM₂.₅ forecast upper bound · " + Math.round(upper) + " µg/m³"
  if (missing) return "Incomplete pollution coverage"
  return ""
}

export function exposure(route, forecast) {
  const total = { estimate: 0, lower: 0, upper: 0, severe: 0 }
  for (const edge of route.edges) {
    const air = forecast.cells[edge.cell]
    if (!air) return null
    for (const key of Object.keys(total)) total[key] += air[key] * edge.minutes
  }
  if (forecast.factor && forecast.factor !== 1 && route.minutes >= 2 && route.minutes <= 120) {
    total.lower = Math.max(0, total.estimate - forecast.factor * (total.estimate - total.lower))
    total.upper = total.estimate + forecast.factor * (total.upper - total.estimate)
    total.severe = Math.max(total.severe, total.upper)
  }
  return total
}

export function departureOptions(route, grids, startMinutes = 0, flexibility = "all", mode) {
  if (![30, 60, 120, "all"].includes(flexibility)) {
    throw new Error("Invalid departure window")
  }
  const step = flexibility === "all" ? 60 : 30
  const limit = flexibility === "all" ? 660 : flexibility
  const routeCells = new Set(route.edges.map(edge => edge.cell))
  const options = []
  for (let delay = 0; delay <= limit; delay += step) {
    const minutes = startMinutes + delay
    if (minutes >= 720) break
    const forecast = forecastAt(grids, minutes, mode, routeCells)
    const { departure, interpolated } = forecast
    const alert = pollutionAlert(route, forecast)
    options.push({ departure, interpolated, delay, alert, exposure: exposure(route, forecast) })
  }

  const baseline = options[0]?.exposure
  let best = baseline ? options[0] : null
  for (const option of options) {
    if (best && option.exposure && option.exposure.estimate < best.exposure.estimate) {
      best = option
    }
  }
  const savedPercent = baseline?.estimate > 0
    ? 100 * (baseline.estimate - best.exposure.estimate) / baseline.estimate : null
  return { options, best, savedPercent }
}

export function liveReady(grids, now = Date.now()) {
  const issue = Date.parse(grids?.[0]?.issue_utc)
  if (!Array.isArray(grids) || grids.length !== 4 || !(issue <= now && now - issue < 3600000)) return false
  return grids.every((grid, i) =>
    grid?.mode === "live" && grid.horizon_hours === [1, 3, 6, 24][i] &&
    Date.parse(grid.issue_utc) === issue && Date.parse(grid.expires_utc) > now &&
    Array.isArray(grid.cells) && grid.cells.length === grid.grid?.width * grid.grid?.height
  )
}

export function activeForecast(bundle, now = Date.now()) {
  if (liveReady(bundle, now)) return bundle
  if (!Array.isArray(bundle)) return null
  const standby = bundle.map(grid => grid?.standby)
  if (!liveReady(standby, now) || standby[0].issue_utc !== bundle[0].issue_utc) return null
  return standby
}

export function nearbyRisk(grid, point, departure) {
  if (grid?.mode !== "live" || !point) return null
  const risk = grid.severe?.windows?.find(window =>
    departure >= Date.parse(window.start) && departure < Date.parse(window.end))
  if (!risk) return null
  let nearest = null
  let limit = 5
  for (const station of risk.stations) {
    if (station.expires && !(departure < Date.parse(station.expires))) continue
    const p = station.probability
    const measured = Number.isFinite(station.measured) && station.measured >= grid.severe.threshold
    if (!measured && !(Number.isFinite(p) && p >= 0 && p <= 1)) continue
    const km = Math.hypot((station.point[0] - point[0]) * 97.7, (station.point[1] - point[1]) * 111.2)
    if (km <= limit) {
      limit = km
      nearest = { ...station, km, start: new Date(risk.start), end: new Date(risk.end) }
    }
  }
  return nearest
}

export function chanceLabel(probability) {
  const percent = probability * 100
  if (percent < 1) return "<1%"
  if (percent > 99) return ">99%"
  return Math.round(percent) + "%"
}
