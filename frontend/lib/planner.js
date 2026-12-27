import { nearestNode } from "../../routing/graph.mjs"
import { fastestRoute, compareRoutes } from "../../routing/routes.mjs"
import { departureOptions, forecastAt } from "../../routing/forecast.mjs"

export const trips = [
  { names: ["Connaught Place", "India Gate"], points: [[77.2167, 28.6315], [77.2295, 28.6129]] },
  { names: ["Karol Bagh", "Mandi House"], points: [[77.1907, 28.644], [77.234, 28.6259]] },
  { names: ["Connaught Place", "Pragati Maidan"], points: [[77.2167, 28.6315], [77.2457, 28.6132]] }
]

export const places = [
  { name: "Connaught Place", point: trips[0].points[0] },
  { name: "India Gate", point: trips[0].points[1] },
  { name: "Karol Bagh", point: trips[1].points[0] },
  { name: "Mandi House", point: trips[1].points[1] },
  { name: "Pragati Maidan", point: trips[2].points[1] }
]

export function clock(date) {
  return date.toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" })
}

export function planTrip(graph, grids, points, mode, start, flexibility) {
  const [from, to] = points.map(point => nearestNode(graph, point))
  const path = fastestRoute(graph, from, to)
  const plan = departureOptions(path, grids, start, flexibility, mode)
  const delay = plan.best?.delay ?? 0
  const forecast = forecastAt(grids, start + delay, mode)
  return { from, to, path, plan, forecast }
}

export function compareTrip(graph, trip, preference) {
  const { from, to, forecast, path } = trip
  return compareRoutes(graph, from, to, forecast, preference / 100, path)
}
