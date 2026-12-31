export const mapStyle = "https://tiles.openfreemap.org/styles/positron"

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
    ["glow", "fastest", "#143f66", 14, 10],
    ["outline", "fastest", "#ffffff", 10, 0],
    ["fastest", "fastest", "#06776e", 6, 0],
    ["alternative", "alternative", "#6254c6", 5, 0]
  ]) {
    const dash = source === "alternative" ? { "line-dasharray": [2, 2] } : {}
    map.addLayer({
      id, source, type: "line", layout: { "line-join": "round", "line-cap": "round" },
      paint: { ...dash, "line-color": color, "line-width": width, "line-blur": blur }
    })
  }
}
