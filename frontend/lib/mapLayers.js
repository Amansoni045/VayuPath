export const mapStyle = "https://tiles.openfreemap.org/styles/dark"

export function routeLine(graph, route) {
  if (!route) return { type: "FeatureCollection", features: [] }
  const coordinates = [graph.nodes[route.edges[0].from]]
  for (const edge of route.edges) coordinates.push(...edge.bends, graph.nodes[edge.to])
  return { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates } }
}

export function addLayers(map) {
  for (const name of ["fastest", "alternative"]) {
    map.addSource(name, { type: "geojson", data: routeLine(null, null) })
  }
  for (const [id, source, color, width, blur] of [
    ["glow", "fastest", "#42ebcc", 21, 17],
    ["outline", "fastest", "#08262c", 10, 0],
    ["fastest", "fastest", "#69f9d5", 5, 0],
    ["border", "alternative", "#111929", 8, 0],
    ["alternative", "alternative", "#ffcf78", 4, 0]
  ]) {
    map.addLayer({
      id, source, type: "line", layout: { "line-join": "round", "line-cap": "round" },
      paint: { "line-color": color, "line-width": width, "line-blur": blur }
    })
  }
}
