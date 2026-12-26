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
  // A +1h grid describes the hour starting at forecast issue time.
  const hour = offset + 1
  const right = grids.find(grid => grid.horizon_hours >= hour)
  const left = [...grids].reverse().find(grid => grid.horizon_hours <= hour)
  if (!left || !right) throw new Error("Missing forecast horizon")
  const interpolated = left !== right
  const cells = left.cells.map((_, index) => {
    const a = reading(left, index)
    if (!interpolated) return a
    const b = reading(right, index)
    if (!a || !b) return null
    const fraction = (hour - left.horizon_hours) / (right.horizon_hours - left.horizon_hours)
    const result = {}
    for (const key of Object.keys(a)) result[key] = a[key] + fraction * (b[key] - a[key])
    return result
  })
  const departure = new Date(Date.parse(left.issue_utc) + offset * 3600000)
  return { departure, interpolated, cells }
}

export function exposure(route, forecast) {
  const total = { estimate: 0, lower: 0, upper: 0, severe: 0 }
  for (const edge of route.edges) {
    const air = forecast.cells[edge.cell]
    if (!air) return null
    for (const key of Object.keys(total)) total[key] += air[key] * edge.minutes
  }
  return total
}

export function departureOptions(route, grids) {
  const options = []
  for (let offset = 0; offset < 12; offset++) {
    const forecast = hourlyForecast(grids, offset)
    const { departure, interpolated } = forecast
    options.push({ departure, interpolated, exposure: exposure(route, forecast) })
  }
  const available = options.filter(option => option.exposure)
  const best = available.sort((a, b) => a.exposure.estimate - b.exposure.estimate)[0]
  return { options, best: best ?? null }
}
