import { nearestNode } from "../../routing/graph.mjs"
import { fastestRoute, compareRoutes, differentRoute } from "../../routing/routes.mjs"
import { departureOptions } from "../../routing/forecast.mjs"

export const places = [
  { name: "Connaught Place", point: [77.2167, 28.6315] },
  { name: "India Gate", point: [77.2295, 28.6129] },
  { name: "Noida", point: [77.326, 28.57] },
  { name: "Greater Noida", point: [77.508, 28.467] },
  { name: "Ghaziabad", point: [77.438, 28.669] },
  { name: "Gurugram", point: [77.072, 28.472] },
  { name: "Faridabad", point: [77.315, 28.408] },
  { name: "Karol Bagh", point: [77.1907, 28.644] },
  { name: "Mandi House", point: [77.234, 28.6259] },
  { name: "Pragati Maidan", point: [77.2457, 28.6132] },
  { name: "New Delhi Station", point: [77.2195, 28.6426] },
  { name: "Khan Market", point: [77.227, 28.6002] },
  { name: "Lodhi Garden", point: [77.2193, 28.5931] },
  { name: "Jantar Mantar", point: [77.2166, 28.6271] },
  { name: "Bengali Market", point: [77.2326, 28.6298] }
]

export function clock(date) {
  return date.toLocaleTimeString("en-US", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" })
}

export function planTrip(graph, grids, points, mode, start, flexibility) {
  const [from, to] = points.map(point => nearestNode(graph, point))
  const path = graph.fastest ?? fastestRoute(graph, from, to)
  const plan = departureOptions(path, grids, start, flexibility, mode)
  return { from, to, path, plan }
}

export function compareTrip(graph, trip, forecast, preference) {
  const comparison = compareRoutes(graph, trip.from, trip.to, forecast, preference / 100, trip.path)
  const { fastest, alternative } = comparison
  const same = alternative && fastest.edges.length === alternative.edges.length &&
    fastest.edges.every((edge, i) => edge === alternative.edges[i])
  if (same && preference === 100 && fastest.exposure) {
    const other = differentRoute(graph, trip.from, trip.to, fastest, forecast)
    if (other) {
      const baseline = fastest.exposure.estimate
      return {
        fastest, alternative: other, detour: true,
        extraMinutes: other.minutes - fastest.minutes,
        savedPercent: baseline > 0 ? 100 * (1 - other.exposure.estimate / baseline) : null
      }
    }
  }
  return { ...comparison, same }
}
