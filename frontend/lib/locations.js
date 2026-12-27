import streets from "./streets.json"
import { places } from "./planner"

export function coordinates([lon, lat]) {
  return lat.toFixed(6) + ", " + lon.toFixed(6)
}

function distance([lon, lat], [x, y]) {
  return Math.hypot((lon - x) * 97700, (lat - y) * 111195)
}

function segmentDistance(point, a, b) {
  const x = (b[0] - a[0]) * 97700
  const y = (b[1] - a[1]) * 111195
  const dx = (point[0] - a[0]) * 97700
  const dy = (point[1] - a[1]) * 111195
  const fraction = (dx * x + dy * y) / (x * x + y * y || 1)
  const t = Math.max(0, Math.min(1, fraction))
  return Math.hypot(dx - t * x, dy - t * y)
}

export function describePoint(point) {
  const landmark = places.find(place => distance(place.point, point) < 60)
  if (landmark) return { name: "Near " + landmark.name, point }
  let closest = 150
  let name = coordinates(point)
  for (const [street, lines] of Object.entries(streets)) {
    for (const line of lines) {
      for (let i = 1; i < line.length; i++) {
        const metres = segmentDistance(point, line[i - 1], line[i])
        if (metres < closest) {
          closest = metres
          name = "Near " + street
        }
      }
    }
  }
  return { name, point }
}

export function searchLocations(input) {
  const query = input.trim().toLowerCase()
  if (!query) return places
  const pair = query.match(/^(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)$/)
  if (pair) {
    const lat = Number(pair[1])
    const lon = Number(pair[2])
    if (lon < 77.16 || lon > 77.27 || lat < 28.57 || lat > 28.67) return []
    return [describePoint([lon, lat])]
  }
  const matches = places.filter(place => place.name.toLowerCase().includes(query))
  const names = Object.keys(streets).filter(name => name.toLowerCase().includes(query))
  names.sort((a, b) => a.length - b.length)
  for (const name of names.slice(0, 12)) {
    const points = streets[name].flat()
    matches.push({ name, point: points[Math.floor(points.length / 2)] })
  }
  return matches
}
